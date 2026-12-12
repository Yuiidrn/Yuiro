"""当前桌宠实窗帧间隔与本机视觉负载。输入来自 Matplotlib 随包静态样图。"""
import asyncio
import io
import json
import math
import os
import sys
import time
import weakref
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil
from c0_live_acceptance import Page, pages
from PIL import Image
from vision_window_changes_live import wait

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro.vision_face import FaceModels
from yuiro.vision_gesture import WaveClassifier


def p95(samples):
    return round(sorted(samples)[math.ceil(len(samples)*.95)-1], 2) if samples else None


def fixture():
    from matplotlib import get_data_path

    with Image.open(Path(get_data_path()) / "sample_data" / "grace_hopper.jpg") as img:
        img.thumbnail((416, 312))
        encoded = io.BytesIO()
        img.save(encoded, "JPEG", quality=75)
        return encoded.getvalue()


async def warmup_route(check_release=False):
    """真实模型、同一公开样图的临时模板、独立 ASGI 实例；不接触角色钥匙串。"""
    import httpx
    from fastapi import FastAPI
    from yuiro.vision import router

    jpeg = fixture()
    detector = FaceModels()
    status, vector = detector.inspect(jpeg, match=True)
    assert status == "visible" and vector is not None
    del detector
    app = FastAPI()
    app.include_router(router)
    app.state.app_config = SimpleNamespace(server=SimpleNamespace(shared_secret="fixture"))
    app.state.characters = SimpleNamespace(switching=False, revision=1, store=SimpleNamespace(active=lambda:"fixture"))
    process = psutil.Process()

    def rss_mib():
        return round(process.memory_info().rss / 1024**2, 1)

    async def observe_once(client):
        started = time.perf_counter()
        def elapsed():
            return round((time.perf_counter()-started)*1000)

        result = {}
        with patch("yuiro.vision_face.load_template", return_value=[vector]):
            opened = await client.post("/api/vision/face/start?mode=observe&revision=1&wave=true")
        opened.raise_for_status()
        assert opened.json()["wave_state"] == "waiting_face"
        result["startMs"] = elapsed()
        client.headers["x-vision-lease"] = opened.json()["token"]
        try:
            while elapsed() < 16000:
                frame = await client.post("/api/vision/face/frame",content=jpeg)
                frame.raise_for_status()
                data = frame.json()
                if data["summary"]["verified"]:
                    result.setdefault("firstVerifiedMs", elapsed())
                if data["wave_state"] == "loading":
                    result["framesWhilePreparing"] = result.get("framesWhilePreparing",0)+1
                if data["wave_state"] == "ready":
                    result["waveReadyMs"] = elapsed()
                    break
                await asyncio.sleep(.15)
            assert "waveReadyMs" in result and result["framesWhilePreparing"] >= 1
            if check_release:
                models = weakref.ref(app.state.face_lease.models)
                classifier = weakref.ref(app.state.face_lease.wave_classifier)
                result["readyMiB"] = rss_mib()
        finally:
            stop_start = time.perf_counter()
            closed = await client.delete("/api/vision/face/lease")
            closed.raise_for_status()
            result["stopMs"] = round((time.perf_counter()-stop_start)*1000, 1)
            job = getattr(app.state,"wave_job",None)
            if job is not None:
                await job
        if check_release:
            result["afterStopMiB"] = rss_mib()
            await asyncio.sleep(5)
            result["after5sMiB"] = rss_mib()
            assert models() is None and classifier() is None, "停止后仍有识别模型实例"
        return result

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test") as client:
        client.headers["x-yuiro-secret"] = "fixture"
        if not check_release:
            stats = await observe_once(client)
        else:
            stats = {"beforeObservationMiB":rss_mib(), "cycles":[]}
            for _ in range(3):
                stats["cycles"].append(await observe_once(client))
            samples = []
            cpu = time.process_time()
            wall = time.perf_counter()
            for _ in range(6):
                await asyncio.sleep(10)
                assert app.state.face_lease is None
                assert all(getattr(app.state,key,None) is None for key in ("face_job","wave_job"))
                samples.append(rss_mib())
            stats["idleMiBAt10sIntervals"] = samples
            stats["idleOneCorePercent"] = round(100*(time.process_time()-cpu)/(time.perf_counter()-wall), 2)
            stats["modelsReleased"] = True
    print(json.dumps(stats))


def reference_pcm():
    import numpy as np
    import soundfile as sf
    from scipy.signal import resample_poly

    audio, rate = sf.read(ROOT / 'assets/voices/Model/Neuro/参考音频.wav',dtype='float32')
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    factor = math.gcd(rate,16000)
    audio = resample_poly(audio,16000//factor,rate//factor)
    return (np.clip(audio,-1,1)*32767).astype('<i2').tobytes()


async def transcribe(client, pcm, role):
    await asyncio.sleep(.35)
    begin = time.perf_counter()
    res = await client.post("http://127.0.0.1:8200/api/diary/transcribe", content=pcm, headers={
        "Content-Type":"application/octet-stream", "x-yuiro-character":role,
        "x-yuiro-secret":os.environ["YUIRO_SHARED_SECRET"]})
    res.raise_for_status()
    data = res.json()
    if not data.get("ok") or not data.get("text"):
        raise RuntimeError("本机参考音频未得到有效转写")
    return {"asrMs":data["duration_ms"],"asrWallMs":round(1000*(time.perf_counter()-begin))}


async def main():
    import httpx

    pcm = reference_pcm() if "--asr" in sys.argv else None
    sample = fixture()
    process = psutil.Process()
    memory = {"fixtureReadyMiB":round(process.memory_info().rss/2**20,1)}
    face = FaceModels()
    face.measure_nod = True
    assert face.inspect(sample, match=True)[0] == "visible"
    memory["faceWarmMiB"] = round(process.memory_info().rss/2**20,1)
    start_wave = time.perf_counter()
    wave = WaveClassifier()
    wave.palm(sample)
    memory["gestureWarmMiB"] = round(process.memory_info().rss/2**20,1)
    cold_ms = round((time.perf_counter()-start_wave)*1000)
    pet = next(p for p in await pages() if p["title"] == "Yuiro")
    rows = []
    async with Page(pet) as window, httpx.AsyncClient(trust_env=False,timeout=60) as client:
        await window.call("Page.bringToFront")
        if pcm:
            role = await window.evaluate("localStorage.getItem('yuiro-active-character')")
            await transcribe(client, pcm, role)
        for mode in ("off", "gesture", "yield", "yield", "gesture", "off"):
            face.measure_nod = mode == "gesture"
            target = await wait(window, """(()=>{const view=document.querySelector('#app')?._vnode?.component;
              const stage=view?.refs.petComponent;return stage?.$props.presence==='idle' && !document.hidden
              && localStorage.getItem('yuiro-active-character')})()""")
            async def sample_render():
                return await window.evaluate("""(async()=>{
                  const stage=document.querySelector('#app')._vnode.component.refs.petComponent;
                  const intervals=[];let id=0,last=0;
                  function frame(t){if(last)intervals.push(t-last);last=t;id=requestAnimationFrame(frame)}
                  id=requestAnimationFrame(frame);
                  try{const probe=await stage.measureFrameBudget(3500);
                    if(probe.aborted||intervals.length<30||stage.$props.presence!=='idle')
                      throw Error('测量中断 '+JSON.stringify([probe.aborted,intervals.length,stage.$props.presence]));
                    intervals.sort((a,b)=>a-b);
                    return {frames:probe.modelFrames,rafP95Ms:intervals[Math.ceil(intervals.length*.95)-1],
                      coreP95Ms:probe.phases['core-evaluation'].p95Ms}}
                  finally{cancelAnimationFrame(id)}
                })()""")

            def infer(match, check_wave):
                assert face.inspect(sample, match=match)[0] == "visible"
                if check_wave:
                    wave.palm(sample)

            render = asyncio.create_task(sample_render())
            speech = asyncio.create_task(transcribe(client,pcm,target)) if pcm else None
            started = time.perf_counter()
            last_match = float("-inf")
            times = []
            cpu = time.process_time()
            try:
                while mode != "off" and not render.done():
                    begin = time.perf_counter()
                    if begin-started >= 3.5:
                        break
                    match = begin-last_match >= 2
                    if match:
                        last_match = begin
                    await asyncio.to_thread(infer, match, mode == "gesture")
                    elapsed = time.perf_counter()-begin
                    times.append(1000*elapsed)
                    await asyncio.sleep(max(0, (.125 if mode == "gesture" else .5)-elapsed))
                metrics = await render
                if speech:
                    metrics.update(await speech)
            finally:
                await asyncio.gather(*([render,speech] if speech else [render]),return_exceptions=True)
            duration = time.perf_counter()-started
            rows.append(dict(role=target, mode=mode, cvFrames=len(times), inferenceP95Ms=p95(times),
                             cvProcessCorePct=round(100*(time.process_time()-cpu)/duration,1),
                             cvProcessRssMiB=round(process.memory_info().rss/2**20,1), **metrics))
    print(json.dumps({"gestureColdMs":cold_ms, "workingSet":memory, "trials":rows}, indent=2))


if __name__ == "__main__":
    if "--release" in sys.argv or "--warmup" in sys.argv:
        asyncio.run(warmup_route(check_release="--release" in sys.argv))
    else:
        asyncio.run(main())
