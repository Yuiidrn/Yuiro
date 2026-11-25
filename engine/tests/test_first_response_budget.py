"""首轮上下文复用、记忆预算与同一 AgentLoop 能力升级。"""
import asyncio
import time
import pytest
from test_agent_chat_reply import FakeRequiredLLM, FakeRegistry
from yuiro.agent import AgentLoop

@pytest.mark.asyncio
async def test_phatic_skips_memory_and_builds_context_once():
    class Memory:
        async def retrieve(self, *args, **kwargs):
            raise AssertionError("phatic must not retrieve")
    class CountLoop(AgentLoop):
        count = 0
        async def _context_messages(self, *args, **kwargs):
            self.count += 1
            return await super()._context_messages(*args, **kwargs)
    llm = FakeRequiredLLM([{'token':'你好呀。'}])
    loop = CountLoop(llm=llm, tools_registry=FakeRegistry(), memory_retriever=Memory())
    assert [c.content async for c in loop.send('phatic', '你好') if c.kind == 'token'] == ['你好呀。']
    assert loop.count == 1

@pytest.mark.asyncio
async def test_slow_memory_budget_and_cancellation():
    class Memory:
        cancelled = False
        async def retrieve(self, *args, **kwargs):
            try:
                await asyncio.sleep(10)
            finally:
                self.cancelled = True
    memory = Memory()
    loop = AgentLoop(llm=FakeRequiredLLM([{'token':'一起休息。'}]),
                     tools_registry=FakeRegistry(), memory_retriever=memory)
    start = time.perf_counter()
    out = [c async for c in loop.send('budget', '今天有点累')]
    assert any(c.kind == 'token' for c in out)
    assert time.perf_counter() - start < 1.5
    assert memory.cancelled

@pytest.mark.asyncio
async def test_compact_can_expand_into_original_dispatcher():
    class CaptureLLM(FakeRequiredLLM):
        schemas_seen = None
        async def stream_text(self, messages, tools=None, **kwargs):
            if self.schemas_seen is None:
                self.schemas_seen = []
            self.schemas_seen.append([s['function']['name'] for s in tools or []])
            async for c in super().stream_text(messages, tools=tools, **kwargs):
                yield c
    llm = CaptureLLM([{'tool':'request_capabilities'}, {'tool':'app_open','args':{'name':'记事本'}},
                      {'token':'已处理。'}])
    reg = FakeRegistry()
    loop = AgentLoop(llm=llm, tools_registry=reg, memory_retriever=None)
    chunks = [c async for c in loop.send('expand', '陪我聊聊天')]
    assert llm.schemas_seen[0] == ['request_capabilities']
    assert 'app_open' in llm.schemas_seen[1]
    assert reg.executed == ['app_open']
    assert any(c.tool_name == 'request_capabilities' for c in chunks)

@pytest.mark.asyncio
async def test_embedder_cancel_does_not_cross_pipe_responses():
    from yuiro.memory import Embedder
    class Pipe:
        def __init__(self):
            self.items = []
            self.max_readers = self.readers = 0
        def send(self, item):
            self.items.append(item[1])
        def poll(self, timeout):
            time.sleep(.04)
            return True
        def recv(self):
            self.readers += 1
            self.max_readers = max(self.readers, self.max_readers)
            try:
                return 'vec', self.items.pop(0)
            finally:
                self.readers -= 1
    embedder = Embedder(None)
    pipe = Pipe()
    embedder._ready, embedder._conn = True, pipe
    first = asyncio.create_task(embedder.embed('old'))
    await asyncio.sleep(.01)
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    assert await embedder.embed('new') == 'new'
    assert pipe.max_readers == 1
    assert not pipe.items


@pytest.mark.asyncio
async def test_cancelled_waiter_never_sends_abandoned_embedding_request():
    import threading
    from yuiro.memory import Embedder
    entered, release = threading.Event(), threading.Event()
    class Pipe:
        def __init__(self): self.sent=[]
        def send(self,item): self.sent.append(item[1])
        def poll(self,timeout):
            entered.set()
            return release.wait(timeout)
        def recv(self): return 'vec', self.sent[-1]
    pipe=Pipe();embedder=Embedder(None);embedder._ready=True;embedder._conn=pipe
    first=asyncio.create_task(embedder.embed('old'))
    assert await asyncio.to_thread(entered.wait,1)
    waiter=asyncio.create_task(embedder.embed('abandoned'))
    await asyncio.sleep(0)
    waiter.cancel()
    with pytest.raises(asyncio.CancelledError): await waiter
    first.cancel()
    with pytest.raises(asyncio.CancelledError): await first
    release.set()
    assert await embedder.embed('new')=='new'
    assert pipe.sent==['old','new']
