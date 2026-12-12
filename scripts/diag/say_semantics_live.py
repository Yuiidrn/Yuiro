"""受控确认句帧→生产App→真实本地say推理→真实Avatar，不冒充Agent自然生成。"""
import asyncio
import json
import time
from pathlib import Path

from appearance_thumbnails_live import connect, pages


async def main():
    async def run(call, evaluate):
        raw = await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")')
        role = await evaluate('localStorage.getItem("yuiro-active-character")')
        assert await evaluate('document.querySelector("#app")._vnode.component.refs.petComponent.$props.presence==="idle"&&!document.querySelector(".mic-btn.recording")')
        await call('Page.enable')
        hook = await call('Page.addScriptToEvaluateOnNewDocument', {'source': '''window.sayHookInstalled=true;window.WebSocket=new Proxy(window.WebSocket,{construct(t,a){const s=Reflect.construct(t,a);if(String(a[0]).includes('/ws/control'))window.sayControl=s;return s}})'''})
        results = []
        try:
            await call('Page.reload')
            await asyncio.sleep(4)
            assert await evaluate('!!window.sayHookInstalled&&!!window.sayControl'), 'CDP controlled-frame hook was not installed'
            await evaluate('window.sayStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
            prefs = json.loads(raw or '{}')
            prefs[role] = {**prefs.get(role, {}), 'semantic': True}
            value = json.dumps(prefs)
            await evaluate('localStorage.setItem("yuiro-embodied-performance-v1",'+json.dumps(value)+');window.dispatchEvent(new StorageEvent("storage",{key:"yuiro-embodied-performance-v1",newValue:'+json.dumps(value)+',storageArea:localStorage}))')
            warm = await evaluate('''(async()=>{const h={'x-yuiro-secret':await window.yuiro.getEngineSecret(),'Content-Type':'application/json'};const o=await(await fetch('http://127.0.0.1:8200/api/vision/status',{headers:h})).json();for(let i=0;i<60;i++){const r=await fetch('http://127.0.0.1:8200/api/avatar/reaction',{method:'POST',headers:h,body:JSON.stringify({text:'咦，这结果完全出乎我的预料！',kind:'say',character_id:o.character_id,character_revision:o.revision})});if(!r.ok)throw Error('HTTP '+r.status);const v=await r.json();if(v.status==='selected')return v;await new Promise(ok=>setTimeout(ok,150))}throw Error('warm timeout')})()''')
            assert warm['emotion'] == 'surprised'
            owner = await evaluate('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner')
            async def frame(kind, text=''):
                data = {'type': kind, 'session_id': owner['sessionId'], 'generation': owner['generation'],
                        'character_id': role, 'text': text}
                await evaluate('sayControl.dispatchEvent(new MessageEvent("message",{data:'+json.dumps(json.dumps(data, ensure_ascii=False))+'}))')
            for expected, text in [('surprised', '咦，这结果完全出乎我的预料！'),
                                   ('shy', '能一直陪在你身边，对我来说很特别。')]:
                await frame('chat:reset')
                before = await evaluate('sayStage.getReplyFeedbackState().accepted')
                started = time.monotonic()
                await frame('chat:sentence', text)
                samples = []
                for _ in range(35):
                    row = await evaluate('({reply:sayStage.getReplyFeedbackState(),direction:sayStage.getEmbodimentState().direction,physics:sayStage.getPhysicsPoseState().mismatches})')
                    samples.append(row)
                    if row['reply']['slot'] == expected and row['reply']['accepted'] >= before + 2:
                        break
                    await asyncio.sleep(.04)
                assert samples[-1]['reply']['slot'] == expected, samples[-1]
                assert samples[-1]['reply']['accepted'] >= before + 2, 'must observe default presentation then asynchronous say result'
                assert samples[-1]['direction']['reason'] == 'local-semantic-delivery'
                assert all(row['physics'] == 0 for row in samples)
                results.append({'expected': expected, 'elapsed_ms': round((time.monotonic() - started) * 1000, 2), 'samples': samples})
            await frame('chat:reset')
            Path('docs/plan/2026-12-04-say-semantics-live.json').write_text(json.dumps({'scope': 'controlled confirmed sentence frame -> actual production App/HTTP say model/Avatar, not Agent-generated reply or human naturalness judgement', 'role': role, 'results': results}, ensure_ascii=False, indent=2), encoding='utf-8')
            print('PASS: controlled confirmed sentences -> real say inference -> production App -> actual Avatar; initial presentation does not wait')
        finally:
            await evaluate('(()=>{const v='+json.dumps(raw)+';if(v===null)localStorage.removeItem("yuiro-embodied-performance-v1");else localStorage.setItem("yuiro-embodied-performance-v1",v)})()')
            await evaluate('''(async()=>{const r=await fetch('http://127.0.0.1:8200/api/avatar/reaction',{method:'DELETE',headers:{'x-yuiro-secret':await window.yuiro.getEngineSecret()}});if(!r.ok)throw Error('release failed')})()''')
            await call('Page.removeScriptToEvaluateOnNewDocument', {'identifier': hook['identifier']})
            await call('Page.reload')
            await asyncio.sleep(3)
            assert await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")') == raw
    await connect(next(page for page in pages() if 'index.html' in page['url']), run)


if __name__ == '__main__':
    asyncio.run(main())
