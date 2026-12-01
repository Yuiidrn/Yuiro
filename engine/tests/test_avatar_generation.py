import pytest
from yuiro.avatar.intent import AvatarIntent, AvatarPriority
from yuiro.avatar.runtime import AvatarRuntime


@pytest.mark.asyncio
async def test_avatar_uses_authoritative_generation_and_rejects_stale():
    generation = {'s': 3}
    sent = []

    async def broadcast(payload):
        sent.append(payload)

    avatar = AvatarRuntime(generation_getter=generation.get, broadcast=broadcast)
    assert await avatar.push_emotion('s', 'happy')
    assert sent[-1]['generation'] == 3
    generation['s'] = 4
    old = AvatarIntent(source='agent', session_id='s', generation=3)
    assert not await avatar._apply(old)
    assert len(sent) == 1
    assert not await avatar.push_emotion('missing', 'happy')
    assert await avatar.push_emotion('', 'happy')  # 全局基础情绪不属于某个回合。


@pytest.mark.asyncio
async def test_new_generation_does_not_wait_for_old_action_lease():
    generation = {'s': 1}
    avatar = AvatarRuntime(generation_getter=generation.get)
    assert await avatar._apply(AvatarIntent(source='agent', session_id='s',
                                           priority=AvatarPriority.ACTION, duration_ms=60000))
    generation['s'] = 2
    assert await avatar.push_emotion('s', 'thinking')
    assert avatar.current('s').generation == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("role,motions,expected", [
    ("hiyori", {"greet": "Idle#6"}, ("Idle", 6)),
    ("hotaru", {}, (None, None)),
])
async def test_vision_dispatches_scoped_greet_to_avatar(monkeypatch, role, motions, expected):
    import time
    from types import SimpleNamespace
    from unittest.mock import AsyncMock

    import yuiro.main as main

    avatar = AvatarRuntime(motion_slots=motions)
    roles = SimpleNamespace(switching=False, revision=4, store=SimpleNamespace(active=lambda: role))
    lease = SimpleNamespace(owner=(role, 4), greet=True, expires=time.monotonic() + 5,
                            feedback=None, confirmed_at=0, voice=False, caption=True)
    sink = AsyncMock(return_value=1)
    monkeypatch.setattr(main, "_avatar_broadcast", sink)
    monkeypatch.setattr(main, "_vision_interaction_busy", lambda: False)
    monkeypatch.setattr(main.app.state, "avatar", avatar)
    monkeypatch.setattr(main.app.state, "characters", roles)
    monkeypatch.setattr(main.app.state, "face_lease", lease, raising=False)
    payload = {"type": "proactive:intent", "source": "vision", "text": ""}
    await main._presence_broadcast(payload)
    sink.assert_awaited_once()
    frame = sink.await_args.args[0]
    assert frame["type"] == "avatar:intent"
    assert frame["motion_slot"] == "greet"
    assert (frame.get("motion"), frame.get("motion_index")) == expected
    assert (frame["character_id"], frame["character_revision"], frame["caption"]) == (role, 4, "")
    assert lease.feedback["phase"] == "queued"
    assert main.receive_visual_playback(main.app.state, {"intent_id": frame["intent_id"], "phase": "started"})
    assert lease.feedback["phase"] == "started"
    assert isinstance(lease.feedback["start_ms"], int)
    roles.revision += 1
    assert not main.receive_visual_playback(main.app.state, {"intent_id": frame["intent_id"], "phase": "finished"})
    await main._presence_broadcast(payload)
    sink.assert_awaited_once()


@pytest.mark.asyncio
async def test_visual_greeting_speech_uses_session_and_stops_with_lease(monkeypatch):
    import asyncio
    from types import SimpleNamespace

    import yuiro.main as main
    from yuiro.vision_face import FaceLease

    lease = FaceLease(("hotaru", 4), "observe", greet=True, voice=True)
    lease.feedback = {"intent_id": "vision-1", "voice_text": "你回来啦。", "phase": "finished"}
    pending = asyncio.Event()
    seen = []

    async def speak(ws, sid, text, *, generation, reply_request_id, sentence_iter):
        seen.append((sid, generation, reply_request_id, tuple([x async for x in sentence_iter])))
        await pending.wait()

    monkeypatch.setattr(main, "_speak_reply", speak)
    monkeypatch.setattr(main, "_avatar_generation", lambda sid: 7)
    monkeypatch.setattr(main, "_vision_interaction_busy", lambda: False)
    monkeypatch.setattr(main, "_reply_speak_tasks", {})
    monkeypatch.setattr(main.app.state, "face_lease", lease, raising=False)
    main._start_visual_voice(SimpleNamespace(), "desktop")
    await asyncio.sleep(0)
    assert seen == [("desktop", 7, "vision-1", ("你回来啦。",))]
    assert main._reply_speak_tasks["desktop"] is lease.speech_task
    main.revoke_face(main.app.state, lease)
    with pytest.raises(asyncio.CancelledError):
        await lease.speech_task


@pytest.mark.asyncio
async def test_character_factory_keeps_generation_binding(monkeypatch, tmp_path):
    import copy
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    import yuiro.main as main

    cfg = copy.deepcopy(main.app_config)
    cfg.persona.model_path = '/live2d/Hotaru Shiomi/016_casual_spring_01/016_casual_spring_01.model3.json'
    cfg.memory.db_path = str(tmp_path / 'isolated.db')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(main, '_character_cache', {})
    monkeypatch.setattr(main, '_character_snapshot', lambda: {})
    monkeypatch.setattr(main, '_build_memory', lambda *a, **k: SimpleNamespace(tidy=AsyncMock()))
    monkeypatch.setattr(main, '_build_renderer', lambda *a: None)
    monkeypatch.setattr(main.app.state, 'sessions', SimpleNamespace(
        get=lambda sid: SimpleNamespace(generation=7) if sid == 'test' else None))
    bundle = await main._prepare_character('test-role', cfg)
    avatar = bundle['avatar']
    assert avatar._generation_getter('test') == 7
    assert avatar._generation_getter('gone') is None
