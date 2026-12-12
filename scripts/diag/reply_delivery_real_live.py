"""普通UI文字入口 -> Agent -> 云端TTS -> WebAudio期间观测表演，不采麦。"""
import asyncio,json,time,argparse,re
from pathlib import Path
import websockets
from appearance_thumbnails_live import pages

async def main():
 parser=argparse.ArgumentParser()
 parser.add_argument('--output',default='2026-12-03-reply-delivery-real-performance.json')
 parser.add_argument('--prompt',default='请用两句话自然回应：今天终于完成了一个难题，我很开心，但也有一点疲惫。不要调用工具。')
 parser.add_argument('--observe-mouth',action='store_true',help='开发模式下采样实际播放帧的口型')
 args=parser.parse_args()
 pet=next(p for p in pages() if p['title']=='Yuiro')
 async with websockets.connect(pet['webSocketDebuggerUrl'],max_size=30000000) as ws:
  seq=0;events=[];rows=[];start=time.monotonic();finished=False;owner=None
  async def call(method,params=None):
   nonlocal seq,finished,owner
   seq+=1;await ws.send(json.dumps({'id':seq,'method':method,'params':params or {}}))
   while True:
    r=json.loads(await ws.recv())
    method_event=r.get('method')
    if method_event in ('Network.webSocketFrameSent','Network.webSocketFrameReceived'):
     try:
      m=json.loads(r['params']['response']['payloadData']);typ=m.get('type','')
      if method_event=='Network.webSocketFrameSent':
       if typ=='chat:user':
        if owner:raise RuntimeError('另一条输入开始，本次采样结束')
        if m.get('text')==args.prompt:owner=m.get('reply_request_id')
       continue
      if not owner or m.get('reply_request_id')!=owner:continue
      if typ in ['chat:reset','chat:assistant','chat:sentence','tts:reply_audio','tts:reply_end','tts:error','tts:partial_error','llm:sentence','chat:error']:
       events.append({'type':typ,'seconds':round(time.monotonic()-start,3),'chars':len(str(m.get('text','')))})
       if typ=='tts:reply_end':events[-1]['reason']=m.get('reason','')
       if args.observe_mouth and typ in ('chat:sentence','chat:assistant'):
        events[-1]['control_tag_seen']=bool(re.search(r'</?(?:think|reasoning)>',str(m.get('text','')),re.I))
      if typ=='tts:reply_end' and m.get('reason')!='agent_reset':finished=True
     except (ValueError,KeyError,TypeError):pass
    if r.get('id')==seq:
     if 'error' in r:raise RuntimeError(r['error'])
     return r['result']
  async def ev(code):
   r=await call('Runtime.evaluate',{'expression':code,'returnByValue':True,'awaitPromise':True,'userGesture':True})
   if 'exceptionDetails' in r:raise RuntimeError(str(r['exceptionDetails'])[:300])
   return r.get('result',{}).get('value')
  await call('Network.enable')
  await ev('window.deliveryStage=document.querySelector("#app")._vnode.component.refs.petComponent;void 0')
  assert await ev('deliveryStage.$props.presence==="idle"&&!document.querySelector(".recording,.composer-voice")')
  opened=not await ev('!!document.querySelector(".chat-input")')
  toggle="""(()=>{function w(v){if(!v)return;if(v.component?.type.__name==='BracketMenu')return v.component;const c=v.component&&w(v.component.subTree);if(c)return c;for(const a of Array.isArray(v.children)?v.children:[]){const r=w(a);if(r)return r}}const b=w(document.querySelector('#app')._vnode);if(!b)throw Error('Missing bracket UI');b.emit('action','chat')})()"""
  if opened:await ev(toggle)
  await asyncio.sleep(.3)
  await ev("""window.deliveryAudio={starts:0,pending:0};window.deliveryAudioStart=AudioBufferSourceNode.prototype.start;AudioBufferSourceNode.prototype.start=function(...args){const a=deliveryAudio;const result=deliveryAudioStart.apply(this,args);a.starts++;a.pending++;a.firstStartMs??=performance.now();this.addEventListener('ended',()=>a.pending--);return result};void 0""")
  try:
   if args.observe_mouth:
    await ev("""(()=>{const stage=deliveryStage,internal=stage.$.setupState.model.internalModel;
      const frames={};
      function sample(){
        if(!stage.$props.playbackActive?.())return;
        const face=stage.getAvatarState().expression;
        const row=frames[face]??={count:0,min:1,max:0,maxAbsError:0};
        const value=internal.coreModel.getParameterValueById('ParamMouthOpenY');
        row.count++;row.min=Math.min(row.min,value);row.max=Math.max(row.max,value);
        row.maxAbsError=Math.max(row.maxAbsError,Math.abs(value-stage.getRenderedMouth()));
      }
      internal.on('beforeModelUpdate',sample);
      window.deliveryMouth={frames,stop:()=>internal.off('beforeModelUpdate',sample)};
    })()""")
   prompt=args.prompt
   await ev('(()=>{const i=document.querySelector(".chat-input");if(i.value)throw Error("User draft present");i.value='+json.dumps(prompt,ensure_ascii=False)+';i.dispatchEvent(new Event("input",{bubbles:true}));i.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true,cancelable:true}))})()')
   while time.monotonic()-start<65:
    row=await ev('({presence:deliveryStage.$props.presence,sourceActive:deliveryStage.$props.playbackActive?.()===true,recording:!!document.querySelector(".recording,.composer-voice"),reply:deliveryStage.getReplyFeedbackState(),avatar:deliveryStage.getAvatarState(),physics:deliveryStage.getPhysicsPoseState(),embodied:(()=>{const s=deliveryStage.getEmbodimentState?.();return s?{direction:s.direction,attention:s.attention,rhythmBeats:s.rhythmBeats}:null})(),audio:{...deliveryAudio}})')
    row['seconds']=round(time.monotonic()-start,3);rows.append(row)
    if finished and row['audio']['starts'] and row['audio']['pending']==0 and row['presence']=='idle':break
    await asyncio.sleep(.1)
   speaking=[r for r in rows if r['presence']=='speaking' and r['reply']['active']]
   report={'scope':'real normal UI input -> Agent/TTS/WebAudio; no microphone or human naturalness judgement',
    'request_observed':bool(owner),'completed':bool(finished and rows[-1]['audio']['starts'] and not rows[-1]['audio']['pending']),
    'speaking_reply_samples':len(speaking),'microphone_closed':all(not r['recording'] for r in rows),'events':events,'rows':rows}
   if args.observe_mouth:
    report['active_mouth_frames']=await ev('window.deliveryMouth.frames')
   Path('docs/plan',args.output).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
   print({k:v for k,v in report.items() if k not in ['rows','events']})
   assert report['completed'] and speaking and report['microphone_closed'], 'See report for real failure/timeout'
  finally:
   if args.observe_mouth:await ev('window.deliveryMouth?.stop();delete window.deliveryMouth')
   await ev('AudioBufferSourceNode.prototype.start=window.deliveryAudioStart;void 0')
   if opened:await ev(toggle)

if __name__=='__main__':asyncio.run(main())
