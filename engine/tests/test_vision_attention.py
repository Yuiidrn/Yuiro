"""本人观察几何信号：不引入另一条图像采集/云端推理通道。"""

import asyncio
from types import SimpleNamespace

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from yuiro.vision import router
from yuiro.vision_face import FaceLease


def fixture_app(follow=True):
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"))
    app.state.characters = SimpleNamespace(
        switching=False, revision=4, store=SimpleNamespace(active=lambda: "hotaru")
    )
    vector = np.array([1.0, 0.0])
    lease = FaceLease(("hotaru", 4), "observe", templates=[vector], follow=follow)
    model = SimpleNamespace(attention={"x": 0.2, "y": -0.1, "confidence": 0.95})
    model.inspect = lambda data, match: ("visible", vector)
    lease.models = model
    app.state.face_lease = lease
    frames = []

    async def broadcast(frame):
        frames.append(frame)

    app.state.vision_attention_broadcast = broadcast
    return app, lease, model, frames


@pytest.mark.asyncio
async def test_preview_lines_are_per_request_verified_and_local_to_camera_panel():
    app, lease, model, events = fixture_app()
    points = [[.3, .4], [.6, .4], [.45, .5], [.35, .6], [.55, .6]]
    def inspect(data, match, lines=None):
        if lines is not None:
            lines["face"] = points
        return "visible", lease.templates[0]
    model.inspect = inspect
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        path = "/api/vision/face/frame"
        assert "lines" not in (await c.post(path+"?lines=true", content=b"frame")).json()
        assert (await c.post(path+"?lines=true", content=b"frame")).json()["lines"]["face"] == points
        assert "lines" not in (await c.post(path, content=b"frame")).json()
        model.inspect = lambda *args, **kwargs: ("multiple", None)
        assert "lines" not in (await c.post(path+"?lines=true", content=b"frame")).json()
        assert all("lines" not in frame for frame in events)
        await c.delete("/api/vision/face/lease")


@pytest.mark.asyncio
async def test_only_verified_geometry_is_broadcast_then_lost_and_stop():
    app, lease, model, frames = fixture_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        assert (await c.post("/api/vision/face/frame", content=b"fixture")).status_code == 200
        assert frames[-1]["state"] == "lost", "one face frame is not verified identity"
        assert (await c.post("/api/vision/face/frame", content=b"fixture")).status_code == 200
        sample = frames[-1]
        assert sample["state"] == "sample" and sample["x"] == 0.2
        assert sample["character_id"] == "hotaru" and sample["character_revision"] == 4
        assert sample["valid_until_ms"] - sample["sent_ms"] == 1500
        assert lease.token not in repr(sample)
        assert not {"image", "jpeg", "templates", "emotion"}.intersection(sample)
        model.inspect = lambda data, match: ("multiple", None)
        await c.post("/api/vision/face/frame", content=b"fixture")
        assert frames[-1]["state"] == "lost" and "x" not in frames[-1]
        await c.delete("/api/vision/face/lease")
        await asyncio.sleep(0)
        assert frames[-1]["state"] == "end"
        assert [f["sequence"] for f in frames] == list(range(1, len(frames) + 1))


@pytest.mark.asyncio
async def test_follow_requires_opt_in_and_unknown_identity_cannot_follow():
    app, lease, model, frames = fixture_app(False)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        for _ in range(2):
            await c.post("/api/vision/face/frame", content=b"fixture")
        assert frames == []
        lease.follow = True
        model.inspect = lambda data, match: ("visible", np.array([0.0, 1.0]))
        await c.post("/api/vision/face/frame", content=b"fixture")
        assert frames[-1]["state"] == "lost"
        app.state.characters.revision += 1
        count = len(frames)
        response = await c.post("/api/vision/face/frame", content=b"fixture")
        assert response.status_code == 409 and len(frames) == count
        await c.delete("/api/vision/face/lease")
        await asyncio.sleep(0)


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["hotaru", "hiyori"])
async def test_opt_in_nod_preview_stays_in_its_role_and_out_of_desktop_events(role):
    from yuiro.vision_face import NodTrack

    app, lease, model, frames = fixture_app()
    lease.owner = (role, 4)
    app.state.characters.store.active = lambda: role
    lease.nod_track = NodTrack()
    def inspect(data, match, lines=None):
        if lines is not None:
            lines["nose_ratio"] = model.nose_position
        return "visible", lease.templates[0]
    model.inspect = inspect
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        try:
            stages = []
            for i, position in enumerate([.5, .5, .5, .5, .67, .51]):
                model.nose_position = position
                path = "/api/vision/face/frame" + ("?lines=true" if i==4 else "")
                data = (await c.post(path, content=b"fixture")).json()
                assert "attention" not in data
                if i == 4:
                    assert data["lines"]["nod_gate"] == .62 and data["nod_amplitude"] > 1
                elif i == 5:
                    assert "lines" not in data and data["nod_amplitude"] == .083
                else:
                    assert "nod_amplitude" not in data
                stages.append(data["nod_stage"])
                await asyncio.sleep(.13)
            assert stages == ["waiting", "settling", "settling", "ready", "lowered", "confirmed"]
            assert data["summary"] == {"frames":6, "verified":True, "nods":1, "waves":0, "returns":0}
            assert all("nod_stage" not in f and "nose_position" not in f for f in frames)
            app.state.characters.revision += 1
            assert (await c.post("/api/vision/face/frame", content=b"fixture")).status_code == 409
        finally:
            await c.delete("/api/vision/face/lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("outcome", ["ready", "failed", "switched"])
async def test_wave_model_prepares_after_verification_while_face_requests_continue(monkeypatch, tmp_path, outcome):
    import threading

    from yuiro import vision_face, vision_gesture

    app, previous, model, _ = fixture_app()
    app.state.face_lease = None
    for filename in vision_face.MODEL_FILES:
        (tmp_path / filename).touch()
    monkeypatch.setattr(vision_face, "model_dir", lambda: tmp_path)
    monkeypatch.setattr(vision_face, "load_template", lambda role: previous.templates)
    monkeypatch.setattr(vision_gesture, "wave_ready", lambda: True)
    entered, release, closed = threading.Event(), threading.Event(), threading.Event()

    def load():
        entered.set()
        assert release.wait(3)
        if outcome == "failed":
            raise RuntimeError("fixture")
        return SimpleNamespace(palm=lambda _: None, close=closed.set)

    monkeypatch.setattr(vision_gesture, "WaveClassifier", load)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as c:
        c.headers["x-yuiro-secret"] = "fixture"
        data = (await c.post("/api/vision/face/start?mode=observe&revision=4&wave=true")).json()
        assert data["wave_state"] == "waiting_face" and not entered.is_set()
        c.headers["x-vision-lease"] = data["token"]
        lease = app.state.face_lease
        lease.models = model
        async def frame():
            res = await c.post("/api/vision/face/frame", content=b"fixture")
            res.raise_for_status()
            return res.json()
        job = None
        try:
            assert (await frame())["wave_stage"] == "waiting_face"
            app.state.vision_interaction_busy = lambda: True
            assert (await frame())["wave_stage"] == "paused" and not entered.is_set()
            app.state.vision_interaction_busy = lambda: False
            assert (await frame())["wave_stage"] == "preparing"
            job = app.state.wave_job
            assert await asyncio.to_thread(entered.wait, 1)
            assert (await frame())["summary"]["verified"] and app.state.wave_job is job
            if outcome == "switched":
                await c.delete("/api/vision/face/lease")
                app.state.characters.revision += 1
            release.set()
            await asyncio.wait_for(asyncio.shield(job), 2)
            assert app.state.wave_job is None
            if outcome == "switched":
                assert closed.is_set() and lease.wave_classifier is None
            elif outcome == "failed":
                data = await frame()
                assert data["wave_unavailable"] and data["summary"]["verified"]
            else:
                assert (await frame())["wave_state"] == "ready"
        finally:
            release.set()
            if job is not None:
                await job
            await c.delete("/api/vision/face/lease")


@pytest.mark.asyncio
async def test_chat_defers_hand_inference_and_clears_partial_gestures():
    from yuiro.vision_face import NodTrack
    from yuiro.vision_gesture import WaveTrack

    app, lease, model, _ = fixture_app()
    lease.present = True
    lease.streak = 2
    lease.wave_track = WaveTrack(hand="Left", sweeps=2)
    lease.nod_track = NodTrack()
    calls = []
    lease.wave_classifier = SimpleNamespace(palm=lambda jpeg: calls.append(True))
    app.state.vision_interaction_busy = lambda: True
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        try:
            data = (await c.post("/api/vision/face/frame", content=b"fixture")).json()
            assert data["interaction_busy"] and data["wave_stage"] == data["nod_stage"] == "paused"
            assert not calls and not model.measure_nod and lease.wave_track.sweeps == 0
            app.state.vision_interaction_busy = lambda: False
            data = (await c.post("/api/vision/face/frame", content=b"fixture")).json()
            assert len(calls) == 1 and data["wave_stage"] == "searching"
        finally:
            await c.delete("/api/vision/face/lease")


@pytest.mark.asyncio
async def test_stopped_inference_cannot_publish_late_geometry():
    app, lease, model, frames = fixture_app()
    import threading

    entered, release = threading.Event(), threading.Event()

    def inspect(data, match):
        entered.set()
        assert release.wait(2)
        return "visible", np.array([1.0, 0.0])

    model.inspect = inspect
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        c.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        task = asyncio.create_task(c.post("/api/vision/face/frame", content=b"fixture"))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            await c.delete("/api/vision/face/lease")
            await asyncio.sleep(0)
            release.set()
            assert (await task).status_code == 409
            assert [f["state"] for f in frames] == ["end"]
        finally:
            release.set()
