"""真实角色 TTS → 临时静音 Electron 桌宠 → WebAudio 回执。不打开摄像头或麦克风。

需先以 -Inspect 开发模式启动壳层。从仓库根运行，角色配置只读。
"""
import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import httpx

from c0_live_acceptance import PET, Page, pages

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))

# 独立 Chromium 配置和存储，加载项目原有 index.html / App.vue。
BOOT = """
const {app,BrowserWindow}=require('electron');
app.setPath('userData',process.argv[2]);
app.commandLine.appendSwitch('remote-debugging-port','0');
app.commandLine.appendSwitch('autoplay-policy','no-user-gesture-required');
process.stdin.on('data',()=>app.quit());
app.whenReady().then(()=>{const w=new BrowserWindow({show:false,width:520,height:720,
  webPreferences:{offscreen:true,backgroundThrottling:false}});w.webContents.setAudioMuted(true);
  w.webContents.on('destroyed',()=>app.quit());global.windowForTest=w;
  w.loadURL('http://localhost:5173/@vite/client').then(()=>require('node:fs').writeFileSync(require('node:path').join(process.argv[2],'window-ready'),'1'))});
"""

SETUP = """
const config = FIXTURE;
window.receipts=[];
window.fixtureErrors=[];
addEventListener('error',e=>window.fixtureErrors.push(String(e.message).slice(0,150)));
addEventListener('unhandledrejection',e=>window.fixtureErrors.push(String(e.reason).slice(0,150)));
const realFetch=window.fetch.bind(window);
window.fetch=(input,options)=>{
  const url=new URL(typeof input==='string'?input:input.url||input,location.href);
  if(url.port!=='8200')return realFetch(input,options);
  return Promise.resolve(Response.json(url.pathname==='/api/config'?config.settings:{}));
};
window.yuiro=new Proxy({getEngineSecret:async()=>'fixture',inspectPetModel:async()=>config.manifest,
  publishDetached:s=>{window.lastSurface=s}}, {get:(obj,k)=>obj[k]??(()=>{})});
const NativeSocket=window.WebSocket;
class LocalSocket extends EventTarget {
  constructor(url){super();this.readyState=0;window.fixtureSocket=this;
    setTimeout(()=>{this.readyState=1;this.onopen?.();window.deliver({type:'session:ready',session_id:'fixture',generation:3})},10)}
  send(text){const msg=JSON.parse(text);if(['vision:voice_receipt','avatar:receipt'].includes(msg.type))window.receipts.push(msg);
    if(window.cutOnPlayback && msg.type==='vision:voice_receipt' && msg.phase==='playing'){
      window.cutOnPlayback=false;setTimeout(()=>{this.readyState=3;this.onclose({code:1006});window.cutDone=true},0)
    }}
  close(){this.readyState=3}
}
window.WebSocket=new Proxy(NativeSocket,{construct(target,args){
  if(new URL(args[0],location.href).port==='8200')return new LocalSocket(args[0]);
  return Reflect.construct(target,args);
}});
window.deliver=frame=>window.fixtureSocket.onmessage?.({data:JSON.stringify(frame)});
"""


async def wait_model(page):
    for _ in range(150):
        ready = await page.evaluate("({session:document.querySelector('.shell-root')?.dataset.engineReady,model:document.querySelector('.live2d-canvas')?.dataset.modelReady,errors:window.fixtureErrors})")
        if ready.get("session")=="true" and ready.get("model")=="true":
            return
        await asyncio.sleep(.15)
    raise RuntimeError(f"桌宠未就绪 {ready}")


async def check_disconnect(page, frames):
    await page.call("Page.navigate", {"url":"about:blank"})
    await page.call("Page.navigate", {"url":"http://localhost:5173/index.html"})
    await wait_model(page)
    await page.evaluate("window.cutOnPlayback=true")
    intent = {**frames[0],"intent_id":"vision-replay","expires_at_ms":round(time.time()*1000)+2000}
    await page.evaluate("window.deliver("+json.dumps(intent)+");true")
    async with asyncio.timeout(3):
        while not await page.evaluate("window.receipts.some(m=>m.type==='avatar:receipt' && m.phase==='started')"):
            await asyncio.sleep(.02)
    audio = [{**f,"reply_request_id":"vision-replay"} for f in frames[1:]]
    for frame in audio:
        await page.evaluate("window.deliver("+json.dumps(frame)+");true")
    async with asyncio.timeout(5):
        while not await page.evaluate("window.cutDone"):
            await asyncio.sleep(.02)
    # 与旧请求绑定的迟到音频和结束包都不能把桌宠再唤醒。
    for frame in audio:
        await page.evaluate("window.deliver("+json.dumps(frame)+");true")
    await asyncio.sleep(.15)
    flags = await page.evaluate("(()=>{"+PET+"return {playing:app.playbackActive(),"
        "pending:app.playbackBudgetState().pending,caption:app.speechVisible,"
        "phases:window.receipts.filter(m=>m.type==='vision:voice_receipt').map(m=>m.phase)}})()")
    assert flags == {"playing":False,"pending":0,"caption":False,"phases":["playing"]}, (
        flags,await page.evaluate("window.lastSurface?.speech?.text"))
    return flags


async def check(role, cfg, manifest, folder):
    import yuiro.main as main
    from yuiro.avatar import AvatarRuntime
    from yuiro.config import effective_motion_slots, effective_persona_maps
    from yuiro.vision import WAVE_GREETING, greeting_outputs, renew_face, visual_playback
    from yuiro.vision_face import FaceLease

    profile = folder / role
    profile.mkdir()
    program = subprocess.check_output(
        ["node", "-p", "require('./shell/node_modules/electron')"], cwd=ROOT, text=True).strip()
    process = await asyncio.create_subprocess_exec(program, str(folder / "boot.cjs"), str(profile),
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = profile / "DevToolsActivePort"
        async with asyncio.timeout(25), httpx.AsyncClient(trust_env=False) as http:
            while True:
                if process.returncode is not None:
                    raise RuntimeError("隔离桌宠提前退出")
                if (profile/"window-ready").exists() and (ports := port_file.read_text().splitlines()):
                    targets = (await http.get(f"http://127.0.0.1:{ports[0]}/json/list")).json()
                    if target := next((p for p in targets if p["type"] == "page"), None):
                        break
                await asyncio.sleep(.1)
        async with Page(target) as page:
            await page.call("Page.enable")
            setup = {"manifest":manifest, "settings":{"character":{"active_id":role,"revision":1},
                     "sections":{"persona":{"model_path":cfg.persona.model_path}}}}
            await page.call("Page.addScriptToEvaluateOnNewDocument",
                            {"source":SETUP.replace("FIXTURE", json.dumps(setup))})
            nav = await page.call("Page.navigate", {"url":"http://localhost:5173/index.html"})
            if "errorText" in nav:
                raise RuntimeError(nav["errorText"])
            await wait_model(page)
            expr, motion, perf = effective_persona_maps(cfg.persona)
            avatar = AvatarRuntime(expression_map=expr, motion_map=motion, performance_map=perf,
                                   motion_slots=effective_motion_slots(cfg.persona))
            roles = SimpleNamespace(switching=False, revision=1, store=SimpleNamespace(active=lambda:role))
            session = SimpleNamespace(generation=3)
            lease = FaceLease((role,1), "observe", greet=True, voice=True, caption=True)
            state = main.app.state
            state.characters, state.sessions, state.avatar = roles, {"fixture":session}, avatar
            state.voice_pipeline, state.app_config = main._build_voice_pipeline(cfg), cfg
            state.face_lease = lease
            cfg.tts.reply_tts_enabled = True
            sent = []

            async def deliver(frame):
                sent.append(frame)
                await page.evaluate("window.deliver("+json.dumps(frame)+");true")
                return 1

            # 引擎下发音频与回执读取共用 CDP 连接，保持请求串行。
            wire = asyncio.Lock()

            async def send(frame):
                async with wire:
                    return await deliver(frame)

            socket = SimpleNamespace(send_json=send)
            session.control_ws = socket
            lease.confirmed_at = time.monotonic()
            next_observation = lease.confirmed_at
            payload = {"source":"vision","text":WAVE_GREETING,"observation_id":lease.observation_id,
                       "observation_deadline":lease.confirmed_at+2}
            with patch.object(main, "_avatar_broadcast", send):
                await main._presence_broadcast(payload)
            assert lease.feedback, "未发起视觉招呼"
            voices = []
            try:
                async with asyncio.timeout(45):
                    while True:
                        if time.monotonic() >= next_observation:
                            # 模拟观察帧继续到达，沿用正式路由的五秒租约和续期函数。
                            renew_face(state,lease)
                            next_observation = time.monotonic()+1
                        async with wire:
                            events = await page.evaluate("window.receipts.splice(0)")
                        for msg in events:
                            print(role,msg["type"],msg["phase"],flush=True)
                            if msg["type"] == "avatar:receipt":
                                if main.receive_visual_playback(state,msg) and msg["phase"]=="started":
                                    main._start_visual_voice(socket, "fixture")
                            elif main.receive_visual_voice(state,socket,"fixture",msg):
                                voices.append(msg["phase"])
                        receipt = visual_playback(lease)
                        if receipt["phase"] in {"timeout","rejected"} or receipt.get("voice_phase") in {
                                "finished","expired","busy","unavailable","failed","empty","cancelled","no_motion"}:
                            break
                        await asyncio.sleep(.02)
                assert voices == ["playing","finished"], (role,receipt,voices,[f["type"] for f in sent])
                lease.timer.cancel()
                caption, spoken, _ = greeting_outputs(WAVE_GREETING,cfg.language)
                assert lease.feedback["voice_text"] == spoken
                assert await page.evaluate("window.lastSurface?.speech?.text") == caption
                disconnected = await check_disconnect(page,sent)
                return {"role":role,"provider":cfg.tts.provider,"caption":caption,"spoken":spoken,
                        "audio_packets":sum(f["type"]=="tts:reply_audio" for f in sent),"voice":voices,
                        "cut_during_replay":disconnected,
                        "motion_start_ms":receipt["start_ms"],"audio_start_ms":receipt["voice_start_ms"]}
            except TimeoutError as exc:
                details = await page.evaluate("(()=>{"+PET+"return {ready:app?.controlReady,voice:app?.visualVoiceRequest,"
                    "budget:app?.playbackBudgetState(),errors:window.fixtureErrors.slice(-3)}})()")
                raise RuntimeError((role,visual_playback(lease),[f["type"] for f in sent],details)) from exc
            finally:
                if lease.timer:
                    lease.timer.cancel()
                if lease.speech_task:
                    if not lease.speech_task.done():
                        lease.speech_task.cancel()
                    await asyncio.gather(lease.speech_task,return_exceptions=True)
    finally:
        if process.returncode is None:
            process.stdin.write(b"quit\n")
            process.stdin.close()
            try:
                await asyncio.wait_for(process.wait(),5)
            except TimeoutError:
                process.terminate()
        await process.wait()


async def run():
    from yuiro.characters import CharacterStore
    from yuiro.config import load_config

    role_ids = sys.argv[1:] or ["hotaru","hiyori"]
    assert all(role in {"hotaru","hiyori"} for role in role_ids)
    path = ROOT / "engine/config.toml"
    configs = {r:CharacterStore(path).resolve(r,load_config(path,with_character=False)) for r in role_ids}
    pet = next(p for p in await pages() if p["url"].endswith("/index.html") or p["url"].rstrip("/").endswith(":5173"))
    async with Page(pet) as live:
        manifests = {r:await live.evaluate("window.yuiro.inspectPetModel("+json.dumps(c.persona.model_path)+")")
                     for r,c in configs.items()}
    results = []
    with tempfile.TemporaryDirectory(dir=ROOT/".env-local") as directory:
        folder = Path(directory)
        (folder/"boot.cjs").write_text(BOOT,encoding="utf-8")
        previous = Path.cwd()
        try:
            os.chdir(folder)
            import yuiro.main  # 隔离初始化产生的配置、数据库和会话文件
            os.chdir(ROOT/"engine")  # 角色引用的相对音色资源按正常入口解析
            for role,cfg in configs.items():
                results.append(await check(role,cfg,manifests[role],folder))
        finally:
            if "yuiro.main" in sys.modules:
                state = sys.modules["yuiro.main"].app.state
                for name in ("diary_store","memory"):
                    resource = getattr(state,name,None)
                    if resource:
                        resource.close()
            os.chdir(previous)
    print(json.dumps(results,ensure_ascii=False,indent=2))


if __name__ == "__main__":
    asyncio.run(run())
