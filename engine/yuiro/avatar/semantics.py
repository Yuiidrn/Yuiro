"""可选本地表演候选：只读短文本，不进入Agent/TTS关键路径，不保存文本。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request

from yuiro.logger import vlog

router = APIRouter(prefix="/api/avatar")
PROTOTYPES = {
    "concern": [
        "我今天心里很难受，想找人安慰。",
        "我很疲倦，遇到了挫折。",
        "我被误会了，心里很委屈。",
        "今日はつらくて落ち込んでいる。",
        "大切な人を失って悲しい。",
    ],
    "joy": [
        "今天我终于成功了，非常开心。",
        "努力得到回报，我很满足。",
        "我顺利完成了目标。",
        "試験に合格して嬉しい。",
    ],
    "warm": ["谢谢你陪我，有你真好。", "我喜欢和你在一起。", "あなたがいてくれて安心する。"],
    "reflect": [
        "我在考虑怎么选择，拿不定主意。",
        "这件事让我困惑，需要想想。",
        "どちらを選ぼうか迷っている。",
    ],
    "neutral": [
        "今天的天气不错。",
        "请帮我查资料。",
        "我正在看一篇文章。",
        "这是一个词语解释问题。",
        "今日は普通の一日です。",
    ],
}
_GUARD = re.compile(
    r'[「」『』“”"`]|翻译|解释|定义|举例|什么意思|查询|查一下|请查|意味|翻訳|訳して|'
    r"他说|她说|故事|小说|引用|台词|セリフ|并不|不再|没有|不是|不开心|不高兴|不难过|不伤心|不太|ない|ません"
)


def reaction_eligible(text: str) -> bool:
    return bool(text.strip()) and not _GUARD.search(text)


class SemanticReactionSelector:
    def __init__(self, path: Path):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=128)
        self.tokenizer.enable_padding(
            pad_id=self.tokenizer.token_to_id("<pad>") or 1, pad_token="<pad>"
        )
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(path / "onnx/model_quint8_avx2.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self.labels = [label for label, lines in PROTOTYPES.items() for _ in lines]
        self.bank = self.embed([line for lines in PROTOTYPES.values() for line in lines])

    def embed(self, texts):
        np = self.np
        encoded = self.tokenizer.encode_batch(texts)
        ids = np.asarray([x.ids for x in encoded], dtype=np.int64)
        mask = np.asarray([x.attention_mask for x in encoded], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)}
        out = self.session.run(None, {x.name: inputs[x.name] for x in self.session.get_inputs()})[0]
        vec = (
            ((out * mask[:, :, None]).sum(axis=1) / np.maximum(mask.sum(axis=1, keepdims=True), 1))
            if out.ndim == 3
            else out
        )
        return vec / np.maximum(np.linalg.norm(vec, axis=1, keepdims=True), 1e-8)

    def choose(self, text: str):
        if not reaction_eligible(text):
            return {"status": "skipped", "reason": "context-guard"}
        similarity = self.bank @ self.embed([text])[0]
        scores = {
            label: max(float(similarity[i]) for i, x in enumerate(self.labels) if x == label)
            for label in PROTOTYPES
        }
        ranked = sorted(scores, key=scores.get, reverse=True)
        score, margin = scores[ranked[0]], scores[ranked[0]] - scores[ranked[1]]
        # 相似度不是概率；保守弃权，不能将最高分自动当作有把握。
        selected = ranked[0] != "neutral" and score >= 0.48 and margin >= 0.075
        return {
            "status": "selected" if selected else "skipped",
            "category": ranked[0] if selected else None,
            "reason": "local-semantic" if selected else "uncertain",
            "score": round(score, 4),
            "margin": round(margin, 4),
        }


def _owner(state):
    if state.characters.switching:
        raise HTTPException(409, "正在切换角色")
    return state.characters.store.active(), state.characters.revision


def _semantic_worker(conn, config, _unused):
    """复用已有模型进程协议，ORT/tokenizer只在子进程加载。"""
    try:
        started = time.monotonic()
        from yuiro.avatar.gesture_semantics import GestureClassifier

        selector = GestureClassifier(Path(config["path"]))
        conn.send(
            ("ready", {"kind": "avatar-semantics", "load_ms": (time.monotonic() - started) * 1000})
        )
        while True:
            request_id, command, payload = conn.recv()
            try:
                if command != "choose":
                    raise ValueError("unsupported command")
                conn.send(("result", request_id, selector.choose(payload['text'], payload['kind'])))
            except Exception as exc:  # noqa: BLE001 — 第三方边界，只回错误类型
                conn.send(("error", request_id, type(exc).__name__))
            finally:
                payload = None
    except (EOFError, OSError):
        pass
    except Exception as exc:  # noqa: BLE001 — 归还初始化失败类型
        conn.send(("failed", type(exc).__name__))
    finally:
        conn.close()


class IsolatedSemanticSelector:
    def __init__(self, path: Path, *, target=_semantic_worker):
        # 复用现有管道/代际/有界在途实现；自定义目标不加载ASR/VAD。
        from yuiro.audio.model_worker import VoiceModelBackend

        self.backend = VoiceModelBackend({"path": str(path)}, {}, target=target)
        self.closed = threading.Event()

    def warmup(self):
        if self.closed.is_set():
            raise RuntimeError('semantic selector released')
        self.backend.warmup()
        if self.closed.is_set():
            self.backend.close()
            raise RuntimeError('semantic selector released during warmup')
        return self

    def choose(self, text, kind='react'):
        if self.closed.is_set():
            raise RuntimeError('semantic selector released')
        try:
            result = self.backend.call("choose", {'text': text, 'kind': kind}, timeout=0.4)
            if self.closed.is_set():
                raise RuntimeError('semantic selector released during inference')
            return result
        finally:
            if self.closed.is_set():
                self.backend.close()

    def close(self):
        self.closed.set()
        self.backend.cancel_loading_if_unused()
        self.backend.close()


async def close_semantics(state):
    loading = getattr(state, "reaction_loading", None)
    if loading and not loading.done():
        loading.cancel()
    instance = getattr(state, "reaction_model", None)
    if instance is not None:
        await asyncio.to_thread(instance.close)
    jobs = [job for job in (loading, getattr(state, "reaction_job", None)) if job is not None]
    if jobs:
        await asyncio.gather(*jobs, return_exceptions=True)
    state.reaction_selector = None
    state.reaction_model = None


def _authorize(request: Request):
    state = request.app.state
    origin = request.headers.get("origin")
    if origin and origin != "null":
        parsed = urlsplit(origin)
        if parsed.scheme not in {"http", "https"} or parsed.hostname not in {
            "localhost",
            "127.0.0.1",
        }:
            raise HTTPException(403, "不允许的来源")
    expected = state.app_config.server.shared_secret
    if expected and request.headers.get("x-yuiro-secret") != expected:
        raise HTTPException(401, "未授权")
    return state


@router.delete("/reaction")
async def release_reaction(request: Request):
    state = _authorize(request)
    await close_semantics(state)
    state.reaction_loading = None
    state.reaction_load_failed = False
    return {"status": "released"}


@router.post("/reaction")
async def reaction(request: Request):
    state = _authorize(request)
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 8192:
            raise HTTPException(413, "候选文本过长")
        data.extend(chunk)
    try:
        body = json.loads(data)
    except (ValueError, TypeError):
        raise HTTPException(400, "请求格式无效") from None
    owner = _owner(state)
    if (
        not isinstance(body, dict)
        or type(body.get("character_revision")) is not int
        or (body.get("character_id"), body.get("character_revision")) != owner
    ):
        raise HTTPException(409, "角色已变化")
    text = body.get("text")
    warm_only = body.get('warm_only') is True
    kind = body.get('kind', 'react')
    if kind not in ('react', 'say'):
        raise HTTPException(422, '未知表演方向')
    if not warm_only and (not isinstance(text, str) or not 1 <= len(text) <= 1600):
        raise HTTPException(422, "文本长度无效")
    if not warm_only and not reaction_eligible(text):
        return {"status": "skipped", "reason": "context-guard"}
    selector = getattr(state, "reaction_selector", None)
    if selector is None:
        path = (
            Path(
                os.environ.get(
                    "YUIRO_MODELS_DIR", Path(__file__).resolve().parents[3] / ".env-local/models"
                )
            )
            / "performance-reachy"
        )
        from yuiro.avatar.gesture_semantics import MODEL_FILES

        if not all((path / name).is_file() for name in MODEL_FILES):
            return {"status": "unavailable", "reason": "model-not-installed"}
        loading = getattr(state, "reaction_loading", None)
        if loading is None:

            async def load():
                started = time.monotonic()
                try:
                    instance = IsolatedSemanticSelector(path)
                    state.reaction_model = instance
                    await asyncio.to_thread(instance.warmup)
                    state.reaction_selector = instance
                    vlog(
                        "avatar",
                        f"本地语义候选模型就绪 load_ms={(time.monotonic() - started) * 1000:.1f}",
                    )
                except Exception as exc:  # noqa: BLE001 — 可选模型边界，只记录异常类型
                    state.reaction_load_failed = True
                    vlog(
                        "avatar", f"本地语义候选模型不可用 type={type(exc).__name__}，保持现有反应"
                    )

            if getattr(state, "reaction_load_failed", False):
                return {"status": "unavailable", "reason": "model-load-failed"}
            state.reaction_loading = asyncio.create_task(load())
            vlog("avatar", "准备本地语义候选模型，当前对话不等待")
        return {"status": "warming", "reason": "model-warming"}
    if warm_only:
        return {'status': 'ready', 'reason': 'model-ready', 'model': 'reachy-gestures'}
    previous = getattr(state, "reaction_job", None)
    if previous and not previous.done():
        return {"status": "skipped", "reason": "busy"}
    started = time.monotonic()
    job = asyncio.create_task(asyncio.to_thread(selector.choose, text) if kind == 'react'
                              else asyncio.to_thread(selector.choose, text, kind))
    state.reaction_job = job
    job.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)
    try:
        result = await asyncio.wait_for(asyncio.shield(job), 0.12)
    except TimeoutError:
        return {"status": "skipped", "reason": "budget"}
    except Exception as exc:  # noqa: BLE001 — 可选推理异常不得阻塞主对话
        vlog("avatar", f"本地语义候选推理失败 type={type(exc).__name__}")
        return {"status": "skipped", "reason": "inference-failed"}
    if await request.is_disconnected() or owner != _owner(state):
        raise HTTPException(409, "候选已过期")
    vlog(
        "avatar",
        f"本地语义候选 status={result['status']} elapsed_ms={(time.monotonic() - started) * 1000:.1f}",
    )
    return {**result, "elapsed_ms": round((time.monotonic() - started) * 1000, 2)}
