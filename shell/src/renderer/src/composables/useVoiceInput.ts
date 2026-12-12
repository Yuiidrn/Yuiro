import micCaptureUrl from '../utils/micCapture.ts?worker&url'
import { MicFrames } from '../utils/micFrames'
import type { ListeningSample } from '../avatar/listeningReaction'
import { ref } from 'vue'
import { PlaybackAdmission } from '../../../shared/playback-admission'
import type { AudioInputState, SpeechPlaybackIdentity, SpeechPlaybackReceipt, VoiceInterrupted } from '../../../shared/engine-protocol'
import { describeMicError, useAudioDevices } from './useAudioDevices'

/**
 * Voice input via mic → WS /ws/audio → engine voice pipeline.
 *
 * - 采音：getUserMedia (mono, AEC, noiseSuppression) → AudioWorklet（兼容 ScriptProcessor）
 *   → 线性重采样到 16kHz int16 → 裸二进制帧发 /ws/audio
 * - 下行：接收引擎全链路事件（vad:state / asr:* / llm:* / tts:*），维护
 *   pipelineState 供 UI 显示反馈；tts:audio → 播放 + 画布按播放时钟采样口型。
 *
 * S53：除引擎事件外，本模块还会**本地合成**一个 `tts:playback_end` 事件 ——
 * 引擎的 `tts:end` 只代表音频段已下发完，不代表已播完；气泡/口型之类的 UI
 * 需要"真的播完"这个时刻，所以由播放队列（`drainPlayQueue` 的最后一段 onended）
 * 在这里判定并发出去。打断路径不发它（由 `tts:interrupted` 收尾）。
 *
 * @param onEvent 可选回调：转发引擎链路事件 + 上述本地合成事件（type + payload）。
 */
export function useVoiceInput(onEvent?: (type: string, payload: Record<string, unknown>) => void) {
  // Canvas自行采样音频图时钟，避免额外的逐帧ref更新重绘整个聊天界面。
  const playbackClock=()=>audioCtx?.currentTime??0
  // 排队、缓冲与running的音频图均不等于此刻有音源在播放。
  const playbackActive=(now=playbackClock()):boolean=>{
    if(audioCtx?.state!=='running')return false
    if(streamEntries.length)return streamEntries.some(entry=>entry.start<=now&&entry.end>now)
    return !!currentSource&&mouthVolumes.length>0&&now>=mouthStart&&now<mouthStart+(currentSource.buffer?.duration??0)
  }
  const speaking = ref(false)
  let disposed=false,closingAudio:Promise<void>|null=null
  const inputLevel = ref(0)
  /**
   * 是否有**回合正在进行**（识别 → LLM → TTS 播放）。
   *
   * 为什么不能复用 `pipelineState`：它那一格 `llm` 只会被 `llm:start` / `llm:text`
   * 写入、**从不复位**，拿它判断"她还在说吗"永远为真（每条消息都会空打断一次）。
   * 这里用事件驱动一个明确的布尔：`asr:start` 置真；
   * `tts:end` / `tts:interrupted` / `asr:error` 置假 —— 语义单一、可靠。
   *
   * 用途：文字链路**发新消息即打断旧回合**（改口），见 App.vue 的 `sendText`。
   */
  const turnBusy = ref(false)

  /**
   * 插话打断开关（引擎配置 `vad.barge_in_enabled` 的前端镜像，**默认关**）。
   *
   * ⚠ 它管的**不只是引擎**：关闭时，她说话期间**话筒要静默** —— 不上行、
   * 不识别、不排队（见 `onaudioprocess` 里的门控）。用户明确要的效果是
   * "屏蔽桌宠说话时的收音和请求"，而不只是"引擎侧不打断"。
   */
  const bargeInEnabled = ref(false)

  // （不用字符串比较 `pipelineState.tts` 判"她在说"：那既晚又脆，
  //   改文案就会失效。改用事件驱动的 `turnBusy` —— 从 asr:start 到 tts:end
  //   全程为真，正好与引擎侧提前置位的 `_speaking` 对齐。）

  /** 从引擎配置读真实状态（单一真相源：聊天坞图标与调试台卡片是同一个开关）。 */
  let bargeRead=0
  async function loadBargeIn(): Promise<void> {
    const request=++bargeRead,role=localStorage.getItem('yuiro-active-character')||'hiyori'
    try {
      const secret=await window.yuiro?.getEngineSecret?.()||''
      const res = await fetch(`${ENGINE_API}/config`,{headers:{'x-yuiro-secret':secret,'x-yuiro-character':role}})
      if(!res.ok)return
      const data = await res.json()
      // 段名两种都试：FIELD_META 里叫 `vad`，config.toml 表名是 `hard_of_hearing`
      const sec = (data?.sections ?? {}) as Record<string, { barge_in_enabled?: boolean }>
      const v = sec.vad?.barge_in_enabled ?? sec.hard_of_hearing?.barge_in_enabled
      if (!disposed&&request===bargeRead&&role===(localStorage.getItem('yuiro-active-character')||'hiyori')&&typeof v === 'boolean') bargeInEnabled.value = v
    } catch {
      /* 引擎未起：保持原状，不臆测 */
    }
  }
  // 兼容只读诊断。画布直接采样，不通过 Vue 逐帧通知聊天界面。
  const mouthOpen = {get value(){return sampleMouth()}}
  // 引擎语音管线冷启动状态（pipeline:state 事件驱动）
  const engineReady = ref(false)
  let engineLoadFailed = false
  let resolveEngineWait: ((result: 'ready' | 'error' | 'timeout' | 'cancelled') => void) | undefined
  const pipelineLoading = ref(false)
  const loadingStage = ref('')
  const loadingProgress = ref(0)
  // 链路状态（供 UI 反馈）：vad / asr / llm / tts
  // 初始值统一为中文"空闲"，与 App.vue 模板判断 pipelineState.tts !== '空闲' 一致，
  // 避免首次开启语音时 TTS 默认闪烁 + 显示英文 idle 文本。
  const pipelineState = ref<{
    vad: string
    asr: string
    llm: string
    tts: string
  }>({ vad: '空闲', asr: '空闲', llm: '空闲', tts: '空闲' })

  let audioCtx: AudioContext | null = null
  let resettingOutput:Promise<void>|null=null
  let mediaStream: MediaStream | null = null
  let sourceNode: MediaStreamAudioSourceNode | null = null
  let processor: ScriptProcessorNode | null = null
  let capture: AudioWorkletNode | null = null
  let captureContext: AudioContext | null = null
  let captureReady: Promise<void> | null = null
  let listening: ListeningSample | undefined
  let vadGeneration = -1
  let vadTurn = 0
  let speechId: string | undefined
  let resumeAfter: number | undefined
  // 半双工结束时可能仍有采音线程消息在路上。只允许边界之后的样本上行。
  let mutedThrough = -Infinity
  function closeMutedInterval() {
    if (speaking.value && !bargeInEnabled.value && audioCtx) mutedThrough = audioCtx.currentTime
  }
  function releaseTurn() {
    if (turnBusy.value) closeMutedInterval()
    turnBusy.value = false
  }
  function endListening() {
    vadGeneration = -1
    speechId = undefined
    listening = undefined
    resumeAfter = undefined
  }
  const listeningSample = () => speaking.value && vadGeneration === audioGeneration &&
    audioCtx?.state === 'running' && !turnBusy.value && !pendingSegments && !playbackActive() ? listening : undefined
  let silentSink: GainNode | null = null
  let ws: WebSocket | null = null
  let mouthStart = 0
  let mouthVolumes: number[] = []
  let mouthSliceMs = 20
  // TTS 有序播放队列：后端可能按句流式回传多个 tts:audio 段，
  // 必须 FIFO 串行播放（decodeAudioData 异步，先解码完的段会先 start 导致乱序/重叠）。
  type SentenceAnchor={session_id:string;generation:number;sentence_index:number;sentence_start:true;sentence_emotion?:string;sentence_text?:string;reply_request_id?:string}
  type PlayItem={wav:string;sampleRate:number;sliceMs:number;volumes:number[];identity?:SpeechPlaybackIdentity;streaming?:boolean;streamId?:string;sessionId?:unknown;generation?:unknown;sentenceAnchor?:SentenceAnchor;replyRequest?:string}
  let playQueue:PlayItem[]=[]
  let playbackReplyRequest=''
  const maxQueuedBytes=16*1024*1024
  const maxDecodeAheadSeconds=2
  const decodeWake=new Set<()=>void>()
  let queuePeakBytes=0, underrunCount=0, underrunGapMs=0
  function bufferedBytes():number {
    return playQueue.reduce((n,item)=>n+item.wav.length*2+item.volumes.length*8,0)
  }
  const playbackAdmission = new PlaybackAdmission()
  type StreamEntry=PlayItem&{source:AudioBufferSourceNode;start:number;end:number;started:boolean;epoch:number;leftRms?:number;rightRms?:number}
  let streamEntries:StreamEntry[]=[]
  let streamCursor=0,streamStartTimer:ReturnType<typeof setTimeout>|undefined
  let streamLastEnd=0
  let streamNeedsRebuffer=false
  let streamGroup=''
  let streamRebufferTarget=.96
  let rebufferWake:(()=>void)|undefined
  function queuedStreamSeconds():number {
    let duration=0
    for(const item of playQueue){
      if(!item.streaming)break
      duration+=item.volumes.length*item.sliceMs/1000
    }
    return duration
  }
  function wakeRebuffer(force=false):void {
    if(force||engineSentAll||queuedStreamSeconds()>=streamRebufferTarget)rebufferWake?.()
  }
  async function waitForRebuffer():Promise<void> {
    if(!streamNeedsRebuffer||engineSentAll||queuedStreamSeconds()>=streamRebufferTarget)return
    // 已经断供时积累约2–4块再续读；单块尾句或故障不能无限等后继。
    await new Promise<void>(resolve=>{
      const timer=setTimeout(done,1500)
      function done():void {
        clearTimeout(timer)
        if(rebufferWake===done)rebufferWake=undefined
        resolve()
      }
      rebufferWake=done
      emit('tts:playback_buffering',{})
    })
  }
  const streamWaiters:Array<()=>void>=[]
  function notifyStreamStart(entry:StreamEntry):void {
    if(entry.started||entry.epoch!==playbackEpoch)return
    entry.started=true
    emit('tts:playback_start',{reply_request_id:entry.replyRequest})
    if (entry.epoch !== playbackEpoch) return
    if(entry.sentenceAnchor)emit('tts:sentence_start',entry.sentenceAnchor)
    if (entry.epoch === playbackEpoch) playbackReceipt('audio:playback_started',entry.identity)
  }
  function tickStreamStarts():void {
    streamStartTimer=undefined
    const now=audioCtx?.currentTime??0
    for(const entry of streamEntries)if(entry.start<=now)notifyStreamStart(entry)
    const next=streamEntries.find(entry=>!entry.started)
    if(next)streamStartTimer=setTimeout(tickStreamStarts,Math.max(4,Math.min(25,(next.start-now)*1000)))
  }
  // 已出队、尚未转交流式音源或尚未播完的整段。打断时立即交还占用。
  let currentPlaybackIdentity:SpeechPlaybackIdentity|undefined
  let voiceSessionId=''
  let audioGeneration=-1
  function playbackReceipt(type:SpeechPlaybackReceipt['type'],identity?:SpeechPlaybackIdentity):void {
    if(identity && ws?.readyState===WebSocket.OPEN)ws.send(JSON.stringify({type,...identity} satisfies SpeechPlaybackReceipt))
  }
  let playbackEpoch = 0
  let drainingEpoch: number | undefined
  // S03：当前正在播放的 source 与唤醒回调 —— 打断时立即停播（本地操作，不等引擎）
  let currentSource: AudioBufferSourceNode | null = null
  let currentPlayResolve: (() => void) | null = null

  /**
   * S53：判断"她这一轮真的说完（播完）了"所需的两个信号。
   *
   * 为什么不能直接用引擎的 `tts:end`：它只代表**音频段已经全部下发给前端**
   * （引擎把 `tts:audio` 发完就收了），此时本地队列可能还在播好几秒。
   * 所以必须"引擎说再无新段" + "本地队列播空"同时成立，才算播完。
   */
  let engineSentAll = false   // 引擎已声明不再有新段（tts:end / tts:reply_end）
  let pendingSegments = 0     // 已入队但尚未播完的段数（含正在播的那段）
  // 本轮是否**真正入队过音频**（有声）。区分"播完收气泡"与"压根没音频→退回字数估算"：
  // 统一 TTS 开关关闭 / 合成失败时没有任何音频，此时不该发 `tts:playback_end`
  // （否则气泡会在 tts:end 后 ~200ms 就消失，用户根本来不及看），应留给宽限期兜底。
  let playedThisTurn = false

  /** 播完时向 UI 发一次本地事件（气泡据此收尾）；打断路径不经过这里。 */
  function maybeEmitPlaybackEnd(): void {
    if (!pendingSegments && playedThisTurn) closeMutedInterval()
    if (!engineSentAll || pendingSegments > 0) return
    engineSentAll = false  // 只发一次
    const request = playbackReplyRequest
    playbackReplyRequest = ''
    if (!playedThisTurn) {
      // 空合成只结束等待表现；气泡仍按字数估算，不能伪装成“播完”。
      emit('tts:playback_empty', {reply_request_id:request})
      return
    }
    playedThisTurn = false
    emit('tts:playback_end', {reply_request_id:request})
  }

  // S51：录音设备的检测 / 切换（与日记窗口、调试台共用同一份选择）
  const { openStream } = useAudioDevices()

  /** 默认引擎地址：与壳层其他部分一致（localhost-only）。 */
  const DEFAULT_WS = 'ws://127.0.0.1:8200/ws/audio'
  /** 引擎 HTTP API 前缀（读"插话打断"开关的配置用）。 */
  const ENGINE_API = 'http://127.0.0.1:8200/api'
  const WS_CONNECT_TIMEOUT_MS = 5000

  function emit(type: string, payload: Record<string, unknown>): void {
    onEvent?.(type, payload)
  }

  /** 等待后端状态事件。模型加载期间保留播放，采音在就绪后启动。 */
  function waitEngineReady() {
    if (engineReady.value) return Promise.resolve('ready')
    if (engineLoadFailed) return Promise.resolve('error')
    resolveEngineWait?.('cancelled')
    return new Promise<'ready' | 'error' | 'timeout' | 'cancelled'>((resolve) => {
      // 独立模型 Worker 的启动预算为 90 秒，另留进程回收和状态投递时间。
      const timer = setTimeout(() => finish('timeout'), 100000)
      const finish = (result: 'ready' | 'error' | 'timeout' | 'cancelled') => {
        clearTimeout(timer)
        resolveEngineWait = undefined
        resolve(result)
      }
      resolveEngineWait = finish
    })
  }

  // 每张音频图只装载一次。音频线程把完整窗口移交给这里，不持有 WS 和会话。
  async function connectCapture(context: AudioContext, epoch: number) {
    const socket = ws
    mutedThrough = -Infinity
    const receive = (pcm:Int16Array, level:number, clock:number) => {
      if (epoch !== inputEpoch || ws !== socket || socket?.readyState !== WebSocket.OPEN ||
          !speaking.value || disposed) return
      inputLevel.value = level
      const playing = playbackActive() || pendingSegments>0
      if (!bargeInEnabled.value && (turnBusy.value || playing)) {
        endListening()
        return
      }
      if (clock <= mutedThrough) return
      if (clock - mutedThrough < .032) {
        // 保住刚开口的部分，不整帧丢弃。跨界帧不用于点头。
        pcm.fill(0, 0, Math.ceil((.032 - (clock - mutedThrough)) * 16000))
        socket.send(pcm.buffer)
        listening = undefined
        return
      }
      socket.send(pcm.buffer)
      // 不重放主线程阻塞期间积压的动作。WS 保持原始采样顺序。
      if (vadGeneration >= 0 && vadGeneration === audioGeneration && !playing && !turnBusy.value) {
        const age = Math.max(0, context.currentTime - clock)
        if (resumeAfter !== undefined) {
          if (clock < resumeAfter || age >= .12) return
          resumeAfter = undefined
          emit('vad:state', {state:'active', generation:audioGeneration, input_id:epoch})
        }
        listening = age < .12 ? {turn:vadTurn, at:performance.now()-age*1000, level,
          scope:speechId ? {speech_id:speechId,generation:audioGeneration} : undefined} : undefined
      }
    }
    let node: AudioNode | undefined
    if (context.audioWorklet && typeof AudioWorkletNode !== 'undefined') {
      try {
        if (captureContext !== context || !captureReady) {
          captureContext = context
          captureReady = context.audioWorklet.addModule(micCaptureUrl)
        }
        await captureReady
        checkInputEpoch(epoch)
        const worklet = new AudioWorkletNode(context, 'yuiro-mic', {
          channelCount:1, channelCountMode:'explicit', numberOfInputs:1, numberOfOutputs:0,
        })
        worklet.port.onmessage = ({data}) => receive(data.pcm, data.level, data.clock)
        worklet.onprocessorerror = () => {
          if (capture !== worklet || epoch !== inputEpoch) return
          console.error('[voice] 采音线程异常，释放麦克风')
          void stop()
          emit('mic:error', {})
        }
        capture = worklet
        node = worklet
      } catch {
        checkInputEpoch(epoch)
        captureReady = null
        console.warn('[voice] 独立采音线程不可用，启用兼容采音')
      }
    }
    if (!node) {
      const frames = new MicFrames(context.sampleRate)
      processor = context.createScriptProcessor(1024, 1, 1)
      processor.onaudioprocess = ({inputBuffer}) => {
        if (epoch === inputEpoch) frames.push(inputBuffer.getChannelData(0),
          (pcm,level) => receive(pcm,level,context.currentTime))
      }
      silentSink = context.createGain()
      silentSink.gain.value = 0
      processor.connect(silentSink)
      silentSink.connect(context.destination)
      node = processor
    }
    sourceNode = context.createMediaStreamSource(mediaStream!)
    sourceNode.connect(node)
    console.log('[render][voice] 采音就绪',capture?'AudioWorklet':'ScriptProcessor',context.sampleRate,'→ 16k / 32ms')
  }

  function mouthLevel(rms:number):number {
    return Number.isFinite(rms)?Math.min(1,Math.max(0,rms*3)):0
  }

  // 同一帧的嘴、语句重音和头部使用同一个音频图时刻。无状态采样，掉帧后直接追上。
  function sampleMouth(now=playbackClock()):number {
    if(audioCtx?.state!=='running'||!Number.isFinite(now))return 0
    const active=streamEntries.find(entry=>entry.start<=now&&entry.end>now)
    if(!active&&(streamEntries.length||!currentSource||now<mouthStart||
      now>=mouthStart+(currentSource.buffer?.duration??0)))return 0
    const volumes=active?.volumes??mouthVolumes
    const slice=active?.sliceMs??mouthSliceMs
    if(!Number.isFinite(slice)||slice<=0||!volumes.length)return 0
    const position=(now-(active?.start??mouthStart))*1000/slice
    const i=Math.floor(position)
    if(i<0||i>=volumes.length)return 0
    // 以各片中点为控制点的二次 B 样条。只用已排期的相邻音量，不等下一块。
    const fraction=position-i
    const left=.5*(1-fraction)**2, right=.5*fraction**2
    const center=volumes[i]
    const prior=i>0?volumes[i-1]:active?.leftRms??center
    const next=i+1<volumes.length?volumes[i+1]:active?.rightRms??center
    return left*mouthLevel(prior)+(1-left-right)*mouthLevel(center)+right*mouthLevel(next)
  }

  async function ensureAudioCtxRunning(epoch?: number): Promise<void> {
    if(disposed)throw new Error('语音实例已释放')
    if(resettingOutput)await resettingOutput
    if(disposed)throw new Error('语音实例已释放')
    if (epoch !== undefined && epoch !== playbackEpoch) return
    if (!audioCtx) audioCtx = new AudioContext()
    if (audioCtx.state === 'suspended') await audioCtx.resume()
  }

  /** 把一段 tts:audio 入队（FIFO），由后台串行播放器严格按顺序播放。 */
  function enqueuePlay(wavBase64: string, sampleRate: number, sliceMs: number, volumes: number[],identity?:SpeechPlaybackIdentity,streaming=false,streamId='',turn?:{session_id?:unknown;generation?:unknown;sentence_index?:unknown;sentence_start?:unknown;sentence_emotion?:unknown;sentence_text?:unknown;reply_request_id?:unknown}): boolean {
    if (disposed || !wavBase64 || !playbackAdmission.accept(turn ?? identity)) {
      playbackReceipt('audio:playback_finished',identity)
      return false
    }
    if(typeof turn?.reply_request_id==='string'&&turn.reply_request_id)playbackReplyRequest=turn.reply_request_id
    if(streaming&&streamId&&streamId!==streamGroup){
      // 新句首块不受上一句的网络欠载惩罚，已有音频仍按原队列播完。
      streamGroup=streamId;streamLastEnd=0
      streamNeedsRebuffer=false;streamRebufferTarget=.96
      wakeRebuffer(true)
    }
    if(bufferedBytes()+wavBase64.length*2+volumes.length*8>maxQueuedBytes){
      stopPlayback()
      playbackReceipt('audio:playback_finished',identity)
      emit('tts:playback_error',{reason:'audio-buffer-budget'})
      return false
    }
    const info=turn ?? identity
    const sentenceAnchor=turn?.sentence_start===true && typeof info?.session_id==='string'
      && Number.isSafeInteger(info.generation) && Number.isSafeInteger(turn.sentence_index)
      && Number(turn.sentence_index)>=0
      ? {session_id:info.session_id,generation:Number(info.generation),sentence_index:Number(turn.sentence_index),sentence_start:true as const,
          ...(typeof turn.sentence_emotion==='string'?{sentence_emotion:turn.sentence_emotion}:{}),
          ...(typeof turn.sentence_text==='string'?{sentence_text:turn.sentence_text.slice(0,1600)}:{}),
          ...(typeof turn.reply_request_id==='string'?{reply_request_id:turn.reply_request_id}:{})}:undefined
    playQueue.push({ wav: wavBase64, sampleRate, sliceMs, volumes,identity,streaming,sentenceAnchor,
      streamId,sessionId:info?.session_id,generation:info?.generation,
      replyRequest:typeof turn?.reply_request_id==='string'?turn.reply_request_id:undefined })
    queuePeakBytes=Math.max(queuePeakBytes,bufferedBytes())
    pendingSegments++
    playedThisTurn = true
    // 先登记占用，确保同步 UI 事件里的停播也能清掉这一段。
    const epoch = playbackEpoch
    if(sentenceAnchor)emit('tts:sentence_judgment',sentenceAnchor)
    if (epoch !== playbackEpoch) return false
    wakeRebuffer()
    void drainPlayQueue()
    return epoch === playbackEpoch
  }

  /** 每代一个消费者。Web Audio 的解码无法中止，打断后的新回合无需等旧 Promise。 */
  async function drainPlayQueue(): Promise<void> {
    const epoch = playbackEpoch
    if (drainingEpoch === epoch) return
    if (drainingEpoch !== undefined) console.log('[voice] 播放器已接管新回合，旧回调将丢弃')
    drainingEpoch = epoch
    try {
      while (epoch === playbackEpoch && playQueue.length > 0) {
        if(playQueue[0].streaming&&streamNeedsRebuffer){
          await waitForRebuffer()
          if (epoch !== playbackEpoch) return
          streamNeedsRebuffer=false
          if(!playQueue.length)break
        }
        const item = playQueue.shift()!
        currentPlaybackIdentity = item.identity
        if(item.streaming)await scheduleStream(item)
        else {
          if(streamEntries.length)await new Promise<void>(resolve=>streamWaiters.push(resolve))
          if (epoch !== playbackEpoch) return
          await playOne(item.wav,item.sampleRate,item.sliceMs,item.volumes,item.identity,item.sentenceAnchor,item.replyRequest)
        }
      }
    } finally {
      if (drainingEpoch === epoch) drainingEpoch = undefined
    }
  }

  /** 避免在渲染线程为每个字节调用回调。独占的 ArrayBuffer 可直接交给解码器。 */
  function wavBuffer(base64: string): ArrayBuffer {
    const bin = atob(base64)
    const bytes = new Uint8Array(bin.length)
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i)
    return bytes.buffer
  }

  /** 提前解码并在音频图时钟连续排期，避免每480ms等待onended后再解码造成缝隙。 */
  async function scheduleStream(item:PlayItem):Promise<void> {
    const epoch=playbackEpoch
    let scheduled=false
    try {
      await ensureAudioCtxRunning(epoch)
      if(epoch!==playbackEpoch)return
      // 最多提前解码约2秒；压缩音频留在有界队列，停播立即唤醒等待者。
      while(streamCursor-audioCtx!.currentTime>maxDecodeAheadSeconds){
        await new Promise<void>(resolve=>{
          const done=():void=>{clearTimeout(timer);decodeWake.delete(done);resolve()}
          const timer=setTimeout(done,25)
          decodeWake.add(done)
        })
        if(epoch!==playbackEpoch)return
      }
      const buffer = await audioCtx!.decodeAudioData(wavBuffer(item.wav))
      if(epoch!==playbackEpoch)return
      const source=audioCtx!.createBufferSource()
      source.buffer=buffer;source.connect(audioCtx!.destination)
      const start=Math.max(streamCursor,audioCtx!.currentTime+.02)
      // 仅记录音频图上的供给缺口，不将网络首块时间误称为实际首音。
      if(streamLastEnd>0&&start-streamLastEnd>.03){
        const gapMs=Math.round((start-streamLastEnd)*1000)
        underrunCount++;underrunGapMs+=gapMs
        console.warn('[voice] 流式音频缓冲欠载 gap_ms='+gapMs)
        emit('tts:playback_underrun',{gap_ms:gapMs})
        if (epoch !== playbackEpoch) return
        streamRebufferTarget=Math.min(1.92,streamRebufferTarget+.48)
      }
      const entry:StreamEntry={...item,source,start,end:start+buffer.duration,started:false,epoch}
      source.onended=()=>{
        if(epoch!==playbackEpoch)return
        if((audioCtx?.currentTime??0)>=entry.start)notifyStreamStart(entry)
        if (epoch !== playbackEpoch) return
        playbackReceipt('audio:playback_finished',entry.identity)
        streamEntries=streamEntries.filter(x=>x!==entry)
        pendingSegments=Math.max(0,pendingSegments-1)
        if(currentSource===source)currentSource=null
        if(!streamEntries.length){
          streamCursor=0
          if(!engineSentAll){
            streamNeedsRebuffer=true
            emit('tts:playback_buffering',{})
          }
          for(const resolve of streamWaiters.splice(0))resolve()
        }
        maybeEmitPlaybackEnd()
      }
      source.start(start)
      scheduled=true
      currentPlaybackIdentity = undefined // 后续由 streamEntries 持有并归还
      // 只跨同一流内连续、完整的切片。端点各复制一个数，已结束的音源可立即回收。
      const prior=streamEntries.at(-1)
      if(prior&&prior.end===entry.start&&prior.streamId===entry.streamId&&!entry.sentenceAnchor
        &&prior.sessionId===entry.sessionId&&prior.generation===entry.generation
        &&prior.replyRequest===entry.replyRequest
        &&prior.sliceMs===entry.sliceMs&&prior.volumes.length&&entry.volumes.length
        &&Math.abs((prior.end-prior.start)*1000-prior.volumes.length*prior.sliceMs)<.1){
        prior.rightRms=entry.volumes[0]
        entry.leftRms=prior.volumes.at(-1)
      }
      streamCursor=entry.end;streamLastEnd=entry.end;streamEntries.push(entry);currentSource=source
      if(!streamStartTimer)tickStreamStarts()
    } catch {
      if (epoch === playbackEpoch) emit('tts:playback_error',{reason:'stream-decode-or-schedule'})
    } finally {
      if (!scheduled && epoch === playbackEpoch) {
        currentPlaybackIdentity = undefined
        playbackReceipt('audio:playback_finished',item.identity)
        pendingSegments=Math.max(0,pendingSegments-1)
        maybeEmitPlaybackEnd()
      }
    }
  }

  /** 播放单段（await 到该段自然结束再返回，保证串行）。 */
  async function playOne(wavBase64: string, sampleRate: number, sliceMs: number, volumes: number[],identity?:SpeechPlaybackIdentity,sentenceAnchor?:SentenceAnchor,replyRequest?:string): Promise<void> {
    const epoch = playbackEpoch
    try {
      await ensureAudioCtxRunning(epoch)
      if (epoch !== playbackEpoch) return
      const buffer = await audioCtx!.decodeAudioData(wavBuffer(wavBase64))
      if (epoch !== playbackEpoch) return
      const src = audioCtx!.createBufferSource()
      src.buffer = buffer
      src.connect(audioCtx!.destination)
      // 口型驱动：按播放进度取 RMS 音量片（仅作用于当前段）
      mouthVolumes = volumes
      mouthSliceMs = sliceMs || 20
      mouthStart = audioCtx!.currentTime+.02
      await new Promise<void>((resolve) => {
        currentSource = src
        const startAt=mouthStart
        let anchorTimer:ReturnType<typeof setTimeout>|undefined
        currentPlayResolve = () => {
          if (anchorTimer !== undefined) clearTimeout(anchorTimer)
          resolve()
        }
        let anchorSent=false
        const notifyAnchor=():void=>{
          if(epoch!==playbackEpoch||!sentenceAnchor||anchorSent)return
          if((audioCtx?.currentTime??0)>=startAt){anchorSent=true;emit('tts:sentence_start',sentenceAnchor);return}
          anchorTimer=setTimeout(notifyAnchor,20)
        }
        src.onended = () => {
          if(anchorTimer)clearTimeout(anchorTimer)
          if(epoch===playbackEpoch&&sentenceAnchor&&(audioCtx?.currentTime??0)>=startAt)notifyAnchor()
          if (epoch === playbackEpoch) mouthVolumes=[]
          resolve()
        }
        src.start(startAt)
        emit('tts:playback_start', {reply_request_id:replyRequest})
        if(sentenceAnchor)notifyAnchor()
        if (epoch !== playbackEpoch) return
        // S01：真正开始出声时回执（端到端 TTFA 观测点；引擎按 session 关联 trace）
        if (ws && ws.readyState === WebSocket.OPEN) {
          if(identity)playbackReceipt('audio:playback_started',identity)
          else ws.send(JSON.stringify({ type: 'audio:playback_started' }))
        }
      })
      if (epoch === playbackEpoch) {
        currentSource = null
        currentPlayResolve = null
      }
    } catch {
      if (epoch === playbackEpoch) mouthVolumes=[]
    } finally {
      // S53：这一段（含解码失败）结束 → 计数减一；若引擎已说"没有更多段"，
      // 此刻就是"她真的说完了"的瞬间（气泡据此收尾）。
      if (epoch === playbackEpoch) {
        currentPlaybackIdentity = undefined
        playbackReceipt('audio:playback_finished',identity)
        pendingSegments = Math.max(0, pendingSegments - 1)
        maybeEmitPlaybackEnd()
      }
    }
  }

  /** S03：barge-in 立即停播 —— 清空队列 + 停止当前段 + 停口型（本地操作，不等引擎）。 */
  function stopPlayback(): void {
    if (pendingSegments) closeMutedInterval()
    playbackAdmission.cancel()
    const cancelledReplyRequest=playbackReplyRequest
    playbackReplyRequest=''
    playbackEpoch++
    for(const wake of [...decodeWake])wake()
    wakeRebuffer(true)
    streamNeedsRebuffer=false;streamRebufferTarget=.96
    streamGroup=''
    if(streamStartTimer)clearTimeout(streamStartTimer)
    streamStartTimer=undefined
    if(streamEntries.some(entry=>entry.source===currentSource))currentSource=null
    for(const entry of streamEntries){
      entry.source.onended=null
      try{entry.source.stop()}catch{/* 取消尚未出声的排期也必须停止。 */}
    }
    const src = currentSource
    if (src) {
      src.onended = null
      try { src.stop() } catch { /* 尚未 start 或已停止 */ }
      currentSource = null
    }
    if (currentPlayResolve) {
      const resolve = currentPlayResolve
      currentPlayResolve = null
      resolve()  // 唤醒 playOne，让 drainPlayQueue 继续（队列已清空 → 直接退出）
    }
    mouthVolumes=[]
    // 先停所有音源和口型，避免队列较长时等逐条 WS 回执才静音。
    for (const entry of streamEntries) playbackReceipt('audio:playback_finished',entry.identity)
    streamEntries=[];streamCursor=0;streamLastEnd=0
    for(const resolve of streamWaiters.splice(0))resolve()
    playbackReceipt('audio:playback_finished',currentPlaybackIdentity)
    currentPlaybackIdentity=undefined
    for(const item of playQueue)playbackReceipt('audio:playback_finished',item.identity)
    playQueue.length = 0
    // S53：被打断不算"播完"——清掉两个信号，避免气泡把打断误当成正常收尾
    // （打断的收尾由 App.vue 的 tts:interrupted 分支立即处理）。
    engineSentAll = false
    pendingSegments = 0
    playedThisTurn = false
    emit('tts:playback_cancelled', {reply_request_id:cancelledReplyRequest})
  }

  /**
   * 文字回复 TTS 的**回合开始**（chat:assistant 且开关开启时调用）：
   * 复位"是否出过声 / 引擎是否已发完"，让本轮回复的播放收尾判定独立于上一轮。
   */
  function beginReplyPlayback(resetAdmission = false, request = ''): void {
    playbackReplyRequest = request
    if (resetAdmission) playbackAdmission.reset()
    engineSentAll = false
    playedThisTurn = false
    streamLastEnd=0
    streamNeedsRebuffer=false;streamRebufferTarget=.96
    emit('tts:playback_waiting', {})
  }

  function resetPlaybackSession(): void {
    stopPlayback()  // 旧解码/排期先作废，再接受权威新连接的低generation。
    playbackAdmission.reset()
    // 无采音时在权威会话交接释放旧音频图，避免跨角色复用已停顿的设备时钟。
    // 普通stop/回合切换不关闭，开麦时也不能切断同一Context上的输入节点。
    endListening()
    if(audioCtx&&!mediaStream&&!processor&&!capture){
      const previous=audioCtx
      audioCtx=null
      captureContext=null;captureReady=null
      const closing=previous.close().catch(()=>console.warn('[voice] 旧会话音频图关闭失败'))
      resettingOutput=closing
      void closing.then(()=>{if(resettingOutput===closing)resettingOutput=null})
    }
  }

  /** 把控制通道下发的 tts:reply_audio 入队播放（复用语音链路的同一条 FIFO 队列）。 */
  function enqueueReplyAudio(payload: {
    session_id?: unknown
    generation?: unknown
    wav?: unknown
    sample_rate?: unknown
    slice_ms?: unknown
    volumes?: unknown
    streaming?:unknown
    stream_id?:unknown
    sentence_index?:unknown
    sentence_start?:unknown
    sentence_emotion?:unknown;sentence_text?:unknown
    reply_request_id?:unknown
  }): void {
    const volumes = Array.isArray(payload.volumes) ? (payload.volumes as number[]) : []
    enqueuePlay(
      String(payload.wav ?? ''),
      Number(payload.sample_rate ?? 24000),
      Number(payload.slice_ms ?? 20),
      volumes,
      undefined,
      payload.streaming===true,
      typeof payload.stream_id==='string'?payload.stream_id:'',
      payload,
    )
  }

  /**
   * 文字回复 TTS 的**收尾**（tts:reply_end）：声明引擎不再有新段，返回"本轮是否真的
   * 出过声"。未出声（合成失败/开关中途关）时由调用方退回"按字数估算收起气泡"。
   */
  function endReplyAudio(): boolean {
    const hadAudio = playedThisTurn
    engineSentAll = true
    wakeRebuffer(true)
    maybeEmitPlaybackEnd()
    return hadAudio
  }

  function handleServerMessage(msg: Record<string, unknown>): void {
    const type = String(msg.type ?? '')
    if(type==='vad:state'&&(!speaking.value ||
      (msg.input_id!==undefined && msg.input_id!==inputEpoch)))return
    if(type==='vad:state'||type.startsWith('asr:')||type.startsWith('llm:')||type.startsWith('tts:')){
      if(!voiceSessionId||msg.session_id!==voiceSessionId||
        msg.character_id!==localStorage.getItem('yuiro-active-character')||
        !Number.isInteger(msg.generation)||Number(msg.generation)<audioGeneration)return
      if(type!=='tts:audio')audioGeneration=Number(msg.generation)
    }
    switch (type) {
      case 'pipeline:state': {
        const state = String(msg.state ?? '')
        engineLoadFailed = state === 'error'
        loadingStage.value = String(msg.stage ?? '')
        loadingProgress.value = Number(msg.progress ?? 0)
        if (state === 'ready') {
          engineReady.value = true
          pipelineLoading.value = false
          resolveEngineWait?.('ready')
        } else if (state === 'loading' || state === 'init') {
          // init: 引擎刚启动/前端晚于 warmup 连上 → 也视为加载中，
          // 否则 engineReady 永远不会被置为 true（导致 60s 超时）
          engineReady.value = false
          pipelineLoading.value = true
        } else if (state === 'error') {
          engineReady.value = false
          pipelineLoading.value = false
          resolveEngineWait?.('error')
        }
        emit(type, msg)
        break
      }
      case 'vad:state': {
        const state = String(msg.state ?? '')
        endListening()
        if (state === 'active') {
          if (msg.input_id===inputEpoch && typeof msg.speech_id==='string' && msg.speech_id)
            speechId=msg.speech_id
          vadGeneration = audioGeneration
          vadTurn++
        }
        pipelineState.value.vad = state === 'active' ? '语音检测中' : '静音'
        emit(type, msg)
        break
      }
      case 'asr:start':
        endListening()
        pipelineState.value.asr = '识别中…'
        turnBusy.value = true
        // 新语音回合开始 → 复位"本轮是否出过声"（TTS 开关关闭时不会再有 tts:start 来复位）
        playedThisTurn = false
        emit(type, msg)
        break
      case 'asr:text':
        pipelineState.value.asr = String(msg.text ?? '')
        emit(type, msg)
        break
      case 'asr:error':
        pipelineState.value.asr = `识别失败: ${String(msg.message ?? '')}`
        releaseTurn()
        emit(type, msg)
        break
      case 'asr:dropped': {
        // ★ 引擎在这些**早退分支**（音频过短 / 空转写 / 判为噪音）不会有任何后续事件。
        //   不收尾的话 UI 会一直停在"识别中…"（用户实测："总是卡住在识别中"）。
        const why = String(msg.reason ?? '')
        pipelineState.value.asr =
          why === 'noise' ? '没听清（判为噪音）' : '未识别到语音'
        releaseTurn()
        emit(type, msg)
        break
      }
      case 'llm:start':
        pipelineState.value.llm = 'LLM 请求中…'
        emit(type, msg)
        break
      case 'llm:reset':
        stopPlayback()
        playbackAdmission.reset()
        emit(type,msg)
        break
      case 'llm:text':
        pipelineState.value.llm = String(msg.text ?? '')
        emit(type, msg)
        // 流式朗读可能早于最终文本；保持首段等待/缓冲，真正开声由播放器通知。
        if (pipelineState.value.tts === '合成中…' || pendingSegments > 0) emit('tts:playback_waiting', {})
        break
      case 'tts:start':
        streamLastEnd=0
        streamNeedsRebuffer=false;streamRebufferTarget=.96
        // fall through：与tts:synthesize共用既有回合状态初始化。
      case 'tts:synthesize':
        pipelineState.value.tts = '合成中…'
        // S53：新一轮开始 → 重新计"引擎是否已说再无新段"，并复位"本轮是否出过声"
        engineSentAll = false
        playedThisTurn = false
        emit(type, msg)
        break
      case 'tts:ready':
        pipelineState.value.tts = Number(msg.failed_sentences)>0 ? '部分失败，播放中' : '播放中'
        emit(type, msg)
        break
      case 'tts:end':
        pipelineState.value.tts = '空闲'
        releaseTurn()
        // S53：引擎侧已把音频段**发完**（不是播完）。若本地队列此刻已播空
        // （常见：段少/合成快），立即算播完；否则等最后一段 onended 时再发。
        engineSentAll = true
        wakeRebuffer(true)
        maybeEmitPlaybackEnd()
        emit(type, msg)
        break
      case 'tts:interrupted': {
        const notice = msg as Partial<VoiceInterrupted>
        const interruptedSpeech = speechId
        const resume = notice.recording===true && notice.input_id===inputEpoch &&
          speaking.value && bargeInEnabled.value && vadGeneration>=0
        endListening()
        // S03：引擎确认打断 —— 立即停播（清队列 + 停当前段 + 停口型）
        pipelineState.value.tts = '已打断'
        releaseTurn()
        stopPlayback()
        emit(type, msg)
        // 引擎确认保留了打断用的新一句。旧帧和正在组装的半帧均不得参与新动作。
        if (resume && audioCtx && notice.input_id===inputEpoch && speaking.value) {
          vadTurn++
          vadGeneration=audioGeneration
          speechId=interruptedSpeech
          resumeAfter=audioCtx.currentTime+.032
        }
        break
      }
      case 'tts:audio': {
        const identity:SpeechPlaybackIdentity={session_id:String(msg.session_id||''),
          character_id:String(msg.character_id||''),generation:Number(msg.generation),
          playback_id:String(msg.playback_id||'')}
        if(!identity.playback_id || identity.session_id!==voiceSessionId ||
          identity.character_id!==localStorage.getItem('yuiro-active-character') ||
          !Number.isInteger(identity.generation)||identity.generation<audioGeneration)return
        audioGeneration=identity.generation
        const volumes = Array.isArray(msg.volumes) ? (msg.volumes as number[]) : []
        const accepted = enqueuePlay(
          String(msg.wav ?? ''),
          Number(msg.sample_rate ?? 24000),
          Number(msg.slice_ms ?? 20),
          volumes,
          identity,
          msg.streaming===true,
          typeof msg.stream_id==='string'?msg.stream_id:'',
          msg,
        )
        // 被丢弃的迟到帧也不能重新把气泡标为有声。
        if (accepted) emit(type, msg)
        break
      }
      case 'approval:required': {
        // 系统操作审批（语音场景）：原生对话框 → 回传裁决
        emit(type, msg)
        void (async () => {
          const res = await window.yuiro?.requestApproval({
            approvalRequestId: String(msg.request_id ?? ''),
            tool: String(msg.tool ?? ''),
            summary: String(msg.summary ?? ''),
          })
          emit('approval:resolve', { request_id: msg.request_id, approved: res?.approved ?? false })
          if (ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
              type: 'approval:resolve',
              request_id: msg.request_id,
              approved: res?.approved ?? false,
            }))
          }
        })()
        break
      }
      default:
        emit(type, msg)
    }
  }

  let inputEpoch = 0
  function checkInputEpoch(epoch: number): void {
    if (epoch !== inputEpoch) throw new Error('语音启动已取消，请在当前角色下重新开启麦克风')
  }
  async function start(options?: { wsUrl?: string; sessionId?: string }): Promise<void> {
    if(disposed)throw new Error('语音实例已释放')
    if (speaking.value) return
    const epoch = ++inputEpoch
    if(voiceSessionId!==(options?.sessionId||'')){audioGeneration=-1;voiceSessionId=options?.sessionId||''}
    // 调试台可热改打断开关，不能沿用上次连接时的缓存继续屏蔽输入。
    await loadBargeIn()
    checkInputEpoch(epoch)
    // 带引擎 WS 鉴权密钥（?secret=），避免 4401 未授权断开
    let url = options?.wsUrl ?? DEFAULT_WS
    try {
      const secret = (await (window as any).yuiro?.getEngineSecret?.()) || ''
      if (secret && !url.includes('secret=')) {
        url = `${url}${url.includes('?') ? '&' : '?'}secret=${encodeURIComponent(secret)}`
      }
    } catch {
      // 取不到密钥则按无鉴权尝试
    }
    checkInputEpoch(epoch)
    // S02：带 ?session= 绑定同一 AgentSession（与 /ws/control 共享 history/generation）
    if (options?.sessionId && !url.includes('session=')) {
      url = `${url}${url.includes('?') ? '&' : '?'}session=${encodeURIComponent(options.sessionId)}`
    }
    // 建立 /ws/audio 连接（带超时，避免引擎不响应时永久挂起）
    if (!ws || ws.readyState === WebSocket.CLOSED) {
      ws = new WebSocket(url)
      const activeSocket = ws
      ws.binaryType = 'arraybuffer'
      ws.onmessage = (ev) => {
        if (ws !== activeSocket) return
        if (typeof ev.data !== 'string') return
        let msg: Record<string, unknown>
        try {
          msg = JSON.parse(ev.data)
        } catch {
          return
        }
        handleServerMessage(msg)
      }
      ws.onclose = (event) => {
        if (ws !== activeSocket) return
        if (event.code === 1012) stopPlayback()
        void stop() // 引擎断连后停止采音，避免保留无接收端的音频节点。
        engineReady.value = false
        emit('ws:closed', {})
        ws = null
      }
      await new Promise<void>((resolve, reject) => {
        if (!ws) return reject(new Error('ws not created'))
        const timer = setTimeout(() => {
          cleanup()
          reject(new Error('连接引擎 /ws/audio 超时（引擎是否已启动？）'))
        }, WS_CONNECT_TIMEOUT_MS)
        const onOpen = (): void => { cleanup(); resolve() }
        const onError = (): void => { cleanup(); reject(new Error('无法连接引擎 /ws/audio')) }
        const onClose = (ev: CloseEvent): void => {
          cleanup()
          reject(new Error(`语音通道被关闭 (${ev.code}${ev.reason ? `: ${ev.reason}` : ''})`))
        }
        const cleanup = (): void => {
          clearTimeout(timer)
          ws?.removeEventListener('open', onOpen)
          ws?.removeEventListener('error', onError)
          ws?.removeEventListener('close', onClose)
        }
        ws.addEventListener('open', onOpen)
        ws.addEventListener('error', onError)
        ws.addEventListener('close', onClose)
      })
    }
    checkInputEpoch(epoch)
    if (ws.readyState !== WebSocket.OPEN) {
      throw new Error('语音通道未就绪')
    }
    engineLoadFailed = false  // 新的开麦请求可以重试上一次失败。
    ws.send(JSON.stringify({ type: 'audio:input_state', active: true, input_id: epoch } satisfies AudioInputState))
    // 冷启动门控：引擎语音模型（SenseVoice/BGE-M3）未就绪前【不开麦】，
    // 避免加载期语音堆积成请求队列；等待期间由 pipeline:state 事件推进进度提示。
    if (!engineReady.value) {
      emit('mic:waiting', { stage: loadingStage.value })
      const readiness = await waitEngineReady()
      checkInputEpoch(epoch)
      if (readiness !== 'ready') {
        await stop()
        if (readiness === 'error') throw new Error('语音模型加载失败，请查看引擎日志后重试')
        throw new Error('语音引擎加载超时，请稍候再试')
      }
    }
    // 采音
    try {
      // 走共享的 openStream：使用**用户选定的麦克风**，设备不在时自动回退系统默认
      const opened = await openStream()
      if (epoch !== inputEpoch) {
        for (const track of opened.getTracks()) track.stop()
        checkInputEpoch(epoch)
      }
      mediaStream = opened
      console.log('[render][voice] 麦克风已开启，开始采音')
    } catch (e) {
      if (epoch === inputEpoch) await stop()
      const name = e instanceof Error ? e.name : 'unknown'
      console.error(`[render][voice] 打开麦克风失败 (${name}): ${describeMicError(e)}`)
      // 抛**可读**的错误：上层会把它显示给用户（气泡 / 日志），
      // 而 DOMException 的英文原文（如 OverconstrainedError）没人看得懂。
      throw new Error(describeMicError(e))
    }
    try {
      await ensureAudioCtxRunning()
      checkInputEpoch(epoch)
      await connectCapture(audioCtx!, epoch)
      checkInputEpoch(epoch)
    } catch (error) {
      if (epoch === inputEpoch) await stop()
      throw error
    }
    speaking.value = true
    emit('mic:start', {})
  }

  async function stop(): Promise<void> {
    inputEpoch++
    endListening()
    resolveEngineWait?.('cancelled')
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'audio:input_state', active: false } satisfies AudioInputState))
    }
    speaking.value = false
    inputLevel.value=0
    // 关闭采音不等于停止已经在播的回复；口型由播放生命周期负责。
    if(!currentSource)mouthVolumes=[]
    if (capture) {
      capture.port.onmessage = null
      capture.onprocessorerror = null
      capture.port.postMessage('stop')
      capture.port.close()
      capture.disconnect()
      capture = null
    }
    if (processor) {
      processor.onaudioprocess = null
      processor.disconnect()
      processor = null
    }
    if (sourceNode) {
      sourceNode.disconnect()
      sourceNode = null
    }
    if (silentSink) {
      silentSink.disconnect()
      silentSink = null
    }
    if (mediaStream) {
      for (const track of mediaStream.getTracks()) track.stop()
      mediaStream = null
    }
    emit('mic:stop', {})
  }

  function sendInterrupt(): void {
    if (ws && ws.readyState === WebSocket.OPEN) {
      ws.send(JSON.stringify({ type: 'interrupt' }))
      emit('interrupt:sent', {})
    }
  }

  function dispose(): Promise<void> {
    if(disposed)return closingAudio??Promise.resolve()
    disposed=true
    stopPlayback()
    void stop()
    const socket=ws
    ws = null
    socket?.close()
    const context=audioCtx
    audioCtx=null
    captureContext=null;captureReady=null
    const currentClosing=context&&context.state!=='closed'?context.close().catch(()=>{
      console.warn('[voice] 音频图关闭失败')
    }):Promise.resolve()
    closingAudio=Promise.all([currentClosing,resettingOutput]).then(()=>{})
    return closingAudio
  }

  function playbackBudgetState():Record<string,number> {
    return {queued_bytes:bufferedBytes(),queue_peak_bytes:queuePeakBytes,
      max_queued_bytes:maxQueuedBytes,scheduled:streamEntries.length,
      decode_ahead_seconds:Math.max(0,streamCursor-(audioCtx?.currentTime??0)),
      decode_waiters:decodeWake.size,pending:pendingSegments,
      underruns:underrunCount,underrun_gap_ms:underrunGapMs}
  }

  return {
    inputLevel,
    listeningSample,
    speaking,
    turnBusy,
    bargeInEnabled,
    loadBargeIn,
    mouthOpen,
    sampleMouth,
    playbackClock,
    playbackActive,
    pipelineState,
    engineReady,
    pipelineLoading,
    loadingStage,
    loadingProgress,
    start,
    stop,
    sendInterrupt,
    // 文字回复 TTS（控制通道 tts:reply_audio / tts:reply_end）的播放接入
    beginReplyPlayback,
    resetPlaybackSession,
    enqueueReplyAudio,
    endReplyAudio,
    stopPlayback,
    playbackBudgetState,
    dispose,
  }
}
