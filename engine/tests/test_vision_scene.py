"""逐人到场、物品低频侧路和 Presence → Avatar 的受控场景。"""

import asyncio
import threading
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import numpy as np
import pytest
from fastapi import FastAPI

from yuiro import vision_face, vision_objects, vision_scene
from yuiro.avatar.runtime import AvatarRuntime
from yuiro.presence import PresenceRuntime
from yuiro.vision import OBJECT_REACTIONS, _face_attention, router
from yuiro.vision_face import FaceLease
from yuiro.vision_reactions import FRIEND_OBJECT_REACTIONS

ME, FRIEND, OTHER = np.eye(3)
ROOT = "/api/vision/face/"


def test_no_identity_across_swaps_ambiguous_faces_or_gaps():
    lease = FaceLease(("hiyori", 1), "observe", templates=[ME], friend_templates=[FRIEND])
    for index, vector in enumerate((ME, FRIEND, ME, FRIEND, FRIEND)):
        state, entered, _ = lease.observe("visible", vector, 1 + index * 0.15)
        assert not entered
        assert lease.profile == ("" if index < 4 else "friend")
    assert state == "verified"
    assert lease.observe("visible", (ME + FRIEND) / np.sqrt(2), 2)[0] == "ambiguous"
    assert not lease.profile
    assert lease.observe("visible", OTHER, 2.2)[0] == "unknown"
    assert lease.observe("visible", ME, 2.4)[0] == "confirming"
    assert lease.observe("visible", ME, 4)[0] == "confirming"
    assert lease.observe("visible", ME, 4.1)[0] == "verified"
    assert lease.profile == "self"
    assert lease.observe("multiple", None, 4.2)[0] == "multiple"
    assert not lease.profile


@pytest.fixture
def camera(monkeypatch, tmp_path):
    for name in vision_face.MODEL_FILES:
        (tmp_path / name).touch()
    store = {"hotaru": [ME], "hotaru:friend": [FRIEND]}
    monkeypatch.setattr(vision_face, "model_dir", lambda: tmp_path)
    monkeypatch.setattr(vision_face, "load_template", lambda role: list(store.get(role, [])))
    monkeypatch.setattr(
        vision_face, "save_template", lambda role, values: store.update({role: list(values)})
    )
    monkeypatch.setattr(vision_face, "delete_template", store.pop)
    monkeypatch.setattr(vision_objects, "objects_ready", lambda model: True)
    app = FastAPI()
    app.include_router(router)
    s = app.state
    s.characters = SimpleNamespace(
        switching=False, revision=1, store=SimpleNamespace(active=lambda: "hotaru")
    )
    s.app_config = SimpleNamespace(
        server=SimpleNamespace(shared_secret="test"), presence=SimpleNamespace(enabled=True)
    )
    s.vision_interaction_busy = lambda: False
    s.out = AsyncMock()
    s.presence = PresenceRuntime(broadcast=s.out)
    s.presence.recently_active = lambda _: False
    s.store = store
    return app


def client(camera):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=camera),
        base_url="http://test" + ROOT,
        headers={"x-yuiro-secret": "test"},
    )


async def start(c, state, query="mode=observe&familiar=true&objects=true&greet=true", *, path="start"):
    resp = await c.post(path + "?revision=1&" + query)
    resp.raise_for_status()
    c.headers["x-vision-lease"] = resp.json()["token"]
    lease = state.face_lease
    lease.models = SimpleNamespace(inspect=lambda jpeg, match: ("visible", ME if match else None))
    return lease


async def frame(c):
    result = await c.post("frame", content=b"fixture")
    result.raise_for_status()
    return result.json()


@pytest.mark.asyncio
async def test_enrollment_requires_consent_separate_people_and_separate_deletion(camera):
    s = camera.state
    async with client(camera) as c:
        for path in (
            "friend/start?revision=1&mode=enroll",
            "start?revision=1&mode=enroll&profile=other&consent=true",
        ):
            assert (await c.post(path)).status_code == 422
        assert (await c.delete("friend/template?revision=2")).status_code == 409
        assert (await c.delete("template?revision=1&profile=bad")).status_code == 422
        assert (await c.delete("friend/template?revision=1")).is_success
        assert list(s.store) == ["hotaru"]
        assert (await c.post("start?revision=1&mode=observe&familiar=true")).status_code == 409
        lease = await start(c, s, "mode=enroll&consent=true", path="friend/start")
        assert (await frame(c))["state"] == "duplicate"
        assert not lease.samples
        lease.models.inspect = lambda jpeg, match: ("visible", FRIEND)
        for _ in range(3):
            lease.last_sample = 0
            data = await frame(c)
        assert data["state"] == "enrolled" and s.face_lease is None
        assert len(s.store["hotaru:friend"]) == 3 and s.store["hotaru"][0] is ME
        status = (await c.get("status")).json()
        assert status["friend_enrolled"] and status["enrolled"] and status["objects_ready"]
        assert status["reactions"]["friend"]["performance"] == "celebrate"
        lease = await start(c, s, "mode=observe")
        assert not lease.friend_templates and lease.objects is None
        lease.models.inspect = lambda jpeg, match: ("visible", FRIEND)
        assert (await frame(c))["state"] == "unknown"
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "interrupt", ["stop", "busy", "swap", "swap_failure", "switch", "expired", "failure", "none"]
)
async def test_object_detection_never_holds_the_face_route_or_leaks_across_tracks(
    camera, monkeypatch, interrupt
):
    entered, release = threading.Event(), threading.Event()
    calls = []

    class Detector:
        def locate(self, jpeg):
            calls.append(1)
            entered.set()
            assert release.wait(3)
            if interrupt in ("failure", "swap_failure"):
                raise ValueError("fixture")
            return vision_objects.ObjectDetection("cat", -.7, .3, .9)

    monkeypatch.setattr(vision_scene, "ObjectDetector", lambda model: Detector())
    s = camera.state
    async with client(camera) as c:
        lease = await start(c, s)
        assert "profile" not in await frame(c) and not entered.is_set()
        current = await frame(c)
        assert current["profile"] == "self"
        job = s.object_job
        scene = lease.objects
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            assert (await asyncio.wait_for(frame(c), 1))["present"]
            assert s.object_job is job and len(calls) == 1
            if interrupt == "stop":
                await c.delete("lease")
                assert not lease.templates and not lease.friend_templates and lease.objects is None
                lease = await start(c, s)
                await frame(c)
                await frame(c)
                assert s.object_job is job
            elif interrupt == "busy":
                s.vision_interaction_busy = lambda: True
                assert (await frame(c))["object"]["stage"] == "paused"
                s.vision_interaction_busy = lambda: False
            elif interrupt in ("swap", "swap_failure"):
                lease.models.inspect = lambda jpeg, match: ("visible", FRIEND if match else None)
                assert (await frame(c))["state"] == "confirming"
                assert (await frame(c))["profile"] == "friend"
            elif interrupt == "switch":
                s.characters.revision += 1
            elif interrupt == "expired":
                monkeypatch.setattr(vision_scene, "MAX_SAMPLE_AGE", 0)
        finally:
            release.set()
            await asyncio.wait_for(job, 1)
        assert s.object_job is None
        if interrupt == "failure":
            assert (await frame(c))["object"]["stage"] == "unavailable"
            assert not scene.detector
        elif interrupt == "none":
            assert scene.label == "cat" and not scene.pending
            scene.sampled_at -= 0.41
            await frame(c)
            await s.object_job
            stable = await frame(c)
            assert stable["attention"]["event"] == "object"
            assert stable["object"]["stage"] == "confirmed"
            assert s.out.await_count == 1
            assert s.out.await_args.args[0]["performance"] == "surprise"
            assert "attention" not in await frame(c)
        else:
            assert scene.label is None and not scene.pending and not s.out.await_count
            if interrupt == "swap_failure":
                assert scene.stage != "unavailable"
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("role", ["hotaru", "hiyori"])
@pytest.mark.parametrize("item", [*OBJECT_REACTIONS, None])
@pytest.mark.parametrize("profile", ["self", "friend"])
async def test_vision_performance_has_one_scoped_delivery_and_objects_do_not_speak(
    monkeypatch, isolated_app_state, role, item, profile
):
    from yuiro import main

    s = isolated_app_state
    s.characters = SimpleNamespace(
        switching=False, revision=2, store=SimpleNamespace(active=lambda: role)
    )
    lease = FaceLease(
        (role, 2), "observe", greet=True, voice=True, present=True, candidate=profile
    )
    lease.observed_absence_s = 35
    s.face_lease = lease
    s.app_config = SimpleNamespace(
        language=SimpleNamespace(display_language="zh", speak_language="en"),
        tts=SimpleNamespace(reply_tts_enabled=True),
        presence=SimpleNamespace(enabled=True),
    )
    s.vision_interaction_busy = lambda: False
    s.avatar = AvatarRuntime()
    duplicate = AsyncMock()
    s.presence = PresenceRuntime(
        broadcast=main._presence_broadcast, avatar_getter=lambda: duplicate
    )
    s.presence.recently_active = lambda _: False
    broadcast = AsyncMock(return_value=1)
    monkeypatch.setattr(main, "_avatar_broadcast", broadcast)
    monkeypatch.setattr(main, "_vision_interaction_busy", lambda: False)
    outcome = await _face_attention(s, lease, lambda: True, time.monotonic(), item=item)
    assert outcome["code"] == "allowed"
    assert broadcast.await_count == 1 and not duplicate.perform.await_count
    payload = broadcast.await_args.args[0]
    assert payload["character_id"] == role
    assert not set(payload).intersection(
        {"visual_object", "profile", "image", "score", "observation_id"}
    )
    assert payload["voice"] == (item is None)
    if item:
        table = FRIEND_OBJECT_REACTIONS if profile == "friend" else OBJECT_REACTIONS
        assert payload["caption"] == table[item][0]
        assert payload["performance"] == payload["motion_slot"] == table[item][1]
        assert not lease.feedback["voice_text"]
    elif profile == "self":
        assert payload["motion_slot"] == "greet"
        assert lease.feedback["voice_text"] == "Welcome back!"
    else:
        assert (
            payload["motion_slot"] == "celebrate"
            and lease.feedback["voice_text"] == "Come in, take a seat."
        )
    receipt = lease.feedback
    assert (await _face_attention(s, lease, lambda: True, time.monotonic(), item="book"))[
        "code"
    ] == "busy"
    assert lease.feedback is receipt
    receipt["phase"] = "finished"
    assert (await _face_attention(s, lease, lambda: True, time.monotonic(), item="cup"))[
        "code"
    ] == "cooldown"
    assert broadcast.await_count == 1


@pytest.mark.asyncio
async def test_deletion_invalidates_racing_start_even_after_keychain_read(camera, monkeypatch):
    read, release = threading.Event(), threading.Event()
    original = vision_face.load_template

    def delayed_read(key):
        result = original(key)
        if key == "hotaru:friend":
            read.set()
            assert release.wait(3)
        return result

    monkeypatch.setattr(vision_face, "load_template", delayed_read)
    async with client(camera) as c:
        task = asyncio.create_task(c.post("start?revision=1&mode=observe&familiar=true"))
        try:
            assert await asyncio.to_thread(read.wait, 1)
            assert (await c.delete("template?revision=1&profile=friend")).is_success
        finally:
            release.set()
        assert (await task).status_code == 409
        assert getattr(camera.state, "face_lease", None) is None


def test_missing_end_receipt_releases_the_previous_response(camera):
    from yuiro.vision import receive_visual_playback, visual_playback

    s = camera.state
    s.face_lease = lease = FaceLease(("hotaru", 1), "observe", greet=True)
    lease.feedback = {"intent_id": "once", "phase": "queued", "queued_at": time.monotonic()}
    assert receive_visual_playback(
        s, {"intent_id": "once", "phase": "started", "duration_ms": 1300}
    )
    assert 3 < lease.feedback["finish_by"] - time.monotonic() <= 3.3
    lease.feedback["finish_by"] = time.monotonic()
    assert visual_playback(lease)["reason"] == "no_finish"
    assert not receive_visual_playback(s, {"intent_id": "once", "phase": "finished"})


@pytest.mark.asyncio
async def test_subject_change_cancels_pending_greeting_but_preserves_camera_sequence(camera):
    from yuiro.vision import receive_visual_playback

    s = camera.state
    s.vision_cancel_avatar = AsyncMock()
    s.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        lease = await start(c, s, "mode=observe&familiar=true&follow=true")
        lease.models.attention = {"x": 0.1, "y": 0, "confidence": 0.9}
        await frame(c)
        assert (await frame(c))["profile"] == "self"
        old = lease.observation_id
        lease.feedback = {
            "phase": "queued",
            "intent_id": "old",
            "queued_at": time.monotonic(),
            "voice_phase": "waiting",
        }
        lease.models.inspect = lambda jpeg, match: ("visible", FRIEND)
        data = await frame(c)
        assert data["playback"]["phase"] == "cancelled"
        assert data["playback"]["voice_phase"] == "cancelled"
        assert lease.observation_id != old
        assert not receive_visual_playback(s, {"intent_id": "old", "phase": "started"})
        assert (await frame(c))["profile"] == "friend"
        s.vision_cancel_avatar.assert_awaited_once_with(("hotaru", 1), "old")
        events = [a.args[0] for a in s.vision_attention_broadcast.await_args_list]
        assert len({e["observation_id"] for e in events}) == 1
        assert [e["state"] for e in events] == ["lost", "sample", "lost", "sample"]
        await c.delete("lease")


@pytest.mark.asyncio
async def test_bad_friend_key_does_not_disable_offline_preview_or_self(camera, monkeypatch):
    original = vision_face.load_template

    def fail_friend(role):
        if role.endswith(":friend"):
            raise ValueError("fixture")
        return original(role)

    monkeypatch.setattr(vision_face, "load_template", fail_friend)
    async with client(camera) as c:
        status = (await c.get("status")).json()
        assert status["unreadable"] == ["friend"] and status["enrolled"]
        assert status["reactions"]["cat"]["performance"] == "surprise"
        await start(c, camera.state, "mode=observe")
        await c.delete("lease")


@pytest.mark.asyncio
async def test_cancelled_keychain_delete_does_not_unlock_inflight_writer(camera, monkeypatch):
    entered, release = threading.Event(), threading.Event()
    original = vision_face.delete_template

    def delayed_delete(key):
        entered.set()
        assert release.wait(3)
        original(key)

    monkeypatch.setattr(vision_face, "delete_template", delayed_delete)
    async with client(camera) as c:
        task = asyncio.create_task(c.delete("template?revision=1&profile=friend"))
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            assert (await c.post("start?mode=observe&revision=1")).status_code == 409
            assert (await c.delete("template?revision=1")).status_code == 409
            pending = camera.state.face_template_write
        finally:
            release.set()
        await pending
        assert list(camera.state.store) == ["hotaru"]
        await start(c, camera.state, "mode=observe")
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", ["cancel", "overlap"])
async def test_friend_cannot_consume_previous_persons_object_during_lost_broadcast(
    camera, interrupt
):
    entered, release = asyncio.Event(), asyncio.Event()

    async def broadcast(event):
        if event["state"] == "lost":
            entered.set()
            await release.wait()

    s = camera.state
    async with client(camera) as c:
        lease = await start(c, s, "mode=observe&familiar=true&objects=true&greet=true&follow=true")
        lease.models.attention = {"x": -0.2, "y": 0.1, "confidence": 0.9}
        scene = lease.objects
        scene.detector = SimpleNamespace(locate=lambda jpeg: None)
        scene.sampled_at = time.monotonic()
        await frame(c)
        assert (await frame(c))["profile"] == "self"
        # 本人的杯子已连续确认，等待下一帧消费。熟人两帧均空手。
        scene.pending = vision_objects.ObjectDetection("cup", 0.6, 0.5, 0.95)
        scene.stage, scene.label, scene.sampled_at = "confirmed", "cup", time.monotonic()
        lease.models.inspect = lambda jpeg, match: ("visible", FRIEND)
        s.vision_attention_broadcast = broadcast
        first = asyncio.create_task(c.post("frame", content=b"fixture"))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            if interrupt == "cancel":
                first.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await first
            second = await asyncio.wait_for(frame(c), 1)
            release.set()
            if interrupt == "overlap":
                assert (await first).status_code in {200, 409}
            if second["state"] == "busy":
                second = await frame(c)
            assert second["profile"] == "friend"
            assert "attention" not in second
            assert not second["object"]["label"] and scene.pending is None
            s.out.assert_not_awaited()
        finally:
            release.set()
            await asyncio.gather(first, return_exceptions=True)
            await c.delete("lease")


@pytest.mark.asyncio
async def test_person_recheck_hint_does_not_relax_object_or_identity_checks(camera, monkeypatch):
    now = time.monotonic()
    monkeypatch.setattr(vision_scene, "time", SimpleNamespace(monotonic=lambda: now))
    s = camera.state
    s.face_lease = lease = FaceLease(("hotaru", 1), "observe", present=True)
    seen = []
    detector = SimpleNamespace(locate=lambda _: seen.append(now) or CUP)
    monkeypatch.setattr(vision_scene, "ObjectDetector", lambda model: detector)
    lease.objects = scene = vision_scene.ObjectObservation()

    async def frame_at(dt, *, verified=True, busy=False):
        nonlocal now
        now += dt
        report, item, _ = scene.step(
            s, lease, bytearray(), now, verified=verified, busy=busy,
        )
        if s.object_job:
            await s.object_job
        return report, item

    first, item = await frame_at(0)
    assert first["recheck"] and not first.get("verify_person") and item is None
    early, item = await frame_at(.085)
    assert early["recheck"] and not early.get("verify_person") and len(seen) == 1
    assert item is None and scene.pending is None
    second, item = await frame_at(.04)
    assert second["verify_person"] and item is None and len(seen) == 2
    assert scene.pending == CUP
    interrupted, item = await frame_at(.05, verified=False)
    assert item is None and not interrupted.get("verify_person") and scene.pending is None
    assert len(seen) == 2
    await frame_at(.5)
    await frame_at(.125)
    assert scene.pending == CUP
    paused, item = await frame_at(.05, busy=True)
    assert item is None and not paused.get("verify_person") and scene.pending is None
    await frame_at(.5)
    await frame_at(.125)
    stable, item = await frame_at(.05)
    assert item == CUP and stable["stage"] == "confirmed" and len(seen) == 6
    assert not stable.get("verify_person")


@pytest.mark.asyncio
async def test_scene_change_only_accelerates_sampling_and_same_label_must_stay_nearby(
    camera, monkeypatch
):
    from yuiro.vision_objects import ObjectDetection

    now = time.monotonic()
    monkeypatch.setattr(vision_scene, "time", SimpleNamespace(monotonic=lambda: now))
    s = camera.state
    s.face_lease = lease = FaceLease(("hotaru", 1), "observe", present=True)
    lease.objects = scene = vision_scene.ObjectObservation()
    left = ObjectDetection("cup", -0.7, 0.3, 0.91)
    right = ObjectDetection("cup", 0.7, 0.3, 0.95)
    detections = iter([None, left, right, right])
    detector = SimpleNamespace(locate=lambda _: next(detections))
    monkeypatch.setattr(vision_scene, "ObjectDetector", lambda model: detector)

    async def sample(dt, luminance, *, busy=False):
        nonlocal now
        now += dt
        report, item, _ = scene.step(
            s, lease, bytearray(), now, verified=True, busy=busy,
            histogram=(luminance, 1 - luminance),
        )
        if s.object_job:
            await s.object_job
        return report.get("recheck", False), item

    assert await sample(0, 0.5) == (True, None)
    first = scene.sampled_at
    assert await sample(0.2, 0.51) == (False, None)
    assert scene.sampled_at == first
    assert await sample(0.125, 0.75) == (True, None)
    assert scene.detection == left and scene.pending is None
    assert await sample(0.125, 0.75) == (True, None)
    assert scene.detection == right and scene.pending is None
    assert await sample(0.125, 0.75) == (True, None)
    assert scene.pending == right
    last = scene.sampled_at
    assert await sample(0.125, 0.5) == (False, right)
    assert await sample(0.125, 0.75) == (False, None)
    assert scene.sampled_at == last  # 亮度闪烁不连续加速
    assert await sample(0.2, 0.5, busy=True) == (False, None)
    assert scene.histogram is None and scene.label is None


@pytest.mark.asyncio
@pytest.mark.parametrize("condition", ["ok", "no_follow", "no_geometry", "stale", "shadow"])
async def test_object_focus_is_gated_by_live_observation_and_never_carries_identity(
    camera, condition
):
    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    flags = ("mode=observe&objects=true&greet=" + ("false" if condition == "shadow" else "true")
             + "&follow=" + ("false" if condition == "no_follow" else "true"))
    async with client(camera) as c:
        lease = await start(c, s, flags)
        scene = lease.objects
        scene.detector = SimpleNamespace(locate=lambda jpeg: None)
        scene.sampled_at = time.monotonic()
        if condition != "no_geometry":
            lease.models.attention = {"x": 0.2, "y": 0.1, "confidence": 0.9}
        await frame(c)
        await frame(c)
        scene.stage = "confirmed"
        scene.pending = vision_objects.ObjectDetection("cup", 0.6, 0.4, 0.95)
        if condition == "stale":
            scene.sampled_at -= 0.9
        result = await frame(c)
        assert "lines" not in result
        if condition == "stale":
            assert result["attention"]["code"] == "stale"
            s.out.assert_not_awaited()
        elif condition == "shadow":
            assert result["attention"]["mode"] == "shadow"
            s.out.assert_not_awaited()
        else:
            s.out.assert_awaited_once()
            payload = s.out.await_args.args[0]
            if condition == "ok":
                assert payload["object_focus"] == {
                    "observation_id": lease.attention_id,
                    "sequence": lease.attention_sequence, "x": 0.6, "y": 0.4,
                }
            else:
                assert "object_focus" not in payload
        await c.delete("lease")
        if task := getattr(s, "object_job", None):
            await task


@pytest.mark.asyncio
@pytest.mark.parametrize("changed", ["seq", "observation", "follow", "busy", "expired"])
async def test_object_focus_rechecked_before_avatar_delivery(camera, changed):
    from yuiro.vision import broadcast_visual_intent

    s = camera.state
    s.face_lease = lease = FaceLease(("hotaru", 1), "observe", present=True, greet=True, follow=True)
    lease.attention_sequence = 5
    s.avatar = AvatarRuntime()
    focus = (lease.attention_id, 5, 0.2, 0.6)
    await _face_attention(s, lease, lambda: True, time.monotonic(), item="cat", focus=focus)
    payload = s.out.await_args.args[0]
    if changed == "seq":
        lease.attention_sequence += 1
    elif changed == "observation":
        lease.attention_id = "new"
    elif changed == "follow":
        lease.follow = False
    elif changed == "expired":
        payload["observation_deadline"] = time.monotonic()
    push = AsyncMock()
    await broadcast_visual_intent(s, payload, push, lambda: changed == "busy")
    push.assert_not_awaited()
    assert lease.feedback is None


MOVING_QUERY = "mode=observe&familiar=true&objects=true&greet=true&follow=true"
CUP = vision_objects.ObjectDetection("cup", 0.5, 0.3, 0.95)
MOVED = vision_objects.ObjectDetection("cup", 0.24, 0.1, 0.92)


async def queue_object(c, s, *, moving=True):
    """经连续命中、Presence 与 Avatar 真实交付路径排期，不提前伪造起播。"""
    from yuiro.vision import broadcast_visual_intent

    s.vision_attention_broadcast = AsyncMock()
    s.desktop = AsyncMock(return_value=1)
    s.avatar = AvatarRuntime()
    s.app_config.language = SimpleNamespace(display_language="zh", speak_language="auto")

    async def deliver(payload):
        await broadcast_visual_intent(s, payload, s.desktop, s.vision_interaction_busy)

    s.out.side_effect = deliver
    lease = await start(c, s, MOVING_QUERY + ("&follow_objects=true" if moving else ""))
    lease.models.attention = {"x": -0.3, "y": 0.1, "confidence": 0.9}

    def inspect(jpeg, match, lines=None):
        if lines is not None:
            lines["face"] = [[0.35, 0.55]]
        return "visible", ME

    lease.models.inspect = inspect
    scene = lease.objects
    scene.detector = SimpleNamespace(locate=lambda jpeg: CUP)
    await frame(c)
    for _ in range(2):
        scene.sampled_at -= 0.125
        assert "attention" not in await frame(c)
        if s.object_job:
            await s.object_job
    assert scene.pending == CUP
    response = await frame(c)
    assert response["attention"]["event"] == "object"
    assert response["playback"]["phase"] == "queued"
    assert not scene.pursuit and scene.pending is None
    s.desktop.assert_awaited_once()
    focus = s.desktop.await_args.args[0]["object_focus"]
    assert focus.get("moving", False) is moving
    if moving:
        assert response["object"]["recheck"]
    return lease


def playback(s, phase="started", **fields):
    from yuiro.vision import receive_visual_playback

    return receive_visual_playback(
        s,
        {
            "intent_id": s.face_lease.feedback["intent_id"],
            "phase": phase,
            "duration_ms": 1550,
            "focus_ms": 700,
            **fields,
        },
    )


def object_updates(s):
    return [
        call.args[0]
        for call in s.vision_attention_broadcast.await_args_list
        if call.args[0]["type"] == "vision:object_update"
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "condition",
    ["off", "old_client", "rejected", "expired", "advanced", "late", "oversized", "bool"],
)
async def test_pursuit_requires_opt_in_and_timely_start_receipt(camera, condition):
    s = camera.state
    async with client(camera) as c:
        lease = await queue_object(c, s, moving=condition != "off")
        if condition == "expired":
            lease.feedback["deadline"] = time.monotonic()
        elif condition == "advanced":
            await frame(c)
        elif condition == "late":
            lease.feedback["queued_at"] -= 0.8
        if condition == "old_client":
            from yuiro.vision import receive_visual_playback

            assert receive_visual_playback(
                s, {"intent_id": lease.feedback["intent_id"], "phase": "started"}
            )
        else:
            focus_ms = {"oversized": 1001, "bool": True}.get(condition, 700)
            assert playback(
                s, "rejected" if condition == "rejected" else "started", focus_ms=focus_ms
            )
        assert lease.objects.pursuit is None
        assert not (await frame(c))["object"].get("tracking")
        assert not object_updates(s)
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("loss", ["two_misses", "wrong_class", "same_class_jump"])
async def test_pursuit_moves_only_the_original_target_and_does_not_rearm(camera, loss):
    s = camera.state
    async with client(camera) as c:
        lease = await queue_object(c, s)
        scene = lease.objects
        assert not playback(s, intent_id="wrong") and scene.pursuit is None
        assert playback(s) and not playback(s)
        assert scene.pursuit.until == pytest.approx(
            lease.feedback["queued_at"] + 0.7, abs=1e-5, rel=0
        )
        cooldowns = scene.track.cooldowns.copy()

        async def move(target):
            scene.detector.locate = lambda jpeg: target
            scene.sampled_at -= 0.125
            response = await c.post("frame?lines=true", content=b"fixture")
            response.raise_for_status()
            result = response.json()
            assert result["object"]["tracking"] and result["object"]["recheck"]
            assert "attention" not in result
            if s.object_job:
                await s.object_job
            return result["lines"]["object_center"]

        await move(None)
        assert not object_updates(s)
        assert await move(MOVED) == pytest.approx([0.75, 0.65])
        (update,) = object_updates(s)
        assert update == {
            "type": "vision:object_update",
            "state": "sample",
            "intent_id": lease.feedback["intent_id"],
            "observation_id": lease.attention_id,
            "character_id": "hotaru",
            "character_revision": 1,
            "sequence": lease.attention_sequence,
            "x": MOVED.x,
            "y": MOVED.y,
            "sampled_ms": update["sampled_ms"],
            "valid_until_ms": update["sampled_ms"] + vision_scene.UPDATE_TTL_MS,
        }
        if loss == "two_misses":
            assert await move(None) == pytest.approx([0.62, 0.55])
            assert len(object_updates(s)) == 1
            await move(None)
        else:
            target = vision_objects.ObjectDetection(
                "dog" if loss == "wrong_class" else "cup",
                MOVED.x if loss == "wrong_class" else -0.8,
                MOVED.y,
                0.9,
            )
            assert await move(target) == pytest.approx([0.62, 0.55])
        _, lost = object_updates(s)
        assert lost["state"] == "lost" and not ({"x", "y", "label"} & lost.keys())
        assert lost["intent_id"] == update["intent_id"] and lost["sequence"] > update["sequence"]
        assert scene.pursuit is None and scene.pending is None
        assert scene.label is None and scene.detection is None
        assert scene.track.cooldowns == cooldowns and scene.track.latched == "cup"
        assert not playback(s)
        assert not (await frame(c))["object"].get("tracking")
        s.out.assert_awaited_once()
        s.desktop.assert_awaited_once()
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "interrupt",
    [
        "swap",
        "geometry",
        "busy",
        "busy_during_inference",
        "stop",
        "role",
        "switching",
        "lease_expired",
        "expired",
        "slow",
        "new_frame",
        "finished",
        "cancelled",
        "replacement",
        "broadcast_error",
        "no_desktop",
    ],
)
async def test_inflight_pursuit_never_blocks_face_or_updates_a_stale_intent(
    camera, monkeypatch, interrupt
):
    entered, release = threading.Event(), threading.Event()
    calls = []

    def delayed(jpeg):
        calls.append(1)
        entered.set()
        assert release.wait(3)
        return MOVED

    s = camera.state
    async with client(camera) as c:
        lease = await queue_object(c, s)
        scene = lease.objects
        assert playback(s)
        pursuit = scene.pursuit
        scene.detector.locate = delayed
        scene.sampled_at -= 0.125
        assert (await asyncio.wait_for(frame(c), 1))["object"]["tracking"]
        job = s.object_job
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            if interrupt == "swap":
                lease.models.inspect = lambda jpeg, match: ("visible", FRIEND)
                assert (await frame(c))["state"] == "confirming"
                assert (await frame(c))["profile"] == "friend"
            elif interrupt == "geometry":
                lease.models.attention = None
                assert not (await frame(c))["object"].get("tracking")
            elif interrupt == "busy":
                s.vision_interaction_busy = lambda: True
                assert (await frame(c))["object"]["stage"] == "paused"
                s.vision_interaction_busy = lambda: False
            elif interrupt == "busy_during_inference":
                s.vision_interaction_busy = lambda: True
            elif interrupt == "stop":
                await c.delete("lease")
                assert s.face_lease is None
            elif interrupt == "role":
                s.characters.revision += 1
            elif interrupt == "switching":
                s.characters.switching = True
            elif interrupt == "lease_expired":
                lease.expires = time.monotonic()
            elif interrupt == "expired":
                pursuit.until = time.monotonic()
            elif interrupt == "slow":
                late = scene.sampled_at + vision_scene.UPDATE_TTL_MS / 1000 + 0.001
                monkeypatch.setattr(
                    vision_scene, "time", SimpleNamespace(monotonic=lambda: late, time=time.time)
                )
            elif interrupt == "new_frame":
                scene.sampled_at -= 0.125
                assert (await asyncio.wait_for(frame(c), 1))["object"]["tracking"]
            elif interrupt in {"finished", "cancelled"}:
                assert playback(s, interrupt)
                assert scene.pursuit is None
            elif interrupt == "replacement":
                lease.feedback = {**lease.feedback, "intent_id": "next"}
            elif interrupt == "broadcast_error":
                s.vision_attention_broadcast.side_effect = OSError("offline")
            elif interrupt == "no_desktop":
                s.vision_attention_broadcast.return_value = 0
            assert s.object_job is job and len(calls) == 1
        finally:
            release.set()
            await asyncio.wait_for(job, 1)
        assert s.object_job is None and scene.pending is None
        if interrupt in {"broadcast_error", "no_desktop"}:
            assert scene.pursuit is None and scene.stage != "unavailable"
            assert scene.detector is not None
            # 桌面连接恢复后，下一帧也不能重新启动被中断的表演。
            s.vision_attention_broadcast.side_effect = None
            s.vision_attention_broadcast.return_value = 1
            assert not (await frame(c))["object"].get("tracking")
        else:
            assert not object_updates(s) and pursuit.target == CUP
        s.out.assert_awaited_once()
        s.desktop.assert_awaited_once()
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("available", ["nano", "tiny"])
async def test_object_model_status_defaults_and_optional_selection(camera, monkeypatch, available):
    s = camera.state
    loaded = []

    def detector(model):
        loaded.append(model)
        return SimpleNamespace(locate=lambda jpeg: None)

    monkeypatch.setattr(vision_scene, "ObjectDetector", detector)
    monkeypatch.setattr(vision_objects, "objects_ready", lambda model: model == available)
    async with client(camera) as c:
        endpoint = "start?revision=1&mode=observe&objects=true"
        assert (await c.post(endpoint + "&object_model=other")).status_code == 422
        status = (await c.get("status")).json()
        assert status["objects_ready"] == (available == "nano")
        assert status["object_models"] == [available]
        unavailable = "" if available == "tiny" else "&object_model=tiny"
        assert (await c.post(endpoint + unavailable)).status_code == 503
        flags = "mode=observe&objects=true&follow_objects=true"
        if available == "tiny":
            flags += "&object_model=tiny&follow=true"
        else:
            flags += "&greet=true"
        lease = await start(c, s, flags)
        assert lease.objects.model == available and not lease.objects.follow_movement
        await frame(c)
        assert loaded == []
        await frame(c)
        if s.object_job:
            await s.object_job
        assert loaded == [available]
        await c.delete("lease")

@pytest.mark.asyncio
@pytest.mark.parametrize("language,index", [("zh", 0), ("en", 2), ("ja", 3)])
async def test_closed_camera_preview_matches_localized_live_reactions(camera, language, index):
    from yuiro.vision_reactions import greeting_outputs, visual_reaction

    config = camera.state.app_config
    config.language = SimpleNamespace(display_language=language, speak_language="auto")
    camera.state.store.clear()
    async with client(camera) as c:
        status = (await c.get("status")).json()
    assert not status["enrolled"] and not status["friend_enrolled"]
    assert set(status["reactions"]) == {"self", "friend", *OBJECT_REACTIONS}
    assert set(OBJECT_REACTIONS) == set(FRIEND_OBJECT_REACTIONS) == set(status["friend_objects"])
    for item, base in OBJECT_REACTIONS.items():
        alternate = FRIEND_OBJECT_REACTIONS[item]
        assert base[index] != alternate[index] and base[1] != alternate[1]
        for profile, card, key in (
            ("self", base, "reactions"), ("friend", alternate, "friend_objects")
        ):
            live = visual_reaction(profile, item, waved=False)
            caption, _, localized = greeting_outputs(live["text"], config.language)
            assert localized and caption == card[index]
            assert status[key][item] == {"text": caption, "performance": live["performance"]}
    assert getattr(camera.state, "face_lease", None) is None


PAIR_QUERY = "mode=observe&familiar=true&follow=true&pair_attention=true&greet=true"


def pair_inspect(jpeg, match, **options):
    from yuiro.vision_pair import PairFace

    if not options.get("pair_templates"):
        return "multiple", None
    assert match and tuple(map(len, options["pair_templates"])) == (1, 1)
    return "pair", (PairFace((.1, .2, .25, .3), .95), PairFace((.6, .3, .3, .4), .92))


@pytest.mark.asyncio
async def test_pair_is_opt_in_gaze_only_and_respects_busy(camera):
    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        assert (await c.get("status")).json()["pair_attention"]
        for options in ("mode=enroll&familiar=true&follow=true",
                        "mode=observe&follow=true", "mode=observe&familiar=true"):
            resp = await c.post(f"start?revision=1&pair_attention=true&{options}")
            assert resp.status_code == 422
        single = await start(c, s, "mode=observe&familiar=true&follow=true")
        single.models.inspect = pair_inspect
        assert (await frame(c))["state"] == "multiple"
        await c.delete("lease")
        lease = await start(c, s, PAIR_QUERY + "&objects=true&nod=true&voice=true")
        lease.models.inspect = pair_inspect
        lease.present = True
        lease.candidate = "friend"
        lease.speech_task = asyncio.create_task(asyncio.sleep(10))
        lease.objects.stage = "confirmed"
        lease.objects.label = "cup"
        assert (await frame(c))["state"] == "pair_confirming"
        assert s.vision_attention_broadcast.await_args.args[0]["state"] == "lost"
        await asyncio.sleep(0)
        assert lease.speech_task.cancelled()
        assert not lease.present and not lease.profile and not lease.armed
        data = (await c.post("frame?lines=true", content=b"fixture")).json()
        assert data["focus"] == "self" and data["state"] == "pair"
        assert data["lines"]["pair_target"] == 0 and len(data["lines"]["pair_boxes"]) == 2
        assert "profile" not in data and "attention" not in data
        assert data["object"]["stage"] == "waiting_face" and not data["object"]["label"]
        assert not getattr(s, "object_job", None)
        event = s.vision_attention_broadcast.await_args.args[0]
        assert event["x"] < 0 and event["state"] == "sample"
        assert 0 < event["valid_until_ms"] - event["sent_ms"] <= 550
        assert set(event) == {"type", "character_id", "character_revision", "observation_id",
                              "sequence", "state", "sent_ms", "valid_until_ms",
                              "x", "y", "confidence"}
        assert "lines" not in await frame(c)
        s.vision_interaction_busy = lambda: True
        assert (await frame(c))["interaction_busy"]
        assert s.vision_attention_broadcast.await_args.args[0]["state"] == "lost"
        assert lease.pair.last is None
        s.vision_interaction_busy = lambda: False
        assert (await frame(c))["state"] == "pair_confirming"
        assert (await frame(c))["focus"] == "friend"
        s.out.assert_not_awaited()
        lease.models.inspect = lambda *a, **kw: ("visible", ME)
        assert (await frame(c))["state"] == "confirming"
        assert lease.pair.last is None
        await c.delete("lease")
        assert lease.pair is None


@pytest.mark.asyncio
@pytest.mark.parametrize("interrupt", ["busy", "stop", "switch"])
async def test_pair_no_late_publication(camera, interrupt):
    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    entered, resume = threading.Event(), threading.Event()

    def blocked(*args, **kwargs):
        entered.set()
        assert resume.wait(3)
        return pair_inspect(*args, **kwargs)

    async with client(camera) as c:
        lease = await start(c, s, PAIR_QUERY)
        lease.models.inspect = pair_inspect
        assert (await frame(c))["state"] == "pair_confirming"
        lease.models.inspect = blocked
        task = asyncio.create_task(c.post("frame", content=b"fixture"))
        try:
            assert await asyncio.to_thread(entered.wait, 2)
            if interrupt == "busy":
                s.vision_interaction_busy = lambda: True
            elif interrupt == "switch":
                s.characters.revision += 1
            else:
                assert (await c.delete("lease")).is_success
        finally:
            resume.set()
        result = await task
        if interrupt == "busy":
            assert result.json()["interaction_busy"] and "focus" not in result.json()
            assert lease.pair.last is None
        else:
            assert result.status_code == 409
        assert all(call.args[0]["state"] != "sample"
                   for call in s.vision_attention_broadcast.await_args_list)


@pytest.mark.asyncio
async def test_pair_slow_frame_forces_fresh_confirmation(camera, monkeypatch):
    from yuiro import vision_pair

    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        lease = await start(c, s, PAIR_QUERY)
        lease.models.inspect = pair_inspect
        assert (await frame(c))["state"] == "pair_confirming"
        assert (await frame(c))["state"] == "pair"
        with monkeypatch.context() as patch:
            patch.setattr(vision_pair, "MAX_INFERENCE", 0)
            assert (await frame(c))["state"] == "stale"
        assert lease.pair.last is None
        assert s.vision_attention_broadcast.await_args.args[0]["state"] == "lost"
        assert (await frame(c))["state"] == "pair_confirming"
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("shared", [False, True])
async def test_listening_pair_only_routes_current_target(camera, monkeypatch, shared):
    from yuiro import vision

    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    s.vision_listening_attention = AsyncMock()
    scope = ("sid", 4, "segment")
    s.vision_listener = lambda: scope
    s.vision_interaction_busy = lambda: True
    query = PAIR_QUERY + f"&speaker_attention=true&objects=true&nod=true&pair_objects={shared}"
    async with client(camera) as c:
        assert (await c.post("start?revision=1&mode=observe&speaker_attention=true")).status_code == 422
        monkeypatch.setattr(vision, "speaker_ready", lambda: False)
        assert (await c.post("start?revision=1&" + query)).status_code == 503
        monkeypatch.setattr(vision, "speaker_ready", lambda: True)
        monkeypatch.setattr(vision, "MouthMeter", object)
        assert (await c.get("status")).json()["speaker_ready"]
        lease = await start(c, s, query)
        values = iter([.01, .15, .02, .15])

        def inspect(jpeg, match, **kwargs):
            assert kwargs["mouth"] is lease.mouth
            return "pair_motion", (pair_inspect(jpeg, match, **kwargs)[1], (next(values), .01))

        lease.models.inspect = inspect
        if shared:
            lease.objects.in_pair = True
            lease.objects.glance_label = "cup"
            lease.objects.glance_until = time.monotonic() + .5
        for _ in range(2):
            row = await frame(c)
            assert not lease.objects.in_pair and not lease.objects.glance_label
            assert row["state"] == "listening_pair" and "focus" not in row
            assert row["speaker_tracking"] and row["interaction_busy"]
            assert row["nod_stage"] == "paused"
            await asyncio.sleep(.06)
        row = await frame(c)
        assert row["state"] == "pair" and row["focus"] == "self"
        assert "lines" not in row and "profile" not in row and "attention" not in row
        assert not getattr(s, "object_job", None)
        s.vision_listening_attention.assert_awaited_once()
        owner, event = s.vision_listening_attention.await_args.args
        assert owner == scope and event["x"] < 0
        assert event["listening"] == {"generation": 4, "speech_id": "segment"}
        assert 0 < event["valid_until_ms"] - event["sent_ms"] <= 320
        assert not {"focus", "profile", "box", "lines", "session_id"} & set(event)
        assert all(a.args[0]["state"] == "lost"
                   for a in s.vision_attention_broadcast.await_args_list)
        # 推理完成之前发生换代，不得将现有判断转交给下一轮。
        old = scope

        def interrupted(*args, **kwargs):
            nonlocal scope
            scope = ("sid", 5, "segment")
            return inspect(*args, **kwargs)

        lease.models.inspect = interrupted
        assert (await frame(c))["state"] == "multiple"
        assert old != scope and lease.speaker.scope is None and lease.pair.last is None
        s.vision_listening_attention.assert_awaited_once()
        await c.delete("lease")
        assert lease.speaker is lease.mouth is None
        s.out.assert_not_awaited()


@pytest.mark.asyncio
async def test_slow_speaker_measurement_does_not_extend_attention(camera, monkeypatch):
    from yuiro import vision

    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    s.vision_listening_attention = AsyncMock()
    s.vision_listener = lambda: ("demo", 1, "speaking")
    s.vision_interaction_busy = lambda: True
    monkeypatch.setattr(vision, "speaker_ready", lambda: True)
    monkeypatch.setattr(vision, "MouthMeter", object)
    async with client(camera) as c:
        lease = await start(c, s, PAIR_QUERY + "&speaker_attention=true")

        def slow(*args, **kwargs):
            time.sleep(.18)
            return "pair_motion", (pair_inspect(*args, **kwargs)[1], (.01, .18))

        lease.models.inspect = slow
        row = await frame(c)
        assert row["elapsed_ms"] > 160 and "speaker_tracking" not in row
        assert not lease.speaker.history and lease.pair.last is None
        assert s.vision_attention_broadcast.await_args.args[0]["state"] == "lost"
        s.vision_listening_attention.assert_not_awaited()
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["cup", "cat", "outside", "high", "busy", "stale", "solo", "off"])
async def test_pair_glance_needs_separate_consent_and_never_enters_presence(camera, case):
    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        for query in (PAIR_QUERY, "mode=observe&objects=true"):
            assert (await c.post(f"start?revision=1&{query}&pair_objects=true")).status_code == 422
        query = PAIR_QUERY + "&objects=true&voice=true&follow_objects=true"
        lease = await start(c, s, query if case == "off" else query + "&pair_objects=true")
        lease.models.inspect = pair_inspect
        obj = lease.objects
        item = vision_objects.ObjectDetection(
            "cat" if case == "cat" else "cup",
            .85 if case == "outside" else 0, -.4 if case == "high" else .55, .8,
        )
        obj.detector = SimpleNamespace(locate=lambda _: item)
        assert (await frame(c))["state"] == "pair_confirming"
        assert (await frame(c))["focus"] == "friend"
        assert not obj.in_pair
        lease.pair.since -= 2
        for _ in range(2):
            obj.sampled_at -= .2
            assert (await frame(c))["focus"] == "self"
            if task := getattr(s, "object_job", None):
                await task
        if case in {"outside", "high", "off"}:
            assert not obj.pending
        else:
            assert obj.pending is item
        if case == "busy":
            s.vision_interaction_busy = lambda: True
        elif case == "stale":
            obj.sampled_at -= .5
        elif case == "solo":
            lease.models.inspect = lambda *a, **kw: ("visible", ME)
        data = (await c.post("frame?lines=true", content=b"sample")).json()
        if case in {"cup", "cat"}:
            assert data["focus"] == "object" and "pair_target" not in data["lines"]
            assert data["lines"]["object_center"] == [.5, .775]
            event = s.vision_attention_broadcast.await_args.args[0]
            assert event["x"] == 0 and event["y"] == .55
            assert not {"profile", "label", "focus"}.intersection(event)
            assert 0 < event["valid_until_ms"] - event["sent_ms"] <= 550
            obj.glance_until = 0
            assert (await frame(c))["focus"] == "self"
        else:
            assert data.get("focus") != "object"
        assert not lease.present and "attention" not in data and not lease.feedback
        s.out.assert_not_awaited()
        await c.delete("lease")
        if task := getattr(s, "object_job", None):
            await task


@pytest.mark.asyncio
async def test_late_pair_item_discarded_after_loss(camera):
    s = camera.state
    entered, release = threading.Event(), threading.Event()

    def detect(_):
        entered.set()
        release.wait(2)
        return vision_objects.ObjectDetection("cat", 0, .5, .9)

    async with client(camera) as c:
        lease = await start(c, s, PAIR_QUERY + "&objects=true&pair_objects=true")
        lease.models.inspect = pair_inspect
        obj = lease.objects
        obj.detector = SimpleNamespace(locate=detect)
        await frame(c)
        await frame(c)
        lease.pair.since -= 2
        try:
            assert (await frame(c))["focus"] == "self"
            assert await asyncio.to_thread(entered.wait, 1)
            job = s.object_job
            lease.models.inspect = lambda *a, **kw: ("multiple", None)
            assert (await frame(c))["state"] == "multiple"
            assert not obj.in_pair
        finally:
            release.set()
        await job
        assert not obj.pending and not obj.detection and not obj.track.previous
        await c.delete("lease")


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["removed", "stall", "busy", "jump", "same"])
async def test_pair_glance_recheck_and_expiry(camera, mode):
    """只更新同一场景的新目标，进入语音、定位超时和物品消失时不续期。"""
    state = camera.state
    state.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        lease = await start(c, state, PAIR_QUERY + "&objects=true&pair_objects=true")
        lease.models.inspect = pair_inspect
        lease.models.scene_histogram = (1., 0.)
        obj = lease.objects
        old = vision_objects.ObjectDetection("cup", -.23, .65, .9)
        obj.detector = SimpleNamespace(locate=lambda _: old)
        await frame(c)
        await frame(c)
        lease.pair.since -= 2
        for _ in range(2):
            obj.sampled_at -= .15
            await frame(c)
            if job := getattr(state, "object_job", None):
                await job
        seen = await frame(c)
        assert seen["focus"] == "object" and seen["object"]["recheck"]
        until = obj.glance_until
        event = state.vision_attention_broadcast.await_args.args[0]
        assert 0 < event["valid_until_ms"] - event["sent_ms"] <= 380
        # 未满常规的 400 ms，且上一轮刚做过画面变化复核。
        obj.sampled_at -= .15
        obj.last_change = time.monotonic()
        lease.models.scene_histogram = (0., 1.)
        if mode == "stall":
            obj.located_at -= .4
        elif mode == "busy":
            state.vision_interaction_busy = lambda: True
        elif mode == "jump":
            obj.detector = SimpleNamespace(
                locate=lambda _: vision_objects.ObjectDetection("cup", .25, .65, .9)
            )
        elif mode == "removed":
            obj.detector = SimpleNamespace(locate=lambda _: None)
        row = await frame(c)
        if job := getattr(state, "object_job", None):
            await job
        if mode in {"busy", "stall"}:
            assert row.get("focus") != "object"
        else:
            assert row["object"]["verify_person"] and row["object"]["recheck"]
        last = await frame(c)
        if mode == "same":
            assert last["focus"] == "object"
            assert obj.glance_until == until
        else:
            assert last.get("focus") != "object"
            assert obj.glance_label is None
        state.out.assert_not_awaited()
        await c.delete("lease")
        if job := getattr(state, "object_job", None):
            await job


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "right", "left_after_swap", "center", "drift", "stale", "single_sample", "late", "missing",
    "busy", "exchange", "changed_at_end", "changed_in_cooldown",
])
async def test_pair_looks_back_only_after_stable_side(camera, case):
    """短看结束时按本人和熟人的当前坐标回看。任何歧义都不能留下一个迟到的方向。"""
    state = camera.state
    state.vision_attention_broadcast = AsyncMock()
    async with client(camera) as c:
        lease = await start(c, state, PAIR_QUERY + "&objects=true&pair_objects=true")
        obj = lease.objects
        swapped = case == "left_after_swap"

        def inspect(*args, **kwargs):
            status, pair = pair_inspect(*args, **kwargs)
            return status, pair[::-1] if swapped else pair

        lease.models.inspect = inspect
        lease.models.scene_histogram = (1., 0.)
        x = -.30 if swapped else (0 if case == "center" else .24)
        item = vision_objects.ObjectDetection("cup", x, .65, .9)
        obj.detector = SimpleNamespace(locate=lambda _: item)
        await frame(c)
        await frame(c)
        lease.pair.since -= 2
        for _ in range(2):
            obj.sampled_at -= .2
            assert (await frame(c))["focus"] == "self"
            await state.object_job
        assert (await frame(c))["focus"] == "object"
        if case == "drift":
            obj.detection = vision_objects.ObjectDetection("cup", 0, .65, .9)
            assert (await frame(c))["focus"] == "object"
            obj.detection = item

        # 推进短看的相对时间。最后一张必须仍有新的物品定位和双人匹配。
        now = time.monotonic()
        obj.glance_from = now - .74
        obj.glance_until = now + .01
        obj.located_at = now - .12
        if case == "single_sample":
            obj.glance_from = obj.located_at
        elif case == "stale":
            obj.located_at = now - .41
        elif case == "late":
            obj.glance_until = now - .20
        elif case == "missing":
            obj.detection = None
        elif case == "busy":
            state.vision_interaction_busy = lambda: True
        elif case == "exchange":
            swapped = True
        elif case == "changed_at_end":
            lease.models.scene_histogram = (0., 1.)
            obj.sampled_at -= .15
        elif case == "changed_in_cooldown":
            lease.models.scene_histogram = (0., 1.)
            obj.last_change = now
            obj.glance_until = now - .01
        row = (await c.post("frame?lines=true", content=b"sample")).json()
        if job := getattr(state, "object_job", None):
            await job
        assert obj.return_target is None
        if case in {"exchange", "busy"}:
            assert not row.get("focus") and not obj.in_pair
            assert state.vision_attention_broadcast.await_args.args[0]["state"] == "lost"
        else:
            expected = int(case in {"right", "left_after_swap"})
            assert row["lines"]["pair_target"] == expected == lease.pair.target
            assert row["focus"] == (await frame(c))["focus"] == ("friend" if expected else "self")
            event = state.vision_attention_broadcast.await_args.args[0]
            assert (event["x"] < 0) == (not expected or swapped)
            assert not {"profile", "label", "focus"}.intersection(event)
        assert not lease.present and not lease.feedback
        state.out.assert_not_awaited()
        await c.delete("lease")


@pytest.mark.asyncio
async def test_lift_requires_separate_permission(camera, monkeypatch):
    from yuiro import vision_gesture

    monkeypatch.setattr(vision_gesture, "wave_ready", lambda: True)
    query = MOVING_QUERY + "&follow_objects=true&lift_objects=true"
    async with client(camera) as c:
        assert (await c.get("status")).json()["lift_objects"]
        for key in ("objects", "follow", "greet", "follow_objects"):
            disabled = query.replace("&" + key + "=true", "")
            assert (await c.post(f"start?revision=1&{disabled}")).status_code == 422
        assert (await c.post("start?revision=1&mode=enroll&lift_objects=true")).status_code == 422
        lease = await start(c, camera.state, query)
        assert lease.objects.lift_objects and not lease.wave_requested
        assert lease.wave_state == "waiting_face"
        await c.delete("lease")
        monkeypatch.setattr(vision_gesture, "wave_ready", lambda: False)
        assert (await c.post(f"start?revision=1&{query}")).status_code == 503


@pytest.mark.asyncio
@pytest.mark.parametrize("case", ["lift", "slow", "failed", "busy", "closed", "off"])
async def test_pursuit_hand_budget_and_shutdown(camera, case):
    """慢手部模型独占手势槽位，不能扣住位置更新或阻塞停止，关闭必须等待推理完成。"""
    s = camera.state
    calls = []
    started, release, closed = threading.Event(), threading.Event(), threading.Event()
    loop_thread = threading.get_ident()

    def close():
        assert threading.get_ident() != loop_thread
        if case in {"slow", "closed"}:
            assert release.is_set()
        closed.set()

    def grip(jpeg):
        from yuiro.vision_lift import HandReading, hand_sample

        started.set()
        if case in {"slow", "closed"}:
            assert release.wait(3)
        if case == "failed":
            raise RuntimeError("fixture")
        y = .65 - len(calls)*.06
        calls.append(y)
        points = [[.75, y]]*21
        points[17] = [.82, y]
        return None, HandReading(hand_sample(points))

    async with client(camera) as c:
        lease = await queue_object(c, s)
        obj = lease.objects
        obj.lift_objects = case != "off"
        lease.wave_state = "ready"
        lease.wave_classifier = SimpleNamespace(grip=grip, close=close)
        assert playback(s)
        try:
            for i in range(3):
                obj.detector = SimpleNamespace(locate=lambda _, i=i: vision_objects.ObjectDetection(
                    "cup", .5, .3-i*.12, .9, .2, .2
                ))
                obj.sampled_at -= .15
                if case == "busy":
                    s.vision_interaction_busy = lambda: True
                assert "lines" not in await frame(c)
                if case == "closed":
                    assert await asyncio.to_thread(started.wait, 1)
                    break
                if job := s.object_job:
                    await asyncio.wait_for(asyncio.shield(job), .25)
                if case == "lift":
                    await asyncio.sleep(.1)
            events = object_updates(s)
            assert len(events) == (0 if case in {"busy", "closed"} else 3)
            assert sum(e.get("lift", False) for e in events) == int(case == "lift")
            assert all(not {"hand", "label", "profile", "width"} & e.keys() for e in events)
            assert started.is_set() == (case not in {"busy", "off"})
            if case == "failed":
                assert lease.wave_state == "unavailable"
            await c.delete("lease")
            if case in {"slow", "closed"}:
                assert s.wave_job and not closed.is_set()
        finally:
            release.set()
            if job := getattr(s, "wave_job", None):
                await job
            if job := getattr(s, "object_job", None):
                await job
        assert closed.is_set() and s.wave_job is None and not lease.wave_classifier
        if case == "closed":
            assert not object_updates(s)


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "fast", "slow", "failed", "busy", "swap", "expired", "revoked", "off", "tiny",
    "late_crop", "revoke_crop",
])
async def test_phone_hint_is_local_and_never_counts_as_confirmation(camera, monkeypatch, case):
    now = time.monotonic()
    monkeypatch.setattr(vision_scene, "time", SimpleNamespace(monotonic=lambda: now))
    s = camera.state
    s.face_lease = lease = FaceLease(
        ("hotaru", 1), "observe", present=True, greet=True, follow=True,
    )
    lease.objects = scene = vision_scene.ObjectObservation(
        follow_movement=True, lift_objects=case != "off", model="tiny" if case == "tiny" else "nano",
    )
    weak = vision_objects.ObjectDetection("phone", .2, .3, .28, .1, .2)
    strong = vision_objects.ObjectDetection("phone", .2, .3, .81, .1, .2)
    calls = []

    def probe(data, hint):
        nonlocal now
        calls.append((data, hint))
        if not hint:
            if case == "revoked":
                s.face_lease = None
            if case in {"slow", "expired", "busy", "swap"}:
                now += .02
            return None, weak
        if case == "late_crop":
            now += .46
        if case == "revoke_crop":
            s.face_lease = None
        return (None, None) if case == "failed" else (strong, strong)

    scene.detector = SimpleNamespace(
        scan_phone=probe, locate=lambda data: calls.append((data, "full")),
    )

    async def step(index, **kwargs):
        nonlocal now
        now += .125
        result = scene.step(s, lease, bytearray([index]), now, verified=True,
                            busy=kwargs.pop("busy", False), **kwargs)
        if s.object_job:
            await s.object_job
        return result

    assert (await step(1))[1] is None
    assert not scene.pending and not scene.track.latched
    if case in {"off", "tiny"}:
        assert calls == [(b"\x01", "full")]
        return
    assert calls[0] == (b"\x01", None)
    if case == "revoked":
        assert len(calls) == 1 and not scene.phone_hint
        return
    if case in {"revoke_crop", "late_crop"}:
        assert len(calls) == 2 and not scene.phone_hint and not scene.track.previous
        return
    if case == "failed":
        assert len(calls) == 2 and not scene.phone_hint and not scene.confirm_next
        now += .4
        await step(2)
        assert calls[-1] == (b"\x02", "full")
        return
    if case != "fast":
        assert len(calls) == 1 and scene.phone_hint == weak
        assert not scene.detection and not scene.label and not scene.track.previous
        if case in {"busy", "swap", "expired"}:
            if case == "expired":
                now += .5
            await step(2, busy=case == "busy", pair=case == "swap")
            assert not scene.phone_hint and not scene.pending
            assert all(hint != weak for _, hint in calls)
            return
        report, _, _ = await step(2)
        assert report["recheck"] and not report.get("verify_person")
        assert calls[-1] == (b"\x02", weak)
    else:
        assert calls[1] == (b"\x01", weak)
    assert scene.track.previous == "phone" and scene.confirm_next and not scene.pending
    assert (await step(3))[0]["verify_person"]
    assert calls[-1] == (b"\x03", strong)
    assert scene.pending == strong
    assert (await step(4))[1] == strong and len(calls) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [
    "empty", "wave", "two", "no_hand", "mismatch", "error", "slow", "busy", "revoke",
])
async def test_hand_recovery_is_scoped_to_the_current_sample(camera, case):
    from yuiro.vision_gesture import WaveTrack
    from yuiro.vision_lift import HandReading, HandSample

    s = camera.state
    calls = []
    entered, release = threading.Event(), threading.Event()

    def grip(jpeg, *, mirror=False, lines=None):
        calls.append(mirror)
        if not mirror:
            return None, HandReading(None, empty=case != "two")
        entered.set()
        if case in {"slow", "busy", "revoke"}:
            assert release.wait(2)
        if case == "no_hand":
            return None, HandReading(None, empty=True)
        if case == "error":
            raise RuntimeError("fixture")
        y = .59 if case == "mismatch" else .53
        return None, HandReading(HandSample((.75, y), ((.75, y),)*5))

    async with client(camera) as c:
        lease = await queue_object(c, s)
        obj = lease.objects
        obj.lift_objects = True
        lease.wave_classifier = SimpleNamespace(grip=grip, close=lambda: None)
        lease.wave_state = "ready"
        if case in {"wave", "slow"}:
            lease.wave_requested = True
            lease.wave_track = WaveTrack()
        assert playback(s)
        now = time.monotonic()
        for y, at in [(.65, now-.25), (.59, now-.125)]:
            obj.pursuit.lift.observe(
                vision_objects.ObjectDetection("cup", .5, 2*y-1, .9, .2, .2),
                HandSample((.75, y), ((.75, y),)*5), .1, at,
            )
        obj.detector = SimpleNamespace(locate=lambda _: vision_objects.ObjectDetection(
            "cup", .5, .06, .9, .2, .2,
        ))
        obj.sampled_at -= .125
        try:
            data = await frame(c)
            assert "hand" not in data and not data.get("wave_sweeps")
            job = s.object_job
            if case in {"busy", "revoke", "slow"}:
                assert await asyncio.to_thread(entered.wait, 1)
                if case == "busy":
                    s.vision_interaction_busy = lambda: True
                if case == "revoke":
                    await c.delete("lease")
                if case != "slow":
                    release.set()
            if job:
                await asyncio.wait_for(asyncio.shield(job), .3)
            updates = object_updates(s)
            assert len(updates) == (0 if case in {"busy", "revoke"} else 1)
            assert sum(e.get("lift", False) for e in updates) == int(case in {"empty", "wave"})
            assert calls == ([False] if case == "two" else [False, True])
            assert lease.wave_state == "ready"
            if case == "slow":
                assert s.wave_job and not s.wave_job.done()
                await frame(c)
                assert calls == [False, True]
        finally:
            release.set()
            if s.face_lease:
                await c.delete("lease")
            if job := getattr(s, "wave_job", None):
                await job
            if job := getattr(s, "object_job", None):
                await job


@pytest.mark.asyncio
@pytest.mark.parametrize("cancel", [False, True])
async def test_pair_in_flight_keeps_one_job_until_both_paths_finish(camera, monkeypatch, cancel):
    s = camera.state
    s.vision_attention_broadcast = AsyncMock()
    entered, release = threading.Event(), threading.Event()

    def other(image, face):
        entered.set()
        assert release.wait(3)
        return FRIEND

    model = vision_face.FaceModels.__new__(vision_face.FaceModels)
    model._parallel = True
    model._worker = None
    model.cv = object()
    model._feature = lambda *_: ME
    monkeypatch.setattr(vision_face, "_FaceEncoder", lambda _: other)
    faces = np.array([[40, 60, 60, 60, .96], [200, 60, 60, 60, .92]])
    image = np.full((240, 320, 3), 128, np.uint8)

    def inspect(jpeg, match, pair_templates):
        return "pair", model._pair(image, faces, pair_templates)

    async with client(camera) as c:
        lease = await start(c, s, PAIR_QUERY)
        lease.models.inspect = inspect
        request = asyncio.create_task(c.post("frame", content=b"fixture"))
        try:
            assert await asyncio.to_thread(entered.wait, 1)
            job = s.face_job
            if cancel:
                request.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await request
            assert (await frame(c))["state"] == "busy"
            assert s.face_job is job and not job.done()
            await c.delete("lease")
            assert lease.models is None and not lease.templates and not lease.friend_templates
            release.set()
            if not cancel:
                assert (await request).status_code == 409
            await asyncio.wait_for(asyncio.shield(job), 2)
            await asyncio.sleep(0)
            assert s.face_job is None
            assert [call.args[0]["state"] for call in s.vision_attention_broadcast.await_args_list] == ["end"]
        finally:
            release.set()
            await asyncio.gather(request, return_exceptions=True)
