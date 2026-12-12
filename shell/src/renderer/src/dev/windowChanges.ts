export const sampleWidth = 64
export const sampleHeight = 36
const columns = 8
const rows = 6
const blockWidth = sampleWidth / columns
const blockHeight = sampleHeight / rows

export interface ChangeRegion { x: number; y: number; width: number; height: number }
export function pixelRegion(width:number, height:number, region?:ChangeRegion):ChangeRegion {
  if (!region) return {x:0,y:0,width,height}
  const x = Math.max(0,Math.min(width-1,Math.floor(region.x*width)))
  const y = Math.max(0,Math.min(height-1,Math.floor(region.y*height)))
  const right = Math.min(width,Math.ceil((region.x+region.width)*width))
  const bottom = Math.min(height,Math.ceil((region.y+region.height)*height))
  return {x,y,width:Math.max(1,right-x),height:Math.max(1,bottom-y)}
}

export function windowRegion(change:ChangeRegion, rect:ChangeRegion, width:number, height:number):ChangeRegion {
  return {x:(rect.x+change.x*rect.width)/width, y:(rect.y+change.y*rect.height)/height,
    width:change.width*rect.width/width, height:change.height*rect.height/height}
}

export interface SceneSample {
  label: string; stable: boolean; light: number; motion: number; ms: number
  region: ChangeRegion | null; quietFrames: number
}

// 一个观察会话只留上一帧的 9 KiB 像素和本帧的分块差值。
export class SceneSampler {
  private previous = new Uint8ClampedArray(sampleWidth * sampleHeight * 4)
  private blocks = new Float32Array(columns * rows)
  private first = true
  private candidate = ''
  private streak = 0
  private quietFrames = 0

  sample(pixels: Uint8ClampedArray, scoped = false): SceneSample {
    const start = performance.now()
    let light = 0
    let motion = 0
    this.blocks.fill(0)
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < columns; col++) {
        let block = 0
        for (let y = row * blockHeight; y < (row+1) * blockHeight; y++) {
          let i = 4 * (y * sampleWidth + col * blockWidth)
          for (let x = 0; x < blockWidth; x++, i += 4) {
            light += .2126 * pixels[i] + .7152 * pixels[i+1] + .0722 * pixels[i+2]
            if (!this.first) {
              block += (Math.abs(pixels[i]-this.previous[i]) + Math.abs(pixels[i+1]-this.previous[i+1])
                + Math.abs(pixels[i+2]-this.previous[i+2])) / 3
            }
          }
        }
        this.blocks[row * columns + col] = block
        motion += block
      }
    }
    this.previous.set(pixels)
    light /= sampleWidth * sampleHeight
    motion /= sampleWidth * sampleHeight
    let left = columns, right = -1, top = rows, bottom = -1, changed = 0
    for (let i = 0; i < this.blocks.length; i++) {
      if (this.blocks[i] < 22 * blockWidth * blockHeight) continue
      const x = i % columns, y = Math.floor(i / columns)
      left = Math.min(left, x); right = Math.max(right, x)
      top = Math.min(top, y); bottom = Math.max(bottom, y)
      changed++
    }
    const area = (right - left + 1) * (bottom - top + 1)
    const local = changed > 0 && area <= columns * rows / 2 && changed >= area / 2
    // 用户圈定了观察范围时，范围内相距较远的两处更新也应一起定格。
    const region = (scoped ? changed > 0 : local) ? {x:left / columns, y:top / rows,
      width:(right-left+1) / columns, height:(bottom-top+1) / rows} : null
    const label = light < 26 ? '画面较暗' : motion > 12 ? '画面变化明显' : '画面相对稳定'
    this.streak = label === this.candidate ? this.streak + 1 : 1
    this.candidate = label
    this.quietFrames = !this.first && !changed && motion < 3 ? this.quietFrames + 1 : 0
    this.first = false
    return {label, stable:this.streak >= 3, light:Math.round(light), motion:Math.round(motion),
      ms:performance.now()-start, region, quietFrames:this.quietFrames}
  }
}

export function scenePeriod(maxFps: number, quietFrames: number, windowSource: boolean) {
  const active = 1000 / Math.min(5, Math.max(1, Number(maxFps) || 3))
  return windowSource && quietFrames >= 6 ? 1000 : active
}
