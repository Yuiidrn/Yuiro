// 低分辨率像素信号。运动和亮度仅描述画面，不推断身份、心情或用户意图。
const canvas = new OffscreenCanvas(64, 36)
const ctx = canvas.getContext('2d', {willReadFrequently: true})!
let previous: Float32Array | undefined
let candidate = ''
let streak = 0

self.onmessage = ({data: frame}: MessageEvent<ImageBitmap>) => {
  const start = performance.now()
  try {
    ctx.drawImage(frame, 0, 0, 64, 36)
    const {data} = ctx.getImageData(0, 0, 64, 36)
    const values = new Float32Array(data.length / 4)
    let light = 0
    let motion = 0
    for (let i = 0; i < values.length; i++) {
      const value = .2126 * data[i*4] + .7152 * data[i*4+1] + .0722 * data[i*4+2]
      values[i] = value
      light += value
      if (previous) motion += Math.abs(value - previous[i])
    }
    previous = values
    light /= values.length
    motion /= values.length
    const label = light < 26 ? '画面较暗' : motion > 12 ? '画面变化明显' : '画面相对稳定'
    streak = label === candidate ? streak + 1 : 1
    candidate = label
    self.postMessage({label, stable: streak >= 3, light: Math.round(light),
      motion: Math.round(motion), ms: Math.round(performance.now() - start)})
  } finally {
    frame.close()
  }
}
