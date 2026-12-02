"""既有输出管线的共享句子通道与逐句翻译/合成，不拥有新的 Runtime。"""
from __future__ import annotations

import asyncio
import contextlib
from collections import deque

from yuiro.audio.speech_text import speech_body
from yuiro.logger import vlog


class SpokenSentence(str):
    """朗读文本附带同句显示原文，只用作表演线索，不送入TTS。"""
    def __new__(cls, speech, performance_text):
        obj = super().__new__(cls, speech)
        obj.performance_text = performance_text
        return obj


class OutputSentence(str):
    """已验证的中文句子携带同次生成的朗读文本；不以共享音频流ID充当句号。"""
    def __new__(cls, display, speech):
        obj = super().__new__(cls, display)
        obj.speech_text = speech
        return obj


def paired_speech(text):
    return text.speech_text if isinstance(text, OutputSentence) else None


class SentenceChannel:
    """有界、可结束的句子通道；finish 不向满队列塞哨兵。"""

    def __init__(self, capacity=4, wait_s=5.0):
        if capacity < 1 or wait_s <= 0:
            raise ValueError('sentence channel requires positive budgets')
        self.capacity = capacity
        self.wait_s = wait_s
        self._items = deque()
        self._condition = asyncio.Condition()
        self._closed = False
        self.peak = 0

    async def put(self, text):
        async with asyncio.timeout(self.wait_s):
            async with self._condition:
                await self._condition.wait_for(
                    lambda: self._closed or len(self._items) < self.capacity)
                if self._closed:
                    raise RuntimeError('sentence channel closed')
                if len(text) > 16000:
                    raise ValueError('sentence exceeds output budget')
                self._items.append(text)
                self.peak = max(self.peak, len(self._items))
                self._condition.notify_all()

    async def finish(self, *, discard=False):
        async with self._condition:
            self._closed = True
            if discard:
                self._items.clear()
            self._condition.notify_all()

    async def __aiter__(self):
        while True:
            async with self._condition:
                await self._condition.wait_for(lambda: self._closed or bool(self._items))
                if not self._items:
                    return
                item = self._items.popleft()
                self._condition.notify_all()
            yield item


async def translated_sentences(source, render, check, trace=None):
    """文字/语音/Presence 共用的清洗、翻译和旧代屏障。"""
    async for text in source:
        check()
        clean = speech_body(text)
        if not any(c.isalnum() for c in clean):
            continue
        if trace:
            trace.mark('paired_speech_ready' if paired_speech(text) is not None else 'translation_start')
        direct = paired_speech(text)
        value = speech_body(direct) if direct is not None else await render(clean)
        check()
        if trace:
            trace.mark('lang_render')
        if value and any(c.isalnum() for c in value):
            yield SpokenSentence(value, clean)


async def translated_sentences_prefetch(source, render, check, trace=None, window=3):
    """有限预译并按原句交付；取消时回收生产者和所有翻译任务。"""
    if window < 1:
        raise ValueError('translation window must be positive')
    queue = asyncio.Queue(maxsize=window)
    tasks = set()
    end = object()

    async def translate(text):
        check()
        clean = speech_body(text)
        if not any(c.isalnum() for c in clean):
            return ''
        if trace:
            trace.mark('paired_speech_ready' if paired_speech(text) is not None else 'translation_start')
        direct = paired_speech(text)
        value = speech_body(direct) if direct is not None else await render(clean)
        check()
        if trace:
            trace.mark('lang_render')
        return SpokenSentence(value, clean) if value and any(c.isalnum() for c in value) else ''

    async def produce():
        try:
            async for sentence in source:
                check()
                # 先取得窗口许可，避免队列满时额外产生并发任务。
                await slots.acquire()
                task = asyncio.create_task(translate(sentence))
                tasks.add(task)
                await queue.put(task)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # 将上游异常按顺序传播给消费方。
            await queue.put(exc)
        finally:
            if not asyncio.current_task().cancelling():
                await queue.put(end)

    slots = asyncio.Semaphore(window)
    producer = asyncio.create_task(produce())
    try:
        while True:
            item = await queue.get()
            if item is end:
                return
            if isinstance(item, Exception):
                raise item
            try:
                value = await item
            finally:
                tasks.discard(item)
                slots.release()
            check()
            if value:
                yield value
    finally:
        producer.cancel()
        for task in tasks:
            task.cancel()
        await asyncio.gather(producer, *tasks, return_exceptions=True)


async def sentence_audio(tts, sentences, *, prepared=None, on_error=None):
    """同一 provider 的 WS 持续输入或 HTTP 逐句合成，保序且无隐式重试。"""
    if prepared is not None:
        async with contextlib.aclosing(prepared.stream(sentences)) as stream:
            async for part in stream:
                yield part
        return
    from yuiro.audio import TTSTaskManager
    manager = TTSTaskManager(tts)

    async def feed():
        pending = set()
        try:
            index = 0
            async for sentence in sentences:
                index += 1
                if len(pending) >= 4:
                    done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                    for task in done:
                        task.result()
                pending.add(asyncio.create_task(manager.enqueue(index, sentence)))
            if pending:
                await asyncio.gather(*pending)
        finally:
            for task in pending:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            await manager.finish()

    producer = asyncio.create_task(feed())
    try:
        while True:
            part = await manager.wait_next()
            if part is None:
                break
            if part.wav:
                yield part
        await producer
        if manager.failures and on_error is not None:
            on_error()
    finally:
        producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)
        await manager.interrupt()


class ReplyStream:
    """文字入口的单轮输出桥；任务仍登记到现有 reply task 表。"""

    def __init__(self, speak, register, generation, trace=None, prepare=None):
        self.channel = SentenceChannel()
        self.speak = speak
        self.register = register
        self.generation = generation
        self.trace = trace
        self.task = None
        self.disabled = False
        self.sent = False
        self.prepare = prepare
        self.ready = asyncio.Event()
        self.owner_generation = None
        self.failure = None
        if prepare:
            self._start()

    def _start(self):
        async def run():
            prepared = None
            try:
                prepared = self.prepare() if self.prepare else None
                await self.ready.wait()
                await self.speak(self.channel, self.owner_generation, prepared)
            finally:
                if prepared is not None:
                    await prepared.close()
        self.task = asyncio.create_task(run())
        self.register(self.task)

    async def send(self, sentence):
        if self.disabled:
            return
        if self.task is None:
            if self.trace:
                self.trace.mark('first_sentence')
            self._start()
        if not self.ready.is_set():
            self.owner_generation = self.generation()
            self.ready.set()
            if self.trace:
                self.trace.mark('first_sentence')
        if self.task.done():
            await asyncio.gather(self.task, return_exceptions=True)
            self.disabled = True
            return
        try:
            await self.channel.put(sentence)
            self.sent = True
        except (TimeoutError, RuntimeError, ValueError) as exc:
            self.failure = type(exc).__name__
            # 声音慢/退出不拖死文字回答；显式丢弃本轮剩余声音，不重发已播句。
            await self.abort()

    async def finish(self, fallback=''):
        if not self.sent and not self.disabled and fallback.strip():
            await self.send(fallback)
        await self.channel.finish()
        if not self.sent and self.task:
            await self.abort()

    async def abort(self):
        self.disabled = True
        await self.channel.finish(discard=True)
        if self.task is not None:
            if not self.task.done() and not self.task.cancelling():
                self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
