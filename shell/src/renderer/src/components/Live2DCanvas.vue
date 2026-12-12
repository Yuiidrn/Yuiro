<script setup lang="ts">
import { alphaHeadCrop, previewCrop } from '../avatar/previewCrop'
import { installExpressionBlinkOrder } from '../avatar/expressionBlinkOrder'
import {beginFrameProbe} from '../avatar/frameProbe'
import {runCoreWorkerProbe} from '../avatar/coreWorkerProbe'
import { installExpressionRequests } from '../avatar/expressionRequests'
import { onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { Application, Ticker, settings, SCALE_MODES, UPDATE_PRIORITY } from 'pixi.js'
// 我们的模型是 .moc3 (Cubism 4/5)，须用 cubism4 入口，依赖 index.html 里的全局 Live2DCubismCore
import { Live2DModel } from 'pixi-live2d-display/cubism4'
import type { Live2DManifest } from '@shared'
import { useAppearance } from '../composables/useAppearance'
import { randomIdleDelay, useAvatarIdlePref } from '../composables/useAvatarIdlePref'
import { idleCandidates, resolveExpression, resolveMotion } from '../avatar/avatarSlots'
import type { AvatarPlaybackReceipt } from '../../../shared/engine-protocol'
import type { Presence } from '../avatar/presence'
import { ExpressionBaseline } from '../avatar/expressionBaseline'
import { IntentLease } from '../avatar/intentLease'
import { modelAssetUrl } from '../avatar/modelUrl'
import { installPhysicsPoseOrder } from '../avatar/physicsPoseOrder'
import { LimbReturn } from '../avatar/limbReturn'
import { gazeTarget, GazeActivity, applyGaze, followPose } from '../avatar/gaze'
import { ListeningReaction, shouldAcknowledgeListening, type ListeningSample } from '../avatar/listeningReaction'
import { replyPose } from '../avatar/replyPose'
import { deliveryDirection,listeningDirection,semanticListeningDirection,attentionOffset,expressionMood,type ExpressionDirection } from '../avatar/expressionDirection'
import { CameraAttention, type PreviewSide } from '../avatar/cameraAttention'
import { AttentionPursuit } from '../avatar/attentionPursuit'
import { SpeechRhythm } from '../avatar/speechRhythm'
import { commitPoseHandoff } from '../avatar/poseHandoff'
import { useEmbodiedPref } from '../composables/useEmbodiedPref'
import type { VisionAttentionFrame, VisionObjectFocus, VisionObjectUpdate } from '../../../shared/engine-protocol'
import { EmotionAfterglow, CompanionGlance, breathDelta, installExpressionWeight, stopExpressionTail } from '../avatar/companionDynamics'
import { decidePerformance, replyMotionSlot, type PerformanceDecision } from '../avatar/performanceDecision'
import { useElectronRelativeMouse } from '../composables/useElectronRelativeMouse'
import { useAvatarClickPref } from '../composables/useAvatarClickPref'
import { motionKey } from '../avatar/clickFeedback'
import { applyLipSync } from '../avatar/lipSync'
import { BOTTOM_RESERVE, SIDE_MARGIN } from '../layout'
import { alphaHit, type AlphaMask } from '../utils/alphaHit'
import { useContourPref } from '../composables/useContourPref'

Live2DModel.registerTicker(Ticker)
settings.SCALE_MODE = SCALE_MODES.LINEAR

/** 兜底模型路径：外部未指定时用它（引擎配置读不到时的最后一道兜底）。 */
const DEFAULT_MODEL_PATH = '/live2d/hiyori/Hiyori.model3.json'
const { appearance } = useAppearance()

// chatOffset：聊天坞展开时窗口向左扩出的宽度，模型区整体右移该距离
// modelPath：由外部（App.vue 读引擎 persona.model_path）指定要加载的模型
const emit=defineEmits<{receipt:[value:AvatarPlaybackReceipt];ready:[path:string];failed:[path:string,message:string]}>()
let activeReceipt:{intent_id:string;session_id:string}|null=null
function finishReceipt(phase:'finished'|'cancelled'){
  if(cameraAttention.looking){
    cameraAttention.finishGlance()
    // 回看中途被接管时，下一帧从已呈现的真实姿态起步，不再扣掉上一段的点头。
    attentionPursuit.reset()
    beginPoseReturn()
  }
  if(activeReceipt)emit('receipt',{type:'avatar:receipt',...activeReceipt,phase})
  activeReceipt=null
}
const props = defineProps<{ mouthOpen: number; sampleMouth?:(at?:number)=>number; listeningSample?:()=>ListeningSample | undefined; playbackClock?:()=>number; playbackActive?:(at?:number)=>boolean; presence?:Presence; chatOffset?: number; modelPath?: string;preview?:boolean;previewExact?:boolean;bottomReserve?:number;performanceOnly?:boolean }>()

/** 当前生效的模型路径（可被 switchModel 在运行时更换）。 */
const currentModelPath = ref(props.modelPath || DEFAULT_MODEL_PATH)

/* 画布自始至终只有一块：换模型只替换 stage 上的模型，不重建画布与渲染器。 */

const canvasRef = ref<HTMLCanvasElement>()
const loadError = ref('')
let app: Application | null = null
let model: any = null
let tickerCb: (() => void) | null = null
let idlePlaybackRevision:number|null=null
let idleFinishTimer:number|null=null
let idleTimer: number | null = null // 待机调度定时器

/**
 * 当前模型的语义清单（主进程读取 model3 + motion3 Meta）。
 * 空 = 还没读到/读取失败：此时只按具体名工作，不猜任何动作（退化为"只演表情"）。
 */
const manifest = ref<Live2DManifest | null>(null)
/** 待机行为偏好（localStorage 共享，调试台可实时调整） */
const clickPref=useAvatarClickPref()
let lastClick='',lastClickAt=0
const idlePref = useAvatarIdlePref()
const embodied=useEmbodiedPref()
const liveListening=new ListeningReaction()
const cameraAttention=new CameraAttention(()=>props.listeningSample?.()),attentionPursuit=new AttentionPursuit(),speechRhythm=new SpeechRhythm()
let cameraOwns=false,attentionSource='none',attentionTarget:[number,number]|null=null
let objectTilt=0
let direction:ExpressionDirection=deliveryDirection('')
let listenerUntil=0,listenerStarted=0,lastDiagnosticAt=0
const performanceTrace:{at:number;x:number;y:number;z:number;source:string;rhythm:number}[]=[]
let rhythmWeight=0
let frameProbeActive=false
let coreProbeController:AbortController|null=null
function reactWithDirection(plan:ExpressionDirection|null):boolean {
  if(!plan||!model||props.preview||props.performanceOnly||!embodied.config.value.listening||!idlePref.reactiveEnabled.value||!intentLease.accepts(1,Date.now())||sdkMotionActive||replyEngaged)return false
  direction=plan;listenerUntil=Date.now()+2200;listenerStarted=performance.now();replyGestureSlot=plan.emotion
  replyPoseValues={...(lastRenderedPose||{})};stopIdle();stopModelMotion()
  applyAvatarIntent({expression_slot:embodied.config.value.emotion?plan.emotion:undefined,duration_ms:2200,priority:1,source:'user-reaction'})
  recordDecision({scene:'listening',slot:'',reason:plan.reason,motion:null})
  return true
}
const relativeMouse=useElectronRelativeMouse()
const gazeActivity=new GazeActivity()
let gazeOwns=false,gazeWeight=0
const limbReturn=new LimbReturn()
let motionReturn: { values:Record<string,number>; cameraReleasedAt?:number } | null = null
let lastRenderedPose:Record<string,number> | null = null
let replyNodAt=-Infinity
let replyGestureSlot=''
let pendingReplyGesture=0
let replyFeedbackCount=0
let replyEngaged=false
let replyStartedAt=0
let replyAccentAt=0
let pendingReplyMotion:{slot:string;expires:number}|null=null
let replyPoseValues:Record<string,number>={}
const afterglow=new EmotionAfterglow(),companionGlance=new CompanionGlance()
function clearAfterglow():void{
  if(afterglow.active())stopExpressionTail(model?.internalModel?.motionManager?.expressionManager)
  afterglow.clear()
}
let transitionOwned=false
let pendingAfterglow='',replyMotionOwned=false,replyMotionPlayed=false
const performanceDecisions:(PerformanceDecision&{atMs:number})[]=[]
function recordDecision(decision:PerformanceDecision):void{
  performanceDecisions.push({...decision,atMs:performance.now()})
  if(performanceDecisions.length>16)performanceDecisions.shift()
  console.log('[avatar-decision]',decision.scene,decision.slot||'none',decision.reason)
  if(!props.preview)try{localStorage.setItem('yuiro-avatar-decision',JSON.stringify({model:currentModelPath.value,...decision,at:Date.now()}))}catch{/* 诊断不阻断表演 */}
}
function startAfterglow():boolean{
  if(replyMotionOwned||sdkMotionActive)return false
  const slot=pendingAfterglow;pendingAfterglow=''
  // 差值衰减的终点是SDK底帧；持续非中性基线不能先淡没，再突然恢复。
  const baseline=expressionBaseline.current()
  if(baseline&&manifest.value?.expressions.find(e=>e.name===baseline)?.slot!=='neutral'){
    if(slot)recordDecision({scene:'reply',slot,reason:'persistent-expression-owner',motion:null})
    return false
  }
  return idlePref.reactiveEnabled.value&&idlePref.afterglowEnabled.value&&intentLease.accepts(1,Date.now())
    &&afterglow.begin(slot,performance.now(),idlePref.afterglowMs.value)
}
const returnParameterIds=['ParamAngleX','ParamAngleY','ParamAngleZ','ParamBodyAngleX','ParamBodyAngleZ','ParamEyeBallX','ParamEyeBallY']
let renderedMouth=0
let resizeObserver: ResizeObserver | null = null
// 窗口贴合模型：仅首次量出真实尺寸后上报一次（避免循环）
let fitReported = false
// 模型基准尺寸（CSS px，scale=1 时的真实大小），首次量出后缓存，
// 之后布局只用它计算 scale，绝不再用 getBounds() 实时测已缩放的包围盒
// （否则会得到"已缩放尺寸→再缩放"的反馈，表现为长按/拖动时模型持续膨胀）。
let baseModelW = 0
let baseModelH = 0
// 最近一次布局结果（CSS px，相对画布左上角），供括号菜单做悬停命中
let layout = { cx: 0, cy: 0, w: 0, h: 0 }
// 模型在窗口中的包围盒（client 坐标，响应式）——状态泡定位 / 悬停命中共用
const modelRect = ref<{ left: number; top: number; width: number; height: number } | null>(null)
// 上一次应用的父容器尺寸，无变化则跳过 layoutModel，避免 ResizeObserver 自激振荡
let lastW = 0
let lastH = 0

function deviceResolution(): number {
  return Math.min(window.devicePixelRatio || 1, 2)
}

function measureModelBaseSize(): void {
  if (baseModelW > 0 && baseModelH > 0) return
  let mw = 0, mh = 0
  // 方式1（最可靠）：先在 scale=1 下量真实渲染包围盒
  try {
    if (model.getBounds) {
      model.scale.set(1, 1)
      const b = model.getBounds()
      if (b && b.width > 0 && b.height > 0) { mw = b.width; mh = b.height }
    }
  } catch { /* ignore */ }
  // 方式2：canvas 画布像素尺寸兜底
  if (!mw || !mh) {
    const info = model?.internalModel?.canvasSize
    if (info) { mw = Number(info.width) || 0; mh = Number(info.height) || 0 }
  }
  // 方式3：model.width/height 兜底
  if (!mw || !mh) { mw = Number(model.width) || 1; mh = Number(model.height) || 1 }
  baseModelW = mw
  baseModelH = mh
}

function layoutModel(): void {
  if (!app || !model) return

  // 拖动/长按期间：只更新 modelRect 让功能泡/悬停区跟随窗口移动，
  // 不重算 scale、不读 getBounds、不触发 fit（拖动只改位置不改尺寸）。
  if ((window as any).__yuiroDragging) {
    const rect = canvasRef.value?.getBoundingClientRect()
    if (rect && layout.w > 1) {
      modelRect.value = {
        left: rect.left + layout.cx - layout.w / 2,
        top: rect.top + layout.cy - layout.h / 2,
        width: layout.w,
        height: layout.h,
      }
    }
    return
  }

  // screen 是 CSS px（renderer.width 会乘 resolution，HiDPI 下不可用）
  const w = app.renderer.screen.width
  const h = app.renderer.screen.height

  // 仅在基准尺寸缺失时测量一次，之后稳定复用，杜绝反馈放大
  measureModelBaseSize()
  const mw = baseModelW || 1
  const mh = baseModelH || 1

  // 首次拿到真实模型尺寸 → 窗口贴合（模型 + 底部功能区，消除透明空白）
  if (!props.preview && !fitReported && mw > 1 && mh > 1) {
    fitReported = true
    console.log('[live2d] fit first report', JSON.stringify({ mw, mh }))
    void window.yuiro?.fitWindowToModel({ width: Math.round(mw), height: Math.round(mh) })
  }

  // 模型区 = 窗口扣除左侧聊天坞、两侧交互余量与底部状态泡余量；
  // 模型永不进入余量区 → 括号图标/状态泡/聊天坞物理上不可能遮挡模型
  const zoneX = props.chatOffset ?? 0
  const margin=props.preview?(props.previewExact?0:16):SIDE_MARGIN
  const availW = Math.max(w - zoneX - margin * 2, 40)
  const availH = Math.max(h - (props.preview?(props.previewExact?0:24):Math.max(BOTTOM_RESERVE,props.bottomReserve??BOTTOM_RESERVE)), 40)
  const fit = Math.min(availW / mw, availH / mh) * (props.preview ? (props.previewExact?1:0.85) : appearance.value.fillRatio)
  // 放大允许裁切，不能用高度上限吞掉用户的缩放参数。
  const scale = fit > 0 ? fit : 1e-6
  model.scale.set(scale, scale)
  model.anchor.set(0.5, 0.5)
  // 水平：可用区正中 + 用户调的水平偏移（调试台「UI」页）
  const cx = zoneX + margin + availW / 2 + (props.preview?0:appearance.value.xOffset)
  const preferredY = availH * (props.preview ? 0.5 : appearance.value.yOffset)
  const cy = preferredY
  model.x = cx
  model.y = cy
  layout = { cx, cy, w: mw * scale, h: mh * scale }

  // 同步响应式包围盒（client 坐标）
  const rect = canvasRef.value?.getBoundingClientRect()
  if (rect && layout.w > 1) {
    modelRect.value = {
      left: rect.left + cx - layout.w / 2,
      top: rect.top + cy - layout.h / 2,
      width: layout.w,
      height: layout.h,
    }
  }
}

function handleResize(): void {
  if (!app || !canvasRef.value) return
  const parent = canvasRef.value.parentElement
  if (!parent) return
  const w = parent.clientWidth
  const h = parent.clientHeight
  if (w <= 0 || h <= 0) return
  // 尺寸无变化则跳过 resize，但仍调 layoutModel（拖动分支只更新 modelRect，
  // 让功能泡/悬停区跟随窗口移动；非拖动分支才会真正重排）。
  const sizeChanged = !(w === lastW && h === lastH)
  if (sizeChanged) {
    lastW = w
    lastH = h
    app.renderer.resolution = deviceResolution()
    app.renderer.resize(w, h)
  }
  layoutModel()
}

/**
 * 卸载当前模型 —— 但**保留 Pixi Application 与 WebGL 上下文**。
 *
 * 为什么换模型不能销毁 Application：
 * 销毁会连带销毁 WebGL 上下文，触发 Cubism 的 updateWebGLContext()，
 * 而那时 `renderer._clippingManager` 已被释放，于是抛出
 * "Cannot set properties of undefined (setting '_currentFrameNo')"。
 * 而且重建上下文还要连带重建画布、重新 resize 窗口 —— 正是"窗口异常扩张"的来源。
 * 只把 stage 上的模型换掉，渲染器全程复用，两个问题一并消失。
 */
let modelRevision = 0
const contourPref = useContourPref()
const maskView = ref<HTMLCanvasElement>()
const contour = shallowRef<AlphaMask | null>(null)
const contourStats = { samples: 0, totalMs: 0, maxMs: 0, lastMs: 0, lastAt: 0, error: '' }
const sampleCanvas = document.createElement('canvas')
// 每秒最多读八次缩小后的遮罩。允许浏览器加速 WebGL 到小画布的缩放，避免强制软件绘制。
const sampleContext = sampleCanvas.getContext('2d', { willReadFrequently: false })
function sampleContour(): void {
  if(props.preview)return
  const now = performance.now()
  if (now - contourStats.lastAt < 125 || !model || !canvasRef.value || !sampleContext) return
  contourStats.lastAt = now
  const started = performance.now()
  try {
    const rect = canvasRef.value.getBoundingClientRect()
    if (!rect.width || !rect.height) return
    const ratio = Math.min(1, 256 / Math.max(rect.width, rect.height))
    const w = Math.max(1, Math.round(rect.width*ratio)), h = Math.max(1, Math.round(rect.height*ratio))
    if (sampleCanvas.width !== w || sampleCanvas.height !== h) { sampleCanvas.width = w; sampleCanvas.height = h }
    sampleContext.clearRect(0, 0, w, h)
    sampleContext.drawImage(canvasRef.value, 0, 0, w, h)
    const pixels = sampleContext.getImageData(0,0,w,h)
    const alpha = new Uint8Array(w*h)
    for (let i=0;i<alpha.length;i++) alpha[i]=pixels.data[i*4+3]
    contour.value = { width:w,height:h,alpha,left:rect.left,top:rect.top,cssWidth:rect.width,cssHeight:rect.height }
    window.dispatchEvent(new Event('yuiro-contour-updated'))
    if (maskView.value && contourPref.debug.value) {
      maskView.value.width=w;maskView.value.height=h
      for(let i=0;i<alpha.length;i++){pixels.data[i*4]=0;pixels.data[i*4+1]=230;pixels.data[i*4+2]=120;pixels.data[i*4+3]=alpha[i]>=contourPref.threshold.value?150:0}
      maskView.value.getContext('2d')?.putImageData(pixels,0,0)
    }
    contourStats.error=''
  } catch (e) { contour.value=null;contourStats.error=String(e) }
  const ms=performance.now()-started
  contourStats.samples++;contourStats.lastMs=ms;contourStats.totalMs+=ms;contourStats.maxMs=Math.max(contourStats.maxMs,ms)
}
function hitContour(x:number,y:number,radius=contourPref.tolerance.value):boolean {
  return !loadError.value && alphaHit(contour.value,x,y,contourPref.threshold.value,radius)
}
let restoreExpressionBlink=()=>{}
let restoreExpressionRequests=()=>{}
let restoreExpressionWeight=()=>{}
let restorePhysicsPose=()=>{}
let physicsPoseFrames=0,physicsPoseMismatch=0,physicsInputs:Record<string,number>={},secondaryPose:Record<string,number>={}
const physicsInputIds=['ParamAngleX','ParamAngleY','ParamAngleZ','ParamBodyAngleX','ParamBodyAngleZ']
let restoreBreath=()=>{}
function unloadModel(): void {
  if (canvasRef.value) canvasRef.value.dataset.modelReady = "false"
  coreProbeController?.abort()
  restoreExpressionWeight();restoreExpressionWeight=()=>{}
  restorePhysicsPose();restorePhysicsPose=()=>{};physicsPoseFrames=0;physicsPoseMismatch=0;physicsInputs={};secondaryPose={}
  restoreBreath();restoreBreath=()=>{}
  clearAfterglow();companionGlance.reset();pendingAfterglow='';replyMotionOwned=false;replyMotionPlayed=false;performanceDecisions.length=0
  pendingReplyMotion=null
  liveListening.cancel()
  cameraAttention.clear();attentionPursuit.reset();speechRhythm.reset();cameraOwns=false;attentionSource='none';attentionTarget=null;listenerUntil=0;direction=deliveryDirection('');replyGestureSlot='';performanceTrace.length=0
  restoreExpressionRequests();restoreExpressionRequests=()=>{}
  restoreExpressionBlink();restoreExpressionBlink=()=>{}
  finishReceipt('cancelled')
  motionRequestRevision++;sdkMotionActive=false;speechGestureActive=false;listeningGestureActive=false
  lastListeningGestureAt=-Infinity
  modelRevision++
  expressionBaseline.reset()
  intentLease.reset()
  lastIdleMotion = ''
  lastSpeechGestureAt = 0
  lastClick='';lastClickAt=0
  idlePlaybackRevision=null;limbReturn.clear();gazeActivity.reset();gazeOwns=false;gazeWeight=0;motionReturn=null;lastRenderedPose=null;replyNodAt=-Infinity;pendingReplyGesture=0;replyEngaged=false;replyPoseValues={}
  stopIdle()
  // 清单与模型绑定：换模型必须重新读，否则会拿旧模型的槽位去解析
  manifest.value = null
  if (model && app) {
    try { app.stage.removeChild(model) } catch { /* ignore */ }
  }
  try { model?.destroy?.({ children: true }) } catch { /* ignore */ }
  model = null

  // 尺寸相关缓存必须复位：否则新模型会沿用旧模型的基准尺寸，算出错误缩放
  baseModelW = 0
  baseModelH = 0
  layout = { cx: 0, cy: 0, w: 0, h: 0 }
  modelRect.value = null
  // 表现状态一并复位：新模型的面部参数名可能完全不同，留着旧状态会误报/误回落
  avatarState.value = { expression: '', motion: '', motionIndex: null, until: 0 }
  clearReleaseTimer()
  motionPreviewIdx = -1
  previewIndex = -1

  // 注意：这里刻意**不复位 fitReported**。
  // 复位会让新模型再次触发 fitWindowToModel，按它的原始尺寸 resize 窗口
  // （1280×1380 这种大模型就会把窗口撑爆）—— 需求是"在原位置上变化"。
  // 窗口尺寸保持不变，新模型由 layoutModel() 按可用区域自动缩放适配。
}

/** 确保 Pixi Application 存在（全程只创建一次，换模型时复用）。 */
function ensureApp(): void {
  if (app || !canvasRef.value) return
  app = new Application({
    view: canvasRef.value,
    autoStart: true,
    backgroundAlpha: 0,
    antialias: true,
    autoDensity: true,
    resolution: deviceResolution(),
    // 不使用 resizeTo：由我们手动 handleResize 控制，避免 Pixi 内部
    // 与 ResizeObserver 叠加导致尺寸抖动/自激，进而让 layoutModel 反复放大模型。
    // 必须保留绘制缓冲：鼠标穿透/悬停的像素采样（drawImage 读 canvas）
    // 在合成后才发生，不保留会采到全透明 → 整窗穿透卡死
    preserveDrawingBuffer: true,
  })
  handleResize()

  tickerCb = () => {
    if(pendingReplyMotion){
      if(!replyEngaged||performance.now()>pendingReplyMotion.expires)pendingReplyMotion=null
      else if(!sdkMotionActive&&intentLease.accepts(1,Date.now())&&performance.now()-lastReplyMotionAt>=4000){
        const slot=pendingReplyMotion.slot;pendingReplyMotion=null;tryReplyMotion(slot)
      }
    }
    const rect=modelRect.value,now=Date.now(),mx=relativeMouse.x.value,my=relativeMouse.y.value
    const settings=embodied.config.value
    const look=(!props.performanceOnly&&!sdkMotionActive&&(props.preview||
      (idlePref.reactiveEnabled.value&&settings.camera&&settings.gaze&&settings.gazeAmount>0&&
       (!props.presence||props.presence==='idle'))))
      ? cameraAttention.look(now,performance.now(),settings.mirror) : null
    if(cameraAttention.looking&&!look)cancelPerformance()
    objectTilt=look?.tilt??0
    const allowed=!look&&!props.preview&&!props.performanceOnly&&idlePref.reactiveEnabled.value&&!sdkMotionActive&&intentLease.accepts(1,now)
    const enabled=!!rect&&allowed&&idlePref.gazeEnabled.value&&idlePref.gazeStrength.value>0&&avatarState.value.until<=now
    const near=enabled&&Math.abs(mx-(rect!.left+rect!.width/2))<rect!.width*1.5&&Math.abs(my-(rect!.top+rect!.height*.2))<rect!.height*1.5
    const was=gazeOwns
    gazeOwns=gazeActivity.step(mx,my,near,now,idlePref.gazeHoldMs.value)
    if(gazeOwns&&!was){
      beginPoseReturn();
      stopModelMotion()
      avatarState.value.motion='';avatarState.value.motionIndex=null
    }else if(was&&!gazeOwns&&!sdkMotionActive&&avatarState.value.until<=now){beginPoseReturn();startIdle(true)}
    const dt=app?.ticker.deltaMS??16
    const mm=model?.internalModel?.motionManager
    const cameraTarget=embodied.config.value.camera?cameraAttention.target(now):null
    const priorCamera=cameraOwns
    cameraOwns=!!look||(allowed&&!gazeOwns&&settings.gaze&&settings.gazeAmount>0&&!!cameraTarget)
    if(cameraOwns&&!priorCamera){
      beginPoseReturn();stopIdle();stopModelMotion()
    }
    else if(priorCamera&&!cameraOwns&&!gazeOwns&&!sdkMotionActive&&avatarState.value.until<=now){
      beginPoseReturn(!cameraTarget && !replyEngaged && now>=listenerUntil)
      startIdle()
    }
    const wasListening=liveListening.pitch!==undefined
    const previousCount=liveListening.count
    const listen=allowed && props.presence==='listening' && settings.liveListening && settings.head &&
      settings.headAmount>0 && !gazeOwns && !replyEngaged && now>=listenerUntil && avatarState.value.until<=now
    const pitch=liveListening.step(performance.now(),listen?props.listeningSample?.():undefined,
      now-lastListeningGestureAt>=idlePref.gestureCooldownMs.value)
    if(liveListening.count!==previousCount){
      lastListeningGestureAt=now
      console.log('[live2d] 倾听停顿 · 轻点头')
    }
    if(wasListening && pitch===undefined && !gazeOwns && !cameraOwns && allowed)beginPoseReturn()
    attentionSource=look?.object?'object':gazeOwns?'mouse':cameraOwns?'camera':pitch!==undefined?'listener':allowed&&settings.gaze&&(replyEngaged||now<listenerUntil)?'intent':'none'
    attentionTarget=look?.target??(attentionSource==='mouse'?gazeTarget(mx,my,rect!,idlePref.gazeStrength.value)
      :attentionSource==='camera'?[cameraTarget![0]*(embodied.config.value.mirror?-.16:.16),-cameraTarget![1]*.13]
      :attentionSource==='listener'?[0,0]
      :attentionSource==='intent'?attentionOffset(direction.attention,performance.now()-(replyEngaged?replyStartedAt:listenerStarted)):null)
    if(attentionTarget){
      if(!gazeOwns){
        const amount=props.preview ? .7 : settings.gazeAmount
        attentionTarget[0]*=amount
        attentionTarget[1]*=amount
      }
      // 鼠标、镜头、对话共用实际呈现的起点，切换来源时无需等待另一条曲线追上。
      attentionPursuit.seed((lastRenderedPose?.ParamAngleX??0)/30,(lastRenderedPose?.ParamAngleY??0)/30,
        (lastRenderedPose?.ParamEyeBallX??0)/2,(lastRenderedPose?.ParamEyeBallY??0)/2)
      attentionPursuit.step(attentionTarget,dt,gazeOwns,gazeOwns||props.preview?1:settings.headAmount,
        props.preview||settings.head?look?.pitch??pitch:undefined,attentionSource==='camera',attentionSource==='object')
    }else attentionPursuit.reset()
    const speechTime=props.playbackClock?.()
    renderedMouth=props.sampleMouth?.(speechTime)??props.mouthOpen
    rhythmWeight=speechRhythm.step((speechTime??0)*1000,dt,renderedMouth,props.presence==='speaking'&&Number.isFinite(speechTime)&&props.playbackActive?.(speechTime)===true,allowed&&embodied.config.value.head&&replyEngaged)
    // 素材动作、鼠标接管时只退让，绝不另外给头部/身体叠一条随机轨道。
    const free=!!model&&!props.preview&&!props.performanceOnly&&idlePref.reactiveEnabled.value&&idlePref.glanceEnabled.value
      &&!gazeOwns&&!cameraOwns&&attentionSource==='none'&&gazeWeight<.005&&!sdkMotionActive&&!replyMotionOwned&&avatarState.value.until<=now
      &&!!mm?.isFinished?.()&&(props.presence==='idle'||(replyEngaged&&props.presence==='speaking'))
    companionGlance.step(performance.now(),dt,free,idlePref.glanceStrength.value)
    if(afterglow.active()&&(!idlePref.afterglowEnabled.value||!idlePref.reactiveEnabled.value||afterglow.weight(performance.now())<=0)){
      clearAfterglow();restorePresenceExpression()
    }
    // 仅保留诊断权重和释放后的待机微动缓冲，不重复平滑眼球。
    gazeWeight=avatarState.value.until>now?0:gazeWeight+(Number(gazeOwns)-gazeWeight)*(1-Math.exp(-dt/120))
    model?.update?.(app?.ticker.deltaMS ?? 16)
  }
  app.ticker.add(tickerCb)
  app.ticker.add(sampleContour, undefined, UPDATE_PRIORITY.UTILITY)

  const parent = canvasRef.value.parentElement
  if (parent) {
    resizeObserver = new ResizeObserver(handleResize)
    resizeObserver.observe(parent)
  }
  window.addEventListener('resize', handleResize)
}

/** 彻底拆解（仅组件卸载时调用）：这时才销毁 Application。 */
function teardown(): void {
  app?.ticker.remove(sampleContour)
  unloadModel()
  if (tickerCb && app) {
    try { app.ticker.remove(tickerCb) } catch { /* ignore */ }
  }
  tickerCb = null
  resizeObserver?.disconnect()
  resizeObserver = null
  window.removeEventListener('resize', handleResize)
  try { app?.destroy(true, { children: true }) } catch { /* ignore */ }
  app = null
}

/** 切换到另一个 Live2D 模型（同路径再调一次 = 重新加载）。 */
async function switchModel(path: string): Promise<void> {
  await loadModel(path)
}

// 外部更换 modelPath（例如读到了引擎配置里的新值）时自动重载
watch(() => props.modelPath, (p) => {
  if (p && p !== currentModelPath.value) void loadModel(p)
})

async function loadModel(path?: string): Promise<void> {
  contour.value=null
  if (!canvasRef.value) return
  ensureApp()
  if (!app) return
  unloadModel()
  const revision = modelRevision

  const modelPath = path || currentModelPath.value || DEFAULT_MODEL_PATH
  currentModelPath.value = modelPath
  const assetUrl = modelAssetUrl(modelPath, window.location.href)
  // 重置上一次的错误（HMR / 重载后 ref 仍可能保留旧 loadError）
  loadError.value = ''

  // 调试：验证模型 JSON 是否可达
  if (window.location.protocol !== 'file:') fetch(assetUrl).then(r => {
    if (revision === modelRevision && !r.ok) loadError.value = `[Live2D] HTTP ${r.status} 访问 ${modelPath}`
  }).catch(err => {
    if (revision === modelRevision) loadError.value = `[Live2D] 网络错误: ${err.message}`
  })

  try {
    const loaded = await Live2DModel.from(assetUrl, {
      autoUpdate: false,
      // SDK默认会在motionFinish后自动续播Idle，绕过本项目的停顿和让位。
      // 指向不存在的内部组，让所有待机动作只由startIdle调度。
      idleMotionGroup: '__yuiro_external_idle__',
      // v0.5.0 起 autoInteract 已废弃，改由这两项分别控制。
      // 都关掉：避免模型自建交互管理器、持有已销毁渲染器的引用
      autoHitTest: false,
      autoFocus: false,
    })
    if (revision !== modelRevision || !app) {
      loaded.destroy({ children: true })
      return
    }
    model = loaded
    app.stage.addChild(model)
    // 先跑一帧让模型几何就绪，layoutModel 里的 getBounds 才能拿到真实尺寸
    model.update?.(0)
    layoutModel()

    // ── 待机 + 模型清单（S53）──
    // 以前是 startRandomMotion('Idle') 播完立刻续播，等于"随机动作永远不停"；
    // 现在只播 idle 语义槽位、播完停顿数秒，表情固定在 neutral。
    const mm = model.internalModel?.motionManager as any
    const internal = model.internalModel as any
    // SDK 默认会额外叠加同一 focus 到头、眼和身体；由本组件统一写入，避免双重控制。
    internal.updateFocus=()=>{}
    restoreExpressionBlink=installExpressionBlinkOrder(internal)
    restoreExpressionRequests=installExpressionRequests(internal.motionManager?.expressionManager)
    restoreExpressionWeight=installExpressionWeight(internal.motionManager?.expressionManager,
      ()=>props.preview||props.performanceOnly?1:(afterglow.active()?afterglow.weight(performance.now()):1)*(embodied.config.value.emotion?Math.min(1,embodied.config.value.emotionAmount):0))
    const breath=internal.breath
    if(typeof breath?.updateParameters==='function'){
      const updateBreath=breath.updateParameters
      const update=function(this:any,core:any,dt:number){
        return updateBreath.call(this,core,breathDelta(dt,performance.now(),!props.preview&&idlePref.reactiveEnabled.value&&idlePref.breathVariation.value))
      }
      breath.updateParameters=update
      restoreBreath=()=>{if(breath.updateParameters===update)breath.updateParameters=updateBreath}
    }
    limbReturn.capture(internal.coreModel)
    internal.on('afterMotionUpdate',()=>{
      if(revision===modelRevision)limbReturn.step(internal.coreModel,app?.ticker.deltaMS??16,sdkMotionActive||!mm.isFinished?.(),!props.preview&&!props.performanceOnly&&((replyEngaged&&intentLease.accepts(1,Date.now()))||replyMotionOwned||speechGestureActive))
    })
    const gazeIds=new Set<string>(internal.coreModel.getModel().parameters.ids)
    const headIds=new Set(['ParamAngleX','ParamAngleY'].filter(id=>gazeIds.has(id)))
    const eyeIds=new Set(['ParamEyeBallX','ParamEyeBallY'].filter(id=>gazeIds.has(id)))
    const canTurn=gazeIds.has('ParamBodyAngleX')&&headIds.has('ParamAngleX')
    let turning=false
    restorePhysicsPose=installPhysicsPoseOrder(internal,()=>{
      if(revision!==modelRevision)return
      const now=Date.now()
      const listening=now<listenerUntil&&!replyEngaged
      const controlsFree=!props.preview&&!props.performanceOnly&&idlePref.reactiveEnabled.value&&!sdkMotionActive&&intentLease.accepts(1,now)
      const composed=(replyEngaged||listening)&&controlsFree&&embodied.config.value.head&&(avatarState.value.until<=now||listening)
      const tracking=(controlsFree||cameraAttention.looking)&&attentionTarget!==null
      const followHead=tracking&&!composed&&(attentionSource==='listener'||gazeOwns||(cameraOwns&&(props.preview||embodied.config.value.head)))
      // 鼠标/素材动作接管时不能残留上一帧的微游离。
      if(!gazeOwns&&!cameraOwns&&attentionSource==='none'&&gazeWeight<.005&&!sdkMotionActive&&!replyMotionOwned&&mm.isFinished?.()&&avatarState.value.until<=Date.now()){
        if(gazeIds.has('ParamEyeBallX'))internal.coreModel.addParameterValueById('ParamEyeBallX',companionGlance.x)
        if(gazeIds.has('ParamEyeBallY'))internal.coreModel.addParameterValueById('ParamEyeBallY',companionGlance.y)
      }
      const headOnly=attentionSource==='listener'&&(!embodied.config.value.gaze||!embodied.config.value.gazeAmount)
      // 双人接话间隙已无脸部目标，倾听动作仍在。让躯干跟着回正的头部，
      // 避免待机底帧抢先把身体转向尚未确认的另一人。
      const activeTurn=(cameraOwns||attentionSource==='listener')&&followHead&&
        (props.preview||embodied.config.value.headAmount>0)
      const turnBody=canTurn&&activeTurn
      const tiltHead=activeTurn&&cameraAttention.looking&&gazeIds.has('ParamAngleZ')
      // 眼球可能继续跟随。退出头身控制时，使用实际末帧替代接管前的回正起点。
      if(turning&&!activeTurn&&!sdkMotionActive&&!composed){
        beginPoseReturn(motionReturn?.cameraReleasedAt!==undefined)
      }
      turning=activeTurn
      if(motionReturn&&!sdkMotionActive){
        // 丢失时立刻放开镜头目标。先向中间回正，再淡入待机偏角，避免复核间隙反向甩头。
        const released=motionReturn.cameraReleasedAt
        const idleMix=released==null||tracking||composed?1:
          Math.max(0,Math.min(1,(performance.now()-released-90)/150))
        let settled=idleMix===1
        for(const [id,from] of Object.entries(motionReturn.values)){
          if((turnBody&&id==='ParamBodyAngleX')||(tiltHead&&id==='ParamAngleZ'))continue
          const eye=id.startsWith('ParamEye')
          if((tracking&&eye&&!headOnly)||(followHead&&(id==='ParamAngleX'||id==='ParamAngleY')))continue
          const rest=internal.coreModel.getParameterValueById(id)
          const target=eye||id==='ParamAngleX'||id==='ParamAngleY'||id==='ParamBodyAngleX'
            ?rest*idleMix:rest
          const next=followPose(from,target,app?.ticker.deltaMS??16,eye)
          motionReturn.values[id]=next
          internal.coreModel.setParameterValueById(id,next)
          if(Math.abs(target-next)>(eye?.005:.15))settled=false
        }
        if(settled)motionReturn=null
      }
      if(tracking)applyGaze(internal.coreModel,headOnly?headIds:followHead?gazeIds:eyeIds,
        attentionPursuit.headX,attentionPursuit.headY,1,attentionPursuit)
      if(turnBody){
        const base=internal.coreModel.getParameterValueById('ParamBodyAngleX')
        const yaw=attentionPursuit.bodyYaw(lastRenderedPose?.ParamBodyAngleX??base,base,app?.ticker.deltaMS??16)
        internal.coreModel.setParameterValueById('ParamBodyAngleX',yaw)
      }
      if(tiltHead){
        const base=internal.coreModel.getParameterValueById('ParamAngleZ')
        const tilt=objectTilt*(props.preview?1:embodied.config.value.headAmount)
        const roll=attentionPursuit.glanceRoll(lastRenderedPose?.ParamAngleZ??base,base,tilt,app?.ticker.deltaMS??16)
        internal.coreModel.setParameterValueById('ParamAngleZ',roll)
      }
      lastRenderedPose={}
      const nodTime=performance.now()-replyNodAt
      if(pendingReplyGesture&&performance.now()>pendingReplyGesture)pendingReplyGesture=0
      if(pendingReplyGesture&&!gazeOwns&&!sdkMotionActive&&avatarState.value.until<=Date.now()){
        replyNodAt=performance.now();pendingReplyGesture=0
      }
      if(nodTime>=0&&nodTime<850&&!gazeOwns&&!sdkMotionActive&&avatarState.value.until<=Date.now()){
        const tilt=['thinking','shy','surprised'].includes(replyGestureSlot)
        const id=tilt?'ParamAngleZ':'ParamAngleY'
        const delta=(tilt?2.5:-2)*Math.pow(Math.sin(Math.PI*nodTime/850),2)
        if(gazeIds.has(id))internal.coreModel.setParameterValueById(id,internal.coreModel.getParameterValueById(id)+delta)
      }else if(gazeOwns||sdkMotionActive)replyNodAt=-Infinity
      for(const id of returnParameterIds)if(gazeIds.has(id))lastRenderedPose[id]=internal.coreModel.getParameterValueById(id)
      if(composed){
        const strength=idlePref.replyMotionStrength.value*embodied.config.value.headAmount*(listening?direction.intensity:1)
        const target=replyPose(expressionMood(replyGestureSlot),performance.now()-(listening?listenerStarted:replyStartedAt),renderedMouth,strength,performance.now()-(listening?listenerStarted:replyAccentAt),
          {character:embodied.role.value,speaker:direction.speaker,reason:direction.reason})
        const cadence=direction.rhythm==='gentle'?.4:direction.rhythm==='lively'?1:.65
        target.ParamAngleY-=rhythmWeight*1.8*cadence*strength
        // 说听时只对合成后的目标做一次 followPose，避免叠加两个头部追踪延迟。
        if(attentionTarget){
          if(gazeOwns){target.ParamAngleX=attentionTarget[0]*30;target.ParamAngleY+=attentionTarget[1]*30}
          else {target.ParamAngleX+=attentionTarget[0]*22*embodied.config.value.headAmount;target.ParamAngleY+=attentionTarget[1]*18*embodied.config.value.headAmount}
        }
        for(const [id,value] of Object.entries(target))if(gazeIds.has(id)){
          const from=replyPoseValues[id]??internal.coreModel.getParameterValueById(id)
          const next=followPose(from,value,app?.ticker.deltaMS??16,false)
          replyPoseValues[id]=next;internal.coreModel.setParameterValueById(id,next);lastRenderedPose[id]=next
        }
      }
      if(!props.preview&&!cameraAttention.looking&&Date.now()-lastDiagnosticAt>150){
        lastDiagnosticAt=Date.now()
        performanceTrace.push({at:performance.now(),x:internal.coreModel.getParameterValueById('ParamAngleX'),
          y:internal.coreModel.getParameterValueById('ParamAngleY'),z:internal.coreModel.getParameterValueById('ParamAngleZ'),source:attentionSource,rhythm:rhythmWeight})
        if(performanceTrace.length>90)performanceTrace.shift()
        try{localStorage.setItem('yuiro-embodied-status',JSON.stringify({role:embodied.role.value,model:currentModelPath.value,
          direction,attention:attentionSource,rhythmBeats:speechRhythm.count,material:sdkMotionActive,trace:performanceTrace.slice(-35)}))}catch{/* 诊断失败不影响演出 */}
      }
      const ids=mm.lipSyncIds as string[] | undefined
      if(ids?.length)applyLipSync(internal.coreModel,ids,renderedMouth)
      physicsInputs=Object.fromEntries(physicsInputIds.filter(id=>gazeIds.has(id)).map(id=>[id,internal.coreModel.getParameterValueById(id)]))
    })
    // 只观测最终帧：物理之后不再改头/身体角度，避免布料读到另一套姿态。
    internal.on('beforeModelUpdate',()=>{
      if(revision!==modelRevision)return
      physicsPoseFrames++
      if(Object.entries(physicsInputs).some(([id,value])=>Math.abs(internal.coreModel.getParameterValueById(id)-value)>.001))physicsPoseMismatch++
      secondaryPose=Object.fromEntries([...gazeIds].filter(id=>/Stall|SodeFrill/.test(id)).map(id=>[id,internal.coreModel.getParameterValueById(id)]))
    })
    mm?.on?.('motionFinish',()=>{
      if(revision===modelRevision&&sdkMotionActive){
        if(replyMotionOwned){
          const clip=manifest.value?.motions.find(m=>m.group===avatarState.value.motion&&m.index===avatarState.value.motionIndex)
          recordDecision({scene:'reply',slot:clip?.slot||'',reason:'sdk-finished',motion:clip||null})
        }
        completeAppearance()
      }else if(revision===modelRevision){
        if(idlePlaybackRevision===motionPlaybackRevision)limbReturn.adoptRest(internal.coreModel)
        else limbReturn.begin()
        beginPoseReturn()
      }
    })
    mm?.on?.('motionLoadError', (err: unknown) => {
      console.error('[live2d] motionLoadError:', err)
    })
    await loadManifest(modelPath, revision)
    if (revision !== modelRevision) return
    // 日常姿势来自本角色idle素材，避免未播完idle就以moc零值作为双臂下垂的回落点。
    const idle=idleCandidates(manifest.value,idlePref.maxDurationMs.value,idlePref.fixedMotion.value)[0]
    const authored=manifest.value?.motions.find(m=>m.group===idle?.group&&m.index===idle?.index)
    if(authored)try{
      const response=await fetch(new URL(authored.file,new URL(assetUrl,window.location.href)).href,{signal:AbortSignal.timeout(2000)})
      const data=await response.json()
      if(revision!==modelRevision)return
      console.log('[avatar-pose] authored idle baseline',authored.file,limbReturn.seedAuthored(data.Curves||[]))
    }catch(error){console.warn('[avatar-pose] idle baseline unavailable',String(error))}
    releaseToIdle()
    startIdle()
    requestAnimationFrame(()=>requestAnimationFrame(()=>{if(revision===modelRevision){
      if (canvasRef.value) canvasRef.value.dataset.modelReady = 'true'
      emit('ready',modelPath)
    }}))

  } catch (e: any) {
    if (revision !== modelRevision) return
    console.error('[Live2D] 加载失败:', e)
    loadError.value = '[Live2D] 加载失败: ' + (e?.message || String(e))
    emit('failed', modelPath, loadError.value)
  }
}

/* 口型不再挂 watch —— 改由每帧 ticker 在 model.update 之前写入（见 ensureApp），
   否则动作曲线会把口型覆盖掉。这里只留一个说明，避免后人又加回 watch。 */

/** 模型在窗口中的包围盒（client 坐标），供括号菜单悬停命中。 */
function getModelRect(): { left: number; top: number; width: number; height: number } | null {
  return modelRect.value
}

/* ── 模型清单 / 待机调度（S53）─────────────────────────────────────────── */

/** 读取当前模型的语义清单（失败只降级，不影响渲染）。 */
async function loadManifest(path: string, revision = modelRevision): Promise<void> {
  try {
    const loaded = (await window.yuiro?.inspectPetModel?.(path)) ?? null
    if (revision !== modelRevision) return
    manifest.value = loaded
    const m = manifest.value
    console.log(
      '[live2d] manifest:', m?.expressions.length ?? 0, '表情 /',
      m?.motions.length ?? 0, '动作 / idle 候选', m?.index.idle.length ?? 0,
      m ? `（未识别 ${m.coverage.unmappedExpressionCount} 表情 / ${m.coverage.unmappedMotionCount} 动作）` : '',
    )
    for (const w of m?.warnings ?? []) console.warn('[live2d]', w)
  } catch (e) {
    if (revision !== modelRevision) return
    manifest.value = null
    console.warn('[live2d] 读取模型清单失败（退化为"只演表情"）:', e)
  }
}

function stopIdle(): void {
  if(idleFinishTimer!==null){clearTimeout(idleFinishTimer);idleFinishTimer=null}
  if (idleTimer !== null) {
    window.clearTimeout(idleTimer)
    idleTimer = null
  }
}

/**
 * 待机调度：只从 idle 槽位里挑动作，**播完停顿数秒**再播下一个。
 *
 * - 池子为空（模型没有 idle 资源 / 偏好被关闭）→ 完全静止，只留呼吸与眨眼；
 * - 表演进行中（`until > now`）主动让位，1 秒后再看；
 * - 用 NORMAL 优先级播放，不会打断正在进行的表演。
 */
let lastIdleMotion = ''
const expressionBaseline = new ExpressionBaseline()
const intentLease = new IntentLease()
watch(()=>props.performanceOnly,value=>{if(value){stopIdle();gazeOwns=false;gazeWeight=0;companionGlance.reset()}else startIdle()})
function startIdle(immediate=false): void {
  stopIdle()
  if(props.preview||props.performanceOnly)return
  if (!model || !idlePref.enabled.value) return
  const pool = idleCandidates(manifest.value, idlePref.maxDurationMs.value,idlePref.fixedMotion.value)
  if (!pool.length) return

  const tick = (): void => {
    idleTimer = null
    if (!model) return
    if (replyEngaged || afterglow.active() || gazeOwns || cameraOwns || avatarState.value.until > Date.now() || (idlePref.reactiveEnabled.value && props.presence && props.presence !== 'idle')) {
      idleTimer = window.setTimeout(tick, 1000)
      return
    }
    const alternatives = pool.filter((motion) => `${motion.group}#${motion.index}` !== lastIdleMotion)
    const candidates = alternatives.length ? alternatives : pool
    const pick = candidates[Math.floor(Math.random() * candidates.length)]
    lastIdleMotion = `${pick.group}#${pick.index}`
    const played = playMotion(pick.group, pick.index, 2 /* MotionPriority.NORMAL */,ok=>{
      if(!ok)return
      const playback=motionPlaybackRevision,revision=modelRevision
      idlePlaybackRevision=playback
      const duration=motionDurationMs(pick.group,pick.index)||pick.durationMs||2600
      idleFinishTimer=window.setTimeout(()=>{
        idleFinishTimer=null
        if(revision===modelRevision&&playback===motionPlaybackRevision&&!sdkMotionActive&&!replyMotionOwned){
          limbReturn.adoptRest(model?.internalModel?.coreModel)
          stopModelMotion();beginPoseReturn()
          avatarState.value.motion='';avatarState.value.motionIndex=null
        }
      },duration+100)
    })
    const hold = played || pick.durationMs || 2600
    idleTimer = window.setTimeout(
      tick,
      hold + randomIdleDelay(idlePref.intervalMinMs.value, idlePref.intervalMaxMs.value),
    )
  }

  // 进入待机先停顿一下，避免刚加载 / 刚演完就立刻抽动
  idleTimer = window.setTimeout(
    tick,
    immediate?0:randomIdleDelay(idlePref.intervalMinMs.value, idlePref.intervalMaxMs.value),
  )
}

/** 回到待机表情：优先模型的 neutral 槽位，没有就回落默认。 */
function releaseToIdle(): void {
  const neutral = resolveExpression(manifest.value, { expression_slot: 'neutral' })
  applyExpression(neutral.from === 'slot' ? neutral.name : '')
  avatarState.value.motion = ''
  avatarState.value.motionIndex = null
}

// ── 头像意图通道（表情 / 动作 / 回落）─────────────────────────────────────
/**
 * 桌宠表现的**唯一入口**：表情 + 动作 + "演完自动回落"的时长。
 *
 * 为什么收成一个入口：此前表情、动作、待机循环三处各自直接调 model.expression /
 * startRandomMotion，于是留下三个反复出现的坑 ——
 *   1) 表演结束后没人负责收表情：引擎若没发后续意图，表情就永远挂着；
 *   2) 表情名 / 动作组 / 动作索引不存在时**静默无效**，看起来像"随机不生效"；
 *   3) 动作优先级混乱：调试台预览会被待机循环顶掉，点了像没反应。
 * 现在统一在这里：校验 → 应用 → 排定回落 → 结果记进 avatarState 供调试台显示。
 *
 * 时长优先级：运行时真实动作时长 > 意图里的 duration_ms > 0（0 = 不排回落）。
 * 这条"带 duration 才算一次表演、不带就是常驻状态"的规则正好对上引擎语义：
 * perform 带 duration_ms，emotion:set 不带 → 情绪一直有效直到下次变化。
 */
interface AvatarIntentPayload {
  object_focus?:VisionObjectFocus
  source?:string
  intent_id?:string
  session_id?:string
  priority?: number
  emotion?: string | null
  expression?: string | null
  /** 语义槽位（S53）：具体名不可用时由模型清单解析 */
  expression_slot?: string | null
  motion?: string | null
  motion_index?: number | null
  /** 语义槽位（S53）：具体组不可用时由模型清单解析 */
  motion_slot?: string | null
  /** 表演名（仅日志） */
  performance?: string | null
  duration_ms?: number
}

/** 当前生效的表现状态（调试台可读："现在在演什么 / 还要多久"）。 */
const avatarState = ref({
  expression: '',
  motion: '',
  motionIndex: null as number | null,
  /** 回落时间戳（0 = 常驻，不回落） */
  until: 0,
})

// 仅发布非敏感表现状态，供同源调试台观测；预览组件不覆盖真实模型。
watch([avatarState,()=>props.presence,currentModelPath],()=>{
  if(props.preview)return
  try{localStorage.setItem('yuiro-avatar-status',JSON.stringify({
    model:currentModelPath.value,presence:props.presence||'idle',...avatarState.value,at:Date.now()
  }))}catch{/* 存储不可用不阻断演出 */}
},{deep:true})

/** 回落定时器：新意图进来会替换它，所以只对"最后一次表演"生效。 */
let releaseTimer: number | null = null
let previewPaused=false,previewReleaseRemaining=0

function clearReleaseTimer(): void {
  if (releaseTimer !== null) {
    window.clearTimeout(releaseTimer)
    releaseTimer = null
  }
  avatarState.value.until = 0
}

/** 排定"演完回落"：时长到了把表情收回默认（引擎不发消息也不会一直挂着）。 */
let motionRequestRevision = 0
let sdkMotionActive = false
let speechGestureActive = false
let listeningGestureActive = false
function cancelPerformance():void{
  liveListening.cancel()
  beginPoseReturn()
  transitionOwned=false
  clearAfterglow();pendingAfterglow='';replyMotionOwned=false;replyMotionPlayed=false;companionGlance.reset()
  replyEngaged=false;replyPoseValues={};
  pendingReplyMotion=null
  listenerUntil=0;speechRhythm.reset();attentionPursuit.reset();cameraOwns=false;attentionSource='none';attentionTarget=null
  direction=deliveryDirection('');replyGestureSlot=''
  pendingReplyGesture=0;replyNodAt=-Infinity;
  stopModelMotion()
  finishReceipt('cancelled');completeAppearance()
}
watch(idlePref.afterglowMs,value=>{
  if(!afterglow.active())return
  afterglow.retime(performance.now(),value)
  if(!afterglow.active()){stopExpressionTail(model?.internalModel?.motionManager?.expressionManager);restorePresenceExpression()}
})
function stopModelMotion():void {
  limbReturn.begin()
  ;(model?.internalModel?.motionManager as any)?.stopAllMotions?.()
}
function completeAppearance():void{
  if(listenerUntil){listenerUntil=0;beginPoseReturn()}
  if(replyEngaged)replyPoseValues={...(lastRenderedPose||{})}
  if(sdkMotionActive){beginPoseReturn();limbReturn.begin()}
  motionRequestRevision++
  sdkMotionActive=false
  speechGestureActive=false;
  listeningGestureActive=false;
  replyMotionOwned=false;
  // 部分角色资源自带Loop=true；时长兜底回落也必须停止SDK循环，不能只清UI状态。
  stopModelMotion()
  finishReceipt('finished')
  clearReleaseTimer();intentLease.reset()
  if(!startAfterglow()&&!afterglow.active())restorePresenceExpression()
  avatarState.value.motion='';avatarState.value.motionIndex=null
  startIdle()
}
function beginPoseReturn(fromCamera=false):void{
  if(lastRenderedPose)motionReturn={values:{...lastRenderedPose},
    cameraReleasedAt:fromCamera?performance.now():undefined}
}
function scheduleRelease(durationMs: number): void {
  clearReleaseTimer()
  if (!(durationMs > 0)) return
  avatarState.value.until = Date.now() + durationMs
  releaseTimer = window.setTimeout(completeAppearance, durationMs)
}

/**
 * 应用表情（含校验）：空串 = 回落默认。
 * 返回是否真的应用成功 —— 调用方可据此提示"这个名字当前模型没有"。
 */
function applyExpression(name: string): boolean {
  const target = String(name ?? '').trim()
  const em = (model?.internalModel?.motionManager as any)?.expressionManager
  if (!target) {
    try { em?.resetExpression?.() } catch { /* 模型未就绪：忽略 */ }
    avatarState.value.expression = ''
    return true
  }
  const known = listExpressions()
  if (known.length && !known.includes(target)) {
    console.warn(`[live2d] 当前模型没有表情「${target}」（可用：${known.join('、') || '无'}）`)
    return false
  }
  try {
    model?.expression?.(target)
    avatarState.value.expression = target
    return true
  } catch (e) {
    console.warn('[live2d] 应用表情失败:', e)
    return false
  }
}

/**
 * 播放动作（组名 + 可选索引；不传索引 = 该组随机）。
 * 返回**实际播放到的时长**（ms；0 = 失败或读不到）。
 *
 * 用 PriorityForce 而非默认优先级：调试台「试播」与引擎表演都必须能打断
 * 正在播的待机动作，否则会出现"点了没反应"（S34 反馈过）。
 */
let motionPlaybackRevision = 0
function playMotion(group: string, index?: number | null, priority = 3 /* FORCE */, onStarted?:(ok:boolean)=>void): number {
  const mm = (model?.internalModel?.motionManager as any)
  if (!mm) return 0
  const groups = listMotions()
  const hit = groups.find((g) => g.group === group)
  if (!hit) {
    console.warn(`[live2d] 当前模型没有动作组「${group}」（可用：${groups.map((g) => g.group).join('、') || '无'}）`)
    return 0
  }
  const idx = index === undefined || index === null
    ? Math.floor(Math.random() * hit.count)
    : Number(index)
  if (!Number.isInteger(idx) || idx < 0 || idx >= hit.count) {
    console.warn(`[live2d] 动作索引越界：${group}#${idx}（该组共 ${hit.count} 个）`)
    return 0
  }
  try {
    if(priority>=3){
      commitPoseHandoff(model?.internalModel?.coreModel,lastRenderedPose)
      if(idlePlaybackRevision===motionPlaybackRevision)limbReturn.adoptRest(model?.internalModel?.coreModel)
      idlePlaybackRevision=null;motionReturn=null;limbReturn.cancel()
    }
    const revision=modelRevision
    const request=motionRequestRevision,playback=++motionPlaybackRevision
    const settle=(ok:boolean)=>{
      if(revision!==modelRevision||request!==motionRequestRevision||playback!==motionPlaybackRevision)return
      if(!ok){
        console.warn(`[live2d] 动作未启动：${group}#${idx}`)
        if(avatarState.value.motion===group&&avatarState.value.motionIndex===idx){
          avatarState.value.motion='';avatarState.value.motionIndex=null
        }
      }
      onStarted?.(ok)
    }
    Promise.resolve(mm.startMotion?.(group, idx, priority)).then(
      ok=>settle(ok===true),
      error=>{console.warn('[live2d] 动作启动失败',error);settle(false)},
    )
    avatarState.value.motion = group
    avatarState.value.motionIndex = idx
    return motionDurationMs(group, idx)
  } catch (e) {
    console.warn('[live2d] 播放动作失败:', e)
    return 0
  }
}

/**
 * 读该动作的真实时长（ms）。
 *
 * 优先问运行时自己：动作数据就在内存里，比任何外部时长表都准
 * （引擎那份 duration 表是手维护的，换模型就对不上）。探测失败返回 0，
 * 由调用方回落到引擎给的 duration_ms。
 */
function motionDurationMs(group: string, index: number): number {
  try {
    const mm: any = model?.internalModel?.motionManager
    const bucket = mm?.motionGroups?.[group]
    const motion = Array.isArray(bucket) ? bucket[index] : bucket?.motions?.[index]
    const d = motion?.getDuration?.() ?? motion?.duration
    if (typeof d === 'number' && d > 0) {
      // Cubism4 的时长可能是秒（<1000 视为秒），统一成毫秒
      return d < 1000 ? Math.round(d * 1000) : Math.round(d)
    }
  } catch { /* 探测失败：交给调用方回落 */ }
  return 0
}

/**
 * 应用一次"头像意图"（表情 + 动作 + 时长）。引擎 / 调试台 / 快捷键都走这里。
 *
 * S53：意图里可能只有**语义槽位**（引擎不写死模型私有坐标），这里结合当前模型的
 * 清单解析成具体资源：
 *   表情：具体名（校验存在）→ 槽位 → 不改 / 回落；
 *   动作：具体组#索引（校验存在）→ 槽位 → **没有就只演表情**（绝不随机凑一个）。
 */
function restorePresenceExpression():void{
  if(replyEngaged&&replyGestureSlot){
    const reply=resolveExpression(manifest.value,{expression_slot:replyGestureSlot})
    if(reply.from!=='none'){applyExpression(reply.name);return}
  }
  const thinking=idlePref.reactiveEnabled.value&&props.presence==='thinking'?resolveExpression(manifest.value,{expression_slot:'thinking'}):null
  const idle=resolveExpression(manifest.value,{expression_slot:'neutral'})
  applyExpression(thinking?.name||expressionBaseline.current()||idle.name||'')
}
let lastSpeechGestureAt = 0
let lastListeningGestureAt = -Infinity
watch([()=>props.presence,idlePref.reactiveEnabled],([presence],[previous])=>{
  if(presence==='listening'||!idlePref.reactiveEnabled.value){
    const active=afterglow.active();clearAfterglow();pendingAfterglow=''
    if(active&&intentLease.accepts(1,Date.now()))restorePresenceExpression()
  }
  if(!props.preview&&idlePref.reactiveEnabled.value&&presence&&presence!=='idle'){
    stopIdle()
    if(!sdkMotionActive&&!replyMotionOwned){
      beginPoseReturn();
      stopModelMotion()
    }
  }
  if(listeningGestureActive&&(!idlePref.reactiveEnabled.value||presence!=='thinking')){
    stopModelMotion()
    finishReceipt('cancelled');completeAppearance()
  }
  if(speechGestureActive&&(!idlePref.reactiveEnabled.value||props.presence==='idle'||props.presence==='listening')){
    stopModelMotion()
    finishReceipt('cancelled');completeAppearance()
  }
  if(!model||avatarState.value.until>Date.now()){
    if((previous==='listening'&&presence==='thinking')||presence==='speaking')recordDecision(
      decidePerformance(manifest.value,'nod',presence==='speaking'?'speech':'listening',idlePref.gestureMaxMs.value,!model?'model-not-ready':'higher-priority-owner'))
    return
  }
  if(!afterglow.active())restorePresenceExpression()
  const now=Date.now()
  if(previous==='listening'&&presence==='thinking'&&(gazeOwns||!idlePref.reactiveEnabled.value||now-lastListeningGestureAt<idlePref.gestureCooldownMs.value)){
    recordDecision(decidePerformance(manifest.value,'nod','listening',idlePref.gestureMaxMs.value,
      !idlePref.reactiveEnabled.value?'disabled':gazeOwns?'mouse-gaze-owner':'cooldown'))
  }
  if(!props.preview&&shouldAcknowledgeListening(previous,presence,idlePref.reactiveEnabled.value,
    avatarState.value.until>now,gazeOwns,now,lastListeningGestureAt,idlePref.gestureCooldownMs.value)){
    const decision=decidePerformance(manifest.value,'nod','listening',idlePref.gestureMaxMs.value)
    recordDecision(decision)
    const nod=decision.motion
    if(nod){
      lastListeningGestureAt=now
      applyAvatarIntent({motion:nod.group,motion_index:nod.index,duration_ms:nod.durationMs,priority:2,source:'listening-ack'})
      return
    }
  }
  if(!idlePref.reactiveEnabled.value||props.preview||props.presence!=='speaking')return
  if(now-lastSpeechGestureAt<idlePref.gestureCooldownMs.value){recordDecision(decidePerformance(manifest.value,'nod','speech',idlePref.gestureMaxMs.value,'cooldown'));return}
  const decision=decidePerformance(manifest.value,'nod','speech',idlePref.gestureMaxMs.value)
  recordDecision(decision)
  const nod=decision.motion
  // 只使用已映射的短动作；未知时长或大动作不用于说话微反应。
  if(!nod||nod.durationMs<=0||nod.durationMs>idlePref.gestureMaxMs.value)return
  lastSpeechGestureAt=now
  applyAvatarIntent({motion:nod.group,motion_index:nod.index,duration_ms:nod.durationMs,priority:2,source:'speech-gesture'})
})
function applyAvatarIntent(intent: AvatarIntentPayload, previewSide?: PreviewSide): void {
  if(props.performanceOnly&&intent.source!=='song-desktop')return
  const expr = resolveExpression(manifest.value, intent)
  if(expr.fallback)console.log('[avatar-resource] expression fallback',expr.fallback,expr.name)
  const rejectVision = (reason: 'busy' | 'model_unready' | 'no_motion' | 'stale') => {
    if (intent.source === 'vision' && intent.intent_id)
      emit('receipt', {type:'avatar:receipt', intent_id:intent.intent_id,
        session_id:intent.session_id || '', phase:'rejected', reason})
  }
  const focus=intent.source==='vision'?intent.object_focus:undefined
  if(focus&&!cameraAttention.matches(focus)){
    rejectVision('stale')
    return
  }
  const settings=embodied.config.value
  const look=props.preview?previewSide:
    (idlePref.reactiveEnabled.value&&settings.camera&&settings.gaze&&settings.gazeAmount>0?focus:undefined)
  // 位置明确时由眼、头和当前语义表情完成这次短回应，不让通用全身素材覆盖视线。
  const motion = look?null:resolveMotion(manifest.value, intent)
  if (intent.source === 'vision' && (!model || (!look && !motion && expr.from === 'none'))) {
    rejectVision(!model ? 'model_unready' : 'no_motion')
    return
  }
  const temporary = !!look || Number(intent.duration_ms ?? 0) > 0 || !!intent.motion || !!intent.motion_slot
  const transientExpression=intent.source==='reply-feedback'||intent.source==='sentence-emotion'||intent.source==='emotion'
  const priority = Number.isFinite(intent.priority) ? Number(intent.priority) : (temporary ? 3 : 1)
  if (!intentLease.accepts(priority, Date.now())) {
    rejectVision('busy')
    // 保存新的基础情绪，等当前表演结束再恢复，不破坏回落定时器。
    if (!temporary && !transientExpression && expr.from !== 'none') expressionBaseline.update(expr.name, false)
    return
  }
  transitionOwned=intent.source==='activity'||intent.source==='emotion'
  clearAfterglow();pendingAfterglow=''
  // 表情更新不应让当前整段动作的请求身份、租约和完成回执失效。
  if(!temporary&&(sdkMotionActive||replyMotionOwned)){
    if(expr.from!=='none'&&applyExpression(expr.name))expressionBaseline.update(expr.name,transientExpression)
    return
  }
  if(priority>=2){pendingReplyGesture=0;replyNodAt=-Infinity;pendingReplyMotion=null;listenerUntil=0}
  finishReceipt('cancelled')
  const request=++motionRequestRevision
  sdkMotionActive=false
  speechGestureActive=intent.source==='speech-gesture'
  listeningGestureActive=intent.source==='listening-ack'
  replyMotionOwned=intent.source==='reply-performance'
  let exprOk = true
  if (expr.from === 'reset') exprOk = applyExpression('')
  else if (expr.from !== 'none') exprOk = applyExpression(expr.name)
  if (expr.from !== 'none' && exprOk) expressionBaseline.update(expr.name, temporary||transientExpression)

  if (intent.source === 'vision' && !look && !motion && !exprOk) {
    rejectVision('no_motion')
    return
  }
  const engineMs = Number(intent.duration_ms ?? 0)
  /** 兜底时长：既没读到真实时长、意图也没带时，用它保证 idle 能恢复 */
  const FALLBACK_HOLD_MS = 2600
  let realMs = 0
  if (look) {
    stopModelMotion()
    avatarState.value.motion='';avatarState.value.motionIndex=null
    realMs=cameraAttention.beginGlance(look,intent.performance??intent.motion_slot??'',performance.now())
  } else if (motion) {
    realMs = playMotion(motion.group, motion.index,3,ok=>{
      if(request!==motionRequestRevision||!model)return
      if(!ok){
        if(replyMotionOwned)recordDecision({scene:'reply',slot:intent.motion_slot||'',reason:'motion-start-failed',motion:null})
        finishReceipt('cancelled');completeAppearance();return
      }
      sdkMotionActive=true
      if(replyMotionOwned)recordDecision({scene:'reply',slot:intent.motion_slot||'',reason:'started',motion:{group:motion.group,index:motion.index,durationMs:motionDurationMs(motion.group,motion.index)||motion.durationMs}})
      // 加载动作期间可能已经收到下一句。SDK启动后只恢复目前生效的脸。
      if(expr.from!=='none')applyExpression(avatarState.value.expression)
      const actual=motionDurationMs(motion.group,motion.index)||motion.durationMs||engineMs||2600
      intentLease.hold(priority,Date.now()+actual+500)
      scheduleRelease(actual+500) // SDK finish优先，额外宽限仅作丢事件兜底。
      if(activeReceipt)emit('receipt',{type:'avatar:receipt',...activeReceipt,phase:'started',duration_ms:actual})
    })
    // 运行时读不到真实时长 → 用清单里的 Meta.Duration（比引擎的手维护表更准）
    if (!realMs) realMs = motion.durationMs
  }
  // 调试/回归用：一行说清"这次到底演了什么"（console.debug 不干扰常规日志）
  console.debug(
    '[live2d] intent',
    intent.performance || intent.emotion || '',
    '→',
    expr.name || (expr.from === 'reset' ? '(默认)' : '(不变)'),
    motion ? `${motion.group}#${motion.index}` : '(无动作)',
  )

  const holdMs = realMs || (engineMs > 0 ? engineMs : 0) || (motion ? FALLBACK_HOLD_MS : intent.source==='emotion' ? 1800 : 0)
  intentLease.hold(priority, Date.now() + holdMs)
  if(intent.intent_id&&holdMs>0){
    activeReceipt={intent_id:intent.intent_id,session_id:intent.session_id||''}
    if(!motion){
      const focusMs=cameraAttention.requestedFocusMs
      emit('receipt',{type:'avatar:receipt',...activeReceipt,phase:'started',duration_ms:holdMs,
        ...(focusMs?{focus_ms:focusMs}:{})})
    }
  }
  // 有时长的都是"一次表演"：期间暂停待机，避免两套动作互相打断。
  // 只要暂停过就必须排一次回落，否则待机会永久停摆。
  if (holdMs > 0) stopIdle()
  scheduleRelease(motion?holdMs+10000:holdMs)

  if (expr.from !== 'none' && !exprOk && !motion && !look) {
    console.warn('[live2d] 本次意图没产生任何可见变化:', intent)
  }
  if (expr.from === 'concrete' && expr.name !== String(intent.expression)) {
    // 理论上不会发生（resolveExpression 只在存在时返回 concrete），留作防御
    console.warn('[live2d] 表情名与解析结果不一致:', intent.expression, expr)
  }
}

/* ── 动作 / 表情的动态枚举 ──────────────────────────────────────────────
 * 这里原本把动作组名与表情名写死成某一个模型专属（TapBody / 13 个、
 * expression1~7），一旦换成别的模型就全部失效。现在统一从运行时的
 * motionManager.definitions / expressionManager.definitions 读取，
 * 因此任何模型（hiyori 的 Idle/TapBody/Extra、肥牛的 TapBody、
 * mao_pro 的空组名…）都能正确列出自己的动作与表情。
 * ─────────────────────────────────────────────────────────────────── */

/** 当前模型可用的动作组（含每组动作数），已剔除空组。 */
function listMotions(): { group: string; count: number }[] {
  const mm = model?.internalModel?.motionManager as any
  const defs = mm?.definitions
  if (!defs || typeof defs !== 'object') return []
  return Object.keys(defs)
    .filter((k) => k && Array.isArray(defs[k]) && defs[k].length > 0)
    .map((k) => ({ group: k, count: defs[k].length }))
}

/** 当前模型可用的表情名。 */
function listExpressions(): string[] {
  const mm = model?.internalModel?.motionManager as any
  const defs = mm?.expressionManager?.definitions
  if (!Array.isArray(defs)) return []
  return defs.map((d: any) => String(d?.Name ?? '')).filter(Boolean)
}

/** 播放指定表情（名字来自 listExpressions）——调试台与快捷键都走这里。 */
function playExpression(name: string): void {
  applyExpression(name)
}

/** S14：逐个预览动作（Alt+M）——遍历运行时枚举到的第一组，不再写死组名。 */
let motionPreviewIdx = -1
function cycleMotionPreview(): string {
  const groups = listMotions()
  if (!groups.length) return '(该模型无可用动作)'
  motionPreviewIdx = (motionPreviewIdx + 1) % groups[0].count
  applyAvatarIntent({motion:groups[0].group,motion_index:motionPreviewIdx,priority:4,source:'manual-preview'})
  return `${groups[0].group} #${motionPreviewIdx + 1}`
}

/** S05：逐个预览表情（Alt+E）——同样改为运行时枚举。 */
let previewIndex = -1
function cycleExpressionPreview(): string {
  const list = listExpressions()
  if (!list.length) return '(该模型无可用表情)'
  previewIndex = (previewIndex + 1) % list.length
  playExpression(list[previewIndex])
  return list[previewIndex]
}

function playClickFeedback():boolean{
  if(!model||props.preview||props.performanceOnly||Date.now()-lastClickAt<600)return false
  const pool=clickPref.read(currentModelPath.value,manifest.value)
  if(!pool.enabled||!pool.motions.length)return false
  const alternatives=pool.motions.filter(x=>x!==lastClick)
  const choices=alternatives.length?alternatives:pool.motions
  const key=choices[Math.floor(Math.random()*choices.length)]
  const motion=manifest.value?.motions.find(x=>motionKey(x)===key)
  if(!motion)return false
  lastClick=key;lastClickAt=Date.now()
  applyAvatarIntent({motion:motion.group,motion_index:motion.index,duration_ms:motion.durationMs||2600,
    expression_slot:motion.slot==='thinking'?'thinking':['greet','celebrate'].includes(motion.slot)?'happy':undefined,priority:4})
  return true
}
let lastReplyMotionAt=-Infinity
function tryReplyMotion(slot:string):void{
  const motionSlot=replyMotionSlot(slot)
  // 新线索可以只换表情；上一句排队的动作此时也已过期。
  pendingReplyMotion=null
  if(sdkMotionActive||performance.now()-lastReplyMotionAt<4000){
    // 只保留最近内容意图，当前完整素材演完再接；不积压逐词动作队列。
    if(replyEngaged&&intentLease.accepts(1,Date.now())&&motionSlot){
      pendingReplyMotion={slot,expires:performance.now()+8000}
      recordDecision({scene:'reply',slot:motionSlot,reason:'deferred-latest-cue',motion:null})
    }
    return
  }
  const decision=decidePerformance(manifest.value,motionSlot,'reply',idlePref.replyMaxMs.value,
    !idlePref.replyMotionsEnabled.value?'disabled':!intentLease.accepts(1,Date.now())?'higher-priority-owner':'')
  recordDecision(decision)
  if(!decision.motion)return
  replyMotionPlayed=true;lastReplyMotionAt=performance.now()
  const motion=decision.motion
  applyAvatarIntent({expression_slot:embodied.config.value.emotion?slot:undefined,motion_slot:motionSlot||undefined,motion:motion.group,motion_index:motion.index,duration_ms:motion.durationMs,priority:1,source:'reply-performance'})
}
defineExpose({
  probeCoreWorker:async(frames=8)=>{
    if(!model||frameProbeActive||coreProbeController)throw Error('模型未就绪或已有求值诊断')
    const internal=model.internalModel as any,revision=modelRevision,controller=new AbortController()
    coreProbeController=controller
    try{
      const captured=await new Promise<{parameters:Float32Array;parts:Float32Array;ids:string[];minimum:Float32Array;maximum:Float32Array}>((resolve,reject)=>{
        const cleanup=()=>{clearTimeout(timer);internal.off('beforeModelUpdate',capture);controller.signal.removeEventListener('abort',cancel)}
        const cancel=()=>{cleanup();reject(Error('Core采样已取消'))}
        const capture=()=>{
          cleanup()
          if(controller.signal.aborted||revision!==modelRevision){reject(Error('Core采样已过期'));return}
          try{
          const raw=internal.coreModel.getModel()
          resolve({parameters:raw.parameters.values.slice(),parts:raw.parts.opacities.slice(),ids:Array.from(raw.parameters.ids),
            minimum:raw.parameters.minimumValues.slice(),maximum:raw.parameters.maximumValues.slice()})
          }catch(error){reject(error)}
        }
        const timer=window.setTimeout(()=>{cleanup();reject(Error('Core采样未取得实际帧'))},2000)
        controller.signal.addEventListener('abort',cancel,{once:true});internal.once('beforeModelUpdate',capture)
      })
      const coreUrl=document.querySelector<HTMLScriptElement>('script[src*="live2dcubismcore"]')?.src
      if(!coreUrl)throw Error('缺少当前Core来源')
      const result=await runCoreWorkerProbe({modelUrl:modelAssetUrl(currentModelPath.value,window.location.href),coreUrl,epoch:revision,frames,
        input:{parameters:captured.parameters,parts:captured.parts},ids:captured.ids,minimum:captured.minimum,maximum:captured.maximum,signal:controller.signal})
      if(controller.signal.aborted||revision!==modelRevision)throw Error('Core诊断已过期')
      return result
    }finally{controller.abort();if(coreProbeController===controller)coreProbeController=null}
  },
  measureFrameBudget:async(durationMs=3000)=>{
    if(!model||!app||frameProbeActive||coreProbeController)throw Error('模型未就绪或已有帧诊断')
    frameProbeActive=true
    const internal=model.internalModel as any,revision=modelRevision,started=performance.now()
    const initial={samples:contourStats.samples,ms:contourStats.totalMs,frames:physicsPoseFrames}
    let probe:ReturnType<typeof beginFrameProbe>|undefined
    try{
    probe=beginFrameProbe([
      {name:'pipeline-inclusive',object:internal,method:'update'},
      {name:'core-evaluation',object:internal.coreModel,method:'update'},
      {name:'motion',object:internal.motionManager,method:'update'},
      {name:'expression',object:internal.motionManager?.expressionManager,method:'update'},
      {name:'physics',object:internal.physics,method:'evaluate'},
      {name:'draw',object:internal.renderer,method:'drawModel'},
    ])
      await new Promise(resolve=>window.setTimeout(resolve,Math.max(500,Math.min(5000,Number.isFinite(durationMs)?durationMs:3000))))
      return {scope:'short synchronous inclusive phase probe; not GPU duration or naturalness score',aborted:revision!==modelRevision,
        elapsedMs:performance.now()-started,modelFrames:physicsPoseFrames-initial.frames,phases:probe.finish(),
        contour:{samples:contourStats.samples-initial.samples,totalMs:contourStats.totalMs-initial.ms}}
    }finally{probe?.finish();frameProbeActive=false}
  },
  receiveCameraAttention:(frame:VisionAttentionFrame,role:string,revision:number)=>{
    const accepted=cameraAttention.accept(frame,role,revision)
    if(accepted&&cameraAttention.looking&&!cameraAttention.look(Date.now(),performance.now(),false))cancelPerformance()
    return accepted
  },
  receiveObjectUpdate:(frame:VisionObjectUpdate)=>
    cameraAttention.update(frame,activeReceipt?.intent_id,Date.now(),performance.now()),
  getPreviewPoint:()=>props.preview?cameraAttention.previewPoint(performance.now()):null,
  clearCameraAttention:()=>{
    if(cameraAttention.looking)cancelPerformance()
    cameraAttention.clear()
  },
  getEmbodimentState:()=>({direction,listenerNods:liveListening.count,listenerPitch:liveListening.pitch,attention:attentionSource,camera:!!cameraAttention.target(),rhythmBeats:speechRhythm.count,trace:[...performanceTrace],settings:embodied.config.value}),
  reactToUser:(text:string)=>reactWithDirection(listeningDirection(text)),
  reactToSemantic:(category:string)=>reactWithDirection(semanticListeningDirection(category)),
  getRenderedMouth:()=>renderedMouth,
  getPhysicsPoseState:()=>({frames:physicsPoseFrames,mismatches:physicsPoseMismatch,inputs:{...physicsInputs},secondary:{...secondaryPose}}),
  pausePreview:(paused:boolean)=>{
    if(!props.preview||paused===previewPaused)return
    previewPaused=paused
    if(paused){previewReleaseRemaining=Math.max(0,avatarState.value.until-Date.now());if(releaseTimer!==null)window.clearTimeout(releaseTimer);releaseTimer=null;app?.ticker.stop()}
    else {if(previewReleaseRemaining>0)scheduleRelease(previewReleaseRemaining);previewReleaseRemaining=0;app?.ticker.start()}
  },
  preloadSong:async(cues:{motion?:string;index?:number;expression?:string}[])=>{
    const revision=modelRevision,mm=model?.internalModel?.motionManager
    if(!mm)throw Error('模型未就绪')
    const unique=new Map(cues.map(c=>[`${c.motion}#${c.index}:${c.expression}`,c]))
    for(const cue of unique.values()){
      let timer:ReturnType<typeof setTimeout>|undefined
      try{
        const tasks:Promise<unknown>[]=[]
        if(cue.motion!==undefined)tasks.push(mm.loadMotion(cue.motion,cue.index))
        if(cue.expression){const em=mm.expressionManager;const i=em?.getExpressionIndex(cue.expression);if(i>=0)tasks.push(em.loadExpression(i))}
        const result=await Promise.race([Promise.all(tasks),new Promise<never>((_,reject)=>{timer=setTimeout(()=>reject(Error('演出资源准备超时')),5000)})])
        if(result.some(v=>!v)||revision!==modelRevision)throw Error('演出资源失效或模型已切换')
      }finally{clearTimeout(timer)}
    }
  },
  getLimbPose:()=>{
    const core=model?.internalModel?.coreModel as any
    if(!core)return {}
    return Object.fromEntries(Array.from(core.getModel().parameters.ids as string[]).filter(id=>/arm|hand|shoulder|ude|^ParamBodyAngle/i.test(id)).map(id=>[id,core.getParameterValueById(id)]))
  },
  finishReplyFeedback:(cancelled=false)=>{
    if(cancelled){cancelPerformance();return}
    if(!replyEngaged)return
    pendingAfterglow=intentLease.accepts(1,Date.now())?replyGestureSlot:''
    replyEngaged=false;pendingReplyGesture=0;replyNodAt=-Infinity;replyPoseValues={}
    listenerUntil=0
    pendingReplyMotion=null
    if(!startAfterglow()&&!replyMotionOwned)restorePresenceExpression()
    beginPoseReturn();startIdle()
  },
  playReplyFeedback:(expression_slot?:string,gesture=true,source:'confirmed'|'semantic'='confirmed')=>{
    if(listenerUntil){listenerUntil=0;clearReleaseTimer();intentLease.reset()}
    // 工具反馈是低优先级过渡，正文首句到来时让位，不让思考动作锁住回答。
    if(transitionOwned)cancelPerformance()
    if(!model||props.preview||!idlePref.reactiveEnabled.value||!intentLease.accepts(1,Date.now())||(avatarState.value.until>Date.now()&&!replyMotionOwned)){
      recordDecision(decidePerformance(manifest.value,replyMotionSlot(expression_slot||''),'reply',idlePref.replyMaxMs.value,
        !model?'model-not-ready':props.preview?'preview':!idlePref.reactiveEnabled.value?'disabled':'higher-priority-owner'))
      return false
    }
    clearAfterglow();pendingAfterglow=''
    if(!replyEngaged)replyMotionPlayed=false
    direction=deliveryDirection(expression_slot||replyGestureSlot)
    if(source==='semantic')direction.reason='local-semantic-delivery'
    if(expression_slot&&embodied.config.value.emotion)applyAvatarIntent({expression_slot,priority:1,source:'reply-feedback'})
    if(!replyEngaged){
      limbReturn.captureTalk(model.internalModel.coreModel)
      replyGestureSlot=expression_slot||''
      replyPoseValues={...(lastRenderedPose||{})};replyStartedAt=performance.now();motionReturn=null
      stopIdle();
      stopModelMotion()
      avatarState.value.motion='';avatarState.value.motionIndex=null
    }
    replyEngaged=true
    replyGestureSlot=expression_slot||replyGestureSlot
    if(gesture)replyAccentAt=performance.now()
    tryReplyMotion(replyGestureSlot)
    console.log('[avatar-reply] accepted',expression_slot||'neutral',gesture?'gesture':'expression')
    replyFeedbackCount++
    return true
  },
  getReplyFeedbackState:()=>({accepted:replyFeedbackCount,slot:replyGestureSlot,pending:pendingReplyGesture>performance.now(),queuedMotion:pendingReplyMotion?.slot??null,active:replyEngaged,pose:{...replyPoseValues}}),
  getCompanionState:()=>({ready:!!model&&!!manifest.value,baselineExpression:expressionBaseline.current(),afterglow:afterglow.active(),weight:afterglow.weight(performance.now()),glance:{x:companionGlance.x,y:companionGlance.y},replyMotionOwned,performanceBusy:avatarState.value.until>Date.now(),decisions:[...performanceDecisions],settings:{afterglowEnabled:idlePref.afterglowEnabled.value,afterglowMs:idlePref.afterglowMs.value,glanceStrength:idlePref.glanceStrength.value,replyMotionsEnabled:idlePref.replyMotionsEnabled.value,replyMaxMs:idlePref.replyMaxMs.value}}),
  inspectCompanionCapabilities:()=>{
    const core=model?.internalModel?.coreModel?.getModel?.(),parameters=core?.parameters
    return {parameterCount:parameters?.count??0,drawableCount:core?.drawables?.count??0,
      parameters:parameters?Array.from(parameters.ids as string[]).map((id,index)=>({id,min:parameters.minimumValues[index],max:parameters.maximumValues[index],value:parameters.values[index]})).filter(p=>/Cheek|EyeBall|Angle|Mouth/.test(p.id)):[],
      localDeformationConfigured:false}
  },
  applySentenceEmotion:(emotion:string)=>{
    if(props.preview||props.performanceOnly||!idlePref.reactiveEnabled.value||!intentLease.accepts(1,Date.now()))return
    applyAvatarIntent({emotion,priority:1,source:'sentence-emotion'})
    if(replyEngaged){replyGestureSlot=emotion==='excited'?'surprised':emotion;tryReplyMotion(replyGestureSlot)}
  },
  playAgentReaction:(intent:AvatarIntentPayload)=>{
    if(props.preview||props.performanceOnly||!idlePref.reactiveEnabled.value||!idlePref.agentReactionsEnabled.value)return
    if(replyEngaged){
      recordDecision({scene:'agent',slot:intent.motion_slot||'',reason:'reply-already-presenting',motion:null})
      return
    }
    const motion=resolveMotion(manifest.value,intent)
    // 自动微反应只用有时长的短动作；超长/未知动作保留表情反馈。
    const short=motion&&motion.durationMs>0&&motion.durationMs<=idlePref.agentMaxMs.value
    recordDecision({scene:'agent',slot:intent.motion_slot||'',reason:!motion?'slot-missing':motion.durationMs<=0?'duration-unknown':!short?'over-scene-budget':'selected-full-clip',motion:short?motion:null})
    applyAvatarIntent({...intent,motion:short?motion.group:null,motion_index:short?motion.index:null,
      motion_slot:null,priority:2,source:'activity'})
  },
  preparePreview:async(intent:AvatarIntentPayload,valid:()=>boolean,side?:PreviewSide)=>{
    const revision=modelRevision,mm=model?.internalModel?.motionManager as any
    const motion=side?null:resolveMotion(manifest.value,intent)
    if(motion){
      let timer:ReturnType<typeof setTimeout>|undefined
      try{
        const loaded=await Promise.race([mm?.loadMotion(motion.group,motion.index),
          new Promise((_,reject)=>{timer=setTimeout(()=>reject(new Error('动作资源加载超时')),5000)})])
        if(!loaded)throw new Error('动作资源不可用')
      }finally{clearTimeout(timer)}
    }
    if(revision!==modelRevision||!valid())return false
    cancelPerformance();applyAvatarIntent({expression:''});applyAvatarIntent(intent,side)
    return true
  },
  capturePreview:(head=false)=>{
    const source=canvasRef.value
    if(!source||!app||layout.w<=1||layout.h<=1)return ''
    // layout是画布局部坐标；client包围盒会因页面滚动/吸顶改变，不能用于裁剪。
    const crop=previewCrop(layout,false,source.width,source.height,
      app.renderer.screen.width,app.renderer.screen.height)
    const output=document.createElement('canvas');output.width=180;output.height=240
    const ctx=output.getContext('2d')
    ctx?.drawImage(source,crop.sx,crop.sy,crop.sw,crop.sh,
      crop.dx,crop.dy,crop.dw,crop.dh)
    if(head&&ctx){
      const region=alphaHeadCrop(ctx.getImageData(0,0,180,240).data,180,240)
      const portrait=document.createElement('canvas');portrait.width=180;portrait.height=180
      if(region)portrait.getContext('2d')?.drawImage(source,
        crop.sx+(region.sx-crop.dx)*crop.sw/crop.dw,
        crop.sy+(region.sy-crop.dy)*crop.sh/crop.dh,
        region.sw*crop.sw/crop.dw,region.sh*crop.sh/crop.dh,6,6,168,168)
      return portrait.toDataURL('image/png')
    }
    return output.toDataURL('image/png')
  },
  playClickFeedback,
  getGazeState:()=>({
    owns:gazeOwns,weight:gazeWeight,
    focusX:gazeOwns?(lastRenderedPose?.ParamAngleX??0)/30:0,focusY:gazeOwns?(lastRenderedPose?.ParamAngleY??0)/30:0,
    eyeX:lastRenderedPose?.ParamEyeBallX,eyeY:lastRenderedPose?.ParamEyeBallY,
  }),
  cancelPerformance,
  hitContour,
  getContour: () => contour.value,
  contourStats,
  canvasRef,
  modelRect,
  getModelRect,
  getLocalModelRect:()=>({left:layout.cx-layout.w/2,top:layout.cy-layout.h/2,width:layout.w,height:layout.h}),
  applyAvatarIntent,
  cycleExpressionPreview,
  playMotion,
  cycleMotionPreview,
  // 模型更换与动作/表情枚举（调试台「外观」页使用）
  switchModel,
  getModelPath: () => currentModelPath.value,
  listMotions,
  listExpressions,
  playExpression,
  // 当前表现状态（表情 / 动作 / 回落时间戳）——调试台用它显示"现在在演什么"
  getAvatarState: () => ({ ...avatarState.value }),
})

// 外观变化（调试窗口改窗口尺寸/缩放/偏移）时重新布局
watch(
  () => [appearance.value.fillRatio, appearance.value.xOffset, appearance.value.yOffset,props.bottomReserve] as const,
  () => layoutModel(),
)

// 待机偏好改动（调试台实时调整）→ 立即按新参数重启调度
watch(
  () => [
    idlePref.enabled.value,
    idlePref.intervalMinMs.value,
    idlePref.intervalMaxMs.value,
    idlePref.maxDurationMs.value,
  ] as const,
  () => { if (model) startIdle() },
)

watch(idlePref.fixedMotion,()=>{
  if(!model)return
  if(avatarState.value.until<=Date.now()){
    stopModelMotion()
    avatarState.value.motion='';avatarState.value.motionIndex=null
  }
  startIdle(true)
})

// 聊天坞展开/收起 → 模型区右移/还原，重新布局
watch(() => props.chatOffset, () => layoutModel())

onMounted(() => { void loadModel() })
// 卸载与「切换模型」走同一套拆解逻辑，避免两处清理代码不一致导致泄漏
onBeforeUnmount(teardown)
</script>

<template>
  <div v-if="loadError" class="debug-error">{{ loadError }}</div>
  <canvas ref="canvasRef" class="live2d-canvas" />
  <canvas v-show="contourPref.debug.value" ref="maskView" class="contour-preview" />
</template>

<style scoped>
.contour-preview { position:absolute; inset:0; width:100%; height:100%; pointer-events:none; z-index:4; }
.debug-error {
  position: absolute; top: 8px; left: 8px; z-index: 100;
  max-width: calc(100% - 16px); padding: 8px 12px;
  background: rgba(220, 38, 38, 0.92); color: #fff;
  font-size: 13px; font-family: ui-monospace, monospace;
  border-radius: 6px; line-height: 1.4;
  word-break: break-all; pointer-events: auto;
}
.live2d-canvas {
  width: 100%;
  height: 100%;
  display: block;
  pointer-events: none;
}
</style>
