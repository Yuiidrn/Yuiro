"""只读语音段、嘴部歧义和倾听视线的所有权。"""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from yuiro.audio import VADEvent, VoicePipeline
from yuiro.vision_speaker import SpeakerAttention

SCOPE = ("demo", 1, "sentence")


def test_competing_motion_and_switch():
    track = SpeakerAttention()
    assert track.step(SCOPE, 0, (.01, .01)) is None
    assert track.step(SCOPE, .1, (.15, .01)) is None
    assert track.step(SCOPE, .2, (.05, .01)) == 0
    assert track.step(SCOPE, .3, (.15, .12)) is None
    for i in range(4, 6):
        assert track.step(SCOPE, i / 10, (.15, .15 if i % 2 else .02)) is None
    for i in range(6, 16):
        target = track.step(SCOPE, i / 10, (.15, .15 if i % 2 else .02))
        if i == 7:
            assert target == 1  # 一侧静止后另一个人连续大幅开合，允许提前交接。
    assert target == 1
    assert len(track.history) <= 6
    for i in range(16, 26):
        target = track.step(SCOPE, i / 10, (.15, .02))
    assert target is None


@pytest.mark.parametrize("scope", [("new", 1, "sentence"), ("demo", 2, "sentence"),
                                   ("demo", 1, "new")])
def test_scope_change_gap_empty_and_ambiguous(scope):
    track = SpeakerAttention()
    for i, value in enumerate([.01, .12, .02]):
        track.step(SCOPE, .1 * i, (value, .05))
    assert track.target == 0
    assert track.step(scope, .3, (.15, .05)) is None
    assert len(track.history) == 1
    assert track.step(scope, .4, (.01, .05)) is None
    assert track.step(scope, .8, (.16, .05)) is None
    assert track.step(scope, .9, (float("nan"), .05)) is None
    assert not track.history
    for i in range(30):
        v = .15 if i % 2 else .01
        assert track.step(scope, 1 + i * .1, (v, v)) is None
    track.reset()
    assert not track.history and track.scope is None


@pytest.mark.asyncio
async def test_activity_is_recent_unique_and_stops_with_audio():
    vad = SimpleNamespace(feed=lambda _: VADEvent.SpeechStart, last_prob=.95, last_db=-20)
    notify = AsyncMock()
    pipe = VoicePipeline(vad=vad, event_callback=notify)
    pipe.set_input_active("s", True, input_id=1)
    await pipe._process_audio_chunk(bytes(1024), "s")
    signal = notify.await_args.args[-1]["speech_id"]
    assert pipe.active_speech() == ("s", signal)
    identity = pipe.playback.offer("s", "hotaru", 1, 1)
    assert pipe.active_speech() is None
    pipe.playback.receipt("s", dict(identity, type="audio:playback_finished"))
    pipe.playback.offer("other", "hotaru", 1, 1)
    assert pipe.active_speech() is None
    pipe.playback.clear("other")
    pipe._speaking["s"] = True
    assert pipe.active_speech() is None
    pipe._speaking["s"] = False
    pipe.set_input_active("t", True, input_id=2)
    assert pipe.active_speech() is None
    pipe.set_input_active("t", False)
    assert pipe.active_speech() == ("s", signal)
    pipe._live_speech["s"] = (signal, 0.)
    vad.feed = lambda _: VADEvent.Silence
    vad.last_db = -80
    await pipe._process_audio_chunk(bytes(1024), "s")
    assert pipe.active_speech() is None
    vad.last_db = -20
    await pipe._process_audio_chunk(bytes(1024), "s")
    assert pipe.active_speech() == ("s", signal)
    vad.feed = lambda _: VADEvent.SpeechEnd
    pipe._spawn_speech_end = lambda _: None
    await pipe._process_audio_chunk(bytes(1024), "s")
    assert pipe.active_speech() is None and not pipe._live_speech
    vad.feed = lambda _: VADEvent.SpeechStart
    await pipe._process_audio_chunk(bytes(1024), "s")
    assert pipe.active_speech()[1] != signal
    pipe.set_input_active("s", False)
    assert pipe.active_speech() is None and not pipe._live_speech


@pytest.mark.asyncio
async def test_only_current_control_receives_scoped_attention(monkeypatch):
    from yuiro import main
    from yuiro.runtime.session import SessionManager

    sessions = SessionManager()
    session = sessions.attach_control(AsyncMock())
    pipe = VoicePipeline()
    s = session.session_id
    monkeypatch.setattr(main.app.state, "sessions", sessions)
    monkeypatch.setattr(main.app.state, "voice_pipeline", pipe)
    monkeypatch.setattr(pipe, "active_speech", lambda: (s, "segment"))
    assert main._vision_listener() is None
    sessions.attach_audio(object(), session_id=s)
    scope = main._vision_listener()
    assert scope == (s, 0, "segment")
    await main._send_listening_attention(scope, {"x": .4})
    session.control_ws.send_json.assert_awaited_once_with({"x": .4})
    session.next_generation()
    await main._send_listening_attention(scope, {"x": -.4})
    assert session.control_ws.send_json.await_count == 1
    monkeypatch.setitem(main._reply_agent_tasks, s, SimpleNamespace(done=lambda: False))
    assert main._vision_listener() is None


def test_drop_requires_a_second_fresh_decision_before_resuming():
    track = SpeakerAttention()
    for i, gap in enumerate((.01, .14, .05)):
        track.step(SCOPE, .1 * i, (gap, .05))
    assert track.target == 0
    track.lost(.3)
    assert not track.history and track.scope is None and track.target is None
    for i, gap in enumerate((.01, .14, .05)):
        assert track.step(SCOPE, .4 + i * .1, (.05, gap)) is None
    assert track.step(SCOPE, .7, (.14, .01)) is None
    track.lost(.8)
    for i, gap in enumerate((.01, .14, .05)):
        assert track.step(SCOPE, .9 + i * .1, (.05, gap)) is None
    assert track.step(SCOPE, 1.2, (.05, .15)) == 1


def test_fast_handoff_requires_an_established_target():
    track = SpeakerAttention()
    for i in range(12):
        value = .15 if i % 2 else .01
        assert track.step(SCOPE, i / 10, (value, value)) is None
    # 较长时间内两人同时在动，短暂停一侧还不能按轮流开口快速接管。
    for i in range(12, 17):
        assert track.step(SCOPE, i / 10, (.15 if i % 2 else .01, .15)) is None


@pytest.mark.parametrize("swap", [False, True])
def test_handoff_uses_recent_motion_even_when_larger_previous_span_is_still_visible(swap):
    track = SpeakerAttention()

    def sample(i, previous, other):
        pair = (other, previous) if swap else (previous, other)
        return track.step(SCOPE, i / 10, pair)

    for i, v in enumerate((.03, .12, .05, .29, .04, .17)):
        first = sample(i, v, .04)
    assert first == int(swap)
    # 上一位几乎闭嘴，但跟踪有抖动。接话者开合跨度比长窗里的上一位小。
    for i, (a, b) in enumerate(((.04, .005), (.055, .08), (.045, .10)), 6):
        assert sample(i, a, b) is None
    assert sample(9, .06, .05) == int(not swap)
    assert sample(10, .04, .03) == int(not swap)
    assert sample(11, .12, .11) is None  # 新冲突立即释放视线。
    track.lost(1.2)
    assert track.last_side is None


@pytest.mark.parametrize("quiet,active", [
    ((.14, .15, .16, .14), (.01, .09, .10, .05)),  # 嘴仍张开且在动
    ((.03, .04, .03, .04), (.04, .04, .14, .14)),  # 只有一次突跳
    ((.03, .07, .03, .07), (.01, .12, .02, .10)),  # 双侧同时活动
])
def test_handoff_rejects_unclear_recent_changes(quiet, active):
    track = SpeakerAttention()
    for i, gap in enumerate((.03, .12, .05, .26, .04, .17)):
        track.step(SCOPE, i / 10, (gap, .04))
    assert track.target == 0
    for i, values in enumerate(zip(quiet, active, strict=True), 6):
        assert track.step(SCOPE, i / 10, values) != 1


def test_recheck_window_starts_on_recovery_and_waits_for_weak_motion():
    track = SpeakerAttention()
    track.step(SCOPE, 0, (.01, .01))
    track.lost(.1)
    # 500 ms 忙碌退避后才恢复采样。第四帧虽与第三帧同向，弱证据仍需再等。
    for i, gap in enumerate((.09, .12, .15, .07)):
        assert track.step(SCOPE, .65 + i / 10, (gap, .02)) is None
    assert track.step(SCOPE, 1.05, (.12, .02)) == 0


@pytest.mark.parametrize("side", [0, 1])
@pytest.mark.parametrize("condition", ["clear", "still_open", "jitter", "single", "weak", "early",
                                       "gap", "new_speech", "lost"])
def test_three_frame_handoff_only_after_strong_motion_and_a_quiet_partner(side, condition):
    track = SpeakerAttention()
    for i, gap in enumerate((.03, .12, .05, .26, .04, .17)):
        track.step(SCOPE, i / 10, (gap, .04)[::1-2*side])
    assert track.target == side
    quiet = {"still_open": (.20, .20, .20), "jitter": (.03, .05, .04)}.get(
        condition, (.11, .115, .11))
    active = {"single": (.01, .11, .11), "weak": (.02, .04, .09)}.get(
        condition, (.01, .06, .12))
    if condition == "lost":
        track.lost(.59)
    step = .07 if condition == "early" else .09
    for i, values in enumerate(zip(quiet, active, strict=True)):
        scope = ("demo", 1, "different") if condition == "new_speech" and i == 1 else SCOPE
        delay = .3 if condition == "gap" and i else 0
        result = track.step(scope, .6 + i * step + delay, values[::1-2*side])
        if i < 2:
            assert result != 1 - side
    if condition == "clear":
        assert result == 1 - side
        assert len(track.history) == 3
    else:
        assert result != 1 - side


def established_speaker(swap):
    track = SpeakerAttention()

    def sample(index, pair, scope=SCOPE):
        return track.step(scope, index / 10, pair[::-1] if swap else pair)

    for i, value in enumerate((.03, .12, .05, .26, .04, .17)):
        sample(i, (value, .04))
    assert track.target == int(swap)
    return track, sample


SOFT_REPLY = [(.04, .01), (.055, .05), (.045, .03), (.055, .066)]


@pytest.mark.parametrize("swap", [False, True])
def test_soft_reply_needs_four_samples_and_two_changes(swap):
    track, sample = established_speaker(swap)
    for i, pair in enumerate(SOFT_REPLY[:3], 6):
        assert sample(i, pair) != int(not swap)
    assert sample(9, SOFT_REPLY[3]) == int(not swap)
    assert len(track.history) == 4
    _, sample = established_speaker(swap)
    for i, pair in enumerate([(.04, .01), (.055, .01), (.045, .066), (.055, .066)], 6):
        assert sample(i, pair) != int(not swap)


@pytest.mark.parametrize("swap", [False, True])
@pytest.mark.parametrize("outcome", ["confirmed", "conflict", "lost", "generation", "pause"])
def test_pause_recovery_cannot_bypass_recheck_or_generation(swap, outcome):
    track, sample = established_speaker(swap)
    for i in range(6, 12):
        value = .14 if i % 2 else .03
        assert sample(i, (value, value)) != int(not swap)
    for i, pair in enumerate(SOFT_REPLY, 12):
        assert sample(i, pair) is None
    assert track.proposal == int(not swap)
    if outcome == "confirmed":
        assert sample(16, (.055, .12)) == int(not swap)
    elif outcome == "conflict":
        assert sample(16, (.16, .12)) is None
        assert track.proposal is None
    else:
        if outcome == "lost":
            track.lost(1.55)
        scope = ("demo", 2, "sentence") if outcome == "generation" else SCOPE
        assert sample(19 if outcome == "pause" else 16, (.055, .12), scope) is None
        assert track.proposal is None and len(track.history) == 1


@pytest.mark.parametrize("swap", [False, True])
def test_opposite_motion_can_release_but_never_select_on_weak_evidence(swap):
    track, sample = established_speaker(swap)
    assert sample(6, (.17, .065)) == int(swap)
    assert sample(7, (.17, .044)) == int(swap)
    assert sample(8, (.17, .065)) is None
    assert sample(9, (.17, .044)) is None
    assert track.last_side == int(swap)


@pytest.mark.parametrize("swap", [False, True])
def test_old_side_after_conflict_must_repeat_its_decision(swap):
    track, sample = established_speaker(swap)
    for i, pair in enumerate([(.16, .14), (.04, .02), (.13, .04), (.01, .04),
                              (.16, .04), (.03, .04), (.16, .04), (.02, .04),
                              (.18, .04), (.02, .04)], 6):
        assert sample(i, pair) is None
    assert track.proposal == int(swap)
    assert sample(16, (.15, .04)) == int(swap)
