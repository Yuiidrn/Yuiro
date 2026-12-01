import numpy as np
import httpx
import pytest
from fastapi import FastAPI
from types import SimpleNamespace

from yuiro.presence import AttentionPolicy, PresenceRuntime
from yuiro.presence.intent import ProactiveIntent
from yuiro.vision import router
from yuiro import vision_face
from yuiro.vision_face import FaceLease
from yuiro.vision_gesture import WaveTrack, open_fingers


def test_greeting_requires_clear_absence_then_two_consistent_frames():
    user = np.array([1., 0.])
    stranger = np.array([0., 1.])
    lease = FaceLease(("hiyori", 1), "observe", templates=[user])
    assert lease.observe("visible", user, 1)[0] == "confirming"
    assert not lease.observe("visible", user, 1.2)[1]
    assert lease.observe("visible", None, 1.7)[0] == "tracking"
    for tick in (2, 3, 4):
        assert not lease.observe("absent", None, tick)[1]
    assert lease.armed and not lease.present
    assert lease.observe("visible", stranger, 4.2)[0] == "unknown"
    assert not lease.observe("visible", user, 4.4)[1]
    assert not lease.observe("multiple", None, 4.6)[1]
    assert not lease.observe("visible", user, 4.8)[1]
    assert lease.observe("visible", user, 5)[1]
    assert not lease.observe("visible", user, 5.2)[1]


def test_observation_gap_breaks_confirmation_and_absence():
    face = np.array([1., 0.])
    lease = FaceLease(("hiyori", 1), "observe", templates=[face])
    lease.observe("absent", None, 1)
    lease.observe("absent", None, 8)
    assert not lease.armed
    lease.observe("visible", face, 9)
    assert lease.observe("visible", face, 11)[0] == "confirming"


def test_wave_needs_reversals_and_rearms_after_hand_leaves():
    track = WaveTrack()

    def palm(x, tick, hand="Left"):
        return track.observe((x, .10, hand), tick)

    for tick in range(6):
        assert not palm(.42, 1 + tick * .2)
    assert not palm(.55, 2.2)
    assert not palm(.42, 2.4)
    assert palm(.55, 2.6)
    assert not palm(.42, 2.8)
    assert not palm(.55, 3.0)
    assert not track.observe(None, 3.8)
    assert not palm(.42, 4.0)
    assert not palm(.55, 4.2)
    assert not palm(.42, 4.4)
    assert palm(.55, 4.6)


def test_wave_does_not_join_different_hands_or_stalled_frames():
    track = WaveTrack()
    for tick, x, hand in ((1, .40, "Left"), (1.2, .52, "Left"), (1.4, .40, "Right"),
                          (1.6, .52, "Right"), (2.7, .40, "Right"), (2.9, .52, "Right")):
        assert not track.observe((x, .10, hand), tick)


def test_open_palm_geometry_rejects_closed_fingers():
    points = [SimpleNamespace(x=.5, y=.8) for _ in range(21)]
    for index, tip in enumerate((8, 12, 16, 20)):
        for step, y in enumerate((.59, .49, .40, .30)):
            points[tip - 3 + step] = SimpleNamespace(x=.40 + index * .06, y=y)
    assert open_fingers(points)
    points[12] = SimpleNamespace(x=.46, y=.65)
    assert not open_fingers(points)


@pytest.mark.asyncio
async def test_stop_and_role_revision_reject_late_frames(monkeypatch, tmp_path):
    for name in vision_face.MODEL_FILES:
        (tmp_path / name).touch()
    monkeypatch.setattr(vision_face, "model_dir", lambda: tmp_path)
    monkeypatch.setattr(vision_face, "load_template", lambda role: [np.array([1., 0.])])
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"))
    app.state.characters = SimpleNamespace(
        switching=False, revision=2, store=SimpleNamespace(active=lambda: "hiyori")
    )
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test") as client:
        client.headers["x-yuiro-secret"] = "fixture"
        started = await client.post("/api/vision/face/start?mode=observe&revision=2")
        assert started.status_code == 200
        client.headers["x-vision-lease"] = started.json()["token"]
        app.state.characters.revision = 3
        stale = await client.post("/api/vision/face/frame", content=b"not touched")
        assert stale.status_code == 409
        await client.delete("/api/vision/face/lease")
        assert app.state.face_lease is None
        stale = await client.post("/api/vision/face/frame", content=b"not touched")
        assert stale.status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "enabled,busy,quiet,cooling,greet,absence,wave,code",
    [
        (True, False, False, False, False, 35, False, "allowed"),
        (False, False, False, False, False, 35, False, "disabled"),
        (True, True, False, False, True, 35, False, "busy"),
        (True, False, True, False, False, 35, False, "quiet_hours"),
        (True, False, False, True, False, 35, False, "cooldown"),
        (True, False, False, False, True, 35, False, "allowed"),
        (True, False, False, False, True, 3, False, "brief_absence"),
        (True, False, False, False, True, 0, True, "allowed"),
        (True, False, False, True, True, 0, True, "allowed"),
    ],
)
async def test_face_attention_via_frame(
    monkeypatch, enabled, busy, quiet, cooling, greet, absence, wave, code
):
    messages = []

    async def broadcast(payload):
        messages.append(payload)

    policy = AttentionPolicy()
    presence = PresenceRuntime(policy=policy, broadcast=broadcast)
    if cooling:
        await presence.submit(ProactiveIntent(text="已有一次主动反馈"))
    if quiet:
        monkeypatch.setattr(policy, "quiet_now", lambda now=None: True)
    monkeypatch.setattr(presence, "recently_active", lambda seconds: False)
    monkeypatch.setattr(FaceLease, "observe", lambda *args: ("verified", not wave, 0.9))
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(
        server=SimpleNamespace(shared_secret="fixture"),
        presence=SimpleNamespace(enabled=enabled),
    )
    app.state.characters = SimpleNamespace(
        switching=False, revision=8, store=SimpleNamespace(active=lambda: "hotaru")
    )
    app.state.vision_interaction_busy = lambda: busy
    app.state.presence = presence
    lease = FaceLease(("hotaru", 8), "observe", greet=greet)
    lease.observed_absence_s = absence
    lease.models = SimpleNamespace(inspect=lambda jpeg, match: ("visible", None))
    if wave:
        lease.present = True
        lease.wave_track = SimpleNamespace(observe=lambda palm, now: palm is not None, sweeps=3)
        lease.wave_classifier = SimpleNamespace(palm=lambda jpeg: (0.5, 0.1, "Left"))
    app.state.face_lease = lease
    before = presence.state()["counters"]
    count = len(messages)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test") as client:
        client.headers.update({"x-yuiro-secret": "fixture", "x-vision-lease": lease.token})
        try:
            response = await client.post("/api/vision/face/frame", content=b"fixture")
            assert response.status_code == 200
            attention = response.json()["attention"]
            assert attention["mode"] == ("live" if greet else "shadow")
            assert attention["code"] == code
            assert attention["event"] == ("wave" if wave else "return")
            if greet and code == "allowed":
                assert len(messages) == count + 1
                assert messages[-1]["channel"] == "bubble"
                if wave:
                    assert presence.preview(ProactiveIntent(text="再次挥手"), visual_wave=True).code == "cooldown"
            else:
                assert len(messages) == count
                assert presence.state()["counters"] == before
        finally:
            await client.delete("/api/vision/face/lease")
