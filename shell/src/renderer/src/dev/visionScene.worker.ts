import { sampleHeight, sampleWidth, SceneSampler } from './windowChanges'

const canvas = new OffscreenCanvas(sampleWidth, sampleHeight)
const ctx = canvas.getContext('2d', {willReadFrequently:true})!
let sampler = new SceneSampler()

type Sample = {frame:ImageBitmap; reset:boolean; scoped:boolean}
type PairCheck = {before:VideoFrame; frame:VideoFrame}

self.onmessage = ({data}: MessageEvent<Sample | PairCheck>) => {
  if ('before' in data) {
    // 独立实例中比较两帧下方的中心区域。仅回传变化标记，不保留图像或坐标。
    try {
      const probe = new SceneSampler()
      const read = (source: VideoFrame) => {
        const {displayWidth:w, displayHeight:h} = source
        ctx.drawImage(source, w*.2, h*.5, w*.6, h*.5, 0, 0, sampleWidth, sampleHeight)
        return probe.sample(ctx.getImageData(0, 0, sampleWidth, sampleHeight).data)
      }
      read(data.before)
      self.postMessage({changed:read(data.frame).motion >= 14})
    } finally {
      data.before.close()
      data.frame.close()
      ctx.clearRect(0, 0, sampleWidth, sampleHeight)
    }
    return
  }
  const {frame,reset,scoped} = data
  const start = performance.now()
  try {
    if (reset) sampler = new SceneSampler()
    ctx.drawImage(frame, 0, 0, sampleWidth, sampleHeight)
    const result = sampler.sample(ctx.getImageData(0, 0, sampleWidth, sampleHeight).data, scoped)
    self.postMessage({...result, ms:Math.round((performance.now()-start)*10)/10})
  } finally {
    frame.close()
  }
}
