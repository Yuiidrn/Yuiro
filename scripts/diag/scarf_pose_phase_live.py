import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  await c('Page.reload');await asyncio.sleep(4)
  await e('window.scarfStage=document.querySelector("#app")._vnode.component.refs.petComponent')
  samples=[]
  try:
   for index in [22,40,61]:
    await e('scarfStage.applyAvatarIntent({motion:"Motion",motion_index:'+str(index)+',priority:4,duration_ms:3000})')
    await asyncio.sleep(.8)
    await e('scarfStage.cancelPerformance()')
    for _ in range(10):
     await asyncio.sleep(.2);samples.append(await e('scarfStage.getPhysicsPoseState()'))
   final=await e('scarfStage.getPhysicsPoseState()')
   assert final['frames']>100 and final['mismatches']==0,final
   assert final['secondary'] and all(isinstance(v,(int,float)) and abs(v)<1000 for v in final['secondary'].values()),final
   Path('docs/plan/2026-12-03-scarf-pose-phase.json').write_text(json.dumps({'final':final,'samples':samples,'limit':'参数时序一致性实测，不能替代布料视觉自然度验收'},ensure_ascii=False,indent=2),encoding='utf-8')
   print('PASS',final['frames'],'frames; no post-physics head/body overwrite; scarf/sleeve outputs finite')
  finally:await e('scarfStage.cancelPerformance()')
 await connect(p,work)
asyncio.run(main())
