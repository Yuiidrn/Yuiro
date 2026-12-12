const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const ts = require('../../shell/node_modules/typescript')
const filename = 'shell/src/renderer/src/dev/windowChanges.ts'
const ctx = {exports: {}, performance, Math}
vm.runInNewContext(ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target:ts.ScriptTarget.ES2022},
}).outputText, ctx)
const {SceneSampler, scenePeriod} = ctx.exports
const pixels = new Uint8ClampedArray(64 * 36 * 4).fill(60)
const sampler = new SceneSampler()
assert.equal(sampler.sample(pixels).region, null)
for (let i = 0; i < 6; i++) sampler.sample(pixels)
const idle = sampler.sample(pixels)
assert.equal(scenePeriod(5, idle.quietFrames, true), 1000)
assert.equal(scenePeriod(5, idle.quietFrames, false), 200)
for (let y = 6; y < 18; y++) for (let x = 40; x < 56; x++)
  pixels.fill(220, (y * 64 + x) * 4, (y * 64 + x) * 4 + 4)
const local = sampler.sample(pixels)
assert.deepEqual({...local.region}, {x:5/8, y:1/6, width:2/8, height:2/6})
assert.equal(scenePeriod(5, local.quietFrames, true), 200)
pixels.fill(5)
assert.equal(sampler.sample(pixels).region, null)
assert.equal(sampler.sample(pixels).label, '画面较暗')
for(let i=0;i<pixels.length;i+=4)pixels.set([255,0,0,255],i)
sampler.sample(pixels)
for(let y=0;y<6;y++)for(let x=0;x<8;x++)pixels.set([0,76,0,255],(y*64+x)*4)
assert.deepEqual({...sampler.sample(pixels).region},{x:0,y:0,width:1/8,height:1/6})
const costs = Array.from({length:1500}, () => sampler.sample(pixels).ms).sort((a,b)=>a-b)
console.log('静止、局部、整屏、摄像头独立节奏通过；分块计算 P95(ms)', costs[1425].toFixed(3))

const {pixelRegion, windowRegion} = ctx.exports
const target = pixelRegion(1920,1080,{x:.25,y:.25,width:.5,height:.5})
assert.deepEqual({...target},{x:480,y:270,width:960,height:540})
assert.deepEqual({...windowRegion({x:.5,y:.5,width:.25,height:.25},target,1920,1080)},
  {x:.5,y:.5,width:.125,height:.125})
for (const scoped of [true,false]) {
  const detector = new SceneSampler()
  pixels.fill(0)
  assert.equal(detector.sample(pixels,scoped).region,null)
  pixels.fill(240)
  const result=detector.sample(pixels,scoped).region
  if (scoped) assert.deepEqual({...result},{x:0,y:0,width:1,height:1})
  else assert.equal(result,null)
  assert.equal(detector.sample(pixels,scoped).region,null)
  for (let y=0;y<6;y++) for (let x=0;x<8;x++) {
    pixels.fill(0,(y*64+x)*4,(y*64+x+1)*4)
    pixels.fill(0,((y+30)*64+x+56)*4,((y+30)*64+x+57)*4)
  }
  const corners=detector.sample(pixels,scoped).region
  if (scoped) assert.deepEqual({...corners},{x:0,y:0,width:1,height:1})
  else assert.equal(corners,null)
}
