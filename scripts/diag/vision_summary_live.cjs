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
  let activeCapture,remoteStop
  window.yuiro = {getEngineSecret:async()=>'fixture',visionRevoke:async()=>{},visionArmCamera:async()=>true,
    visionObservationBegan:async(value)=>{activeCapture=value;return true},
    visionObservationEnded:async(id)=>{if(activeCapture?.id===id)activeCapture=null},
    onStopVisionObservation:cb=>{remoteStop=cb;return ()=>{remoteStop=null}}}
  window.fetch = async (url, opts) => {
    if(!String(url).includes('/api/vision/'))return realFetch(url,opts)
    let data={}
    if(String(url).includes('/face/status'))data={ready:true,enrolled:true,wave_ready:true}
    if(String(url).includes('/face/start?')){count=0;data={token:'fixture'}}
    if(new URL(url).pathname.endsWith('/frame')){
      count++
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
        data.lines={box:[.23,.29,.48,.45],nose_ratio:.5,nod_gate:.62,face:[[.3,.4],[.6,.4],[.46,.5],[.35,.6],[.55,.6]],
          hand:Array.from({length:21},(_,i)=>[.7+(i%4)*.02,.6-Math.floor(i/4)*.03])}
        if(waveStage==='tracking')data.lines.wave_gate=[.67,.72,.77]
      }
    }
    return Response.json(data)
  }
  const source=document.createElement('canvas')
  source.width=320;source.height=240
  const ctx=source.getContext('2d')
  const timer=setInterval(()=>{ctx.fillStyle=count%2?'#384253':'#454850';ctx.fillRect(0,0,320,240)},100)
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
    return {liveCount:2,trialHit:'1/1',trialFalseAlarm:'0/1',stopPreserved:true,roleIsolation:true,clear:true,cycles:starts.length,waitingMs,trackingMs,
      delayedMs,recoveredMs,previewReadyP95Ms:p95(starts),stopAndRemoveVideoP95Ms:p95(stops)}
  }finally{ui.unmount();clearInterval(timer)}
}
app.whenReady().then(run).then(()=>app.exit(0),error=>{console.error(error);app.exit(1)})
