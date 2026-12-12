import asyncio
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI

from yuiro.avatar.semantics import reaction_eligible, router


def fixture_semantic_worker(conn, _config, _unused):
    try:
        conn.send(("ready", {"kind": "semantic-test"}))
        while True:
            request_id, _command, _payload = conn.recv()
            conn.send(("result", request_id, {"status": "selected", "category": "warm"}))
    except (EOFError, OSError):
        pass
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_existing_process_protocol_and_explicit_release(tmp_path):
    from yuiro.avatar.semantics import IsolatedSemanticSelector

    model = IsolatedSemanticSelector(tmp_path, target=fixture_semantic_worker)
    app = make_app(model)
    app.state.reaction_model = model
    try:
        await asyncio.to_thread(model.warmup)
        assert model.backend.ready
        assert (await asyncio.to_thread(model.choose, "你好"))["category"] == "warm"
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as c:
            assert (await c.delete("/api/avatar/reaction")).status_code == 401
            c.headers["x-yuiro-secret"] = "fixture"
            assert (await c.delete("/api/avatar/reaction")).json()["status"] == "released"
        assert not model.backend.ready and app.state.reaction_selector is None
        with pytest.raises(RuntimeError, match='released'):
            await asyncio.to_thread(model.warmup)
        with pytest.raises(RuntimeError, match='released'):
            await asyncio.to_thread(model.choose, '你好')
    finally:
        await asyncio.to_thread(model.close)


def make_app(selector):
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"))
    app.state.characters = SimpleNamespace(
        switching=False, revision=2, store=SimpleNamespace(active=lambda: "hotaru")
    )
    app.state.reaction_selector = selector
    return app


@pytest.mark.parametrize(
    "text",
    [
        "翻译我很难过",
        "他说“我很难过”",
        "我并不难过",
        "私は悲しくない",
        "嬉しいという言葉の意味を教えて",
        "这是角色台词：我非常喜欢你。",
        "キャラクターのセリフです。",
    ],
)
def test_context_guard(text):
    assert not reaction_eligible(text)


def test_trained_candidate_abstains_and_guards_before_inference():
    from yuiro.avatar.gesture_semantics import GestureClassifier

    # 不在单元测试加载第三方模型；只核对生产边界决策，真实推理另作离线/接口验收。
    selector = object.__new__(GestureClassifier)
    calls = []

    def classify(text, kind):
        calls.append((text, kind))
        return {"category": "warm", "label": "loving1", "score": .8}

    selector.classify = classify
    assert selector.choose("请翻译：我失去了朋友。")['reason'] == 'context-guard'
    assert not calls
    result = selector.choose("你一直陪着我，我很安心。")
    assert result['status'] == 'selected' and result['model'] == 'reachy-gestures'
    assert calls[-1][1] == 'react'
    selector.classify = lambda text, kind: {"category": "neutral", "label": "none", "score": .9}
    assert selector.choose("我在看一份文件。")['status'] == 'skipped'


def test_say_label_mapping_and_abstention():
    from yuiro.avatar.gesture_semantics import GestureClassifier, delivery_emotion

    assert delivery_emotion('amazed1', .8) == 'surprised'
    assert delivery_emotion('thoughtful2', .8) == 'thinking'
    assert delivery_emotion('helpful1', .99) is None
    assert delivery_emotion('laughing2', .54999) is None
    selector = object.__new__(GestureClassifier)
    seen = []

    def classify(text, kind):
        seen.append(kind)
        return {'label': 'loving1', 'score': .8, 'category': 'warm'}

    selector.classify = classify
    result = selector.choose('能陪着你，对我来说很特别。', 'say')
    assert result['emotion'] == 'shy' and 'category' not in result and seen == ['say']
    with pytest.raises(ValueError):
        selector.choose('hello', 'unknown')


@pytest.mark.asyncio
async def test_say_endpoint_direction_and_validation():
    calls = []

    def choose(text, kind='react'):
        calls.append(kind)
        return {'status': 'selected', 'emotion': 'thinking'}

    app = make_app(SimpleNamespace(choose=choose))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test',
                                headers={'x-yuiro-secret': 'fixture'}) as client:
        data = {'text': '两条路各有代价，我得再掂量一下。', 'kind': 'say',
                'character_id': 'hotaru', 'character_revision': 2}
        assert (await client.post('/api/avatar/reaction', json=data)).json()['emotion'] == 'thinking'
        assert calls == ['say']
        assert (await client.post('/api/avatar/reaction', json={**data, 'kind': []})).status_code == 422


@pytest.mark.asyncio
async def test_explicit_warmup_requires_owner_but_no_text_or_classification():
    def unexpected(text):
        raise AssertionError('prewarm must not classify an invented sentence')

    app = make_app(SimpleNamespace(choose=unexpected))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        data = {'warm_only': True, 'character_id': 'hotaru', 'character_revision': 2}
        assert (await client.post('/api/avatar/reaction', json=data)).status_code == 401
        client.headers['x-yuiro-secret'] = 'fixture'
        assert (await client.post('/api/avatar/reaction', json=data)).json()['status'] == 'ready'
        assert (await client.post('/api/avatar/reaction', json={**data, 'character_revision': 1})).status_code == 409
        assert not hasattr(app.state, 'reaction_job')


@pytest.mark.asyncio
async def test_missing_warmup_assets_are_explicitly_unavailable(monkeypatch, tmp_path):
    monkeypatch.setenv('YUIRO_MODELS_DIR', str(tmp_path))
    app = make_app(None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test',
                                headers={'x-yuiro-secret': 'fixture'}) as client:
        data = {'warm_only': True, 'character_id': 'hotaru', 'character_revision': 2}
        result = (await client.post('/api/avatar/reaction', json=data)).json()
        assert result == {'status': 'unavailable', 'reason': 'model-not-installed'}
        assert not hasattr(app.state, 'reaction_loading')


@pytest.mark.asyncio
async def test_owner_context_and_stateless_candidate():
    calls = []

    def choose(text):
        calls.append(text)
        return {"status": "selected", "category": "concern", "reason": "local-semantic"}

    app = make_app(SimpleNamespace(choose=choose))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        payload = {
            "text": "回家只想躺在被子里。",
            "character_id": "hotaru",
            "character_revision": 2,
        }
        assert (await c.post("/api/avatar/reaction", json=payload)).status_code == 401
        c.headers["x-yuiro-secret"] = "fixture"
        response = await c.post("/api/avatar/reaction", json=payload)
        assert response.json()["category"] == "concern" and len(calls) == 1
        guarded = await c.post("/api/avatar/reaction", json={**payload, "text": "翻译“我很难过”"})
        assert guarded.json()["reason"] == "context-guard" and len(calls) == 1
        assert (
            await c.post("/api/avatar/reaction", json={**payload, "character_revision": 1})
        ).status_code == 409
        assert (await c.post("/api/avatar/reaction", content=b"x" * 9000)).status_code == 413
        assert not hasattr(app.state, "conversation"), "candidate endpoint must not own dialogue"


@pytest.mark.asyncio
async def test_budget_and_role_change_drop_inflight_result():
    def choose(text):
        time.sleep(0.2)
        return {"status": "selected", "category": "joy"}

    app = make_app(SimpleNamespace(choose=choose))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"x-yuiro-secret": "fixture"},
    ) as c:
        payload = {"text": "我终于交上作品了。", "character_id": "hotaru", "character_revision": 2}
        started = time.monotonic()
        response = await c.post("/api/avatar/reaction", json=payload)
        assert response.json()["reason"] == "budget" and time.monotonic() - started < 0.19
        second = await c.post("/api/avatar/reaction", json=payload)
        assert second.json()["reason"] == "busy"
        await app.state.reaction_job

        def short(text):
            time.sleep(0.05)
            return {"status": "selected", "category": "joy"}

        app.state.reaction_selector = SimpleNamespace(choose=short)
        task = asyncio.create_task(c.post("/api/avatar/reaction", json=payload))
        await asyncio.sleep(0.015)
        app.state.characters.revision = 3
        assert (await task).status_code == 409
