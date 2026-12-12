"""双模板与物品观察。公开样图拼成摄像头输入，在内存中验证生产路由，不读写钥匙串。

需本机已有 OpenCV 模型、YOLOX-Nano、Matplotlib 和 .env-local/vision-fixtures 下的
scikit-image 0.24 astronaut.png、coffee.png、chelsea.png、brick.png。
"""

import asyncio
import hashlib
import json
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import httpx
import numpy as np
from fastapi import FastAPI
from matplotlib import get_data_path
from vision_object_replay import SAMPLES

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro.presence import PresenceRuntime
from yuiro.vision import router
from yuiro.vision_face import FaceModels

FIXTURES = ROOT / ".env-local/vision-fixtures"


def sample(name, digest):
    path = FIXTURES / name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == digest
    return cv2.imread(str(path))


def frames():
    a = cv2.imread(str(Path(get_data_path()) / "sample_data/grace_hopper.jpg"))
    b = sample(
        "astronaut.png",
        "88431cd9653ccd539741b555fb0a46b61558b301d4110412b5bc28b5e3ea6cb5",
    )
    shots = {}
    for profile, portrait in [
        ("self", a[43:400, 107:422]),
        ("friend", b[24:200, 144:296]),
    ]:
        for name, (label, digest) in SAMPLES.items():
            frame = np.full((312, 416, 3), 180, dtype=np.uint8)
            frame[20:220, :170] = cv2.resize(portrait, (170, 200))
            frame[120:300, 176:] = cv2.resize(sample(name, digest), (240, 180))
            shots[profile, label] = cv2.imencode(
                ".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75]
            )[1].tobytes()
    return shots


async def main():
    photos = frames()
    model = FaceModels()
    templates = {}
    for role, profile in [("fixture", "self"), ("fixture:friend", "friend")]:
        state, vector = model.inspect(photos[profile, None], match=True)
        assert state == "visible" and vector is not None
        templates[role] = vector
    app = FastAPI()
    app.include_router(router)
    s = app.state
    s.characters = SimpleNamespace(
        store=SimpleNamespace(active=lambda: "fixture"), revision=1, switching=False
    )
    s.app_config = SimpleNamespace(
        server=SimpleNamespace(shared_secret="test"),
        presence=SimpleNamespace(enabled=True),
    )
    s.vision_interaction_busy = lambda: False
    s.presence = PresenceRuntime()
    s.presence.recently_active = lambda _: False
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test/api/vision/face/",
        headers={"x-yuiro-secret": "test"},
    ) as c:
        results = {}
        for name, flags in [
            ("self", ""),
            ("dual", "&familiar=true"),
            ("dual_objects", "&familiar=true&objects=true"),
        ]:
            with patch(
                "yuiro.vision_face.load_template",
                side_effect=lambda key: [templates[key]],
            ):
                r = await c.post("start?revision=1&mode=observe" + flags)
            r.raise_for_status()
            c.headers["x-vision-lease"] = r.json()["token"]
            samples, transitions, events = [], [], []
            try:
                # 与前端 5 FPS 对齐，分别记录单次 HTTP 耗时和含多次确认的响应时间。
                for profile, label in [
                    ("self", "cup"),
                    ("friend", "cat"),
                    ("self", None),
                ]:
                    phase = time.perf_counter()
                    detected = []
                    for i in range(10):
                        started = time.perf_counter()
                        response = await c.post("frame", content=photos[profile, label])
                        response.raise_for_status()
                        elapsed = (time.perf_counter() - started) * 1000
                        if samples or transitions or i:
                            samples.append(elapsed)
                        else:
                            cold = elapsed
                        data = response.json()
                        detected.append(data.get("profile", "-"))
                        if "attention" in data:
                            assert data["attention"]["mode"] == "shadow"
                            assert data["attention"]["code"] == "allowed"
                            assert data["object"]["label"] == label
                            events.append(
                                {
                                    "item": label,
                                    "from_scene_start_ms": round(
                                        1000 * (time.perf_counter() - phase), 1
                                    ),
                                }
                            )
                        await asyncio.sleep(
                            max(0, 0.2 - (time.perf_counter() - started))
                        )
                    transitions.append(detected)
                    if name != "self":
                        assert detected == ["-"] + [profile] * 9
                    elif profile == "friend":
                        assert detected == ["-"] * 10
                if name == "dual_objects":
                    assert [ev["item"] for ev in events] == ["cup", "cat"]
                else:
                    assert not events
                results[name] = {
                    "first_frame_ms": round(cold, 2),
                    "warm_frames": len(samples),
                    "p50_p95_ms": np.percentile(samples, [50, 95]).round(2).tolist(),
                    "transitions": [run[:3] for run in transitions],
                    "preview": events,
                }
            finally:
                await c.delete("lease")
                job = getattr(s, "object_job", None)
                if job is not None:
                    await job
                assert s.face_lease is None
        return results


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        if "--intents" in sys.argv:
            from yuiro.avatar.runtime import AvatarRuntime
            from yuiro.vision_reactions import FRIEND_OBJECT_CARDS, VISUAL_REACTIONS

            intents = {}
            variants = {f"friend/{key}": card for key, card in FRIEND_OBJECT_CARDS.items()}
            for subject, reaction in (VISUAL_REACTIONS | variants).items():

                async def capture(payload, key=subject):
                    intents[key] = payload

                asyncio.run(
                    AvatarRuntime().perform(
                        "", reaction["performance"], source="vision", broadcast=capture
                    )
                )
            assert len(intents) == 12
            result = {
                "intents": intents, "reactions": VISUAL_REACTIONS, "friend_objects": FRIEND_OBJECT_CARDS,
                "performances": AvatarRuntime().performances(),
            }
        else:
            result = asyncio.run(main())
    print(json.dumps(result, indent=2))
