// 采样节拍和新帧回调互相独立。每个方向只允许一次交接。
const assert=require('node:assert/strict'), fs=require('node:fs'), vm=require('node:vm')
const ts=require('../../shell/node_modules/typescript')
const file='shell/src/renderer/src/dev/faceSampling.ts'
const timers=new Map(), callbacks=new Map()
let id=0
const context={exports:{},window:{
  setTimeout(fn){timers.set(++id,fn);return id},
  clearTimeout(i){timers.delete(i)}
}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync(file,'utf8'),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}
}).outputText,context)
const {FaceSampling,NextCameraFrame}=context.exports
const source={
  requestVideoFrameCallback(fn){callbacks.set(++id,fn);return id},
  cancelVideoFrameCallback(i){callbacks.delete(i)}
}
function frame(presentationTime,now=presentationTime){
  assert.equal(callbacks.size,1)
  const [[i,fn]]=[...callbacks];callbacks.delete(i)
  fn(now,{presentationTime})
}
const sampler=new FaceSampling()
const quick=(t,flags={})=>sampler.period(t,true,!!flags.busy,'tracking',!!flags.wave,!!flags.nod,true,true,true)
assert.equal(quick(0,{busy:true}),500)
assert.equal(quick(1,{wave:true}),125)
assert.equal(quick(2,{nod:true}),125)
assert.equal(sampler.period(3,true,false,undefined,false,false,true,true),125)
assert.equal(quick(10),50)
assert.equal(quick(200),50)
assert.equal(quick(400),125)
assert.equal(quick(1009),125)
assert.equal(quick(1010),50)
assert.equal(sampler.period(1100,true,false,undefined,false,false,true),200)
let draws=0,stalls=0
const run=()=>draws++,stall=()=>stalls++
let gate=new NextCameraFrame(source,100)
frame(99);frame(100);frame(101)
assert.equal(draws,0)
gate.ready(run,stall);gate.ready(run,stall)
assert.equal(draws,1)
gate=new NextCameraFrame(source,200)
gate.ready(run,stall);frame(198)
assert.equal(draws,1)
frame(270);assert.equal(draws,2)
gate=new NextCameraFrame(source,300)
gate.ready(run,stall)
const obsolete=[...callbacks.values()][0]
gate.cancel();obsolete(0,{presentationTime:400})
assert.equal(draws,2);assert.equal(timers.size,0)
gate=new NextCameraFrame(source,500)
gate.ready(run,stall)
assert.equal(timers.size,1)
;[...timers.values()][0]()
assert.equal(stalls,1);assert.equal(draws,2)
assert.equal(timers.size+callbacks.size,0)
console.log('新帧先到、期限先到、迟到旧帧、冻结、取消和提速上限通过')

assert.equal(sampler.period(3000,false,true,undefined,false,false,true,false,false,true),90)
assert.equal(sampler.period(3100,false,true,undefined,false,false,true,false,false,false),125)
assert.equal(sampler.period(3200,false,true,undefined,false,false,true,false,false,false),500)

// 提前窗口只给 90 ms 的双人语音跟随。按上一次实际拍摄时间结算。
for(const fps of [undefined,0,NaN,Infinity,8,15,19.99]){
  assert.equal(new FaceSampling(fps).freshAfter(0,90,20),undefined)
}
const budget=new FaceSampling(25)
for(const period of [50,125,200,250,500])assert.equal(budget.freshAfter(0,period,20),undefined)
assert.equal(budget.freshAfter(0,90,44),70)
assert.equal(budget.freshAfter(70,90,20),150)
assert.equal(budget.freshAfter(160,90,20),230)
assert.equal(budget.freshAfter(230,90,45),undefined)
assert.equal(budget.freshAfter(320,90,20),390)
for(let i=0;i<3;i++)budget.nextDelay(90,160)
assert.equal(budget.restMs,40)
assert.equal(budget.freshAfter(400,90,20),undefined)
assert.equal(budget.nextDelay(90,30),60)
assert.equal(budget.freshAfter(600,90,30),670)
for(const fps of [20,24,25,30,60,120]){
  const policy=new FaceSampling(fps)
  let start=0
  for(let i=1;i<=200;i++){
    const after=policy.freshAfter(start,90,25)
    let at=Math.floor(start*fps/1000)+1
    const first=at*1000/fps
    while(at*1000/fps<after)at++
    const draw=Math.max(first,Math.min(start+90,at*1000/fps))
    assert(draw>=i*80-10&&draw>=start+70&&draw<=Math.max(start+90,first))
    start=draw
  }
}
// 推理返回前新帧已到，窗口打开后仍须等另一张真正的新帧。早取后旧定时器无效。
gate=new NextCameraFrame(source,1000)
frame(1020)
assert.equal(callbacks.size,0)
gate.preferFresh(1070,run)
frame(1050,1069)
assert.equal(draws,2)
frame(1060,1070)
gate.ready(run,stall)
assert.equal(draws,3)
// 低帧率下有一张可用即按期限交接，不再等第二张。
gate=new NextCameraFrame(source,1100)
gate.preferFresh(1170,run)
frame(1150)
const late=[...callbacks.values()][0]
gate.ready(run,stall)
late(1200,{presentationTime:1199})
assert.equal(draws,4)
// 到期仍没有新画面时，只能由新帧或冻结超时中的一个结束等待。
for(const mode of ['late','frozen','stop']){
  gate=new NextCameraFrame(source,1300)
  gate.preferFresh(1370,run)
  frame(1300,1380)
  gate.ready(run,stall)
  const obsolete=[...callbacks.values()][0]
  if(mode==='late')frame(1400)
  else if(mode==='frozen')[...timers.values()][0]()
  else gate.cancel()
  obsolete(1500,{presentationTime:1499})
  assert.equal(timers.size+callbacks.size,0)
}
assert.equal(draws,5)
assert.equal(stalls,2)
console.log('跟随说话动作的帧率预算、过载回退、迟到帧和取消通过')

// 同框预检只能使用已经呈现的新画面。超时或停止后，迟到结果不能再加速采集。
assert.equal(gate.available,false)
gate=new NextCameraFrame(source,600)
assert.equal(gate.available,false)
frame(602)
assert.equal(gate.available,true)
gate.cancel()
assert.equal(gate.available,false)
assert(sampler.checkChange(4000,200,35))
assert(!sampler.checkChange(4000,200,80))
for(const period of [50,90,125,250,500])assert(!sampler.checkChange(4000,period,20))
sampler.changed(4000)
assert(!sampler.checkChange(5199,200,20))
assert(sampler.checkChange(5200,200,20))
let worker, closed=0, sent=0, early=0
const env={exports:{},URL,Worker:class{
  constructor(){worker=this}
  postMessage({before,frame},transfers){
    if(frame.fail)throw Error('transfer')
    assert(before===transfers[0]&&frame===transfers[1])
    sent++
  }
  terminate(){this.stopped=true}
},VideoFrame:class{
  constructor(src){if(src.invalid)throw Error('closed');this.fail=src.fail}
  close(){closed++}
}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync(
  'shell/src/renderer/src/dev/pairChangeProbe.ts','utf8').replace('import.meta.url',"'file:///test.js'"),{
  compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}
}).outputText,env)
const {PairChangeProbe}=env.exports
const check=(probe,opts)=>probe.check({},{videoWidth:320,readyState:2,...opts},()=>early++)
for(const end of ['expire','stop','onerror','onmessageerror']){
  const probe=new PairChangeProbe()
  check(probe,{readyState:1})
  const count=sent
  check(probe);check(probe)
  assert.equal(sent,count+1)
  worker.onmessage({data:{changed:false}})
  assert.equal(early,0)
  check(probe)
  if(end.startsWith('on'))worker[end]()
  else probe[end]()
  assert(worker.stopped)
  worker.onmessage({data:{changed:true}})
  check(probe)
  assert.equal(early,0)
  assert.equal(sent,count+2)
}
check(new PairChangeProbe(),{invalid:true})
assert(worker.stopped&&closed===1)
check(new PairChangeProbe(),{fail:true})
assert(worker.stopped&&closed===3)
const live=new PairChangeProbe()
check(live)
worker.onmessage({data:{changed:true}})
live.expire()
assert(!worker.stopped&&early===1)
live.stop()
console.log('同框变化预检、单次在途、超时、转交失败和旧回调隔离通过')
