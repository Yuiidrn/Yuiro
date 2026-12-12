// node scripts/diag/voice_output_handoff_live.cjs [--before]
// 独立 Electron 只用 OfflineAudioContext。真实 WAV 解码和离线采样，不启动应用、设备或服务。
const { execFileSync, spawnSync } = require('node:child_process')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const assert = require('node:assert/strict')
// 等 Chromium 完成退出时的磁盘写入，再清理隔离目录。
if (!process.versions.electron) {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'yuiro-voice-'))
  try {
    const child = spawnSync(require('../../shell/node_modules/electron'),
      [__filename, ...process.argv.slice(2)], {
        stdio:'inherit', timeout:35000, env:{...process.env, YUIRO_OFFLINE_PROFILE:scratch},
      })
    if (child.error) throw child.error
    process.exitCode = child.status ?? 1
  } finally {
    fs.rmSync(scratch,{recursive:true,force:true})
  }
  return
}
const { app, BrowserWindow } = require('electron')
const ts = require('../../shell/node_modules/typescript')
const root = path.resolve(__dirname, '../..')
const scratch = process.env.YUIRO_OFFLINE_PROFILE
assert(scratch,'请通过 node 启动，确保使用独立临时目录')
const before = process.argv.includes('--before')
const revision = '1cb29801b5b3faad1922891a70a0d0fe2ff30eaf'
app.setPath('userData', scratch)
app.setPath('sessionData', scratch)
app.commandLine.appendSwitch('mute-audio')
app.dock?.hide()

function compile(file) {
  const source = before
    ? execFileSync('git', ['show', revision + ':' + file], {cwd:root,encoding:'utf8'})
    : fs.readFileSync(path.join(root, file), 'utf8')
  return ts.transpileModule(source, {compilerOptions:{
    module:ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022,
  }}).outputText
}

async function probe(admissionJS, voiceJS) {
  const admission = {}
  new Function('exports', admissionJS)(admission)
  const load = name => {
    if(name === 'vue') return {ref:value=>({value})}
    if(name.includes('playback-admission')) return admission
    if(name.includes('useAudioDevices')) return {useAudioDevices:()=>({})}
    if(name.includes('micFrames')||name.includes('micCapture'))return {}
    if(name.includes('inputLevel')) return {inputLevel:()=>0}
    throw Error(name)
  }
  const sampleRate = 44100
  const frames = sampleRate * .4
  // 正、负直流信号区分旧句和新句，等采样率避免重采样在边界引入振铃。
  function wav(sample) {
    const data = new Uint8Array(44 + frames * 2)
    const view = new DataView(data.buffer)
    const text = (offset, value) => data.set([...value].map(c=>c.charCodeAt(0)), offset)
    const u32 = (offset, value) => view.setUint32(offset, value, true)
    const u16 = (offset, value) => view.setUint16(offset, value, true)
    text(0,'RIFF'); u32(4,data.length-8); text(8,'WAVEfmt '); u32(16,16)
    u16(20,1); u16(22,1); u32(24,sampleRate); u32(28,sampleRate*2)
    u16(32,2); u16(34,16); text(36,'data'); u32(40,frames*2)
    new Int16Array(data.buffer,44).fill(sample)
    return btoa(String.fromCharCode(...data))
  }
  const oldWav = wav(8192), nextWav = wav(-16384)
  const quantile = (values,p) => +[...values].sort((a,b)=>a-b)[Math.ceil(values.length*p)-1].toFixed(3)
  const deferred = () => {
    let resolve
    const promise = new Promise(done=>{resolve=done})
    return {resolve,promise}
  }

  async function run(streaming, stalled) {
    const context = new OfflineAudioContext(1,sampleRate*2,sampleRate)
    const blocked = deferred(), release = deferred()
    const scheduled = [], events = []
    let pending, submitted, held = false, byteMs
    class OfflineOutput {
      destination = context.destination
      // 离线图须显式 startRendering，先让播放器完成排期。
      state = 'running'
      get currentTime() {return context.currentTime}
      async close() {this.state='closed'}
      async decodeAudioData(bytes) {
        byteMs = performance.now()-submitted
        const buffer = await context.decodeAudioData(bytes)
        if(held) {
          held = false
          blocked.resolve()
          await release.promise
        }
        return buffer
      }
      createBufferSource() {
        const source = context.createBufferSource()
        const start = source.start.bind(source)
        source.start = when => {
          start(when)
          scheduled.push({when,byteMs,scheduleMs:performance.now()-submitted})
          pending.resolve()
        }
        return source
      }
    }
    const voiceModule = {}
    new Function('exports','require','AudioContext',voiceJS)(voiceModule,load,OfflineOutput)
    const voice = voiceModule.useVoiceInput((type,payload)=>events.push([type,payload]))
    function enqueue(generation) {
      pending = deferred()
      submitted = performance.now()
      voice.enqueueReplyAudio({session_id:'offline',generation,streaming,
        reply_request_id:'reply-'+generation,stream_id:'stream-'+generation,
        wav:generation===1 ? oldWav : nextWav,sample_rate:sampleRate,
        volumes:Array(20).fill(.2),slice_ms:20})
      return pending.promise
    }
    voice.beginReplyPlayback(false,'reply-1')
    if(!stalled) {
      // 每代只量首块，保留同一图、同一队列。下一次测量让出事件循环等上一轮收尾。
      for(let i=1;i<=33;i++) {
        await enqueue(i)
        voice.stopPlayback()
        await new Promise(r=>setTimeout(r,0))
      }
      await voice.dispose()
      const bytes = scheduled.slice(1).map(x=>x.byteMs)
      const total = scheduled.slice(1).map(x=>x.scheduleMs)
      return {samples:bytes.length, bytesP50ms:quantile(bytes,.5), bytesP95ms:quantile(bytes,.95),
        scheduleP50ms:quantile(total,.5), scheduleP95ms:quantile(total,.95)}
    }

    // 流式场景已有一段在播、另一段未来排期。两种入口各悬挂一次旧解码返回。
    if(streaming) {
      await enqueue(1)
      await enqueue(1)
    }
    held = true
    enqueue(1)
    await blocked.promise
    const paused = context.suspend(.128)
    const rendered = context.startRendering()
    await paused
    const cut = Math.round(context.currentTime*sampleRate)
    voice.stopPlayback()
    voice.beginReplyPlayback(false,'reply-2')
    enqueue(1) // 旧网络帧
    let released = false
    setTimeout(()=>{released=true;release.resolve()},120)
    await enqueue(2)
    const next = scheduled.at(-1)
    const scheduledBeforeOldReturn = !released
    voice.endReplyAudio()
    await release.promise
    await new Promise(r=>setTimeout(r,0))
    await context.resume()
    const pcm = (await rendered).getChannelData(0)
    await new Promise(r=>setTimeout(r,10))
    const state = voice.playbackBudgetState()
    await voice.dispose()
    return {streaming,stallMs:120,scheduledBeforeOldReturn,nextScheduleMs:+next.scheduleMs.toFixed(3),
      scheduled:scheduled.length,oldBefore:pcm.subarray(0,cut).filter(v=>v>.1).length,
      oldAfter:pcm.subarray(cut).filter(v=>v>.1).length,
      nextSamples:pcm.filter(v=>v<-.1).length,cut,firstNext:pcm.findIndex(v=>v<-.1),
      pending:state.pending,errors:events.filter(([type])=>type==='tts:playback_error').length}
  }
  const chunks = await run(true,false)
  const turns = []
  for(let i=0;i<4;i++) for(const streaming of [true,false]) turns.push(await run(streaming,true))
  const times = turns.map(turn=>turn.nextScheduleMs).sort((a,b)=>a-b)
  const middle = times.length/2
  const medianMs = +((times[middle-1]+times[middle])/2).toFixed(3)
  const early = turns.filter(turn=>turn.scheduledBeforeOldReturn).length
  return {chunks,handoff:{medianMs,early,total:turns.length},turns}
}

app.whenReady().then(async()=>{
  const win = new BrowserWindow({show:false,webPreferences:{
    sandbox:true,contextIsolation:true,nodeIntegration:false,backgroundThrottling:false,
  }})
  try {
    const admission = compile('shell/src/shared/playback-admission.ts')
    const voice = compile('shell/src/renderer/src/composables/useVoiceInput.ts')
    await win.loadURL('data:text/html;charset=utf-8,offline')
    const timeout = setTimeout(()=>{console.error('离线播放探针超时'); app.exit(1)},25000)
    const result = await win.webContents.executeJavaScript(
      '('+probe.toString()+')('+JSON.stringify(admission)+','+JSON.stringify(voice)+')')
    clearTimeout(timeout)
    console.log(JSON.stringify({version:before?revision:'workspace',electron:process.versions.electron,...result},null,2))
    for(const turn of result.turns) {
      assert.equal(turn.oldAfter,0,'打断后仍有旧波形')
      assert.equal(turn.oldBefore,turn.streaming?turn.cut-882:0)
      assert.equal(turn.firstNext,turn.cut+882,'20ms 起播储备应保留')
      assert.equal(turn.nextSamples,17640,'新段应完整播放一次')
      assert.equal(turn.scheduled,turn.streaming?3:1)
      assert.equal(turn.errors,0)
      assert.equal(turn.pending,0)
      assert.equal(turn.scheduledBeforeOldReturn,!before,'新首段是否等待了旧解码结果')
    }
  } finally {
    win.destroy()
  }
}).then(()=>app.exit(0),error=>{console.error(error); app.exit(1)})
