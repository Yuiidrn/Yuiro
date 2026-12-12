"""离线首响应探针。使用真实 AgentLoop、ContextEngine、临时 SQLite 和立即返回的 LLM。

仓库根目录执行 .venv/bin/python scripts/diag/memory_first_token.py --bge
不指定 --bge 时仅用 md5。每个场景预热一次，记录后续各轮，不测网络与实际出声。
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import tempfile
from contextlib import closing, redirect_stdout
from pathlib import Path
from statistics import median

ENGINE = Path(__file__).resolve().parents[2] / "engine"
sys.path.insert(0, str(ENGINE))

from yuiro.agent import AgentLoop, LLMChunk
from yuiro.context import ContextEngine
from yuiro.memory import Embedder, KnowledgeStore, MemorySystem
from yuiro.runtime.trace import TraceContext
from yuiro.tools import ToolRegistry

QUERY = "陪我聊聊星空"


class CountingEmbedder(Embedder):
    calls = 0

    async def embed(self, text):
        self.calls += 1
        return await super().embed(text)


class InstantLLM:
    async def stream_text(self, messages, **kwargs):
        self.context = "\n".join(
            m["content"] for m in messages if m["role"] == "system"
        )
        yield LLMChunk(kind="token", content="好啊。")
        yield LLMChunk(kind="done")


async def measure(memory, expected, samples):
    llm = InstantLLM()
    agent = AgentLoop(
        llm,
        ToolRegistry(),
        memory,
        episodic_inject=True,
        context_engine=ContextEngine(system_prompt="探针", persona_prompt=""),
    )
    times, calls, missed = [], [], []
    for index in range(samples + 1):
        memory.embedder.calls = 0
        trace = TraceContext(session_id="probe", mode="chat")
        tokens = [
            c.content
            async for c in agent.send("probe", QUERY, trace=trace)
            if c.kind == "token"
        ]
        if not tokens:
            raise RuntimeError(f"首 token 缺失：{trace.summary()}")
        elapsed = trace.get("llm_provider_first_token")
        complete = all(marker in llm.context for marker in expected)
        if not index:
            warmup = {
                "ms": elapsed,
                "complete": complete,
                "encodes": memory.embedder.calls,
                "timeout": trace.get("memory_budget_exceeded") is not None,
            }
            # 首次推理可能超出预算，单独记录。再跑一次确保在途 Pipe 响应已消费。
            await memory.embedder.embed(QUERY)
            continue
        times.append(elapsed)
        calls.append(memory.embedder.calls)
        if not complete:
            missed.append(index)
    return {
        "warmup": warmup,
        "median_ms": round(median(times), 2),
        "first_token_ms": times,
        "query_encodes": calls,
        "incomplete_context": missed,
    }


async def run(bge, samples):
    model = None
    if bge:
        path = ENGINE / "models/bge-m3"
        if not path.is_dir():
            raise RuntimeError("缺少本地 BGE-M3 权重")
        os.environ["HF_HUB_OFFLINE"] = "1"
        model = str(path)
    result = {"model": "bge-m3" if bge else "md5", "samples": samples}
    with (
        tempfile.TemporaryDirectory() as tmp,
        closing(CountingEmbedder(model)) as embedder,
    ):
        if bge and not await embedder.wait_ready(90):
            raise RuntimeError(f"BGE-M3 不可用：{embedder._ready_reason}")
        db = str(Path(tmp) / "probe.db")
        kb = KnowledgeStore(db, embedder=embedder)
        with closing(
            MemorySystem(db, embedder_model=model, embedder=embedder, knowledge=kb)
        ) as memory:
            if not memory.store.vec_available:
                raise RuntimeError("探针需要 sqlite-vec")
            await memory._facts.upsert(memory.facts_subject, "爱好", "天文观测")
            expected = ["天文观测"]
            result["empty_vectors"] = await measure(memory, expected, samples)
            await memory.retriever.add(f"昨天，{QUERY}，看到了流星雨。")
            expected.append("流星雨")
            result["episodes"] = await measure(memory, expected, samples)
            await kb.ingest("星空笔记里的夏季大三角", source="probe")
            expected.append("夏季大三角")
            result["episodes_and_knowledge"] = await measure(memory, expected, samples)
            if bge and not embedder.is_ready():
                raise RuntimeError("嵌入模型发生降级，测量无效")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bge", action="store_true")
    parser.add_argument("--samples", type=int, default=12)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("样本数须大于零")
    with redirect_stdout(sys.stderr):
        metrics = asyncio.run(run(args.bge, args.samples))
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
