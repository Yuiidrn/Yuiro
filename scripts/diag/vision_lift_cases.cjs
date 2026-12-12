// 真实人脸、手与实物检测，使用公开照片的受控位移，无真实设备输入。
const {setTimeout:delay}=require('node:timers/promises')
const assert=require('node:assert/strict')

module.exports=async function liftCases({role,request,execute,FaceSampling}){
  const profile=role==='hotaru'?'self':'friend'
  const cup=process.argv.includes('--cup-lift')
  const small=process.argv.includes('--small-lift')
  const recover=process.argv.includes('--recover-lift')
  const baseline=recover&&process.argv.includes('--baseline')
  const cases=[]
  const deliver=events=>execute('window.deliver('+JSON.stringify(events)+')')
  for(const mode of (recover?['lift','still','pan','lower','wave']:['off','lift','still','pan','lower','wave'])){
    const hand=mode!=='off',wave=mode==='wave'
    const samples=[],updates=[],phases=[]
    let focus,performanceName,step=0
    const sampling=new FaceSampling()
    await request('start',{role,moving:true,hand,wave,baseline,model:cup?'tiny':'nano'})
    // 注视已建立，先用无物品的画面等模型准备。各组都排除首次加载。
    for(let i=0;i<7;i++){
      const {data,events}=await request('frame',{profile,label:null})
      assert(!data.attention)
      await deliver(events)
      await request('updates')
      await delay(155)
      if(i>=5&&(!hand||data.object.lift_state==='ready'))break
    }
    await execute('window.beginCase()')
    for(let i=0;i<23;i++){
      const start=performance.now()
      if(focus)step++
      const amount=mode==='still'?0:Math.min(60,Math.max(0,step-1)*20)
      const phone=mode==='lower'?60-amount:amount
      const {data,events}=await request('frame',{profile,phone,small,recover,cup,pan:mode==='pan'})
      samples.push([phone,data.elapsed_ms,data.object?.lift_state,data.object?.label])
      assert(!data.interaction_busy&&!data.wave_sweeps)
      if(!wave)assert(!data.lines?.hand&&!data.wave_stage)
      if(data.attention){
        assert.equal(data.attention.code,'allowed')
        const action=events.find(e=>e.type==='avatar:intent')
        assert(action&&!action.voice&&action.object_focus?.moving&&!focus)
        performanceName=action.performance
        assert.equal(performanceName,cup?(profile==='self'?'smile':'question'):(profile==='self'?'question':'greet'))
        focus=action.object_focus
      }
      const pending=request('updates')
      let receipts=await deliver(events)
      const next=(await pending).events
      if(next.length){
        receipts=receipts.concat(await deliver(next))
        for(const e of next){
          assert.equal(e.type,'vision:object_update')
          assert.equal(e.state,'sample')
          assert(!('hand' in e||'profile' in e||'label' in e||'width' in e))
          updates.push({phone,lift:e.lift===true,ms:Math.round(performance.now()-start)})
        }
      }
      for(const receipt of receipts){
        phases.push(receipt.phase)
        await request('receipt',{receipt})
      }
      if(phases.length===2||small&&!hand&&i>=8)break
      const period=sampling.period(start,!!data.present,false,data.wave_stage,wave,false,true,
        data.state==='confirming'||data.object?.recheck===true,!!data.object?.verify_person)
      await delay(sampling.nextDelay(period,performance.now()-start))
    }
    const points=await execute('window.endCase()')
    const stopAt=performance.now()
    const stop=await request('stop')
    const end=stop.events.find(e=>e.state==='end')
    assert(end)
    const endDelay=Date.now()-end.sent_ms
    const stopMs=+(performance.now()-stopAt).toFixed(2)
    await deliver(stop.events)
    const looking=points.filter(p=>p.source==='object')
    const first=looking[0]?.ms,last=looking.at(-1)?.ms
    const back=points.find(p=>p.ms>last&&p.source==='camera'&&p.eyeX>.05)
    const peak=Math.max(...looking.filter(p=>p.ms>=first+420).map(p=>p.pitch))
    const row={role,mode,small,recover,baseline,cup,performanceName,first,last,back:back?.ms,peak,samples,updates,phases,endDelay,stopMs}
    console.error('举起回放',JSON.stringify(row))
    if(small&&!hand){
      assert(!focus&&!looking.length&&!phases.length&&!updates.length)
      cases.push(row)
      continue
    }
    assert.deepEqual(phases,['started','finished'])
    assert(focus&&back&&updates.length>=3&&Number.isFinite(peak))
    assert.equal(updates.filter(e=>e.lift).length,Number(!baseline&&['lift','wave'].includes(mode)))
    cases.push(row)
    await delay(250)
  }
  if(recover){
    const [lift,still,,,wave]=cases
    if(!baseline)assert(Math.min(lift.peak,wave.peak)>still.peak+1.5)
  }else assert(cases[1].peak>cases[small?2:0].peak+1.5)
  const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
  assert(frames>0&&mismatches===0)
  return {role,profile,cases,frames,mismatches}
}
