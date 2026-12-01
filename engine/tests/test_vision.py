import asyncio
import base64
import io
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from PIL import Image

from yuiro.runtime.session import SessionManager
from yuiro.vision import router


@pytest.fixture
def vision():
    app = FastAPI()
    app.include_router(router)
    state = app.state
    state.app_config = SimpleNamespace(
        server=SimpleNamespace(shared_secret="fixture"),
        llm=SimpleNamespace(base_url="https://model.example/v1", model="fixture-vision"),
    )
    state.characters = SimpleNamespace(
        switching=False, revision=1, store=SimpleNamespace(active=lambda: "hiyori")
    )
    state.sessions = SessionManager()
    calls = []

    async def stream(messages, **kwargs):
        calls.append((messages, kwargs))
        yield SimpleNamespace(kind="token", content="图上有一张白纸。")

    state.agent_loop = SimpleNamespace(_llm=SimpleNamespace(stream_text=stream))
    buf = io.BytesIO()
    Image.new("RGB", (16, 16), "white").save(buf, "PNG")
    payload = {"image": base64.b64encode(buf.getvalue()).decode(), "question": "图上是什么？",
               "character_id": "hiyori", "revision": 1,
               "destination": ["https://model.example", "fixture-vision"]}
    return app, calls, payload


@pytest.mark.asyncio
async def test_single_image_is_private_and_has_no_tools(vision):
    app, calls, payload = vision
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                 base_url="http://test") as client:
        assert (await client.post("/api/vision/analyze", json=payload)).status_code == 401
        client.headers["x-yuiro-secret"] = "fixture"
        assert (await client.post("/api/vision/analyze", json=payload,
                                  headers={"Origin": "https://outside.example"})).status_code == 403
        assert (await client.post("/api/vision/analyze", json={**payload, "revision": 0})).status_code == 409
        assert (await client.post("/api/vision/analyze", json={**payload, "image": "bad"})).status_code == 400
        assert not calls
        result = await client.post("/api/vision/analyze", json=payload)
        assert result.json()["answer"] == "图上有一张白纸。"
    messages, kwargs = calls[0]
    assert "tools" not in kwargs and kwargs["private_input"]
    assert messages[1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert app.state.sessions.list_sessions() == []


@pytest.mark.asyncio
async def test_role_change_cancels_provider_and_discards_output(vision):
    app, _, payload = vision
    entered, closed = asyncio.Event(), asyncio.Event()

    async def stream(*args, **kwargs):
        entered.set()
        try:
            await asyncio.sleep(30)
            yield SimpleNamespace(kind="token", content="过期结果")
        finally:
            closed.set()

    app.state.agent_loop._llm.stream_text = stream
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                 headers={"x-yuiro-secret": "fixture"}) as client:
        request = asyncio.create_task(client.post("/api/vision/analyze", json=payload))
        await asyncio.wait_for(entered.wait(), 2)
        app.state.characters.revision += 1
        result = await asyncio.wait_for(request, 2)
    assert result.status_code == 409 and closed.is_set()
    assert app.state.sessions.list_sessions() == []


@pytest.mark.asyncio
async def test_chat_image_uses_control_session_and_returns_normal_reply(vision, monkeypatch):
    from unittest.mock import AsyncMock

    from starlette.websockets import WebSocketDisconnect
    import yuiro.main as main

    app, calls, payload = vision
    image_reply = asyncio.Event()
    events = []

    class Socket:
        query_params = {}
        accept = AsyncMock()

        async def receive_json(self):
            if not getattr(self, "submitted", False):
                self.submitted = True
                return {"type": "chat:user", "image": payload["image"],
                        "text": "看看图片", "reply_request_id": "pic-1"}
            await image_reply.wait()
            raise WebSocketDisconnect()

        async def send_json(self, event):
            events.append(event)
            if event["type"] == "chat:assistant":
                image_reply.set()

    state = main.app.state
    monkeypatch.setattr(main, "_authorized", lambda _: True)
    monkeypatch.setattr(main, "_send_session_ready", AsyncMock())
    monkeypatch.setattr(main, "_prepare_text_turn", AsyncMock())
    monkeypatch.setattr(main, "_speak_reply", AsyncMock())
    monkeypatch.setattr(main, "_note_memory_idle", lambda: None)
    monkeypatch.setattr(main, "_note_memory_session_end", lambda: None)
    monkeypatch.setattr(state, "characters", None, raising=False)
    monkeypatch.setattr(state, "sessions", SessionManager(), raising=False)
    monkeypatch.setattr(state, "agent_loop", app.state.agent_loop, raising=False)
    monkeypatch.setattr(state, "output_renderer", None, raising=False)
    monkeypatch.setattr(state, "voice_pipeline", None, raising=False)
    await asyncio.wait_for(main.control_channel(Socket()), 3)
    assert any(e["type"] == "chat:assistant" and e["reply_request_id"] == "pic-1"
               and e["text"] == "图上有一张白纸。" for e in events)
    messages, kwargs = calls[0]
    assert messages[-1]["content"][0]["text"] == "看看图片"
    assert kwargs["private_input"] and "tools" not in kwargs
