import { MicFrames } from './micFrames'

// Vite 单独编译此音频线程入口。DOM 类型库只包含主线程的 AudioWorkletNode。
declare const sampleRate:number
declare const currentTime:number
declare class AudioWorkletProcessor { readonly port:MessagePort }
declare function registerProcessor(name:string, ctor:typeof AudioWorkletProcessor):void

class MicCapture extends AudioWorkletProcessor {
  private stopped = false
  constructor() {
    super()
    this.port.onmessage = ({data}) => { if (data === 'stop') this.stopped = true }
  }
  private frames = new MicFrames(sampleRate)
  private readonly send = (pcm:Int16Array, level:number) => {
    this.port.postMessage({pcm, level, clock:currentTime}, [pcm.buffer])
  }
  process(inputs:Float32Array[][]) {
    if (this.stopped) return false
    const mono = inputs[0]?.[0]
    if (mono) this.frames.push(mono, this.send)
    return true
  }
}

registerProcessor('yuiro-mic', MicCapture)
