"""正式桌宠/调试台实机回归；使用本地合成音轨，测试后恢复 Hotaru。"""
import asyncio
import base64
import json
from pathlib import Path
from appearance_thumbnails_live import connect, pages

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/plan/song-desktop-install'
MODEL='/live2d/Hotaru Shiomi/016_live-mode_live_01/016_live-mode_live_01.model3.json'
CLIP=dict(id='hotaru-keyboard-demo',title='白花舞台',start=0,end=30.266,volume=.4,cues=json.dumps([
    dict(at=0,motion='Motion',index=0,text='白花舞台 · 合成音乐示例'),
    dict(at=4.983,motion='Motion',index=3,text='键盘演奏 · 第一乐句'),
    dict(at=15.633,motion='Motion',index=6,text='键盘演奏 · 第二乐句'),
    dict(at=26.283,motion='Motion',index=1,text='谢谢聆听')],ensure_ascii=False))

async def main():
    OUT.mkdir(parents=True,exist_ok=True)
    pet=next(p for p in pages() if 'index.html' in p['url'])
    dev=next(p for p in pages() if 'dev.html' in p['url'])
    results={}
    async def run(pc,pe):
        owner=await pe('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner')
        assert owner['characterId']=='hotaru',owner
        original=owner['modelPath']
        async def dcwork(dc,de):
            async def wait(condition,ev=pe,seconds=25):
                for _ in range(int(seconds*4)):
                    if await ev(condition):return
                    await asyncio.sleep(.25)
                raise RuntimeError('等待超时: '+condition)
            async def click(text):
                r=await dc('Runtime.evaluate',dict(expression='[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==='+json.dumps(text)+').click()',userGesture=True,returnByValue=True))
                assert 'exceptionDetails' not in r,r
            await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="外观").click()')
            await asyncio.sleep(1)
            await de('''(()=>{const key='hotaru:'+'''+json.dumps(MODEL)+''',lib=JSON.parse(localStorage.getItem('yuiro-song-clips-v1')||'{}');lib[key]=[...(lib[key]||[]).filter(c=>c.id!=="hotaru-keyboard-demo"),'''+json.dumps(CLIP,ensure_ascii=False)+'''];localStorage.setItem('yuiro-song-clips-v1',JSON.stringify(lib))})()''')
            await click('歌曲片段')
            await wait('!!document.querySelector("input[type=file]")&&!document.querySelector(".stage-loading")',de)
            await de('''(()=>{const s=document.querySelector('[aria-label="演出片段"]');s.value='hotaru-keyboard-demo';s.dispatchEvent(new Event('change',{bubbles:true}));window.songStatuses=[];window.yuiro.on(e=>{if(e.type==='song:status')songStatuses.push(e.status)})})()''')
            await asyncio.sleep(.3)
            root=(await dc('DOM.getDocument'))['root']['nodeId']
            ids=(await dc('DOM.querySelectorAll',dict(nodeId=root,selector='input[type=file]')))['nodeIds']
            for node,name in zip(ids,['demo-piano-vowels.wav','demo-vowels.wav']):
                await dc('DOM.setFileInputFiles',dict(nodeId=node,files=[str(ROOT/'.env-local/song-demo'/name)]))
                await asyncio.sleep(1)
            await pe('''window.songSources=[];const a=AudioBufferSourceNode.prototype.start,b=AudioBufferSourceNode.prototype.stop;AudioBufferSourceNode.prototype.start=function(...args){songSources.push(this);return a.apply(this,args)};AudioBufferSourceNode.prototype.stop=function(...args){this.demoStopped=true;return b.apply(this,args)}''')
            await click('在桌宠上演出')
            await wait('window.songStatuses.some(s=>s.state==="playing")',de)
            await asyncio.sleep(6)
            results['firstModel']=await pe('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()')
            assert results['firstModel']==MODEL
            results['lowPriorityProtected']=await pe('''(()=>{const s=document.querySelector('#app')._vnode.component.refs.petComponent,before=s.getAvatarState();s.applyAvatarIntent({motion:'Motion',motion_index:8,priority:1,source:'activity'});return JSON.stringify(before)===JSON.stringify(s.getAvatarState())})()''')
            assert results['lowPriorityProtected']
            shot=await pc('Page.captureScreenshot',dict(format='png'))
            (OUT/'desktop-playing.png').write_bytes(base64.b64decode(shot['data']))
            await pe('document.querySelector(".song-desktop-control button").click()')
            await wait('!document.querySelector(".song-desktop-control")&&document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()==='+json.dumps(original))
            assert await pe('songSources.every(s=>s.demoStopped)'), '停止后源未清理'
            results['manualStop']=True
            results['audioRoleIsolated']=await de('window.yuiro.readSongAudio('+json.dumps(json.dumps(['hiyori',MODEL,CLIP['id']]))+').then(x=>Object.keys(x).length===0)')
            assert results['audioRoleIsolated']
            # 刷新配置窗口后直接请求，验证本机固定媒体库音轨可恢复。
            await dc('Page.reload');await asyncio.sleep(2)
            await de('window.songStatuses=[];window.yuiro.on(e=>{if(e.type==="song:status")songStatuses.push(e.status)})')
            await de('window.yuiro.startSongClip('+json.dumps(dict(requestId='persisted-demo',characterId='hotaru',modelPath=MODEL,clipId=CLIP['id']))+')')
            await wait('songStatuses.some(s=>s.requestId==="persisted-demo"&&s.state==="playing")',de)
            await wait('songStatuses.some(s=>s.requestId==="persisted-demo"&&s.state==="finished")',de,40)
            await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()==='+json.dumps(original))
            results['persistentFullPlayback']=True
            results['statuses']=await de('songStatuses')
            # 对话源身份的真换角取消；不修改角色卡内容。
            await de('window.yuiro.startSongClip('+json.dumps(dict(requestId='switch-demo',characterId='hotaru',modelPath=MODEL,clipId=CLIP['id']))+')')
            await wait('songStatuses.some(s=>s.requestId==="switch-demo"&&s.state==="playing")',de)
            async def switch(role):
                return await pe('''(async()=>{const r=await fetch('http://127.0.0.1:8200/api/characters/switch',{method:'POST',headers:{'content-type':'application/json','x-yuiro-secret':await window.yuiro.getEngineSecret()},body:JSON.stringify({id:'''+json.dumps(role)+'''})});return r.status})()''')
            try:
                assert await switch('hiyori')==200
                await wait('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner.characterId==="hiyori"')
                await wait('!document.querySelector(".song-desktop-control")')
                assert await pe('songSources.every(s=>s.demoStopped)')
                await de('window.yuiro.startSongClip('+json.dumps(dict(requestId='wrong-role',characterId='hotaru',modelPath=MODEL,clipId=CLIP['id']))+')')
                await wait('songStatuses.some(s=>s.requestId==="wrong-role"&&s.state==="error")',de)
                results['switchCleanupAndRoleRejection']=True
            finally:
                await switch('hotaru')
                await wait('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner.characterId==="hotaru"')
            results['allStatuses']=await de('songStatuses')
            results['restoredModel']=await pe('document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()')
            await wait('!document.querySelector("#app")._vnode.component.refs.songHost.$props.blocked&&document.querySelector("#app")._vnode.component.refs.petComponent.getCompanionState().ready&&document.querySelector("#app")._vnode.component.refs.petComponent.getAvatarState().until<Date.now()')
            await de('window.yuiro.relayChat("/演出 白花舞台")')
            await wait('!!document.querySelector(".song-desktop-control")')
            await asyncio.sleep(2)
            await de('window.yuiro.relayChat("/停止演出")')
            await wait('!document.querySelector(".song-desktop-control")')
            assert await pe('songSources.every(s=>s.demoStopped)')
            results['textCommands']=True
            await wait('document.querySelector("#app")._vnode.component.refs.petComponent.getCompanionState().ready&&document.querySelector("#app")._vnode.component.refs.petComponent.getModelPath()==='+json.dumps(original))
            (OUT/'live-check.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
            print('PASS: real desktop IPC, persisted audio, full playback, stop, model restore, Hiyori rejection, role-switch cleanup')
        await connect(dev,dcwork)
    await connect(pet,run)

if __name__=='__main__':asyncio.run(main())
