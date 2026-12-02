import asyncio,json,time
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  await c('Page.reload');await asyncio.sleep(4)
  await e('''window.realCueTrace=[];window.realStage=document.querySelector('#app')._vnode.component.refs.petComponent;window.oldCueLog=console.log;console.log=(...args)=>{if(/^\\[(reply-cue|avatar-decision|avatar-reply)\\]/.test(String(args[0])))realCueTrace.push({time:performance.now(),args});oldCueLog(...args)}''')
  await e('window.yuiro.relayChat("讲一个较长、有转折的小故事，先犹豫，再遇到没想到的意外，最后开心地收尾。")')
  samples=[]
  for index in range(110):
   await asyncio.sleep(1)
   state=await e('({trace:realCueTrace,feedback:realStage.getReplyFeedbackState(),companion:realStage.getCompanionState(),avatar:realStage.getAvatarState(),presence:realStage.$props.presence})')
   samples.append({**state,'elapsed':index+1})
   anchors=[x for x in state['trace'] if x['args'][0].startswith('[reply-cue]')]
   if index>25 and anchors and state['presence']=='idle' and not state['feedback']['active'] and not state['companion']['performanceBusy']:break
  try:
   trace=await e('realCueTrace')
   anchors=[x for x in trace if x['args'][0].startswith('[reply-cue]')]
   started=[x for x in trace if x['args'][0]=='[avatar-decision]' and 'started' in x['args']]
   report={'actualLLMandFish':True,'seconds':len(samples),'audioAnchors':anchors,'motionStarts':started,'trace':trace,'final':samples[-1]}
   Path('docs/plan/2026-12-02-real-story-cues.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
   assert len(anchors)>=3,('too few actual sentence cues',len(anchors))
   assert len(started)>=2,('too few motion starts',len(started))
   print('PASS real story',len(anchors),'audio anchored cues',len(started),'SDK motion starts',len(samples),'seconds')
  finally:
   await e('console.log=oldCueLog;realStage.finishReplyFeedback()')
 await connect(p,work)
asyncio.run(main())
