<script setup lang="ts">
import {computed, nextTick, onBeforeUnmount, ref, shallowRef, watch} from 'vue'
import {useLocalStorage} from '@vueuse/core'
import {ENGINE_DEBUG_BASE} from '@shared'
import Live2DCanvas from '../../components/Live2DCanvas.vue'
import type {PreviewSide} from '../../avatar/cameraAttention'
import GestureTrialCard from './GestureTrialCard.vue'
import RecognitionLines from './RecognitionLines.vue'
import VisionResponseHistory from './VisionResponseHistory.vue'
import {updateResponses, type VisionResponse} from '../visionResponses'
import RegionPicker from './RegionPicker.vue'
import FrozenWindowCrop from './FrozenWindowCrop.vue'
import type {GestureSample} from '../gestureTrial'
import {changeFaceLease, FaceSampling, NextCameraFrame} from '../faceSampling'
import {PairChangeProbe} from '../pairChangeProbe'
import {api} from '../api'
import {pixelRegion, windowRegion, scenePeriod, type ChangeRegion, type SceneSample} from '../windowChanges'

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
const offering = ref(false)
const sourceBusy = ref(false)
const windows = ref<{id: string; name: string}[]>([])
const selected = ref('')
const selectedReady = ref(false)
const destination = ref<{character_id: string; revision: number; host: string; model: string}>()
const fps = useLocalStorage('yuiro-vision-fps', 3)
const scene = ref<SceneSample>()
const sampleStats = ref({count:0, fps:0, p95:0})
const highlightChanges = useLocalStorage('yuiro-vision-window-highlight', true)
const change = ref<ChangeRegion | null>(null)
const freezeBuffer = shallowRef<HTMLCanvasElement>()
const watchRegion = ref<ChangeRegion>()
const scopeDraft = ref<ChangeRegion>()
const frozen = shallowRef<{image:HTMLCanvasElement; region:ChangeRegion; cropped:boolean}>()
const windowLive = computed(()=>!!liveSource.value && !camera.value)
const editingImage = computed(()=>!!frozen.value || !!preview.value || windows.value.length>0)
let freezeRevision = 0
let rescheduleScene: (()=>void) | undefined
const videoAspect = ref(16 / 9)
let changeUntil = 0
function updateAspect() {
  if (video.value?.videoHeight) videoAspect.value = video.value.videoWidth / video.value.videoHeight
  change.value = null
}
let stream: MediaStream | undefined
let observationId = ''
async function reportObservation(kind:'camera'|'window', stamp:number) {
  observationId = crypto.randomUUID()
  const ok = await window.yuiro.visionObservationBegan({id:observationId,kind})
  if (stamp!==epoch) return false
  if (!ok) throw new Error('采集状态同步失败，请重新开启')
  return true
}
function finishObservation() {
  if (observationId) void window.yuiro.visionObservationEnded(observationId).catch(()=>{})
  observationId = ''
}
let worker: Worker | undefined
let timer = 0
let observationTimeout = 0
let previewTimer = 0
let epoch = 0
let alive = true
let pending: AbortController | undefined

type Profile = 'self' | 'friend'
type DemoReaction = {text:string;performance:string}
const subjectNames:Record<string,string> = {
  self:'本人', friend:'熟人', cat:'猫咪', dog:'小狗', book:'书', cup:'杯子', phone:'手机',
}
const faceStatus = ref<{
  ready:boolean; enrolled:boolean; wave_ready?:boolean; lift_objects?:boolean; detail?:string
  friend_enrolled?:boolean; pair_attention?:boolean; pair_objects?:boolean; speaker_ready?:boolean; objects_ready?:boolean; unreadable?:Profile[]
  object_models?:Array<'nano'|'tiny'>
  reactions?:Record<string,DemoReaction>
  friend_objects?:Record<string,DemoReaction>
}>()
const recognizeFriend = ref(false)
const pairAttention = ref(false)
const speakerAttention = ref(false)
const freshVideo = typeof HTMLVideoElement.prototype.requestVideoFrameCallback === 'function'
watch(pairAttention, active => {if (!active) speakerAttention.value = false}, {flush:'sync'})
const observeObjects = ref(false)
const pairObjects = ref(false)
watch([pairAttention,observeObjects], ([pair,objects])=>{
  if (!pair || !objects) pairObjects.value = false
}, {flush:'sync'})
const objectModels = computed(()=>faceStatus.value?.object_models??(faceStatus.value?.objects_ready?['nano']:[]))
const objectModel = ref<'nano'|'tiny'>('nano')
const followObjects = ref(true)
const objectReport = ref('')
const demoSubject = ref('self')
const demoProfile = ref<Profile>('self')
const demoProfiles = ['self','friend'] as const
const friendObject = computed(()=>faceStatus.value?.friend_objects?.[demoSubject.value])
const demoReaction = computed(()=>demoProfile.value==='friend' && friendObject.value
  ? friendObject.value : faceStatus.value?.reactions?.[demoSubject.value])
const demoObject = computed(()=>!!demoReaction.value && !['self','friend'].includes(demoSubject.value))
const demoSide = ref<PreviewSide>('right')
const demoSides = ['left','right'] as const
const demoMarker = ref<HTMLElement>()
let markerFrame = 0
function stopMarker() {
  cancelAnimationFrame(markerFrame)
  if (demoMarker.value) demoMarker.value.hidden = true
}
function moveMarker() {
  const marker = demoMarker.value
  const point = demoCanvas.value?.getPreviewPoint()
  if (!point || !marker) {stopMarker(); return}
  marker.hidden = false
  marker.style.left = (point.x+1)*50+'%'
  marker.style.top = (point.y+1)*50+'%'
  markerFrame = requestAnimationFrame(moveMarker)
}
const objectStages:Record<string,string> = {
  waiting_face:'确认有人在场后再观察物品', paused:'对话中，暂停物品识别',
  loading:'正在加载本地物品模型', searching:'等待物品出现', confirmed:'已连续确认',
  unavailable:'物品模型不可用，仍可识别人脸和动作',
}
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
const observeNod = ref(false)
const nodStage = ref('')
interface RecognitionSummary {
  frames:number; verified:boolean; nods:number; waves:number; returns:number
  nodEnabled:boolean; waveEnabled:boolean; at:number; responses?:VisionResponse[]
}
const savedObservations = useLocalStorage<Record<string,RecognitionSummary>>('yuiro-vision-last-observation-v1', {})
const liveSummary = ref<RecognitionSummary>()
const lastObservation = computed(() => liveSummary.value ?? savedObservations.value[props.role])
let summaryOwner = ''
function saveObservation() {
  if (summaryOwner && liveSummary.value?.frames) {
    savedObservations.value = {...savedObservations.value, [summaryOwner]:{...liveSummary.value}}
  }
}
function clearSummary() {
  const next = {...savedObservations.value}
  delete next[props.role]
  savedObservations.value = next
}
const nodCopy: Record<string,string> = {waiting:'等你正对镜头', settling:'保持自然姿势片刻',
  ready:'可以轻轻点头', lowering:'正在低头', lowered:'抬回原位', confirmed:'看到你点头了', paused:'对话中，稍后继续观察点头'}
const followCamera=useLocalStorage('yuiro-vision-follow-camera',true)
const liftObjects = ref(false)
const canLift = computed(() => freshVideo && observeObjects.value && followObjects.value &&
  faceGreeting.value && followCamera.value && faceStatus.value?.wave_ready && faceStatus.value.lift_objects)
watch(canLift, enabled => { if (!enabled) liftObjects.value = false }, {flush:'sync'})
watch([recognizeFriend, followCamera], ([friend, follow]) => {
  if (!friend || !follow) pairAttention.value = false
}, {flush:'sync'})
const waveUnavailable = ref(false)
const faceReport = ref('')
const faceStateLabel = ref('')
const waveReport = ref('')
const facePeriod = ref(0)
const fastSpeakerCamera = ref(false)
const faceRestMs = ref(0)
const trialFrame = ref<GestureSample>()
const settingsPage = ref<'recognition'|'response'>('recognition')
const showLines = useLocalStorage('yuiro-vision-recognition-lines', true)
const lines = ref<InstanceType<typeof RecognitionLines>['$props']['geometry']>()
let lineExpiry = 0
let lineRevision = 0
function clearLines() {
  clearTimeout(lineExpiry)
  lines.value = undefined
}
watch(showLines,()=>{lineRevision++;clearLines()},{flush:'sync'})
const waveCopy: Record<string,string> = {waiting_face:'请先看向镜头', preparing:'已确认在场，正在准备挥手识别', searching:'等待单手张掌',
  tracking:'已检测到手掌，请左右摆动', confirmed:'已确认挥手', paused:'对话中，稍后继续观察挥手'}
const demo = ref(false)
const demoStatus = ref('')
const demoCanvas = ref<InstanceType<typeof Live2DCanvas>>()
let demoEpoch = 0
let demoLibrary: ReturnType<typeof api.getPerformances> | undefined
let faceToken = ''
let faceTimer = 0
let pairProbe: PairChangeProbe | undefined
let nextCameraFrame: NextCameraFrame | undefined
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

async function releaseFace(token:string) {
  try {await faceApi('lease','DELETE',token)}
  catch {console.warn('[vision] 观察已停止，未收到租约释放确认')}
}

function stopFace() {
  clearLines()
  trialFrame.value = undefined
  saveObservation()
  liveSummary.value = undefined
  summaryOwner = ''
  faceEpoch++
  faceRequest?.abort()
  faceRequest = undefined
  clearTimeout(faceTimer)
  pairProbe?.stop()
  pairProbe = undefined
  nextCameraFrame?.cancel()
  nextCameraFrame = undefined
  faceMode.value = ''
  faceReport.value = ''
  faceStateLabel.value = ''
  objectReport.value = ''
  waveReport.value = ''
  facePeriod.value = 0
  faceRestMs.value = 0
  nodStage.value = ''
  waveUnavailable.value = false
  const token = faceToken
  faceToken = ''
  if (token) void changeFaceLease(()=>releaseFace(token))
}

async function refreshFace() {
  const stamp = epoch
  try {
    const result = await faceApi('status')
    if (stamp !== epoch || (result.revision != null && result.revision !== props.revision)
      || (result.character_id && result.character_id !== props.role)) return
    faceStatus.value = result
    if (!result.friend_enrolled) recognizeFriend.value = false
    if (!objectModels.value.length) observeObjects.value = false
    if (!objectModels.value.includes(objectModel.value))
      objectModel.value = objectModels.value.includes('tiny')?'tiny':'nano'
  } catch (cause) {if (stamp === epoch) showError(cause)}
}

async function clearFace(profile:Profile = 'self') {
  if (!window.confirm('删除当前角色的' + subjectNames[profile] + '模板？其他模板会保留。')) return
  stopFace()
  const stamp = epoch
  try {
    const path = profile === 'friend' ? 'friend/template' : 'template'
    const revision = props.revision
    await changeFaceLease(async()=>{
      if(stamp===epoch) await faceApi(path + '?revision=' + revision,'DELETE')
    })
    if (stamp === epoch) await refreshFace()
  } catch (cause) {if (stamp === epoch) showError(cause)}
}

async function startFace(mode:'enroll'|'observe', profile:Profile='self') {
  if (!camera.value || faceMode.value) return
  const prompt = profile === 'friend'
    ? '请让对方确认同意录入熟人模板，且只有对方在画面中。'
    : '录入本人？请确保只有你在画面中。'
  if (mode === 'enroll' && !window.confirm(prompt + '仅在本机钥匙串保存当前角色的比对模板，可随时删除。')) return
  const stamp = ++faceEpoch
  error.value = ''
  faceMode.value = mode
  const useWave = mode === 'observe' && observeWave.value && faceStatus.value?.wave_ready === true
  const useObjects = mode === 'observe' && observeObjects.value && objectModels.value.includes(objectModel.value)
  const familiar = mode === 'observe' && recognizeFriend.value && faceStatus.value?.friend_enrolled === true
  const pair = familiar && followCamera.value && pairAttention.value && !!faceStatus.value?.pair_attention
  const shared = pair && freshVideo && useObjects && pairObjects.value && !!faceStatus.value?.pair_objects
  const speaker = pair && freshVideo && speakerAttention.value && !!faceStatus.value?.speaker_ready
  faceReport.value = speaker ? '正在加载本地嘴部测量模型' : '正在建立本地识别会话'
  try {
    const params = new URLSearchParams({mode, revision: String(props.revision),
      consent:String(mode==='enroll' && profile==='friend'),
      pair_attention:String(pair), pair_objects:String(shared), speaker_attention:String(speaker),
      familiar:String(familiar), objects:String(useObjects),
      object_model:objectModel.value,
      follow_objects:String(useObjects && followCamera.value && faceGreeting.value && followObjects.value),
      lift_objects:String(useObjects && !!canLift.value && liftObjects.value),
      greet: String(faceGreeting.value), caption: String(greetingCaption.value),
      return_after_s: String(returnAfter.value), wave: String(useWave), nod:String(observeNod.value),
      voice: String(greetingVoice.value),follow:String(followCamera.value)})
    const path = profile === 'friend' ? 'friend/start' : 'start'
    const result = await changeFaceLease(async()=>{
      if (stamp !== faceEpoch) return
      // 建租约请求不含图像。即使已停止也要取回令牌，避免丢失已创建的租约。
      const lease = await faceApi(path + '?' + params,'POST','',undefined,
        AbortSignal.timeout(useWave || speaker ? 16_000 : 4500))
      if (stamp !== faceEpoch) {
        await releaseFace(lease.token)
        return
      }
      faceToken = lease.token
      return lease
    })
    if (stamp !== faceEpoch || !result) return
    let sampleHands = useWave && result.wave_state == null
    let sampleObjects = false
    // 低帧率下提前取帧对嘴部动作判断帮助有限。只在本次观察开始时读设备设置。
    const sampling = new FaceSampling(stream?.getVideoTracks()[0]?.getSettings?.().frameRate)
    fastSpeakerCamera.value = sampling.canPreferFresh
    const probe = shared ? new PairChangeProbe() : undefined
    pairProbe = probe
    if (mode === 'observe') {
      summaryOwner = props.role
      liveSummary.value = {frames:0, verified:false, nods:0, waves:0, returns:0,
        nodEnabled:observeNod.value, waveEnabled:useWave, at:Date.now()}
    }
    const canvas = document.createElement('canvas')
    const context = canvas.getContext('2d')!
    const sample = async () => {
      if (stamp !== faceEpoch) return
      const source = video.value
      if (!source?.videoWidth) {stopFace();error.value='摄像头画面尚未就绪';return}
      const scale = sampleHands || sampleObjects
        ? Math.min(1, 416 / source.videoWidth, 312 / source.videoHeight)
        : Math.min(1, 320 / source.videoWidth, 240 / source.videoHeight)
      const width = Math.max(1, Math.round(source.videoWidth * scale))
      const height = Math.max(1, Math.round(source.videoHeight * scale))
      if (canvas.width !== width || canvas.height !== height) {canvas.width=width;canvas.height=height}
      const start = performance.now()
      try {
        context.drawImage(source, 0, 0, width, height)
        // 包括录入与仅人脸观察，定格的预览不能充当连续样本。
        const next = typeof source.requestVideoFrameCallback === 'function'
          ? new NextCameraFrame(source, performance.now()) : undefined
        nextCameraFrame = next
        const blob = await new Promise<Blob|null>(resolve => canvas.toBlob(resolve,'image/jpeg',.75))
        if (stamp !== faceEpoch) return
        if (!blob) throw new Error('相机帧编码失败')
        const controller = new AbortController()
        faceRequest = controller
        const lineStamp = lineRevision
        const data = await faceApi(showLines.value ? 'frame?lines=true' : 'frame','POST',faceToken,blob,
          AbortSignal.any([controller.signal,AbortSignal.timeout(4000)]))
        if (stamp !== faceEpoch) return
        clearLines()
        const remaining = 500 - (performance.now() - start)
        if (lineStamp === lineRevision && showLines.value && data.lines && remaining > 0) {
          lines.value = {...data.lines, direction:data.wave_direction, sweeps:
            ['tracking','confirmed'].includes(data.wave_stage) ? data.wave_sweeps : undefined}
          lineExpiry = window.setTimeout(clearLines, remaining)
        }
        if (mode === 'observe' && (observeNod.value || useWave)) {
          trialFrame.value = {at:start, received:performance.now(),
            present:!!data.present && ['tracking','verified'].includes(data.state),
            busy:!!data.interaction_busy, nodStage:data.nod_stage, nodAmplitude:data.nod_amplitude,
            waveStage:data.wave_stage,
            nods:data.summary?.nods, waves:data.summary?.waves}
        }
        const who = data.profile === 'friend' ? '熟人' : '本人'
        const labels:Record<string,string> = {enrolled:subjectNames[profile]+'录入完成',absent:'画面无人脸',multiple:'多人入镜，暂停判断',
          listening_pair:'倾听中 · 等待清晰的说话动作',
          pair_confirming:'正在复核两人',pair:'双人同框 · 看向'+
            (data.focus==='object'?'中间的物品':data.focus==='friend'?'熟人':'本人'),
          quality:'请靠近并改善光照',unknown:'未匹配已选模板',confirming:'正在复核',
          ambiguous:'两份模板分数接近，暂不回应',duplicate:'与另一份模板相似，请换人或停止录入',
          verified:'已确认'+who,tracking:who+'在场',inconsistent:'样本不一致',visible:'检测到单人',
          busy:'正在处理上一帧', stale:'已丢弃过期画面'}
        const tracking = speaker && data.speaker_tracking===true
        const label = tracking && data.state==='pair'
          ? '跟随说话动作 · 看向'+(data.focus==='friend'?'熟人':'本人') : labels[data.state] || '正在观察'
        faceStateLabel.value = data.interaction_busy && !tracking ? '对话进行中，观察已降频' : label
        const confirmPair = data.state === 'pair_confirming'
        const together = tracking || confirmPair || data.state === 'pair'
        sampleObjects = useObjects && !together && !data.interaction_busy && data.object?.stage !== 'unavailable'
          && (data.state === 'confirming' || !!data.present)
        if (data.object) {
          const {stage, label:object, elapsed_ms} = data.object
          const name = subjectNames[object]
          objectReport.value = [name ? (data.object.tracking ? '跟随中 · ' : stage==='confirmed' ? '连续确认 · ' : '看到的物品可能是')+name
            : objectStages[stage],elapsed_ms==null ? '' : elapsed_ms+' ms'].filter(Boolean).join(' · ')
          if (data.object.raised) objectReport.value += ' · 手和物品一起抬起'
          else if (data.object.lift_state==='unavailable') objectReport.value += ' · 手部识别不可用'
          else if (data.object.lift_state==='loading') objectReport.value += ' · 正在准备手部识别'
        }
        if (data.state === 'enrolled') {
          stopFace()
          faceReport.value = label
          await refreshFace()
          return
        }
        faceReport.value = [label, mode==='enroll' ? `${data.samples ?? 0}/3 样本` : '',
          data.score == null ? '' : `相似度 ${data.score.toFixed(2)}`,
          data.elapsed_ms == null ? '' : `推理 ${data.elapsed_ms} ms`].filter(Boolean).join(' · ')
        if (mode === 'observe' && data.state === 'absent' && typeof data.absence_s === 'number')
          faceReport.value += ` · 离开 ${data.absence_s}s / ${returnAfter.value}s`
        if (data.wave_stage) waveReport.value = waveCopy[data.wave_stage] ?? ''
        if (data.wave_stage === 'tracking' && data.wave_sweeps > 0) {
          waveReport.value = data.wave_sweeps === 3 ? '已确认挥手，放下手后可以再试' :
            `已摆动 ${data.wave_sweeps}/3 段，请向相反方向摆动`
        }
        if (data.wave_unavailable) {waveUnavailable.value = true; waveReport.value = ''}
        sampleHands = useWave && !together && !waveUnavailable.value && !!data.present && !data.interaction_busy &&
          (data.wave_state == null || data.wave_state === 'ready')
        if (data.nod_stage) {
          nodStage.value = data.nod_stage
        }
        if (data.summary && liveSummary.value) {
          const last = liveSummary.value
          const at = Date.now()
          const responses = updateResponses(last.responses, data.attention, data.playback, at)
          liveSummary.value = {...last, ...data.summary, responses, at}
          if (last.responses !== responses || last.verified !== data.summary.verified || last.nods !== data.summary.nods ||
              last.waves !== data.summary.waves || last.returns !== data.summary.returns) saveObservation()
        }
        if (together) {
          if (useObjects && (!shared || data.interaction_busy)) objectReport.value = '同框时暂停物品识别'
          else if (shared && data.object?.stage==='waiting_face') objectReport.value = '等两人站稳后再看物品'
          if (useWave) waveReport.value = '同框时暂停挥手识别'
        }
        // 同框物品沿用 320 像素画面。常规节拍下才允许工作线程提示提前取帧。
        const checkShared = shared && data.state==='pair' && data.object?.recheck===true
        const period = sampling.period(performance.now(), !!data.present, !!data.interaction_busy,
          data.wave_stage, sampleHands, !together && observeNod.value, followCamera.value || sampleObjects,
          confirmPair || checkShared || (sampleObjects && (data.state==='confirming' || data.object?.recheck===true)),
          !!next && (confirmPair || (checkShared && data.object?.verify_person===true)
            || (!useWave && (data.state==='confirming' || data.object?.verify_person===true))), tracking && !!next)
        facePeriod.value = period
        const elapsed = performance.now()-start
        const delay = sampling.nextDelay(period, elapsed)
        faceRestMs.value = sampling.restMs
        const takeNext = () => {
          if (stamp !== faceEpoch) return
          if (!next) {void sample();return}
          next.ready(sample, () => {
            if (stamp !== faceEpoch) return
            stopFace()
            error.value = '摄像头没有送来新画面，已停止识别。请检查预览后重新开始。'
          })
        }
        const after = sampling.freshAfter(start, period, elapsed)
        if (next && after != null) {
          faceTimer = window.setTimeout(takeNext, delay)
          next.preferFresh(after, () => {
            if (stamp !== faceEpoch) return
            clearTimeout(faceTimer)
            void sample()
          })
        } else if (next && probe && data.state==='pair' && data.object?.stage==='searching'
            && !data.interaction_busy && sampling.checkChange(start, period, elapsed)) {
          // 复用串行采样的唯一计时器。没有新画面或没有变化，仍按最初期限取帧。
          faceTimer = window.setTimeout(() => {
            if (stamp !== faceEpoch) return
            faceTimer = window.setTimeout(() => {
              probe.expire()
              takeNext()
            }, Math.max(0, start+period-performance.now()))
            if (next.available) probe.check(canvas, source, () => {
              if (stamp !== faceEpoch || !next.available) return
              clearTimeout(faceTimer)
              sampling.changed(performance.now())
              takeNext()
            })
          }, 112-elapsed)
        } else faceTimer = window.setTimeout(takeNext, delay)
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
  stopMarker()
  demoEpoch++
  demo.value = false
  demoStatus.value = ''
  stopFace()
  faceGreeting.value = false
  observeWave.value = false
  observeNod.value = false
  recognizeFriend.value = false
  observeObjects.value = false
  objectModel.value = 'nano'
  followObjects.value = true
  demoSubject.value = 'self'
  demoProfile.value = 'self'
  demoSide.value = 'right'
  demoLibrary = undefined
  void window.yuiro.visionRevoke().catch(() => {})
  selectedReady.value = false
  pending?.abort()
  pending = undefined
  busy.value = false
  offering.value = false
  starting.value = false
  sourceBusy.value = false
  window.clearTimeout(timer)
  timer = 0
  rescheduleScene = undefined
  freezeBuffer.value = undefined
  watchRegion.value = undefined
  scopeDraft.value = undefined
  frozen.value = undefined
  window.clearTimeout(observationTimeout)
  window.clearTimeout(previewTimer)
  worker?.terminate()
  worker = undefined
  stream?.getTracks().forEach(track => {track.onended=null;track.stop()})
  stream = undefined
  finishObservation()
  if (video.value) video.value.srcObject = null
  liveSource.value = ''
  preview.value = ''
  answer.value = ''
  destination.value = undefined
  windows.value = []
  selected.value = ''
  scene.value = undefined
  sampleStats.value = {count:0, fps:0, p95:0}
  change.value = null
  changeUntil = 0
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
const offRemoteStop = window.yuiro.onStopVisionObservation?.(id=>{
  if (id===observationId) stop()
})
window.addEventListener('pagehide', stop)
window.addEventListener('storage', roleStorage)
watch(() => [props.role, props.revision, props.switching], () => {
  stop()
  status.value = ''
  settingsPage.value = 'recognition'
  faceStatus.value = undefined
  if (canCapture.value) void refreshFace()
}, {flush:'sync', immediate:true})
onBeforeUnmount(() => {
  alive = false
  offRemoteStop?.()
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
function encode(source: CanvasImageSource, width: number, height: number, region?: ChangeRegion) {
  const canvas = document.createElement('canvas')
  const {x:sx, y:sy, width:sw, height:sh} = pixelRegion(width,height,region)
  const scale = Math.min(1, 1280 / Math.max(sw, sh))
  canvas.width = Math.max(1, Math.round(sw * scale))
  canvas.height = Math.max(1, Math.round(sh * scale))
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#fff'
  ctx.fillRect(0, 0, canvas.width, canvas.height)
  ctx.drawImage(source, sx, sy, sw, sh, 0, 0, canvas.width, canvas.height)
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
  const nod = observeNod.value
  const friend = recognizeFriend.value
  const pair = pairAttention.value
  const speaker = speakerAttention.value
  const objects = observeObjects.value
  const shared = pairObjects.value
  const detector = objectModel.value
  const moving = followObjects.value
  const lift = liftObjects.value
  stop()
  faceGreeting.value = greet
  observeWave.value = wave
  observeNod.value = nod
  recognizeFriend.value = friend
  pairAttention.value = pair
  speakerAttention.value = speaker
  observeObjects.value = objects
  pairObjects.value = shared
  objectModel.value = detector
  followObjects.value = moving
  liftObjects.value = lift && !!canLift.value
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
  if (demo.value) {
    stopMarker()
    demoEpoch++
    demoLibrary = undefined
    demo.value = false
    demoStatus.value = ''
    return
  }
  demo.value = true
  demoStatus.value = '正在加载角色预览'
}

async function playDemo() {
  stopMarker()
  const stamp = ++demoEpoch
  const current = () => alive && demo.value && stamp === demoEpoch
  demoStatus.value = '正在准备角色回应'
  try {
    // 同一次试演共用表演清单。关闭或切角后重新加载角色配置。
    const result = await (demoLibrary ??= api.getPerformances())
    if (!current()) return
    const reaction = result.performances?.find(item => item.name === (demoReaction.value?.performance ?? 'greet'))
    if (!reaction) throw new Error('当前角色没有配置这项表演')
    const ok = await demoCanvas.value?.preparePreview(
      {...reaction, performance:reaction.name, priority:3}, current, demoObject.value?demoSide.value:undefined)
    if (current()) {
      demoStatus.value = ok ? '已开始试演' : '当前模型无法试演此动作'
      if (ok && demoObject.value && demoSide.value==='moving') moveMarker()
    }
  } catch (cause) {
    if (current()) {
      demoLibrary = undefined
      demoStatus.value = cause instanceof Error ? cause.message : '试演失败'
    }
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
  if (!await reportObservation(camera.value?'camera':'window',stamp)) return
  await nextTick()
  if (stamp !== epoch) return
  const source = video.value
  if (!source) {fail(new Error('本地画面无法显示')); return}
  source.srcObject = acquired
  if (camera.value) void refreshFace()
  const observation = new Worker(new URL('../visionScene.worker.ts', import.meta.url), {type:'module'})
  worker = observation
  const samples: {at:number; elapsed:number}[] = []
  let sampleStarted = 0
  let sampledBuffer: HTMLCanvasElement | undefined
  let sampledRect:ChangeRegion
  let sampledRevision = freezeRevision
  let sourceWidth = 0, sourceHeight = 0
  const armTimeout = () => {
    window.clearTimeout(observationTimeout)
    observationTimeout = window.setTimeout(() => fail(new Error('等待本地画面分析超时')), 6000)
  }
  const schedule = (immediate=false) => {
    timer = window.setTimeout(async () => {
      timer = 0
      if (stamp !== epoch) return
      if (source.readyState < 2) {schedule(); return}
      let bitmap: ImageBitmap | undefined
      try {
        sampleStarted = performance.now()
        if (sourceWidth && (sourceWidth!==source.videoWidth || sourceHeight!==source.videoHeight)
            && (watchRegion.value || scopeDraft.value)) {
          freezeBuffer.value = undefined
          setWatchRegion()
          error.value = '窗口尺寸已改变，请重新圈选观察区'
        }
        const reset = sourceWidth !== source.videoWidth || sourceHeight !== source.videoHeight || sampledRevision!==freezeRevision
        sampledRevision = freezeRevision
        sourceWidth = source.videoWidth
        sourceHeight = source.videoHeight
        sampledBuffer = freezeBuffer.value
        sampledRect = pixelRegion(sourceWidth,sourceHeight,watchRegion.value)
        const {x,y,width:sw,height:sh} = sampledRect
        if (sampledBuffer) {
          const scale = Math.min(1, 1280 / Math.max(sw,sh))
          const width = Math.max(1,Math.round(sw*scale))
          const height = Math.max(1,Math.round(sh*scale))
          if (sampledBuffer.width!==width || sampledBuffer.height!==height) {
            sampledBuffer.width=width
            sampledBuffer.height=height
          }
          sampledBuffer.getContext('2d')!.drawImage(source,x,y,sw,sh,0,0,width,height)
        }
        const options = {resizeWidth:64,resizeHeight:36}
        const scoped = !!watchRegion.value
        bitmap = scoped && !sampledBuffer
          ? await createImageBitmap(source,x,y,sw,sh,options)
          : await createImageBitmap(sampledBuffer ?? source,options)
        if (stamp !== epoch) return
        observation.postMessage({frame:bitmap, reset, scoped}, [bitmap])
        bitmap = undefined
      } catch (cause) {fail(cause)}
      finally {bitmap?.close()}
    }, immediate ? 0 : scenePeriod(fps.value, scene.value?.quietFrames ?? 0, !camera.value && !freezeBuffer.value))
  }
  rescheduleScene = () => {
    if (timer) {clearTimeout(timer); schedule(true)}
  }
  observation.onmessage = event => {
    if (stamp !== epoch) return
    if (source.videoWidth!==sourceWidth || source.videoHeight!==sourceHeight || sampledRevision!==freezeRevision) {
      change.value=null
      schedule(true)
      return
    }
    scene.value = event.data
    const now = performance.now()
    samples.push({at:now, elapsed:now-sampleStarted})
    if (samples.length > 32) samples.shift()
    const elapsed = samples.map(s=>s.elapsed).sort((a,b)=>a-b)
    sampleStats.value = {count:samples.length,
      fps:samples.length < 2 ? 0 : 1000*(samples.length-1)/(now-samples[0].at),
      p95:elapsed[Math.ceil(.95*elapsed.length)-1]}
    if (!camera.value) {
      const sample: SceneSample = event.data
      if (sample.region && sampledBuffer && sampledBuffer === freezeBuffer.value) {
        const image = sampledBuffer
        const cropped = !!watchRegion.value
        stop()
        frozen.value = {image,region:sample.region,cropped}
        status.value = '变化已定格 · 可拖动重选，30 秒后清除'
        previewTimer = window.setTimeout(()=>{
          stop()
          status.value = '定格画面已到期'
        },30_000)
        return
      }
      if (sample.region) {
        change.value = windowRegion(sample.region,sampledRect,sourceWidth,sourceHeight)
        changeUntil = performance.now() + 2200
      } else if (!sample.quietFrames || performance.now() >= changeUntil) {
        change.value = null
      }
    }
    sampledBuffer = undefined
    status.value = label + (freezeBuffer.value ? ' · 等待下一处局部变化' : ' · 本地观察中')
    armTimeout()
    schedule()
  }
  observation.onerror = () => fail(new Error('本地画面分析失败'))
  armTimeout()
  schedule()
}

function editWatchRegion() {
  scopeDraft.value = {...(watchRegion.value ?? {x:.25,y:.25,width:.5,height:.5})}
  void nextTick(()=>video.value?.parentElement?.querySelector<HTMLElement>('.crop-surface')?.focus())
}

function setWatchRegion(region?:ChangeRegion) {
  watchRegion.value = region
  scopeDraft.value = undefined
  change.value = null
  freezeRevision++
  rescheduleScene?.()
}

function toggleFreeze() {
  if (!liveSource.value || camera.value) return
  freezeBuffer.value = freezeBuffer.value ? undefined : document.createElement('canvas')
  freezeRevision++
  status.value = freezeBuffer.value ? '正在准备定格' : '已取消定格，继续观察'
  rescheduleScene?.()
}

async function useFrozen(region?:ChangeRegion, chat=false) {
  const shot = frozen.value
  if (!shot) return
  const stamp = epoch
  try {
    const raw = encode(shot.image,shot.image.width,shot.image.height,region)
    if (raw.length > 699052) throw new Error('选区超过 512 KiB，请框选更小的区域')
    if (chat) {
      await placeInChat(raw)
      return
    }
    frozen.value = undefined
    error.value = ''
    await setPreview(raw,stamp)
  } catch (cause) {if (stamp===epoch) showError(cause)}
}

async function frame(region?: ChangeRegion) {
  const source = video.value
  if (!source?.videoWidth) return
  let stamp = epoch
  try {
    const raw = encode(source, source.videoWidth, source.videoHeight, region ?? watchRegion.value)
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
    if (!await reportObservation('window',stamp)) return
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
    finishObservation()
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
      if (!continuous) {stream = undefined; finishObservation()}
      sourceBusy.value = false
    }
  }
}
async function analyze() {
  const target = destination.value
  if (busy.value || offering.value || !target || !preview.value || !question.value.trim()) return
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
async function placeInChat(jpeg:string) {
  if (busy.value || offering.value || !canCapture.value || !jpeg) return
  const stamp = epoch
  offering.value = true
  error.value = ''
  try {
    const result = await window.yuiro.offerVisionDraft({role:props.role, revision:props.revision, jpeg})
    if (epoch !== stamp) return
    if (result === 'attached') {
      stop()
      status.value = '图片已放入桌宠聊天，写好后即可发送'
    } else {
      error.value = result === 'occupied' ? '聊天里已有待发送图片，请先处理。' :
        result === 'stale' ? '聊天会话已变化，请确认当前角色后重试。' : '桌宠聊天暂未就绪，请稍后重试。'
    }
  } catch (cause) {if (stamp === epoch) showError(cause)}
  finally {if (stamp === epoch) offering.value = false}
}
</script>

<template>
  <div class="vision-panel">
    <header class="vision-heading">
      <h2>视觉互动</h2>
      <p class="capture-status" :class="{active:!!liveSource}" role="status">{{!canCapture ? '正在同步当前角色…' : starting ? '正在申请摄像头权限…' : status || '采集已关闭'}}</p>
    </header>
    <div class="vision-workspace" :class="{'image-workspace':editingImage && !windowLive}">
    <section class="vision-preview">
    <div class="feed-title">
      <h3>{{liveSource ? liveSource+'预览' : frozen ? '已定格的变化' : preview ? '图片预览' : '画面来源'}}</h3>
      <label v-if="camera" class="lines-toggle"><input v-model="showLines" type="checkbox">显示识别线</label>
    </div>
    <div class="source-bar" role="group" aria-label="画面来源">
      <button class="btn" :aria-pressed="camera" :disabled="camera || starting || sourceBusy || !canCapture" @click="startCamera">开启摄像头</button>
      <button class="btn" :aria-pressed="windowLive || windows.length>0" :disabled="sourceBusy || !canCapture" @click="enumerate">选择窗口</button>
      <label class="vision-file btn">选择图片<input type="file" accept="image/png,image/jpeg" :disabled="!canCapture" @change="openImage"></label>
      <button v-if="liveSource || starting || sourceBusy || preview || frozen || windows.length" class="btn source-end" @click="stop">停止并清除</button>
      <button v-else class="btn source-end" :disabled="!canCapture || !modelPath" @click="openDemo">{{demo ? '关闭试演' : '试演角色招呼'}}</button>
    </div>
    <div v-if="demo" class="vision-demo">
      <Live2DCanvas ref="demoCanvas" :mouth-open="0" :model-path="modelPath" preview
        @ready="playDemo" @failed="(_path, message) => demoStatus = message" />
      <template v-if="demoObject">
        <span ref="demoMarker" class="moving-target" aria-hidden="true" hidden></span>
        <button v-for="side in demoSides" :key="side" type="button" class="object-side"
          :class="side" :aria-pressed="side===demoSide" @click="demoSide=side; playDemo()">
          {{side==='left'?'左边':'右边'}} · {{subjectNames[demoSubject]}}
        </button>
      </template>
    </div>
    <div v-if="demo && faceStatus?.reactions" class="vision-actions">
      <select v-model="demoSubject" aria-label="模拟入镜对象" @change="playDemo">
        <option v-for="(_, key) in faceStatus.reactions" :key="key" :value="key">{{subjectNames[key]}}</option>
      </select>
      <div v-if="demoObject && friendObject" class="demo-profile" role="group" aria-label="模拟谁在镜头前">
        <button v-for="person in demoProfiles" :key="person" type="button"
          :aria-pressed="demoProfile===person" @click="demoProfile=person; playDemo()">{{subjectNames[person]}}</button>
      </div>
      <button class="btn" @click="playDemo">再次试演</button>
      <button v-if="demoObject" class="btn moving-preview" @click="demoSide='moving'; playDemo()">移动试演</button>
      <span class="demo-caption" aria-live="polite">「{{demoReaction?.text}}」</span>
    </div>
    <small v-if="demo && demoObject"><template v-if="friendObject">切换本人和熟人，看看同一件物品会引出什么回应。</template>点左右两侧或「移动试演」改变注视方向。</small>
    <p v-if="demoStatus" role="status">{{demoStatus}}</p>
    <div v-if="windows.length" class="vision-actions">
      <select v-model="selected" :disabled="sourceBusy" aria-label="采集窗口" @change="selectWindow"><option value="">选择窗口</option><option v-for="source in windows" :key="source.id" :value="source.id">{{source.name}}</option></select>
      <button class="btn" :disabled="!selectedReady || sourceBusy" @click="capture(false)">取一帧</button>
      <button class="btn" :disabled="!selectedReady || sourceBusy" @click="capture(true)">开始本地观察</button>
    </div>
    <template v-if="liveSource">
      <div class="vision-feed" :style="{width:'min(100%, ' + (480 * videoAspect) + 'px)'}">
        <video ref="video" muted autoplay playsinline @resize="updateAspect" @loadedmetadata="updateAspect" :aria-label="liveSource + '预览'"></video>
        <RecognitionLines v-if="camera && lines" :geometry="lines" :nod="observeNod && faceMode==='observe'" />
        <RegionPicker v-if="scopeDraft && video" v-model:region="scopeDraft" :width="video.videoWidth" :height="video.videoHeight"
          @keydown.enter.prevent="setWatchRegion(scopeDraft)" @keydown.esc.prevent="scopeDraft=undefined" />
        <div v-else-if="watchRegion" class="watch-outline" :style="{left:watchRegion.x*100+'%',top:watchRegion.y*100+'%',width:watchRegion.width*100+'%',height:watchRegion.height*100+'%'}"></div>
        <button v-if="!camera && !scopeDraft && highlightChanges && change" class="change-region" aria-label="截取变化区域" title="截取此处，预览后提问"
          :style="{left:change.x*100+'%',top:change.y*100+'%',width:change.width*100+'%',height:change.height*100+'%'}"
          @click="frame(change)"></button>
      </div>
      <div v-if="camera && showLines" class="line-key">
        <span v-if="lines?.pair_boxes && lines.pair_target != null" class="hand-key">金框为当前注视对象</span>
        <span v-if="lines?.face" class="face-key">{{lines.box ? '人脸框与五点' : '人脸五点'}}</span>
        <span v-if="lines?.face && observeNod && faceMode==='observe'">虚线 · 点头参考轴{{lines.nose_ratio != null ? ' ／ 白点 · 鼻尖投影' : ''}}{{lines.nod_gate != null ? ' ／ 金线 · 本帧下探或回位门槛' : ''}}</span>
        <span v-if="lines?.hand" class="hand-key">手部骨架 · 21 点</span>
        <span v-if="lines?.wave_gate">白点移过刻线，记一段摆动</span>
        <span v-if="!lines?.face && !lines?.hand && !faceMode">录入或开始观察后显示识别线</span>
      </div>
      <section v-if="camera && faceMode" class="live-response">
        <h4>实时反馈</h4>
        <p>{{faceStateLabel || '等待有效识别帧'}}</p>
        <p v-if="objectReport">{{objectReport}}</p>
        <p v-if="waveReport" role="status">{{waveReport}}</p>
        <p v-if="nodStage" class="nod-feedback"><span aria-hidden="true" :class="{lowered:nodStage==='lowered'}">●</span>{{nodCopy[nodStage]}}</p>
      </section>
      <div v-if="camera" class="vision-actions">
        <button class="btn" :disabled="!scene" @click="frame()">取一帧并停止观察</button>
      </div>
      <details>
        <summary>观察详情</summary>
        <label>采样上限 <select v-model.number="fps"><option v-for="n in 5" :key="n">{{n}}</option></select> FPS</label>
        <span v-if="!camera && !freezeBuffer && scene && scene.quietFrames >= 6"> · 静止窗口每秒采样一次</span>
        <p v-if="scene">{{scene.stable ? scene.label : '正在确认变化'}} · 亮度 {{scene.light}} · 差异 {{scene.motion}} · Worker {{scene.ms}} ms</p>
        <p v-if="sampleStats.count >= 2">最近 {{sampleStats.count}} 帧 · 实际 {{sampleStats.fps.toFixed(1)}} FPS · 取帧至结果 P95 {{sampleStats.p95.toFixed(1)}} ms</p>
      </details>
    </template>
    <FrozenWindowCrop v-if="frozen" :image="frozen.image" :cropped="frozen.cropped" :initial="frozen.region" :offering="offering"
      @choose="useFrozen" @chat="region=>useFrozen(region,true)" />
    <template v-if="preview">
      <img :src="preview" alt="待识别的单张画面">
      <textarea v-model="question" rows="2" maxlength="500" aria-label="识图问题"></textarea>
      <p v-if="destination">发送目标：{{destination.host}} · {{destination.model}}</p>
      <div class="vision-actions">
        <button v-if="!destination" class="btn" @click="identifyDestination">重新读取识别目标</button>
        <button v-else class="btn btn-primary" :disabled="busy || offering || !question.trim()" @click="analyze">{{busy ? '正在识别…' : '发送这张图并识别'}}</button>
        <button class="btn" :disabled="busy || offering || !canCapture" @click="placeInChat(preview.split(',')[1])">{{offering ? '正在放入…' : '将图片放入聊天'}}</button>
      </div>
      <p v-if="answer" class="vision-answer">{{answer}}</p>
    </template>
      <div v-if="lastObservation && !windowLive && !editingImage" class="observation-summary">
        <div class="summary-title">
          <strong>{{liveSummary ? '本次观察' : '最近一次观察'}}</strong>
          <small v-if="!liveSummary">{{new Date(lastObservation.at).toLocaleString(undefined,{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'})}}</small>
          <button v-if="!liveSummary" class="btn" @click="clearSummary">清除小结</button>
        </div>
        <div class="summary-counts" aria-live="polite" aria-atomic="true">
          <span v-if="lastObservation.nodEnabled">点头 <b>{{lastObservation.nods}}</b> 次</span>
          <span v-if="lastObservation.waveEnabled">挥手 <b>{{lastObservation.waves}}</b> 次</span>
          <span>重入 <b>{{lastObservation.returns}}</b> 次</span>
        </div>
        <VisionResponseHistory v-if="lastObservation.responses?.length" :responses="lastObservation.responses" />
        <small>{{lastObservation.verified ? '已确认在场' : '尚未确认在场'}} · 已分析 {{lastObservation.frames}} 帧</small>
      </div>
    </section>
    <section v-if="windowLive" class="vision-settings">
      <h3>窗口取图</h3>
      <div v-if="scopeDraft" class="vision-actions">
        <button class="btn" @click="setWatchRegion(scopeDraft)">使用观察区</button>
        <button class="btn" @click="scopeDraft=undefined">取消圈选</button>
      </div>
      <div v-else class="vision-actions">
        <button class="btn" :disabled="!scene || !!freezeBuffer" @click="editWatchRegion">{{watchRegion ? '调整观察区' : '圈选观察区'}}</button>
        <button v-if="watchRegion" class="btn" :disabled="!!freezeBuffer" @click="setWatchRegion()">观察整个窗口</button>
      </div>
      <button class="btn btn-primary" :disabled="!scene || !!scopeDraft" :aria-pressed="!!freezeBuffer" @click="toggleFreeze">{{freezeBuffer ? '取消定格' : '定格下一处变化'}}</button>
      <button class="btn" :disabled="!scene || !!scopeDraft" @click="frame()">{{watchRegion ? '截取观察区并停止' : '取一帧并停止观察'}}</button>
      <label><input v-model="highlightChanges" type="checkbox">标出变化处，可点击取图</label>
    </section>
    <section v-else-if="!editingImage" class="vision-settings">
      <div class="settings-switch" role="group" aria-label="摄像头设置">
        <button type="button" :aria-pressed="settingsPage==='recognition'" @click="settingsPage='recognition'">识别与校准</button>
        <button type="button" :aria-pressed="settingsPage==='response'" @click="settingsPage='response'">桌宠回应</button>
      </div>
      <p v-if="faceStatus?.detail">{{faceStatus.detail}}</p>
      <p v-else-if="faceStatus && !faceStatus.ready">本地人脸模型未就绪</p>
      <div v-show="settingsPage==='recognition'" class="settings-group">
        <template v-if="faceStatus?.ready">
          <fieldset class="observation-options">
            <legend>本次观察</legend>
            <label><input v-model="observeWave" type="checkbox" :disabled="!!faceMode || !faceStatus.wave_ready">识别挥手</label>
            <label><input v-model="observeNod" type="checkbox" :disabled="!!faceMode">点头预览</label>
            <label><input v-model="recognizeFriend" type="checkbox" :disabled="!!faceMode || !faceStatus.friend_enrolled">同时匹配熟人模板</label>
            <label v-if="recognizeFriend && faceStatus.pair_attention"><input v-model="pairAttention" type="checkbox" :disabled="!!faceMode || !followCamera">双人同框注视</label>
            <label v-if="pairAttention && freshVideo && faceStatus.speaker_ready"><input v-model="speakerAttention" type="checkbox" :disabled="!!faceMode">开麦时跟随说话动作（实验）</label>
            <label><input v-model="observeObjects" type="checkbox" :disabled="!!faceMode || !objectModels.length">识别物品（实验）</label>
            <label v-if="pairAttention && observeObjects && freshVideo && faceStatus.pair_objects"><input v-model="pairObjects" type="checkbox" :disabled="!!faceMode">同框时看两人之间的物品（实验）</label>
            <template v-if="observeObjects && faceStatus.object_models">
              <label>本地模型
                <select v-model="objectModel" aria-label="本地物品模型" :disabled="!!faceMode">
                  <option v-if="objectModels.includes('nano')" value="nano">Nano · 低延迟</option>
                  <option v-if="objectModels.includes('tiny')" value="tiny">Tiny · 较高识别率</option>
                </select>
              </label>
              <label><input v-model="followObjects" type="checkbox" :disabled="!!faceMode">回应时跟随移动的物品</label>
              <label v-if="canLift"><input v-model="liftObjects" type="checkbox" :disabled="!!faceMode">单人举起物品时抬头（实验）</label>
            </template>
          </fieldset>
          <small v-if="observeObjects">金色圆点标记最近确认的位置。请在「桌宠回应」开启随镜头注视和桌面回应。角色会短暂看向物品，再看回你。物品回应不朗读。书和手机仍容易漏检。</small>
          <small v-else-if="faceStatus.friend_enrolled===undefined">当前引擎仅支持本人。重启更新后的引擎再打开本页，可使用熟人和物品回应。</small>
          <small v-else-if="!objectModels.length">物品识别需要本地 YOLOX-Nano 或 YOLOX-Tiny 模型。</small>
          <small v-if="faceStatus.wave_ready || faceStatus.speaker_ready">挥手、举物和说话动作使用 MediaPipe。图像在本机处理，组件会向 Google 发送性能和使用指标。</small>
          <small v-if="liftObjects">等角色看向手机、杯子或书，再用一只手轻轻举起。仅在跟随期间本机比较手和物品的移动，遮挡时可能看不清。</small>
          <small v-if="speakerAttention">请先征得两人同意，再手动开麦。结合人声与嘴部开合转移视线，可能看错人。只在本机处理，不做声纹识别，不标记对话。</small>
          <small v-else-if="pairAttention && faceStatus?.speaker_ready===false">跟随说话动作需安装本地嘴部测量模型与 MediaPipe。</small>
          <small v-if="pairAttention">请先征得对方同意。两人都匹配时，桌宠先看新来的人，再看回来。此时暂停手势和物品回应。<template v-if="pairObjects">空闲时会短暂看向两人之间的物品。如果物品一直偏向一侧，会抬眼看向那边的人，不判断归属。</template></small>
          <small v-else-if="recognizeFriend && faceStatus.pair_attention && !followCamera">同框注视需先在「桌宠回应」开启「随镜头注视」。</small>
          <small v-else-if="recognizeFriend">请轮流入镜。多人同框或匹配不明确时暂停回应。</small>
          <div v-if="!faceMode" class="vision-actions">
            <button v-if="faceStatus.enrolled" class="btn btn-primary" :disabled="!camera || !scene" @click="startFace('observe')">{{recognizeFriend ? '开始双模板观察' : '开始本人观察'}}</button>
            <button v-else class="btn btn-primary" :disabled="!camera || !scene" @click="startFace('enroll')">录入本人</button>
          </div>
        </template>
        <details v-if="faceMode === 'observe' && faceReport"><summary>当前帧详情</summary><p>{{faceReport}}</p>
          <small v-if="facePeriod===50">等待新画面复核身份</small>
          <small v-else-if="facePeriod===90">跟随说话动作 · 仅处理新画面，约 {{fastSpeakerCamera ? '11–13' : '11'}} FPS</small>
          <small v-else-if="facePeriod">{{recognizeFriend ? '双模板' : '本人'}}观察采样上限 {{1000/facePeriod}} FPS</small>
          <small v-if="faceRestMs"> · 连续慢帧，本次采样间隔额外留出 {{faceRestMs}} ms</small>
        </details>
        <p v-else-if="faceReport" role="status">{{faceReport}}</p>
        <p v-if="!camera && faceStatus?.ready" class="setup-hint">开启摄像头后可录入或观察。也可关闭镜头试演不同回应。</p>
        <GestureTrialCard :role="role" :revision="revision" :sample="trialFrame" :nod="observeNod" :wave="observeWave" />
        <p v-if="faceStatus?.ready && !faceStatus.wave_ready">挥手需要本地手势模型。</p>
        <p v-if="waveUnavailable" role="status">手势模型运行失败，继续观察本人重入。</p>
        <button v-for="slot in faceStatus?.unreadable" :key="slot" class="btn" :disabled="!!faceMode"
          @click="clearFace(slot)">删除无法读取的{{subjectNames[slot]}}模板</button>
        <details v-if="faceStatus?.enrolled || faceStatus?.friend_enrolled" class="vision-fold">
          <summary>本角色的人脸模板{{faceStatus.friend_enrolled===undefined ? '' : faceStatus.friend_enrolled ? ' · 管理熟人' : ' · 录入熟人'}}</summary>
          <small>只在本机钥匙串保存比对模板。录入熟人需对方同意，匹配结果仅用于互动。</small>
          <div v-if="faceStatus.enrolled" class="vision-actions">
            <button class="btn" :disabled="!camera || !scene || !!faceMode" @click="startFace('enroll')">重新录入本人</button>
            <button class="btn" :disabled="!!faceMode" @click="clearFace('self')">删除本人模板</button>
          </div>
          <div v-if="faceStatus.friend_enrolled!==undefined" class="vision-actions">
            <button class="btn" :disabled="!faceStatus.enrolled || !camera || !scene || !!faceMode" @click="startFace('enroll','friend')">{{faceStatus.friend_enrolled ? '重新录入熟人' : '录入熟人'}}</button>
            <button v-if="faceStatus.friend_enrolled" class="btn" :disabled="!!faceMode" @click="clearFace('friend')">删除熟人模板</button>
          </div>
        </details>
      </div>
      <div v-if="faceStatus?.ready && settingsPage==='response'" class="settings-group">
        <h3>桌面问候</h3>
        <div class="response-options">
          <label><input v-model="followCamera" type="checkbox" :disabled="!!faceMode">随镜头注视</label>
          <label><input v-model="faceGreeting" type="checkbox" :disabled="!!faceMode">允许桌面招呼动作和物品回应</label>
          <label>离开多久后回来招呼
            <select v-model.number="returnAfter" :disabled="!!faceMode">
              <option v-for="seconds in [2,15,30,60,180,300]" :key="seconds" :value="seconds">{{seconds}} 秒</option>
            </select>
          </label>
          <label><input v-model="greetingCaption" type="checkbox" :disabled="!!faceMode || !faceGreeting">显示问候气泡</label>
          <label><input v-model="greetingVoice" type="checkbox" :disabled="!!faceMode || !faceGreeting">朗读问候</label>
        </div>
      </div>
      <button v-if="faceMode" class="btn" @click="stopFace">停止人脸识别</button>
    </section>
    </div>
    <p v-if="error" role="alert">{{error}}</p>
  </div>
</template>

<style scoped>
.vision-panel{width:100%;min-width:0;max-width:1200px;margin:0 auto;display:grid;gap:16px;container-type:inline-size}
.vision-panel p,.vision-panel h2,.vision-panel h3{margin:0}
.vision-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.vision-workspace{display:grid;grid-template-columns:minmax(0,1.65fr) minmax(255px,1fr);gap:clamp(12px,2vw,24px);align-items:start}
.vision-workspace.image-workspace{grid-template-columns:minmax(0,1fr)}
.vision-heading p,.feed-title h3{overflow-wrap:anywhere}
.feed-title,.line-key{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:.65em}
.lines-toggle,.observation-options label,.response-options label{display:inline-flex;gap:.45em;align-items:center}
.vision-panel input[type=checkbox]{accent-color:var(--accent)}
.line-key{justify-content:flex-start;font-size:.85em;color:var(--muted,var(--text))}
.line-key .face-key:before,.hand-key:before{content:'';display:inline-block;width:.8em;height:.22em;background:#56a28d;margin:0 .4em .18em 0}
.line-key .hand-key:before{background:#bf861d}
.observation-options{display:flex;flex-wrap:wrap;gap:.7em 1em;margin:0;padding:.75em .85em;border:1px solid var(--border);border-radius:10px}
.observation-options legend{padding:0 .3em;color:var(--muted,var(--text));font-size:.85em}
.vision-fold{border-top:1px solid var(--border);padding-top:.75em}
.vision-panel summary{cursor:pointer}
.vision-fold[open] summary{margin-bottom:.65em}
.response-options{display:grid;gap:.65em}
.vision-preview,.vision-settings{display:grid;gap:12px;padding:16px;border:1px solid var(--border);border-radius:16px;background:var(--card)}
.demo-profile{display:inline-flex;gap:2px;padding:3px;border-radius:10px;background:var(--input)}
.demo-profile button{padding:5px 12px;border:1px solid transparent;border-radius:7px;color:inherit;background:none;font:inherit;cursor:pointer}
.demo-profile button[aria-pressed=true]{color:var(--accent);border-color:currentColor;font-weight:600}
.demo-caption{flex-basis:100%;line-height:1.5}
.vision-demo{height:320px;position:relative;overflow:hidden;border-radius:12px;background:var(--input)}
.moving-target{position:absolute;transform:translate(-50%,-50%);width:14px;height:14px;
  background:#ffe58c;border-radius:50%;border:2px solid #774922;pointer-events:none;
  box-shadow:0 0 0 3px #fff9,0 0 0 7px #efb84b66,0 4px 14px #633a2866}
.object-side{position:absolute;bottom:15%;display:flex;align-items:center;gap:.5em;
  padding:.55em .75em;border-radius:999px;border:1px solid var(--border);cursor:pointer;
  font:inherit;font-size:.85em;color:var(--text);background:var(--card)}
.object-side.left{left:4%}.object-side.right{right:4%}
.object-side::before{content:'';width:.65em;height:.65em;border-radius:50%;border:1px solid currentColor}
.object-side[aria-pressed=true]{border-color:var(--accent)}
.object-side[aria-pressed=true]::before{background:#ffe58c;border-color:#91652d;box-shadow:0 0 0 3px #efb84b45}
.vision-feed{position:relative;margin:auto;max-width:100%;overflow:hidden;border-radius:12px}
.watch-outline{position:absolute;box-sizing:border-box;border:1px dashed white;box-shadow:0 0 0 1px #24393d99;pointer-events:none}
.vision-feed video{display:block}
.change-region{position:absolute;box-sizing:border-box;padding:0;border:2px solid var(--accent,currentColor);border-radius:6px;background:transparent;box-shadow:inset 0 0 0 1px white,0 0 0 1px #0006;cursor:zoom-in}
.change-region:focus-visible{outline:3px solid white;outline-offset:-5px}
.nod-feedback{display:flex;align-items:center;gap:.6em}
.nod-feedback span{color:var(--accent,currentColor);font-size:.8em;transition:transform .18s ease}
.nod-feedback span.lowered{transform:translateY(.3em)}
.observation-summary{display:grid;gap:.6em;padding:.85em 1em;border-radius:12px;background:var(--input);border:1px solid var(--border)}
.summary-title,.summary-counts{display:flex;align-items:center;gap:.85em;flex-wrap:wrap}
.summary-title button{margin-left:auto}
.summary-counts b{font-variant-numeric:tabular-nums;font-size:1.2em}
@media(prefers-reduced-motion:reduce){.nod-feedback span{transition:none}}
.vision-actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap}
.vision-file{position:relative;overflow:hidden;cursor:pointer}
.vision-file input{position:absolute;inset:0;width:100%;height:100%;opacity:0;cursor:pointer}
.vision-file:focus-within{outline:2px solid var(--accent);outline-offset:2px}
.vision-panel video,.vision-panel img{width:100%;max-height:480px;object-fit:contain;background:var(--card);border-radius:12px}
.vision-panel textarea,.vision-panel select{max-width:100%;padding:8px 12px;background:var(--input);color:var(--text);border:1px solid var(--border);border-radius:8px}
.vision-answer{white-space:pre-wrap;overflow-wrap:anywhere}
[role=alert]{color:var(--err)}
.capture-status{display:flex;align-items:center;gap:.45rem;color:var(--muted,var(--text));font-size:.88rem}
.capture-status:before{content:'';width:.45rem;height:.45rem;border-radius:50%;background:currentColor}
.capture-status.active:before{background:var(--accent)}
.source-bar{display:flex;align-items:center;flex-wrap:wrap;gap:.4rem;padding:.3rem;border-radius:12px;background:var(--input);border:1px solid var(--border)}
.source-bar .btn,.settings-switch button{font:inherit;font-size:.88rem;background:transparent;color:var(--text);border:0;border-radius:8px;padding:.45em .65em;cursor:pointer}
.source-bar .source-end{margin-inline-start:auto;color:var(--muted,var(--text))}
.source-bar button[aria-pressed=true],.settings-switch button[aria-pressed=true]{background:var(--card);color:var(--text);box-shadow:0 0 0 1px var(--border);font-weight:600;opacity:1}
.source-bar .btn:not(:disabled):hover,.settings-switch button:hover{background:color-mix(in srgb,var(--accent) 10%,var(--card))}
.settings-switch{display:grid;grid-template-columns:1fr 1fr;gap:.25rem;background:var(--input);border:1px solid var(--border);border-radius:12px;padding:.25rem}
.settings-group,.live-response{display:grid;gap:.75rem;min-width:0}
.live-response{border-inline-start:3px solid var(--accent);padding:.2rem .85rem;gap:.35rem;font-size:.9rem}
.live-response h4{margin:0}.setup-hint{font-size:.88rem;color:var(--muted,var(--text))}
.vision-preview,.vision-settings{min-width:0}
@container(max-width:670px){.vision-workspace{grid-template-columns:minmax(0,1fr)}}
</style>
