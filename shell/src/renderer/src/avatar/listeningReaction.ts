import type { ListeningScope } from '../../../shared/engine-protocol'
import type { Presence } from './presence'

/** 只在真实语音从聆听进入识别时回应，不把普通思考或播放缓冲当作听完。 */
export function shouldAcknowledgeListening(previous:Presence|undefined,current:Presence|undefined,
  enabled:boolean,busy:boolean,gazeOwns:boolean,now:number,last:number,cooldown:number):boolean {
  return enabled && !busy && !gazeOwns && previous==='listening' && current==='thinking'
    && now-last>=cooldown
}

/** 只由当前麦克风和通过会话校验的 VAD 共同提供，时间使用渲染层单调时钟。 */
export interface ListeningSample { turn:number; at:number; level:number; scope?:ListeningScope }

/** 听见连续人声时略抬头。长句停顿只点一次头，不把每个音节都变成动作。 */
export class ListeningReaction {
  private turn = -1
  private last = -Infinity
  private voiced = 0
  private peak = 0
  private quiet = 0
  private raised = -Infinity
  private dip = -Infinity
  private acknowledged = -1
  private cancelled = -1
  count = 0
  pitch:number | undefined

  private release() {
    this.last = this.raised = this.dip = -Infinity
    this.peak = this.quiet = this.voiced = 0
    this.pitch = undefined
  }

  cancel() {
    this.cancelled = this.turn
    this.release()
  }

  step(now:number, sample:ListeningSample | undefined, canNod:boolean) {
    if (!sample || !Number.isFinite(sample.level) || sample.level<0 || sample.level>1 ||
        !Number.isFinite(sample.at) || !(now>=sample.at && now-sample.at<140) ||
        sample.turn===this.cancelled) {
      this.release()
      return
    }
    if (this.turn!==sample.turn || sample.at-this.last>140 || sample.at<this.last) {
      this.release()
      this.turn = sample.turn
    }
    if (sample.at>this.last) {
      // 同一电平被多个渲染帧读到只计算一次。卡顿期间不补演。
      const dt = this.last===-Infinity ? 32 : Math.min(64, sample.at-this.last)
      this.last = sample.at
      this.peak = Math.max(sample.level, this.peak*Math.exp(-dt/1400))
      if (sample.level >= Math.max(.024,this.peak*.10)) {
        this.quiet = 0
        this.voiced += dt
        if (this.voiced>=110 && this.raised===-Infinity) this.raised = now
      } else {
        this.quiet += dt
        if (this.quiet>=160) {
          if (this.voiced>=470 && this.acknowledged!==this.turn && canNod) {
            this.dip = now
            this.acknowledged = this.turn
            this.count++
          }
          this.voiced = 0
        }
      }
    }
    if (this.raised===-Infinity) return
    const lift = Math.min(1,(now-this.raised)/250)
    const beat = Math.min(1,(now-this.dip)/540)
    // 抬头后自然放松，点头采用零起止速度的单个波峰。
    this.pitch = lift*lift*(3-2*lift)*(.38+.85*Math.exp(-Math.max(0,now-this.raised-250)/620))
      - 2.7*Math.sin(Math.PI*beat)**2
    return this.pitch
  }
}
