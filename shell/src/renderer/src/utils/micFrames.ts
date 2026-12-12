/** 连续线性重采样，交付与引擎 VAD 对齐的 32 ms 单声道窗口。 */
export class MicFrames {
  private frame = new Int16Array(512)
  private filled = 0
  // 下一输出位置，单位是输入采样间隔的 1/16000，避免逐块取整丢样。
  private phase = 0
  private last = 0
  private power = 0

  constructor(private readonly rate:number) {
    if (!Number.isFinite(rate) || rate < 8000 || rate > 384000) throw Error('无效的输入采样率')
  }

  push(input:Float32Array, emit:(pcm:Int16Array, level:number)=>void) {
    if (!input.length) return
    const end = (input.length - 1) * 16000
    while (this.phase <= end) {
      const i = Math.floor(this.phase / 16000)
      const frac = (this.phase - i * 16000) / 16000
      const a = i < 0 ? this.last : input[i]
      const b = frac ? input[i + 1] : a
      const sample = a + (b - a) * frac
      const value = Number.isFinite(sample) ? Math.max(-1, Math.min(1, sample)) : 0
      this.power += value * value
      this.frame[this.filled++] = Math.round(value * 32767)
      this.phase += this.rate
      if (this.filled === 512) {
        const pcm = this.frame
        const level = Math.min(1, Math.sqrt(this.power / 512) * 4)
        this.frame = new Int16Array(512)
        this.filled = this.power = 0
        emit(pcm, level)
      }
    }
    this.phase -= input.length * 16000
    this.last = input[input.length - 1]
  }
}
