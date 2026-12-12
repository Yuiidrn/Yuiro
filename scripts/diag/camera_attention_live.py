"""真实摄像头UI/本地本人观察验收；只保存状态，不保存相机图像/模板。"""
import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages

async def main():
 dev=next(p for p in pages() if 'dev.html' in p['url'])
 pet=next(p for p in pages() if 'index.html' in p['url'])
 async def run(dc,de):
  await dc('Page.reload');await asyncio.sleep(2)
  await dc('Page.bringToFront')
  await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="视觉").click()')
  await asyncio.sleep(.5)
  assert not await de('!!document.querySelector(".vision-preview video")'),'Do not replace an existing user capture'
  result={'scope':'real camera UI, no recorded images; verified attention only if enrolled owner is actually seen','observations':[]}
  try:
   assert await de('(()=>{const b=[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="开启摄像头");return !!b&&!b.disabled})()'),'Vision owner/config not ready'
   await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="开启摄像头").click()')
   for _ in range(60):
    ready=await de('!!document.querySelector(".vision-preview video")?.videoWidth')
    if ready:break
    await asyncio.sleep(.15)
   result['camera_frames_ready']=ready
   if ready:
    await asyncio.sleep(1)
    available=await de('(()=>{const b=[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="开始本人观察");return !!b&&!b.disabled})()')
    result['enrolled_observe_available']=available
    if available:
     await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="开始本人观察").click()')
     async def observe(pc,pe):
      for _ in range(45):
       state=await pe('(()=>{const p=document.querySelector("#app")._vnode.component.refs.petComponent;const s=p.getEmbodimentState();return {camera:s.camera,attention:s.attention,physics:p.getPhysicsPoseState().mismatches}})()')
       result['observations'].append(state)
       await asyncio.sleep(.2)
     await connect(pet,observe)
   result['verified_target_seen']=any(s['camera'] for s in result['observations'])
   result['camera_source_seen']=any(s['attention']=='camera' for s in result['observations'])
   result['panel_status']=await de('[...document.querySelectorAll(".vision-panel p[role=status]")].map(p=>p.textContent.trim()).slice(-6)')
  finally:
   await de('[...document.querySelectorAll("button")].find(b=>b.textContent.trim()==="停止并清除")?.click()')
   await asyncio.sleep(.8)
   async def cleaned(pc,pe):
    return await pe('({target:document.querySelector("#app")._vnode.component.refs.petComponent.getEmbodimentState().camera,presence:document.querySelector("#app")._vnode.component.refs.petComponent.$props.presence})')
   result['after_stop']=await connect(pet,cleaned)
   assert not result['after_stop']['target'],'camera stop must revoke target'
   result['video_removed']=not await de('!!document.querySelector(".vision-preview video")')
   Path('docs/plan/2026-12-04-camera-attention-live.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
   print({k:v for k,v in result.items() if k not in ['observations','panel_status']})
 await connect(dev,run)

if __name__=='__main__':asyncio.run(main())
