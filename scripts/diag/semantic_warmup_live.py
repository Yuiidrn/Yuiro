"""真实App偏好开关→无文本预热→就绪→释放；不发起聊天或采音。"""
import asyncio
import json
import time
from pathlib import Path

from appearance_thumbnails_live import connect, pages


async def main():
    async def run(call, evaluate):
        await call('Page.reload')
        await asyncio.sleep(4)
        raw = await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")')
        role = await evaluate('localStorage.getItem("yuiro-active-character")')
        assert not await evaluate('document.querySelector("#app")._vnode.component.refs.petComponent.getEmbodimentState().settings.semantic')
        await evaluate('''window.warmupRequests=[];window.warmupOriginalFetch=window.fetch;window.fetch=function(url,options){if(String(url).endsWith('/api/avatar/reaction')){let body;try{body=JSON.parse(options?.body||'null')}catch{}window.warmupRequests.push({method:options?.method||'GET',warm_only:body?.warm_only===true,has_text:typeof body?.text==='string',at:performance.now()})}return window.warmupOriginalFetch.apply(this,arguments)};void 0''')
        async def toggle(enabled):
            prefs = json.loads(raw or '{}')
            prefs[role] = {**prefs.get(role, {}), 'semantic': enabled}
            value = json.dumps(prefs)
            await evaluate('localStorage.setItem("yuiro-embodied-performance-v1",'+json.dumps(value)+');window.dispatchEvent(new StorageEvent("storage",{key:"yuiro-embodied-performance-v1",newValue:'+json.dumps(value)+',storageArea:localStorage}))')
        async def wait_status(wanted):
            for _ in range(100):
                state = await evaluate('JSON.parse(localStorage.getItem("yuiro-avatar-semantic-model")||"{}")')
                if state.get('role') == role and state.get('status') == wanted:
                    return state
                await asyncio.sleep(.15)
            raise AssertionError('warmup state timeout: '+str(state))
        started = time.monotonic()
        try:
            await evaluate('''(async()=>{const r=await fetch('http://127.0.0.1:8200/api/avatar/reaction',{method:'DELETE',headers:{'x-yuiro-secret':await window.yuiro.getEngineSecret()}});if(!r.ok)throw Error('cold cache reset failed')})()''')
            await toggle(True)
            ready = await wait_status('ready')
            ready_ms = round((time.monotonic() - started) * 1000, 2)
            await toggle(False)
            off = await wait_status('off')
            # 冷加载开始后关闭；不得迟到发布ready。
            await toggle(True)
            await asyncio.sleep(.2)
            await toggle(False)
            await wait_status('off')
            await asyncio.sleep(1)
            assert (await wait_status('off'))['status'] == 'off'
            requests = await evaluate('warmupRequests')
            posts = [item for item in requests if item['method'] == 'POST']
            assert posts and all(item['warm_only'] and not item['has_text'] for item in posts)
            assert sum(item['method'] == 'DELETE' for item in requests) >= 2
            report = {'scope': 'actual App toggle + real local process prewarm/release, no chat/audio/classification text',
                      'role': role, 'ready_ms': ready_ms, 'ready': ready, 'off': off, 'requests': requests,
                      'late_ready_after_disable': False}
            Path('docs/plan/2026-12-04-semantic-warmup-live.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print({'role': role, 'ready_ms': ready_ms, 'warm_posts_without_text': len(posts), 'disabled_clean': True})
        finally:
            await toggle(False)
            await wait_status('off')
            await evaluate('window.fetch=window.warmupOriginalFetch;void 0')
            await evaluate('(()=>{const v='+json.dumps(raw)+';if(v===null)localStorage.removeItem("yuiro-embodied-performance-v1");else localStorage.setItem("yuiro-embodied-performance-v1",v);window.dispatchEvent(new StorageEvent("storage",{key:"yuiro-embodied-performance-v1",newValue:v,storageArea:localStorage}))})()')
            assert await evaluate('localStorage.getItem("yuiro-embodied-performance-v1")') == raw
    await connect(next(page for page in pages() if 'index.html' in page['url']), run)


if __name__ == '__main__':
    asyncio.run(main())
