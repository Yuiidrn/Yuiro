const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const {createRequire}=require('node:module'),path=require('node:path')
const ts=createRequire(path.resolve('shell/package.json'))('typescript')
const ctx={exports:{}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/limbReturn.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,ctx)
const {LimbReturn}=ctx.exports
const ids=['paramArmR01','hand_R_02','ParamShoulderL','ParamBodyAngleZ','ParamMouthOpenY','ParamEyeLOpen','ParamHairFront1']
const values=[.2,.3,.1,0,.7,.8,.9],defaults=[.2,.3,.1,0,0,1,0]
const core={getModel:()=>({parameters:{ids,defaultValues:defaults}}),getParameterValueById:id=>values[ids.indexOf(id)],setParameterValueById:(id,v)=>values[ids.indexOf(id)]=v}
const r=new LimbReturn();r.capture(core)
for(let i=0;i<4;i++)values[i]=2
r.begin();r.step(core,16,true);assert.equal(values[0],2,'new motion owns parameters')
r.step(core,16,false);assert(values[0]<2&&values[0]>.2,'return must blend, not snap')
// SDK saves each returned pose, then reloads it at frame end.
for(let i=0;i<180;i++){const saved=[...values];values.splice(0,values.length,...saved);r.step(core,16,false)}
for(let i=0;i<4;i++)assert(Math.abs(values[i]-defaults[i])<.001)
assert.deepEqual(values.slice(4),[.7,.8,.9],'mouth, eyes and physics untouched')
values[0]=2;r.begin();r.cancel();r.step(core,16,false);assert.equal(values[0],2)
r.begin();r.clear();r.step(core,16,false);assert.equal(values[0],2,'role unload clears old return')
console.log('Limb return: natural finish/timeout/cancel shared path, smooth convergence, SDK save persistence, takeover and model clear passed.')

r.capture(core);values[0]=1.25;r.adoptRest(core)
r.step(core,16,false);assert.equal(values[0],1.25,'idle end must not lower authored arm pose')
values[0]=2;r.begin()
for(let i=0;i<180;i++)r.step(core,16,false)
assert(Math.abs(values[0]-1.25)<.001,'gesture returns to idle pose, not model default')
r.clear();r.capture(core);values[0]=2;r.begin()
for(let i=0;i<180;i++)r.step(core,16,false)
assert(Math.abs(values[0]-.2)<.001,'role reload discards previous idle baseline')
console.log('Idle ownership: held authored pose, transient return to idle baseline, role baseline reset passed.')

// 对话基姿来自作者idle；临时动作写入双臂下垂值也不能污染基姿。
r.capture(core);r.seedAuthored([{Id:'paramArmR01',Target:'Parameter',Segments:[0,1.25]}]);values[0]=1.25;r.captureTalk(core)
for(let i=0;i<60;i++){values[0]=-2;r.step(core,16,true,true);assert.equal(values[0],-2,'reply material owns its arms even while talking')}
for(let i=0;i<180;i++)r.step(core,16,false,true)
assert(Math.abs(values[0]-1.25)<.03,'after material ends, arms blend back to authored chest baseline')
assert.equal(values[4],.7,'talking arm hold must not own mouth')
r.step(core,16,true,false);values[0]=-1;r.step(core,16,true,false);assert.equal(values[0],-1,'explicit full-body motion can own arms')
console.log('Conversation pose: authored chest baseline held across motion switches; explicit motion and mouth ownership preserved')

values[3]=.8;r.begin();r.step(core,16,false,true);assert.equal(values[3],.8,'talking torso cannot be pulled to idle by another owner');
