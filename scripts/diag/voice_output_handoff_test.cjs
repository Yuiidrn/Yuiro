// node scripts/diag/voice_output_handoff_test.cjs
// 受控 AudioContext 让旧解码晚于新首包返回。只在测试中注入音频 WS。
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const assert = require('node:assert/strict')
const ts = require('../../shell/node_modules/typescript')
const root = path.resolve(__dirname,'../..')
function compile(file, expose=false) {
  let source = fs.readFileSync(path.join(root,file),'utf8').replace(/\r\n/g,'\n')
  if(expose) source = source.replace('  return {\n    inputLevel,',
    '  return {\n    receive:handleServerMessage,bind:(socket:any)=>{ws=socket;voiceSessionId="s"},\n    inputLevel,')
  return ts.transpileModule(source, {compilerOptions:{
    target:ts.ScriptTarget.ES2022, module:ts.ModuleKind.CommonJS,
  }}).outputText
}
const admission = {}
vm.runInNewContext(compile('shell/src/shared/playback-admission.ts'), {exports:admission})
const code = compile('shell/src/renderer/src/composables/useVoiceInput.ts',true)
const flush = () => new Promise(resolve=>setImmediate(resolve))
const deferred = () => {
  let resolve, reject
  const promise = new Promise((ok,fail)=>{resolve=ok; reject=fail})
  return {promise,resolve,reject}
}

async function check(streaming, stall) {
  const old = deferred(), next = deferred()
  const receipts = [], events = [], sources = [], timers = new Map()
  let count=0, timer=0, context
  class AudioContext {
    state = stall==='resume' ? 'suspended':'running'
    currentTime = 0
    destination = {}
    constructor(){context=this}
    async resume(){this.state='running'; await old.promise}
    async close(){this.state='closed'}
    decodeAudioData(bytes) {
      count++
      const key = new Uint8Array(bytes)[0]
      if(key===1) return old.promise
      if(key===3) return next.promise
      return Promise.resolve({duration:.4,key})
    }
    createBufferSource(){
      const source = {connect(){},start(){sources.push(this)},stop(){this.stopped=true}}
      return source
    }
  }
  const scope = {
    exports:{}, AudioContext, WebSocket:{OPEN:1}, window:{}, localStorage:{getItem:()=> 'hotaru'},
    setTimeout:fn=>{timers.set(++timer,fn);return timer}, clearTimeout:i=>timers.delete(i),
    Uint8Array, atob:s=>Buffer.from(s,'base64').toString('binary'), console,
    requestAnimationFrame:()=>1,cancelAnimationFrame(){},
    require:name=>name==='vue'?{ref:value=>({value})}:name.includes('playback-admission')?
      admission:name.includes('useAudioDevices')?{useAudioDevices:()=>({})}:{inputLevel:()=>0},
  }
  vm.runInNewContext(code,scope)
  let cancelOn, stoppedWhenReleased
  const voice = scope.exports.useVoiceInput((type,payload)=>{
    events.push({type,...payload})
    if (type===cancelOn) voice.stopPlayback()
  })
  voice.bind({readyState:1,send:msg=>{
    const receipt = JSON.parse(msg)
    receipts.push(receipt)
    if(receipt.playback_id==='second' && receipt.type==='audio:playback_finished') {
      stoppedWhenReleased = sources[1].stopped
    }
  },close(){}})
  const send = (id,generation,key) => voice.receive({
    type:'tts:audio', playback_id:id, generation, streaming, session_id:'s', character_id:'hotaru',
    wav:Buffer.from([key]).toString('base64'), volumes:[.2], sample_rate:24000, slice_ms:20,
    sentence_start:true, sentence_index:key,
  })
  const finishCount = id => receipts.filter(r=>r.playback_id===id&&r.type==='audio:playback_finished').length
  send('old',1,1); send('old-queued',1,1)
  await flush()
  assert.equal(count,stall==='resume'?0:1)
  voice.stopPlayback()
  send('late',1,1)
  send('new',2,2); send('second',2,3)
  await flush()
  assert.deepEqual(sources.map(s=>s.buffer.key),[2],'旧解码或挂起的音频图不能阻塞新首段')
  for(const id of ['old','old-queued','late']) assert.equal(finishCount(id),1,'打断立即释放每段一次')
  assert(!events.some(e=>e.type==='tts:audio'&&e.playback_id==='late'),'拒收旧包也不能复活 UI')
  if(stall==='error') old.reject(Error('旧解码失败'))
  else old.resolve({duration:.4,key:1})
  await flush()
  send('third',2,4)
  await flush()
  assert.deepEqual(sources.map(s=>s.buffer.key),[2],'旧 finally 不得启动第二个消费者')
  assert.equal(finishCount('old'),1)
  assert(!events.some(e=>e.type==='tts:playback_error'),'旧失败不归当前回合')
  assert.equal(voice.playbackBudgetState().pending,3)
  if(!streaming) {
    context.currentTime=.42
    sources[0].onended()
    await flush()
  }
  next.resolve({duration:.4,key:3})
  await flush()
  assert.deepEqual(sources.map(s=>s.buffer.key),streaming?[2,3,4]:[2,3])
  voice.stopPlayback()
  await flush()
  for(const id of ['new','second','third']) assert.equal(finishCount(id),1,'释放回执不能重复')
  assert.equal(stoppedWhenReleased,true,'物理停播先于播放回执')
  assert.equal(timers.size,0,'打断应清除句首和排期计时器')
  assert.equal(voice.playbackBudgetState().pending,0)
  assert.equal(voice.mouthOpen.value,0)
  const before = sources.length
  cancelOn = 'tts:sentence_judgment'
  send('cancel-at-enqueue',3,5)
  await flush()
  assert.equal(sources.length,before,'句首判定时打断，不能留下未登记的音源')
  assert.equal(finishCount('cancel-at-enqueue'),1)
  cancelOn = 'tts:playback_start'
  send('cancel-at-start',4,6)
  await flush()
  if (streaming) {
    context.currentTime+=.5
    sources.at(-1).onended()
  }
  assert.equal(sources.at(-1).stopped,true)
  assert.equal(finishCount('cancel-at-start'),1)
  assert(!receipts.some(r=>r.playback_id==='cancel-at-start'&&r.type==='audio:playback_started'))
  assert(!events.some(e=>e.type==='tts:sentence_start'&&e.sentence_index===6))
  assert.equal(voice.playbackBudgetState().pending,0)
  assert.equal(timers.size,0)
  await voice.dispose()
}

;(async()=>{
  for(const streaming of [true,false]) for(const stall of ['decode','error','resume']) {
    await check(streaming,stall)
  }
  console.log('通过 6 组语音接管。旧解码、旧失败和挂起的图不阻塞新段，回执唯一，排期有序。')
})().catch(error=>{console.error(error);process.exitCode=1})
