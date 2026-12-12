"""已公开测试片段的数值回放。只用于进程内视觉与语音测试，不展示或留存生成画面。"""

import hashlib
import subprocess
import sys
import time
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import httpx
import numpy as np
from fastapi import FastAPI

from yuiro.vision import router
from yuiro.vision_face import FaceModels

ROOT = Path(__file__).resolve().parents[2] / ".env-local/vision-fixtures"
FIXTURES = {
    "a": "5c06ff5723d7fe6f9acb89befd9089c1dd18662c",
    "b": "1e295d54abf3fbeb988626e49580560dca52201c",
}


def clip(name):
    file = ROOT / ("WDA_AlexandriaOcasioCortez_000.mp4" if name == "a" else "WDA_KatieHill_000.mp4")
    raw = file.read_bytes()
    assert hashlib.sha1(f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False
                        ).hexdigest() == FIXTURES[name]
    # PyAV 与 OpenCV 的 libav 版本不同，分进程只读音轨。
    audio = subprocess.check_output([sys.executable, "-c", """
import av, sys, numpy as np
with av.open(sys.argv[1]) as src:
    assert src.streams.audio[0].rate == 16000
    for frame in src.decode(audio=0):
        sys.stdout.buffer.write(np.rint(frame.to_ndarray()[0].clip(-1,1)*32767).astype('<i2').tobytes())
""", str(file)])
    cap = cv2.VideoCapture(str(file))
    assert cap.get(cv2.CAP_PROP_FPS) == 25
    frames = []
    for _ in range(200):
        ok, image = cap.read()
        assert ok
        frames.append(cv2.resize(image, (146, 146), interpolation=cv2.INTER_AREA))
    cap.release()
    return frames, audio


def jpeg(frame):
    return cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()


class SpeakerReplay:
    def __init__(self, role, path, reverse=False, right_first=False):
        self.role = role
        (left, a), (right, b) = map(clip, ("a", "b"))
        # 头两段各三秒，第二段从原视频第 1 秒起，随后两人同时动嘴、两人均不动嘴。
        # 对照段维持单路人声。最后一秒静音。
        if reverse:
            # 另一顺序用不同时间段，嘴部与原声对应。静止表情也更换。
            left, right = right, left
            a, b = b[128000:] + b[:128000], a[96000:] + a[:96000]
            left, right = left[100:] + left[:100], right[75:] + right[:75]
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 16000, 0, "NONE", ""))
            wav.writeframes(a[:96000] + b[32000:128000] + a[96000:224000] + bytes(32000))
        model = FaceModels()
        self.templates = [model.inspect(jpeg(seq[0]), match=True)[1] for seq in (left, right)]
        if reverse:
            self.templates.reverse()
        assert all(template is not None for template in self.templates)
        self.frames = []
        for i in range(275):
            img = np.full((240, 320, 3), 128, np.uint8)
            # 听者取固定表情，加入轻微平移；同动时输入各自独立片段。
            x = 7 + i % 4
            y = 46 + (i // 2) % 3
            img[y:y+146, x:x+146] = left[i if i < 75 else i-75 if 150 <= i < 210 else 20]
            img[y:y+146, 172-x:318-x] = right[i-50 if 75 <= i < 210 else 10]
            if right_first:
                img = np.roll(img, 160, axis=1)
            self.frames.append(jpeg(img))

    async def open(self, pipe):
        self.pipe = pipe
        self.events = []
        app = FastAPI()
        app.include_router(router)
        state = app.state
        state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="local"))
        state.characters = SimpleNamespace(
            store=SimpleNamespace(active=lambda: self.role), revision=1, switching=False,
        )
        state.vision_interaction_busy = lambda: any(pipe._recording.values())

        def listening():
            signal = pipe.active_speech()
            return ("probe", 1, signal[1]) if signal else None

        async def push(frame):
            self.events.append(frame)

        async def targeted(scope, frame):
            assert listening() == scope
            await push(frame)

        state.vision_listener = listening
        state.vision_listening_attention = targeted
        state.vision_attention_broadcast = push
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test/api/vision/face/",
            headers={"x-yuiro-secret": "local"},
        )
        with patch("yuiro.vision_face.load_template", side_effect=lambda key: [
            self.templates[int(key.endswith(":friend"))]
        ]):
            response = await self.client.post(
                "start?mode=observe&revision=1&pair_attention=true&familiar=true&follow=true"
                f"&speaker_attention={self.enabled}"
            )
        response.raise_for_status()
        self.client.headers["x-vision-lease"] = response.json()["token"]
        await self.frame(0)
        self.events.clear()

    async def frame(self, ms, jpeg_frame: bytes | None = None):
        start = time.perf_counter()
        image = self.frames[min(ms // 40, 274)] if jpeg_frame is None else jpeg_frame
        reply = await self.client.post("frame", content=image)
        reply.raise_for_status()
        data = reply.json()
        elapsed = round(1000 * (time.perf_counter() - start), 1)
        events, self.events = self.events, []
        assert all(not {"profile", "focus", "lines", "box"}.intersection(e) for e in events)
        return {"type": "probe:frame", "ms": ms, "duration": elapsed,
                "data": data, "events": events}

    async def close(self):
        await self.client.delete("lease")
        await self.client.aclose()


def replay_decisions():
    """对固定时序再次计算开合，避免依靠一次新的随机采样来宣称旧误选已消失。"""
    import json
    import tempfile

    from yuiro.vision_speaker import MouthMeter, SpeakerAttention

    evidence = ROOT.parents[1] / "docs/plan/2026-12-12-speaker-attention-evidence.json"
    meter, model = MouthMeter(), FaceModels()
    result = []
    with tempfile.TemporaryDirectory() as tmp:
        for case in json.loads(evidence.read_text())["cases"]:
            replay = SpeakerReplay(case["role"], Path(tmp) / "probe.wav",
                                   case["reverse"], case.get("rightFirst", False))
            templates = tuple([v] for v in replay.templates)
            track = SpeakerAttention()
            changes, hits, missed, opposite, negative = [], 0, 0, 0, 0
            on = case["rows"][1]
            for ms, _, busy, tracking, old in on["samples"]:
                if not tracking:
                    track.lost(ms / 1000)
                    continue
                kind, value = model.inspect(replay.frames[ms // 40], match=True,
                                            pair_templates=templates, mouth=meter)
                assert kind == "pair_motion"
                index = track.step(("test", 1, "probe"), ms / 1000, value[1])
                focus = None if index is None else ("self", "friend")[index]
                if focus != old:
                    changes.append([ms, old, focus])
                if ms < 6000 and busy:
                    if focus is None:
                        missed += 1
                    elif focus == on["moves"][int(ms >= 3000)]["who"]:
                        hits += 1
                    else:
                        opposite += 1
                elif ms >= 6400 and focus:
                    negative += 1
            result.append({"role": case["role"], "scene": case["scene"], "hits": hits,
                           "missed": missed, "opposite": opposite, "negative": negative,
                           "changes": changes})
    print(json.dumps(result, ensure_ascii=False))
    assert all(x["hits"] and not x["opposite"] and not x["negative"] for x in result)


if __name__ == "__main__":
    replay_decisions()
