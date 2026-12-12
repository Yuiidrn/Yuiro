// 回放实际画布的 ticker 和物理前回调。用固定帧间隔，不含设备、桌面采样、WebGL 和显示延迟。
// 对照旧版：node scripts/diag/attention_response_test.cjs --baseline 1cb2980
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const { execFileSync } = require('node:child_process')
const ts = require('../../shell/node_modules/typescript')
const baseline = process.argv[2] === '--baseline' && process.argv[3]
function read(path) {
  const file = 'shell/src/renderer/src/' + path
  return baseline ? execFileSync('git', ['show', baseline + ':' + file], { encoding:'utf8' }) : fs.readFileSync(file, 'utf8')
}
function between(source, from, to) {
  const start = source.indexOf(from), end = source.indexOf(to, start)
  assert(start >= 0 && end > start, '找不到生产代码 ' + from)
  return source.slice(start, end)
}
function compile(code) {
  return ts.transpileModule(code, {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
}
const avatar = {}
for (const module of ['listeningReaction','attentionPursuit','gaze','expressionDirection','replyPose','physicsPoseOrder','intentLease']) {
  vm.runInNewContext(compile(read('avatar/' + module + '.ts')), {exports:avatar})
}
const cameraModule = compile(read('avatar/cameraAttention.ts'))
const canvas = read('components/Live2DCanvas.vue')
// 旧版仅测同一段鼠标输入；物品落点、回执与超时使用当前画布的实际实现。
const visionHooks = baseline ? [] : [
  between(canvas, 'function finishReceipt(', 'const props = defineProps'),
  between(canvas, 'function cancelPerformance()', 'watch(idlePref.afterglowMs'),
  between(canvas, 'function completeAppearance()', 'function beginPoseReturn('),
  between(canvas, 'function clearReleaseTimer()', '/** 排定'),
  between(canvas, 'function scheduleRelease(', 'function applyExpression('),
  between(canvas, 'function applyAvatarIntent(', 'function listMotions('),
  'cameraApi = {' + between(canvas,'  receiveCameraAttention:', '  getEmbodimentState:') + '}',
]
const production = compile([
  ...visionHooks,
  between(canvas, 'function beginPoseReturn(', 'function scheduleRelease'),
  between(canvas, 'const returnParameterIds=', 'let resizeObserver'),
  between(canvas, '  tickerCb = () => {', '  app.ticker.add(tickerCb)'),
  between(canvas, '    const gazeIds=', '    // 只观测最终帧'),
].join('\n'))
// 旧版通过 SDK 插值再交给画布，比较时也运行同版本控制器。
const sdk = fs.readFileSync('shell/node_modules/pixi-live2d-display/dist/cubism4.es.js','utf8')
const FocusController = vm.runInNewContext(
  between(sdk, 'var __defProp', 'var __async') + between(sdk,'const EPSILON = 0.01;', 'class ModelSettings') + 'FocusController',
  {clamp:(v,min,max)=>Math.max(min,Math.min(max,v))})
const ref = value => ({value})
const noop = () => {}
function fixture(fps, strength, role='hotaru', body=true) {
  const dt = 1000 / fps
  let now = 10000
  const clock = {now:()=>now}
  const cameraExports = {}
  vm.runInNewContext(cameraModule,{exports:cameraExports,Date:clock})
  const receipts = [], timers = new Map()
  const idle = {stops:0,starts:0,motionStops:0}
  let timerId = 0
  const base = {ParamAngleX:0,ParamAngleY:0,ParamAngleZ:0,ParamEyeBallX:0,ParamEyeBallY:0}
  if(body)Object.assign(base,{ParamBodyAngleX:0,ParamBodyAngleZ:0})
  const pose = {...base}
  const internal = {
    updateNaturalMovements:noop, motionManager:{isFinished:()=>true},
    focusController:new FocusController(),
    coreModel:{
      getModel:()=>({parameters:{ids:Object.keys(pose)}}),
      getParameterValueById:id=>pose[id],
      setParameterValueById:(id,v)=>{pose[id]=v},
      addParameterValueById:(id,v)=>{pose[id]+=v},
    },
  }
  const preferences = {gaze:true,head:true,gazeAmount:.7,headAmount:1,camera:true,mirror:false}
  const mouse = {x:ref(50),y:ref(20)}
  const ctx = {
    ...avatar, Date:clock,performance:clock,internal,mm:internal.motionManager,
    model:{internalModel:internal,update:ms=>{internal.focusController.update(ms);internal.updateNaturalMovements()}},
    revision:1,modelRevision:1,app:{ticker:{deltaMS:dt}},props:{mouthOpen:0,presence:'idle'},
    modelRect:ref({left:0,top:0,width:100,height:100}),relativeMouse:mouse,avatarState:ref({until:0}),
    idlePref:{gestureCooldownMs:ref(12000),gazeEnabled:ref(true),reactiveEnabled:ref(true),gazeStrength:ref(strength),gazeHoldMs:ref(2200),
      glanceEnabled:ref(false),glanceStrength:ref(0),replyMotionStrength:ref(.7)},
    embodied:{config:ref(preferences),role:ref(role)},intentLease:new avatar.IntentLease(),
    afterglow:{active:()=>false},companionGlance:{x:0,y:0,step:noop,reset:noop},speechRhythm:{step:()=>0,reset:noop},
    gazeActivity:new avatar.GazeActivity(),cameraAttention:new cameraExports.CameraAttention(),
    liveListening:new avatar.ListeningReaction(),lastListeningGestureAt:-Infinity,
    attentionPursuit:new avatar.AttentionPursuit(),direction:avatar.deliveryDirection(''),
    lastRenderedPose:null,motionReturn:null,attentionSource:'none',gazeWeight:0,gazeOwns:false,cameraOwns:false,
    pendingReplyMotion:null,sdkMotionActive:false,replyMotionOwned:false,replyEngaged:false,replyGestureSlot:'',
    listenerUntil:0,listenerStarted:now,replyStartedAt:now,replyAccentAt:now,replyNodAt:-Infinity,
    pendingReplyGesture:0,replyPoseValues:{},lastDiagnosticAt:Infinity,physicsInputIds:[],
    stopIdle:()=>idle.stops++,stopModelMotion:()=>idle.motionStops++,startIdle:()=>idle.starts++,
    manifest:ref(null),resolveExpression:()=>({from:'none'}),resolveMotion:()=>null,
    activeReceipt:null,releaseTimer:null,motionRequestRevision:0,
    clearAfterglow:noop,startAfterglow:()=>false,restorePresenceExpression:noop,
    emit:(event,payload)=>{if(event==='receipt')receipts.push(payload)},
    window:{
      setTimeout:(fn,ms)=>{timers.set(++timerId,{fn,at:now+ms});return timerId},
      clearTimeout:id=>timers.delete(id),
    },
  }
  vm.runInNewContext(production,ctx)
  const tick=()=>{
    now+=dt
    for(const [id,timer] of timers)if(timer.at<=now){timers.delete(id);timer.fn()}
    Object.assign(pose,base)
    ctx.tickerCb()
    return {...pose}
  }
  let sequence=0
  const camera=(x,state='sample')=>assert(ctx.cameraAttention.accept({
    character_id:role,character_revision:1,observation_id:'mock',state,sequence:++sequence,
    x,y:0,confidence:.9,sent_ms:now,valid_until_ms:now+1500},role,1,now))
  tick()
  return {ctx,tick,base,mouse,camera,preferences,dt,idle,receipts,timers}
}

const results = []
for (const fps of [24,30,60,120]) for (const [role,strength] of [['hotaru',.10],['hiyori',.18]]) {
  const {tick,mouse,dt} = fixture(fps,strength,role)
  // 从模型中心到右边缘，模型宽度 100 CSS px。
  mouse.x.value = 100
  const row = {role,fps}
  let eye = 0, maxEyeSpeed = 0
  for (let i=1;i<=2*fps;i++) {
    const pose=tick()
    for (const ratio of [.1,.5,.9]) {
      if (pose.ParamEyeBallX>=ratio*strength) row['eye'+ratio*100]??=Math.round(i*dt)
    }
    if (pose.ParamAngleX>=.5*15*strength) row.head50??=Math.round(i*dt)
    maxEyeSpeed = Math.max(maxEyeSpeed, Math.abs(pose.ParamEyeBallX-eye)*fps)
    eye=pose.ParamEyeBallX
  }
  mouse.x.value=0
  for (let i=1;i<=fps;i++) {
    const next=tick().ParamEyeBallX
    maxEyeSpeed=Math.max(maxEyeSpeed,Math.abs(next-eye)*fps)
    eye=next
  }
  row.maxEyeSpeed=Number(maxEyeSpeed.toFixed(3))
  results.push(row)
  if (!baseline) {
    assert(row.eye50<=125 && row.eye90<=300 && row.eye50<row.head50, JSON.stringify(row))
    assert(maxEyeSpeed<=2.00001, JSON.stringify(row))
    assert(Math.abs(eye+strength)<.005, '反向后未收敛')
  }
}
console.table(results)
if (baseline) process.exit(0)

// 运行实际的角色切换与视觉帧入口。模型路径相同、旧连接尚未关闭时也要立即撤回表演。
const shell = read('App.vue')
const switchAndAttention = compile(`function receive(msg) {
  ${between(shell,"if (msg.type === 'character:switching') {","} else if (msg.type === 'character:changed')")}
  } else ${between(shell,"if (msg.type === 'vision:attention') {","} else if (msg.type === 'vision:avatar_cancel')")}
  }
}`)
function objectFixture(fps=60) {
  const f=fixture(fps,.18)
  const app={
    petComponent:ref(f.ctx.cameraApi),activeCharacter:ref('hotaru'),characterRevision:ref(1),
    resultCharacterSwitching:false,sentMsg:ref(null),isRecording:ref(false),
    clearChatImage:noop,cancelSong:noop,clearSentenceExpression:noop,agentReactions:{reset:noop},
    presenceEvent:noop,clearResultCard:noop,hideSpeech:noop,stopPlayback:noop,stop:noop,clearActivity:noop,
  }
  vm.runInNewContext(switchAndAttention,app)
  const frame=(patch={})=>{
    const now=f.ctx.Date.now()
    app.receive({type:'vision:attention',character_id:'hotaru',character_revision:1,observation_id:'o',
      state:'sample',sequence:1,x:-.1,y:0,confidence:.95,sent_ms:now,valid_until_ms:now+1500,...patch})
  }
  const act=(id='look',patch={},performance='question')=>f.ctx.applyAvatarIntent({
    intent_id:id,session_id:'session',source:'vision',performance,priority:3,
    object_focus:{observation_id:'o',sequence:1,x:-.8,y:.6,...patch},
  })
  const advance=frames=>{
    let pose
    for(let i=0;i<frames;i++)pose=f.tick()
    return pose
  }
  const phases=()=>f.receipts.filter(r=>r.intent_id==='look').map(r=>r.phase)
  return {...f,app,frame,act,advance,phases}
}

// 取同一水平线上的实物和人脸，纵向轨道只由回看动作驱动。
for(const fps of [24,30,60,120]){
  for(const [action,dwell,degrees] of [['smile',700,-1.8],['celebrate',700,-2.6],
        ['greet',700,-2.1],['surprise',560,2.3],['thinking',920,-.9],['question',810,1.5]]){
    const {frame,act,tick,dt,phases}=objectFixture(fps)
    frame()
    act('look',{y:0},action)
    let last={ParamAngleX:0,ParamAngleY:0},peak=0
    for(let n=1;n*dt<dwell+820;n++){
      if(n===Math.floor(fps*.45))frame({sequence:2,x:.7})
      const pose=tick(),ms=n*dt-dwell
      assert(Math.hypot(pose.ParamAngleX-last.ParamAngleX,pose.ParamAngleY-last.ParamAngleY)<=45*dt/1000+1e-6)
      if(ms<199||ms>721)assert(Math.abs(pose.ParamAngleY)<.001,'动作只能出现在回看阶段')
      assert.equal(pose.ParamEyeBallY,0,'不能带偏眼球')
      peak=Math.max(peak,pose.ParamAngleY/degrees)
      last=pose
    }
    assert(peak>.97&&peak<=1.001,action+' '+fps+' '+peak)
    assert.deepEqual(phases(),['started'])
  }
  for(const mode of ['lost','head-off','amount-zero','cancel']){
    const {ctx,frame,act,tick,preferences,phases}=objectFixture(fps)
    frame()
    if(mode==='head-off')preferences.head=false
    if(mode==='amount-zero')preferences.headAmount=0
    act('look',{y:0,moving:mode==='lost'},'smile')
    for(let n=0;n<fps*1.4;n++){
      if(n===Math.floor(fps*.5))frame({sequence:2})
      if(mode==='cancel'&&n===Math.floor(fps*.8))ctx.cancelPerformance()
      assert(Math.abs(tick().ParamAngleY)<.001,mode)
    }
    if(mode==='cancel')assert.deepEqual(phases(),['started','cancelled'])
  }
}
{
  const {frame,act,advance,tick,phases}=objectFixture(60)
  frame()
  act('look',{y:0},'smile')
  const dip=advance(69).ParamAngleY
  assert(dip<-1.7)
  act('replacement',{y:0},'question')
  const next=tick().ParamAngleY
  assert.deepEqual(phases(),['started','cancelled'])
  assert(Math.abs(next-dip)<.1,'接管时要从已显示的点头姿态交接 '+dip+' → '+next)
}
console.log('回看时点头、抬头、眼球独立、角速度和中断退让通过')
for(const fps of [24,60,120]){
  const {ctx,frame,act,advance,phases,receipts,timers}=objectFixture(fps)
  frame()
  act()
  const left=advance(fps/2)
  assert.equal(ctx.attentionSource,'object')
  assert(left.ParamEyeBallX<-.25 && left.ParamEyeBallY<-.13 && left.ParamAngleX<0 && left.ParamAngleZ>0,
    '先向左下物体转眼、转头和侧头')
  frame({sequence:2,x:.9,y:-.5})
  act('old')
  assert.equal(receipts.at(-1).reason,'stale','旧落点不可抢占已开始的表演')
  assert.deepEqual(phases(),['started'])
  const right=advance(fps)
  assert.equal(ctx.attentionSource,'camera')
  assert(right.ParamEyeBallX>.16 && right.ParamEyeBallY>.06 && right.ParamAngleX>0,'回看最新人脸位置')
  advance(fps/4)
  assert.deepEqual(phases(),['started','finished'])
  assert(!ctx.cameraAttention.looking && !timers.size)
  advance(fps/2)
  assert.equal(ctx.attentionSource,'none','新帧超时后释放镜头注视')
}
for (const fps of [24,60,120]){
  const {ctx,app,act,frame,advance,phases,receipts,timers}=objectFixture(fps)
  frame()
  act('look',{moving:true})
  assert.equal(receipts[0].focus_ms,810)
  const send=(sequence,y,patch={})=>{
    frame({sequence})
    const now=Math.round(ctx.Date.now())
    const data={type:'vision:object_update',character_id:'hotaru',character_revision:1,
      intent_id:'look',observation_id:'o',state:'sample',sequence,x:-.8,y,
      sampled_ms:now-20,valid_until_ms:now+200}
    app.receive({...data,...patch})
    return data
  }
  const pose=advance(Math.round(fps*.125))
  assert(pose.ParamEyeBallY<-.08)
  const stale=send(2,.22,{intent_id:'wrong'})
  for (const patch of [
    {sequence:1},{sequence:3},{observation_id:'other'},{x:NaN},{x:1.1},{y:-.8},
    {character_id:'hiyori'},{character_revision:2},{sampled_ms:NaN},
    {sampled_ms:stale.sampled_ms+90},{valid_until_ms:stale.sampled_ms+1},
    {valid_until_ms:stale.sampled_ms+251},{state:'bad'},
  ])assert.equal(ctx.cameraApi.receiveObjectUpdate({...stale,...patch}),false)
  assert.equal(ctx.cameraApi.receiveObjectUpdate(stale),true)
  assert.equal(ctx.cameraApi.receiveObjectUpdate(stale),false,'同一帧不得重复更新')
  const mid=advance(Math.round(fps*.125))
  send(3,-.16)
  const up=advance(Math.round(fps*.125))
  assert(mid.ParamEyeBallY<0 && up.ParamEyeBallY>.035,'目标上移时视线必须上移')
  send(4,-.38)
  advance(Math.round(fps*.1))
  const lost=send(5,0,{state:'lost'})
  advance(2)
  assert.equal(ctx.attentionSource,'camera','物品丢失时提前回看人脸')
  frame({sequence:6})
  assert(!ctx.cameraApi.receiveObjectUpdate({...lost,sequence:6}),'丢失后迟到物品不能复活')
  advance(fps*1.5)
  assert.deepEqual(phases(),['started','finished'])
  assert(!timers.size)
}
{
  const {ctx,act,frame,advance,phases}=objectFixture()
  frame()
  act('look',{moving:true})
  advance(21)
  assert.equal(ctx.attentionSource,'camera','位置更新断供后主动回看')
  frame({sequence:2})
  advance(2)
  assert.equal(ctx.attentionSource,'camera')
  assert.deepEqual(phases(),['started'])
}
console.log('移动目标同帧更新、非法包拒绝、断供及提前回看通过')
for(const reason of ['lost','end','expired','switch','disabled']){
  const {app,ctx,act,frame,advance,phases,receipts,timers,preferences}=objectFixture()
  frame(reason==='expired'?{valid_until_ms:ctx.Date.now()+100}:{})
  act()
  advance(3)
  assert.equal(ctx.attentionSource,'object')
  if(reason==='switch'){
    app.receive({type:'character:switching'})
    assert.deepEqual(phases(),['started','cancelled'],'切角时不等待下一帧或断线')
    frame({sequence:2})
    assert.equal(ctx.cameraAttention.target(),null,'切换过程中不接收旧角色新帧')
    app.activeCharacter.value='hiyori';app.characterRevision.value=2;app.resultCharacterSwitching=false
    frame({sequence:3})
    frame({sequence:4,character_id:'hiyori'})
  }else if(reason==='disabled') preferences.gazeAmount=0
  else if(reason!=='expired')frame({state:reason,sequence:2})
  advance(5)
  assert.deepEqual(phases(),['started','cancelled'],reason)
  assert(!ctx.cameraOwns && !ctx.cameraAttention.looking && !timers.size,reason)
  if(reason!=='disabled'){
    act('stale')
    assert.equal(receipts.at(-1).reason,'stale',reason)
  }
  advance(120)
  assert.deepEqual(phases(),['started','cancelled'],'旧定时器不得在取消后补发结束')
  if(reason==='switch'){
    frame({character_id:'hiyori',character_revision:2,x:.5})
    assert(advance(10).ParamEyeBallX>0 && ctx.cameraOwns,'新角色可重新从首帧开始注视')
  }
}
{
  const {ctx,idle,preferences,frame,tick,mouse}=objectFixture()
  preferences.gazeAmount=0
  frame()
  tick()
  assert.equal(ctx.attentionSource,'none')
  assert(!ctx.cameraOwns && ctx.cameraAttention.target(),'零幅度保留有效样本，但不接管待机')
  assert.deepEqual(idle,{stops:0,starts:0,motionStops:0})
  preferences.gazeAmount=.7
  assert(tick().ParamEyeBallX<0)
  preferences.gazeAmount=0
  tick()
  assert.equal(idle.starts,1,'幅度清零要恢复待机')
  mouse.x.value=100
  tick()
  assert.equal(ctx.attentionSource,'mouse','零镜头幅度不禁用独立的鼠标跟随')
}
console.log('物品注视、回看新位置、切角与过期取消、零幅度不抢占待机通过')

// 反向接管、镜头释放和对话交接。刻意用模型素材的极端末帧和不同幅度。
for (const fps of [24,60,120]) {
  const {ctx,tick,base,mouse,camera,preferences} = fixture(fps,.18)
  preferences.headAmount=1.5
  ctx.sdkMotionActive=true
  Object.assign(base,{ParamEyeBallX:.98,ParamAngleX:22,ParamAngleZ:4})
  mouse.x.value=0
  camera(-1)
  let pose=tick()
  assert.deepEqual(pose,base)
  assert.equal(ctx.attentionSource,'none','素材优先')
  ctx.sdkMotionActive=false
  Object.assign(base,{ParamEyeBallX:0,ParamAngleX:0})
  const advance=source=>{
    const prior=pose
    pose=tick()
    assert.equal(ctx.attentionSource,source)
    assert(Math.abs(pose.ParamEyeBallX-prior.ParamEyeBallX)*fps<=2.0001,source+' 眼球跳变')
    assert(Math.abs(pose.ParamAngleX-prior.ParamAngleX)*fps<=45.0001,source+' 头角跳变')
  }
  for(let i=0;i<fps;i++)advance('camera')
  assert(pose.ParamEyeBallX<-.21)
  assert.equal(pose.ParamAngleZ,4)
  mouse.x.value=100
  for(let i=0;i<fps/4;i++)advance('mouse')
  camera(-1)
  ctx.replyEngaged=true
  ctx.replyPoseValues={...pose}
  ctx.direction=avatar.deliveryDirection('thinking')
  advance('mouse')
  mouse.x.value=-200
  for(let i=0;i<fps/4;i++)advance('camera')
  camera(0,'end')
  for(let i=0;i<fps/2;i++)advance('intent')
  assert(pose.ParamEyeBallX>0)
  ctx.replyEngaged=false
  ctx.beginPoseReturn()
  for(let i=0;i<fps;i++)advance('none')
  assert(Math.abs(pose.ParamEyeBallX)<.005)
  ctx.intentLease.accepts=()=>false
  mouse.x.value=30
  advance('none')
  assert(!ctx.gazeOwns,'未到期的高优先级租约不可被鼠标打断')
}
{
  const {ctx,tick,mouse,camera,preferences}=fixture(60,.18)
  preferences.gaze=false
  camera(.7)
  ctx.replyEngaged=true
  ctx.direction=avatar.deliveryDirection('shy')
  assert.equal(tick().ParamEyeBallX,0)
  mouse.x.value=100
  assert(tick().ParamEyeBallX>0,'关掉镜头/对话注视后仍可独立跟随鼠标')
  ctx.props.performanceOnly=true
  assert.equal(ctx.attentionSource,'mouse')
  tick()
  assert.equal(ctx.attentionSource,'none')
  assert(!ctx.cameraOwns&&!ctx.gazeOwns)
}
// 连续小幅抖动和掉帧后的斜向移动同样要受限。
const pursuit=new avatar.AttentionPursuit()
for(let i=0;i<300;i++){
  pursuit.step([i%2?.002:-.002,0],16)
  assert(Math.abs(pursuit.eyeX)<.0002)
}
pursuit.reset()
pursuit.step([.4,.4],500,true)
assert(Math.hypot(pursuit.eyeX,pursuit.eyeY)<=.050001)
assert(Math.hypot(pursuit.headX,pursuit.headY)<=.075001)
console.log('镜头、鼠标、对话与素材交接，独立开关、租约、抖动和长帧限速通过')

// 人脸复核时短暂 lost。即使待机朝一侧偏，两个方向也要从相近的起点开始。
for(const fps of [24,30,60,120]){
  const times=[]
  for(const sign of [-1,1]){
    const {ctx,base,camera,tick,dt}=fixture(fps,.18)
    let pose=tick()
    for(let i=0;i<fps*2;i++){
      if(i%Math.round(fps/5)===0)camera(sign*.5)
      pose=tick()
    }
    const start=pose.ParamAngleX
    assert(start*sign>1.55)
    base.ParamAngleX=-9
    camera(0,'lost')
    for(let i=0;i<Math.round(70/dt);i++){
      pose=tick()
      assert.equal(ctx.attentionSource,'none')
      assert.equal(ctx.cameraAttention.target(),null)
      assert(Math.abs(pose.ParamAngleX)<Math.abs(start),'复核间隙不能跟着待机继续偏转')
    }
    camera(-sign*.5)
    let eye,head
    for(let i=1;i<=fps;i++){
      const prev=pose
      pose=tick()
      if(pose.ParamEyeBallX*sign<-.05)eye??=i*dt
      if(pose.ParamAngleX*sign<-.5)head??=i*dt
      assert(Math.abs(pose.ParamEyeBallX-prev.ParamEyeBallX)*fps<=2.0001)
      assert(Math.abs(pose.ParamAngleX-prev.ParamAngleX)*fps<=45.0001)
    }
    assert(eye<head && head<390,JSON.stringify({fps,eye,head}))
    times.push(head)
    camera(0,'end')
    for(let i=0;i<fps*2;i++)pose=tick()
    assert(Math.abs(pose.ParamAngleX-base.ParamAngleX)<.2,'停止后仍须回到待机')
  }
  assert(Math.abs(times[0]-times[1])<=1000/fps+.001)
}
console.log('镜头复核间隙回正、双向转眼与转头、退回待机通过')

// 使用实际 ticker 和物理前回调。合成话筒包只在有新采样时更新。
for(const fps of [24,30,60,120])for(const cameraOn of [true,false]){
  const {ctx,tick,preferences,dt,camera,mouse}=fixture(fps,.1)
  preferences.liveListening=true
  ctx.props.presence='listening'
  let sample
  ctx.props.listeningSample=()=>sample
  const play=(ms,level,turn=1)=>{
    const rows=[]
    let next=0
    for(let i=0;i*dt<ms;i++){
      if(i*dt>=next){
        next+=32
        sample=level===undefined?undefined:{turn,at:ctx.performance.now(),level}
      }
      if(cameraOn&&i%Math.round(fps/5)===0)camera(.5)
      rows.push(tick())
    }
    return rows
  }
  play(400,0)
  assert.equal(ctx.liveListening.pitch,undefined)
  play(850,.23)
  assert(ctx.liveListening.pitch>0)
  assert.equal(ctx.attentionSource,cameraOn?'camera':'listener')
  const quiet=play(510,0)
  assert.equal(ctx.liveListening.count,1)
  assert(Math.min(...quiet.map(p=>p.ParamAngleY))<-1.5)
  for(let i=1;i<quiet.length;i++)assert(Math.abs(quiet[i].ParamAngleY-quiet[i-1].ParamAngleY)*fps<=45.001)
  if(cameraOn)assert(quiet.every(p=>p.ParamEyeBallX>.08))
  play(900,.31);play(510,0)
  assert.equal(ctx.liveListening.count,1,'同一轮不重复回应')
  play(40,undefined)
  assert.equal(ctx.liveListening.pitch,undefined)
  play(880,.2,2);play(520,0,2)
  assert.equal(ctx.liveListening.count,1,'下一轮仍尊重动作冷却')
  ctx.liveListening.cancel()
  play(420,.3,2)
  assert.equal(ctx.liveListening.pitch,undefined,'取消不能补演')
  play(490,.2,3)
  assert(ctx.liveListening.pitch>0)
  for(let i=0;i<fps*.25;i++)tick()
  assert.equal(ctx.liveListening.pitch,undefined,'停帧自动退出')
  preferences.liveListening=false
  play(900,.3,4)
  assert.equal(ctx.liveListening.pitch,undefined)
  preferences.liveListening=true
  mouse.x.value=95
  play(300,.3,4)
  assert.equal(ctx.attentionSource,'mouse')
  assert.equal(ctx.liveListening.pitch,undefined)
}
console.log('倾听反馈：停顿、镜头同向、停帧、单轮与跨轮冷却、取消和鼠标接管通过')

// 同一套物理前回调。躯干受待机角和呼吸干扰时也须由眼睛、头部先行。
for (const fps of [24,30,60,120]) for(const sign of [1,-1]){
  const {tick,dt,base,preferences,ctx,camera}=fixture(fps,.18)
  base.ParamBodyAngleX=-sign*5
  base.ParamBodyAngleZ=2
  preferences.mirror=sign<0
  camera(0)
  let pose
  for(let i=0;i<fps;i++)pose=tick()
  for(let i=0;i<fps/3;i++){
    camera(i%2?.04:-.04)
    pose=tick()
    assert(Math.abs(pose.ParamBodyAngleX)<.01)
  }
  for(const side of [sign,-sign]){
    camera(.85*side*sign)
    let eye,head,body
    for(let n=1;n<=fps;n++){
      const last=pose
      pose=tick()
      if(pose.ParamEyeBallX*side>=.05)eye??=dt*n
      if(pose.ParamAngleX*side>=.5)head??=dt*n
      if(pose.ParamBodyAngleX*side>=.15)body??=dt*n
      assert(Math.abs(last.ParamBodyAngleX-pose.ParamBodyAngleX)*fps<=16.001)
      assert.equal(pose.ParamBodyAngleZ,2)
    }
    assert(eye<=head&&head<body&&body<=500,JSON.stringify({fps,side,eye,head,body}))
    assert(pose.ParamBodyAngleX*side>.55&&pose.ParamBodyAngleX*side<1.2)
  }
  const previous=pose.ParamBodyAngleX
  camera(0,'lost')
  assert(Math.abs(tick().ParamBodyAngleX)<Math.abs(previous),'失去目标先回中')
  for(let i=0;i<fps*2;i++)pose=tick()
  assert(Math.abs(pose.ParamBodyAngleX-base.ParamBodyAngleX)<.15)
  camera(.85)
  for(let i=0;i<fps;i++)pose=tick()
  assert(pose.ParamBodyAngleX*sign>.55)
  preferences.head=false
  let next=tick()
  assert(Math.abs(next.ParamBodyAngleX-pose.ParamBodyAngleX)*fps<17,'停止跟随要从真实末帧交接')
  assert(Math.abs(next.ParamAngleX-pose.ParamAngleX)*fps<45)
  for(let i=0;i<fps*2;i++){if(i%fps===0)camera(.85);next=tick()}
  assert(Math.abs(next.ParamBodyAngleX-base.ParamBodyAngleX)<.15)
  assert(next.ParamEyeBallX*sign>.15,'头身停用后眼睛仍可独立注视')
  preferences.head=true
  preferences.headAmount=0
  camera(.85)
  assert.equal(tick().ParamBodyAngleX,base.ParamBodyAngleX)
  preferences.headAmount=1
  ctx.sdkMotionActive=true
  base.ParamBodyAngleX=9
  assert.equal(tick().ParamBodyAngleX,9,'完整素材接管身体')
}
for(const fps of [24,30,60,120])for(const sign of [1,-1]){
  const {frame,act,tick,base,dt,phases}=objectFixture(fps)
  base.ParamAngleZ=5*sign
  base.ParamBodyAngleX=-5*sign
  frame({x:-.85*sign})
  let pose
  for(let i=0;i<fps;i++)pose=tick()
  act('look',{x:.85*sign,y:.45})
  let peak=0,eye,head,body
  for(let i=1;i<=Math.ceil(1.75*fps);i++){
    if(i===Math.floor(.32*fps))frame({sequence:2,x:-.85*sign})
    const last=pose
    pose=tick()
    const elapsed=i*dt
    if(elapsed<810){
      peak=Math.max(peak,-pose.ParamAngleZ*sign)
      assert(Math.abs(pose.ParamAngleZ-last.ParamAngleZ)*fps<=28.001)
    }else {
      if(pose.ParamEyeBallX*sign<-.05)eye??=elapsed-810
      if(pose.ParamAngleX*sign<-.5)head??=elapsed-810
      if(pose.ParamBodyAngleX*sign<-.15)body??=elapsed-810
    }
  }
  assert(peak>2,'侧倾被待机底帧盖过')
  assert(eye<head&&head<335&&head<body&&body<=550,JSON.stringify({fps,sign,eye,head,body}))
  assert.deepEqual(phases(),['started','finished'])
}
{
  const {camera,tick}=fixture(60,.18,'hotaru',false)
  camera(-.8)
  for(let i=0;i<60;i++)assert(!('ParamBodyAngleX' in tick()))
  const turn=new avatar.AttentionPursuit()
  turn.headX=1
  assert.equal(turn.bodyYaw(0,5,NaN),0)
  assert(turn.bodyYaw(-10,5,1000)<=-9.2)
  assert(turn.glanceRoll(0,5,5,1000)<=1.401)
  assert.equal(turn.glanceRoll(0,5,5,-1),0)
}
console.log('眼头身顺序、侧倾、低帧率、待机偏角、停用与缺失参数交接通过')

// 从画面最左看最右的物品，再回到人。高幅度下眼球有速度上限，头部不能先于眼球换边。
const turns=[]
for(const fps of [24,30,60,120])for(const gaze of [.4,.7,1,1.25,1.5])for(const head of [.5,1,1.5]){
  const {frame,act,tick,preferences,dt}=objectFixture(fps)
  preferences.gazeAmount=gaze
  preferences.headAmount=head
  frame({x:-1,y:-.2})
  for(let i=0;i<fps;i++)tick()
  act('look',{x:1,y:.45})
  let eyeGo,headGo,bodyGo,eyeBack,headBack,bodyBack
  for(let n=1;n<=1.74*fps;n++){
    if(n===Math.floor(fps*.45))frame({sequence:2,x:-1,y:-.2})
    const p=tick(),t=n*dt
    if(t<810){
      if(p.ParamEyeBallX>=.05)eyeGo??=Math.round(t)
      if(p.ParamAngleX>=.5)headGo??=Math.round(t)
      if(p.ParamBodyAngleX>=.15)bodyGo??=Math.round(t)
    }else{
      if(p.ParamEyeBallX<=-.05)eyeBack??=Math.round(t-810)
      if(p.ParamAngleX<=-.5)headBack??=Math.round(t-810)
      if(p.ParamBodyAngleX<=-.15)bodyBack??=Math.round(t-810)
    }
  }
  const row=[fps,gaze,head,eyeGo,headGo,bodyGo,eyeBack,headBack,bodyBack]
  assert(eyeGo<headGo&&headGo<bodyGo&&eyeBack<headBack,JSON.stringify(row))
  // 最低双幅度时回看人只转头，身体不必越过 0.15°。
  if(gaze!==.4||head!==.5)assert(headBack<bodyBack,JSON.stringify(row))
  turns.push(row)
}
if(process.argv.includes('--turn-report'))console.log(JSON.stringify(turns))

// 大幅回看时解除眼球限速，速度不能出现一帧急刹再突然加速。
for(const sign of [1,-1]){
  const p=new avatar.AttentionPursuit()
  p.seed(.32*sign,0,.4*sign,0)
  let previous
  for(let i=1;i<=34;i++){
    const x=p.headX
    p.step([-.24*sign,0],1000/60,false,1,0,true)
    const speed=(x-p.headX)*sign*30*60
    if(i>=23)assert(speed>0&&Math.abs(speed-previous)<=2.001,JSON.stringify({i,speed,previous}))
    previous=speed
  }
}
console.log('60 组幅度与帧率组合换边、限速退出通过')

// 两人之间空出一段话音，镜头已释放，身体不可被待机偏角带向下一位。
for(const fps of [24,30,60,120])for(const sign of [1,-1]){
  const {ctx,tick,base,preferences,camera}=fixture(fps,.1)
  preferences.liveListening=true
  ctx.props.presence='listening'
  base.ParamBodyAngleX=5*sign
  ctx.props.listeningSample=()=>({turn:1,at:ctx.performance.now(),level:.21})
  camera(-.8*sign)
  let pose
  for(let i=0;i<fps;i++)pose=tick()
  assert(pose.ParamBodyAngleX*sign<-.45)
  camera(0,'lost')
  for(let i=0;i<1.5*fps;i++){
    pose=tick()
    assert.equal(ctx.attentionSource,'listener')
    assert(pose.ParamBodyAngleX*sign<=0,'倾听回正不能越过中线')
  }
  assert(Math.abs(pose.ParamBodyAngleX)<.05)
  camera(.8*sign)
  let eye,head,body
  for(let i=1;i<=fps;i++){
    pose=tick()
    if(pose.ParamEyeBallX*sign>=.05)eye??=i
    if(pose.ParamAngleX*sign>=.5)head??=i
    if(pose.ParamBodyAngleX*sign>=.15)body??=i
  }
  assert(eye<=head&&head<body,JSON.stringify({fps,sign,eye,head,body}))
  camera(0,'lost')
  for(let i=0;i<fps;i++)pose=tick()
  ctx.props.listeningSample=()=>undefined
  for(let i=0;i<fps*2;i++)pose=tick()
  assert.equal(ctx.attentionSource,'none')
  assert(Math.abs(pose.ParamBodyAngleX-base.ParamBodyAngleX)<.15,'停止倾听后交还待机')
}
console.log('接话间隙解除目标、倾听时躯干回中、接话再转身与断供恢复通过')
