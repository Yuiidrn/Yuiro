"""双角色真实Core/动作/衰减/取消验证；无云端、无麦克风、无物理鼠标操作。"""
import asyncio,base64,hashlib,json,time
from pathlib import Path
from appearance_thumbnails_live import connect,pages
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/plan/companion-live'
INSTALL=r"""(()=>{
const a=[...document.querySelectorAll('*')].find(e=>e.__vueParentComponent?.setupState.sendText).__vueParentComponent.setupState;
window.__companionApp=a;window.__companionFrames=[];
window.__companionOriginal=Live2DCubismCore.Model.prototype.update;
const cache=new WeakMap();
Live2DCubismCore.Model.prototype.update=function(...args){
 const p=this.parameters;if(p&&__companionFrames.length<2400){
 let indices=cache.get(this);if(!indices){indices=['ParamEyeLOpen','ParamEyeROpen','ParamEyeBallX','ParamEyeBallY','ParamCheek','ParamAngleX','ParamAngleY','ParamMouthOpenY'].map(id=>[id,p.ids.indexOf(id)]);cache.set(this,indices)}
 const row={t:performance.now()};for(const [id,index]of indices)if(index>=0)row[id]=p.values[index];__companionFrames.push(row);
 }
 return Reflect.apply(__companionOriginal,this,args);
};return true})()"""

async def main():
 OUT.mkdir(parents=True,exist_ok=True)
 pet=next(p for p in pages() if p['title']=='Yuiro' and p['type']=='page')
 dev=next((p for p in pages() if 'dev.html' in p['url']),None)
 if dev is None:
  async def open_dev(c,e): return await e("window.yuiro.openDev('settings');true")
  await connect(pet,open_dev)
  for _ in range(40):
   await asyncio.sleep(.2)
   dev=next((p for p in pages() if 'dev.html' in p['url']),None)
   if dev:break
  if dev is None:raise RuntimeError('debug window not available')
 def fingerprints():
  return {p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'engine/characters').glob('*.toml')}
 before=fingerprints();report={'scope':'actual non-preview models and SDK callbacks, injected local reply/presence events; no LLM/TTS/audio/mic/native pointer; not human naturalness judgement','roles':[]}
 async def active(c,e):return await e("localStorage.getItem('yuiro-active-character')")
 original=await connect(pet,active)
 async def select(role):
  async def act(c,e):
   for _ in range(80):
    if await e("!!document.querySelector('.character-picker select')"):break
    await asyncio.sleep(.2)
   return await e("(()=>{const s=document.querySelector('.character-picker select');if(!s)throw Error('missing role selector');s.value="+json.dumps(role)+";s.dispatchEvent(new Event('change',{bubbles:true}));return true})()")
  await connect(dev,act)
  async def ready(c,e):
   for _ in range(160):
    value=await e("(()=>{const a=[...document.querySelectorAll('*')].find(e=>e.__vueParentComponent?.setupState.sendText)?.__vueParentComponent.setupState;return !!(a?.controlReady&&a.modelReady&&a.petComponent?.getCompanionState?.().ready&&a.petComponent?.getModelPath?.().toLowerCase().includes("+json.dumps(role)+")&&localStorage.getItem('yuiro-active-character')==="+json.dumps(role)+")})()")
    if value:return
    await asyncio.sleep(.15)
   raise RuntimeError('role readiness timeout')
  await connect(pet,ready)
 try:
  for role in ['hiyori','hotaru']:
   await select(role)
   async def trial(c,e):
    await c('Page.bringToFront')
    await e(INSTALL)
    row={'role':role,'rounds':[]}
    try:
     row['initial']=await e("({recording:__companionApp.isRecording,presence:__companionApp.presence,capabilities:__companionApp.petComponent.inspectCompanionCapabilities()})")
     assert not row['initial']['recording']
     for repeat in range(2):
      admission=await e("(()=>{__companionApp.petComponent.cancelPerformance();__companionFrames.length=0;const start=performance.now();const accepted=__companionApp.petComponent.playReplyFeedback('happy',true);return {accepted,admission_ms:performance.now()-start}})()")
      await asyncio.sleep(.8)
      started=await e('__companionApp.petComponent.getCompanionState()')
      face=await e('__companionApp.petComponent.capturePreview(true)')
      (OUT/f'{role}-happy-{repeat+1}.png').write_bytes(base64.b64decode(face.split(',')[1]))
      await e("__companionApp.petComponent.finishReplyFeedback(false);__companionApp.presenceEvent('tts:playback_end')")
      deadline=time.monotonic()+6
      while time.monotonic()<deadline:
       state=await e('__companionApp.petComponent.getCompanionState()')
       if state['afterglow']:break
       await asyncio.sleep(.1)
      assert state['afterglow'], {'role':role,'state':state}
      weights=[state['weight']]
      await asyncio.sleep(.8)
      middle=await e('__companionApp.petComponent.getCompanionState()');weights.append(middle['weight'])
      face=await e('__companionApp.petComponent.capturePreview(true)')
      (OUT/f'{role}-afterglow-{repeat+1}.png').write_bytes(base64.b64decode(face.split(',')[1]))
      await asyncio.sleep(4.5)
      ended=await e('__companionApp.petComponent.getCompanionState()');weights.append(ended['weight'])
      assert weights[0]>weights[1]>weights[2] and weights[2]==0
      frames=await e('window.__companionFrames')
      await e('window.__companionFrames.length=0');await asyncio.sleep(.6)
      post=await e('window.__companionFrames')
      cheek=max([v.get('ParamCheek',0) for v in post] or [0])
      if role=='hiyori':assert cheek<.02, {'old_expression_revival':cheek}
      ranges={key:[min(v[key] for v in frames if key in v),max(v[key] for v in frames if key in v)] for key in frames[0] if key!='t'}
      row['rounds'].append({'repeat':repeat+1,'admission':admission,'started':started,'weights':weights,'ended':ended,'draw_frames':len(frames),'parameter_ranges':ranges,'post_end_cheek_max':cheek})
     await e("__companionApp.petComponent.cancelPerformance();__companionApp.petComponent.playReplyFeedback('happy',true);__companionApp.petComponent.finishReplyFeedback(true)")
     cancelled=await e('__companionApp.petComponent.getCompanionState()')
     assert not cancelled['afterglow'] and not cancelled['replyMotionOwned']
     row['cancelled']=cancelled
     # 高优先级表演拒绝低优先级回复，不允许延迟排队复活。
     motion=('Idle',0) if role=='hiyori' else ('Motion',4)
     result=await e("(()=>{const p=__companionApp.petComponent;p.applyAvatarIntent({motion:"+json.dumps(motion[0])+",motion_index:"+str(motion[1])+",duration_ms:3000,priority:4});const accepted=p.playReplyFeedback('happy',true);const state=p.getCompanionState();p.cancelPerformance();return {accepted,state}})()")
     assert not result['accepted'];row['priority']=result
     return row
    finally:
     await e("__companionApp.petComponent.cancelPerformance();__companionApp.presenceEvent('avatar:reset');Live2DCubismCore.Model.prototype.update=__companionOriginal;delete window.__companionOriginal;delete window.__companionFrames;delete window.__companionApp;void 0")
   report['roles'].append(await connect(pet,trial))
   (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
   print(role,'passed',flush=True)
 finally:
  await select(original)
  report['role_cards_unchanged']=before==fingerprints()
  report['restored_role']=original
  (OUT/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
  assert report['role_cards_unchanged']
if __name__=='__main__':asyncio.run(main())
