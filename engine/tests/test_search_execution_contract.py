"""真实AgentLoop的检索触发/回执/交付边界；不访问网络或用户记忆。"""
import asyncio
import json

import pytest
from test_search_same_turn import LLM, Registry

from yuiro.agent import AgentLoop
from yuiro.agent.first_response import (
    claims_web_lookup,
    current_search_query,
    entity_search_query,
)
from yuiro.context.search_evidence import compact_briefing, prepare_search_result
from yuiro.search_presentation import wants_source_card


@pytest.mark.parametrize('text,query', [
    ('联网检索：millsage', 'millsage'), ('请帮我搜索一下 millsage', 'millsage'),
    ('查一下BanG Dream新乐队', 'BanG Dream新乐队'), ('搜索millsage音乐', 'millsage音乐'),
])
def test_explicit_query_is_deterministic(text, query):
    assert current_search_query(text) == query


@pytest.mark.parametrize('text', [
    '不要联网检索millsage', '不用搜索，今天有什么大事', '搜索我的聊天记录',
    '搜索密码', '解释“联网检索：millsage”这句话', '播放millsage', '今天我很累',
    '你知道我是谁吗', '你知道我的同事吗',
])
def test_private_negative_quoted_social_not_automatically_searched(text):
    assert current_search_query(text) is None
    assert entity_search_query(text) is None


@pytest.mark.parametrize('reply', ['我查了一下，没有找到相关的信息。',
    '我刚查了一下——目前还没有这个乐队的正式信息。', '我搜了一下，没结果。'])
def test_claim_wording_no_longer_evades_guard(reply):
    assert claims_web_lookup(reply, '说说millsage')


class EvidenceRegistry(Registry):
    def __init__(self, status='ok'):
        super().__init__()
        self.status = status

    async def execute(self, name, args, task_id, approval_callback=None):
        self.queries.append(args['query'])
        return json.dumps({'status': self.status, 'results': [
            {'title': 'millsage官方介绍', 'snippet': '属于音乐企划的乐队。',
             'url': 'https://example.org/band', 'published_at': '2025-01-01'}]
             if self.status == 'ok' else []}, ensure_ascii=False)


class Events:
    def __init__(self):
        self.frames = []

    async def publish(self, event):
        self.frames.append(event)


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['你知道millsage吗', '联网检索：millsage'])
async def test_search_happens_before_llm_and_unverified_text_is_never_delivered(question):
    registry, events = EvidenceRegistry(), Events()
    llm = LLM(['我查了一下，没有相关资料。'])
    agent = AgentLoop(llm, registry, None, events=events)
    chunks = [c async for c in agent.send('contract', question)]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert registry.queries == ['millsage']
    assert len(llm.messages) == 1
    assert '没有相关资料' not in delivered
    assert 'millsage官方介绍' in delivered
    states = [e.payload.get('search_state') for e in events.frames if e.type == 'agent.activity']
    assert states == ['searching', 'sources', 'insufficient']
    assert any(e.type == 'agent.result' for e in events.frames)


@pytest.mark.asyncio
async def test_old_public_entity_evidence_is_valid_and_json_is_not_spoken():
    registry = EvidenceRegistry()
    agent = AgentLoop(LLM(['{"answer":"这是一个音乐企划里的乐队。","source_ids":["S1"]}']), registry, None)
    chunks = [c async for c in agent.send('contract', '你知道millsage吗')]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert delivered == '这是一个音乐企划里的乐队。'


@pytest.mark.asyncio
@pytest.mark.parametrize('status,expected', [('error', '未完成'), ('empty', '没有返回结果'),
    ('need_choice', '歧义')])
async def test_failure_empty_and_ambiguity_remain_distinct(status, expected):
    events, registry = Events(), EvidenceRegistry(status)
    agent = AgentLoop(LLM(['{"answer":"不存在这个乐队。","source_ids":["S1"]}']), registry, None, events=events)
    chunks = [c async for c in agent.send('contract', '联网检索：millsage')]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert expected in delivered
    assert '不存在这个乐队' not in delivered


@pytest.mark.asyncio
async def test_disabled_search_cannot_be_faked_by_model():
    events, registry = Events(), EvidenceRegistry()
    agent = AgentLoop(LLM(['我查了一下，没有相关信息。']), registry, None, events=events)
    chunks = [c async for c in agent.send('contract', '联网检索：millsage', disabled_tools={'web_search'})]
    assert not registry.queries
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert '尚未联网核实' in delivered and '我查了一下' not in delivered
    assert any(e.payload.get('search_state') == 'not_searched' for e in events.frames)


@pytest.mark.asyncio
async def test_cancellation_during_search_delivers_no_late_receipt_or_answer():
    entered, release = asyncio.Event(), asyncio.Event()

    class Slow(EvidenceRegistry):
        async def execute(self, *args, **kwargs):
            entered.set()
            await release.wait()
            return await super().execute(*args, **kwargs)

    agent = AgentLoop(LLM(['不应执行']), Slow(), None)
    chunks = []

    async def consume():
        async for chunk in agent.send('contract', '联网检索：millsage'):
            chunks.append(chunk)

    task = asyncio.create_task(consume())
    await entered.wait()
    agent._generations['contract'] += 1
    release.set()
    await task
    assert not any(c.kind in ('token', 'sentence', 'tool_result') for c in chunks)


def test_generic_receipt_keeps_all_ids_in_context_and_source_card_optout():
    raw = prepare_search_result(json.dumps({'status': 'ok', 'results': [
        {'title': '题' * 200, 'snippet': '内容' * 1000, 'url': 'https://a.test/' + 'x' * 2000}
        for _ in range(5)]}))
    compact = compact_briefing(raw)
    assert len(compact) <= 1950
    assert [r['source_id'] for r in json.loads(compact)['results']] == ['S1', 'S2', 'S3', 'S4', 'S5']
    assert wants_source_card('你知道millsage吗', automatic=True)
    assert not wants_source_card('不要来源卡片', automatic=True)


@pytest.mark.asyncio
async def test_optout_does_not_leak_claim_and_does_not_search():
    registry = EvidenceRegistry()
    agent = AgentLoop(LLM(['我刚查了一下，没有信息。']), registry, None)
    chunks = [c async for c in agent.send('contract', '不要联网，介绍一下millsage')]
    assert not registry.queries
    assert '我刚查了一下' not in ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))


@pytest.mark.asyncio
async def test_model_decides_fallback_does_not_deliver_claim_before_receipt():
    registry = EvidenceRegistry()
    reply = '{"answer":"这是音乐企划的乐队。","source_ids":["S1"]}'
    agent = AgentLoop(LLM(['我刚查了一下，没有信息。', reply]), registry, None)
    chunks = [c async for c in agent.send('contract', '讲讲millsage的情况')]
    delivered = ''.join(c.content for c in chunks if c.kind in ('token', 'sentence'))
    assert len(registry.queries) == 1
    assert delivered == '这是音乐企划的乐队。'


def test_followup_context_expires_and_respects_boundaries():
    from yuiro.agent.first_response import recent_search_query
    notes = ['近期联网主题：' + json.dumps({'query': 'millsage', 'at': 100})]
    assert recent_search_query('那她们成员呢', notes, 110) == 'millsage 那她们成员呢'
    assert recent_search_query('真的吗？', notes, 281) is None
    assert recent_search_query('那Python是什么', notes, 110) is None
    assert recent_search_query('那我的日记呢', notes, 110) is None
    assert recent_search_query('那她们成员呢', [], 110) is None


@pytest.mark.asyncio
async def test_followup_reuses_only_same_session_search_context():
    registry = EvidenceRegistry()
    reply = '{"answer":"一个乐队。","source_ids":["S1"]}'
    agent = AgentLoop(LLM([reply, reply]), registry, None)
    _ = [c async for c in agent.send('one', '你知道millsage吗')]
    _ = [c async for c in agent.send('one', '那她们成员呢')]
    assert registry.queries == ['millsage', 'millsage 那她们成员呢']
    assert not agent._state.get('two')
    agent._state.clear('one')
    assert not agent._state.get('one')
