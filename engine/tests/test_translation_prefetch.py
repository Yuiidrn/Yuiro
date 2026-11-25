import asyncio
import contextlib

import pytest

from yuiro.audio.output import translated_sentences_prefetch


@pytest.mark.asyncio
async def test_prefetch_is_bounded_and_preserves_sentence_order():
    gates = [asyncio.Event() for _ in range(4)]
    started = []
    async def source():
        for i in range(4):
            yield str(i)
    async def render(value):
        i = int(value)
        started.append(i)
        await gates[i].wait()
        return f'句{i}'
    stream = translated_sentences_prefetch(source(), render, lambda: None, window=3)
    first = asyncio.create_task(anext(stream))
    for _ in range(10):
        await asyncio.sleep(0)
    assert sorted(started) == [0, 1, 2]
    gates[2].set(); gates[1].set()
    await asyncio.sleep(0)
    assert not first.done()
    gates[0].set()
    assert await first == '句0'
    assert await anext(stream) == '句1'
    assert await anext(stream) == '句2'
    gates[3].set()
    assert await anext(stream) == '句3'
    await stream.aclose()


@pytest.mark.asyncio
async def test_cancel_closes_all_inflight_translations():
    active = set()
    async def source():
        for i in range(8):
            yield str(i)
    async def render(value):
        active.add(value)
        try:
            await asyncio.Event().wait()
        finally:
            active.remove(value)
    stream = translated_sentences_prefetch(source(), render, lambda: None)
    task = asyncio.create_task(anext(stream))
    for _ in range(10):
        await asyncio.sleep(0)
    assert len(active) == 3
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    with contextlib.suppress(Exception):
        await stream.aclose()
    assert not active
