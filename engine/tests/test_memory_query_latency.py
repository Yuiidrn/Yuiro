"""同次检索只为非空向量源编码，空库不阻塞 Agent 首句。"""

import asyncio
import threading
from contextlib import closing

import pytest

from yuiro.agent import AgentLoop, LLMChunk
from yuiro.context import ContextEngine
from yuiro.memory import Embedder, KnowledgeStore, MemorySystem
from yuiro.runtime.trace import TraceContext
from yuiro.tools import ToolRegistry

QUERY = "陪我聊聊星空"


class CountingEmbedder(Embedder):
    def __init__(self):
        super().__init__(None)
        self.requests = []

    async def embed(self, text):
        self.requests.append(text)
        return await super().embed(text)


@pytest.fixture
def memory(tmp_path):
    db = str(tmp_path / "probe.db")
    encoder = CountingEmbedder()
    kb = KnowledgeStore(db, embedder=encoder)
    with closing(MemorySystem(db, embedder_model=None, embedder=encoder, knowledge=kb)) as mem:
        yield mem


@pytest.mark.asyncio
async def test_agent_can_use_facts_without_waiting_for_empty_vector_sources(memory, monkeypatch):
    class InstantLLM:
        async def stream_text(self, messages, **kwargs):
            self.prompt = "\n".join(m["content"] for m in messages)
            yield LLMChunk(kind="token", content="好啊。")

    async def stalled(text):
        await asyncio.Event().wait()

    await memory._facts.upsert(memory.facts_subject, "爱好", "天文观测")
    monkeypatch.setattr(memory.embedder, "embed", stalled)
    llm = InstantLLM()
    agent = AgentLoop(
        llm,
        ToolRegistry(),
        memory,
        context_engine=ContextEngine(system_prompt="测试", persona_prompt=""),
    )
    trace = TraceContext("probe", "chat")
    assert [
        c.content async for c in agent.send("probe", QUERY, trace=trace) if c.kind == "token"
    ] == ["好啊。"]
    assert trace.get("memory_budget_exceeded") is None
    assert "天文观测" in llm.prompt


@pytest.mark.asyncio
async def test_empty_checks_and_explicit_lookup_keep_event_loop_free(memory):
    readers = set()

    def record_reader(statement):
        if statement.startswith("SELECT"):
            readers.add(threading.get_ident())

    memory.store.conn.set_trace_callback(record_reader)
    memory._knowledge.store.conn.set_trace_callback(record_reader)
    assert await memory.retrieve(QUERY) == []
    assert readers and threading.get_ident() not in readers


@pytest.mark.asyncio
async def test_encoding_is_lazy_shared_and_never_kept_between_queries(memory):
    if not memory.store.vec_available:
        pytest.skip("sqlite-vec 不可用")
    calls = memory.embedder.requests
    assert await memory.retrieve(QUERY) == []
    assert calls == []

    await memory._knowledge.ingest(f"{QUERY}，星图资料。", source="星图")
    calls.clear()
    assert [hit.meta["source"] for hit in await memory.retrieve(QUERY)] == ["星图"]
    assert calls == [QUERY]

    row = await memory.retriever.add(f"昨晚{QUERY}，看到了流星。")
    calls.clear()
    for count in (1, 2):
        episode, doc = await memory.retrieve(QUERY, top_k=1)
        assert episode.meta["rowid"] == row
        assert doc.meta == {"kind": "knowledge", "source": "星图"}
        assert calls == [QUERY] * count
        assert memory.store.message_rows([row])[0]["access_count"] == count


@pytest.mark.asyncio
async def test_separate_encoders_do_not_exchange_vectors(memory):
    if not memory.store.vec_available:
        pytest.skip("sqlite-vec 不可用")
    other = CountingEmbedder()
    memory._knowledge.embedder = other
    await memory.retriever.add(QUERY)
    await memory._knowledge.ingest(QUERY)
    memory.embedder.requests.clear()
    other.requests.clear()
    assert len(await memory.retrieve(QUERY)) == 2
    assert memory.embedder.requests == other.requests == [QUERY]


@pytest.mark.asyncio
async def test_missing_vector_extension_preserves_lexical_search_without_encoding(memory):
    memory.store.vec_available = memory._knowledge.store.vec_available = False
    await memory.retriever.add(QUERY)
    await memory._knowledge.ingest(QUERY)
    memory.embedder.requests.clear()
    assert len(await memory.retrieve(QUERY)) == 2
    assert memory.embedder.requests == []


@pytest.mark.asyncio
async def test_cancellation_in_encoding_never_visits_second_source(memory, monkeypatch):
    if not memory.store.vec_available:
        pytest.skip("sqlite-vec 不可用")
    row = await memory.retriever.add(QUERY)
    await memory._knowledge.ingest(QUERY)
    started = asyncio.Event()

    async def blocked(text):
        started.set()
        await asyncio.Event().wait()

    with monkeypatch.context() as patch:
        patch.setattr(memory.embedder, "embed", blocked)
        task = asyncio.create_task(memory.retrieve(QUERY))
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert memory.store.message_rows([row])[0]["access_count"] == 0
    memory.embedder.requests.clear()
    assert len(await memory.retrieve(QUERY)) == 2
    assert memory.embedder.requests == [QUERY]
