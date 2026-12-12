"""Windows 真窗口 → Electron 变化框 → 局部 JPEG。只采集脚本自建的色块窗口。"""
import asyncio
import argparse
import base64
import json
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from c0_live_acceptance import PET, Page, pages


async def verify_chat_crop(desktop, ui, button, direct=False):
    # 在 JS 侧取摘要，只比较本探针生成的窗口色块。
    digest = """async src=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',
        new TextEncoder().encode(src)))).join('.')"""
    chat_was_open = await desktop.evaluate("(()=>{" + PET + "return !!app.chatOpen})()")
    if direct:
        original = await ui.evaluate("""(()=>{const src=document.querySelector('.crop-host canvas');
          const box=document.querySelector('.crop-outline').style;
          const left=parseFloat(box.left)/100*src.width, top=parseFloat(box.top)/100*src.height;
          const x=Math.floor(left), y=Math.floor(top);
          const c=document.createElement('canvas');c.width=Math.ceil(left+parseFloat(box.width)/100*src.width)-x;
          c.height=Math.ceil(top+parseFloat(box.height)/100*src.height)-y;
          c.getContext('2d').drawImage(src,x,y,c.width,c.height,0,0,c.width,c.height);
          return (DIGEST)(c.toDataURL('image/jpeg',.75))})()""".replace("DIGEST",digest))
    else:
        original = await ui.evaluate(f"({digest})(document.querySelector('.vision-preview img').src)")
    action = "将选区放入聊天" if direct else "将图片放入聊天"
    await ui.evaluate(f"{button}({json.dumps(action)}).click()")
    try:
        await wait(desktop, "document.querySelector('.chat-attachment img')?.naturalWidth")
        copied = await desktop.evaluate(f"({digest})(document.querySelector('.chat-attachment img').src)")
        assert copied == original
        await wait(ui, "document.querySelector('.vision-heading')?.textContent.includes('图片已放入桌宠聊天')")
        if direct:
            return await desktop.evaluate("""(()=>{const img=document.querySelector('.chat-attachment img');
                const c=document.createElement('canvas');c.width=c.height=1;
                const ctx=c.getContext('2d');ctx.drawImage(img,0,0,1,1);
                return {width:img.naturalWidth,height:img.naturalHeight,brightness:ctx.getImageData(0,0,1,1).data[0]}})()""")
    finally:
        await desktop.evaluate("""(async()=>{const img=document.querySelector('.chat-attachment img');
            if(img && await (DIGEST)(img.src) === EXPECTED)
              document.querySelector('.chat-attachment button').click()})()"""
            .replace("DIGEST", digest).replace("EXPECTED", json.dumps(original)))
        if not chat_was_open:
            await desktop.evaluate("(()=>{" + PET +
                "if(app.chatOpen&&!app.input&&!app.chatImage)app.toggle('chat')})()")


async def wait(page, expression, timeout=15):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        value = await page.evaluate(expression)
        if value:
            return value
        await asyncio.sleep(.08)
    raise TimeoutError(expression)


async def start_fixture_window(ui, title, button):
    await ui.evaluate(f"{button}('选择窗口').click()")
    await wait(ui, """(()=>{const el=document.querySelector('select[aria-label="采集窗口"]');
        const opt=el && [...el.options].find(o=>o.text===TITLE);if(!opt)return false;
        el.value=opt.value;el.dispatchEvent(new Event('change',{bubbles:true}));return true})()""".replace("TITLE", json.dumps(title)))
    await wait(ui, f"!!{button}('开始本地观察')")
    point = await ui.evaluate("(()=>{const b="+button+"('开始本地观察');b.scrollIntoView({block:'center'});const r=b.getBoundingClientRect();return {x:r.x+r.width/2,y:r.y+r.height/2}})()")
    for action in ["mousePressed", "mouseReleased"]:
        await ui.call("Input.dispatchMouseEvent", dict(type=action, button="left", clickCount=1, **point))
    await wait(ui, "document.querySelector('.vision-feed video')?.videoWidth")


async def verify_stop_controls(desktop, ui, title, button):
    state = "window.yuiro.visionObservationState()"
    ended = "window.__changeTestTrack.readyState === 'ended' && !document.querySelector('.vision-feed video')"
    remember_track = "window.__changeTestTrack=document.querySelector('.vision-feed video').srcObject.getVideoTracks()[0]"
    await ui.evaluate(remember_track + ";true")
    first = await desktop.evaluate(state)
    assert first and first["kind"] == "window", first
    await desktop.evaluate("(()=>{" + PET + "app.menuOpen=true})()")
    stop_button = "document.querySelector('.bm-icon[aria-label=\"停止窗口采集\"]')"
    await wait(desktop, f"!!{stop_button}")
    await desktop.evaluate(f"window.__previousStop={stop_button};window.__previousStop.click()")
    await wait(ui, ended)
    await wait(desktop, f"(async()=>await {state}===null)()")
    try:
        await start_fixture_window(ui, title, button)
        await ui.evaluate(remember_track + ";true")
        second = await desktop.evaluate(state)
        assert second and second["id"] != first["id"] and second["kind"] == "window"
        await desktop.evaluate("window.__previousStop.click()")
        assert not await desktop.evaluate(f"window.yuiro.stopVisionObservation({json.dumps(first['id'])})")
        assert await desktop.evaluate(state) == second
        assert await ui.evaluate("window.__changeTestTrack.readyState === 'live'")
        await ui.evaluate(f"{button}('停止并清除').click()")
        await wait(ui, ended)
        await wait(desktop, f"(async()=>await {state}===null)()")
        print("功能岛、调试台各停止一轮；旧按钮和旧编号均未停止新轨道")
    finally:
        await desktop.evaluate("(()=>{" + PET + "delete window.__previousStop;app.closeMenu()})()")


async def verify(title, signal, freeze=False, scoped=False, stop_controls=False):
    pet = next(p for p in await pages() if p["title"] == "Yuiro")
    async with Page(pet) as desktop:
        await desktop.evaluate("window.yuiro.openDev('vision')")
    for _ in range(80):
        panel = next((p for p in await pages() if "dev.html" in p["url"]), None)
        if panel:
            break
        await asyncio.sleep(.1)
    if not panel:
        raise RuntimeError("视觉调试台未打开")
    async with Page(panel) as ui, Page(pet) as desktop:
        button = "(s=>[...document.querySelectorAll('.vision-panel button')].find(b=>b.textContent.trim()===s && !b.disabled))"
        await wait(ui, f"!!{button}('选择窗口')")
        assert not await ui.evaluate("!!document.querySelector('.vision-panel video,.vision-panel img,.frozen-editor')"), "已有采集或预览"
        assert not await desktop.evaluate("(()=>{"+PET+"return !!(app.chatImage||app.input||app.turnBusy)})()"), "当前聊天有输入或回复"
        await ui.call("Page.bringToFront")
        try:
            await start_fixture_window(ui, title, button)
            if stop_controls:
                return await verify_stop_controls(desktop, ui, title, button)
            await wait(ui, "document.querySelector('.vision-preview details')?.textContent.includes('静止窗口每秒')")
            stats = await ui.evaluate("document.querySelector('.vision-preview details p:last-child').textContent")
            full = await ui.evaluate("""(()=>{const v=document.querySelector('.vision-feed video');
                window.__changeTestTrack=v.srcObject.getVideoTracks()[0];return [v.videoWidth,v.videoHeight]})()""")
            if scoped:
                await ui.evaluate(f"{button}('圈选观察区').click()")
                await wait(ui, f"!!{button}('使用观察区')")
                await ui.evaluate(f"{button}('使用观察区').click()")
                await wait(ui, "!!document.querySelector('.watch-outline')")
            if freeze:
                await ui.evaluate(f"{button}('定格下一处变化').click()")
                await wait(ui, f"!!{button}('取消定格')")
                await ui.evaluate(f"{button}('取消定格').click()")
                await wait(ui, f"!!{button}('定格下一处变化')")
                await ui.evaluate(f"{button}('定格下一处变化').click()")
                await wait(ui, "document.querySelector('.vision-heading').textContent.includes('等待下一处局部变化')")
            start = time.monotonic()
            signal.touch()
            try:
                await wait(ui, "!!document.querySelector('.frozen-editor canvas')" if freeze else "!!document.querySelector('.change-region')")
            except TimeoutError as exc:
                details = await ui.evaluate('''(()=>{const p=document.querySelector('.vision-panel');
                    return [p.querySelector('.vision-heading')?.innerText,p.querySelector('details')?.textContent,
                    p.querySelector('[role="alert"]')?.innerText,!!p.querySelector('.watch-outline')]})()''')
                raise RuntimeError(f"未收到变化，窗口 {full}，调试台 {details}") from exc
            latency = round((time.monotonic()-start)*1000)
            if freeze:
                assert await ui.evaluate("window.__changeTestTrack.readyState === 'ended'")
                for _ in range(80):
                    if signal.with_suffix(".hidden").exists():
                        break
                    await asyncio.sleep(.1)
                assert signal.with_suffix(".hidden").exists(), "原窗口未移走色块"
                bounds = await ui.evaluate("""(()=>{const e=document.querySelector('.crop-surface');
                    e.scrollIntoView({block:'center'});const {x,y,width,height}=e.getBoundingClientRect();return {x,y,width,height}})()""")
                for kind, x, y in (("mousePressed",.70,.48),("mouseMoved",.54,.35),("mouseReleased",.54,.35)):
                    if scoped:
                        x, y = (x - .25)*2, (y - .25)*2
                    await ui.call("Input.dispatchMouseEvent", dict(type=kind,button="left",buttons=0 if kind=="mouseReleased" else 1,
                        x=bounds["x"]+x*bounds["width"],y=bounds["y"]+y*bounds["height"],clickCount=1))
                await wait(ui, f"!!{button}('恢复变化选区')")
                crop = await verify_chat_crop(desktop, ui, button, direct=True)
                assert abs(crop["width"]-.16*full[0])<5 and abs(crop["height"]-.13*full[1])<5, crop
                assert crop["brightness"]>=240, crop
                print(json.dumps({"source":full,"scoped":scoped,"directChatCrop":crop,"track":"ended","signal_to_freeze_ms":latency}))
                return
            else:
                await ui.evaluate("document.querySelector('.change-region').click()")
            await wait(ui, "document.querySelector('.vision-preview img')?.naturalWidth")
            crop = await ui.evaluate("""(()=>{const img=document.querySelector('.vision-preview img');
                const c=document.createElement('canvas');c.width=c.height=1;
                const ctx=c.getContext('2d');ctx.drawImage(img,0,0,1,1);
                return {width:img.naturalWidth,height:img.naturalHeight,
                brightness:ctx.getImageData(0,0,1,1).data[0],track:window.__changeTestTrack.readyState}})()""")
            assert crop["track"] == "ended" and crop["brightness"] > 120, crop
            assert 0 < crop["width"] < full[0] and 0 < crop["height"] < full[1], crop
            await verify_chat_crop(desktop, ui, button)
            print(json.dumps({"source":full, "crop":crop, "freeze":freeze,"signal_to_selection_ms":latency,
                              "sampling":stats, "chat_thumbnail_matches":True}, ensure_ascii=False))
        finally:
            await ui.evaluate(f"{button}('停止并清除')?.click();delete window.__changeTestTrack")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true", help="定格短暂色块，等它消失后反向框选并交接")
    parser.add_argument("--scope", action="store_true", help="只观察中间一半宽高，可与 --freeze 合用")
    parser.add_argument("--stop-controls", action="store_true", help="连续两轮通过功能岛和调试台停止采集，检查旧按钮")
    options = parser.parse_args()
    title = "Yuiro Vision " + uuid.uuid4().hex[:10]
    with tempfile.TemporaryDirectory(dir=".env-local") as scratch:
        signal = Path(scratch).resolve() / "change"
        script = """
Add-Type -AssemblyName System.Windows.Forms
$f=New-Object Windows.Forms.Form
$f.Text='TITLE'; $f.ClientSize=New-Object Drawing.Size(600,360)
$f.BackColor=[Drawing.Color]::FromArgb(40,40,40)
$p=New-Object Windows.Forms.Panel
$p.Bounds=New-Object Drawing.Rectangle(300,80,155,115)
$p.BackColor=[Drawing.Color]::White; $p.Visible=$false; $f.Controls.Add($p)
$t=New-Object Windows.Forms.Timer; $t.Interval=100
$t.add_Tick({
  if(-not [IO.File]::Exists('SIGNAL')){return}
  if(-not $p.Visible){
    $f.Left += 32
    $p.Visible=$true
    if('FREEZE' -eq 'yes'){$t.Interval=1000}else{$t.Stop()}
  }else{
    $p.Visible=$false
    $f.Refresh()
    [IO.File]::WriteAllText('SIGNAL.hidden','hidden')
    $t.Stop()
  }
})
$t.Start(); [Windows.Forms.Application]::Run($f)
""".replace("TITLE", title).replace("SIGNAL", str(signal).replace("'", "''")).replace("FREEZE", "yes" if options.freeze else "no")
        args = ["powershell", "-NoProfile", "-EncodedCommand",
                base64.b64encode(script.encode("utf-16-le")).decode()]
        with subprocess.Popen(args, creationflags=subprocess.CREATE_NO_WINDOW) as fixture:
            try:
                asyncio.run(verify(title, signal, options.freeze, options.scope, options.stop_controls))
            finally:
                fixture.terminate()


if __name__ == "__main__":
    main()
