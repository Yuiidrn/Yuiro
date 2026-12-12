// 在 attention_canvas_live.cjs --focus 中运行。测试帧只经本地管道传递，未开启设备。
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const {setTimeout:delay}=require('node:timers/promises')
const assert=require('node:assert/strict')
const path=require('node:path')

function install(){
  const {api,role,receipts}=window.focusTest
  let points=[],start=0,raf
  const sample=()=>{
    const {eyeX,eyeY}=api.getGazeState()
    const {inputs}=api.getPhysicsPoseState()
    points.push({ms:Math.round(performance.now()-start),eyeX,eyeY,head:inputs.ParamAngleX,pitch:inputs.ParamAngleY,
      body:inputs.ParamBodyAngleX,roll:inputs.ParamAngleZ,
      source:api.getEmbodimentState().attention})
    raf=requestAnimationFrame(sample)
  }
  window.deliver=async events=>{
    for(const event of events){
      if(event.type==='vision:attention'){
        if(!api.receiveCameraAttention(event,role,1))throw Error('注视帧被拒绝 '+event.state+' 帧序 '+event.sequence+' 延迟 '+(Date.now()-event.sent_ms))
      }else if(event.type==='vision:object_update'){
        if(!api.receiveObjectUpdate(event))throw Error('物品更新未接收')
      }else if(event.type==='avatar:intent'){
        if(Date.now()>=event.expires_at_ms||event.character_id!==role||event.character_revision!==1)
          throw Error('表演已过期')
        api.applyAvatarIntent(event)
      }
    }
    await new Promise(resolve=>requestAnimationFrame(resolve))
    return receipts.splice(0)
  }
  window.beginCase=()=>{
    points=[];start=performance.now();sample()
  }
  window.endCase=()=>{
    cancelAnimationFrame(raf)
    return points
  }
}

module.exports=async function run(window,role,FaceSampling){
  const root=path.resolve(__dirname,'../..')
  const python=process.env.YUIRO_PYTHON||path.join(root,process.platform==='win32'
    ?'.env-local/engine-venv2/Scripts/python.exe':'.venv/bin/python')
  const child=spawn(python,[path.join(__dirname,'vision_focus_bridge.py')],{
    cwd:root,stdio:['pipe','pipe','inherit']})
  const messages=createInterface({input:child.stdout})[Symbol.asyncIterator]()
  const request=async (op,args={})=>{
    child.stdin.write(JSON.stringify({op,...args})+'\n')
    const {value,done}=await messages.next()
    if(done)throw Error('观察进程提前结束')
    return JSON.parse(value)
  }
  const execute=code=>window.webContents.executeJavaScript(code)
  await execute('('+install.toString()+')()')
  const result={role,cases:[]}
  try{
    if(process.argv.includes('--pair')){
      return await require('./vision_pair_cases.cjs')({role,request,execute})
    }
    if(process.argv.includes('--fresh')){
      return await require('./vision_fresh_cases.cjs')({role,request,execute})
    }
    if(process.argv.includes('--hand-lift')){
      return await require('./vision_lift_cases.cjs')({role,request,execute,FaceSampling})
    }
    if(process.argv.includes('--moving')){
      return await require('./vision_moving_cases.cjs')({role,request,execute,FaceSampling})
    }
    const label=role==='hotaru'?'cup':'cat'
    for(const mode of ['fixed','adaptive','warm-fixed','warm-adaptive','swap']){
      await request('start',{role})
      const sampling=new FaceSampling()
      const phases=[],periods=[]
      let focus,switched=false
      const fixed=mode.endsWith('fixed')
      if(mode.startsWith('warm')){
        // 两组先看同一位空手的人，第二次常规物品扫描后的下一帧才拿出物品。
        for(let i=0;i<4;i++){
          const t=performance.now()
          const {data,events}=await request('frame',{profile:'self',label:null,fixed})
          assert(!data.attention)
          await execute('window.deliver('+JSON.stringify(events)+')')
          await delay(Math.max(0,205-(performance.now()-t)))
        }
      }
      await execute('window.beginCase()')
      for(let i=0;i<18;i++){
        const started=performance.now()
        const {data,events}=await request('frame',{profile:switched?'friend':'self',label:switched?null:label,fixed})
        if(data.attention){
          assert.equal(data.attention.code,'allowed')
          const action=events.find(e=>e.type==='avatar:intent')
          assert(action&&!action.voice&&action.object_focus)
          focus=action.object_focus
          const face=events.find(e=>e.type==='vision:attention')
          assert.equal(focus.observation_id,face.observation_id)
          assert.equal(focus.sequence,face.sequence)
          assert(focus.x>0&&focus.y>0&&face.x<0)
          assert.deepEqual(data.lines.object_center,[(focus.x+1)/2,(focus.y+1)/2])
        }
        const receipts=await execute('window.deliver('+JSON.stringify(events)+')')
        for(const receipt of receipts){
          phases.push(receipt.phase)
          if(!switched)await request('receipt',{receipt})
        }
        if(phases.length===2)break
        if(mode==='swap'&&phases[0]==='started')switched=true
        const quick=data.state==='confirming'||data.object?.recheck===true
        const period=sampling.period(started,data.present,!!data.interaction_busy,undefined,
            false,false,true,!fixed&&quick)
        periods.push(period)
        await delay(sampling.nextDelay(period,performance.now()-started))
      }
      const points=await execute('window.endCase()')
      const stop=await request('stop')
      await execute('window.deliver('+JSON.stringify(stop.events)+')')
      assert(focus&&points.length>10)
      if(mode==='warm-adaptive')assert.deepEqual(periods.slice(0,2),[125,125])
      assert.deepEqual(phases,['started',switched?'cancelled':'finished'])
      const object=points.filter(p=>p.source==='object')
      const last=object.at(-1)
      assert(last&&points.some(p=>p.ms<object[0].ms&&p.source==='camera'&&p.eyeX>.02))
      // 从转向前一帧的真实姿态算半程。待机时头可能已经向物品一侧偏转，
      // 固定的零位不能用来衡量眼头先后。默认镜像、注视 .7、头部 1。
      const before=points[points.indexOf(object[0])-1]
      const aim=-focus.x*.30*.7
      const half=(key,target)=>object.find(p=>
        Math.abs(p[key]-target)<=Math.abs(before[key]-target)*.5)
      const eye=half('eyeX',aim*2)
      const head=half('head',aim*30)
      const returned=points.find(p=>p.ms>last.ms&&p.source==='camera'&&p.eyeX>.05)
      if(!switched){
        assert(eye&&head&&returned&&eye.ms<head.ms,JSON.stringify({before,eye,head,returned}))
        assert(object.some(p=>p.eyeX<-.1&&p.head<-.3))
        assert(object.some(p=>p.eyeY<-.04))
        assert(periods.includes(200),'平稳后必须降回常规采样频率')
      }else assert.equal(points.at(-1).source,'none')
      result.cases.push({mode,label,phases,periods,frames:points.length,firstLookMs:object[0].ms,
        eyeHalfMs:eye?.ms,headHalfMs:head?.ms,faceAgainMs:returned?.ms,
        minEyeX:Math.min(...object.map(p=>p.eyeX)),minEyeY:Math.min(...object.map(p=>p.eyeY))})
      await delay(300)
    }
    const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
    assert(frames>0&&mismatches===0)
    return {...result,frames,mismatches}
  }finally{
    child.stdin.end()
    await execute('window.focusTest.finish()')
  }
}
