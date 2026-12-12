"""进程边界、请求归属、有界在途和闲置释放；不加载真实推理模型。"""

import asyncio
import sys
import threading
import time
from types import SimpleNamespace

import numpy as np
import pytest

from yuiro.audio import VADEvent, VoicePipeline
from yuiro.audio.model_worker import IsolatedVAD, VoiceModelBackend, mapped_checkpoints


def fake_models(conn, vad_config, asr_config):
    lock = threading.Lock()
    conn.send(("ready", {"fixture": True}))

    def reply(request_id, command, payload):
        if command == "asr":
            time.sleep(0.4)
            result = payload
        else:
            result = ("silence", 0.01, -90.0)
        with lock:
            conn.send(("result", request_id, result))

    try:
        while True:
            request_id, command, payload = conn.recv()
            if command == "stop":
                return
            threading.Thread(target=reply, args=(request_id, command, payload), daemon=True).start()
    except (OSError, EOFError):
        pass
    finally:
        conn.close()


def delayed_models(conn, vad_config, asr_config):
    time.sleep(0.4)
    fake_models(conn, vad_config, asr_config)


@pytest.mark.asyncio
async def test_vad_is_not_serialized_behind_asr_and_idle_respects_ownership():
    backend = VoiceModelBackend({}, {}, target=fake_models)
    try:
        await asyncio.to_thread(backend.warmup)
        backend.retain_audio()
        assert not backend.close_if_idle(0)
        backend.release_audio()
        slow = asyncio.create_task(asyncio.to_thread(backend.call, "asr", "first"))
        await asyncio.sleep(0.05)
        assert not backend.close_if_idle(0)
        start = time.perf_counter()
        event = await IsolatedVAD(backend, 60).feed_async(np.zeros(512, dtype=np.float32))
        assert event is VADEvent.Silence
        assert time.perf_counter() - start < 0.25
        assert await slow == "first"
        assert backend.close_if_idle(0)
        assert backend.state()["pid"] is None
        await asyncio.to_thread(backend.warmup)
        assert backend.ready  # 释放后可以重新按需加载，不复用已关闭管道。
    finally:
        await asyncio.to_thread(backend.close)


@pytest.mark.asyncio
async def test_cancelled_caller_does_not_steal_next_response():
    backend = VoiceModelBackend({}, {}, target=fake_models)
    try:
        await asyncio.to_thread(backend.warmup)
        old = asyncio.create_task(asyncio.to_thread(backend.call, "asr", "old"))
        await asyncio.sleep(0.05)
        old.cancel()
        await asyncio.gather(old, return_exceptions=True)
        result = await asyncio.to_thread(backend.call, "vad", None)
        assert result[0] == "silence"
        assert not backend.close_if_idle(0)
        await asyncio.sleep(0.45)
        assert backend.state()["pending"] == 0
        assert backend.close_if_idle(0)
    finally:
        await asyncio.to_thread(backend.close)


@pytest.mark.asyncio
async def test_request_capacity_is_bounded():
    backend = VoiceModelBackend({}, {}, target=fake_models)
    tasks = []
    try:
        await asyncio.to_thread(backend.warmup)
        tasks = [
            asyncio.create_task(asyncio.to_thread(backend.call, "asr", str(i))) for i in range(4)
        ]
        await asyncio.sleep(0.05)
        with pytest.raises(RuntimeError, match="budget"):
            await asyncio.to_thread(backend.call, "asr", "overload")
        assert await asyncio.gather(*tasks) == ["0", "1", "2", "3"]
        assert backend.state()["pending"] == 0
    finally:
        await asyncio.gather(*tasks, return_exceptions=True)
        await asyncio.to_thread(backend.close)


def test_mmap_is_scoped_and_preserves_explicit_flags(tmp_path, monkeypatch):
    calls = []

    def load(path, **kwargs):
        calls.append(kwargs)
        return "weights"

    torch = SimpleNamespace(load=load)
    monkeypatch.setitem(sys.modules, "torch", torch)
    checkpoint = tmp_path / "model.pt"
    checkpoint.write_bytes(b"PK\x03\x04fixture")
    with mapped_checkpoints(True):
        assert torch.load(checkpoint) == "weights"
        torch.load(checkpoint, mmap=False)
    assert calls == [{"mmap": True}, {"mmap": False}]
    assert torch.load is load


@pytest.mark.asyncio
async def test_pipeline_awaits_async_vad_without_blocking_control_loop():
    calls = []

    class VAD:
        async def feed_async(self, audio):
            await asyncio.sleep(0.01)
            calls.append(len(audio))
            return VADEvent.Silence

    pipe = VoicePipeline(llm_callback=None, vad=VAD())
    pipe._state = pipe.STATE_READY
    await pipe.on_audio(bytes(1024), "test")
    assert calls == [512]


@pytest.mark.asyncio
async def test_input_epoch_rejects_vad_result_after_stop_and_restart():
    entered, release = asyncio.Event(), asyncio.Event()

    class VAD:
        async def feed_async(self, audio):
            entered.set()
            await release.wait()
            return VADEvent.SpeechStart

    pipe = VoicePipeline(llm_callback=None, vad=VAD())
    pipe._state = pipe.STATE_READY
    old = asyncio.create_task(pipe.on_audio(bytes(1024), "test"))
    await entered.wait()
    pipe.set_input_active("test", False)
    pipe.set_input_active("test", True)
    release.set()
    await old
    assert not pipe._recording.get("test")
    assert not pipe._audio.get("test")


@pytest.mark.asyncio
async def test_worker_crash_is_observable_and_next_warmup_recovers():
    backend = VoiceModelBackend({}, {}, target=fake_models)
    disconnected = threading.Event()
    backend.disconnect_callback = disconnected.set
    try:
        await asyncio.to_thread(backend.warmup)
        backend._proc.terminate()
        await asyncio.to_thread(backend._proc.join, 2)
        assert await asyncio.to_thread(disconnected.wait, 2)
        assert not backend.ready
        await asyncio.to_thread(backend.warmup)
        assert backend.ready
    finally:
        await asyncio.to_thread(backend.close)


@pytest.mark.asyncio
async def test_cold_load_cancel_releases_process_and_blocks_late_unowned_start():
    backend = VoiceModelBackend({}, {}, target=delayed_models)
    task = asyncio.create_task(asyncio.to_thread(backend.warmup))
    try:
        while not backend.state()["pending"]:
            await asyncio.sleep(0.01)
        assert await asyncio.to_thread(backend.cancel_loading_if_unused)
        with pytest.raises(RuntimeError):
            await task
        assert backend.state()["pid"] is None
        with pytest.raises(RuntimeError, match="cancelled"):
            await asyncio.to_thread(backend.warmup)
        backend.retain_audio()
        await asyncio.to_thread(backend.warmup)
        assert backend.ready
        backend.release_audio()
    finally:
        await asyncio.to_thread(backend.close)
@pytest.mark.asyncio
async def test_isolated_pipeline_warmup_only_starts_shared_worker_once():
    from unittest.mock import Mock

    from yuiro.audio import VoicePipeline

    pipe = VoicePipeline()
    worker = Mock()
    pipe._model_backend = worker
    worker.warmup.side_effect = RuntimeError("fake boot failure")
    with pytest.raises(RuntimeError, match="fake boot failure"):
        await pipe.warmup()
    worker.warmup.assert_called_once()
    assert pipe._state == pipe.STATE_ERROR

    worker.warmup.side_effect = None
    await pipe.warmup()
    assert worker.warmup.call_count == 2
    assert pipe.is_ready()
