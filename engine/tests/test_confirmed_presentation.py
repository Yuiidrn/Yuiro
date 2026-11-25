import asyncio

import pytest
from test_tts_streaming import FakeASR, _RecordingTTS, _SPEECH_STUB

from yuiro.audio import VoicePipeline


@pytest.mark.asyncio
async def test_voice_confirmed_sentence_precedes_tts_and_reset_discards_old_sentence():
    events, played = [], []
    first_seen = asyncio.Event()
    class SlowTTS(_RecordingTTS):
        async def synthesize_segment(self, text):
            if text == '这是旧的完整句子。':
                await asyncio.Event().wait()
            return await super().synthesize_segment(text)
    async def emit(sid, kind, payload):
        events.append((kind, payload))
        if kind == 'llm:sentence':
            first_seen.set()
    async def llm(text, sid, on_sentence):
        await on_sentence('这是旧的完整句子。')
        assert first_seen.is_set() and not played
        await asyncio.sleep(0)
        await on_sentence.reset()
        await on_sentence('这是新的完整句子。')
        return '这是新的完整句子。'
    async def play(sid, part):
        played.append(part.wav.decode())
    pipe = VoicePipeline(asr=FakeASR(), tts=SlowTTS(), asr_lock_cool_ms=0,
                         sentence_llm_callback=llm, event_callback=emit, play_callback=play)
    pipe._audio['s'] = [_SPEECH_STUB]
    await asyncio.wait_for(pipe.on_speech_end('s'), 2)
    task = pipe._speak_tasks.get('s')
    if task:
        await asyncio.wait_for(task, 2)
    assert [p['text'] for k, p in events if k == 'llm:sentence'] == [
        '这是旧的完整句子。', '这是新的完整句子。']
    assert 'llm:reset' in [k for k, _ in events]
    assert played == ['这是新的完整句子。']


@pytest.mark.asyncio
async def test_voice_validated_pair_reaches_actual_tts_without_translation():
    from yuiro.audio.output import OutputSentence
    tts = _RecordingTTS()
    events = []
    async def llm(text, sid, on_sentence):
        await on_sentence(OutputSentence('我们一起慢慢休息吧。','一緒にゆっくり休みましょう。'))
        return '我们一起慢慢休息吧。'
    async def render(text, kind):
        assert kind != 'speak', 'same AgentLoop pair must bypass independent translation'
        return str(text)
    async def emit(sid, kind, payload):
        events.append((kind,payload))
    pipe = VoicePipeline(asr=FakeASR(),tts=tts,asr_lock_cool_ms=0,
                         sentence_llm_callback=llm,event_callback=emit)
    pipe._render_text = render
    pipe._audio['pair'] = [_SPEECH_STUB]
    await asyncio.wait_for(pipe.on_speech_end('pair'),2)
    task=pipe._speak_tasks.get('pair')
    if task:
        await asyncio.wait_for(task,2)
    assert tts.calls == ['一緒にゆっくり休みましょう。']
    assert [p['text'] for k,p in events if k=='llm:sentence']==['我们一起慢慢休息吧。']
