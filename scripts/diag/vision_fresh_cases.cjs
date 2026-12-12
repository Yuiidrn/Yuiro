// --fresh 使用公开样图作为视频源，让真实 Vue 面板取帧、缩放和编码。
// 只在临时隔离窗口内替换摄像头与 HTTP 传输。所有 JPEG 经本地管道进入生产观察路由。
const assert=require('node:assert/strict')

async function install(pair=false,speech=null){
  const {role}=window.focusTest
  const {createApp,nextTick}=window.focusTest
  const {default:Panel}=await import('/src/dev/components/VisionPanel.vue')
  Object.assign(window.yuiro,{
    getEngineSecret:async()=>'fixture',visionRevoke:async()=>{},visionArmCamera:async()=>true,
    visionObservationBegan:async()=>true,visionObservationEnded:async()=>{},
    onStopVisionObservation:()=>()=>{}
  })
  const root=document.createElement('div')
  document.body.appendChild(root)
  Object.defineProperty(document,'hidden',{get:()=>false})
  const source=document.createElement('canvas'),ctx=source.getContext('2d')
  source.width=speech?320:416;source.height=speech?240:312
  const stream=source.captureStream(0),track=stream.getVideoTracks()[0]
  if(speech){
    const settings=track.getSettings.bind(track)
    track.getSettings=()=>({...settings(),frameRate:speech.fps})
  }
  navigator.mediaDevices.getUserMedia=async()=>stream
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
  const wait=async check=>{
    for(let i=0;i<160;i++){if(check())return;await sleep(20)}
    throw Error('面板状态异常 '+String(check)+' '+root.innerText.slice(-300))
  }
  const button=text=>[...root.querySelectorAll('button')].find(b=>b.textContent.trim()===text&&!b.disabled)
  const option=text=>[...root.querySelectorAll('label')].find(e=>e.textContent.includes(text)).querySelector('input')
  let photo,seq=0,freeze=false,timer,queued,resolvePacket,resolveFrame,held=false,posts=0,interrupt
  function draw(){
    if(!photo||freeze)return
    ctx.drawImage(photo,0,0,source.width,source.height)
    // 边缘标记便于区分同一静态样图的连续视频帧。
    if(speech){
      for(let bit=0;bit<9;bit++){
        ctx.fillStyle=(seq>>bit)&1?'white':'black'
        ctx.fillRect(bit*16,0,16,16)
      }
    }else{
      const gray=20+(++seq%8)*30
      ctx.fillStyle='rgb('+gray+','+gray+','+gray+')'
      ctx.fillRect(392,0,24,24)
    }
    track.requestFrame()
  }
  const fetchAsset=window.fetch.bind(window)
  window.fetch=async(url,opts)=>{
    if(!String(url).includes('/api/vision/'))return fetchAsset(url,opts)
    const path=new URL(url).pathname
    if(path.endsWith('/status'))return Response.json({
      ready:true,enrolled:true,friend_enrolled:true,wave_ready:true,lift_objects:true,pair_attention:true,pair_objects:true,speaker_ready:true,objects_ready:true,object_models:['nano','tiny']
    })
    if(path.endsWith('/start')){
      const query=new URL(url).searchParams
      const lift=[...root.querySelectorAll('label')].find(e=>e.textContent.includes('单人举起'))?.querySelector('input')
      if(query.get('lift_objects')!==String(!!lift?.checked))throw Error('举物授权不符')
      if(lift?.checked&&query.get('wave')!=='false')throw Error('举物不能代开挥手')
      if(pair&&query.get('speaker_attention')!==String(option('开麦时跟随').checked))throw Error('说话动作授权不一致')
      if(pair){
        const enabled=option('识别物品').checked
        if(query.get('objects')!==String(enabled)||query.get('pair_objects')!==String(enabled&&option('同框时看').checked))
          throw Error('同框物品授权不一致')
      }
      for(const key of [pair?'pair_attention':'objects','follow','greet','familiar'])if(query.get(key)!=='true')throw Error(key)
      return Response.json({token:'fixture'})
    }
    if(path.endsWith('/frame')){
      if(root.innerText.includes('摄像头没有送来新画面'))throw Error('重试后仍有上次停帧错误')
      posts++
      if(interrupt&&posts===2){
        // 再发一张给第二次物品检测，然后停住。避免源视频已经排好下一张本人照。
        freeze=true
        setTimeout(()=>{freeze=false;draw();freeze=true},65)
      }
      if(held)return new Promise((_,reject)=>opts.signal.addEventListener('abort',()=>reject(opts.signal.reason)))
      const raw=new Uint8Array(await opts.body.arrayBuffer())
      if(speech)return speech.post(btoa(Array.from(raw,b=>String.fromCharCode(b)).join('')))
      const packet={jpeg:btoa(Array.from(raw,b=>String.fromCharCode(b)).join('')),ms:Math.round(performance.now()-start),seq}
      return new Promise(resolve=>{
        resolveFrame=resolve
        if(resolvePacket){resolvePacket(packet);resolvePacket=null}
        else queued=packet
      })
    }
    return Response.json({})
  }
  const ui=createApp(Panel,{role,revision:1,switching:false})
  ui.mount(root)
  const images={}
  let video,start
  return window.cameraTest={
    async speak(){
      clearInterval(timer)
      await wait(()=>button('开始双模板观察'))
      button('开始双模板观察').click()
    },
    show(frame,index){
      photo=frame
      seq=index
      draw()
    },
    async load(profile,data){
      const image=new Image()
      image.src='data:image/jpeg;base64,'+data
      await image.decode()
      images[profile]=image
    },
    async open(){
      photo=images.self
      timer=setInterval(draw,1000/15)
      button('开启摄像头').click()
      await wait(()=>button('开始本人观察'))
      video=root.querySelector('video')
      if(typeof video.requestVideoFrameCallback!=='function')throw Error('无视频帧回调')
      button('桌宠回应').click();await nextTick()
      for(const key of (pair?['熟人','允许桌面']:['熟人','识别物品','允许桌面']))if(!option(key).checked)option(key).click()
      await nextTick()
      button('识别与校准').click();await nextTick()
      if(pair){
        option('双人同框').click()
        await nextTick()
        if(option('开麦时跟随').checked)throw Error('说话动作不能默认开启')
        option('开麦时跟随').click()
        option('双人同框').click()
        await nextTick()
        option('双人同框').click()
        await nextTick()
        if(option('开麦时跟随').checked)throw Error('关闭同框后不能恢复说话动作授权')
      }else{
        if(option('单人举起').checked)throw Error('举物不应默认开启')
        option('单人举起').click()
        option('跟随移动').click()
        await nextTick()
        option('跟随移动').click()
        await nextTick()
        if(option('单人举起').checked)throw Error('恢复跟随时不应恢复举物授权')
        option('跟随移动').click()
      }
    },
    async enableLift(){
      option('跟随移动').click()
      await nextTick()
      option('单人举起').click()
      await nextTick()
      if(!option('单人举起').checked)throw Error('举物开关未开启')
    },
    async shared(enabled){
      if(enabled){
        option('识别物品').click()
        await nextTick()
        if(option('同框时看').checked)throw Error('同框物品不能默认开启')
        option('同框时看').click()
      }else{
        if(!option('同框时看').checked)throw Error('未开启同框观察')
        option('识别物品').click()
        await nextTick()
        option('识别物品').click()
        await nextTick()
        if(option('同框时看').checked)throw Error('不能自动恢复同框观察')
        option('识别物品').click()
      }
      await nextTick()
    },
    async allowSpeaker(){
      option('开麦时跟随').click()
      await nextTick()
      if(!option('开麦时跟随').checked)throw Error('未开启实验')
    },
    async checkSpeaker(){
      await wait(()=>root.innerText.includes('等待清晰的说话动作'))
      const details=[...root.querySelectorAll('summary')].find(el=>el.textContent==='当前帧详情')
      if(!details.parentElement.open)details.click()
      await wait(()=>root.innerText.includes('约 11 FPS'))
      if(!option('开麦时跟随').disabled)throw Error('观察中不能更换选项')
      button('停止并清除').click()
      await nextTick()
      if([...root.querySelectorAll('label')].some(e=>e.textContent.includes('开麦时跟随')&&e.querySelector('input').checked))throw Error('关镜头后仍在观察')
    },
    async begin(profile,baseline,mode,fps){
      clearInterval(timer)
      timer=setInterval(draw,1000/fps)
      interrupt=mode==='swap'||mode==='freezeAfterDetection'
      const frozen=mode==='frozen'
      photo=images[profile]
      freeze=false
      draw()
      await sleep(170)
      // 无帧回调的兼容分支完整保留上一轮的 125 ms 节拍。
      if(baseline)video.requestVideoFrameCallback=undefined
      else delete video.requestVideoFrameCallback
      freeze=frozen
      if(frozen)await sleep(120)
      posts=0;held=false;queued=null
      await wait(()=>button('开始双模板观察'))
      start=performance.now()
      window.beginCase()
      button('开始双模板观察').click()
    },
    swap(name='friend'){
      photo=images[name]
      freeze=false
      draw()
      return Math.round(performance.now()-start)
    },
    packet(){
      if(queued){const p=queued;queued=null;return p}
      return new Promise(resolve=>{resolvePacket=resolve})
    },
    reply(data,events,last){
      held=last
      resolveFrame(Response.json(data))
      return window.deliver(events)
    },
    async finish(frozen){
      if(frozen)await wait(()=>button('开始双模板观察')&&root.innerText.includes('摄像头没有送来新画面'))
      else {await sleep(210);button('停止人脸识别').click()}
      const points=window.endCase()
      return {points,posts}
    },
    close(){clearInterval(timer);ui.unmount();track.stop()}
  },true
}

module.exports=async function run({role,execute,request}){
  const label=role==='hotaru'?'cup':'cat'
  const call=(method,...args)=>execute('window.cameraTest.'+method+'(...'+JSON.stringify(args)+')')
  await execute('('+install.toString()+')()')
  const cases=[]
  try{
    for(const profile of ['self','friend']){
      const {data}=await request('fixture',{profile,label})
      await call('load',profile,data.jpeg)
    }
    await call('open')
    const interrupts={}
    async function runCase(profile,baseline,mode='normal',fps=15){
      const frozen=mode==='frozen'||mode==='freezeAfterDetection'
      const swap=mode==='swap'
      await request('start',{role})
      await call('begin',profile,baseline,mode,fps)
      const samples=[],phases=[]
      let focus,performanceName
      for(let i=0;i<9;i++){
        const {jpeg,ms,seq}=await call('packet')
        const {data,events}=await request('frame',{jpeg})
        const intent=events.find(e=>e.type==='avatar:intent')
        if(intent){
          assert(!intent.voice&&!('profile' in intent)&&!('label' in intent))
          focus=intent.object_focus
          performanceName=intent.performance
          const expected=label==='cup'?{self:'smile',friend:'question'}:{self:'surprise',friend:'celebrate'}
          assert.equal(performanceName,expected[profile])
        }
        samples.push({ms,seq,mark:data.mark,status:data.state,verify:!!data.object?.verify_person,route:data.elapsed_ms})
        if(data.profile)assert.equal(data.profile,swap&&i>=3?'friend':profile)
        if((swap||mode==='freezeAfterDetection')&&i===2){
          assert(data.object.verify_person,JSON.stringify(samples))
          const result=await request('updates')
          assert.equal(result.events.length,0)
          if(swap)await call('swap')
        }
        const last=!!focus||(swap&&i===4)
        for(const receipt of await call('reply',data,events,last)){
          phases.push(receipt.phase)
          await request('receipt',{receipt})
        }
        if(last||mode==='frozen'||(mode==='freezeAfterDetection'&&i===2))break
      }
      const {points,posts}=await call('finish',frozen)
      const stop=await request('stop')
      await execute('window.deliver('+JSON.stringify(stop.events)+')')
      if(frozen||swap){
        if(frozen)assert.equal(posts,mode==='frozen'?1:3)
        if(swap)assert.deepEqual(samples.map(s=>s.status),['confirming','verified','verified','confirming','verified'])
        interrupts[mode]={frames:samples.length,phases}
        assert.equal(phases.length,0)
        assert(!focus&&!points.some(p=>p.source==='object'))
        return
      }
      assert(focus,JSON.stringify(samples))
      assert.deepEqual(phases,['started'])
      assert.equal(samples[0].status,'confirming')
      assert(samples.length>=4&&samples.slice(1).every(s=>s.status==='verified'))
      if(!baseline)assert(samples.slice(1).every((s,i)=>s.mark!==samples[i].mark),JSON.stringify(samples))
      const first=points.findIndex(p=>p.source==='object')
      assert(first>0)
      const before=points[first-1],target=-focus.x*.30*.7*2
      const eye=points.slice(first).find(p=>Math.abs(p.eyeX-target)<=Math.abs(before.eyeX-target)*.5)
      assert(eye)
      cases.push({profile,baseline,fps,performanceName,firstMs:points[first].ms,eyeMs:eye.ms,samples})
    }
    for(const mode of ['frozen','freezeAfterDetection','swap'])await runCase('self',false,mode)
    for(let i=0;i<3;i++)for(const profile of ['self','friend']){
      const first=(i%2===0)===(profile==='self')
      await runCase(profile,first)
      await runCase(profile,!first)
    }
    // 慢镜头不能把一次曝光连用两次。高帧率也不应跳过 100 ms 的物品双检。
    for(const fps of [5,30])for(const baseline of [true,false]){
      await runCase('self',baseline,'normal',fps)
    }
    const {frames,mismatches}=await execute('window.focusTest.api.getPhysicsPoseState()')
    assert(frames>0&&mismatches===0)
    for(const key of ['firstMs','eyeMs']){
      const median=baseline=>{
        const times=cases.filter(c=>c.fps===15&&c.baseline===baseline).map(c=>c[key]).sort((a,b)=>a-b)
        return (times[2]+times[3])/2
      }
      assert(median(false)<median(true),role+' '+key+' 未提速')
    }
    await call('enableLift')
    await call('begin','self',false,'fresh',15)
    await call('packet')
    await call('reply',{state:'confirming',object:{lift_state:'loading'}},[],true)
    await call('finish',false)
    return {role,label,frames,mismatches,interrupts,cases}
  }finally{await call('close')}
}


// 复用同一套临时视频源、真实 Vue 采集循环和传输。仅禁用新帧回调作为节拍对照。
module.exports.pairPanel=async function pairPanel({role,execute,request}){
  const call=(method,...args)=>execute('window.cameraTest.'+method+'(...'+JSON.stringify(args)+')')
  await execute('('+install.toString()+')(true)')
  const trials=[]
  try{
    const {data}=await request('fixture',{pair_scene:'both'})
    await call('load','self',data.jpeg)
    await call('open')
    for(const mode of ['frozen','baseline','fresh','fresh','baseline','baseline','fresh']){
      const frozen=mode==='frozen'
      await request('start',{role,pair:true})
      await call('begin','self',mode==='baseline',mode,15)
      const samples=[]
      for(let i=0;i<(frozen?1:2);i++){
        const {ms,jpeg}=await call('packet')
        const {data,events}=await request('frame',{jpeg})
        assert.equal(data.state,i?'pair':'pair_confirming')
        assert.equal(events.length,1)
        assert.equal(events[0].state,i?'sample':'lost')
        samples.push({ms,mark:data.mark,route:data.elapsed_ms})
        assert.deepEqual(await call('reply',data,events,i===1),[])
      }
      const {points,posts}=await call('finish',frozen)
      await execute('window.deliver('+JSON.stringify((await request('stop')).events)+')')
      const first=points.find(p=>p.source==='camera')
      if(frozen){
        assert.equal(posts,1)
        assert(!first)
      }else{
        assert(first)
        if(mode==='fresh')assert.notEqual(samples[0].mark,samples[1].mark)
      }
      trials.push({mode,samples,firstMs:first?.ms})
    }
    const label=role==='hotaru'?'cup':'cat'
    const fixture=await request('fixture',{pair_scene:'shared_'+label})
    const blank=await request('fixture',{pair_scene:'shared_blank'})
    await call('load','shared',blank.data.jpeg)
    await call('load','friend',fixture.data.jpeg)
    await call('shared',true)
    if(process.argv.includes('--return-side')){
      return await require('./vision_pair_return.cjs')({role,call,request,execute,label})
    }
    for(const early of [false,true]){
      await request('start',{role,pair:true,shared:true})
      await call('begin','shared',false,'fresh',15)
      const frames=[]
      let shown,removed
      for(let i=0;i<22;i++){
        const {ms,jpeg}=await call('packet')
        const {data,events}=await request('frame',{jpeg})
        assert.equal(events.length,1)
        assert.equal(events[0].type,'vision:attention')
        assert(!data.attention&&!('label' in events[0])&&!('focus' in events[0]))
        if(data.focus==='object'){
          assert.equal(data.object.label,label)
          assert(events[0].y>0&&Math.abs(events[0].x)<.25)
        }
        frames.push([ms,data.focus,data.object?.label,data.elapsed_ms])
        assert.deepEqual(await call('reply',data,events,i===21),[])
        if(i===10)shown=await call('swap')
        if(early&&data.focus==='object'&&!removed){
          await new Promise(resolve=>setTimeout(resolve,80))
          removed=await call('swap','shared')
        }
      }
      const {points}=await call('finish',false)
      await execute('window.deliver('+JSON.stringify((await request('stop')).events)+')')
      const object=frames.find(row=>row[1]==='object')
      const gaze=points.find(p=>p.ms>object?.[0]&&p.source==='camera'&&p.eyeY<-.04)
      const back=points.find(p=>p.ms>gaze?.ms&&p.source==='camera'&&p.eyeY>.04&&p.eyeX>.05)
      assert(object&&object[0]>shown&&gaze&&back,JSON.stringify({frames,gaze,back}))
      if(early){
        assert(removed>shown&&back.ms>removed&&back.ms-removed<550,'物品撤走后未及时回看')
        assert(!frames.some(([ms,focus])=>ms>back.ms&&focus==='object'),'旧物品重新抢回视线')
      }
      trials.push({mode:early?'removed':'shared',label,frames,shown,removed,gaze:gaze.ms,back:back.ms})
    }
    await call('shared',false)
    await call('allowSpeaker')
    await call('begin','self',false,'fresh',15)
    await call('packet')
    await call('reply',{state:'listening_pair',speaker_tracking:true,interaction_busy:true},[],true)
    await call('checkSpeaker')
    console.error('已验证说话动作授权、观察节拍、停止清除',role)
    return trials
  }finally{await call('close')}
}

module.exports.installPanel=install
