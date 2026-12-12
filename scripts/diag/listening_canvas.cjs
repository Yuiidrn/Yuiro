// attention_canvas_live.cjs --listen。音源只接采音节点，WebSocket 只连接临时回环进程。
const {spawn,execFileSync}=require('node:child_process')
const {createInterface}=require('node:readline')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')

async function exercise(url,clips,barge){
  const {api,role,user,nextTick}=window.focusTest
  const {presenceAfter}=await import('/src/avatar/presence.ts')
  const current=await import('/src/composables/useVoiceInput.ts')
  const previous=await import('/src/composables/useVoiceInput.ts?legacy')
  const Base=AudioContext,Socket=WebSocket
  let ctx,source,frames,mode
  const next=()=>new Promise(resolve=>requestAnimationFrame(resolve))
  // 替换设备的边界。调度、重采样、WS、VAD 与实际模型绘制走被测路径。
  navigator.mediaDevices.getUserMedia=async()=>({getTracks:()=>[]})
  window.yuiro.getEngineSecret=async()=>''
  const fetchAsset=window.fetch.bind(window)
  window.fetch=(u,...rest)=>String(u).includes('/config')?
    Promise.resolve(Response.json({sections:{vad:{barge_in_enabled:barge}}})):fetchAsset(u,...rest)
  window.AudioContext=class extends Base {
    constructor(){super({sampleRate:48000});ctx=this}
    createMediaStreamSource(){source=this.createBufferSource();return source}
    createScriptProcessor(...args){mode='script-'+args[0];return super.createScriptProcessor(...args)}
  }
  window.WebSocket=class extends Socket {
    send(data){
      if(data instanceof ArrayBuffer){
        const values=new Int16Array(data)
        frames.push({clock:ctx.currentTime,n:values.length,signal:values.some(v=>Math.abs(v)>320)})
      }
      super.send(data)
    }
  }
  const rows=[]
  for(const baseline of [true,false]){
    mode='worklet';frames=[]
    const events=[]
    let start=0
    const voice=(baseline?previous:current).useVoiceInput((type,payload)=>{
      if (type==='tts:interrupted')api.finishReplyFeedback(true)
      user.presence=presenceAfter(user.presence,type,payload.state)
      if(type==='tts:interrupted')events.push({state:'stop',ms:Math.round((ctx.currentTime-start)*1000)})
      if(type==='vad:state')events.push({state:payload.state,ms:Math.round((ctx.currentTime-start)*1000)})
    })
    user.listeningSample=voice.listeningSample??(()=>undefined)
    await voice.start({sessionId:'probe',wsUrl:url})
    try{
      const waves=await Promise.all(clips.map(data=>ctx.decodeAudioData(Uint8Array.from(atob(data),c=>c.charCodeAt(0)).buffer)))
      const gap=.42
      const audio=ctx.createBuffer(1,Math.ceil((waves[0].duration+gap+waves[1].duration+1.4)*48000),48000)
      audio.copyToChannel(waves[0].getChannelData(0),0)
      audio.copyToChannel(waves[1].getChannelData(0),0,waves[0].length+Math.round(gap*48000))
      source.buffer=audio
      start=ctx.currentTime+.16
      source.start(start)
      const points=[]
      let stamp=-Infinity,sequence=0
      const since=performance.now()
      while(ctx.currentTime-start<audio.duration){
        if(performance.now()-since>10000)throw Error('合成音源没有推进')
        const ms=Math.round((ctx.currentTime-start)*1000)
        if(role==='hotaru'&&ms-stamp>=185){
          stamp=ms
          if(!api.receiveCameraAttention({type:'vision:attention',character_id:role,character_revision:1,
            observation_id:'single-'+mode,state:'sample',sequence:++sequence,sent_ms:Date.now(),
            valid_until_ms:Date.now()+550,x:-.65,y:0,confidence:.96},role,1))throw Error('镜头样本被拒绝')
        }
        const {attention,listenerNods,listenerPitch}=api.getEmbodimentState()
        const head=api.getPhysicsPoseState().inputs.ParamAngleY
        points.push({ms,attention,head,eye:api.getGazeState().eyeX,pitch:listenerPitch,nods:listenerNods})
        await next()
      }
      const voiced=frames.find(f=>f.signal)
      const first=points.find(p=>p.pitch>.15)
      const dip=points.find(p=>p.pitch<-1)
      const segment=points.filter(p=>p.pitch!=null)
      const row={baseline,mode,frames:frames.length,sizes:[...new Set(frames.map(f=>f.n))],events,
        firstSignalMs:voiced&&Math.round((voiced.clock-start)*1000),
        pauseMs:Math.round(waves[0].duration*1000),resumeMs:Math.round((waves[0].duration+gap)*1000),
        liftMs:first?.ms,nodMs:dip?.ms,nods:points.at(-1).nods-points[0].nods,
        pitchRange:segment.length?[Math.min(...segment.map(p=>p.pitch)),Math.max(...segment.map(p=>p.pitch))]:[],
        eyeAtDip:dip?.eye,headAtDip:dip?.head,ownership:dip?.attention,
        drawnDip:segment.length?Math.min(...segment.map(p=>p.head)):null,
        maxHeadStep:Math.max(0,...segment.slice(1).map((p,i)=>Math.abs(p.head-segment[i].head))),
        released:points.at(-1).pitch==null}
      console.warn('[listen-probe]',JSON.stringify(row))
      rows.push(row)
    }finally{
      await voice.stop()
      await voice.dispose()
      user.presence='idle'
      await nextTick()
    }
  }
  const {frames:drawn,mismatches}=api.getPhysicsPoseState()
  await window.focusTest.finish()
  return {role,barge,rows,drawn,mismatches}
}

module.exports=async function run(window,role,scratch){
  const barge=process.argv.includes('--barge')
  const child=spawn(path.resolve('.venv/bin/python'),[path.resolve('scripts/diag/listening_bridge.py'),role,...(barge?['--barge']:[])],
    {stdio:['pipe','pipe','inherit']})
  try{
    const clips=['我刚才看见了','一颗很亮的星星'].map((phrase,i)=>{
      const file=path.join(scratch,'clip'+i+'.wav')
      execFileSync('/usr/bin/say',['-v','Tingting','--file-format=WAVE','--data-format=LEI16@48000','-o',file,phrase])
      return fs.readFileSync(file).toString('base64')
    })
    const url=(await createInterface({input:child.stdout})[Symbol.asyncIterator]().next()).value
    assert(url?.startsWith('ws://127.0.0.1:'))
    const result=await window.webContents.executeJavaScript('('+exercise.toString()+')(...'+JSON.stringify([url,clips,barge])+').catch(e=>({error:String(e),stack:e.stack}))')
    if(result.error)throw Error(result.error+' '+result.stack)
    const [old,live]=result.rows
    assert.equal(result.mismatches,0)
    for(const row of result.rows){
      const expected=barge?row.baseline?['active','stop','inactive']:['active','stop','active','inactive']:['active','inactive']
      assert.deepEqual(row.events.map(e=>e.state),expected,JSON.stringify(row))
    }
    assert(old.mode==='script-4096'&&!old.nods)
    assert.equal(live.mode,'worklet')
    assert.deepEqual(live.sizes,[512])
    assert(live.firstSignalMs<old.firstSignalMs)
    assert(live.liftMs>live.events[0].ms&&live.nodMs>live.pauseMs-150&&live.nodMs<live.resumeMs+200)
    assert(live.nods===1&&live.released&&live.drawnDip<-1)
    assert(role==='hotaru'?live.ownership==='camera'&&live.eyeAtDip>.06:live.ownership==='listener')
    return result
  }finally{child.stdin.end()}
}
