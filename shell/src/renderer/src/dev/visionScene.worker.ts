import { sampleHeight, sampleWidth, SceneSampler } from './windowChanges'

const canvas = new OffscreenCanvas(sampleWidth, sampleHeight)
const ctx = canvas.getContext('2d', {willReadFrequently:true})!
let sampler = new SceneSampler()

self.onmessage = ({data:{frame,reset,scoped}}: MessageEvent<{frame:ImageBitmap;reset:boolean;scoped:boolean}>) => {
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
