"""在 ORT 第二次命中仍在途时开始聊天，回放视听资源交接。

仓库根目录执行 .venv/bin/python scripts/diag/vision_sentence_contention.py
沿用 vision_object_replay 的公开 coffee.png 和本地两个 YOLOX 模型。
无需相机、扬声器、引擎服务或网络。模型预热后测，不包含人脸分析或实际设备出声。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
import time
from contextlib import aclosing, redirect_stdout
from itertools import permutations
from statistics import median
from types import SimpleNamespace

from first_sentence_audio import CASES, ROOT, Probe
from vision_object_replay import SAMPLES, samples

from yuiro.vision_face import FaceLease
from yuiro.vision_objects import ObjectDetector
from yuiro.vision_scene import CONFIRM_PERIOD, SAMPLE_PERIOD, ObjectObservation

ARMS = ('idle', 'nano', 'tiny')


class Chat(Probe):
    """沿用首句探针，另记从交接开始到模拟 WS 获得可播放 WAV 的时刻。"""

    async def stream_text(self, messages, **kwargs):
        if kwargs.get('temperature') != 0:
            self.request_at = time.monotonic()
        async with aclosing(super().stream_text(messages, **kwargs)) as stream:
            async for chunk in stream:
                yield chunk

    async def send_json(self, frame):
        if frame['type'] == 'tts:reply_audio' and frame['sentence_index'] == 0:
            self.first_at = time.monotonic()
        await super().send_json(frame)


class MeteredDetector(ObjectDetector):
    """仅在本地实例记录 ORT 调用时间；不挂起推理或替换计算结果。"""

    def __init__(self, model):
        super().__init__(model)
        self.entered = asyncio.Event()
        self.results = []
        loop = asyncio.get_running_loop()
        run = self._session.run

        def timed_run(*args):
            self.started = time.monotonic()
            loop.call_soon_threadsafe(self.entered.set)
            output = run(*args)
            self.ended = time.monotonic()
            return output

        self._session = SimpleNamespace(run=timed_run)

    def locate(self, jpeg):
        result = super().locate(jpeg)
        self.results.append(result.label if result else None)
        return result


async def trial(detector, jpeg):
    probe = Chat(CASES['mixed'])
    busy = False
    timings = {}
    if detector:
        detector.results.clear()
        scene = ObjectObservation(detector=detector)
        lease = FaceLease(('demo', 1), 'observe', present=True, objects=scene)
        state = SimpleNamespace(
            face_lease=lease, object_job=None, vision_interaction_busy=lambda: busy,
            characters=SimpleNamespace(
                switching=False, revision=1, store=SimpleNamespace(active=lambda: 'demo'),
            ),
        )

        def step():
            return scene.step(state, lease, jpeg, time.monotonic(), verified=True, busy=busy)

        # 先用一帧建立真实候选，下一帧若未进入忙碌状态，本应触发连续确认。
        step()
        await state.object_job
        assert scene.confirm_next and scene.label == 'cup'
        first_stamp = scene.track.last_at
        await asyncio.sleep(max(0, scene.sampled_at + CONFIRM_PERIOD - time.monotonic()) + .002)
        detector.entered.clear()
        step()
        active = state.object_job
        assert active is not None
        await asyncio.wait_for(detector.entered.wait(), 1)
        assert not active.done()

    busy = True
    start = time.monotonic()
    turn = asyncio.create_task(probe.run())
    try:
        if detector:
            await active
            # 不先用新帧清空历史，单独验证在途结果返回时的 busy 二次检查。
            assert detector.results == ['cup', 'cup']
            assert scene.pending is None and scene.track.last_at == first_stamp
            assert not scene.track.latched and state.object_job is None
            assert detector.started <= start <= probe.request_at < detector.ended, '推理未重叠'
            timings.update(
                ort_ms=round((detector.ended - detector.started) * 1000, 3),
                overlap_ms=round((detector.ended - start) * 1000, 3),
                stale_hit_discarded=True,
            )
            # 正常说话时收到下一帧，以及即使满足低频采样间隔，也不能追加任何推理。
            for deadline in (scene.sampled_at + .125, scene.sampled_at + SAMPLE_PERIOD + .01):
                await asyncio.sleep(max(0, deadline - time.monotonic()))
                report, candidate, _ = step()
                assert report['stage'] == 'paused' and candidate is None and not scene.label
                assert state.object_job is None and len(detector.results) == 2
            timings['extra_busy_jobs'] = len(detector.results) - 2
        await turn
        result = probe.result()
        assert result['sentences'] == 2 and result['before_tail']
        return dict(**timings, first_audio_ms=result['first_audio_ms'],
                    handoff_to_wav_ms=round((probe.first_at-start)*1000, 3))
    finally:
        turn.cancel()
        await asyncio.gather(turn, return_exceptions=True)


def stats(values):
    return {
        'p50': round(median(values), 3),
        'p95': sorted(values)[math.ceil(.95*len(values))-1],
    }


async def benchmark(count):
    name, data, expected = next(samples(ROOT / '.env-local/vision-fixtures'))
    assert name == 'coffee.png' and expected == 'cup'
    jpeg = bytearray(data)
    detectors = {'idle': None, 'nano': MeteredDetector('nano'), 'tiny': MeteredDetector('tiny')}
    for detector in detectors.values():
        await trial(detector, jpeg)
    # 三组交错，每六轮覆盖所有排列，减少固定运行顺序和温度造成的偏差。
    orders = list(permutations(ARMS))
    rows = {key: [] for key in ARMS}
    for i in range(count):
        for key in orders[i % len(orders)]:
            rows[key].append(await trial(detectors[key], jpeg))

    summary = {}
    for key, runs in rows.items():
        result = summary[key] = {}
        for metric in ('first_audio_ms', 'handoff_to_wav_ms'):
            result[metric] = stats([r[metric] for r in runs])
            if key != 'idle':
                result[metric + '_delta_vs_idle'] = {
                    p: round(v - summary['idle'][metric][p], 3)
                    for p, v in result[metric].items()
                }
        if key != 'idle':
            result.update(
                ort_ms=stats([r['ort_ms'] for r in runs]),
                overlap_ms=stats([r['overlap_ms'] for r in runs]),
                stale_hits_discarded=sum(r['stale_hit_discarded'] for r in runs),
                extra_busy_jobs=sum(r['extra_busy_jobs'] for r in runs),
            )
    return {
        'fixture': name, 'sha256': SAMPLES[name][1], 'samples_per_arm': count,
        'scope': '单事件循环，ORT CPU 单线程，首音按引擎首包与模拟 WS 收包分别计时。'
                 '公开样图，合成与翻译使用混输探针固定延时，P95 取最近秩。',
        'summary': summary, 'runs': rows,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples', type=int, default=24, help='每组轮数，建议使用 6 的倍数')
    args = parser.parse_args()
    if args.samples < 8:
        parser.error('每组至少 8 次')
    with redirect_stdout(sys.stderr):
        results = asyncio.run(benchmark(args.samples))
    print(json.dumps(results, ensure_ascii=False, indent=2))
