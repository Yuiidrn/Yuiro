const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const admissionModule={exports:{}}
const rhythmModule={exports:{}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/speechRhythm.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,rhythmModule)
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/shared/playback-admission.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,admissionModule)
const sources=[],receipts=[],rafs=[],timers=new Map();let timerId=0,stops=0,decodeGate=null
class AudioContext {
  state='running';currentTime=0;destination={}
  constructor(){context.audio=this}
  async decodeAudioData(){if(decodeGate)await decodeGate;return {duration:.48}}
  createBufferSource(){const s={connect(){},start(t){this.when=t},stop(){stops++},onended:null};sources.push(s);return s}
}
const context={exports:{},AudioContext,WebSocket:{OPEN:1},localStorage:{getItem:()=> 'hotaru'},window:{},
  performance:{now:()=>0},atob:()=> '\0',Uint8Array,console,
  setTimeout:cb=>{timers.set(++timerId,cb);return timerId},clearTimeout:id=>timers.delete(id),
  requestAnimationFrame:cb=>{rafs.push(cb);return rafs.length},cancelAnimationFrame(){},
  require:n=>n==='vue'?{ref:value=>({value})}:n.includes('playback-admission')?admissionModule.exports:n.includes('useAudioDevices')?{useAudioDevices:()=>({}),describeMicError:String}:{inputLevel:()=>0}}
let code=fs.readFileSync('shell/src/renderer/src/composables/useVoiceInput.ts','utf8').replace(/\r\n/g,'\n')
code=code.replace('  return {\n    inputLevel,','  return {\n    testReceive:handleServerMessage,testBind:(socket:any)=>{ws=socket;voiceSessionId="s"},\n    inputLevel,')
vm.runInNewContext(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,context)
const events=[],anchors=[],judgments=[],v=context.exports.useVoiceInput((t,p)=>{events.push(t);if(t==='tts:sentence_start')anchors.push(p);if(t==='tts:sentence_judgment')judgments.push(p)})
v.testBind({readyState:1,send:s=>receipts.push(JSON.parse(s))})
let generation=3
const send=(id,extra={})=>v.testReceive({type:'tts:audio',session_id:'s',character_id:'hotaru',generation,playback_id:id,streaming:true,wav:'AA==',volumes:Array(24).fill(.2),sample_rate:24000,slice_ms:20,...extra})
const flush=async()=>{for(let i=0;i<8;i++)await new Promise(r=>setImmediate(r))}
const tick=()=>{const callbacks=[...timers.values()];timers.clear();callbacks.forEach(cb=>cb())}
;(async()=>{
  send('a',{sentence_index:0,sentence_start:true});send('b',{sentence_index:0,sentence_start:false});send('c',{sentence_index:1,sentence_start:true});await flush()
  assert.equal(rafs.length,0,'画布从音频图取样，无额外口型 RAF')
  assert.equal(sources.length,3,'必须在上一段结束前提前解码排期')
  assert.equal(sources[1].when,sources[0].when+.48)
  assert.equal(sources[2].when,sources[1].when+.48)
  assert(!receipts.some(r=>r.type==='audio:playback_started'),'未来排期不得提前上报出声')
  assert.equal(judgments.length,2,'可信句首判定可以提前缓存')
  assert.equal(anchors.length,0,'句首不能早于音频时钟')
  assert(!v.playbackActive(),'已排期但未到开始时间不驱动节奏')
  context.audio.currentTime=.1;tick()
  assert.equal(receipts.filter(r=>r.type==='audio:playback_started').length,1)
  assert.equal(anchors.length,1);assert.equal(anchors[0].sentence_index,0)
  assert(Math.abs(v.mouthOpen.value-.6)<1e-6)
  assert(v.playbackActive(),'实际区间内的音源可驱动节奏')
  v.testReceive({type:'tts:end',session_id:'s',character_id:'hotaru',generation:3})
  sources[0].onended();assert(!events.includes('tts:playback_end'))
  context.audio.currentTime=.6;tick()
  assert(Math.abs(v.mouthOpen.value-.6)<1e-6,'下一片口型使用自己的音频起点')
  sources[1].onended();context.audio.currentTime=1.5;sources[2].onended()
  assert.equal(anchors.length,2);assert.equal(anchors[1].sentence_index,1)
  assert(events.includes('tts:playback_end'));assert.equal(v.mouthOpen.value,0)
  generation++;v.beginReplyPlayback()
  send('d',{sentence_index:0,sentence_start:true});send('e',{sentence_index:1,sentence_start:true});await flush();v.stopPlayback();context.audio.currentTime+=5;tick();assert.equal(anchors.length,2,'取消回合不得触发排期句首')
  assert.equal(stops,2,'当前与尚未播放的已排期节点必须同时取消')
  assert.equal(v.mouthOpen.value,0);assert.equal(timers.size,0)
  assert(!v.playbackActive(),'取消全部排期同时撤销节奏资格')
  generation++;const n=sources.length;let release
  decodeGate=new Promise(r=>release=r);send('late');await flush();v.stopPlayback();release();await flush()
  assert.equal(sources.length,n,'打断后完成的解码不能再排期')
  assert(receipts.some(r=>r.playback_id==='late'&&r.type==='audio:playback_finished'))
  generation++;decodeGate=null;v.beginReplyPlayback();send('gap-first');await flush()
  const beat=new rhythmModule.exports.SpeechRhythm()
  const first=sources.at(-1);context.audio.currentTime=first.when+.1
  beat.step(context.audio.currentTime*1000,16,v.mouthOpen.value,v.playbackActive(),true)
  assert.equal(beat.count,1)
  context.audio.currentTime=first.when+.48;first.onended()
  assert(!v.playbackActive(),'耗尽音源后业务回合仍在，也不可伪装成声学停顿')
  assert.equal(beat.step(context.audio.currentTime*1000,16,0,v.playbackActive(),true),0)
  context.audio.currentTime+=.8;send('gap-second');await flush()
  assert.equal(sources.at(-1),first,'断供后单块不能立即反复续读')
  assert(!v.playbackActive(),'重新缓冲中的候选块不产生节奏')
  send('gap-third');await flush()
  assert(events.includes('tts:playback_underrun'),'同回合供给中断必须可观测')
  const recovered=sources[sources.indexOf(first)+1]
  context.audio.currentTime=recovered.when+.1
  assert(v.playbackActive())
  beat.step(context.audio.currentTime*1000,16,v.mouthOpen.value,v.playbackActive(),true)
  assert.equal(beat.count,1,'供给恢复不自动制造一次艺术重音')
  v.stopPlayback()
  generation++;v.beginReplyPlayback();send('tail-first');await flush()
  const tailFirst=sources.at(-1);context.audio.currentTime=tailFirst.when+.48;tailFirst.onended()
  send('tail-last');await flush();assert.equal(sources.at(-1),tailFirst)
  v.endReplyAudio();await flush();assert.notEqual(sources.at(-1),tailFirst,'不足缓冲目标的尾块收到EOF必须立即释放')
  v.stopPlayback();generation++;v.beginReplyPlayback();send('cancel-first');await flush()
  const cancelFirst=sources.at(-1);context.audio.currentTime=cancelFirst.when+.48;cancelFirst.onended()
  send('cancel-waiting');await flush();v.stopPlayback();await flush()
  assert.equal(sources.at(-1),cancelFirst,'重新缓冲期间取消不能迟到续播')
  assert.equal(timers.size,0,'重新缓冲取消必须清理定时器')
  generation++;v.beginReplyPlayback();send('timeout-first');await flush()
  const timeoutFirst=sources.at(-1);context.audio.currentTime=timeoutFirst.when+.48;timeoutFirst.onended()
  send('timeout-waiting');await flush();tick();await flush()
  assert.notEqual(sources.at(-1),timeoutFirst,'超时必须释放不足目标的块，不能无限等待')
  v.stopPlayback();v.beginReplyPlayback()
  v.enqueueReplyAudio({wav:'AA==',volumes:Array(24).fill(.2),streaming:true,stream_id:'phrase-one'})
  await flush();const phraseFirst=sources.at(-1)
  context.audio.currentTime=phraseFirst.when+.48;phraseFirst.onended()
  v.enqueueReplyAudio({wav:'AA==',volumes:Array(24).fill(.2),streaming:true,stream_id:'phrase-two'})
  await flush();assert.notEqual(sources.at(-1),phraseFirst,'新句首块不应被上一句的欠载额外阻塞')
  v.stopPlayback()
  // 同一流只有片间时钟严格连续才共享两侧的能量值。退出旧块后不能丢失边缘。
  for(const reason of ['continuous','sentence','stream','session','generation','reply','slice','short']){
    const part={session_id:'curve',generation:++generation,streaming:true,
      wav:'AA==',volumes:Array(24).fill(.2),stream_id:'one',reply_request_id:'a',slice_ms:20}
    v.beginReplyPlayback()
    v.enqueueReplyAudio({...part,volumes:reason==='short'?[.2]:part.volumes})
    const changes={sentence:{sentence_start:true,sentence_index:1},stream:{stream_id:'two'},
      session:{session_id:'different'},generation:{generation:++generation},reply:{reply_request_id:'b'},
      slice:{slice_ms:10}}
    v.enqueueReplyAudio({...part,volumes:Array(48).fill(0),...changes[reason]})
    await flush()
    const previous=sources.at(-2),edge=sources.at(-1).when
    const smooth=reason==='continuous'
    assert(Math.abs(v.sampleMouth(edge-.000001)-(smooth ? .3 : reason==='short'?0:.6))<.001,reason)
    context.audio.currentTime=edge
    previous.onended()
    assert(Math.abs(v.sampleMouth()-(smooth ? .3 : 0))<.001,reason)
    assert.equal(v.sampleMouth(edge+.021),0,'不能持续借用前块能量')
    v.stopPlayback()
    assert.equal(v.sampleMouth(edge),0,'打断后清除相邻片')
  }
  v.beginReplyPlayback()
  v.enqueueReplyAudio({wav:'AA==',volumes:[NaN,Infinity,-1,.3,0,.1]})
  await flush()
  const at=sources.at(-1).when
  assert.equal(v.sampleMouth(at-.001),0)
  assert.equal(v.sampleMouth(at+.01),0)
  const a=v.sampleMouth(at+.07)
  assert(a>.6&&a<.9)
  assert.equal(v.sampleMouth(at+.49),0,'音源已结束但 onended 还未执行')
  assert.equal(v.sampleMouth(at+.07),a,'无状态读取不依赖采样顺序或帧率')
  context.audio.state='suspended'
  assert.equal(v.sampleMouth(at+.07),0)
  context.audio.state='running'
  v.stopPlayback()
  console.log('Production streaming queue: contiguous audio-clock scheduling, deferred receipts, per-chunk lips, all-node cancellation and late decode rejection passed.')
})().catch(e=>{console.error(e);process.exitCode=1})
