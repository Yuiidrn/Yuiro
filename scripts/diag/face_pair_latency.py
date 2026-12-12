"""两条路径交错处理相同双人视频帧，仅输出耗时和一致性计数。"""

import json
import math
import statistics
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from speaker_replay import FaceModels, SpeakerReplay

from yuiro.vision_speaker import MouthMeter


def summary(rows):
    return {key: round(value, 3) for key, value in (
        ("p50", statistics.median(rows)),
        ("p95", sorted(rows)[math.ceil(len(rows) * .95) - 1]),
    )}


def memory():
    """仅诊断进程使用 psutil。让同一实例从串行切换到并行，测量常驻集变化。"""
    import psutil

    with tempfile.TemporaryDirectory() as tmp:
        replay = SpeakerReplay("probe", Path(tmp) / "test.wav")
    templates = tuple([v] for v in replay.templates)
    process = psutil.Process()
    model = FaceModels()
    readings = []
    for parallel in (False, False, True, True):
        model._parallel = parallel
        for frame in replay.frames[:12]:
            assert model.inspect(frame, match=True, pair_templates=templates)[0] == "pair"
        readings.append(round(process.memory_info().rss / 1024**2, 2))
    return {"rssMiB": readings, "increaseMiB": round(readings[-1] - readings[1], 2)}


class Probe(FaceModels):
    def __init__(self, parallel):
        super().__init__()
        self._parallel = parallel

    def _pair_features(self, frame, faces):
        self.features = tuple(super()._pair_features(frame, faces))
        return self.features


def startup():
    """每轮重新建实例，比较首帧并行、延迟一帧并行与串行。系统文件缓存已预热。"""
    with tempfile.TemporaryDirectory() as tmp:
        replay = SpeakerReplay("probe", Path(tmp) / "test.wav")
    templates = tuple([v] for v in replay.templates)
    times = [[], [], []]
    for n in range(18):
        for shift in range(3):
            mode = (n + shift) % 3
            model = FaceModels()
            row = []
            for i in range(3):
                model._parallel = mode == 1 or (mode == 2 and i > 0)
                start = time.perf_counter()
                response = model.inspect(replay.frames[n+i], match=True, pair_templates=templates)
                row.append((time.perf_counter() - start) * 1000)
                assert response[0] == "pair"
            times[mode].append(row)
            del model
    return {key: [summary(column) for column in zip(*rows, strict=True)]
            for key, rows in zip(("serial", "parallel", "deferred"), times, strict=True)}


def compare():
    with tempfile.TemporaryDirectory() as tmp:
        cases = [SpeakerReplay("probe", Path(tmp) / "test.wav", reverse, right)
                 for reverse in (False, True) for right in (False, True)]
    models = [Probe(False), Probe(True)]
    meter = MouthMeter()
    result = {}
    for listening in (False, True):
        elapsed, cpu = [[], []], [[], []]
        cold = []
        for i in range(-1, 200):
            replay = cases[i % 4]
            frame = replay.frames[(max(i, 0) // 4) * 5]
            templates = tuple([v] for v in replay.templates)
            outputs = []
            for k in (i % 2, 1 - i % 2):
                model = models[k]
                start = time.perf_counter()
                before = time.process_time()
                response = model.inspect(frame, match=True, pair_templates=templates,
                                         mouth=meter if listening else None)
                used = 1000 * (time.process_time() - before)
                duration = 1000 * (time.perf_counter() - start)
                assert response[0] == ("pair_motion" if listening else "pair")
                outputs.append(response)
                if i >= 0:
                    cpu[k].append(used)
                    elapsed[k].append(duration)
                else:
                    cold.insert(k, round(duration, 2))
            assert outputs[0] == outputs[1]
            assert np.array_equal(models[0].features, models[1].features)
            for model in models:
                del model.features
        result["speech" if listening else "pair"] = {
            "frames": len(elapsed[0]), "mismatches": 0, "firstMs": cold,
            "wallMs": list(map(summary, elapsed)), "cpuMs": list(map(summary, cpu)),
        }
    return result


if __name__ == "__main__":
    benchmark = {"--startup": startup, "--memory": memory}.get(sys.argv[-1], compare)
    print(json.dumps(benchmark()))
