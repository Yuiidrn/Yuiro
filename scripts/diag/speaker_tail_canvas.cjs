// 固定同一批采样的旧版和新版选择，验证长等待在画布中的实际表现。无需音频或相机设备。
const assert=require('node:assert/strict')
const cases=require('./speaker_tail_cases.json')

async function replay(rows) {
  const {api,role,user,nextTick,finish}=window.focusTest
  const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve))
  const result=[]
  let turn=0
  for(const row of rows)for(const version of row.rightFirst?['after','before']:['before','after']){
    const scope={speech_id:'probe-'+(++turn),generation:turn}
    let at=performance.now()
    user.listeningSample=()=>({scope,turn,at,level:.2})
    user.presence='listening'
    await nextTick()
    const start=performance.now(),sign=row.rightFirst?1:-1
    const steps=row[version]
    let i=0,first,eye,head,body,previous=false,delay=0
    while(performance.now()-start<4550){
      await frame()
      at=performance.now()
      const ms=at-start
      const target=api.getEmbodimentState().attention==='camera'
      const gaze=api.getGazeState().eyeX*sign
      const {inputs}=api.getPhysicsPoseState()
      if(target&&ms<1800&&gaze<-.05)previous=true
      if(target&&first!==undefined){
        if(gaze>=.05)eye??=Math.round(ms-1800)
        if(inputs.ParamAngleX*sign>=.5)head??=Math.round(ms-1800)
        if(inputs.ParamBodyAngleX*sign>=.12)body??=Math.round(ms-1800)
      }
      // 原采样时钟加固定 25 ms 的推理及交付延时。不能用同一渲染帧补发多次。
      const due=50+i*90+25
      if(i>=steps.length||ms<due)continue
      const pick=steps[i++],now=Date.now()
      delay=Math.max(delay,Math.round(ms-due))
      if(pick===1)first??=Math.round(ms-1800)
      const accepted=api.receiveCameraAttention({
        type:'vision:attention',character_id:role,character_revision:1,
        sent_ms:now,valid_until_ms:now+310,sequence:i,observation_id:scope.speech_id,
        ...(pick===null?{state:'lost'}:{state:'sample',x:(pick===1?-.5:.5)*sign,
          y:0,confidence:.95,listening:scope}),
      },role,1)
      if(!accepted)throw Error('观察帧被拒绝 '+JSON.stringify({role,turn,i,ms}))
    }
    result.push({version,rightFirst:row.rightFirst,reply:row.reply,first,eye,head,body,previous,delay})
    api.clearCameraAttention()
    user.listeningSample=()=>undefined
    await nextTick()
    await new Promise(r=>setTimeout(r,450))
  }
  const {frames,mismatches}=api.getPhysicsPoseState()
  await finish()
  return {role,frames,mismatches,result}
}

module.exports=async window=>{
  const data=await window.webContents.executeJavaScript('('+replay.toString()+')('+JSON.stringify(cases)+')')
  assert(data.frames>0&&data.mismatches===0)
  for(const row of data.result){
    assert(row.previous&&row.delay<90&&row.eye>=row.first&&row.head>row.eye&&row.body>row.head,JSON.stringify(row))
    if(row.version==='before')continue
    const old=data.result.find(r=>r.version==='before'&&r.reply===row.reply&&r.rightFirst===row.rightFirst)
    assert(row.reply===0?old.eye-row.eye>600:Math.abs(old.eye-row.eye)<80,JSON.stringify([old,row]))
  }
  return data
}
