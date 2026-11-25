"""同一 AgentLoop 双语出口：原工具审批链、中文历史与格式/取消边界。"""
import asyncio
import json
import pytest
from test_agent_chat_reply import FakeRequiredLLM, FakeRegistry
from yuiro.agent import AgentLoop, LLMChunk
from yuiro.audio.output import OutputSentence, translated_sentences, translated_sentences_prefetch

PAIR = json.dumps({'sentences':[{'ja':'一緒にゆっくり休みましょう。','zh':'我们一起慢慢休息吧。'}]}, ensure_ascii=False)

@pytest.mark.asyncio
async def test_final_pairs_leave_history_chinese_and_tools_normal():
    llm = FakeRequiredLLM([{'tool':'app_open', 'args':{'name':'记事本'}}, {'token':'我们一起慢慢休息吧。'}])
    reg = FakeRegistry()
    loop = AgentLoop(llm=llm, tools_registry=reg, memory_retriever=None, history_inject=True)
    out = [c async for c in loop.send('pair-tools', '请检查一下应用', bilingual_output=True)]
    assert reg.executed == ['app_open']
    assert 'response_format' not in llm.last_kwargs
    pairs = [c for c in out if c.kind == 'sentence']
    assert not pairs  # 完整工具决策/复杂收尾保持原中文协议，避免格式压制tool_call
    history = loop._history['pair-tools']
    answers = [m['content'] for m in history if m['role']=='assistant']
    assert answers == ['我们一起慢慢休息吧。']
    assert all('"ja"' not in a for a in answers)

@pytest.mark.asyncio
async def test_late_tool_call_rolls_back_presented_pair():
    class Late(FakeRequiredLLM):
        async def stream_text(self, messages, tools=None, **kwargs):
            if not self._idx:
                self._idx += 1
                yield LLMChunk(kind='token', content=PAIR)
                yield LLMChunk(kind='tool_call', tool_name='app_open', tool_args={'name':'记事本'})
            else:
                yield LLMChunk(kind='token', content=PAIR)
    loop = AgentLoop(llm=Late([]), tools_registry=FakeRegistry(), memory_retriever=None, history_inject=True)
    out = [c async for c in loop.send('reset', '你好', bilingual_output=True)]
    kinds = [c.kind for c in out]
    assert kinds.count('sentence') == 2
    assert kinds.index('sentence') < kinds.index('reset')
    assert [m['content'] for m in loop._history['reset'] if m['role']=='assistant'] == ['我们一起慢慢休息吧。']

@pytest.mark.asyncio
@pytest.mark.parametrize('bad', ['```json\n'+PAIR, '{"ja":"こんにちは。"',
                                '{"ja":"<motion>こんにちは。","zh":"你好。"}'])
async def test_bad_format_never_leaks_or_speaks_structure(bad):
    loop = AgentLoop(llm=FakeRequiredLLM([{'token':bad}]),tools_registry=FakeRegistry(),memory_retriever=None, history_inject=True)
    out = [c async for c in loop.send('bad', '你好', bilingual_output=True)]
    assert not [c for c in out if c.kind=='sentence']
    assert any(c.kind=='reset' for c in out)
    visible = ''.join(c.content for c in out if c.kind=='token')
    assert '双语回复' in visible and '"ja"' not in visible and '<motion>' not in visible

@pytest.mark.asyncio
async def test_cancel_partial_pair_closes_provider_without_delivery():
    entered, closed = asyncio.Event(), asyncio.Event()
    class Slow(FakeRequiredLLM):
        async def stream_text(self,*args,**kwargs):
            try:
                yield LLMChunk(kind='token',content='{"ja":"こんにちは。"')
                entered.set()
                await asyncio.sleep(30)
            finally:
                closed.set()
    loop = AgentLoop(llm=Slow([]),tools_registry=FakeRegistry(),memory_retriever=None, history_inject=True)
    out=[]
    async def consume():
        async for c in loop.send('cancel','你好',bilingual_output=True):
            out.append(c)
    task=asyncio.create_task(consume());await entered.wait();task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set() and not out
    assert not loop._history.get('cancel')

@pytest.mark.asyncio
@pytest.mark.parametrize('translator',[translated_sentences,translated_sentences_prefetch])
async def test_valid_pairs_skip_translation_and_keep_order(translator):
    async def source():
        yield OutputSentence('我们一起慢慢休息吧。','一緒にゆっくり休みましょう。')
        yield OutputSentence('我会陪着你。','そばにいますよ。')
    async def forbidden(text):
        raise AssertionError('no separate translation request')
    out=[v async for v in translator(source(),forbidden,lambda:None)]
    assert out==['一緒にゆっくり休みましょう。','そばにいますよ。']


def test_envelope_pair_streams_before_close_and_rejects_trailing_or_duplicates():
    from yuiro.agent.bilingual_output import EnvelopeParser
    parser = EnvelopeParser()
    pair = json.dumps({'ja':'そばにいますよ。','zh':'我会陪着你。'},ensure_ascii=False)
    assert parser.feed('{"sentences":['+pair) == [{'ja':'そばにいますよ。','zh':'我会陪着你。'}]
    assert parser.feed(']}',final=True)==[]
    with pytest.raises(ValueError):
        parser.feed('额外内容')
    with pytest.raises(ValueError):
        EnvelopeParser().feed('{"sentences":[{"ja":"こんにちは。","ja":"こんばんは。","zh":"你好。"}]}',final=True)

def test_envelope_character_chunks_match_complete_and_no_empty_trailing_comma():
    from yuiro.agent.bilingual_output import EnvelopeParser
    parser = EnvelopeParser();out=[]
    for char in PAIR:
        out.extend(parser.feed(char))
    parser.feed('',final=True)
    assert len(out)==1
    for invalid in ['{"sentences":[]}',PAIR[:-2]+',]}',PAIR[:-1]+',"extra":1}']:
        with pytest.raises(ValueError):
            EnvelopeParser().feed(invalid,final=True)


def test_only_exact_terminal_fence_can_be_normalized():
    from yuiro.agent.bilingual_output import EnvelopeParser
    parser=EnvelopeParser()
    out=[]
    for char in PAIR+'\n```': out.extend(parser.feed(char))
    parser.feed('',final=True)
    assert len(out)==1 and parser.wrapper_normalized
    with pytest.raises(ValueError):
        EnvelopeParser().feed(PAIR+'```多余文字',final=True)


@pytest.mark.asyncio
async def test_deterministic_action_closing_can_use_pairs_after_original_tool():
    llm=FakeRequiredLLM([{'token':PAIR}]);reg=FakeRegistry()
    loop=AgentLoop(llm=llm,tools_registry=reg,memory_retriever=None,history_inject=True)
    out=[c async for c in loop.send('closing','打开记事本',bilingual_output=True)]
    assert reg.executed==['app_open']
    assert [c.speech_text for c in out if c.kind=='sentence']==['一緒にゆっくり休みましょう。']
    assert llm.last_kwargs['response_format']=={'type':'json_object'}
