const assert = require('node:assert/strict')
const fs = require('node:fs')
const ts = require('../../shell/node_modules/typescript')
const source = fs.readFileSync('shell/src/renderer/src/dev/gestureTrial.ts','utf8')
const fixture = {exports:{}}
new Function('exports',ts.transpileModule(source,{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022},
}).outputText)(fixture.exports)
const {GestureTrial} = fixture.exports
const frame = (at, count, extra={}) => ({at,received:at+25,present:true,busy:false,waves:count,nods:count,
  waveStage:'searching',nodStage:'ready',...extra})
for (const gesture of ['nod','wave']) {
  for (const mode of ['action','control']) {
    for (const detections of [0,1,2]) {
      const trial = new GestureTrial(gesture,mode,100)
      for(let t=200;t<=1200;t+=100)trial.sample(frame(t,5))
      assert.equal(trial.phase,'measure')
      for(let t=1300;t<=5300;t+=100)trial.sample(frame(t,t>=2000?5+detections:5))
      assert.equal(trial.phase,'review')
      assert.equal(trial.detected,detections)
    }
  }
}
for(const invalid of [{busy:true},{present:false},{received:3000},{nodStage:'waiting'},{nods:undefined}]){
  const trial=new GestureTrial('nod','action',0)
  trial.sample(frame(100,0,invalid))
  assert.equal(trial.phase,'interrupted')
}
const wave=new GestureTrial('wave','action',100)
for(let t=200;t<=1500;t+=100)wave.sample(frame(t,0,{waveStage:'tracking'}))
assert.equal(wave.phase,'prepare')
for(let t=1600;t<=2700;t+=100)wave.sample(frame(t,0))
assert.equal(wave.phase,'measure')
wave.sample(frame(3800,1))
assert.equal(wave.phase,'interrupted')
console.log('手势标注：双动作、正负样本、漏计与多计、举手未复位和断帧隔离通过')
