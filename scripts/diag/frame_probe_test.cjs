const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const moduleScope={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/frameProbe.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,moduleScope)
const {beginFrameProbe}=moduleScope.exports;let clock=0
const object={value:3,core(n){clock+=2;return this.value+n},pipeline(n){clock++;const out=this.core(n);clock++;return out},fail(){clock++;throw Error('expected')}}
const originals={core:object.core,pipeline:object.pipeline,fail:object.fail}
const probe=beginFrameProbe([{name:'core',object,method:'core'},{name:'pipeline',object,method:'pipeline'},{name:'fail',object,method:'fail'},{name:'absent',object:{},method:'missing'}],()=>clock)
assert.equal(object.pipeline(4),7);assert.throws(()=>object.fail(),/expected/)
const result=probe.finish();assert.equal(result.core.totalMs,2);assert.equal(result.pipeline.totalMs,4,'nested inclusive stages must not be summed as independent time')
assert.equal(result.fail.samples,1);assert.equal(result.fail.totalMs,1)
for(const name of Object.keys(originals))assert.equal(object[name],originals[name])
assert.equal(probe.finish().core.samples,1,'finish is idempotent')
const second=beginFrameProbe([{name:'core',object,method:'core'}],()=>clock)
const newer=function(){return 42};object.core=newer;second.finish();assert.equal(object.core,newer,'cleanup cannot overwrite a newer owner')
const frozen=Object.freeze({method(){}}),first={method(){return 1}},firstOriginal=first.method
assert.throws(()=>beginFrameProbe([{name:'first',object:first,method:'method'},{name:'readonly',object:frozen,method:'method'}],()=>clock))
assert.equal(first.method,firstOriginal,'partial installation failure must restore prior hooks')
console.log('Frame probe: exact this/result/throw, inclusive phase timing, missing phases, bounded samples, idempotent restore and newer owner protection passed')
