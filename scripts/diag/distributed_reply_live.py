import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  await c('Page.reload');await asyncio.sleep(4)
  await e('window.cueStage=document.querySelector("#app")._vnode.component.refs.petComponent')
  try:
   first=await e('cueStage.playReplyFeedback("happy",true)');assert first
   await asyncio.sleep(1)
   initial=await e('cueStage.getAvatarState()')
   await e('cueStage.playReplyFeedback("thinking",true)')
   during=await e('cueStage.getAvatarState()')
   assert initial['motion']==during['motion'] and initial['motionIndex']==during['motionIndex'],'expression cue interrupted body motion'
   for _ in range(80):
    if await e('!cueStage.getCompanionState().performanceBusy'):break
    await asyncio.sleep(.2)
   await asyncio.sleep(4.1)
   assert await e('cueStage.playReplyFeedback("happy",true)')
   await asyncio.sleep(.7)
   state=await e('({model:cueStage.getModelPath(),feedback:cueStage.getReplyFeedbackState(),companion:cueStage.getCompanionState()})')
   started=[d for d in state['companion']['decisions'] if d['reason']=='started']
   assert len(started)>=2,state
   Path('docs/plan/2026-12-02-distributed-reply-live.json').write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
   print('PASS: two real body performances in same reply; intermediate expression preserves active body motion')
  finally:await e('cueStage.cancelPerformance()')
 await connect(p,work)
asyncio.run(main())
