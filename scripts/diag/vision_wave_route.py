"""用公开人像和手部样图经过真实本人观察路由。仅在内存内设置本次测试的模板。"""
import asyncio
import io
import json
import time
from types import SimpleNamespace
from unittest.mock import patch

import httpx
from fastapi import FastAPI
from PIL import Image

from vision_gesture_replay import compose_camera_samples, frames
from vision_render_budget import p95
from yuiro.vision import router
from yuiro.vision_face import FaceModels


def pan(frames, head_only=False):
    sequence = []
    for jpeg, dx in zip(frames, [0,9,18,27,36,27,18,9,0,9,18,27,36], strict=True):
        with Image.open(io.BytesIO(jpeg)) as image:
            canvas = Image.new("RGB", image.size, (190,190,190))
            if head_only:
                canvas.paste(image)
                canvas.paste((190,190,190), (0,0,120,150))
                canvas.paste(image.crop((0,0,120,150)), (dx,0))
            else:
                canvas.paste(image, (dx,0))
            output = io.BytesIO()
            canvas.save(output, "JPEG", quality=85)
            sequence.append(output.getvalue())
    return sequence


async def run():
    cases, _ = frames(True)
    samples, neutral, absent = compose_camera_samples(cases)
    status, vector = FaceModels().inspect(neutral, match=True)
    assert status == "visible" and vector is not None
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"),
                                           presence=SimpleNamespace(enabled=False))
    role = ""
    app.state.characters = SimpleNamespace(switching=False, revision=0, store=SimpleNamespace(active=lambda:role))
    busy = False
    app.state.vision_interaction_busy = lambda: busy
    report = {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        client.headers["x-yuiro-secret"] = "fixture"
        async def send(frame, period=.125):
            start = time.perf_counter()
            res = await client.post("/api/vision/face/frame?lines=true", content=frame)
            res.raise_for_status()
            elapsed = time.perf_counter()-start
            await asyncio.sleep(max(0, period-elapsed))
            return res.json(), round(elapsed*1000, 2)

        for role in ("hiyori", "hotaru"):
            app.state.characters.revision += 1
            if report:
                old = await client.post("/api/vision/face/frame", content=neutral)
                assert old.status_code == 409
            with patch("yuiro.vision_face.load_template", return_value=[vector]):
                start = await client.post("/api/vision/face/start", params={
                    "mode":"observe", "revision":app.state.characters.revision, "wave":True})
            start.raise_for_status()
            client.headers["x-vision-lease"] = start.json()["token"]
            try:
                for _ in range(100):
                    data, _ = await send(neutral)
                    if data["wave_state"] == "ready":
                        break
                assert data["wave_state"] == "ready" and data["summary"]["waves"] == 0
                idle = []
                # 交错两档顺序，观察热进程中的单位时间 CPU，而非按请求数推算。
                periods = (.125,.25) if role == "hiyori" else (.25,.125)
                for period in periods:
                    start_wall = time.perf_counter()
                    start_cpu = time.process_time()
                    for _ in range(round(3/period)):
                        data, _ = await send(neutral, period)
                        assert data["wave_stage"] == "searching"
                    wall = time.perf_counter()-start_wall
                    idle.append({"fpsLimit":round(1/period), "elapsedSec":round(wall,2),
                                 "oneCorePercent":round(100*(time.process_time()-start_cpu)/wall,1)})
                counts = {}
                latencies = []
                max_parts = {}
                wave = samples["wave"]
                scripts = {
                    "partialAcrossBusy": (wave[:9]+[neutral]+wave[9:], 0),
                    "partialAcrossAbsence": (wave[:9]+[absent,neutral,neutral]+wave[9:], 0),
                    "shortOcclusion": (samples["shortOcclusion"], 0),
                    "doubleHandInterruption": (samples["doubleHandInterruption"], 0),
                    "switchHands": (samples["switchHands"], 0),
                    "wave": (wave, 1),
                    "panOnly": (pan(samples["still"]), 0),
                    "headOnly": (pan(samples["still"], head_only=True), 0),
                    "panWithWave": (pan(wave), 1),
                    "fastWave": (wave[::2], 1),
                    "waveFirstSeenAfter250ms": (wave[2:], 1),
                    "releaseAndRepeat": (samples["releaseAndRepeat"], 2),
                }
                for name, (sequence, expected) in scripts.items():
                    for _ in range(7):
                        data, _ = await send(neutral)
                    baseline = data["summary"]["waves"]
                    peak = 0
                    for index, frame in enumerate(sequence):
                        busy = name == "partialAcrossBusy" and index == 9
                        data, elapsed = await send(frame)
                        latencies.append(elapsed)
                        if busy:
                            assert data["wave_stage"] == "paused" and "lines" not in data
                        if frame == absent:
                            assert data["state"] == "absent" and "lines" not in data
                        if name in {"panOnly", "headOnly", "fastWave", "panWithWave"}:
                            assert data["state"] in {"tracking", "verified"} and "hand" in data["lines"]
                            if data["wave_sweeps"] < 3:
                                left, _, right = data["lines"]["wave_gate"]
                                assert left < right
                            else:
                                assert "wave_gate" not in data["lines"]
                        peak = max(peak, data["wave_sweeps"])
                    counts[name] = data["summary"]["waves"] - baseline
                    assert counts[name] == expected, (role, name, counts[name], peak, expected)
                    max_parts[name] = peak
                report[role] = {"confirmed":counts,"peakSweeps":max_parts,"frameRouteP95Ms":p95(latencies),
                                "idle":idle}
            finally:
                await client.delete("/api/vision/face/lease")
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
