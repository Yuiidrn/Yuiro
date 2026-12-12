/** 控制同一条串行采集循环；出现手掌或开启点头后恢复动作采样。 */
export class FaceSampling {
  private searchingSince?: number
  private overruns = 0
  private lastPeriod = 0
  restMs = 0

  nextDelay(period: number, elapsed: number) {
    if (period !== this.lastPeriod || elapsed <= period) this.overruns = 0
    if (elapsed > period) this.overruns = Math.min(3, this.overruns + 1)
    this.lastPeriod = period
    this.restMs = this.overruns === 3 ? Math.min(125, Math.round(elapsed / 4)) : 0
    return Math.max(this.restMs, period - elapsed)
  }

  period(now: number, present: boolean, busy: boolean, waveStage: string | undefined,
    handsReady: boolean, nod: boolean, follow: boolean) {
    const searching = present && !busy && handsReady && waveStage === 'searching'
    if (searching) this.searchingSince ??= now
    else this.searchingSince = undefined

    if (busy) return 500
    if (!present) return 200
    if (nod) return 125
    if (!handsReady) return follow ? 200 : 500
    if (this.searchingSince != null && now - this.searchingSince >= 1000) return 250
    return 125
  }
}
