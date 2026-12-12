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


def test_wave_threshold_requires_both_screen_and_face_relative_displacement():
    track = WaveTrack()
    for i, shift in enumerate([0, .06, -.06, .08]):
        assert not track.observe((.55+shift, .1, "Left"), 1+i*.125, face_x=.3+shift)
    assert track.sweeps == 0
    assert track.bounds(.1, .38) == pytest.approx((.515, .665))
    for i, x in enumerate([.68, .52, .7]):
        confirmed = track.observe((x, .1, "Left"), 1.6+i*.125, face_x=.38)
        assert confirmed == (i == 2)


@pytest.mark.parametrize("break_state", ["absent", "multiple", "quality", "gap"])
def test_face_must_reverify_after_losing_track(break_state):
    user = np.array([1., 0.])
    lease = FaceLease(("hotaru", 4), "observe", templates=[user])
    lease.observe("visible", user, 1)
    lease.observe("visible", user, 1.2)
    if break_state != "gap":
        lease.observe(break_state, None, 1.4)
    assert lease.observe("visible", None, 3)[0] != "tracking"
    assert not lease.present
    assert lease.observe("visible", user, 3.2)[0] == "confirming"
    assert lease.observe("visible", user, 3.4)[0] == "verified"


def test_nod_preview_requires_lowering_and_return_with_one_continuous_track():
    from yuiro.vision_face import NodTrack, nose_position

    points = np.array([12, 18, 18, 18, 15, 24, 12, 30, 18, 30], dtype=float) * 2
    def landmark_position(points):
        return nose_position(np.r_[np.zeros(4), points, .98])

    assert landmark_position(points) == .5
    assert landmark_position(points * 2 + 42) == .5
    turned = points.copy()
    turned[4] += 12
    assert landmark_position(turned) is None
    track = NodTrack()
    sequence = [.5, .5, .5, .65, .66, .52, .52, .65, .52]
    stages = [track.observe(x, 1+i*.15) for i, x in enumerate(sequence)]
    assert stages.count("confirmed") == 1 and stages[3] == "lowered"
    assert track.observe(.5, 4) == "settling"
    for tick in [4.2, 4.4, 4.6]:
        track.observe(.5, tick)
    assert track.observe(.65, 4.8) == "lowered"
    assert track.observe(None, 5) == "waiting"
    assert track.observe(.5, 5.1) == "settling"


def test_nod_guide_matches_down_and_return_and_discards_expired_baselines():
    from yuiro.vision_face import NodTrack

    track = NodTrack()
    for at in (1, 1.125, 1.25):
        track.observe(.5, at)
    assert track.guide(None, 1.375) is None
    assert track.guide(.63, 1.375) == (1.083, .62)
    assert track.observe(.63, 1.375) == "lowered"
    assert track.guide(.52, 1.5) == (.167, .55)
    assert track.observe(.52, 1.5) == "confirmed"
    assert track.guide(.51, 1.625) is None
    assert track.guide(.51, 4) is None

    for i in range(24):
        # 持续低头后抬回、转头丢失有效鼻尖，均没有一次完整的短点头。
        stage = track.observe(.5 if i < 4 else .68 if i < 19 else None if i == 19 else .5, 4+i*.125)
        assert stage != "confirmed"


@pytest.mark.parametrize("hz", [6, 8, 12, 25])
def test_nod_accumulates_gradual_lowering_but_ignores_small_or_sustained_motion(hz):
    from yuiro.vision_face import NodTrack

    def replay(depth, down_s, hold_s):
        track = NodTrack()
        stages = []
        for i in range(5*hz):
            t = i/hz
            dip = min(1, max(0, (t-1)/down_s), max(0, 1-(t-1-down_s-hold_s)/.4))
            stages.append(track.observe(.5+depth*dip, 1+t))
        return stages

    for down_s in (.2, .35, .5, .65):
        assert replay(.22, down_s, .12).count("confirmed") == 1
    assert "confirmed" not in replay(.07, .5, .12)
    assert "confirmed" not in replay(.22, .5, 1.8)
    assert "confirmed" not in replay(.22, 2.5, .12)


def test_wave_does_not_join_different_hands_or_stalled_frames():
    track = WaveTrack()
    for tick, x, hand in ((1, .40, "Left"), (1.2, .52, "Left"), (1.4, .40, "Right"),
                          (1.6, .52, "Right"), (2.7, .40, "Right"), (2.9, .52, "Right")):
        assert not track.observe((x, .10, hand), tick)


def test_losing_open_palm_ends_partial_wave_but_single_dropout_does_not_rearm_a_confirmed_wave():
    track = WaveTrack()
    def palm(x, tick):
        return track.observe((x, .1, "Right"), tick)

    for i, x in enumerate((.4, .5, .4)):
        assert not palm(x, 1 + i*.125)
    assert track.sweeps == 2
    assert not track.observe(None, 1.375) and track.sweeps == 0
    for i, x in enumerate((.5, .6, .5)):
        assert not palm(x, 1.5 + i*.125)
    assert palm(.6, 1.875)
    assert not track.observe(None, 2) and track.latched
    assert not palm(.5, 2.125)
    assert not track.observe(None, 2.875) and not track.latched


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
        lease.models.attention = {"x":0}
        lease.wave_track = SimpleNamespace(observe=lambda palm, now, *, face_x: palm is not None, sweeps=3)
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
                assert messages[-1]["observation_id"] == lease.observation_id
                assert lease.token not in repr(messages[-1])
                if wave:
                    assert presence.preview(ProactiveIntent(text="再次挥手"), visual_wave=True).code == "cooldown"
            else:
                assert len(messages) == count
                assert presence.state()["counters"] == before
        finally:
            await client.delete("/api/vision/face/lease")
