<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, ref, watch} from 'vue'
import {useLocalStorage} from '@vueuse/core'
import {ENGINE_DEBUG_BASE} from '@shared'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import {api} from '../api'

const props = defineProps<{role: string; revision: number; switching: boolean; modelPath?: string}>()
const canCapture = computed(() => !!props.role && !props.switching)
const preview = ref('')
const video = ref<HTMLVideoElement>()
const liveSource = ref('')
const camera = computed(() => liveSource.value === '摄像头')
const starting = ref(false)
const question = ref('画面里有什么？请说明你能确定的细节。')
const answer = ref('')
const error = ref('')
const status = ref('')
const busy = ref(false)
const sourceBusy = ref(false)
const windows = ref<{id: string; name: string}[]>([])
const selected = ref('')
const selectedReady = ref(false)
const destination = ref<{character_id: string; revision: number; host: string; model: string}>()
const fps = useLocalStorage('yuiro-vision-fps', 3)
const scene = ref<{label: string; stable: boolean; light: number; motion: number; ms: number}>()
let stream: MediaStream | undefined
let worker: Worker | undefined
let timer = 0
let observationTimeout = 0
let previewTimer = 0
let epoch = 0
let alive = true
let pending: AbortController | undefined

const faceStatus = ref<{ready:boolean; enrolled:boolean; wave_ready?:boolean; detail?:string}>()
const faceMode = ref<'enroll'|'observe'|''>('')
const faceGreeting = ref(false)
const legacyReturnAfter = useLocalStorage('yuiro-vision-return-after-s', 30)
const rolePrefs = useLocalStorage<Record<string, {returnAfter: number; caption: boolean; voice?: boolean}>>('yuiro-vision-role-v1', {})
const rolePref = computed(() => rolePrefs.value[props.role] ?? {returnAfter:legacyReturnAfter.value, caption:true, voice:false})
const returnAfter = computed({
  get: () => rolePref.value.returnAfter,
  set: (value: number) => {rolePrefs.value = {...rolePrefs.value, [props.role]: {...rolePref.value, returnAfter:value}}},
})
const greetingCaption = computed({
  get: () => rolePref.value.caption,
  set: (value: boolean) => {rolePrefs.value = {...rolePrefs.value, [props.role]: {...rolePref.value, caption:value}}},
})
const greetingVoice = computed({
  get: () => rolePref.value.voice === true,
  set: (value: boolean) => {rolePrefs.value = {...rolePrefs.value, [props.role]: {...rolePref.value, voice:value}}},
})
const observeWave = ref(false)
const waveUnavailable = ref(false)
const faceReport = ref('')
const waveReport = ref('')
const waveCopy: Record<string,string> = {waiting_face:'先看向镜头，确认本人', searching:'等待单手张掌',
  tracking:'已检测到手掌，请左右摆动', confirmed:'已确认挥手'}
const faceAttention = ref<{mode: 'shadow' | 'live'; event: 'return' | 'wave'; code: string; reason: string}>()
const facePlayback = ref<{phase:string; reason?:string; start_ms?:number}>()
const playbackCopy: Record<string,string> = {
  queued:'等待桌面播放', started:'Live2D 已起播', finished:'Live2D 播放完成', cancelled:'动作已取消',
  timeout:'桌面未返回起播回执', rejected:'桌面未播放', busy:'桌宠正在交互', song_busy:'歌曲演出中',
  model_unready:'模型正在加载', stale:'角色或请求已变化', no_motion:'模型缺少招呼动作或表情',
  desktop_offline:'桌宠未连接',
}
const demo = ref(false)
const demoStatus = ref('')
const demoCanvas = ref<InstanceType<typeof Live2DCanvas>>()
let demoEpoch = 0
let faceToken = ''
let faceTimer = 0
let faceEpoch = 0
let faceRequest: AbortController | undefined

async function faceApi(path:string, method='GET', token='', body?:Blob, signal?:AbortSignal) {
  const secret = await window.yuiro.getEngineSecret()
  const response = await fetch(ENGINE_DEBUG_BASE + '/api/vision/face/' + path, {
    method, signal:signal ?? AbortSignal.timeout(4500), body,
    headers:{'x-yuiro-secret':secret,'x-vision-lease':token},
  })
  const result = await response.json()
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : '本地人脸服务不可用')
  return result
}

function stopFace() {
  faceEpoch++
  faceRequest?.abort()
  faceRequest = undefined
  clearTimeout(faceTimer)
  faceMode.value = ''
  faceReport.value = ''
  waveReport.value = ''
  faceAttention.value = undefined
  facePlayback.value = undefined
  waveUnavailable.value = false
  const token = faceToken
  faceToken = ''
  if (token) void faceApi('lease','DELETE',token).catch(() => {})
}

async function refreshFace() {
  const stamp = epoch
  try {
    const result = await faceApi('status')
    if (stamp === epoch) faceStatus.value = result
  } catch (cause) {if (stamp === epoch) showError(cause)}
}

async function clearFace() {
  if (!window.confirm('删除当前角色的人脸模板？')) return
  stopFace()
  const stamp = epoch
  try {
    await faceApi('template?revision=' + props.revision,'DELETE')
    if (stamp === epoch) await refreshFace()
  } catch (cause) {if (stamp === epoch) showError(cause)}
}

async function startFace(mode:'enroll'|'observe') {
  if (!camera.value || faceMode.value) return
  if (mode === 'enroll' && !window.confirm('录入本人？请确保只有你在画面中。本机钥匙串只保存比对模板。')) return
  const stamp = ++faceEpoch
  faceMode.value = mode
  const useWave = mode === 'observe' && observeWave.value && faceStatus.value?.wave_ready === true
  faceReport.value = useWave ? '正在准备本地手势识别' : '正在建立本地识别会话'
  try {
    const controller = new AbortController()
    faceRequest = controller
    const params = new URLSearchParams({mode, revision: String(props.revision),
      greet: String(faceGreeting.value), caption: String(greetingCaption.value),
      return_after_s: String(returnAfter.value), wave: String(useWave), voice: String(greetingVoice.value)})
    const result = await faceApi('start?' + params, 'POST', '', undefined,
      AbortSignal.any([controller.signal, AbortSignal.timeout(useWave ? 16_000 : 4500)]))
    if (stamp !== faceEpoch) {
      void faceApi('lease','DELETE',result.token).catch(() => {})
      return
    }
    faceToken = result.token
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')!
    const sample = async () => {
      if (stamp !== faceEpoch) return
      const source = video.value
      if (!source?.videoWidth) {stopFace();error.value='摄像头画面尚未就绪';return}
      const scale = useWave && !waveUnavailable.value
        ? Math.min(1, 416 / source.videoWidth, 312 / source.videoHeight)
        : Math.min(1, 320 / source.videoWidth, 240 / source.videoHeight)
      const width = Math.max(1, Math.round(source.videoWidth * scale))
      const height = Math.max(1, Math.round(source.videoHeight * scale))
      if (canvas.width !== width || canvas.height !== height) {canvas.width=width;canvas.height=height}
      const start = performance.now()
      context.drawImage(source, 0, 0, width, height)
      try {
        const blob = await new Promise<Blob|null>(resolve => canvas.toBlob(resolve,'image/jpeg',.75))
        if (stamp !== faceEpoch) return
        if (!blob) throw new Error('相机帧编码失败')
        const controller = new AbortController()
        faceRequest = controller
        const data = await faceApi('frame','POST',faceToken,blob,
          AbortSignal.any([controller.signal,AbortSignal.timeout(4000)]))
        if (stamp !== faceEpoch) return
        const labels:Record<string,string> = {enrolled:'录入完成',absent:'画面无人脸',multiple:'多人入镜，暂停判断',
          quality:'请靠近并改善光照',unknown:'未确认本人',confirming:'正在复核',
          verified:'已确认本人',tracking:'在场跟踪',inconsistent:'样本不一致',visible:'检测到单人',
          busy:'正在处理上一帧', stale:'已丢弃过期画面'}
        const label = labels[data.state] || '正在观察'
        if (data.state === 'enrolled') {
          stopFace()
          faceReport.value = label
          await refreshFace()
          return
        }
        faceReport.value = [label, mode==='enroll' ? `${data.samples ?? 0}/3 样本` : '',
          data.score == null ? '' : `相似度 ${data.score.toFixed(2)}`,
          data.elapsed_ms == null ? '' : `推理 ${data.elapsed_ms} ms`].filter(Boolean).join(' · ')
        if (data.attention) {
          faceAttention.value = data.attention
          facePlayback.value = undefined
        }
        if (data.playback) facePlayback.value = data.playback
        if (mode === 'observe' && data.state === 'absent' && typeof data.absence_s === 'number')
          faceReport.value += ` · 离开 ${data.absence_s}s / ${returnAfter.value}s`
        if (data.wave_stage) waveReport.value = waveCopy[data.wave_stage] ?? ''
        if (data.wave_stage === 'tracking' && data.wave_sweeps > 0) waveReport.value += ` · ${data.wave_sweeps}/3 段`
        if (data.wave_unavailable) {waveUnavailable.value = true; waveReport.value = ''}
        const period = data.present
          ? useWave && !waveUnavailable.value ? 125 : 500
          : 200
        faceTimer = window.setTimeout(sample, Math.max(0,period-(performance.now()-start)))
      } catch (cause) {
        if (stamp === faceEpoch) {stopFace();showError(cause)}
      }
    }
    void sample()
  } catch (cause) {
    if (stamp === faceEpoch) {stopFace();showError(cause)}
  }
}

function stop() {
  epoch++
  demoEpoch++
  demo.value = false
  demoStatus.value = ''
  stopFace()
  faceGreeting.value = false
  observeWave.value = false
  void window.yuiro.visionRevoke().catch(() => {})
  selectedReady.value = false
  pending?.abort()
  pending = undefined
  busy.value = false
  starting.value = false
  sourceBusy.value = false
  window.clearTimeout(timer)
  window.clearTimeout(observationTimeout)
  window.clearTimeout(previewTimer)
  worker?.terminate()
  worker = undefined
  stream?.getTracks().forEach(track => track.stop())
  stream = undefined
  if (video.value) video.value.srcObject = null
  liveSource.value = ''
  preview.value = ''
  answer.value = ''
  destination.value = undefined
  windows.value = []
  selected.value = ''
  scene.value = undefined
  error.value = ''
  status.value = '已停止并清除本次画面'
}
function visibility() {
  if (document.hidden) stop()
}
function roleStorage(event: StorageEvent) {
  if (event.key === 'yuiro-active-character') stop()
}
document.addEventListener('visibilitychange', visibility)
window.addEventListener('pagehide', stop)
window.addEventListener('storage', roleStorage)
watch(() => [props.role, props.revision, props.switching], () => {
  stop()
  faceStatus.value = undefined
  if (canCapture.value) void refreshFace()
}, {flush:'sync', immediate:true})
onBeforeUnmount(() => {
  alive = false
  stop()
  document.removeEventListener('visibilitychange', visibility)
  window.removeEventListener('pagehide', stop)
  window.removeEventListener('storage', roleStorage)
})

function showError(cause: unknown) {
  const message = cause instanceof Error ? cause.message : '操作失败'
  error.value = message.includes('No handler registered')
    ? '视觉采集需要新版 Electron 主进程。请完全退出桌宠壳后重开。'
    : message
}
async function request(path: string, signal?: AbortSignal, body?: object) {
  const secret = await window.yuiro.getEngineSecret()
  const res = await fetch(ENGINE_DEBUG_BASE + '/api/vision/' + path, {
    signal, method: body ? 'POST' : 'GET',
    headers: {'x-yuiro-secret': secret, 'Content-Type': 'application/json'},
    body: body ? JSON.stringify(body) : undefined,
  })
  if (res.status === 404) throw new Error('当前引擎还没有视觉接口，请重新启动新版引擎。')
  const data = await res.json()
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : '视觉接口未就绪')
  return data
}

async function setPreview(raw: string, stamp: number) {
  if (stamp !== epoch) return
  if (raw.length > 699052) throw new Error('单帧超过 512 KiB，请选择更小的图像')
  preview.value = 'data:image/jpeg;base64,' + raw
  window.clearTimeout(previewTimer)
  previewTimer = window.setTimeout(() => {
    preview.value = ''
    destination.value = undefined
    if (!busy.value) status.value = '预览已到期，画面已清除'
  }, 30_000)
  answer.value = ''
  destination.value = undefined
  status.value = '画面已就绪'
  await identifyDestination()
}
async function identifyDestination() {
  const stamp = epoch
  try {
    const target = await request('status', AbortSignal.timeout(3000))
    if (stamp === epoch && target.character_id === props.role && target.revision === props.revision)
      destination.value = target
  } catch (cause) {
    if (stamp === epoch) showError(cause)
  }
}
function encode(source: CanvasImageSource, width: number, height: number) {
  const canvas = document.createElement('canvas')
  const scale = Math.min(1, 1280 / Math.max(width, height))
  canvas.width = Math.max(1, Math.round(width * scale))
  canvas.height = Math.max(1, Math.round(height * scale))
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(source, 0, 0, canvas.width, canvas.height)
  return canvas.toDataURL('image/jpeg', .75).split(',')[1]
}
async function openImage(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !canCapture.value) return
  stop()
  const stamp = epoch
  try {
    if (!['image/jpeg', 'image/png'].includes(file.type) || file.size > 8 * 1024 * 1024)
      throw new Error('请选择不超过 8 MiB 的 PNG 或 JPEG')
    const bitmap = await createImageBitmap(file, {resizeQuality: 'medium'})
    try {
      if (stamp === epoch) await setPreview(encode(bitmap, bitmap.width, bitmap.height), stamp)
    } finally {
      bitmap.close()
    }
  } catch (cause) { if (stamp === epoch) showError(cause) }
}
async function startCamera() {
  if (!canCapture.value) return
  const greet = faceGreeting.value
  const wave = observeWave.value
  stop()
  faceGreeting.value = greet
  observeWave.value = wave
  starting.value = true
  const stamp = epoch
  try {
    const granted = await window.yuiro.visionArmCamera()
    if (stamp !== epoch) return
    if (!granted) throw new Error('当前页面没有摄像头权限')
    const acquired = await navigator.mediaDevices.getUserMedia({
      audio: false, video: {width: {ideal: 640}, height: {ideal: 360}, frameRate: {ideal: 15, max: 30}},
    })
    await observe(acquired, '摄像头', stamp)
  } catch (cause) {
    if (stamp === epoch) {stop(); showError(cause)}
  } finally {
    if (stamp === epoch) starting.value = false
  }
}

function openDemo() {
  if (!props.modelPath || liveSource.value || starting.value || sourceBusy.value) return
  if (demo.value) {demoEpoch++; demo.value = false; demoStatus.value = ''; return}
  demo.value = true
  demoStatus.value = '正在加载角色预览'
}

async function playDemo() {
  const stamp = ++demoEpoch
  const current = () => alive && demo.value && stamp === demoEpoch
  demoStatus.value = '正在准备招呼动作'
  try {
    const result = await api.getPerformances()
    if (!current()) return
    const greet = result.performances?.find(item => item.name === 'greet')
    if (!greet) throw new Error('当前角色没有配置招呼表演')
    const ok = await demoCanvas.value?.preparePreview({...greet, priority:3}, current)
    if (current()) demoStatus.value = ok ? '已开始试演' : '当前模型无法试演此动作'
  } catch (cause) {
    if (current()) demoStatus.value = cause instanceof Error ? cause.message : '试演失败'
  }
}

async function observe(acquired: MediaStream, label: string, stamp: number) {
  if (!alive || stamp !== epoch || document.hidden) {
    acquired.getTracks().forEach(track => track.stop())
    return
  }
  stream = acquired
  liveSource.value = label
  status.value = label + ' · 正在等待本地画面'
  const fail = (cause: unknown) => {
    if (stamp !== epoch) return
    stop()
    showError(cause)
  }
  const ended = () => fail(new Error('采集来源已结束'))
  const track = acquired.getVideoTracks()[0]
  if (!track || track.readyState === 'ended') {ended(); return}
  track.onended = ended
  await nextTick()
  if (stamp !== epoch) return
  const source = video.value
  if (!source) {fail(new Error('本地画面无法显示')); return}
  source.srcObject = acquired
  if (camera.value) void refreshFace()
  const observation = new Worker(new URL('../visionScene.worker.ts', import.meta.url), {type:'module'})
  worker = observation
  const armTimeout = () => {
    window.clearTimeout(observationTimeout)
    observationTimeout = window.setTimeout(() => fail(new Error('等待本地画面分析超时')), 6000)
  }
  const schedule = () => {
    timer = window.setTimeout(async () => {
      if (stamp !== epoch) return
      if (source.readyState < 2) {schedule(); return}
      let bitmap: ImageBitmap | undefined
      try {
        bitmap = await createImageBitmap(source, {resizeWidth:64, resizeHeight:36})
        if (stamp !== epoch) return
        observation.postMessage(bitmap, [bitmap])
        bitmap = undefined
      } catch (cause) {fail(cause)}
      finally {bitmap?.close()}
    }, 1000 / Math.min(5, Math.max(1, Number(fps.value) || 3)))
  }
  observation.onmessage = event => {
    if (stamp !== epoch) return
    scene.value = event.data
    status.value = label + ' · 本地观察中'
    armTimeout()
    schedule()
  }
  observation.onerror = () => fail(new Error('本地画面分析失败'))
  armTimeout()
  schedule()
}

async function frame() {
  const source = video.value
  if (!source?.videoWidth) return
  let stamp = epoch
  try {
    const raw = encode(source, source.videoWidth, source.videoHeight)
    stop()
    stamp = epoch
    await setPreview(raw, stamp)
  } catch (cause) {if (stamp === epoch) showError(cause)}
}
async function enumerate() {
  if (!canCapture.value) return
  stop()
  const stamp = epoch
  sourceBusy.value = true
  try {
    const choices = await window.yuiro.visionWindows()
    if (stamp === epoch) {
      windows.value = choices
      status.value = choices.length ? '请选择要取帧或观察的窗口' : '没有可选窗口'
    }
  } catch (cause) { if (stamp === epoch) showError(cause) }
  finally { if (stamp === epoch) sourceBusy.value = false }
}
async function selectWindow() {
  selectedReady.value = false
  if (!selected.value) return
  const stamp = epoch
  sourceBusy.value = true
  try {
    const ready = await window.yuiro.visionSelectWindow(selected.value)
    if (stamp === epoch) {
      selectedReady.value = ready
      if (!ready) error.value = '窗口选择已失效，请重新列出窗口'
    }
  } catch (cause) { if (stamp === epoch) showError(cause) }
  finally { if (stamp === epoch) sourceBusy.value = false }
}
async function capture(continuous: boolean) {
  if (!canCapture.value || !selectedReady.value) return
  const stamp = epoch
  const label = windows.value.find(source => source.id === selected.value)?.name || '窗口'
  sourceBusy.value = true
  selectedReady.value = false
  error.value = ''
  let acquired: MediaStream | undefined
  const screen = document.createElement('video')
  screen.muted = true
  try {
    acquired = await navigator.mediaDevices.getDisplayMedia({video:true, audio:false})
    if (stamp !== epoch) return
    if (continuous) {
      windows.value = []
      selected.value = ''
      const captureStream = acquired
      acquired = undefined
      await observe(captureStream, '窗口：' + label, stamp)
      return
    }
    stream = acquired
    screen.srcObject = acquired
    let timeout = 0
    try {
      await Promise.race([screen.play(), new Promise((_, reject) => {
        timeout = window.setTimeout(() => reject(new Error('等待窗口画面超时')), 3000)
      })])
    } finally {window.clearTimeout(timeout)}
    if (stamp !== epoch) return
    if (!screen.videoWidth) throw new Error('窗口没有可用画面')
    const raw = encode(screen, screen.videoWidth, screen.videoHeight)
    acquired.getTracks().forEach(track => track.stop())
    stream = undefined
    windows.value = []
    selected.value = ''
    await setPreview(raw, stamp)
  } catch (cause) {
    if (stamp === epoch) {
      if (continuous && stream) stop()
      showError(cause)
    }
  }
  finally {
    acquired?.getTracks().forEach(track => track.stop())
    screen.srcObject = null
    if (stamp === epoch) {
      if (!continuous) stream = undefined
      sourceBusy.value = false
    }
  }
}
async function analyze() {
  const target = destination.value
  if (busy.value || !target || !preview.value || !question.value.trim()) return
  const controller = new AbortController()
  pending = controller
  busy.value = true
  error.value = ''
  answer.value = ''
  try {
    const result = await request('analyze', controller.signal, {
      image: preview.value.split(',')[1], question: question.value,
      character_id: target.character_id, revision: target.revision,
      destination: [target.host, target.model],
    })
    if (pending === controller) {
      answer.value = result.answer
      status.value = `识图完成 · ${result.elapsed_ms} ms`
    }
  } catch (cause) { if (pending === controller) showError(cause) }
  finally { if (pending === controller) {busy.value = false; pending = undefined} }
}
</script>

<template>
  <div class="vision-panel">
    <header class="vision-heading">
      <h2>视觉互动</h2>
      <p role="status">{{!canCapture ? '正在同步当前角色…' : starting ? '正在申请摄像头权限…' : status || '采集已关闭'}}</p>
    </header>
    <div class="vision-workspace">
    <section class="vision-preview">
    <h3>来源与预览</h3>
    <div class="vision-actions">
      <label class="vision-file">选择图片<input type="file" accept="image/png,image/jpeg" :disabled="!canCapture" @change="openImage"></label>
      <button class="btn" :disabled="camera || starting || sourceBusy || !canCapture" @click="startCamera">开启摄像头</button>
      <button class="btn" :disabled="sourceBusy || !canCapture" @click="enumerate">选择窗口</button>
      <button v-if="liveSource || starting || sourceBusy || preview || windows.length" class="btn" @click="stop">停止并清除</button>
      <button v-else class="btn" :disabled="!canCapture || !modelPath" @click="openDemo">{{demo ? '关闭试演' : '试演角色招呼'}}</button>
    </div>
    <div v-if="demo" class="vision-demo">
      <Live2DCanvas ref="demoCanvas" :mouth-open="0" :model-path="modelPath" preview
        @ready="playDemo" @failed="(_path, message) => demoStatus = message" />
    </div>
    <p v-if="demoStatus" role="status">{{demoStatus}}</p>
    <div v-if="windows.length" class="vision-actions">
      <select v-model="selected" :disabled="sourceBusy" aria-label="采集窗口" @change="selectWindow"><option value="">选择窗口</option><option v-for="source in windows" :key="source.id" :value="source.id">{{source.name}}</option></select>
      <button class="btn" :disabled="!selectedReady || sourceBusy" @click="capture(false)">取一帧</button>
      <button class="btn" :disabled="!selectedReady || sourceBusy" @click="capture(true)">开始本地观察</button>
    </div>
    <template v-if="liveSource">
      <video ref="video" muted autoplay playsinline :aria-label="liveSource + '预览'"></video>
      <div class="vision-actions">
        <button class="btn" :disabled="!scene" @click="frame">取一帧并停止观察</button>
      </div>
      <details>
        <summary>观察详情</summary>
        <label>本地观察频率 <select v-model.number="fps"><option v-for="n in 5" :key="n">{{n}}</option></select> FPS</label>
        <p v-if="scene">{{scene.stable ? scene.label : '正在确认变化'}} · 亮度 {{scene.light}} · 差异 {{scene.motion}} · Worker {{scene.ms}} ms</p>
      </details>
    </template>
    <template v-if="preview">
      <img :src="preview" alt="待识别的单张画面">
      <textarea v-model="question" rows="2" maxlength="500" aria-label="识图问题"></textarea>
      <p v-if="destination">发送目标：{{destination.host}} · {{destination.model}}</p>
      <div class="vision-actions">
        <button v-if="!destination" class="btn" @click="identifyDestination">重新读取识别目标</button>
        <button v-else class="btn btn-primary" :disabled="busy || !question.trim()" @click="analyze">{{busy ? '正在识别…' : '发送这张图并识别'}}</button>
      </div>
      <p v-if="answer" class="vision-answer">{{answer}}</p>
    </template>
    </section>
    <section class="vision-settings">
      <h3>本人识别</h3>
      <p v-if="faceStatus?.detail">{{faceStatus.detail}}</p>
      <p v-else-if="faceStatus && !faceStatus.ready">本地人脸模型未就绪</p>
      <div v-if="faceStatus?.ready" class="vision-actions">
        <button class="btn" :disabled="!camera || !scene || !!faceMode" @click="startFace('enroll')">{{faceStatus.enrolled?'重新录入':'录入本人'}}</button>
        <button class="btn" :disabled="!camera || !scene || !!faceMode || !faceStatus.enrolled" @click="startFace('observe')">开始本人观察</button>
        <button v-if="faceStatus.enrolled" class="btn" :disabled="!!faceMode" @click="clearFace">删除模板</button>
        <button v-if="faceMode" class="btn" @click="stopFace">停止人脸识别</button>
        <label>离开后多久才招呼
          <select v-model.number="returnAfter" :disabled="!!faceMode">
            <option v-for="seconds in [2, 15, 30, 60, 180, 300]" :key="seconds" :value="seconds">{{seconds}} 秒</option>
          </select>
        </label>
        <label><input v-model="faceGreeting" type="checkbox" :disabled="!!faceMode">允许桌面招呼动作</label>
        <label><input v-model="greetingCaption" type="checkbox" :disabled="!!faceMode || !faceGreeting">同时显示问候气泡</label>
        <label><input v-model="greetingVoice" type="checkbox" :disabled="!!faceMode || !faceGreeting">用当前角色声音朗读问候</label>
        <label><input v-model="observeWave" type="checkbox" :disabled="!!faceMode || !faceStatus.wave_ready">识别挥手</label>
      </div>
      <p v-if="faceReport" role="status">{{faceReport}}</p>
      <p v-if="waveReport" role="status">{{waveReport}}</p>
      <p v-if="faceAttention" role="status">
        {{faceAttention.event === 'wave' ? '挥手回礼' : '本人重入'}} · {{faceAttention.mode === 'shadow' ? '仅预览' : '桌面回应'}} · {{faceAttention.reason}}
      </p>
      <p v-if="facePlayback" role="status">
        {{playbackCopy[facePlayback.phase]}}
        <template v-if="facePlayback.reason && playbackCopy[facePlayback.reason]"> · {{playbackCopy[facePlayback.reason]}}</template>
        <template v-if="facePlayback.start_ms != null"> · 确认到起播回执 {{facePlayback.start_ms}} ms</template>
      </p>
      <p v-else-if="faceMode === 'observe'">本人重入或挥手后，这里会显示回应判定。</p>
      <p v-if="faceStatus?.ready && !faceStatus.wave_ready">挥手需要本地手势模型。</p>
      <p v-if="waveUnavailable" role="status">手势模型运行失败，继续观察本人重入。</p>
      <p v-if="!camera">开启摄像头后即可录入或观察。仅预览判定时，桌宠保持安静。</p>
      <p v-else-if="!faceAttention">测试招呼时，先离开镜头，等离开计时达到设定值再回来。</p>
    </section>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
  </div>
</template>

<style scoped>
.vision-panel{max-width:1150px;margin:auto;display:grid;gap:16px}
.vision-panel p,.vision-panel h2,.vision-panel h3{margin:0}
.vision-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.vision-workspace{display:grid;grid-template-columns:minmax(0,1.2fr) minmax(0,1fr);gap:16px;align-items:start}
.vision-preview,.vision-settings{display:grid;gap:12px;padding:16px;border:1px solid var(--border);border-radius:16px;background:var(--card)}
.vision-demo{height:320px;position:relative;overflow:hidden;border-radius:12px;background:var(--input)}
.vision-settings .vision-actions label{flex-basis:100%}
.vision-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.vision-file{display:flex;align-items:center;gap:8px}
.vision-panel video,.vision-panel img{width:100%;max-height:480px;object-fit:contain;background:var(--card);border-radius:12px}
.vision-panel textarea,.vision-panel select{max-width:100%;padding:8px 12px;background:var(--input);color:var(--text);border:1px solid var(--border);border-radius:8px}
.vision-answer{white-space:pre-wrap;overflow-wrap:anywhere}
[role=alert]{color:var(--err)}
@media(max-width:720px){.vision-workspace{grid-template-columns:minmax(0,1fr)}}
</style>
