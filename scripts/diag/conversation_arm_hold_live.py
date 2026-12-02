import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  await c('Page.reload');await asyncio.sleep(5)
  await e('''window.poseStage=document.querySelector('#app')._vnode.component.refs.petComponent;window.armSamples=[];window.armSampling=true;function armSample(){if(!armSampling)return;armSamples.push({at:performance.now(),pose:poseStage.getLimbPose()});requestAnimationFrame(armSample)}armSample()''')
  try:
   assert await e('poseStage.playReplyFeedback("happy",true)')
   await asyncio.sleep(3)
   await e('poseStage.playReplyFeedback("thinking",true)');await asyncio.sleep(5)
   await e('poseStage.playReplyFeedback("surprised",true)');await asyncio.sleep(4)
   await e('poseStage.playReplyFeedback("happy",true)');await asyncio.sleep(4)
   await e('armSampling=false')
   samples=await e('armSamples')
   metrics={}
   for key in samples[0]['pose']:
    values=[r['pose'].get(key,0) for r in samples]
    metrics[key]={'min':min(values),'max':max(values),'jump':max(abs(a-b) for a,b in zip(values,values[1:]))}
   arms={k:v for k,v in metrics.items() if not k.startswith('ParamBody')}
   assert arms and len(samples)>100
   assert max(v['jump'] for v in arms.values())<.2,arms
   report={'model':await e('poseStage.getModelPath()'),'frames':len(samples),'armMetrics':arms,'state':await e('poseStage.getCompanionState()'),'limitations':['受控无音频表演，不代替主观自然度验收','显式完整动作保持独立手臂所有权']}
   Path('docs/plan/2026-12-02-conversation-arm-hold.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
   print('PASS',len(samples),'frames; maximum arm jump',max(v['jump'] for v in arms.values()))
  finally:await e('armSampling=false;poseStage.cancelPerformance()')
 await connect(p,work)
asyncio.run(main())
