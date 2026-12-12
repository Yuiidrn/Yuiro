"""正式画布受控验证：语境配方、注视/头部/情绪层、租约、取消与物理一致性。"""
import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages

async def main():
 page=next(p for p in pages() if 'index.html' in p['url'])
 async def run(c,e):
  await c('Page.reload');await asyncio.sleep(4)
  await e('window.embodiedStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
  owner=await e('document.querySelector("#app")._vnode.component.refs.songHost.$props.owner')
  role=owner['characterId'];revision=owner['characterRevision']
  assert role=='hotaru','This real-material scenario uses Hotaru Motion#22'
  key='yuiro-avatar-reply-motions-enabled'+(':hotaru' if role=='hotaru' else '')
  keys=['yuiro-embodied-performance-v1',key]
  saved={k:await e('localStorage.getItem('+json.dumps(k)+')') for k in keys}
  async def store(k,v):
   await e('localStorage.setItem('+json.dumps(k)+','+json.dumps(v)+');window.dispatchEvent(new StorageEvent("storage",{key:'+json.dumps(k)+',newValue:'+json.dumps(v)+',storageArea:localStorage}))')
  async def layer(**patch):
   prefs=json.loads(saved[keys[0]] or '{}');prefs[role]={**prefs.get(role,{}),**patch}
   await store(keys[0],json.dumps(prefs));await asyncio.sleep(.15)
  result={'scope':'actual renderer controlled signals; not camera/Agent/TTS test','role':role}
  try:
   await store(key,'false');await asyncio.sleep(.15)
   assert await e('embodiedStage.reactToUser("今天我考试失利了，心里很难过")')
   await asyncio.sleep(.6)
   state=await e('embodiedStage.getEmbodimentState()')
   assert state['direction']['speaker']=='react' and state['direction']['reason']=='concern-for-user'
   result['listening_direction']=state['direction']
   assert await e('embodiedStage.playReplyFeedback("shy",true)')
   await asyncio.sleep(1)
   state=await e('embodiedStage.getEmbodimentState()')
   assert state['direction']['speaker']=='say' and state['direction']['attention']=='averted'
   result['reply_direction']=state['direction']
   await layer(headAmount=0,gaze=False)
   await asyncio.sleep(2)
   zero=await e('embodiedStage.getReplyFeedbackState().pose')
   assert zero and max(abs(v) for v in zero.values())<.3,zero
   result['zero_head_amplitude_settled']=zero
   await layer(headAmount=1,gaze=True)
   await layer(head=False,gaze=False,emotion=False)
   disabled=await e('embodiedStage.getEmbodimentState().settings')
   assert not disabled['head'] and not disabled['gaze'] and not disabled['emotion']
   result['layer_hot_update']=True
   await layer(head=True,gaze=True,emotion=True)
   await e('embodiedStage.cancelPerformance()')
   frame={'type':'vision:attention','character_id':role,'character_revision':revision,'observation_id':'controlled-live-proof','sequence':1,'state':'sample','x':.7,'y':-.3,'confidence':.95}
   js='(()=>{const f='+json.dumps(frame)+';f.sent_ms=Date.now();f.valid_until_ms=f.sent_ms+1500;return embodiedStage.receiveCameraAttention(f,'+json.dumps(role)+','+str(revision)+')})()'
   assert await e(js)
   await asyncio.sleep(.5)
   state=await e('embodiedStage.getEmbodimentState()')
   assert state['attention']=='camera',state
   result['camera_target_accepted']=True
   await asyncio.sleep(1.4)
   assert not await e('embodiedStage.getEmbodimentState().camera')
   result['camera_ttl_expired']=True
   assert await e(js.replace('"sequence": 1','"sequence": 2'))
   await e('embodiedStage.applyAvatarIntent({motion:"Motion",motion_index:22,priority:4,duration_ms:3000})')
   await asyncio.sleep(.3)
   assert await e('embodiedStage.getEmbodimentState().attention')!='camera'
   assert not await e('embodiedStage.reactToUser("今天我很难过")')
   result['material_priority']=True
   await e('embodiedStage.cancelPerformance();embodiedStage.clearCameraAttention()')
   await asyncio.sleep(.3)
   result['physics']=await e('embodiedStage.getPhysicsPoseState()')
   assert result['physics']['mismatches']==0
   assert not await e('embodiedStage.getReplyFeedbackState().active')
   result['cancel_clean']=True
   Path('docs/plan/2026-12-04-embodied-renderer-live.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
   print('PASS: listening/speaking profiles; three live layers; camera TTL; material priority; cancellation; physics')
  finally:
   await e('embodiedStage.cancelPerformance();embodiedStage.clearCameraAttention()')
   for k,v in saved.items():
    await e('localStorage.removeItem('+json.dumps(k)+')' if v is None else 'localStorage.setItem('+json.dumps(k)+','+json.dumps(v)+')')
   await c('Page.reload');await asyncio.sleep(3)
 await connect(page,run)

if __name__=='__main__':asyncio.run(main())
