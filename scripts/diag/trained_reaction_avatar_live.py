"""普通聊天输入验证专用候选→Avatar；临时启用实验，结束恢复偏好/释放进程。"""
import asyncio
import json
import time
from pathlib import Path

from appearance_thumbnails_live import connect, pages


async def main():
    async def run(call, evaluate):
        await evaluate('window.reactionStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
        assert await evaluate('reactionStage.$props.presence==="idle"&&!document.querySelector(".mic-btn.recording")')
        role = await evaluate('localStorage.getItem("yuiro-active-character")')
        raw = await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")')
        opened = not await evaluate('!!document.querySelector(".chat-input")')
        toggle = """(()=>{function w(v){if(!v)return;if(v.component?.type.__name==='BracketMenu')return v.component;const c=v.component&&w(v.component.subTree);if(c)return c;for(const a of Array.isArray(v.children)?v.children:[]){const r=w(a);if(r)return r}}const b=w(document.querySelector('#app')._vnode);if(!b)throw Error('Missing chat UI');b.emit('action','chat')})()"""
        rows = []
        started = time.monotonic()
        try:
            warm = await evaluate('''(async()=>{const h={'x-yuiro-secret':await window.yuiro.getEngineSecret(),'Content-Type':'application/json'};const o=await(await fetch('http://127.0.0.1:8200/api/vision/status',{headers:h})).json();for(let i=0;i<60;i++){const r=await fetch('http://127.0.0.1:8200/api/avatar/reaction',{method:'POST',headers:h,body:JSON.stringify({text:'今天被同事当众指责，感觉特别委屈。',character_id:o.character_id,character_revision:o.revision})});if(!r.ok)throw Error('candidate HTTP '+r.status);const v=await r.json();if(v.status==='selected')return v;await new Promise(ok=>setTimeout(ok,150))}throw Error('candidate warmup timeout')})()''')
            assert warm['model'] == 'reachy-gestures'
            prefs = json.loads(raw or '{}')
            prefs[role] = {**prefs.get(role, {}), 'semantic': True}
            value = json.dumps(prefs)
            await evaluate('localStorage.setItem("yuiro-embodied-performance-v1",'+json.dumps(value)+');window.dispatchEvent(new StorageEvent("storage",{key:"yuiro-embodied-performance-v1",newValue:'+json.dumps(value)+',storageArea:localStorage}))')
            if opened:
                await evaluate(toggle)
            await asyncio.sleep(.2)
            started = time.monotonic()
            await evaluate('''(()=>{const i=document.querySelector('.chat-input');if(!i||i.value)throw Error('No input or existing user draft');i.value='今天被同事当众指责，感觉特别委屈，能陪我说两句吗？';i.dispatchEvent(new Event('input',{bubbles:true}));i.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}))})()''')
            saw_reply = False
            for _ in range(900):
                row = await evaluate('({presence:reactionStage.$props.presence,direction:reactionStage.getEmbodimentState().direction,active:reactionStage.getReplyFeedbackState().active,physics:reactionStage.getPhysicsPoseState().mismatches,microphone:!!document.querySelector(".mic-btn.recording")})')
                row['seconds'] = round(time.monotonic() - started, 3)
                rows.append(row)
                saw_reply |= row['active'] and row['direction']['speaker'] == 'say'
                if saw_reply and row['presence'] == 'idle' and not row['active']:
                    break
                await asyncio.sleep(.05 if not saw_reply else .15)
            report = {'scope': 'actual normal UI -> trained candidate -> Avatar -> Agent/TTS; warmed candidate, no human naturalness judgement',
                      'role': role, 'warm_model': warm['model'], 'rows': rows,
                      'candidate_seen': any(row['direction']['reason'] == 'local-semantic-concern' and row['direction']['speaker'] == 'react' for row in rows),
                      'reply_seen': saw_reply, 'completed': bool(saw_reply and rows[-1]['presence'] == 'idle' and not rows[-1]['active'])}
            Path('docs/plan/2026-12-04-trained-reaction-avatar-live.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            assert report['candidate_seen'] and report['completed'], 'See saved candidate/Avatar evidence'
            assert all(not row['microphone'] and row['physics'] == 0 for row in rows)
            print({key: value for key, value in report.items() if key != 'rows'})
        finally:
            await evaluate('(()=>{const v='+json.dumps(raw)+';if(v===null)localStorage.removeItem("yuiro-embodied-performance-v1");else localStorage.setItem("yuiro-embodied-performance-v1",v);window.dispatchEvent(new StorageEvent("storage",{key:"yuiro-embodied-performance-v1",newValue:v,storageArea:localStorage}))})()')
            await evaluate('''(async()=>{const r=await fetch('http://127.0.0.1:8200/api/avatar/reaction',{method:'DELETE',headers:{'x-yuiro-secret':await window.yuiro.getEngineSecret()}});if(!r.ok||(await r.json()).status!=='released')throw Error('candidate release failed')})()''')
            if opened:
                await evaluate(toggle)
            assert await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")') == raw
    await connect(next(page for page in pages() if 'index.html' in page['url']), run)


if __name__ == '__main__':
    asyncio.run(main())
