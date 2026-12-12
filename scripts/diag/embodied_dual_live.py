"""正式Hiyori/Hotaru切换的表演与独立设置回归；不修改角色卡/点击池/鼠标。"""
import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages
from avatar_dual_natural_acceptance_live import select_role

async def main():
 pet=next(p for p in pages() if 'index.html' in p['url'])
 async def open_settings(c,e):await e('window.yuiro.openDev("settings")')
 await connect(pet,open_settings);await asyncio.sleep(2)
 async def get(c,e):return await e('localStorage.getItem("yuiro-active-character")')
 original=await connect(pet,get)
 async def saved(c,e):return await e('localStorage.getItem("yuiro-embodied-performance-v1")')
 preferences=await connect(pet,saved);rows=[]
 try:
  for role in ['hiyori','hotaru']:
   await select_role(role)
   async def verify(c,e):
    await e('window.dualStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
    assert await e('dualStage.getCompanionState().ready')
    initial=await e('dualStage.getEmbodimentState()')
    assert initial['direction']['emotion']=='','prior role direction must not survive model replacement'
    assert await e('dualStage.reactToUser("今日はつらくて落ち込んでいる。")')
    await asyncio.sleep(.5)
    concern=await e('dualStage.getEmbodimentState().direction')
    assert concern['reason']=='concern-for-user'
    assert await e('dualStage.playReplyFeedback("happy",true)')
    await asyncio.sleep(2)
    state=await e('({embodied:dualStage.getEmbodimentState(),physics:dualStage.getPhysicsPoseState(),model:dualStage.getModelPath()})')
    assert state['embodied']['direction']['emotion']=='happy'
    assert state['physics']['mismatches']==0
    await e('dualStage.cancelPerformance()')
    key='yuiro-avatar-reply-motions-enabled'+(':hotaru' if role=='hotaru' else '')
    raw=await e('localStorage.getItem('+json.dumps(key)+')')
    sequence=[]
    async def motion_pref(value):
     await e('(()=>{const k='+json.dumps(key)+',v='+json.dumps(value)+';if(v===null)localStorage.removeItem(k);else localStorage.setItem(k,v);window.dispatchEvent(new StorageEvent("storage",{key:k,newValue:v,storageArea:localStorage}))})()')
    try:
     # 隔离程序头身轨道；不改角色卡、素材映射或正式点击池。
     await motion_pref('false');await asyncio.sleep(.2)
     for emotion in ['happy','surprised','shy','thinking','sad','angry']:
      await e('dualStage.cancelPerformance()');await asyncio.sleep(.15)
      assert await e('dualStage.playReplyFeedback('+json.dumps(emotion)+',true)')
      samples=[]
      for _ in range(9):
       await asyncio.sleep(.16)
       samples.append(await e('({pose:dualStage.getReplyFeedbackState().pose,expression:dualStage.getAvatarState().expression,physics:dualStage.getPhysicsPoseState().mismatches})'))
      assert all(s['pose'] and s['physics']==0 for s in samples)
      assert len({round(s['pose']['ParamAngleY'],2) for s in samples})>2,'head track must move after emotion cue'
      sequence.append({'emotion':emotion,'samples':samples})
    finally:
     await e('dualStage.cancelPerformance()');await motion_pref(raw)
     assert await e('localStorage.getItem('+json.dumps(key)+')')==raw
    return {'role':role,'concern':concern,'model':state['model'],'physics':state['physics'],
      'reply_direction':state['embodied']['direction'],'settings':state['embodied']['settings'],'controlled_emotion_sequence':sequence}
   rows.append(await connect(next(p for p in pages() if 'index.html' in p['url']),verify))
 finally:
  await select_role(original)
  async def cleanup(c,e):
   assert await e('localStorage.getItem("yuiro-embodied-performance-v1")')==preferences
   await e('document.querySelector("#app")._vnode.component.refs.petComponent.cancelPerformance()')
  await connect(next(p for p in pages() if 'index.html' in p['url']),cleanup)
 Path('docs/plan/2026-12-04-embodied-dual-live.json').write_text(json.dumps({'scope':'real formal character switching + controlled appearance, no Agent/TTS/microphone','rows':rows,'restored_role':original,'preferences_unchanged':True},ensure_ascii=False,indent=2),encoding='utf-8')
 print('PASS: Hiyori and Hotaru contextual reaction/reply; no old role direction; preference integrity; physics phase')

if __name__=='__main__':asyncio.run(main())
