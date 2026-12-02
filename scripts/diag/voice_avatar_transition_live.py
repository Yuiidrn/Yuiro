import asyncio,json
from pathlib import Path
from appearance_thumbnails_live import connect,pages
async def main():
 p=next(p for p in pages() if 'index.html' in p['url'])
 async def work(c,e):
  await c('Page.reload');await asyncio.sleep(4)
  await e('''(()=>{if(document.querySelector('.chat-input'))return;function walk(v){if(!v)return;if(v.component?.type.__name==='BracketMenu')return v.component;const sub=v.component&&walk(v.component.subTree);if(sub)return sub;for(const x of Array.isArray(v.children)?v.children:[]){const a=walk(x);if(a)return a}}walk(document.querySelector('#app')._vnode)?.emit('action','chat')})()''');await asyncio.sleep(.3)
  state={}
  state['before']=await e('document.querySelector(".composer").getBoundingClientRect().toJSON()')
  await e('''(()=>{const d=document.createElement('div');d.className='composer-voice';d.id='drawer-test';for(const a of document.querySelector('.composer').attributes)if(a.name.startsWith('data-v-'))d.setAttribute(a.name,'');d.textContent='语音引擎加载中  VAD ASR LLM TTS';document.querySelector('.composer').append(d)})()''')
  await asyncio.sleep(.3)
  state['after']=await e('document.querySelector(".composer").getBoundingClientRect().toJSON()')
  state['drawer']=await e('document.querySelector("#drawer-test").getBoundingClientRect().toJSON()')
  assert abs(state['after']['top']-state['before']['top'])<.1,state
  assert state['drawer']['top']>=state['after']['bottom'],state
  assert await e('document.querySelector("#drawer-test").getBoundingClientRect().bottom<=innerHeight'),state
  await e('document.querySelector("#drawer-test").remove()')
  await e('window.testStage=document.querySelector("#app")._vnode.component.refs.petComponent;testStage.applyAvatarIntent({emotion:"happy",source:"emotion",priority:1})')
  state['emotionApplied']=await e('testStage.getCompanionState()')
  assert state['emotionApplied']['baselineExpression']=='',state
  await asyncio.sleep(3)
  state['emotionReleased']=await e('testStage.getAvatarState()')
  accepted=await e('testStage.playReplyFeedback("happy",true)')
  assert accepted, 'reply feedback not admitted'
  await asyncio.sleep(.3);await e('testStage.finishReplyFeedback()')
  for _ in range(100):
   s=await e('({companion:testStage.getCompanionState(),feedback:testStage.getReplyFeedbackState(),avatar:testStage.getAvatarState()})')
   if not s['companion']['afterglow'] and not s['companion']['performanceBusy'] and not s['feedback']['active']:break
   await asyncio.sleep(.3)
  else:raise RuntimeError('expression failed to return '+str(s))
  state['replyReleased']=s
  assert s['companion']['baselineExpression']=='',s
  out=Path('docs/plan/2026-12-02-voice-avatar-live.json');out.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
  print('PASS: drawer below stable composer/in viewport; conversational emotion not pinned; reply action/afterglow releases')
 await connect(p,work)
asyncio.run(main())
