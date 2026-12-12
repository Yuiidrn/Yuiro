"""双角色短时阶段计时：只看原同步方法耗时，结束还原探针与偏好。"""
import asyncio
import json
from pathlib import Path

from appearance_thumbnails_live import connect, pages
from avatar_dual_natural_acceptance_live import select_role


async def main():
    async def original_state(call, evaluate):
        await evaluate('window.yuiro.openDev("settings")')
        return await evaluate('localStorage.getItem("yuiro-active-character")')
    original = await connect(next(p for p in pages() if 'index.html' in p['url']), original_state)
    await asyncio.sleep(2)
    rows = []
    try:
        for role in ['hiyori', 'hotaru']:
            await select_role(role)
            async def run(call, evaluate):
                await call('Page.bringToFront')
                await evaluate('window.phaseStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
                assert await evaluate('phaseStage.$props.presence==="idle"&&!document.querySelector(".mic-btn.recording")')
                key = 'yuiro-avatar-reply-motions-enabled'+(':hotaru' if role == 'hotaru' else '')
                saved = await evaluate('localStorage.getItem('+json.dumps(key)+')')
                async def storage(value):
                    await evaluate('(()=>{const k='+json.dumps(key)+',v='+json.dumps(value)+';if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);window.dispatchEvent(new StorageEvent("storage",{key:k,newValue:v,storageArea:localStorage}))})()')
                try:
                    await storage('false')
                    idle = await evaluate('phaseStage.measureFrameBudget(3000)')
                    assert await evaluate('phaseStage.playReplyFeedback("happy",true)')
                    reply = await evaluate('phaseStage.measureFrameBudget(3000)')
                    for value in [idle, reply]:
                        assert not value['aborted'] and value['modelFrames'] > 30
                        assert value['phases']['core-evaluation']['samples'] > 30
                    assert await evaluate('phaseStage.getPhysicsPoseState().mismatches') == 0
                    return {'role': role, 'idle': idle, 'controlled_reply': reply}
                finally:
                    await evaluate('phaseStage.cancelPerformance()')
                    await storage(saved)
                    assert await evaluate('localStorage.getItem('+json.dumps(key)+')') == saved
            row = await connect(next(p for p in pages() if 'index.html' in p['url']), run)
            rows.append(row)
            print(role, {key: round(row['controlled_reply']['phases'][key]['meanMs'], 3) for key in row['controlled_reply']['phases']}, flush=True)
    finally:
        await select_role(original)
    assert len(rows) == 2
    Path('docs/plan/2026-12-04-renderer-phase-live.json').write_text(json.dumps({'scope': 'actual controlled role canvases; short reversible synchronous probes; inclusive phases not additive; no audio/pixel readback', 'roles': rows, 'restored_role': original}, ensure_ascii=False, indent=2), encoding='utf-8')
    print('PASS: live per-phase measurements; wrappers and role preference restored')


if __name__ == '__main__':
    asyncio.run(main())
