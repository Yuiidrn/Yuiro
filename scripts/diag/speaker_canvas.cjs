// --listen --speaker。复用真实音频图、回环 VAD 及两套角色。视觉按面板节拍经临时管道送入路由。
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict')

async function test(url,clip,reverse,rightFirst,panel,phase,fixed,fps){
  const {api,role,user,nextTick}=window.focusTest
  const {presenceAfter}=await import('/src/avatar/presence.ts')
  const {useVoiceInput}=await import('/src/composables/useVoiceInput.ts')
  const {FaceSampling}=await import('/src/dev/faceSampling.ts')
  if(panel&&fixed)FaceSampling.prototype.freshAfter=()=>undefined
  const Base=AudioContext,Socket=WebSocket
  let ctx,source,socket,onFrame,audio,resolveClip
  const next=()=>new Promise(resolve=>requestAnimationFrame(resolve))
  navigator.mediaDevices.getUserMedia=async()=>({getTracks:()=>[]})
  window.yuiro.getEngineSecret=async()=>''
  const fetchAsset=window.fetch.bind(window)
  window.fetch=(u,...rest)=>String(u).includes('/config')?
    Promise.resolve(Response.json({sections:{vad:{barge_in_enabled:false}}})):fetchAsset(u,...rest)
  window.AudioContext=class extends Base {
    constructor(){super({sampleRate:48000});ctx=this}
    createMediaStreamSource(){source=this.createBufferSource();return source}
  }
  window.WebSocket=class extends Socket {
    constructor(...args){
      super(...args)
      socket=this
      this.addEventListener('message',({data})=>{
        const msg=JSON.parse(data)
        if(socket===this&&msg.type==='probe:frame')onFrame(msg)
        if(socket===this&&msg.type==='probe:stats')audio=msg
        if(socket===this&&msg.type==='probe:clip')resolveClip(msg.clip)
      })
    }
  }
  const rows=[]
  for(const enabled of panel?[true]:[false,true]){
    audio=undefined
    const samples=[],states=[],points=[],sampler=new FaceSampling()
    let start,nextShot=0,rejected=0,camera,video,pending,shown=-1,started=false
    const clock=()=>Math.round((ctx.currentTime-start)*1000)
    const voice=useVoiceInput((type,payload)=>{
      user.presence=presenceAfter(user.presence,type,payload.state)
      if(type==='vad:state')states.push([payload.state,clock()])
    })
    user.listeningSample=voice.listeningSample
    await voice.start({sessionId:'probe',wsUrl:url})
    try{
      const wav=await ctx.decodeAudioData(Uint8Array.from(atob(clip),c=>c.charCodeAt(0)).buffer)
      source.buffer=wav
      if(panel){
        const encoded=await new Promise(resolve=>{
          resolveClip=resolve
          socket.send(JSON.stringify({type:'probe:clip'}))
        })
        video=await Promise.all(encoded.map(async jpeg=>{
          const image=new Image()
          image.src='data:image/jpeg;base64,'+jpeg
          await image.decode()
          return image
        }))
        await window.installSpeakerPanel(true,{fps,post(jpeg){
          if(pending)throw Error('同一时刻不应有两帧在途')
          return new Promise(resolve=>{
            pending=resolve
            socket.send(JSON.stringify({type:'probe',ms:clock(),jpeg}))
          })
        }})
        camera=window.cameraTest
        await camera.load('self',encoded[0])
        await camera.open()
        await camera.allowSpeaker()
      }
      start=ctx.currentTime+.15
      source.start(start)
      onFrame=({ms,duration,data,events,source:frame})=>{
        if(panel&&!pending)return
        const e=events[0]
        const focus=e?.listening?data.focus:null
        if(e&&!api.receiveCameraAttention(e,role,1))rejected++
        samples.push({ms,duration,focus,status:data.state,tracking:!!data.speaker_tracking,busy:!!data.interaction_busy,
          ...(panel?{frame,delivered:clock()}: {})})
        if(panel){
          pending(Response.json(data))
          pending=undefined
          return
        }
        const period=sampler.period(clock(),data.present,data.interaction_busy,undefined,false,false,true,
          data.state==='pair_confirming',true,!!data.speaker_tracking)
        nextShot=clock()+sampler.nextDelay(period,clock()-ms)
      }
      const since=performance.now()
      while(clock()<11000){
        if(performance.now()-since>16000)throw Error('音频图停滞')
        const ms=clock()
        if(panel){
          // 设备节拍与片段帧率独立。仅选当前时刻可用的画面，不插值或补交漏帧。
          const slot=Math.floor(ms*fps/1000)
          const index=Math.floor(slot*25/fps)
          if(slot>shown&&index<video.length){
            camera.show(video[index],index)
            shown=slot
          }
          if(!started&&ms>=phase){
            started=true
            await camera.speak()
          }
        }else if(ms>=nextShot&&ms<10400){
          nextShot=Infinity
          socket.send(JSON.stringify({type:'probe',ms}))
        }
        const {attention}=api.getEmbodimentState()
        points.push({ms,source:attention,eye:api.getGazeState().eyeX,head:api.getPhysicsPoseState().inputs.ParamAngleX})
        await next()
      }
      const dir=rightFirst?-1:1
      const moves=[[reverse?'friend':'self',0,dir],[reverse?'self':'friend',3000,-dir]].map(([who,t,sign])=>{
        const shots=samples.filter(s=>s.ms>=t&&s.ms<t+3000&&s.busy)
        const first=shots.find(s=>s.focus===who)
        const seen=points.filter(p=>p.ms>=first?.ms&&p.ms<t+3000&&p.source==='camera')
        return {who,active:shots.length,hits:shots.filter(s=>s.focus===who).length,
          opposite:shots.filter(s=>s.ms>t+400&&s.focus&&s.focus!==who).length,
          firstMs:first?.ms-t,eyeMs:seen.find(p=>p.eye*sign>.05)?.ms-t,headMs:seen.find(p=>p.head*sign>.5)?.ms-t}
      })
      const speeds=samples.filter(s=>s.busy&&(!enabled||s.tracking)).map(s=>s.duration).sort((a,b)=>a-b)
      const percentile=q=>speeds[Math.ceil(q*speeds.length)-1]
      const ambiguous=samples.filter(s=>s.ms>=6400&&s.ms<8400&&s.busy)
      const still=samples.filter(s=>s.ms>=8800&&s.ms<10000&&s.busy)
      rows.push({enabled,moves,states,audio,rejected,p50:percentile(.5),p95:percentile(.95),
        ...(panel?{phase,fixed,fps}:{}),
        both:[ambiguous.filter(s=>s.focus).length,ambiguous.length],
        still:[still.filter(s=>s.focus).length,still.length],samples})
    }finally{
      pending=undefined
      camera?.close()
      await voice.stop()
      await voice.dispose()
      user.presence='idle'
      api.clearCameraAttention()
      await nextTick()
    }
  }
  const {frames,mismatches}=api.getPhysicsPoseState()
  await window.focusTest.finish()
  return {role,reverse,rightFirst,rows,frames,mismatches}
}
module.exports=async(window,role,scratch)=>{
  const panel=process.argv.includes('--speaker-panel')
  const phase=Number(process.argv.find(a=>a.startsWith('--phase='))?.slice(8)??0)
  const fps=Number(process.argv.find(a=>a.startsWith('--camera-fps='))?.slice(13)??25)
  assert([15,25].includes(fps))
  const reverse=process.argv.includes('--reverse'),rightFirst=process.argv.includes('--right-first')
  const file=path.join(scratch,'replay.wav')
  const child=spawn(path.resolve('.venv/bin/python'),[path.resolve('scripts/diag/listening_bridge.py'),role,'--speaker',...(reverse?['--reverse']:[]),...(rightFirst?['--right-first']:[]),...(panel?['--panel']:[]),file],
    {stdio:['pipe','pipe','inherit']})
  try{
    const url=(await createInterface({input:child.stdout})[Symbol.asyncIterator]().next()).value
    assert(url?.startsWith('ws://127.0.0.1:'))
    if(panel)await window.webContents.executeJavaScript('window.installSpeakerPanel='+require('./vision_fresh_cases.cjs').installPanel.toString()+';true')
    const args=JSON.stringify([url,fs.readFileSync(file).toString('base64'),reverse,rightFirst,panel,phase,process.argv.includes('--fixed-speaker'),fps])
    const result=await window.webContents.executeJavaScript('('+test.toString()+')(...'+args+').catch(e=>({error:String(e),stack:e.stack}))')
    if(result.error)throw Error(result.error+' '+result.stack)
    console.error('双人回放',JSON.stringify(result,(k,v)=>k==='samples'?undefined:v))
    assert(result.frames>0&&!result.mismatches)
    const off=panel?null:result.rows[0],on=result.rows.at(-1)
    if(off)assert(off.moves.every(m=>m.active>0&&m.hits===0))
    if(panel){
      const seen=on.samples.filter(p=>p.tracking)
      assert(seen.length>45&&seen.every((p,i)=>p.frame>=0&&p.frame<275&&(!i||seen[i-1].frame<p.frame)))
    }
    assert(on.moves.every(m=>m.hits>0&&m.opposite===0&&m.eyeMs>0&&m.headMs>0))
    assert(on.moves[1].eyeMs<on.moves[1].headMs)
    assert(on.still[0]===0&&on.still[1]>0&&on.both[1]>0&&on.both[0]/on.both[1]<.2)
    assert(on.p95<160&&(!off||off.audio)&&on.audio)
    return result
  }finally{child.stdin.end()}
}
