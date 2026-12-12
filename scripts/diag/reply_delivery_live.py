"""真实Electron画布的受控表演回归，不冒充真实Agent/TTS或人工自然度验收。"""
import asyncio
import json
import time
from pathlib import Path
from appearance_thumbnails_live import connect, pages

async def main():
    pet = next(p for p in pages() if 'index.html' in p['url'])
    async def work(call, ev):
        state = await ev('({presence:document.querySelector("#app")._vnode.component.refs.petComponent.$props.presence,recording:!!document.querySelector(".recording,.composer-voice")})')
        assert state['presence']=='idle' and not state['recording'], 'Do not interrupt a user conversation'
        await call('Page.reload'); await asyncio.sleep(4)
        await ev('window.deliveryStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
        role = await ev('localStorage.getItem("yuiro-active-character")')
        key = 'yuiro-avatar-reply-motions-enabled'+(':hotaru' if role=='hotaru' else '')
        pref = await ev('localStorage.getItem('+json.dumps(key)+')')
        rows=[]
        try:
            # 热更新关闭完整素材，仅量连续轨道；恢复后另验完整素材所有权与后续意图。
            await ev('localStorage.setItem('+json.dumps(key)+',"false");window.dispatchEvent(new StorageEvent("storage",{key:'+json.dumps(key)+',newValue:"false",storageArea:localStorage}))')
            await asyncio.sleep(.3)
            assert await ev('deliveryStage.playReplyFeedback("happy",true)')
            start=time.monotonic()
            while time.monotonic()-start<9:
                rows.append(await ev('({reply:deliveryStage.getReplyFeedbackState(),physics:deliveryStage.getPhysicsPoseState()})'))
                await asyncio.sleep(.1)
            late=[r['reply']['pose'] for r in rows[30:]]
            ranges={k:max(p[k] for p in late)-min(p[k] for p in late) for k in late[0]}
            assert ranges['ParamAngleX']>.5 and ranges['ParamBodyAngleX']>.2,ranges
            assert rows[-1]['physics']['mismatches']==0
            await ev('deliveryStage.finishReplyFeedback(true)')
            assert not await ev('deliveryStage.getReplyFeedbackState().active')
            await ev('localStorage.setItem('+json.dumps(key)+',"true");window.dispatchEvent(new StorageEvent("storage",{key:'+json.dumps(key)+',newValue:"true",storageArea:localStorage}))')
            await asyncio.sleep(.3)
            assert await ev('deliveryStage.playReplyFeedback("happy",true)')
            await asyncio.sleep(.7)
            first=await ev('deliveryStage.getAvatarState()')
            assert first['motion'], first
            await ev('deliveryStage.playReplyFeedback("thinking",true)')
            during=await ev('deliveryStage.getAvatarState()')
            assert (first['motion'],first['motionIndex'])==(during['motion'],during['motionIndex'])
            assert await ev('deliveryStage.getReplyFeedbackState().queuedMotion')=='thinking'
            for _ in range(130):
                companion=await ev('deliveryStage.getCompanionState()')
                starts=[x for x in companion['decisions'] if x['reason']=='started']
                if len(starts)>=2:break
                await asyncio.sleep(.1)
            assert len(starts)>=2, companion
            # 高优先级动作拥有身体，低优先级反馈不得抢占。
            await ev('deliveryStage.applyAvatarIntent({motion:'+json.dumps(first['motion'])+',motion_index:'+str(first['motionIndex'])+',priority:4,duration_ms:3000})')
            await asyncio.sleep(.2)
            assert not await ev('deliveryStage.playReplyFeedback("sad",true)')
            assert await ev('deliveryStage.getReplyFeedbackState().queuedMotion') is None
            await ev('deliveryStage.finishReplyFeedback(true)')
            assert not await ev('deliveryStage.getReplyFeedbackState().active')
            report={'role':role,'scope':'actual renderer controlled performance, no Agent/TTS/microphone',
                    'late_pose_range':ranges,'motion_before_later_cue':first,'motion_during_later_cue':during,
                    'sdk_started':starts,'cancel_cleared':True,'priority_protected':True,'physics':rows[-1]['physics']}
            Path('docs/plan/2026-12-03-reply-delivery-live.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            print('PASS: long reply moves; complete clip preserved; latest cue plays after clip; priority/cancel/physics clean')
        finally:
            await ev('deliveryStage.cancelPerformance()')
            restore='localStorage.removeItem('+json.dumps(key)+')' if pref is None else 'localStorage.setItem('+json.dumps(key)+','+json.dumps(pref)+')'
            await ev(restore)
            await call('Page.reload');await asyncio.sleep(3)
    await connect(pet,work)

if __name__=='__main__':asyncio.run(main())
