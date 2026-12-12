// 在隔离窗口中用位置已知的公开样图对比定点和跟随，所有数据都是内存中的诊断输入。
const {setTimeout:delay}=require('node:timers/promises')
const assert=require('node:assert/strict')

module.exports=async function compare({role,request,execute,FaceSampling}){
  const label=role==='hotaru'?'cup':'cat'
  const result={role,label,cases:[]}
  for(const model of ['nano','tiny']){
    for(const mode of ['fixed','moving','lost']){
      const moving=mode!=='fixed'
      await request('start',{role,model,moving})
      const sampling=new FaceSampling()
      let focus,step=0,accepted=0,dwell=label==='cat'?560:700
      const phases=[],latency=[],route=[],sent=[],outcomes=[]
      const deliver=events=>execute('window.deliver('+JSON.stringify(events)+')')
      await execute('window.beginCase()')
      for(let i=0;i<24;i++){
        const start=performance.now(),wall=Date.now()
        const lost=mode==='lost'&&focus
        const lift=focus?Math.min(120,++step*30):0
        const {data,events}=await request('frame',lost?{profile:'self',label:null}:{profile:'self',label,lift})
        route.push(Math.round(performance.now()-start))
        const updates=request('updates')
        if(data.attention){
          assert.equal(data.attention.code,'allowed')
          const action=events.find(e=>e.type==='avatar:intent')
          assert(action&&!action.voice&&action.object_focus&&!focus,'只允许一次实物表演')
          focus=action.object_focus
          assert.equal(!!focus.moving,moving)
        }
        let receipts=await deliver(events)
        const pending=(await updates).events
        if(pending.length){
          for(const msg of pending){
            assert.equal(msg.type,'vision:object_update')
            assert.equal(msg.sequence,events.find(e=>e.type==='vision:attention').sequence)
            assert.equal(msg.observation_id,focus.observation_id)
            assert(!('label' in msg)&&!('profile' in msg))
            outcomes.push(msg.state)
            sent.push([lift,msg.state==='sample'?Math.round(msg.y*1000)/1000:null])
          }
          receipts=receipts.concat(await deliver(pending))
          latency.push(Date.now()-wall)
        }
        for(const receipt of receipts){
          if(receipt.phase==='started')assert.equal(receipt.focus_ms,moving?dwell:undefined)
          phases.push(receipt.phase)
          await request('receipt',{receipt})
        }
        if(phases.length===2)break
        const quick=data.state==='confirming'||data.object?.recheck===true
        // 定点也用同样位置和节拍的输入，单独测定位更新本身的差异。
        const period=sampling.period(start,!!data.present,false,undefined,false,false,true,
          quick||(!moving&&!!focus&&step<6),
          data.state==='confirming'||data.object?.verify_person===true)
        if(period===125&&data.object?.tracking)accepted++
        await delay(sampling.nextDelay(period,performance.now()-start))
      }
      const points=await execute('window.endCase()')
      const stop=await request('stop')
      await deliver(stop.events)
      assert.deepEqual(phases,['started','finished'])
      const looking=points.filter(p=>p.source==='object')
      const start=looking[0].ms
      const last=looking.at(-1)
      const back=points.find(p=>p.ms>last.ms&&p.source==='camera'&&p.eyeX>.05)
      const down=looking.find(p=>p.eyeY<-.025)
      assert(back&&focus&&down)
      const positive=looking.find(p=>p.ms>down.ms&&p.eyeY>.02)
      if(mode==='lost'){
        assert.deepEqual(outcomes,['lost'])
        assert(last.ms-start<dwell-100,'丢失时应提前回看')
      }else if(moving){
        assert(accepted>=3&&outcomes.length>=3&&outcomes.every(s=>s==='sample'),JSON.stringify({accepted,sent}))
        assert(positive&&last.eyeY>.04,JSON.stringify({sent,last}))
      }else{
        assert(!positive&&!outcomes.length)
      }
      const tail=looking.filter(p=>p.ms-start>=dwell-145)
      const meanError=tail.reduce((sum,p)=>{
        // 以初次确认的中心为基准，按照已知的每 125ms 上移 30px 计算理想眼球纵坐标。
        const y=focus.y-Math.min(120,(p.ms-start)*30/125)/156
        return sum+Math.abs(p.eyeY-(-y*.24*.7*2))
      },0)/tail.length
      result.cases.push({model,mode,phases,firstMs:start,lookMs:last.ms-start,
        ...(tail.length?{eyeError:+meanError.toFixed(4)}:{}),upMs:positive?positive.ms-start:undefined,
        eyeEnd:+last.eyeY.toFixed(4),backMs:back.ms-start,routeMs:route.slice(1),updateMs:latency,updates:sent})
      await delay(250)
    }
    const [fixed,moved]=result.cases.slice(-3)
    assert(moved.eyeError<fixed.eyeError*.6,JSON.stringify({fixed,moved}))
  }
  const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
  assert(frames>0&&mismatches===0)
  return {...result,frames,mismatches}
}
