// 公开人像经真实观察路由送往两张 Live2D 画布。禁用设备、钥匙串与外部请求。
const assert=require('node:assert/strict')
const {setTimeout:delay}=require('node:timers/promises')

module.exports=async function pairCases({role,request,execute}){
  if(process.argv.includes('--objects-only')){
    const panel=await require('./vision_fresh_cases.cjs').pairPanel({role,request,execute})
    const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
    assert(frames>0&&mismatches===0)
    return {role,panel,frames,mismatches}
  }
  const timings={}
  for(const pair of [false,true]){
    await request('start',{role,pair})
    for(const [name,pair_scene,busy] of (pair
      ? [['single','solo',false],['enabled','both',false],['busy','both',true]]
      : [['singleDefault','solo',false],['disabled','both',false]])){
      const samples=[]
      for(let i=0;i<23;i++){
        const {data}=await request('frame',{pair_scene,busy})
        if(i<3)continue
        assert.equal(data.state,pair_scene==='solo'?'verified':pair&&!busy?'pair':'multiple')
        samples.push(data.elapsed_ms)
      }
      samples.sort((a,b)=>a-b)
      timings[name]={n:samples.length,p50:samples[9],p95:samples[18]}
    }
    await request('stop')
  }
  const deliver=events=>execute('window.deliver('+JSON.stringify(events)+')')
  const cases=[]
  for(const solo of ['solo','friend']){
    await request('start',{role,pair:true})
    const anchor=solo==='solo'?'self':'friend'
    const newcomer=anchor==='self'?'friend':'self'
    const sign=anchor==='self'?1:-1
    const frame=async (pair_scene,status,focus,busy=false,period=200)=>{
      const start=performance.now()
      const {data,events}=await request('frame',{pair_scene,busy})
      assert.equal(data.state,status,JSON.stringify({pair_scene,status,data}))
      assert.equal(data.focus,focus)
      assert(!data.attention)
      assert.equal(events.length,1)
      const e=events[0]
      assert.equal(e.type,'vision:attention')
      assert.equal(e.state,focus||status==='verified'?'sample':'lost')
      assert(!('profile' in e || 'focus' in e || 'lines' in e || 'box' in e))
      if(focus){
        assert.equal(data.lines.pair_target,Number(focus==='friend'))
        assert.equal(data.lines.pair_boxes.length,2)
        assert.equal(e.x>0,(pair_scene==='swap')!==(focus==='friend'))
      }
      await deliver(events)
      await delay(Math.max(0,period-(performance.now()-start)))
    }
    await frame(solo,'confirming')
    // 先让上一轮释放时的待机姿态稳定到单人目标，头转向必须从相反一侧开始。
    for(let i=0;i<9;i++)await frame(solo,'verified')
    await execute('window.beginCase()')
    await frame('both','pair_confirming',undefined,false,70)
    for(let i=0;i<13;i++){
      const start=performance.now()
      const {data,events}=await request('frame',{pair_scene:'both'})
      assert.equal(data.state,'pair')
      if(i<5||i>7)assert.equal(data.focus,i<5?newcomer:anchor)
      assert.equal(events.length,1)
      assert.equal(events[0].state,'sample')
      await deliver(events)
      await delay(Math.max(0,200-(performance.now()-start)))
    }
    const points=await execute('window.endCase()')
    const eye=points.find(p=>p.source==='camera'&&p.eyeX*sign<-.05)
    const head=points.find(p=>p.source==='camera'&&p.head*sign<-.5)
    const back=points.find(p=>p.ms>eye?.ms && p.eyeX*sign>.05)
    assert(points[0].head*sign>0&&points[0].eyeX*sign>.05&&eye&&head&&back&&eye.ms<head.ms&&back.ms>1200,
      JSON.stringify({eye,head,back,first:points[0],last:points.at(-1)}))
    const body=points.find(p=>p.source==='camera'&&p.body*sign<-.12)
    const bodyBack=points.find(p=>p.ms>back.ms&&p.body*sign>.12)
    assert(body&&bodyBack&&body.ms>head.ms&&body.ms<back.ms,JSON.stringify({role,anchor,head,body,back,bodyBack}))
    const row={anchor,frames:points.length,eyeMs:eye.ms,headMs:head.ms,bodyMs:body.ms,
      returnMs:back.ms,bodyBackMs:bodyBack.ms}
    const phases=points.filter((point,i)=>i===0||point.source!==points[i-1].source)
    row.transition=phases.map(p=>({ms:p.ms,source:p.source,head:+p.head.toFixed(3),eyeX:+p.eyeX.toFixed(3)}))
    console.error('镜头交接',role,anchor,JSON.stringify(row.transition))
    if(anchor==='self'){
      await execute('window.beginCase()')
      await frame('lean','pair','self')
      for(let i=0;i<3;i++)await frame('lean','pair','friend')
      const lean=await execute('window.endCase()')
      row.leanMs=lean.find(p=>p.source==='camera'&&p.eyeX<-.05)?.ms
      assert(row.leanMs>=200)
    }
    await frame('swap','pair_confirming')
    await frame('swap','pair','friend')
    await frame('swap','multiple',undefined,true)
    await frame('both','pair_confirming')
    await frame('duplicate','multiple')
    await frame('both','pair_confirming')
    await deliver((await request('stop')).events)
    await delay(300)
    cases.push(row)
  }
  const panel=await require('./vision_fresh_cases.cjs').pairPanel({role,request,execute})
  const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
  assert(frames>0&&mismatches===0)
  return {role,cases,timings,panel,frames,mismatches}
}
