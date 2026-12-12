const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const ts=require('../../shell/node_modules/typescript')
const load=(file,env={})=>{
  const source=fs.readFileSync('shell/src/'+file+'.ts','utf8')
  const code=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
  const ctx={exports:{},...env}
  vm.runInNewContext(code,ctx)
  return ctx.exports
}
const frames=load('renderer/src/utils/micFrames')
const admission=load('shared/playback-admission')
const rows=[]
for(const rate of [8000,16000,22050,44100,48000,96000,192000]){
  const input=new Float32Array(rate*4)
  for(let i=0;i<input.length;i++)input[i]=.42*Math.sin(2*Math.PI*241*i/rate)
  const packetizer=new frames.MicFrames(rate)
  let count=0,offset=0
  const pattern=[128,511,1024,71,128,4096]
  for(let i=0;offset<input.length;i++){
    const n=pattern[i%pattern.length]
    packetizer.push(input.subarray(offset,offset+n),(pcm,level)=>{
      assert.equal(pcm.length,512)
      assert(level>=0&&level<=1)
      for(const value of pcm){
        const index=count++ * rate / 16000, j=Math.floor(index)
        const expected=Math.round((input[j]+((input[j+1]??input[j])-input[j])*(index-j))*32767)
        assert(Math.abs(value-expected)<=1,'分块破坏了全局采样相位')
      }
    })
    offset+=n
  }
  // 8k 上采样末尾需要下一输入点才能得到半采样位置。
  packetizer.push(new Float32Array([input.at(-1)]),pcm=>{count+=pcm.length})
  assert.equal(count,64000)
  // 相同 512 采样 VAD 窗口末端，到足够长的输入块就绪的理论等待。忽略调度和处理。
  const wait=(size,legacy)=>{
    const result=[]
    for(let k=1;k<=1875;k++){
      const due=k*512
      const blocks=legacy?Math.ceil(due/Math.floor(size*16000/rate)):
        Math.ceil((Math.ceil((due-1)*rate/16000)+1)/size)
      result.push(Math.max(0,blocks*size/rate-due/16000)*1000)
    }
    result.sort((a,b)=>a-b)
    return [result[937],result[1781]].map(v=>+v.toFixed(3))
  }
  rows.push({rate,oldMs:wait(4096,true),workletMs:wait(128,false),fallbackMs:wait(1024,false)})
}
console.log(JSON.stringify(rows))
const bad=new frames.MicFrames(16000)
bad.push(new Float32Array(512).fill(NaN),(pcm,level)=>assert(level===0&&pcm.every(v=>v===0)))

const sockets=[],nodes=[],contexts=[]
let mode='ok',resolveInstall,role='hotaru'
class Socket{
  static OPEN=1;static CLOSED=3;readyState=0;listeners={};binary=[];messages=[]
  constructor(){
    sockets.push(this)
    setImmediate(()=>{
      this.readyState=1
      for(const cb of this.listeners.open||[])cb()
      this.receive('pipeline:state',{state:'ready'})
    })
  }
  addEventListener(k,cb){(this.listeners[k]??=[]).push(cb)}
  removeEventListener(k,cb){this.listeners[k]=this.listeners[k]?.filter(v=>v!==cb)}
  send(data){if(typeof data==='string')this.messages.push(JSON.parse(data));else this.binary.push(new Int16Array(data))}
  receive(type,patch={}){
    this.onmessage({data:JSON.stringify({type,generation:2,character_id:role,session_id:'s',...patch})})
  }
  close(){this.readyState=3}
}
class AudioContext{
  state='running';sampleRate=48000;currentTime=1;installed=0
  constructor(){contexts.push(this)}
  audioWorklet={addModule:async()=>{
    this.installed++
    if(mode==='fail')throw Error('unsupported')
    if(mode==='wait')await new Promise(r=>resolveInstall=r)
  }}
  createMediaStreamSource(){return {connect(){},disconnect(){}}}
  createScriptProcessor(n){assert.equal(n,1024);return this.fallback={connect(){},disconnect(){}}}
  createGain(){return {connect(){},gain:{},disconnect(){}}}
  async close(){this.state='closed'}
}
class AudioWorkletNode{
  port={close:()=>this.closed=true,postMessage:msg=>assert.equal(msg,'stop')}
  constructor(){nodes.push(this)}
  disconnect(){this.disconnected=true}
}
let released=0
const events=[]
const {useVoiceInput}=load('renderer/src/composables/useVoiceInput',{
  console,performance:{now:()=>1000},WebSocket:Socket,AudioContext,AudioWorkletNode,
  setTimeout,clearTimeout,requestAnimationFrame:()=>1,cancelAnimationFrame:()=>{},
  localStorage:{getItem:()=>role},window:{yuiro:{getEngineSecret:async()=>''}},
  fetch:async()=>({ok:true,json:async()=>({sections:{vad:{barge_in_enabled:false}}})}),
  require:k=>k==='vue'?{ref:value=>({value})}:k.includes('playback-admission')?admission:
    k.includes('micFrames')?frames:k.includes('useAudioDevices')?
      {describeMicError:String,useAudioDevices:()=>({openStream:async()=>({getTracks:()=>[{stop(){released++}}]})})}:{}
})
const start=v=>v.start({sessionId:'s'})
const packet={data:{pcm:new Int16Array(512),clock:1,level:.5}}
;(async()=>{
  const voice=useVoiceInput(type=>events.push(type))
  mode='wait'
  const starting=start(voice)
  while(!resolveInstall)await new Promise(resolve=>setImmediate(resolve))
  await voice.stop()
  resolveInstall()
  await assert.rejects(starting,/已取消/)
  assert.equal(nodes.length,0)
  assert.equal(released,1)
  mode='ok'
  await start(voice)
  const ws=sockets.at(-1),old=nodes.at(-1),send=old.port.onmessage
  send(packet)
  assert.equal(voice.listeningSample(),undefined)
  ws.receive('vad:state',{state:'active',character_id:'other'})
  ws.receive('vad:state',{state:'active',session_id:'wrong'})
  send(packet)
  assert.equal(voice.listeningSample(),undefined)
  ws.receive('vad:state',{state:'active'})
  send(packet)
  assert.equal(voice.listeningSample().level,.5)
  ws.receive('vad:state',{state:'inactive',generation:1})
  assert.equal(voice.listeningSample().level,.5)
  send({data:{...packet.data,clock:.75}})
  assert.equal(voice.listeningSample(),undefined)
  ws.receive('asr:start')
  const total=ws.binary.length
  send(packet)
  assert.equal(ws.binary.length,total)
  assert.equal(voice.listeningSample(),undefined)
  voice.bargeInEnabled.value=true
  send(packet)
  assert.equal(ws.binary.length,total+1)
  ws.receive('tts:interrupted',{generation:3})
  ws.receive('vad:state',{state:'active',generation:2})
  send(packet)
  assert.equal(voice.listeningSample(),undefined)
  await voice.stop()
  assert(old.disconnected&&old.closed&&!voice.speaking.value)
  ws.receive('vad:state',{state:'active',generation:999})
  await start(voice)
  send(packet)
  assert.equal(ws.binary.length,total+2,'旧输入不能向重启的麦克风发送样本')
  assert.equal(contexts.at(-1).installed,1)
  const id=ws.messages.at(-1).input_id
  ws.receive('vad:state',{state:'active',generation:4,input_id:id,speech_id:'live'})
  nodes.at(-1).port.onmessage(packet)
  assert.equal(voice.listeningSample().level,.5)
  voice.bargeInEnabled.value=true
  const next=nodes.at(-1).port.onmessage
  assert(Number.isSafeInteger(id))
  assert.equal(voice.listeningSample().scope.speech_id,'live')
  assert.equal(voice.listeningSample().scope.generation,4)
  ws.receive('vad:state',{input_id:id-1,state:'inactive',generation:99})
  assert.equal(voice.listeningSample().level,.5)
  ws.receive('tts:interrupted',{generation:5,input_id:id,recording:true})
  assert.equal(voice.listeningSample(),undefined)
  assert.equal(events.at(-1),'tts:interrupted')
  next(packet)
  assert.equal(voice.listeningSample(),undefined,'不能从积压的旧电平恢复')
  contexts.at(-1).currentTime=1.05
  next({data:{...packet.data,clock:1.04}})
  assert.equal(events.at(-1),'vad:state')
  assert.equal(voice.listeningSample().level,.5)
  assert.equal(voice.listeningSample().scope.generation,5)
  assert.equal(voice.listeningSample().scope.speech_id,'live')
  ws.receive('tts:interrupted',{generation:6,input_id:id-1,recording:true})
  contexts.at(-1).currentTime=1.2
  next({data:{...packet.data,clock:1.2}})
  assert.equal(voice.listeningSample(),undefined)
  assert.equal(events.at(-1),'tts:interrupted')
  voice.bargeInEnabled.value=false
  ws.receive('asr:start',{generation:7})
  const boundary=ws.binary.length
  contexts.at(-1).currentTime=2
  ws.receive('asr:dropped',{generation:7})
  next({data:{...packet.data,clock:1.98}})
  assert.equal(ws.binary.length,boundary,'半双工结束后不能补发之前的音频')
  contexts.at(-1).currentTime=2.016
  next({data:{...packet.data,clock:2.016,pcm:new Int16Array(512).fill(100)}})
  assert.equal(ws.binary.length,boundary+1)
  assert(ws.binary.at(-1).slice(0,256).every(x=>!x))
  assert(ws.binary.at(-1).slice(257).every(x=>x===100),'保留边界后的句首')
  nodes.at(-1).onprocessorerror()
  assert(!voice.speaking.value&&events.at(-1)==='mic:error')
  assert.equal(voice.inputLevel.value,0)
  assert.equal(released,3)
  await voice.dispose()
  mode='fail'
  const compatible=useVoiceInput()
  await start(compatible)
  const fallback=contexts.at(-1).fallback.onaudioprocess
  const input={inputBuffer:{getChannelData:()=>new Float32Array(1024).fill(.125)}}
  fallback(input);fallback(input)
  assert.equal(sockets.at(-1).binary.length,1)
  assert.equal(compatible.inputLevel.value,.5)
  await compatible.stop()
  fallback(input)
  assert.equal(sockets.at(-1).binary.length,1)
  await compatible.dispose()
  console.log('跨块连续采样、真实 VAD 消息准入、迟到回调、打断、关闭重建、异常与兼容采音通过')
})().catch(e=>{console.error(e);process.exitCode=1})
