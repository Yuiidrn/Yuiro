// 从仓库根用 shell/node_modules/.bin/electron 运行。隔离窗口只读 Vite 组件，
// 两角色测试用内存会话、画布视频及固定识别响应，不打开用户摄像头。
const {app, BrowserWindow} = require('electron')
const path = require('node:path')
app.setPath('userData',path.resolve('.env-local/vision-summary-test'))
app.commandLine.appendSwitch('disable-background-timer-throttling')
app.commandLine.appendSwitch('disable-renderer-backgrounding')
const origin = 'http://localhost:5173'
async function run() {
  const win = new BrowserWindow({show:false,webPreferences:{partition:'vision-summary-fixture',offscreen:true,backgroundThrottling:false}})
  win.webContents.setFrameRate(30)
  try {
    await win.loadURL(origin + '/@vite/client')
    const check=process.argv.includes('--freeze') ? require('./vision_freeze_cases.cjs').toString() : ''
    const result = await win.webContents.executeJavaScript('('+exercise.toString()+')('+check+').catch(e=>({error:e.stack}))')
    if(result.error)throw Error(result.error)
    console.log(JSON.stringify(result))
  } finally {win.destroy()}
}
async function exercise(freezeCases) {
  const realFetch = window.fetch.bind(window)
  const panelPath = '/src/dev/components/VisionPanel.vue'
  await new Promise((resolve,reject)=>{
    const sdk=document.createElement('script')
    sdk.src='/lib/live2dcubismcore.min.js';sdk.onload=resolve;sdk.onerror=reject
    document.head.append(sdk)
  })
  const code = await (await realFetch(panelPath)).text()
  const {createApp,h,ref,nextTick} = await import(code.match(/from "([^"]+\/vue\.js[^"]*)"/)[1])
  const {default:Panel} = await import(panelPath)
  const wait = async check => {
    for (let i=0;i<100;i++) {if(check())return;await new Promise(r=>setTimeout(r,100))}
    throw Error('控件未到位 '+String(check)+' '+document.body.innerText.slice(-600))
  }
  let count=0
  let addNod=false
  let waveStage='tracking'
  let frameTimes=[]
  let frameLag=0
  let responseFrame
  let startOptions,gateStart,gateDelete,leaseNo=0
  const leaseOps=[],frameTokens=new Set()
  function leaseGate(){
    let release
    const promise=new Promise(resolve=>{release=resolve})
    return {promise,release,entered:false}
  }
  let activeCapture,remoteStop
  window.yuiro = {getEngineSecret:async()=>'fixture',visionRevoke:async()=>{},visionArmCamera:async()=>true,
    visionObservationBegan:async(value)=>{activeCapture=value;return true},
    visionObservationEnded:async(id)=>{if(activeCapture?.id===id)activeCapture=null},
    onStopVisionObservation:cb=>{remoteStop=cb;return ()=>{remoteStop=null}}}
  window.fetch = async (url, opts) => {
    if(!String(url).includes('/api/vision/'))return realFetch(url,opts)
    let data={}
    if(String(url).includes('/face/status'))data={ready:true,enrolled:true,wave_ready:true,friend_enrolled:true,pair_attention:true,objects_ready:true,object_models:['nano','tiny']}
    const lease=opts?.headers?.['x-vision-lease']
    if(String(url).includes('/face/start?')){
      count=0;data={token:'fixture-'+(++leaseNo)};startOptions=new URL(url).searchParams
      leaseOps.push('start:'+data.token)
      if(gateStart){const g=gateStart;gateStart=undefined;g.entered=true;await g.promise}
    }
    if(new URL(url).pathname.endsWith('/face/lease')&&opts.method==='DELETE'){
      if(gateDelete){const g=gateDelete;gateDelete=undefined;g.entered=true;await g.promise}
      leaseOps.push('delete:'+lease)
    }
    if(new URL(url).pathname.endsWith('/frame')){
      count++
      frameTokens.add(lease)
      frameTimes.push(performance.now())
      if(frameLag)await new Promise(r=>setTimeout(r,frameLag))
      data={state:'verified',present:true,nod_stage:count===3?'confirmed':'ready',
        nod_amplitude:addNod?1.25:.2,wave_stage:waveStage,wave_sweeps:waveStage==='tracking'?2:0,wave_direction:1,
        summary:{frames:count,verified:true,nods:(count>=3?1:0)+(addNod?1:0),waves:0,returns:0}}
      if(responseFrame){
        Object.assign(data,responseFrame)
        delete responseFrame.attention
      }
      if(new URL(url).searchParams.get('lines')==='true'){
        data.lines={box:[.23,.29,.48,.45],nose_ratio:.5,nod_gate:.62,object_center:[.83,.68],face:[[.3,.4],[.6,.4],[.46,.5],[.35,.6],[.55,.6]],
          hand:Array.from({length:21},(_,i)=>[.7+(i%4)*.02,.6-Math.floor(i/4)*.03])}
        if(waveStage==='tracking')data.lines.wave_gate=[.67,.72,.77]
        if(data.state==='pair')data.lines={pair_boxes:[[.1,.3,.22,.4],[.7,.3,.22,.4]],pair_target:data.focus==='friend'?1:0}
      }
    }
    return Response.json(data)
  }
  const source=document.createElement('canvas')
  source.width=320;source.height=240
  const ctx=source.getContext('2d')
  let paused=false
  const timer=setInterval(()=>{if(paused)return;ctx.fillStyle=count%2?'#384253':'#454850';ctx.fillRect(0,0,320,240)},100)
  navigator.mediaDevices.getUserMedia=async()=>source.captureStream(10)
  Object.defineProperty(document,'hidden',{get:()=>false})
  document.body.replaceChildren()
  const root=document.createElement('div');document.body.append(root)
  const role=ref('hotaru')
  const ui=createApp({setup:()=>()=>h(Panel,{role:role.value,revision:1,switching:false})})
  const button=text=>[...root.querySelectorAll('button')].find(b=>b.textContent.trim()===text&&!b.disabled)
  const summary=()=>root.querySelector('.observation-summary')?.innerText??''
  ui.mount(root)
  try{
    if(freezeCases)return await freezeCases({root,role,button,wait,nextTick})
    await wait(()=>button('桌宠回应') && root.querySelector('.observation-options'))
    button('桌宠回应').click();await nextTick()
    if(!root.querySelector('.response-options') || root.querySelector('.observation-options').getClientRects().length)
      throw Error('回应设置与识别设置未分开')
    button('识别与校准').click();await nextTick()
    button('开启摄像头').click()
    await wait(()=>button('开始本人观察'))
    for(const title of ['点头预览','识别挥手']){
      const option=[...root.querySelectorAll('label')].find(e=>e.textContent.includes(title))
      option.querySelector('input').click()
    }
    button('开始本人观察').click()
    await wait(()=>summary().includes('点头 1 次'))
    await wait(()=>root.querySelector('.face-lines .nod-axis'))
    const box=root.querySelector('.face-box'), projection=root.querySelector('.projection-point')
    if(!box || Number(box.getAttribute('width'))!==.48 || !projection || Math.abs(Number(projection.getAttribute('y1'))-.5)>.0001)
      throw Error('人脸框或鼻尖投影未落在引擎坐标')
    const nodGate=root.querySelector('.nod-gate')
    if(!nodGate || Math.abs(Number(nodGate.getAttribute('y1'))-.524)>.0001)
      throw Error('点头门槛与真实眼嘴轴坐标不一致')
    if(root.querySelectorAll('.hand-lines .point').length!==21)throw Error('手部标记不全')
    const marker=root.querySelector('.object-center line')
    if(!marker||Number(marker.getAttribute('x1'))!==.83||Number(marker.getAttribute('y1'))!==.68)
      throw Error('物品标记与引擎坐标不符')
    const gate=root.querySelectorAll('.wave-guide .gate')
    if(gate.length!==1 || Number(gate[0].getAttribute('x1'))!==.67 ||
      Number(root.querySelector('.wave-guide .cursor')?.getAttribute('x1'))!==.72)
      throw Error('挥手反向刻线与判定坐标不符')
    if(root.querySelectorAll('.wave-meter .filled').length!==2 || root.querySelector('.sweep-arrow')?.textContent!=='←')
      throw Error('手腕提示与实际摆动段数或方向不符')
    const workspace=root.querySelector('.vision-workspace')
    for(const [width,expected] of [[900,2],[560,1]]){
      root.style.width=width+'px'
      if(getComputedStyle(workspace).gridTemplateColumns.split(' ').length!==expected || workspace.scrollWidth>width+1)
        throw Error('宽窄面板布局错误 '+width)
    }
    root.style.width=''
    const feed=root.querySelector('.vision-feed video').getBoundingClientRect()
    const overlay=root.querySelector('.recognition-lines').getBoundingClientRect()
    if(!feed.width || ['x','y','width','height'].some(k=>Math.abs(feed[k]-overlay[k])>1))
      throw Error('识别线与画面边界不同步')
    const toggle=root.querySelector('.lines-toggle input')
    toggle.click()
    await wait(()=>!root.querySelector('.recognition-lines,.wave-meter'))
    toggle.click()
    await wait(()=>root.querySelector('.face-lines'))
    button('桌宠回应').click();await nextTick()
    if(!root.querySelector('.vision-feed video')?.srcObject?.active || !root.querySelector('.live-response'))
      throw Error('切换设置后丢失观察或实时反馈')
    button('识别与校准').click();await nextTick()
    root.querySelector('.gesture-trials summary').click()
    await wait(()=>button('测一次点头'))
    button('测一次点头').click()
    await wait(()=>root.querySelector('.gesture-trials [role="status"]')?.textContent.includes('现在点头'))
    addNod=true
    await wait(()=>button('我做了一次，记入结果'))
    if(!root.querySelector('.nod-trace figcaption')?.textContent.includes('125%') ||
       !root.querySelector('.nod-trace path')?.getAttribute('d')?.includes('L'))throw Error('本轮下探幅度没有呈现')
    button('我做了一次，记入结果').click()
    await wait(()=>root.querySelector('.trial-results')?.textContent.includes('动作命中 1 / 1'))
    if(!root.querySelector('.trial-results').textContent.includes('125%') ||
       root.querySelector('.nod-trace'))throw Error('校准留存未正确收起逐帧轨迹')
    button('做无动作对照').click()
    await wait(()=>button('我没有做，记入对照'))
    button('我没有做，记入对照').click()
    await wait(()=>root.querySelector('.trial-results')?.textContent.includes('对照误触 0 / 1'))
    const history=()=>root.querySelector('.response-history')
    for(let i=1;i<=5;i++){
      responseFrame={attention:{event:'return',mode:'shadow',reason:'预览 '+i}}
      await wait(()=>history()?.querySelector('summary').textContent.includes('预览 '+i))
    }
    const voice={intent_id:'fixture-wave',phase:'started',start_ms:39,voice_phase:'preparing'}
    responseFrame={attention:{event:'wave',mode:'live',reason:'允许'},playback:voice}
    await wait(()=>history()?.textContent.includes('Live2D 已起播'))
    responseFrame={playback:{...voice,phase:'finished',voice_phase:'finished',voice_start_ms:811}}
    await wait(()=>history()?.querySelector('summary').textContent.includes('问候语音 · 播放完成'))
    responseFrame={attention:{event:'return',mode:'shadow',reason:'离开未满 30 秒'}}
    await wait(()=>history()?.querySelector('summary').textContent.includes('离开未满 30 秒'))
    responseFrame={playback:voice}
    await new Promise(resolve=>setTimeout(resolve,500))
    const rows=()=>[...history().querySelectorAll('li')].map(li=>li.textContent)
    if(rows().length!==5 || rows()[0].includes('Live2D') || !rows()[1].includes('811 ms')
       || !rows()[4].includes('预览 3'))
      throw Error('观察记录未按事件归并回执')
    responseFrame=undefined
    button('停止并清除').click()
    await wait(()=>summary().includes('最近一次观察')&&summary().includes('点头 2 次'))
    role.value='hiyori';await nextTick()
    if(summary()||root.querySelector('.trial-results,.recognition-lines'))throw Error('旧角色观察残留')
    role.value='hotaru';await wait(()=>summary().includes('点头 2 次'))
    if(rows().length!==5 || !rows()[1].includes('播放完成'))throw Error('切回角色后回执丢失')
    await wait(()=>root.querySelector('.trial-results')?.textContent.includes('动作命中 1 / 1'))
    button('清除本角色校准记录').click()
    button('清除小结').click();await nextTick()
    if(summary())throw Error('小结仍存在')
    const option=title=>[...root.querySelectorAll('.observation-options label')].find(e=>e.textContent.includes(title)).querySelector('input')
    if(option('熟人').checked || option('物品').checked)throw Error('新视觉选项必须手动启用')
    option('熟人').click()
    option('物品').click()
    await nextTick()
    if(option('双人同框').checked)throw Error('同框注视不能默认开启')
    option('双人同框').click()
    const detector=()=>root.querySelector('[aria-label="本地物品模型"]')
    if(detector().value!=='nano')throw Error('默认未保留低延迟模型')
    detector().value='tiny';detector().dispatchEvent(new Event('change'))
    option('跟随移动').click()
    button('开启摄像头').click()
    await wait(()=>button('开始双模板观察'))
    if(detector().value!=='tiny'||option('跟随移动').checked)throw Error('开镜时重置了识别选项')
    responseFrame={state:'pair',focus:'friend'}
    button('开始双模板观察').click()
    const selected=()=>Number(root.querySelector('.pair-lines .selected')?.getAttribute('x'))
    await wait(()=>selected()===.7 && root.textContent.includes('双人同框 · 看向熟人'))
    if(startOptions.get('pair_attention')!=='true'||!option('双人同框').disabled||
       root.querySelectorAll('.pair-lines rect').length!==2)throw Error('同框注视未传入或显示错误')
    responseFrame.focus='self'
    await wait(()=>selected()===.1 && root.textContent.includes('双人同框 · 看向本人'))
    button('停止人脸识别').click()
    await nextTick()
    if(root.querySelector('.pair-lines')||summary().includes('看向本人'))throw Error('同框位置或对象残留')
    option('双人同框').click()
    responseFrame={profile:'friend',object:{stage:'confirmed',label:'cup',elapsed_ms:8},
      attention:{event:'object',mode:'shadow',reason:'允许'}}
    button('开始双模板观察').click()
    await wait(()=>root.querySelector('.live-response')?.textContent.includes('已确认熟人') &&
      root.querySelector('.live-response')?.textContent.includes('杯子') && summary().includes('物品回应'))
    if(startOptions.get('pair_attention')!=='false'||startOptions.get('objects')!=='true'||startOptions.get('familiar')!=='true'||startOptions.get('greet')!=='false'||
       startOptions.get('object_model')!=='tiny'||startOptions.get('follow_objects')!=='false'||!detector().disabled)
      throw Error('识别选项或桌面回应开关错误')
    button('停止人脸识别').click()
    await nextTick()
    option('跟随移动').click()
    button('桌宠回应').click();await nextTick()
    const greet=[...root.querySelectorAll('.response-options label')].find(e=>e.textContent.includes('允许桌面'))
    greet.querySelector('input').click()
    button('识别与校准').click();await nextTick()
    responseFrame={profile:'friend',object:{stage:'searching',label:'cup',elapsed_ms:15,tracking:true,recheck:true}}
    button('开始双模板观察').click()
    await wait(()=>root.querySelector('.live-response')?.textContent.includes('跟随中'))
    if(startOptions.get('follow_objects')!=='true'||startOptions.get('object_model')!=='tiny')
      throw Error('未将物品跟随和模型选择传至引擎')
    // 先卡住 A 的释放，再在 B 的创建响应返回前关掉它并启动 C。
    const base=leaseNo,offset=leaseOps.length
    const closing=gateDelete=leaseGate(),opening=gateStart=leaseGate()
    try{
      button('停止人脸识别').click();await wait(()=>closing.entered)
      button('开始双模板观察').click();await nextTick()
      if(leaseNo!==base)throw Error('旧会话释放前开始了新会话')
      closing.release();await wait(()=>opening.entered)
      button('停止人脸识别').click();await nextTick()
      button('开始双模板观察').click();await nextTick()
      if(leaseNo!==base+1)throw Error('未等到上一次创建结果')
      opening.release()
      await wait(()=>frameTokens.has('fixture-'+(base+2))&&root.querySelector('.live-response')?.textContent.includes('跟随中'))
      const expected=['delete:fixture-'+base,'start:fixture-'+(base+1),'delete:fixture-'+(base+1),'start:fixture-'+(base+2)]
      if(leaseOps.slice(offset).join()!==expected.join()||frameTokens.has('fixture-'+(base+1)))
        throw Error('快速切换时旧会话残留或发出图片 '+leaseOps.slice(offset))
    }finally{closing.release();opening.release()}
    responseFrame=undefined
    button('停止并清除').click()
    await nextTick()
    if(option('熟人').checked||option('物品').checked||root.querySelector('.live-response')||
        /friend|cup|杯子/.test(localStorage.getItem('yuiro-vision-last-observation-v1')))
      throw Error('停止后仍保留实时对象或选项')
    button('清除小结').click()
    waveStage='searching'
    button('开启摄像头').click()
    await wait(()=>button('开始本人观察'))
    const wave=[...root.querySelectorAll('label')].find(e=>e.textContent.includes('识别挥手'))
    wave.querySelector('input').click()
    button('开始本人观察').click()
    await wait(()=>root.textContent.includes('采样上限 4 FPS'))
    async function medianGap(){
      frameTimes=[]
      await wait(()=>frameTimes.length>=7)
      const gaps=frameTimes.slice(1).map((at,i)=>at-frameTimes[i]).sort((a,b)=>a-b)
      return Math.round(gaps[Math.floor(gaps.length/2)])
    }
    const waitingMs=await medianGap()
    waveStage='tracking'
    await wait(()=>root.textContent.includes('本人观察采样上限 8 FPS'))
    const trackingMs=await medianGap()
    if(waitingMs<210||trackingMs>=waitingMs-50)throw Error('手势采样未按状态切换 '+[waitingMs,trackingMs])
    frameLag=175
    await wait(()=>root.textContent.includes('连续慢帧'))
    const delayedMs=await medianGap()
    if(delayedMs<210)throw Error('连续慢帧仍在紧接着采集 '+delayedMs)
    frameLag=0
    await wait(()=>!root.textContent.includes('连续慢帧'))
    const recoveredMs=await medianGap()
    if(recoveredMs>=delayedMs-40)throw Error('响应恢复后采样仍在降频')
    button('停止人脸识别').click()
    paused=true
    await new Promise(resolve=>setTimeout(resolve,200))
    button('开始本人观察').click()
    await wait(()=>button('开始本人观察')&&root.innerText.includes('摄像头没有送来新画面'))
    if(count!==1)throw Error('定格预览被当成多次人脸样本')
    paused=false
    button('停止并清除').click()
    await nextTick()
    const starts=[],stops=[]
    for(let i=0;i<30;i++){
      const started=performance.now()
      button('开启摄像头').click()
      await wait(()=>button('开始本人观察'))
      starts.push(performance.now()-started)
      const track=root.querySelector('video').srcObject.getVideoTracks()[0]
      const stopping=performance.now()
      if(activeCapture?.kind!=='camera')throw Error('摄像头状态未发布')
      remoteStop('expired')
      if(track.readyState!=='live')throw Error('旧停止请求关闭了当前采集')
      if(i%2)remoteStop(activeCapture.id)
      else button('停止并清除').click()
      await nextTick()
      if(track.readyState!=='ended'||root.querySelector('video')||activeCapture)throw Error('采集未释放')
      stops.push(performance.now()-stopping)
    }
    const p95=values=>Math.round(values.sort((a,b)=>a-b)[Math.ceil(.95*values.length)-1]*10)/10
    return {liveCount:2,trialHit:'1/1',trialFalseAlarm:'0/1',stopPreserved:true,roleIsolation:true,scene:true,clear:true,cycles:starts.length,waitingMs,trackingMs,
      delayedMs,recoveredMs,frozenFacePosts:count,previewReadyP95Ms:p95(starts),stopAndRemoveVideoP95Ms:p95(stops)}
  }finally{ui.unmount();clearInterval(timer)}
}
app.whenReady().then(run).then(()=>app.exit(0),error=>{console.error(error);app.exit(1)})
