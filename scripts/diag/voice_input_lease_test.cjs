const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const ts=require('../../shell/node_modules/typescript'),admission={}
const compile=source=>ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
vm.runInNewContext(compile(fs.readFileSync('shell/src/shared/playback-admission.ts','utf8')),{exports:admission})
const frames={}
vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/utils/micFrames.ts','utf8')),{exports:frames})
const sockets=[];let tracksStopped=0,denied=false,initialState='ready'
class Socket {
 static OPEN=1;static CLOSED=3;readyState=0;sent=[];listeners={}
 constructor(){sockets.push(this);setImmediate(()=>{this.readyState=1;for(const fn of this.listeners.open||[])fn();this.report(initialState)})}
 report(state){this.onmessage?.({data:JSON.stringify({type:'pipeline:state',state,stage:'asr',progress:.7})})}
 addEventListener(name,fn){(this.listeners[name]??=[]).push(fn)}
 removeEventListener(name,fn){this.listeners[name]=(this.listeners[name]||[]).filter(f=>f!==fn)}
 send(value){this.sent.push(JSON.parse(value))}
 close(){this.readyState=3;this.onclose?.({code:1006})}
}
class AudioContext {
 state='running';currentTime=0;destination={};sampleRate=48000
 createMediaStreamSource(){return {connect(){},disconnect(){}}}
 createScriptProcessor(){return {connect(){},disconnect(){},onaudioprocess:null}}
 createGain(){return {gain:{value:0},connect(){},disconnect(){}}}
 async close(){this.state='closed'}
}
const context={exports:{},console,Error,WebSocket:Socket,AudioContext,setTimeout,clearTimeout,
 performance:{now:()=>0},requestAnimationFrame:fn=>setImmediate(fn),cancelAnimationFrame:clearImmediate,
 localStorage:{getItem:()=> 'hotaru'},window:{yuiro:{getEngineSecret:async()=> 'fixture'}},
 fetch:async()=>({ok:true,json:async()=>({sections:{vad:{barge_in_enabled:false}}})}),
 require:name=>name==='vue'?{ref:value=>({value})}:name.includes('playback-admission')?admission:
 name.includes('micFrames')?frames:name.includes('useAudioDevices')?{describeMicError:String,useAudioDevices:()=>({openStream:async()=>{
  if(denied)throw Error('permission denied');return {getTracks:()=>[{stop(){tracksStopped++}}]}
 }})}:{inputLevel:()=>0}}
vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/composables/useVoiceInput.ts','utf8')),context)
;(async()=>{
 const voice=context.exports.useVoiceInput()
 await voice.start();await voice.stop()
 assert.equal(sockets[0].readyState,1,'关麦保留播放连接')
 assert.deepEqual(sockets[0].sent.filter(x=>x.type==='audio:input_state').map(x=>x.active),[true,false])
 assert.equal(tracksStopped,1)
 await voice.start();sockets[0].close()
 assert.equal(tracksStopped,2,'传输断开必须释放采音节点')
 denied=true
 await assert.rejects(voice.start(),/permission denied/)
 assert.equal(sockets[1].sent.at(-1).active,false,'打开麦克风失败也应释放模型租约')
 await voice.dispose()
 initialState='loading'
 const waitForInputRequest=async count=>{
  for(let i=0;i<20;i++){
   if(sockets.length===count&&sockets.at(-1).sent.at(-1)?.active===true)return
   await new Promise(resolve=>setImmediate(resolve))
  }
  assert.fail('voice input did not request loading')
 }
 const failing=context.exports.useVoiceInput()
 const failed=failing.start()
 const failure=assert.rejects(failed,/语音模型加载失败/)
 await waitForInputRequest(3)
 sockets.at(-1).report('error')
 await failure
 assert.equal(sockets.at(-1).sent.at(-1).active,false)
 const cancelling=context.exports.useVoiceInput()
 const cancelled=assert.rejects(cancelling.start())
 await waitForInputRequest(4)
 await cancelling.stop()
 await cancelled
 assert.equal(sockets.at(-1).sent.at(-1).active,false)
 console.log('Production input lease: stop preserves WS; disconnect stops capture; permission failure releases lease. Passed.')
})().catch(error=>{console.error(error);process.exitCode=1})
