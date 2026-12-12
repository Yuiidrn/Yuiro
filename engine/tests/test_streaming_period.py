"""英语及混合输入的首段交付、交接与异常保护。全部使用本地合成的样本。"""
import asyncio
import importlib.util
from pathlib import Path

import pytest

from yuiro.agent import LLMChunk
from yuiro.audio.speech_text import sentence_boundary

_SCRIPT = Path(__file__).resolve().parents[2] / 'scripts/diag/first_sentence_audio.py'
_SPEC = importlib.util.spec_from_file_location('first_sentence_audio', _SCRIPT)
_PROBE = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_PROBE)


@pytest.mark.parametrize('text', [
    'I am here.', 'I am here. ', 'I am here. also', 'I am here... N',
    'Please ask Dr. Lin', 'Talk to Prof. Cox', 'I met J. R. Smith', 'the U.S. Navy',
    'Examples e.g. Apples', 'For instance i.e. A', 'chapter No. Three',
    'Use v3.14.72', 'Price is 13.45', '123456. First', 'Use api.example.com/path',
    'Visit https://example.com/name. Next', 'See [read this. Next](https://example.com)',
    'Use `this is code. Next`', '文字（本轮操作：Tool. Next）', 'OK. T',
])
def test_ambiguous_period_waits_for_a_confirmed_break(text):
    assert sentence_boundary(text, min_len=6) == -1


@pytest.mark.parametrize(('first', 'tail'), [
    ('I am here.', ' L'), ('嗯。I am here.', '我'), ('好了，I am here.', ' 我'),
    ('He said “hello.”', ' N'), ('OK. It works.', ' A'),
    ('Dr. Lin saw v3.14 on example.com today.', ' N'),
])
def test_single_character_lookahead_without_consuming_it(first, tail):
    assert sentence_boundary(first, min_len=6) == -1
    assert sentence_boundary(first+tail, min_len=6) == len(first)-1


class GatedProbe(_PROBE.Probe):
    def __init__(self, stage):
        super().__init__(('嗯。I am here.', ' Next', ' up. OK.'))
        self.stage = stage
        self.reached = asyncio.Event()
        self.finish = asyncio.Event()
        self.closed = asyncio.Event()

    async def block(self, stage):
        if self.stage == stage:
            self.reached.set()
            try:
                await asyncio.Event().wait()
            finally:
                self.closed.set()

    async def stream_text(self, messages, **kwargs):
        if kwargs.get('temperature') == 0:
            await self.block('translation')
            yield LLMChunk(kind='token', content='テストです。')
        else:
            yield LLMChunk(kind='token', content=self.chunks[0])
            yield LLMChunk(kind='token', content=self.chunks[1])
            await self.finish.wait()
            yield LLMChunk(kind='token', content=self.chunks[2])
        yield LLMChunk(kind='done')

    async def synthesize_segment(self, text):
        await self.block('tts')
        return await super().synthesize_segment(text)

    async def send_json(self, frame):
        await super().send_json(frame)
        if frame['type'] == 'tts:reply_audio':
            self.reached.set()


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['success', 'translation', 'tts', 'cancel'])
async def test_chat_speaks_before_tail_and_drops_late_generation(stage):
    probe = GatedProbe(stage)
    task = asyncio.create_task(probe.worker())
    try:
        await asyncio.wait_for(probe.reached.wait(), 1)
        assert not task.done()
        assert probe.frames[0]['type'] == 'chat:sentence'
        assert probe.frames[0]['text'] == probe.chunks[0]
        if stage == 'cancel':
            probe.agent_tasks['probe'].cancel()
        elif stage != 'success':
            probe.session.invalidate()
        probe.finish.set()
        await asyncio.wait_for(task, 1)
        if stage == 'success':
            await asyncio.gather(*probe.audio_tasks.values())
            # 逐句拼接保留空格；尾部短句不会再拆成两个请求，终帧只发送一次。
            result = probe.result()
            assert result['before_tail'] and result['sentences'] == 2
            assert all(text == 'テストです。' for text in probe.spoken)
        elif stage == 'cancel':
            assert [f['type'] for f in probe.frames] == [
                'chat:sentence', 'tts:reply_start', 'tts:reply_audio',
            ]
            assert probe.audio_tasks['probe'].cancelled()
        else:
            assert [f['type'] for f in probe.frames] == ['chat:sentence', 'tts:reply_start']
            assert probe.closed.is_set(), '变代时须回收在途翻译或 TTS'
            assert all(t.done() for t in probe.audio_tasks.values())
    finally:
        probe.finish.set()
        for child in (task, *probe.audio_tasks.values()):
            child.cancel()
        await asyncio.gather(task, *probe.audio_tasks.values(), return_exceptions=True)


@pytest.mark.asyncio
async def test_turn_invalidated_before_first_token_is_not_an_empty_reply():
    class StaleProbe(_PROBE.Probe):
        async def stream_text(self, messages, **kwargs):
            self.session.invalidate()
            yield LLMChunk(kind='token', content='This is obsolete.')

    probe = StaleProbe(())
    await probe.run()
    assert not probe.frames and not probe.spoken


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["before", "fallback"])
async def test_generation_changed_before_stream_or_during_single_reply(monkeypatch, stage):
    from types import SimpleNamespace

    from yuiro.netease import official_client

    probe = _PROBE.Probe(())
    scope = probe.worker.__globals__
    state = scope['app'].state

    async def preflight(*args):
        probe.session.invalidate()

    async def late_reply(text):
        probe.session.invalidate()
        return "过期回复"

    if stage == 'before':
        state.app_config.netease.enabled = True
        monkeypatch.setattr(official_client, 'context_command', preflight)
    else:
        state.agent_loop = None
        state.chat_responder = SimpleNamespace(reply=late_reply)
    with pytest.raises(asyncio.CancelledError):
        await scope['_agent_reply']("你好", "probe", session=probe.session)
    assert probe.session.generation == 1 and not probe.frames and not probe.spoken
