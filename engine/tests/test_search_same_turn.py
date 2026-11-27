"""搜索承诺/实时请求须同轮执行，沿用工具权限和取消链。"""
import ast
import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from yuiro.agent import AgentLoop, LLMChunk
from yuiro.agent.first_response import current_search_query


class Registry:
    def __init__(self):
        self.queries = []

    def schemas(self, toolset=None):
        return [{'type': 'function', 'function': {'name': 'web_search',
                'description': '搜索', 'parameters': {'type': 'object', 'properties': {}}}}]

    async def execute(self, name, args, task_id, approval_callback=None):
        self.queries.append(args['query'])
        return json.dumps({'status': 'ok', 'results': [{'title': '当前结果', 'snippet': '已查到'}]}, ensure_ascii=False)


class LLM:
    def __init__(self, replies):
        self.replies = iter(replies)
        self.messages = []

    async def stream_text(self, messages, tools=None, **kwargs):
        self.messages.append(messages)
        yield LLMChunk(kind='token', content=next(self.replies))
        yield LLMChunk(kind='done')


@pytest.mark.asyncio
@pytest.mark.parametrize('promise', ['让我帮你搜一下～', '我搜一下看看有没有这个东西。'])
async def test_promise_executes_and_answers_without_second_input(promise):
    registry = Registry()
    llm = LLM([promise, '{"answer":"根据刚才的检索，资料仍不足。","source_ids":["S1"]}'])
    agent = AgentLoop(llm=llm, tools_registry=registry, memory_retriever=None)
    chunks = [c async for c in agent.send('test', '讲讲millsage的情况')]
    assert len(registry.queries) == 1
    assert len(llm.messages) == 2
    assert any(c.kind == 'reset' for c in chunks)
    assert any(c.content == '根据刚才的检索，资料仍不足。' for c in chunks)
    assert any('已查到' in str(m) for m in llm.messages[-1])


@pytest.mark.asyncio
async def test_fake_search_claim_also_requires_a_real_receipt():
    registry = Registry()
    llm = LLM(['搜索ing...我搜到了一些。', '根据检索来源，资料仍不足。'])
    agent = AgentLoop(llm=llm, tools_registry=registry, memory_retriever=None)
    chunks = [c async for c in agent.send('test', '讲讲millsage的情况')]
    assert len(registry.queries) == 1
    assert any(c.kind == 'reset' for c in chunks)


@pytest.mark.asyncio
async def test_today_routes_search_before_llm_and_passes_clock():
    registry = Registry()
    llm = LLM(['检索结果只作参考。'])
    agent = AgentLoop(llm=llm, tools_registry=registry, memory_retriever=None)
    chunks = [c async for c in agent.send('test', '今天发生了什么大事')]
    assert len(registry.queries) == 1
    assert registry.queries[0] == current_search_query('今天发生了什么大事')
    assert len(llm.messages) == 1
    assert any('【本轮时钟】' in str(m) for m in llm.messages[0])
    assert any(c.kind == 'tool_result' for c in chunks)


@pytest.mark.asyncio
async def test_disabled_search_is_not_forced():
    registry = Registry()
    agent = AgentLoop(llm=LLM(['联网关闭，无法核实时事。']), tools_registry=registry,
                      memory_retriever=None)
    _ = [c async for c in agent.send('test', '今天有什么趣事', disabled_tools={'web_search'})]
    assert registry.queries == []


@pytest.mark.asyncio
@pytest.mark.parametrize('closing', ['当前结果是已查到。', '让我搜一下～'])
async def test_search_result_cannot_end_with_another_search_promise(closing):
    registry = Registry()
    llm = LLM(['我这就去翻今天的新闻，顺便看看有没有值得你操心的事。', closing])
    agent = AgentLoop(llm=llm, tools_registry=registry, memory_retriever=None)
    chunks = [c async for c in agent.send('test', '今天发生了什么大事')]
    final = []
    for chunk in chunks:
        if chunk.kind == 'reset':
            final.clear()
        elif chunk.kind == 'token':
            final.append(chunk.content)
    assert len(registry.queries) == 1
    assert len(llm.messages) == 2  # 搜索后承诺 → 本轮无工具收尾
    assert '当前结果' in ''.join(final)
    assert '让我搜一下' not in ''.join(final)


def test_social_and_local_requests_are_not_replaced_with_web_search():
    from yuiro.agent.first_response import promises_web_lookup
    assert current_search_query('今天有点累，陪我聊聊') is None
    assert current_search_query('今天星期几') is None
    assert not promises_web_lookup('让我搜一下你的文件', '查找我的文件')
    assert current_search_query('今天我的日记发生了什么有趣的事') is None
    assert not promises_web_lookup('让我搜一下', '账号密码是什么')


@pytest.mark.asyncio
async def test_warmup_task_is_shared_and_retryable_after_failure():
    tree = ast.parse((Path(__file__).parents[1] / 'yuiro/main.py').read_text(encoding='utf-8'))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == '_ensure_voice_warmup')
    entered = asyncio.Event()
    release = asyncio.Event()

    async def warmup(pipe):
        entered.set()
        await release.wait()

    scope = {'asyncio': asyncio, '_warmup_pipeline': warmup}
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'main.py', 'exec'), scope)  # noqa: S102 -- 仅提取仓库内指定函数，避免启动真实模型
    pipe = SimpleNamespace(is_ready=lambda: False)
    first = scope['_ensure_voice_warmup'](pipe)
    await entered.wait()
    assert scope['_ensure_voice_warmup'](pipe) is first
    first.cancel()
    await asyncio.gather(first, return_exceptions=True)
    second = scope['_ensure_voice_warmup'](pipe)
    assert second is not first
    release.set()
    await second


@pytest.mark.asyncio
async def test_briefing_fuses_two_queries_and_prioritizes_dated_sources():
    from datetime import datetime, timedelta, timezone

    from yuiro.tools.web_tool import WebSearchTool

    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    calls = []

    class Provider:
        async def search(self, query, top_k):
            calls.append(query)
            if '国内' in query:
                return {'results': [
                    {'url': 'https://a.test/1', 'published_at': today, 'snippet': '当日要闻'},
                    {'url': 'https://a.test/2', 'published_at': today, 'snippet': '另一要闻'}]}
            return {'results': [
                {'url': 'https://a.test/1', 'published_at': today, 'snippet': '当日要闻'},
                {'url': 'https://b.test/1', 'published_at': today, 'snippet': '科技新闻'},
                {'url': 'https://c.test/1', 'published_at': '2001-01-01', 'snippet': '旧背景'}]}

    result = json.loads(await WebSearchTool(provider=Provider()).run(
        {'query': '今天发生了什么大事'}, 'test'))
    assert len(calls) == 2
    assert [r['url'] for r in result['results']] == [
        'https://a.test/1', 'https://b.test/1', 'https://a.test/2']
    assert result['freshness'] == 'fresh'
    assert result['retrieval']['unique_candidates'] == 4


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', ['已有报道。[S1]', '【本轮工具结果】{"status":"ok"}',
    '错误引用。[S5]', '{"answer":"已有报道。","source_ids":["S1"]}'])
async def test_daily_output_is_checked_before_display_or_speech(reply):
    class DailyRegistry(Registry):
        async def execute(self, *args, **kwargs):
            result = json.loads(await super().execute(*args, **kwargs))
            result['retrieval'] = {'mode': 'daily_briefing'}
            result['results'][0]['source_id'] = 'S1'
            result['results'][0]['freshness'] = 'fresh'
            return json.dumps(result, ensure_ascii=False)

    agent = AgentLoop(llm=LLM([reply]), tools_registry=DailyRegistry(), memory_retriever=None)
    chunks = [c async for c in agent.send('test', '今天有什么大事')]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert '【本轮工具结果】' not in delivered
    assert '已有报道' in delivered or '当前结果' in delivered


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['daily_briefing', 'dated_query'])
@pytest.mark.parametrize('status', ['ok', 'empty', 'error'])
async def test_daily_reply_cannot_treat_stale_or_missing_sources_as_today(status, mode):
    class StaleRegistry(Registry):
        async def execute(self, *args, **kwargs):
            return json.dumps({'status': status, 'retrieval': {'mode': mode},
                'results': [{'source_id': 'S1', 'freshness': 'stale', 'title': '旧新闻'}]
                    if status == 'ok' else []}, ensure_ascii=False)

    reply = '{"answer":"把旧新闻说成今天发生的事。","source_ids":["S1"]}'
    agent = AgentLoop(llm=LLM([reply]), tools_registry=StaleRegistry(), memory_retriever=None)
    chunks = [c async for c in agent.send('test', '今天有什么大事')]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert '旧新闻' not in delivered
    assert ('未检索到' if status == 'ok' else '没有返回结果' if status == 'empty' else '未完成') in delivered


def test_asr_cold_load_is_single_instance_across_threads(monkeypatch):
    import sys
    import time
    from concurrent.futures import ThreadPoolExecutor

    from yuiro.audio import SenseVoiceASR

    created = []

    def build(**kwargs):
        model = object()
        created.append(model)
        time.sleep(.02)
        return model

    monkeypatch.setitem(sys.modules, 'funasr', SimpleNamespace(AutoModel=build))
    asr = SenseVoiceASR(device='cpu')
    with ThreadPoolExecutor(max_workers=2) as pool:
        models = list(pool.map(lambda _: asr._load_model(), range(2)))
    assert len(created) == 1
    assert models[0] is models[1]
