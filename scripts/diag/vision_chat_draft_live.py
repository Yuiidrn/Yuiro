"""真实双角色草稿隔离；使用本地色块，不发送聊天或调用模型。"""
import asyncio
import json

from c0_live_acceptance import PET, Page, pages
from vision_window_changes_live import wait


async def run():
    available = await pages()
    pet = next(p for p in available if p["title"] == "Yuiro")
    async with Page(pet) as desktop:
        state = "(()=>{" + PET + """return {role:app.activeCharacter,revision:app.characterRevision,
          ready:!!app.controlReady && !app.resultCharacterSwitching && !!app.sessionId,
          occupied:!!(app.chatImage||app.imageLoading||app.input||app.isRecording||
            app.songState?.active||app.turnBusy||app.presence!=='idle'),open:!!app.chatOpen}})()"""
        await wait(desktop, f"({state}).ready")
        initial = await desktop.evaluate(state)
        assert initial["ready"] and not initial["occupied"], "当前聊天有未完成的输入或输出"
        original = initial["role"]
        assert original in {"hotaru", "hiyori"}
        await desktop.evaluate("window.yuiro.openDev('vision')")
        for _ in range(30):
            panel = next((p for p in await pages() if "dev.html" in p["url"]), None)
            if panel:
                break
            await asyncio.sleep(.1)
        async with Page(panel) as dev:
            await wait(dev, "!!document.querySelector('.vision-panel')")
            assert not await dev.evaluate("!!document.querySelector('.vision-preview video,.vision-preview img')")
            await dev.evaluate("""(()=>{const c=document.createElement('canvas');c.width=64;c.height=48;
              const ctx=c.getContext('2d');ctx.fillStyle='#86aca9';ctx.fillRect(0,0,64,48);
              window.__draftFixture=c.toDataURL('image/jpeg').split(',')[1]})()""")
            await desktop.evaluate("""(()=>{const send=WebSocket.prototype.send;
              window.__draftSent=0; WebSocket.prototype.send=function(frame){
                if(typeof frame==='string'&&JSON.parse(frame).type==='chat:user')window.__draftSent++;
                return send.call(this,frame)
              };window.__draftRestore=()=>{WebSocket.prototype.send=send;delete window.__draftSent;delete window.__draftRestore}})()""")

            async def switch(role):
                await dev.evaluate("""(()=>{const el=document.querySelector('.character-picker select');
                  if(!el||el.disabled)throw Error('角色切换未就绪');
                  el.value=ROLE;el.dispatchEvent(new Event('change',{bubbles:true}))})()"""
                    .replace("ROLE", json.dumps(role)))
                await wait(desktop, f"({state}).role==={json.dumps(role)} && ({state}).ready", 30)
                await wait(dev, "!document.querySelector('.character-picker select')?.disabled")

            async def offer(role, revision):
                return await dev.evaluate("window.yuiro.offerVisionDraft({role:" + json.dumps(role)
                    + ",revision:" + str(revision) + ",jpeg:window.__draftFixture})")

            other = "hiyori" if original == "hotaru" else "hotaru"
            try:
                for role, next_role in [(original, other), (other, original)]:
                    revision = (await desktop.evaluate(state))["revision"]
                    assert await offer(next_role, revision) == "stale"
                    assert await offer(role, revision+1) == "stale"
                    assert await offer(role, revision) == "attached"
                    await wait(desktop, "document.querySelector('.chat-attachment img')?.naturalWidth===64")
                    assert await offer(role, revision) == "occupied"
                    await switch(next_role)
                    assert not await desktop.evaluate("!!document.querySelector('.chat-attachment img')")
                assert await desktop.evaluate("window.__draftSent") == 0
                print(json.dumps({"roles":[original,other],"occupied":"preserved","switch":"cleared",
                                  "stale_role_revision":"rejected","chat_user_sent":0,"restored":original}))
            finally:
                # 只移除探针自己的色块，不触碰已有图片。
                fixture = await dev.evaluate("window.__draftFixture")
                await desktop.evaluate("""(()=>{const img=document.querySelector('.chat-attachment img');
                  if(img?.src==='data:image/jpeg;base64,'+IMAGE)document.querySelector('.chat-attachment button').click()})()"""
                    .replace("IMAGE", json.dumps(fixture)))
                if (await desktop.evaluate(state))["role"] != original:
                    await switch(original)
                if not initial["open"]:
                    await desktop.evaluate("(()=>{" + PET + "if(app.chatOpen)app.toggle('chat')})()")
                await desktop.evaluate("window.__draftRestore?.()")
                await dev.evaluate("delete window.__draftFixture")


if __name__ == "__main__":
    asyncio.run(run())
