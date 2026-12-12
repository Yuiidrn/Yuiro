// --lips 在静音 Electron 中经生产播放队列采样最终模型值。无录音和外部请求。
const assert=require('node:assert/strict')
async function test(speech){
  const {api,user,nextTick,role}=window.focusTest
  const {useVoiceInput}=await import('/src/composables/useVoiceInput.ts')
  const {watchEffect}=window.focusTest
  const internal=api.$.setupState.model.internalModel
  const Native=AudioContext
  let ctx,start,scheduled=0,updates=0,begun=0
  window.AudioContext=class extends Native{
    constructor(){super({sampleRate:48000});ctx=this}
    createBufferSource(){
      const node=super.createBufferSource()
      const play=node.start.bind(node)
      node.start=(at,...args)=>{
        if(start===undefined){start=at;scheduled=performance.now()-begun+(at-ctx.currentTime)*1000}
        play(at,...args)
      }
      return node
    }
  }
  const voice=useVoiceInput()
  user.presence='speaking'
  user.playbackClock=voice.playbackClock
  user.playbackActive=voice.playbackActive
  const unwatch=watchEffect(()=>{
    if(voice.sampleMouth)user.sampleMouth=voice.sampleMouth
    else user.mouthOpen=voice.mouthOpen.value
    updates++
  })
  await nextTick()
  function payload(values,streaming){
    const n=values.length*480
    const bytes=new Uint8Array(44+2*n),data=new DataView(bytes.buffer)
    const set=(i,v)=>data.setUint32(i,v,true)
    const str=(i,s)=>bytes.set(new TextEncoder().encode(s),i)
    str(0,'RIFF');set(4,bytes.length-8);str(8,'WAVEfmt ');set(16,16);set(20,65537)
    set(24,24000);set(28,48000);set(32,1048578);str(36,'data');set(40,n*2)
    for(let i=0;i<n;i++)data.setInt16(44+i*2,Math.round(values[Math.floor(i/480)]*46340*Math.sin(Math.PI*i/60)),true)
    let raw=''
    for(let i=0;i<bytes.length;i+=16384)raw+=String.fromCharCode(...bytes.subarray(i,i+16384))
    return {wav:btoa(raw),volumes:values,slice_ms:20,sample_rate:24000,streaming,stream_id:'probe'}
  }
  const next=()=>new Promise(resolve=>requestAnimationFrame(resolve))
  const rows=[]
  const percentile=(arr,p)=>arr.sort((a,b)=>a-b)[Math.ceil(arr.length*p)-1]
  try{
    for(const mode of (speech?['a','b']:['single','stream','cancel'])){
      // 每 480 ms 边界都跨过一个有声段。前后留白，两个独立的停顿。
      const levels=Array.from({length:120},(_,i)=>i<5||i>=114||i>=30&&i<41||i>=79&&i<93?0:
        [.04,.17,.21,.31,.12,.06,.25,.18,.11,.24,.29,.16][i%12])
      const parts=speech?speech[Number(mode==='b')]:mode==='single'?[payload(levels,false)]:Array.from({length:5},(_,i)=>payload(levels.slice(i*24,i*24+24),true))
      const frames=[]
      start=undefined;updates=0
      const capture=()=>{
        if(start!==undefined)frames.push([(ctx.currentTime-start)*1000,internal.coreModel.getParameterValueById('ParamMouthOpenY')])
      }
      internal.on('beforeModelUpdate',capture)
      voice.beginReplyPlayback()
      begun=performance.now()
      for(const part of parts)voice.enqueueReplyAudio(part)
      voice.endReplyAudio()
      let cancelAt
      while(performance.now()-begun<5000){
        await next()
        if(start===undefined)continue
        const ms=(ctx.currentTime-start)*1000
        if(mode==='cancel'&&ms>455&&cancelAt===undefined){voice.stopPlayback();cancelAt=ms}
        if(ms>(cancelAt??2400)+100)break
      }
      internal.off('beforeModelUpdate',capture)
      if(!frames.length)throw Error('未取得播放帧')
      const deltas=frames.slice(1).map(([t,v],i)=>Math.abs(v-frames[i][1]))
      const onset=[100,820,1860].map(t=>frames.find(([ms,v])=>ms>=t-60&&v>.07)?.[0]-t)
      const quiet=frames.filter(([t])=>t>=660&&t<780||t>=1640&&t<1820||t>=2320)
      const after=frames.filter(([t])=>t>(cancelAt??2400)+1)
      const row={mode,updates,scheduled,frames:frames.length,onset,peak:Math.max(...frames.map(r=>r[1])),
        largest:Math.max(...deltas),p95:percentile(deltas,.95),total:deltas.reduce((s,v)=>s+v,0),
        quiet:Math.max(0,...quiet.map(r=>r[1])),after:Math.max(...after.map(r=>r[1])),
        cancelled:cancelAt===undefined?undefined:frames.find(([t,v])=>t>cancelAt&&v===0)?.[0]-cancelAt,
        boundaries:[480,960,1440,1920].map(at=>Math.min(...frames.filter(([t])=>Math.abs(t-at)<12).map(r=>r[1])))}
      if(speech){
        const rms=parts.flatMap(part=>part.volumes)
        const raw=ms=>Math.min(1,(rms[Math.floor(ms/20)]??0)*3)
        const original=frames.map(([ms])=>raw(ms))
        const steps=original.slice(1).map((v,i)=>Math.abs(v-original[i]))
        const err=offset=>frames.reduce((sum,[ms,v])=>sum+(v-raw(ms-offset))**2,0)/frames.length
        const lag=Array.from({length:81},(_,i)=>i-40).sort((a,b)=>err(a)-err(b))[0]
        const power=a=>a.reduce((sum,v)=>sum+v*v,0)
        rows.push({mode,frames:frames.length,updates,after:row.after,lag,
          relativeRms:Math.sqrt(power(frames.map(r=>r[1]))/power(original)),
          peak:row.peak,p95:row.p95,stepped:percentile(steps,.95)})
      }else rows.push(row)
    }
    const {frames,mismatches}=api.getPhysicsPoseState()
    return {role,rows,frames,mismatches}
  }finally{unwatch();await voice.dispose();await window.focusTest.finish()}
}
let clips
module.exports=async window=>{
  if(process.argv.includes('--speech')&&!clips){
    clips=JSON.parse(require('node:child_process').execFileSync('.venv/bin/python',
      ['scripts/diag/speech_envelope_fixture.py','--pipe'],{encoding:'utf8'}))
  }
  const r=await window.webContents.executeJavaScript('('+test.toString()+')('+JSON.stringify(clips??null)+').catch(e=>({error:String(e),stack:e.stack}))')
  if(r.error)throw Error(r.error+' '+r.stack)
  assert(r.frames>0&&r.mismatches===0)
  for(const row of r.rows){
    assert.equal(row.after,0)
    assert.equal(row.updates,0)
    assert(row.frames>12&&row.peak>0)
    if(clips)assert(row.p95<row.stepped&&Math.abs(row.lag)<20&&row.relativeRms>.75)
    else {
      assert.equal(row.quiet,0)
      if(row.mode==='cancel')assert(row.cancelled>=0&&row.cancelled<80)
      else {
        assert(row.onset.every(x=>Number.isFinite(x)&&Math.abs(x)<60))
        assert(row.peak>.6&&row.p95<.56)
      }
    }
  }
  return r
}
