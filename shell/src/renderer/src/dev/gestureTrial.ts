export type Gesture = 'nod' | 'wave'
export type TrialMode = 'action' | 'control'

export interface GestureSample {
  at: number
  received: number
  present: boolean
  busy: boolean
  nodStage?: string
  nodAmplitude?: number
  waveStage?: string
  nods?: number
  waves?: number
}

export function gestureReady(sample: GestureSample | undefined, gesture: Gesture) {
  if (!sample?.present || sample.busy) return false
  if (gesture === 'nod') return Number.isSafeInteger(sample.nods) &&
    ['settling','ready','lowering','lowered','confirmed'].includes(sample.nodStage ?? '')
  return Number.isSafeInteger(sample.waves) && ['searching','tracking','confirmed'].includes(sample.waveStage ?? '')
}

// 计时与计数取自同一条正在运行的人脸观察链。每一轮只标注一种动作。
export class GestureTrial {
  phase: 'prepare' | 'measure' | 'review' | 'interrupted' = 'prepare'
  detected = 0
  nodTrace: {ms:number; amplitude?:number}[] = []
  left = 4
  private lastAt: number
  private baseline = 0
  private cueAt = 0
  constructor(readonly gesture:Gesture, readonly mode:TrialMode, private started:number) {
    this.lastAt = started
  }
  sample(frame:GestureSample) {
    if (this.phase === 'review' || this.phase === 'interrupted' || frame.at < this.started) return
    if (frame.at - this.lastAt > 750 || frame.received - frame.at > 750 ||
        !gestureReady(frame,this.gesture)) {
      this.phase = 'interrupted'
      return
    }
    this.lastAt = frame.at
    const total = this.gesture === 'nod' ? frame.nods! : frame.waves!
    if (this.phase === 'prepare') {
      // 起始姿势须稳定，上一轮手势的回位不应算进本轮。
      const neutral = this.gesture === 'wave' ? frame.waveStage === 'searching' : frame.nodStage === 'ready'
      if (!neutral) {this.started = frame.received; return}
      if (frame.at - this.started < 1100) return
      this.baseline = total
      this.cueAt = frame.received
      this.phase = 'measure'
      return
    }
    if (total < this.baseline) {this.phase = 'interrupted'; return}
    const elapsed = frame.at - this.cueAt
    if (elapsed < 0) return
    if (elapsed >= 4000) {this.phase = 'review'; this.left = 0; return}
    if (this.gesture==='nod') this.nodTrace.push({ms:elapsed,amplitude:frame.nodAmplitude})
    this.detected = total - this.baseline
    this.left = Math.ceil((4000-elapsed)/1000)
  }
}
