// 真实 Live2D 模型与物理回调，使用合成的当前观察帧，独立进程，无摄像头。
const assert=require('node:assert/strict')

async function probe(){
  const {api,role,receipts}=window.focusTest
  let sequence=0,faceX=0
  const observation_id='turn'
  const face=()=>{
    const sent_ms=Date.now()
    if(!api.receiveCameraAttention({
      type:'vision:attention',character_id:role,character_revision:1,observation_id,
      state:'sample',sequence:++sequence,sent_ms,valid_until_ms:sent_ms+1500,
      x:-faceX,y:0,confidence:.95,
    },role,1))throw Error('无效的注视样本')
  }
  const pose=()=>{
    const {inputs}=api.getPhysicsPoseState()
    return [api.getGazeState().eyeX,inputs.ParamAngleX,inputs.ParamBodyAngleX,
      inputs.ParamAngleZ,inputs.ParamBodyAngleZ,api.getEmbodimentState().attention]
  }
  const cases=[]
  async function stage(kind,sign,ms){
    const initial=pose()
    if(kind==='face')faceX=sign*.85
    const start=performance.now()
    face()
    if(kind==='object')api.applyAvatarIntent({
      source:'vision',intent_id:'turn-'+sequence,session_id:'session',
      performance:'question',priority:3,object_focus:{observation_id,sequence,x:-sign*.85,y:.45},
    })
    const points=[]
    let elapsed=0,renew=550
    while(elapsed<ms){
      await new Promise(r=>requestAnimationFrame(r))
      elapsed=performance.now()-start
      points.push([elapsed,...pose()])
      if(elapsed>=renew){face();renew+=550}
    }
    if(sign)cases.push({kind,sign,initial,points})
  }
  await stage('face',0,1300)
  for(const sign of [1,-1,1,-1])await stage('face',sign,1150)
  for(const sign of [1,-1]){
    await stage('object',sign,1850)
    if(sign===1)await stage('face',1,1150)
  }
  const {frames,mismatches}=api.getPhysicsPoseState()
  return {role,frames,mismatches,cases,phases:receipts.map(r=>r.phase)}
}

module.exports=async function run(window){
  const data=await window.webContents.executeJavaScript('('+probe.toString()+')()')
  assert.deepEqual(data.phases,['started','finished','started','finished'])
  assert(data.frames>0&&!data.mismatches)
  for(const c of data.cases){
    const {points,kind,sign}=c
    const at=t=>points.find(p=>p[0]>=t)
    const first=(index,min,dir=sign,from=0)=>{
      const point=points.find(p=>p[0]>=from&&p[index]*dir>=min)
      return point?Math.round(point[0]-from):null
    }
    c.eye=first(1,.05);c.head=first(2,.5);c.body=first(3,.15)
    const end=at(kind==='object'?760:1080)
    c.final=end.slice(1,6).map(v=>Number.isFinite(v)?+v.toFixed(3):null)
    c.gap95=+points.slice(1).map((p,i)=>p[0]-points[i][0]).sort((a,b)=>a-b)[Math.floor(points.length*.95)].toFixed(2)
    if(kind==='object'){
      const back=points.find(p=>p[6]==='camera')?.[0]
      c.rollAt550=+at(550)[4].toFixed(3)
      c.returnAt=Math.round(back)
      c.eyeBack=first(1,.05,-sign,back)
      c.headBack=first(2,.5,-sign,back)
      c.bodyBack=first(3,.15,-sign,back)
      c.returnPose=points.at(-1).slice(1,6).map(v=>Number.isFinite(v)?+v.toFixed(3):null)
      assert(c.rollAt550*sign < -1.5&&c.returnAt>=790&&c.returnAt<=880)
      assert(c.eyeBack>0&&c.eyeBack<c.headBack&&c.headBack<380&&c.headBack<c.bodyBack)
      assert(c.returnPose[2]*sign<-.4)
    }
    if(!process.argv.includes('--raw-turn'))delete c.points
    assert(c.eye&&c.head&&c.eye<c.head&&end[6]===(kind==='face'?'camera':'object'))
    assert(c.body>c.head&&c.body<600&&c.final[2]*sign>.45,JSON.stringify(c.final))
  }
  return data
}
