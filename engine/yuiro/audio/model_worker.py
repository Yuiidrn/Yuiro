"""既有VAD/ASR的可释放进程边界；不拥有Session、LLM或播放编排。"""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextlib
import inspect
import itertools
import multiprocessing as mp
import os
import threading
import time
from pathlib import Path


@contextlib.contextmanager
def mapped_checkpoints(enabled):
    """仅模型worker加载期间映射本地ZIP checkpoint，不修改依赖文件或权重。"""
    if not enabled:
        yield {}
        return
    started = time.perf_counter()
    import torch

    original = torch.load
    stats = {
        "torch_import_ms": (time.perf_counter() - started) * 1000,
        "checkpoint_read_ms": 0.0,
        "mmap_files": 0,
        "mmap_fallbacks": 0,
        "device_move_ms": 0.0,
    }
    module_type = getattr(getattr(torch, "nn", None), "Module", None)
    original_to = module_type.to if module_type else None

    def move(module, *args, **kwargs):
        started = time.perf_counter()
        try:
            return original_to(module, *args, **kwargs)
        finally:
            stats["device_move_ms"] += (time.perf_counter() - started) * 1000

    def load(path, *args, **kwargs):
        if isinstance(path, (str, os.PathLike)) and "mmap" not in kwargs:
            with Path(path).open("rb") as stream:
                supported = stream.read(4) == b"PK\x03\x04"
            if supported:
                kwargs["mmap"] = True
                stats["mmap_files"] += 1
        started = time.perf_counter()
        try:
            return original(path, *args, **kwargs)
        except RuntimeError as exc:
            if kwargs.get("mmap") and "mmap" in str(exc).lower():
                stats["mmap_fallbacks"] += 1
                kwargs.pop("mmap")
                return original(path, *args, **kwargs)
            raise
        finally:
            stats["checkpoint_read_ms"] += (time.perf_counter() - started) * 1000

    torch.load = load
    if module_type:
        module_type.to = move
    try:
        yield stats
    finally:
        torch.load = original
        if module_type:
            module_type.to = original_to


def _voice_worker(conn, vad_config, asr_config):
    from yuiro.audio import FSMNVAD, ASRProvider, SenseVoiceASR, VADEngine

    send_lock = threading.Lock()

    def send(value):
        with send_lock:
            try:
                conn.send(value)
            except (EOFError, OSError):
                pass

    def construct(cls, config):
        names = inspect.signature(cls).parameters
        return cls(**{k: v for k, v in config.items() if k in names})

    started = time.monotonic()
    try:
        send(("progress", "vad", 0.0))
        vad = construct(FSMNVAD if vad_config["provider"] == "fsmn" else VADEngine, vad_config)
        asr = construct(
            SenseVoiceASR if asr_config["provider"] == "funasr-sensevoice" else ASRProvider,
            asr_config,
        )
        with mapped_checkpoints(asr_config.get("checkpoint_mmap", True)) as loading_stats:
            vad._load_model()
            vad_ms = (time.monotonic() - started) * 1000
            send(("progress", "asr", 0.4))
            asr.warmup()
        send(
            (
                "ready",
                {
                    **loading_stats,
                    **getattr(asr, '_load_stats', {}),
                    "vad_ready_ms": vad_ms,
                    "models_ready_ms": (time.monotonic() - started) * 1000,
                    "asr_device": getattr(getattr(asr, "_model", None), "kwargs", {}).get("device"),
                },
            )
        )
    except Exception as exc:  # noqa: BLE001 -- worker必须回传模型加载失败，不能让父进程永久等待。
        send(("failed", type(exc).__name__))
        conn.close()
        return

    # VAD不排在长ASR后面。父进程限制总在途4项，executor不会无界积压。
    vad_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)
    asr_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)

    def run(request_id, command, payload):
        try:
            if command == "vad":
                event = vad.feed(payload)
                result = (event.value, vad.last_prob, vad.last_db)
            elif command == "vad_reset":
                vad.reset()
                result = None
            elif command == "asr":
                audio, overrides = payload
                result = asr.transcribe(audio, **overrides)
            else:
                raise ValueError("unknown voice operation")
            send(("result", request_id, result))
        except Exception as exc:  # noqa: BLE001 -- 将第三方推理异常归还对应请求，不中断接收循环。
            send(("error", request_id, type(exc).__name__))

    try:
        while True:
            request_id, command, payload = conn.recv()
            if command == "stop":
                break
            (vad_pool if command in ("vad", "vad_reset") else asr_pool).submit(
                run, request_id, command, payload
            )
    except (EOFError, OSError):
        pass
    finally:
        vad_pool.shutdown(wait=False, cancel_futures=True)
        asr_pool.shutdown(wait=False, cancel_futures=True)
        conn.close()


class VoiceModelBackend:
    def __init__(self, vad_config, asr_config, *, target=_voice_worker):
        self._specs = (vad_config, asr_config)
        self._target = target
        self._state_lock = threading.RLock()
        self._lifecycle_lock = threading.RLock()
        self._send_lock = threading.Lock()
        self._slots = threading.BoundedSemaphore(4)
        self._pending = {}
        self._ids = itertools.count(1)
        self._epoch = 0
        self._proc = None
        self._conn = None
        self._ready = False
        self._boot = None
        self._leases = 0
        self._active = 0
        self._deny_unowned_start = False
        self._last_used = time.monotonic()
        self.metrics = {}
        self.progress_callback = None
        self.disconnect_callback = None

    @property
    def ready(self):
        return self._ready and self._proc is not None and self._proc.is_alive()

    def retain_audio(self):
        with self._state_lock:
            self._leases += 1
            self._deny_unowned_start = False

    def release_audio(self):
        with self._state_lock:
            self._leases = max(0, self._leases - 1)
            self._last_used = time.monotonic()

    def _read(self, conn, epoch):
        try:
            while True:
                message = conn.recv()
                kind = message[0]
                if kind == "progress":
                    if epoch == self._epoch and self._conn is conn and self.progress_callback:
                        self.progress_callback(message[1], message[2])
                    continue
                with self._state_lock:
                    key = (epoch, 0 if kind in ("ready", "failed") else message[1])
                    future = self._pending.get(key)
                    if future is None or future.done():
                        continue
                    if kind in ("failed", "error"):
                        future.set_exception(RuntimeError(f"voice worker: {message[-1]}"))
                    else:
                        future.set_result(message[-1])
        except (EOFError, OSError):
            pass
        finally:
            with self._state_lock:
                unexpected = epoch == self._epoch and self._conn is conn
                if epoch == self._epoch:
                    self._ready = False
                for (owner, _), future in list(self._pending.items()):
                    if owner == epoch and not future.done():
                        future.set_exception(RuntimeError("voice worker disconnected"))
            if unexpected and self.disconnect_callback:
                self.disconnect_callback()

    def warmup(self):
        with self._lifecycle_lock:
            with self._state_lock:
                if self.ready:
                    return self
                if self._deny_unowned_start and not self._leases and not self._active:
                    raise RuntimeError("voice loading was cancelled")
            if self._proc is not None and not self._proc.is_alive():
                self._close_lifecycle()
            with self._state_lock:
                self._last_used = time.monotonic()
                if self.ready:
                    return self
                if self._proc is None:
                    self._epoch += 1
                    self.metrics = {}
                    epoch = self._epoch
                    parent, child = mp.get_context("spawn").Pipe()
                    self._conn = parent
                    self._boot = concurrent.futures.Future()
                    self._pending[(epoch, 0)] = self._boot
                    self._proc = mp.get_context("spawn").Process(
                        target=self._target, args=(child, *self._specs), daemon=True
                    )
                    try:
                        self._proc.start()
                    except Exception:
                        child.close()
                        parent.close()
                        self._proc = self._conn = None
                        self._pending.clear()
                        raise
                    child.close()
                    threading.Thread(target=self._read, args=(parent, epoch), daemon=True).start()
                future, epoch = self._boot, self._epoch
        try:
            metrics = future.result(timeout=90)
            with self._state_lock:
                if epoch != self._epoch or self._conn is None:
                    raise RuntimeError("voice worker replaced during loading")
                self.metrics.update(metrics)
                self._ready = True
                self._pending.pop((epoch, 0), None)
            return self
        except Exception:
            with self._lifecycle_lock:
                if epoch == self._epoch:
                    self._close_lifecycle()
            raise

    def call(self, command, payload, timeout=20):
        if not self._slots.acquire(timeout=0.2):
            raise RuntimeError("voice model backlog exceeds budget")
        with self._state_lock:
            self._active += 1
        key = None
        try:
            self.warmup()
            started = time.perf_counter()
            with self._state_lock:
                request_id = next(self._ids)
                key = (self._epoch, request_id)
                future = concurrent.futures.Future()
                self._pending[key] = future
                self.metrics["pending_peak"] = max(
                    self.metrics.get("pending_peak", 0), len(self._pending)
                )
                with self._send_lock:
                    self._conn.send((request_id, command, payload))
            result = future.result(timeout=timeout)
            with self._state_lock:
                elapsed = (time.perf_counter() - started) * 1000
                self.metrics[f"{command}_last_ms"] = elapsed
                self.metrics[f"{command}_max_ms"] = max(
                    self.metrics.get(f"{command}_max_ms", 0), elapsed
                )
            return result
        except concurrent.futures.TimeoutError:
            self.close()  # 超时worker不可继续接收新任务，避免其内部排队增长。
            raise
        finally:
            with self._state_lock:
                self._pending.pop(key, None)
                self._active -= 1
                self._last_used = time.monotonic()
            self._slots.release()

    def close(self):
        with self._lifecycle_lock:
            self._close_lifecycle()

    def _detach_locked(self):
        proc, conn = self._proc, self._conn
        self._proc = self._conn = None
        self._ready = False
        for future in self._pending.values():
            if not future.done():
                future.set_exception(RuntimeError("voice worker released"))
        self._pending.clear()
        return proc, conn

    def _close_lifecycle(self):
        with self._state_lock:
            resources = self._detach_locked()
        self._stop_detached(*resources)

    def _stop_detached(self, proc, conn):
        # 等进程退出不能持有状态锁，否则status/输入控制也会随join卡顿。
        if conn is not None:
            with contextlib.suppress(OSError):
                conn.send((0, "stop", None))
            conn.close()
        if proc is not None:
            proc.join(timeout=0.3)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=1)
            if proc.is_alive():
                with self._state_lock:
                    self._proc = proc
                raise RuntimeError("voice worker did not exit")
            proc.close()

    def close_if_idle(self, seconds):
        with self._lifecycle_lock:
            with self._state_lock:
                if (
                    self._proc is None
                    or self._leases
                    or self._active
                    or self._pending
                    or time.monotonic() - self._last_used < seconds
                ):
                    return False
                resources = self._detach_locked()
            self._stop_detached(*resources)
            return True

    def cancel_loading_if_unused(self):
        with self._lifecycle_lock:
            with self._state_lock:
                if self._leases or self._active or self.ready:
                    return False
                self._deny_unowned_start = True
                resources = self._detach_locked()
            self._stop_detached(*resources)
            return True

    def state(self):
        with self._state_lock:
            return {
                "pid": self._proc.pid if self._proc else None,
                "ready": self.ready,
                "pending": len(self._pending),
                "audio_leases": self._leases,
                "metrics": dict(self.metrics),
            }


class IsolatedVAD:
    def __init__(self, backend, db_threshold):
        self.backend = backend
        self.db_threshold = db_threshold
        self.last_prob = 0.0
        self.last_db = float("-inf")

    @property
    def _model(self):
        return self if self.backend.ready else None

    def _load_model(self):
        return self.backend.warmup()

    async def feed_async(self, audio):
        from yuiro.audio import VADEvent

        event, probability, db = await asyncio.to_thread(self.backend.call, "vad", audio)
        self.last_prob, self.last_db = probability, db
        return VADEvent(event)

    async def reset_async(self):
        if self.backend.ready:
            await asyncio.to_thread(self.backend.call, "vad_reset", None, 2)


class IsolatedASR:
    def __init__(self, backend):
        self.backend = backend

    @property
    def _model(self):
        return self if self.backend.ready else None

    def warmup(self):
        return self.backend.warmup()

    def transcribe(self, audio, **overrides):
        import numpy as np

        audio = np.asarray(audio, dtype=np.float32).reshape(-1)
        if audio.nbytes > 4 * 1024 * 1024:
            raise ValueError("音频超过4MiB识别预算，请分段录音")
        return self.backend.call("asr", (audio, overrides), timeout=30)
