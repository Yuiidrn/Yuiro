import asyncio
import json

import httpx
import pytest

from yuiro.agent.turn_policy import TurnPolicy
from yuiro.tools.web_tool import DeepSeekSearchProvider, SearchUnavailable, WebSearchTool


@pytest.mark.asyncio
async def test_transient_retry_and_auth_never_retry(monkeypatch):
    original = httpx.AsyncClient
    for status, expected in [(503, 2), (401, 1), (402, 1)]:
        calls = []
        def handler(request):
            calls.append(1)
            return httpx.Response(status if len(calls)==1 else 200, json={'results':[]})
        monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw:original(**kw,transport=httpx.MockTransport(handler)))
        provider = DeepSeekSearchProvider(api_key='fixture', max_attempts=2)
        if status == 503:
            assert (await provider.search('q', 3))['results']==[]
        else:
            with pytest.raises(SearchUnavailable):
                await provider.search('q', 3)
        assert len(calls)==expected


@pytest.mark.asyncio
async def test_error_empty_not_user_confirmation_or_permanent_success():
    class Provider:
        async def search(self,*args):
            return {'results':[]}
    result=json.loads(await WebSearchTool(provider=Provider()).run({'query':'今天'}, 'test'))
    assert result['status']=='empty'
    policy=TurnPolicy()
    policy.note_result('key',result['status'])
    assert policy.skip_reason('key') is None
    policy.note_result('key',result['status'])
    assert policy.skip_reason('key')=='skipped'


@pytest.mark.asyncio
async def test_old_dates_never_marked_current():
    class Provider:
        async def search(self,*args):
            return {'results':[{'published_at':'2001-01-01'},{'published_at':''},
                               {'published_at':'2099-01-01'}]}
    result=json.loads(await WebSearchTool(provider=Provider()).run({'query':'今日新闻'}, 'test'))
    assert result['freshness']=='unverified'
    assert [r['freshness'] for r in result['results']]==['stale','unknown','future']


@pytest.mark.asyncio
async def test_cancel_releases_search_capacity(monkeypatch):
    original=httpx.AsyncClient
    gate=asyncio.Event()
    async def handler(request):
        await gate.wait()
        return httpx.Response(200,json={'results':[]})
    monkeypatch.setattr(httpx,'AsyncClient',lambda **kw:original(**kw,transport=httpx.MockTransport(handler)))
    provider=DeepSeekSearchProvider(api_key='fixture')
    tasks=[asyncio.create_task(provider.search('q',3)) for _ in range(2)]
    await asyncio.sleep(.01)
    with pytest.raises(SearchUnavailable,match='繁忙'):
        await provider.search('q',3)
    for task in tasks:task.cancel()
    await asyncio.gather(*tasks,return_exceptions=True)
    gate.set()
    assert (await provider.search('q',3))['results']==[]


@pytest.mark.asyncio
async def test_deadline_includes_retry_wait_and_retry_after_is_respected(monkeypatch):
    original = httpx.AsyncClient
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={'Retry-After': '10'})

    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(
        **kw, transport=httpx.MockTransport(handler)))
    with pytest.raises(SearchUnavailable) as error:
        await DeepSeekSearchProvider(api_key='fixture', timeout_s=.05,
                                     max_attempts=2).search('q', 3)
    assert error.value.code == 'http_429'
    assert len(calls) == 1  # 不够预算等待 Retry-After，不立即再次撞限流。

    async def slow(request):
        await asyncio.sleep(1)

    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(
        **kw, transport=httpx.MockTransport(slow)))
    started = asyncio.get_running_loop().time()
    with pytest.raises(SearchUnavailable):
        await DeepSeekSearchProvider(api_key='fixture', timeout_s=.05,
                                     max_attempts=2).search('q', 3)
    assert asyncio.get_running_loop().time() - started < .5


@pytest.mark.asyncio
async def test_large_response_stops_reading_and_closes_without_retry(monkeypatch):
    class Body(httpx.AsyncByteStream):
        read_chunks = 0
        closed = False

        async def __aiter__(self):
            for _ in range(1000):
                self.read_chunks += 1
                yield b'x' * 16384

        async def aclose(self):
            self.closed = True

    body = Body()
    original = httpx.AsyncClient
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, stream=body)

    monkeypatch.setattr(httpx, 'AsyncClient', lambda **kw: original(
        **kw, transport=httpx.MockTransport(handler)))
    with pytest.raises(SearchUnavailable) as error:
        await DeepSeekSearchProvider(api_key='fixture', max_attempts=2).search('q', 3)
    assert error.value.code == 'response_too_large'
    assert body.read_chunks == 17  # 256KiB预算 + 一个16KiB检测块
    assert body.closed
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_refine_receives_source_identity_and_freshness():
    from yuiro.agent import LLMChunk
    from yuiro.config import SearchConfig

    prompts = []

    class Provider:
        async def search(self, *args):
            return {'results': [{'title': '旧报道', 'published_at': '2001-01-01', 'snippet': '背景'},
                                {'title': '无日期传闻', 'snippet': '未证实'}]}

    class LLM:
        async def stream_text(self, messages):
            prompts.append(messages[0]['content'])
            yield LLMChunk(kind='token', content='材料不足。[S1]')

    value = json.loads(await WebSearchTool(config=SearchConfig(refine_results=True),
        provider=Provider(), llm_getter=lambda: LLM()).run({'query': '今日新闻'}, 'fixture'))
    assert [row['source_id'] for row in value['results']] == ['S1', 'S2']
    assert '[S1]' in prompts[0] and 'freshness=stale' in prompts[0]
    assert '[S2]' in prompts[0] and 'freshness=unknown' in prompts[0]
