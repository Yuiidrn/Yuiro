// 整个调试窗口共用一份相机租约。仅串行化建会话与释放，不给逐帧采集排队。
let transition = Promise.resolve()
export function changeFaceLease<T>(action:()=>Promise<T>):Promise<T> {
  const pending = transition.then(action)
  // 单次失败由当前调用者报告，不能让后面的重新开启也跟着失败。
  transition = pending.then(()=>undefined,()=>undefined)
  return pending
}

/** 控制同一条串行采集循环；出现手掌或开启点头后恢复动作采样。 */
export class FaceSampling {
  private searchingSince?: number
  private overruns = 0
  private lastPeriod = 0
  private listeningAt = -Infinity
  private earliestStart = -Infinity
  private earlyChecks: number[] = []
  private lastChange = -Infinity
  restMs = 0

  constructor(private readonly cameraFps = 0) {}

  get canPreferFresh() {
    return Number.isFinite(this.cameraFps) && this.cameraFps >= 20
  }

  // 静止同框时只提前检查一次，画面明显变化才提前发送。复核与过载休息优先。
  checkChange(now: number, period: number, elapsed: number) {
    return period === 200 && elapsed < 80 && !this.restMs && now - this.lastChange >= 1200
  }

  changed(now: number) {
    this.lastChange = now
  }

  // 最多借用 10 ms，下一帧按实际开拍时间还回。长期不超过 12.5 FPS。
  // 编码与路由用掉半个周期时让出余量，仍按原期限检查新帧。
  freshAfter(start: number, period: number, elapsed: number) {
    if (!this.canPreferFresh || period !== 90 || elapsed >= 45 || this.restMs) {
      this.earliestStart = -Infinity
      return
    }
    this.earliestStart = Math.max(start - 10, this.earliestStart) + 80
    return this.earliestStart
  }

  nextDelay(period: number, elapsed: number) {
    if (period !== this.lastPeriod || elapsed <= period) this.overruns = 0
    if (elapsed > period) this.overruns = Math.min(3, this.overruns + 1)
    this.lastPeriod = period
    this.restMs = this.overruns === 3 ? Math.min(125, Math.round(elapsed / 4)) : 0
    return Math.max(this.restMs, period - elapsed)
  }

  period(now: number, present: boolean, busy: boolean, waveStage: string | undefined,
    handsReady: boolean, nod: boolean, follow: boolean, objectRecheck = false, verifyPerson = false, listeningPair = false) {
    const searching = present && !busy && handsReady && waveStage === 'searching'
    if (searching) this.searchingSince ??= now
    else this.searchingSince = undefined

    // 仅引擎确认当前人声和两张授权人脸时加密采样。过载休息仍由 nextDelay 控制。
    if (busy && listeningPair) {
      this.listeningAt = now
      return 90
    }
    // 刚失去时先复核一次，避免换气后整整半秒看不到下一张有效帧。
    if (busy && now - this.listeningAt < 220) {
      this.listeningAt = -Infinity
      return 125
    }
    this.listeningAt = -Infinity
    if (busy) return 500
    // 仅身份复核允许提早取新帧。保留物品双检的间隔、点头与挥手的时间基准。
    if (objectRecheck && verifyPerson && !handsReady && !nod) {
      this.earlyChecks = this.earlyChecks.filter(at => now - at < 1000)
      if (this.earlyChecks.length < 2) {
        this.earlyChecks.push(now)
        return 50
      }
    }
    if (objectRecheck) return 125
    if (!present) return 200
    if (nod) return 125
    if (!handsReady) return follow ? 200 : 500
    if (this.searchingSince != null && now - this.searchingSince >= 1000) return 250
    return 125
  }
}

/** 当前样本的后继帧。只记是否已呈现过新帧，不持有视频帧或等待中的请求。 */
export class NextCameraFrame {
  private callback?: number
  private timeout?: number
  private resume?: () => void
  private early?: {after:number; sample:()=>void}
  private fresh = false
  private stopped = false

  get available() {
    return this.fresh && !this.stopped
  }

  constructor(private source: HTMLVideoElement, private sampledAt: number) {
    this.callback = source.requestVideoFrameCallback(this.check)
  }

  private check: VideoFrameRequestCallback = (now, frame) => {
    if (this.stopped) return
    this.callback = undefined
    if (frame.presentationTime > this.sampledAt) {
      this.fresh = true
      const resume = this.resume ?? (this.early && now >= this.early.after ? this.early.sample : undefined)
      if (resume) {
        this.cancel()
        resume()
        return
      }
    }
    if (!this.fresh || this.early) this.callback = this.source.requestVideoFrameCallback(this.check)
  }

  /** 说话复核已返回时，允许刚呈现的新帧在常规期限前接管。原定时器负责兜底。 */
  preferFresh(after:number, sample:()=>void) {
    if (this.stopped || this.resume) return
    this.early = {after, sample}
    if (this.callback === undefined) this.callback = this.source.requestVideoFrameCallback(this.check)
  }

  /** 路由已返回且采样间隔已满足后调用。冻结时不重复上传同一帧。 */
  ready(sample: () => void, stalled: () => void) {
    if (this.stopped) return
    if (this.fresh) {
      this.cancel()
      sample()
    } else {
      this.resume = sample
      this.timeout = window.setTimeout(() => {
        this.cancel()
        stalled()
      }, 1200)
    }
  }

  cancel() {
    this.stopped = true
    this.resume = undefined
    this.early = undefined
    if (this.callback !== undefined) this.source.cancelVideoFrameCallback(this.callback)
    this.callback = undefined
    window.clearTimeout(this.timeout)
  }
}
