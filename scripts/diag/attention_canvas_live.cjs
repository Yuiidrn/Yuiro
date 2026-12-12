// shell/node_modules/.bin/electron scripts/diag/attention_canvas_live.cjs
// 独立 Electron 窗口和临时浏览器数据。默认使用合成坐标，--focus 在独立进程里用
// 公开样图驱动视觉路由。不访问运行中的引擎、相机或麦克风，不计设备延迟。
const { app, BrowserWindow } = require('electron')
const fs = require('node:fs')
const path = require('node:path')
const os = require('node:os')
const assert = require('node:assert/strict')
const { pathToFileURL } = require('node:url')
const shell = path.resolve(__dirname, '../../shell')
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'yuiro-gaze-'))
app.setPath('userData', scratch)
app.setPath('sessionData', scratch)
app.dock?.hide()
const lips=process.argv.includes('--lips')
const listen=lips||process.argv.includes('--listen')||process.argv.includes('--speaker-tail')
if(listen){
  app.commandLine.appendSwitch('mute-audio')
  app.commandLine.appendSwitch('autoplay-policy','no-user-gesture-required')
}

async function probe(role, modelPath, strength, manifest, reactions, budget, focus, listen) {
  localStorage.setItem('yuiro-active-character', role)
  let cursor
  window.yuiro = {
    on(){},startOverlayTracking(){},fitWindowToModel(){},onWindowBounds(){},
    onCursorPoint(callback){cursor=callback},
    inspectPetModel:async()=>manifest,
  }
  const { createApp, nextTick, h, reactive, watchEffect } = await import('vue')
  const { default: Canvas } = await import('/src/components/Live2DCanvas.vue')
  let ready,failed
  const loaded = new Promise((resolve,reject)=>{ready=resolve;failed=(_,message)=>reject(Error(message))})
  const receipts=[]
  const options={modelPath,mouthOpen:0,presence:'idle',onReady:ready,onFailed:failed,
    onReceipt:frame=>receipts.push(frame)}
  const user=reactive({presence:'idle',listeningSample:()=>undefined})
  let api
  const vue=listen?createApp({render:()=>h(Canvas,{...options,...user,ref:child=>api=child})}):createApp(Canvas,options)
  const instance=vue.mount('#app')
  if(!listen)api=instance
  await loaded
  const rect=api.getModelRect()
  const move=fraction=>cursor({u:(rect.left+rect.width*fraction)/innerWidth,v:(rect.top+rect.height*.2)/innerHeight})
  const frame=()=>new Promise(resolve=>requestAnimationFrame(resolve))
  const until=async test=>{
    const start=performance.now()
    do {
      await frame()
      if(test())return Math.round(performance.now()-start)
    }while(performance.now()-start<5000)
    throw Error(JSON.stringify({role,waiting:String(test),gaze:api.getGazeState(),attention:api.getEmbodimentState().attention}))
  }
  const gaze=()=>api.getGazeState()
  const releaseCanvas=async instance=>{
    // 隐藏窗口连续挂载两张 WebGL 画布，先让合成器移除旧图层，再销毁纹理。
    const canvas=document.querySelector('.live2d-canvas')
    if(canvas){
      canvas.style.visibility='hidden'
      await frame()
      await frame()
    }
    instance.unmount()
  }
  if(focus){
    move(-2)
    window.focusTest={role,api,user,receipts,createApp,nextTick,watchEffect,finish:()=>releaseCanvas(vue)}
    return
  }
  if(budget){
    // 只记实际 RAF 和模型更新，不逐帧读回画布。Worker 单独取样，不接入绘制。
    const measure=async moving=>{
      const gaps=[]
      let tick,previous,minimum=Infinity,maximum=-Infinity
      const next=now=>{
        if(moving)move(.5+.47*Math.sin(now/340))
        if(previous!==undefined)gaps.push(now-previous)
        previous=now
        const x=gaze().eyeX
        minimum=Math.min(x,minimum);maximum=Math.max(x,maximum)
        tick=requestAnimationFrame(next)
      }
      tick=requestAnimationFrame(next)
      try{
        await new Promise(resolve=>setTimeout(resolve,900))
        gaps.length=0
        const result=await api.measureFrameBudget(3000)
        gaps.sort((a,b)=>a-b)
        const percentile=p=>gaps[Math.ceil(gaps.length*p)-1]
        if(!gaps.length||result.aborted||!result.phases['core-evaluation']?.samples||
           (moving&&!(maximum>0&&minimum<0)))throw Error('帧采样无效')
        return {...result,raf:{count:gaps.length,p50:percentile(.5),p95:percentile(.95)}}
      }finally{cancelAnimationFrame(tick)}
    }
    const idle=await measure(false)
    const pursuit=await measure(true)
    // 两边各预热 60 帧，留 120 帧比较稳定状态，另看启动及最初几帧的开销。
    const worker=await api.probeCoreWorker(180)
    // 性能采样结束后，直接在同一绘制帧与原软件读回路径比较。阈值和容差沿用默认值。
    const {alphaHit}=await import('/src/utils/alphaHit.ts')
    const source=document.querySelector('.live2d-canvas')
    const mirror=document.createElement('canvas')
    const ctx=mirror.getContext('2d',{willReadFrequently:true})
    const masks={samples:0,pixels:0,opaque:0,thresholdDiff:0,hitDiff:0,interiorDiff:0}
    const compare=()=>{
      const mask=api.getContour()
      const {width:w,height:h}=mask
      mirror.width=w;mirror.height=h
      ctx.drawImage(source,0,0,w,h)
      const rgba=ctx.getImageData(0,0,w,h).data
      const cpu={...mask,alpha:mask.alpha.map((_,i)=>rgba[i*4+3])}
      const different=new Set()
      for(let i=0;i<mask.alpha.length;i++){
        masks.pixels++
        if(cpu.alpha[i]>=24)masks.opaque++
        if((mask.alpha[i]>=24)===(cpu.alpha[i]>=24))continue
        masks.thresholdDiff++
        const x=mask.left+(i%w+.5)*mask.cssWidth/w,y=mask.top+(Math.floor(i/w)+.5)*mask.cssHeight/h
        if(!alphaHit(cpu,x,y,24,2)||!alphaHit(mask,x,y,24,2))masks.interiorDiff++
        for(let j=-1;j<=1;j++)for(let k=-1;k<=1;k++)different.add(i+j*w+k)
      }
      for(const i of different){
        if(i<0||i>=mask.alpha.length)continue
        const x=mask.left+(i%w+.5)*mask.cssWidth/w,y=mask.top+(Math.floor(i/w)+.5)*mask.cssHeight/h
        if(alphaHit(cpu,x,y,24,2)!==alphaHit(mask,x,y,24,2))masks.hitDiff++
      }
      masks.samples++
      move(masks.samples%2)
    }
    window.addEventListener('yuiro-contour-updated',compare)
    try{await until(()=>masks.samples>=10)}
    finally{window.removeEventListener('yuiro-contour-updated',compare)}
    const {frames,mismatches}=api.getPhysicsPoseState()
    await releaseCanvas(vue)
    return {role,frames,mismatches,idle,pursuit,worker,masks}
  }
  if(reactions){
    if(!api.getCompanionState().ready)throw Error('清单没有加载')
    const output=[]
    const returns=[]
    let previews=0
    for(const [subject,intent] of Object.entries(reactions.intents)){
      const start=performance.now()
      api.applyAvatarIntent(intent)
      const receipt=()=>receipts.find(r=>r.intent_id===intent.intent_id)
      await until(()=>receipt())
      const {motion,expression}=api.getAvatarState()
      if(receipt().phase!=='started'||(!motion&&!expression))throw Error(subject+JSON.stringify(receipt()))
      output.push({subject,motion,expression,ms:Math.round(performance.now()-start)})
      await frame()
      api.cancelPerformance()
      await until(()=>receipts.some(r=>r.intent_id===intent.intent_id&&r.phase==='cancelled'))
    }
    if(reactions.measureReturns){
      move(-2)
      let sequence=0
      const face=()=>{
        const now=Date.now()
        if(!api.receiveCameraAttention({type:'vision:attention',observation_id:'replay',
          character_id:role,character_revision:1,state:'sample',sequence:++sequence,
          sent_ms:now,valid_until_ms:now+1500,x:-.6,y:0,confidence:.95},role,1))throw Error('测试帧过期')
      }
      // 上一个全身动作可能还在回正。先让两张画布都在水平人脸处稳定，再量绝对俯仰角。
      face()
      const keepFace=setInterval(face,400)
      try{
        await until(()=>api.getEmbodimentState().attention==='camera'&&gaze().eyeX>.1&&
          Math.abs(api.getPhysicsPoseState().inputs.ParamAngleY)<.1)
      }finally{clearInterval(keepFace)}
      for(const [subject,intent] of Object.entries(reactions.intents)){
        if(subject==='self'||subject==='friend')continue
        face()
        const id='return-'+subject
        const start=performance.now()
        api.applyAvatarIntent({...intent,intent_id:id,object_focus:{observation_id:'replay',sequence,x:.75,y:0}})
        const phases=()=>receipts.filter(r=>r.intent_id===id).map(r=>r.phase)
        await until(()=>api.getEmbodimentState().attention==='object')
        const {expression}=api.getAvatarState()
        if(expression!==output.find(o=>o.subject===subject).expression)throw Error('带注视时表情不一致 '+subject)
        await until(()=>api.getEmbodimentState().attention==='camera')
        const held=performance.now()-start
        face()
        const pitch=()=>api.getPhysicsPoseState().inputs.ParamAngleY
        const before=pitch()
        await until(()=>performance.now()-start>held+450)
        const peak=pitch(),eye=gaze().eyeX
        await until(()=>performance.now()-start>held+750)
        const end=pitch()
        await until(()=>phases().length===2)
        if(phases().join()!=='started,finished'||eye<.04)throw Error(subject+' 回看未完成 '+phases())
        returns.push({subject,held:Math.round(held),before,peak,end,eye,expression})
      }
    }
    const {frames,mismatches}=api.getPhysicsPoseState()
    await releaseCanvas(vue)
    // 用同一份引擎表演清单点遍闭镜试演。禁止连接运行中的 Engine 和申请采集权限。
    const {default:Panel}=await import('/src/dev/components/VisionPanel.vue')
    const originalFetch=window.fetch.bind(window)
    window.yuiro.getEngineSecret=async()=>'fixture'
    window.yuiro.visionRevoke=async()=>{}
    const requests=[]
    window.fetch=(url,opts)=>{
      const path=new URL(url.url??url,location.href).pathname
      if(path==='/api/vision/face/status')return Promise.resolve(Response.json({
        character_id:role,revision:1,ready:false,reactions:reactions.reactions,friend_objects:reactions.friend_objects,
      }))
      if(path==='/api/avatar/performances'){
        requests.push(path)
        return Promise.resolve(Response.json({status:'ok',performances:reactions.performances}))
      }
      if(path.startsWith('/api/'))throw Error(path)
      return originalFetch(url,opts)
    }
    const panel=createApp(Panel,{role,revision:1,switching:false,modelPath})
    panel.mount('#app')
    const buttons=()=>[...document.querySelectorAll('button')]
    const select=()=>document.querySelector('[aria-label="模拟入镜对象"]')
    try{
      buttons().find(b=>b.textContent.trim()==='试演角色招呼').click()
      await until(()=>select()?.options.length===7)
      const profile=who=>buttons().find(b=>b.textContent.trim()===who&&b.closest('.demo-profile'))
      const check=async card=>{
        await until(()=>document.querySelector('.demo-caption')?.textContent.includes(card.text)
          &&document.body.textContent.includes('已开始试演'))
        previews++
      }
      for(const [subject,card] of Object.entries(reactions.reactions)){
        if(subject!=='self'){select().value=subject;select().dispatchEvent(new Event('change'))}
        await check(card)
        const friend=reactions.friend_objects[subject]
        if(document.querySelectorAll('.object-side').length!==(friend?2:0))throw Error('试演方向选择异常')
        if(!friend){if(profile('熟人'))throw Error('人物招呼不应再选身份');continue}
        profile('熟人').click()
        await check(friend)
        if(profile('熟人').getAttribute('aria-pressed')!=='true')throw Error(subject)
        profile('本人').click()
        await check(card)
      }
      for(const side of ['left','right']){
        const choice=document.querySelector('.object-side.'+side)
        choice.click()
        previews++
        await until(()=>choice.getAttribute('aria-pressed')==='true'&&document.body.textContent.includes('已开始试演'))
      }
      const dot=document.querySelector('.moving-target')
      document.querySelector('.moving-preview').click()
      previews++
      await until(()=>!dot.hidden&&parseFloat(dot.style.left)>78)
      await until(()=>!dot.hidden&&parseFloat(dot.style.top)<39)
      await until(()=>!dot.hidden&&parseFloat(dot.style.left)<22)
      await until(()=>dot.hidden)
    }finally{await releaseCanvas(panel);window.fetch=originalFetch}
    await frame()
    await frame()
    return {role,frames,mismatches,output,previews,requests:requests.length,returns}
  }
  // ready 可能早于首个 ticker。先给鼠标一个不同的起点，确保中心点是移动事件。
  move(.35)
  await frame()
  await frame()
  move(.5)
  await until(()=>gaze().owns&&Math.abs(gaze().eyeX)<.01)
  move(1)
  const halfMs=await until(()=>gaze().eyeX>=strength*.5)
  await until(()=>gaze().eyeX>=strength*.9)
  const right=gaze().eyeX
  const rightFrame=document.querySelector('canvas').toDataURL()
  move(0)
  await until(()=>gaze().eyeX<=-strength*.9)
  const left=gaze().eyeX
  const changed=rightFrame!==document.querySelector('canvas').toDataURL()
  move(-2)
  const now=Date.now()
  const sample={type:'vision:attention',character_id:role,character_revision:1,observation_id:'test',
    state:'sample',x:-1,y:.1,confidence:1,sent_ms:now,valid_until_ms:now+1800,sequence:1}
  if(!api.receiveCameraAttention(sample,role,1))throw Error('镜头坐标未接收')
  await until(()=>api.getEmbodimentState().attention==='camera'&&gaze().eyeX>.18)
  const cameraEye=gaze().eyeX
  api.receiveCameraAttention({...sample,state:'end',sequence:2},role,1)
  // 释放后待机微游离会重新取目标。确认眼球收敛到当前待机位置，不能要求它永远朝正中。
  const idleError=()=>Math.abs(gaze().eyeX-api.getCompanionState().glance.x)
  await until(()=>api.getEmbodimentState().attention==='none'&&idleError()<.03)
  if(!api.reactToUser('有你真好，谢谢你陪我'))throw Error('未进入聆听反应')
  await until(()=>api.getEmbodimentState().attention==='intent'&&gaze().eyeX<-.07)
  const listeningEye=gaze().eyeX
  if(!api.playReplyFeedback('thinking',false))throw Error('未进入回复反应')
  await until(()=>gaze().eyeX>.06)
  const replyEye=gaze().eyeX
  api.finishReplyFeedback(true)
  await until(()=>api.getEmbodimentState().attention==='none'&&idleError()<.01)
  const {frames,mismatches}=api.getPhysicsPoseState()
  const visible=api.getContour()?.alpha.some(n=>n>50)
  await releaseCanvas(vue)
  return {role,halfMs,right,left,cameraEye,listeningEye,replyEye,changed,visible,frames,mismatches}
}

async function run(){
  const load=file=>import(pathToFileURL(path.join(shell,'node_modules',file)).href)
  const { createServer }=await load('vite/dist/node/index.js')
  const { default:vue }=await load('@vitejs/plugin-vue/dist/index.mjs')
  const server=await createServer({
    root:path.join(shell,'src/renderer'),configFile:false,cacheDir:path.join(scratch,'cache'),
    server:{host:'127.0.0.1',port:0,hmr:false},logLevel:'warn',
    resolve:{alias:{'@shared':path.join(shell,'src/shared')}},
    optimizeDeps:{entries:['src/components/Live2DCanvas.vue']},
    plugins:[vue(),{name:'attention-test',enforce:'pre',
      transform(code,id,options) {
        if(listen&&id.endsWith('useVoiceInput.ts?legacy')){
          const old=require('node:child_process').execFileSync('git',
            ['show','1cb2980:shell/src/renderer/src/composables/useVoiceInput.ts'],{encoding:'utf8'})
          return old
        }
        // 诊断进程的 appPath 指向脚本目录，清单仍读取正式的本机模型文件。
        if(options?.ssr&&id.endsWith('/live2dPaths.ts'))
          return code.replace("import { app } from 'electron'",
            'const __dirname='+JSON.stringify(shell)+',app={getAppPath:()=>__dirname}')
      },
      configureServer(server){
      server.middlewares.use('/attention.html',async (_req,res,next)=>{
        res.setHeader('Content-Type','text/html')
        try{
          const html='<!doctype html><script src="/lib/live2dcubismcore.min.js"></script><div id="app" style="width:500px;height:700px"></div>'
          res.end(await server.transformIndexHtml('/attention.html',html+'<script type="module">window.probe='+probe.toString()+'</script>'))
        }catch(error){next(error)}
      })
    }}],
  })
  try{
    await server.listen()
    // 可选：用 vision_scene_replay.py --intents 的真实引擎输出和模型文件清单做响应检查。
    const input=process.argv.indexOf('--intents')
    const budget=process.argv.includes('--budget')
    const focus=listen||['--focus','--moving','--fresh','--pair','--turn'].some(flag=>process.argv.includes(flag))
    if(Number(budget)+Number(focus)+Number(input>=0)>1)throw Error('请分开运行帧采样、注视与试演')
    const reactions=input<0?null:JSON.parse(fs.readFileSync(process.argv[input+1],'utf8'))
    if(reactions)reactions.measureReturns=process.argv.includes('--returns')
    const inspector=(reactions||focus)?await server.ssrLoadModule('/@fs/'+path.join(shell,'src/main/live2dManifest.ts')):null
    for(const [role,model,strength] of [['hotaru','Hotaru Shiomi/016_live_01/016_live_01',.1],['hiyori','hiyori/Hiyori',.18]]){
      const window=new BrowserWindow({show:false,width:540,height:760,webPreferences:{backgroundThrottling:false,partition:'probe-'+role}})
      try{
        window.webContents.on('console-message',(_,level,message)=>{if(level>=3||(listen&&/listen-probe|采音|[Ww]orklet/.test(message)))console.error(message)})
        await window.loadURL('http://127.0.0.1:'+server.httpServer.address().port+'/attention.html')
        const modelPath='/live2d/'+model+'.model3.json'
        const manifest=inspector?.inspectModel(path.join(shell,'src/renderer/public',modelPath))
        const args=JSON.stringify([role,modelPath,strength,manifest,reactions,budget,focus,listen])
        const row=await window.webContents.executeJavaScript('window.probe(...'+args+')')
        if(lips){
          console.log(JSON.stringify(await require('./speech_canvas.cjs')(window,role)))
          continue
        }
        if(process.argv.includes('--speaker-tail')){
          console.log(JSON.stringify(await require('./speaker_tail_canvas.cjs')(window)))
          continue
        }
        if(listen){
          const result=await require(process.argv.includes('--speaker')?'./speaker_canvas.cjs':'./listening_canvas.cjs')(window,role,scratch)
          console.log(JSON.stringify(result))
          continue
        }
        if(process.argv.includes('--turn')){
          console.log(JSON.stringify(await require('./vision_turn_cases.cjs')(window)))
          continue
        }
        if(focus){
          const {FaceSampling}=await server.ssrLoadModule('/src/dev/faceSampling.ts')
          const result=await require('./vision_focus_cases.cjs')(window,role,FaceSampling)
          console.log(JSON.stringify(result))
          continue
        }
        console.log((budget||reactions)?JSON.stringify(row,(_,v)=>typeof v==='number'?Math.round(v*1000)/1000:v):row)
        assert(row.frames>5&&row.mismatches===0)
        if(budget){
          assert.equal(row.worker.rows.length,180)
          assert(row.worker.rows.every(r=>r.values>0&&r.maximum===0))
          assert(row.masks.opaque>0&&row.masks.opaque<row.masks.pixels)
        }else if(reactions){
          assert.equal(row.output.length,12)
          assert.equal(row.previews,20)
          assert.equal(row.requests,1)
          const expressionFor=who=>row.output.find(item=>item.subject===who).expression
          assert.notEqual(expressionFor('self'),expressionFor('friend'))
          for(const key of Object.keys(reactions.friend_objects)){
            assert.notEqual(expressionFor(key),expressionFor('friend/'+key),role+' '+key)
          }
          if(reactions.measureReturns){
            assert.equal(row.returns.length,10)
            for(const point of row.returns){
              const action=reactions.intents[point.subject].performance
              const sign=['surprise','question'].includes(action)?1:-1
              assert(point.peak*sign>.5&&Math.abs(point.end)<.35,JSON.stringify(point))
            }
          }
        }else assert(row.visible&&row.changed)
      }finally{window.destroy()}
    }
  }finally{await server.close()}
}
app.on('window-all-closed',()=>{})
const watchdog=setTimeout(()=>{console.error('演出检查超时');app.exit(1)},process.argv.includes('--hand-lift')?180000:listen?150000:90000)
app.whenReady().then(run).then(()=>app.exit(0),error=>{console.error(error);app.exit(1)})
app.on('quit',()=>{
  clearTimeout(watchdog)
  fs.rmSync(scratch,{recursive:true,force:true,maxRetries:3})
})
