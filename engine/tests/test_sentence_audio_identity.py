"""HTTP句界可证明；持续WS不虚构句界。"""
import pytest
import asyncio

from yuiro.audio import TTSTaskManager
from yuiro.audio.output import sentence_audio
from yuiro.audio.providers import AudioSegment


@pytest.mark.asyncio
async def test_text_http_starts_second_sentence_before_first_completes():
    gate = asyncio.Event()
    both = asyncio.Event()
    started = []
    class Provider:
        async def synthesize_stream(self, text):
            started.append(text)
            if len(started) == 2:
                both.set()
            await gate.wait()
            yield AudioSegment(text.encode(), 24000, [])
    async def source():
        yield 'first'
        yield 'second'
    async def consume():
        return [part.wav async for part in sentence_audio(Provider(), source())]
    task = asyncio.create_task(consume())
    try:
        await asyncio.wait_for(both.wait(), 1)
        gate.set()
        assert await task == [b'first', b'second']
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


@pytest.mark.asyncio
async def test_http_sentence_identity_preserves_boundaries_and_fragments():
    class Provider:
        async def synthesize_stream(self, text):
            for _ in range(2):
                yield AudioSegment(text.encode(), 24000, [])

    async def source():
        yield 'first'
        yield 'second'

    result = [s async for s in sentence_audio(Provider(), source())]
    assert result[0].sentence_text == 'first'
    assert result[2].sentence_text == 'second'
    assert not hasattr(result[1], 'sentence_text')
    assert [(s.sentence_index, s.sentence_start) for s in result] == [
        (0, True), (0, False), (1, True), (1, False),
    ]


@pytest.mark.asyncio
async def test_continuous_session_does_not_invent_sentence_boundaries():
    class Session:
        async def stream(self, source):
            async for _ in source:
                yield AudioSegment(b'audio', 24000, [], streaming=True, stream_id='one-turn')

    async def source():
        yield 'first'
        yield 'second'

    result = [s async for s in sentence_audio(None, source(), prepared=Session())]
    assert len(result) == 2
    assert all(not hasattr(s, 'sentence_index') for s in result)


@pytest.mark.asyncio
async def test_failed_http_sentence_is_reported_and_next_sentence_keeps_identity():
    class Provider:
        async def synthesize_stream(self, text):
            if text == 'bad':
                raise RuntimeError('network')
            yield AudioSegment(b'audio', 24000, [])
    async def source():
        yield 'bad'
        yield '嬉しい！'
    failures = []
    result = [s async for s in sentence_audio(Provider(), source(), on_error=lambda: failures.append(1))]
    assert failures == [1]
    assert len(result) == 1
    assert (result[0].sentence_index, result[0].sentence_start, result[0].sentence_emotion) == (1, True, 'happy')


@pytest.mark.asyncio
async def test_manager_counts_sentence_failures_and_allows_following_sentence():
    class Provider:
        async def synthesize_stream(self, text):
            if text == 'bad':
                raise RuntimeError('network')
            yield AudioSegment(b'audio', 24000, [])
    manager = TTSTaskManager(Provider())
    await manager.enqueue(1, 'bad')
    await manager.enqueue(2, 'good')
    await manager.finish()
    assert not (await manager.wait_next()).wav
    assert (await manager.wait_next()).wav == b'audio'
    assert manager.failures == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('enabled', [True, False])
async def test_voice_manager_does_not_mislabel_continuous_stream(enabled):
    class Provider:
        async def synthesize_stream(self, text):
            yield AudioSegment(b'one', 24000, [])
            yield AudioSegment(b'two', 24000, [])

    manager = TTSTaskManager(Provider(), sentence_identity=enabled)
    await manager.enqueue(1, 'hello')
    await manager.finish()
    first, second = await manager.wait_next(), await manager.wait_next()
    if enabled:
        assert (first.sentence_index, first.sentence_start) == (0, True)
        assert (second.sentence_index, second.sentence_start) == (0, False)
    else:
        assert not hasattr(first, 'sentence_index')
        assert not hasattr(second, 'sentence_index')


@pytest.mark.asyncio
async def test_display_semantics_survive_translation_into_audio_sentence():
    from yuiro.audio.output import SpokenSentence
    class Provider:
        async def synthesize_stream(self, text):
            assert text == 'ようやく芽が出た。'
            yield AudioSegment(b'audio', 24000, [])
    async def source():
        yield SpokenSentence('ようやく芽が出た。', '终于长出了新芽。')
    result = [s async for s in sentence_audio(Provider(), source())]
    assert result[0].sentence_text == '终于长出了新芽。'


@pytest.mark.asyncio
async def test_prefetched_translation_keeps_same_sentence_display_text():
    from yuiro.audio.output import translated_sentences_prefetch
    async def source():
        yield '终于看见了希望。'
    async def render(_text):
        return 'ようやく希望が見えた。'
    result = [s async for s in translated_sentences_prefetch(source(), render, lambda: None)]
    assert str(result[0]) == 'ようやく希望が見えた。'
    assert result[0].performance_text == '终于看见了希望。'
