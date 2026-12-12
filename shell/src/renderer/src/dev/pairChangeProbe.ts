/** 一次只交付一对画面。常规采样不等预检，超时、切角、关镜头均终止工作线程。 */
export class PairChangeProbe {
  private worker?: Worker
  private complete?: () => void
  private disabled = false

  check(previous: HTMLCanvasElement, current: HTMLVideoElement, changed: () => void) {
    if (this.disabled || this.complete || !current.videoWidth || current.readyState < 2) return
    let before: VideoFrame | undefined, frame: VideoFrame | undefined
    try {
      if (!this.worker) {
        this.worker = new Worker(new URL('./visionScene.worker.ts', import.meta.url), {type:'module'})
        this.worker.onerror = () => this.fail()
        this.worker.onmessageerror = () => this.fail()
        this.worker.onmessage = ({data}) => {
          const callback = this.complete
          this.complete = undefined
          if (data.changed === true) callback?.()
        }
      }
      before = new VideoFrame(previous, {timestamp: 0})
      frame = new VideoFrame(current)
      this.complete = changed
      this.worker.postMessage({before, frame}, [before, frame])
    } catch {
      before?.close()
      frame?.close()
      this.fail()
    }
  }

  expire() {
    if (this.complete) this.fail()
  }

  private fail() {
    console.warn('[vision] 同框变化预检不可用，恢复常规采样')
    this.stop()
  }

  stop() {
    this.disabled = true
    this.complete = undefined
    this.worker?.terminate()
    this.worker = undefined
  }
}
