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
                            feedback=None, confirmed_at=0, voice=False, caption=True,
                            observation_id="observation-1")
    sink = AsyncMock(return_value=1)
    monkeypatch.setattr(main, "_avatar_broadcast", sink)
    monkeypatch.setattr(main, "_vision_interaction_busy", lambda: False)
    monkeypatch.setattr(main.app.state, "avatar", avatar)
    monkeypatch.setattr(main.app.state, "characters", roles)
    monkeypatch.setattr(main.app.state, "face_lease", lease, raising=False)
    payload = {"type": "proactive:intent", "source": "vision", "text": "",
               "observation_id": lease.observation_id}
    await main._presence_broadcast({**payload, "observation_deadline": time.monotonic() - 1})
    sink.assert_not_awaited()
    payload["observation_deadline"] = time.monotonic() + 2
    replacement = SimpleNamespace(**{**vars(lease), "observation_id": "observation-2"})
    monkeypatch.setattr(main.app.state, "face_lease", replacement)
    await main._presence_broadcast(payload)
    sink.assert_not_awaited()
    assert replacement.feedback is None
    monkeypatch.setattr(main.app.state, "face_lease", lease)

    original_perform = avatar.perform

    async def replaced_before_delivery(*args, **kwargs):
        emit = kwargs["broadcast"]

        async def delayed_emit(frame):
            monkeypatch.setattr(main.app.state, "face_lease", replacement)
            await emit(frame)

        return await original_perform(*args, **{**kwargs, "broadcast": delayed_emit})

    with monkeypatch.context() as patch:
        patch.setattr(avatar, "perform", replaced_before_delivery)
        await main._presence_broadcast(payload)
    sink.assert_not_awaited()
    assert lease.feedback is None and avatar.current("") is None
    monkeypatch.setattr(main.app.state, "face_lease", lease)
    await main._presence_broadcast(payload)
    sink.assert_awaited_once()
    frame = sink.await_args.args[0]
    assert frame["type"] == "avatar:intent"
    assert "observation_id" not in frame and "observation_deadline" not in frame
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
    import time
    from types import SimpleNamespace

    import yuiro.main as main
    from yuiro.vision_face import FaceLease

    lease = FaceLease(("hotaru", 4), "observe", greet=True, voice=True)
    lease.feedback = {"intent_id": "vision-1", "voice_text": "你回来啦。", "phase": "finished"}
    pending = asyncio.Event()
    seen = []

    async def speak(ws, sid, text, *, generation, reply_request_id, sentence_iter, already_rendered):
        seen.append((sid, generation, reply_request_id, tuple([x async for x in sentence_iter])))
        await pending.wait()

    monkeypatch.setattr(main, "_speak_reply", speak)
    monkeypatch.setattr(main, "_avatar_generation", lambda sid: 7)
    monkeypatch.setattr(main, "_vision_interaction_busy", lambda: False)
    monkeypatch.setattr(main, "_reply_speak_tasks", {})
    monkeypatch.setattr(main.app.state, "voice_pipeline", SimpleNamespace(_tts=object()))
    monkeypatch.setattr(main.app.state.app_config.tts, "reply_tts_enabled", True)
    monkeypatch.setattr(main.app.state, "face_lease", lease, raising=False)
    lease.feedback["deadline"] = time.monotonic() - 1
    main._start_visual_voice(SimpleNamespace(), "desktop")
    assert lease.speech_task is None
    lease.feedback["deadline"] = time.monotonic() + 2
    main._start_visual_voice(SimpleNamespace(), "desktop")
    await asyncio.sleep(0)
    assert seen == [("desktop", 7, "vision-1", ("你回来啦。",))]
    assert main._reply_speak_tasks["desktop"] is lease.speech_task
    main.revoke_face(main.app.state, lease)
    with pytest.raises(asyncio.CancelledError):
        await lease.speech_task


def test_visual_voice_receipts_follow_socket_role_generation_and_intent():
    import time
    from types import SimpleNamespace
    from yuiro.vision import disconnect_visual_voice, receive_visual_voice, visual_playback
    from yuiro.vision_face import FaceLease

    old, desktop = object(), object()
    lease = FaceLease(("hotaru", 2), "observe", greet=True, voice=True)
    lease.confirmed_at = time.monotonic()
    lease.feedback = {"intent_id":"wave","phase":"started","voice_text":"こんにちは。",
                      "voice_generation":4,"voice_session":"desk","voice_ws":desktop,
                      "voice_phase":"sent"}
    role = SimpleNamespace(store=SimpleNamespace(active=lambda:"hotaru"),revision=2,switching=False)
    session = SimpleNamespace(control_ws=desktop,generation=4)
    state = SimpleNamespace(characters=role,face_lease=lease,sessions={"desk":session})
    def receipt(phase, ws=desktop, **changes):
        msg = {"intent_id":"wave","generation":4,"phase":phase,**changes}
        return receive_visual_voice(state,ws,"desk",msg)

    disconnect_visual_voice(state,old)
    assert not receipt("playing",old) and not receipt("playing",generation=3)
    assert not receipt("playing",intent_id="previous")
    role.revision += 1
    assert not receipt("playing")
    role.revision -= 1
    assert receipt("playing") and not receipt("playing")
    assert set(visual_playback(lease)) == {"intent_id","phase","voice_phase","voice_start_ms"}
    disconnect_visual_voice(state,desktop)
    assert visual_playback(lease)["voice_phase"] == "disconnected" and not receipt("finished")
    lease.feedback.update(voice_ws=desktop,voice_phase="sent")
    assert receipt("finished") and visual_playback(lease)["voice_phase"] == "empty"


@pytest.mark.asyncio
async def test_replaced_control_socket_cannot_detach_or_stop_resumed_session(monkeypatch):
    import asyncio
    from starlette.websockets import WebSocketDisconnect
    from types import SimpleNamespace
    from yuiro.approval import get_control_conn
    import yuiro.main as main

    class Connection:
        query_params = {"session":"visual-reconnect"}
        def __init__(self):
            self.ready, self.closed = asyncio.Event(), asyncio.Event()
        async def accept(self):
            pass
        async def receive_json(self):
            self.ready.set()
            await self.closed.wait()
            raise WebSocketDisconnect()

    old, new = Connection(), Connection()
    detached = []
    session = SimpleNamespace(session_id="visual-reconnect", generation=0)
    async def ready(ws, session):
        pass

    monkeypatch.setattr(main,"_authorized",lambda ws:True)
    monkeypatch.setattr(main,"_send_session_ready",ready)
    monkeypatch.setattr(main,"_note_memory_session_end",lambda:None)
    monkeypatch.setattr(main.app.state,"sessions",SimpleNamespace(
        attach_control=lambda ws,**kwargs:session,detach_control=detached.append))
    speaker = asyncio.create_task(asyncio.sleep(60))
    monkeypatch.setattr(main,"_reply_speak_tasks",{session.session_id:speaker})
    tasks = []
    try:
        for sock in (old,new):
            tasks.append(asyncio.create_task(main.control_channel(sock)))
            await asyncio.wait_for(sock.ready.wait(),1)
        old.closed.set()
        await asyncio.wait_for(tasks[0],1)
        assert get_control_conn(session.session_id) is new
        assert not speaker.done() and not detached
        new.closed.set()
        await asyncio.wait_for(tasks[1],1)
        assert speaker.cancelled() and detached == [session.session_id]
        assert get_control_conn(session.session_id) is None
    finally:
        old.closed.set()
        new.closed.set()
        speaker.cancel()
        await asyncio.gather(*tasks,speaker,return_exceptions=True)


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
