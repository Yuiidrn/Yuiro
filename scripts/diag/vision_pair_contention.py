"""双人比对进行中开始说话。公开图像、真实本地人脸推理和进程内观察路由。

复用首句探针中的固定分词、翻译、合成延时和模拟 WS。不开设备和外部连接。
"""

import asyncio
import json
import sys
import time
from contextlib import redirect_stdout
from types import SimpleNamespace

import httpx
from fastapi import FastAPI
from vision_focus_bridge import FaceModels, frames, pair_frames
from vision_sentence_contention import CASES, Chat, stats

from yuiro.vision import router
from yuiro.vision_face import FaceLease
from yuiro.vision_pair import PairAttention


class MeteredFace(FaceModels):
    def __init__(self):
        super().__init__()
        self.loop = asyncio.get_running_loop()
        self.entered = asyncio.Event()
        self.matches = 0

    def _pair(self, frame, faces, templates):
        self.matches += 1
        self.loop.call_soon_threadsafe(self.entered.set)
        result = super()._pair(frame, faces, templates)
        self.ended = time.monotonic()
        assert result
        return result


async def run(n=24):
    photos = frames()
    jpeg = pair_frames(photos)["both"]
    model = MeteredFace()
    me, friend = [model.inspect(photos[p, None], match=True)[1] for p in ("self", "friend")]
    app = FastAPI()
    app.include_router(router)
    state = app.state
    state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"))
    state.characters = SimpleNamespace(
        switching=False, revision=1, store=SimpleNamespace(active=lambda: "demo")
    )
    lease = FaceLease(("demo", 1), "observe", models=model, follow=True, pair=PairAttention(),
                      templates=[me], friend_templates=[friend])
    speaker = "--speaker" in sys.argv
    if speaker:
        from yuiro.vision_speaker import MouthMeter, SpeakerAttention

        lease.mouth = MouthMeter()
        lease.speaker = SpeakerAttention()
        state.vision_listener = lambda: None if state.busy else ("demo", 1, "probe")
    state.face_lease = lease
    events = []

    async def push(event):
        events.append(event["state"])

    state.vision_attention_broadcast = push
    state.vision_interaction_busy = lambda: speaker or state.busy
    rows = {"idle": [], "pair": []}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/vision/face/",
        headers={"x-yuiro-secret": "fixture", "x-vision-lease": lease.token},
    ) as client:
        async def frame():
            response = await client.post("frame", content=jpeg)
            response.raise_for_status()
            return response.json()

        # 先单独记录首次 Agent 调用。惰性加载可能比双人比对更久，无法保证两者重叠。
        cold = Chat(CASES["mixed"])
        started = time.monotonic()
        await cold.run()
        cold_ms = round((cold.request_at - started) * 1000, 3)
        # 交错顺序，第一轮预热不计入统计。每次在即将确认同框的第二帧发起对话。
        for i in range(n + 1):
            for arm in (("idle", "pair") if i % 2 else ("pair", "idle")):
                state.busy = False
                probe = Chat(CASES["mixed"])
                events.clear()
                row = {}
                if arm == "pair":
                    assert (await frame())["state"] == (
                        "listening_pair" if speaker else "pair_confirming"
                    )
                    model.entered.clear()
                    job = asyncio.create_task(frame())
                    await asyncio.wait_for(model.entered.wait(), 1)
                    assert not job.done()
                state.busy = True
                start = time.monotonic()
                turn = asyncio.create_task(probe.run())
                try:
                    if arm == "pair":
                        data = await job
                        assert data["interaction_busy"] and "focus" not in data
                        assert start <= probe.request_at < model.ended
                        row["request_ms"] = round((probe.request_at - start) * 1000, 3)
                        row["overlap_ms"] = round((model.ended - start) * 1000, 3)
                        count = model.matches
                        assert (await frame())["interaction_busy"] and count == model.matches
                        assert events == ["lost"] * 3 and lease.pair.last is None
                    await turn
                    result = probe.result()
                    assert result["before_tail"] and result["sentences"] == 2
                    row["first_audio_ms"] = result["first_audio_ms"]
                    row["handoff_to_wav_ms"] = round((probe.first_at - start) * 1000, 3)
                    if i:
                        rows[arm].append(row)
                finally:
                    turn.cancel()
                    await asyncio.gather(turn, return_exceptions=True)
        await client.delete("lease")
    return {"speaker": speaker, "samples_per_arm": n, "first_request_ms": cold_ms,
            "summary": {arm: {k: stats([r[k] for r in runs]) for k in runs[0]}
                        for arm, runs in rows.items()}, "runs": rows}


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        result = asyncio.run(run())
    print(json.dumps(result, indent=2))
