"""临时回环 WS。只使用合成测试音频和预热后的 Silero，不加载 ASR、个人数据与配置。"""

import asyncio
import base64
import json
import secrets
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

import numpy as np
import torch
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosedOK

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))

from yuiro.audio import VADEngine, VoicePipeline


async def main(output):
    torch.set_num_threads(1)
    vad = VADEngine()
    for _ in range(10):
        vad.feed(np.zeros(512, dtype=np.float32))
    token = secrets.token_hex(16)
    replay = None
    panel = "--panel" in sys.argv
    if "--speaker" in sys.argv:
        from speaker_replay import SpeakerReplay

        replay = SpeakerReplay(sys.argv[1], sys.argv[-1], "--reverse" in sys.argv,
                               "--right-first" in sys.argv)

    async def handle(ws):
        if ws.request.path != "/" + token + "?session=probe":
            await ws.close(4401)
            return

        generation = 1
        barge = "--barge" in sys.argv

        async def event(sid, kind, payload):
            nonlocal generation
            assert kind in {"vad:state", "tts:interrupted"}, kind
            if kind == "tts:interrupted":
                generation += 1
            await ws.send(json.dumps(dict(type=kind, session_id=sid, character_id=sys.argv[1],
                                          generation=generation, **payload)))

        vad.reset()
        vad._model.reset_states()
        pipe = VoicePipeline(vad=vad, event_callback=event, barge_in_enabled=barge)
        pipe._speaking["probe"] = barge  # 只模拟朗读占用，不播放音频。
        pipe._spawn_speech_end = lambda _sid: None  # 不启动识别和对话
        if replay:
            replay.enabled = panel or bool(getattr(replay, "ran", False))
            replay.ran = True
            await replay.open(pipe)

        async def sample(ms, jpeg=None):
            raw = base64.b64decode(jpeg, validate=True) if jpeg else None
            result = await replay.frame(ms, raw)
            if raw:
                import cv2

                # 只从诊断画面的顶部读九位帧号，检查视频呈现与编码后的真实来源。
                gray = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_GRAYSCALE)
                assert gray.shape == (240, 320)
                result["source"] = sum(1 << bit for bit in range(9)
                                       if gray[8, 8 + bit * 16] > 127)
            try:
                await ws.send(json.dumps(result))
            except ConnectionClosedOK:
                # 面板停采时最后一次在途推理可能刚完成。连接正常关闭后丢弃回执。
                return

        job = None
        pcm_at = []
        durations = []
        await ws.send(json.dumps({"type": "pipeline:state", "state": "ready"}))
        async for data in ws:
            if isinstance(data, bytes):
                start = time.monotonic()
                await pipe._process_audio_chunk(data, "probe")
                if replay and len(durations) < 320:
                    pcm_at.append(start)
                    durations.append((time.monotonic() - start) * 1000)
                    if len(durations) == 320:
                        await ws.send(json.dumps({
                            "type": "probe:stats",
                            "vadMs": np.percentile(durations, [50, 95, 99]).round(3).tolist(),
                            "gapMs": np.percentile(np.diff(pcm_at) * 1000, [50, 95, 99]).round(2).tolist(),
                        }))
            else:
                msg = json.loads(data)
                if panel and replay and msg.get("type") == "probe:clip":
                    await ws.send(json.dumps({"type": "probe:clip", "clip": [
                        base64.b64encode(frame).decode("ascii") for frame in replay.frames
                    ]}))
                if replay and msg.get("type") == "probe":
                    if job:
                        await job
                    job = asyncio.create_task(sample(msg["ms"], msg["jpeg"] if panel else None))
                if msg.get("type") == "audio:input_state":
                    pipe.set_input_active("probe", msg["active"], input_id=msg.get("input_id"))
                    if not msg["active"]:
                        break
        if replay:
            try:
                if job:
                    await job
            finally:
                await replay.close()

    async with serve(handle, "127.0.0.1", 0, max_size=140_000 if panel else 8192) as server:
        print(f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}/{token}", file=output, flush=True)
        await asyncio.to_thread(sys.stdin.readline)


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        asyncio.run(main(sys.__stdout__))
