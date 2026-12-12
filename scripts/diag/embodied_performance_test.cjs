const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const ts=require('../../shell/node_modules/typescript')
function load(file){const ctx={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,ctx);return ctx.exports}
const root='shell/src/renderer/src/avatar/'
const {listeningDirection,deliveryDirection,attentionOffset}=load(root+'expressionDirection.ts')
for(const text of ['今天我考试失利了，很难过','最近我累了','私は今日つらいです']){
 const p=listeningDirection(text);assert.equal(p.reason,'concern-for-user');assert.equal(p.emotion,'thinking');assert.equal(p.rhythm,'gentle')
}
for(const text of ['解释难过是什么意思','把“我很难过”翻译成日语','我没有难过','今天我没有成功','他说“我很难过”。','普通的一天','私はもう悲しいと思わない'])assert.equal(listeningDirection(text),null,text)
assert.equal(listeningDirection('今天我终于完成了作业！').reason,'share-users-good-news')
assert.equal(listeningDirection('我今天好开心，你呢？')?.reason,'share-users-good-news')
assert.equal(listeningDirection('莹，先朝我挥挥手打个招呼，再告诉我今天有什么开心的事吧。'),null)
assert.equal(listeningDirection('有你真好，谢谢你。').reason,'warm-acknowledgement')
assert.equal(listeningDirection('今天多亏有你陪我，听到你说话就觉得很安心。').emotion,'shy')
assert.equal(listeningDirection('多亏你害我迟到了。'),null)
for(const t of ['要是没有你，我都不知道怎么办了。谢谢你陪着我。','别担心，有你在我很安心。'])
 assert.equal(listeningDirection(t)?.reason,'warm-acknowledgement',t)
for(const t of ['我不喜欢你。','我没有说过喜欢你。','我不想说谢谢你。','我喜欢你才怪！','解释“谢谢你”的语气。'])
 assert.equal(listeningDirection(t),null,t)
assert.equal(deliveryDirection('shy').attention,'averted');assert.equal(deliveryDirection('thinking').attention,'reflective')
assert(attentionOffset('reflective',2500)[0]>0)
console.log('Expression direction: contextual concern vs self-emotion, positive acknowledgement, quotes/translation/negation, explicit gaze/rhythm passed')

const {CameraAttention}=load(root+'cameraAttention.ts'),a=new CameraAttention(),now=10000
const sample={type:'vision:attention',character_id:'hotaru',character_revision:3,observation_id:'o',sequence:1,state:'sample',sent_ms:now,valid_until_ms:now+1500,x:.7,y:-.3,confidence:.9}
assert(a.accept(sample,'hotaru',3,now));assert.deepEqual(Array.from(a.target(now)),[.7,-.3])
for(const bad of [{character_id:'hiyori'},{character_revision:2},{confidence:NaN},{x:Infinity},{sent_ms:now+500},{valid_until_ms:now-1},{valid_until_ms:now+5000},{sequence:0}])assert.equal(a.accept({...sample,...bad},'hotaru',3,now),false)
assert.equal(a.target(now+1501),null)
assert(a.accept({...sample,state:'lost',sequence:2},'hotaru',3,now));assert.equal(a.target(now),null)
assert.equal(a.accept(sample,'hotaru',3,now),false,'late pre-loss sample cannot revive gaze')
assert(a.accept({...sample,sequence:3},'hotaru',3,now));assert(a.accept({...sample,state:'end',sequence:4},'hotaru',3,now))
assert.equal(a.accept({...sample,sequence:5},'hotaru',3,now),false,'stopped observation never reopens')
assert(!a.accept({...sample,sequence:6,sent_ms:now+180},'hotaru',3,now))
assert(a.accept({...sample,observation_id:'new',sequence:1},'hotaru',3,now));a.clear();assert.equal(a.target(now),null)
console.log('Camera admission: owner/revision/TTL/finite bounds, lost/stop/late-frame fences and restart passed')

{
 const camera=new CameraAttention()
 assert(camera.accept({...sample,sent_ms:now+60000,valid_until_ms:now+61500},'hotaru',3,now+60000,10))
 camera.beginGlance({observation_id:'o',sequence:1,x:.2,y:.4},'question',10)
 assert.equal(camera.target(now,20),null,'大幅回拨后立即撤销旧目标')
 assert(camera.accept({...sample,state:'end',sequence:2},'hotaru',3,now,21))
 assert(camera.accept({...sample,observation_id:'next'},'hotaru',3,now,22))
 assert.equal(camera.look(now,23,false),null,'新会话不继承旧表演')
 assert.equal(camera.target(now+1400,1523),null,'小幅回拨时仍按单调时钟到期')
}
console.log('系统校时后撤销旧表演、恢复新观察和单调时钟到期通过')

// 必须先用当前帧准入。开始后允许同一次观察更新人脸，物品落点仍固定在当时的位置。
{
 const camera=new CameraAttention()
 const focus={observation_id:'o',sequence:1,x:-.8,y:.6}
 const close=(actual,expected)=>assert(Math.abs(actual-expected)<1e-8,`${actual} ≠ ${expected}`)
 assert(!camera.matches(focus,now))
 assert(camera.accept(sample,'hotaru',3,now))
 assert(camera.matches(focus,now))
 for(const patch of [{observation_id:'other'},{sequence:0},{sequence:2},{sequence:'1'},
                     {x:NaN},{x:1.001},{y:-1.001},{y:Infinity},{x:'0'}]){
   assert(!camera.matches({...focus,...patch},now),'拒绝其他观察、跨帧和非法物品坐标')
 }
 assert(camera.matches({...focus,x:-1,y:1},now))
 const expired=new CameraAttention()
 assert(expired.accept(sample,'hotaru',3,now,0))
 assert(!expired.matches(focus,sample.valid_until_ms+1,1501),'过期物品不能获得新的注视')
 assert(!expired.matches(focus,now,1502),'回拨不能恢复已过期的目标')
 const start=35 // 表演时钟与帧有效期的时间原点不同
 const duration=camera.beginGlance(focus,'question',start)
 assert(duration>810 && duration<2000)
 const object=camera.look(now+450,start+450,false),mirror=camera.look(now+450,start+450,true)
 assert(object.object && mirror.object)
 close(object.target[0],-.8*.30);close(object.target[1],-.6*.24)
 close(mirror.target[0],-object.target[0]);close(mirror.target[1],object.target[1])
 assert(object.tilt>3);close(mirror.tilt,-object.tilt)
 const newer={...sample,sequence:2,x:.4,y:.2,sent_ms:now+500,valid_until_ms:now+2000}
 assert(camera.accept(newer,'hotaru',3,now+500))
 assert(!camera.matches(focus,now+500),'旧帧不可重复开始')
 close(camera.look(now+600,start+600,false).target[0],object.target[0])
 const face=camera.look(now+1000,start+1000,false)
 assert(!face.object);close(face.target[0],.4*.16);close(face.target[1],-.2*.13);close(face.tilt,0)
 assert.equal(camera.look(now+2001,start+1000,false),null,'音画时钟暂停也不能延长人脸有效期')
 assert(camera.accept({...newer,observation_id:'other',sequence:1},'hotaru',3,now+500))
 assert.equal(camera.look(now+500,start+500,false),null,'另一次观察不能继承已有物品表演')
 camera.clear()
 assert(!camera.looking && !camera.matches(focus,now))
}
console.log('物品注视的同帧准入、边界、镜像侧头、同次观察回看和时钟隔离通过')

{
 const camera=new CameraAttention()
 assert(camera.accept(sample,'hotaru',3,now))
 const origin={observation_id:'o',sequence:1,x:0,y:0,moving:true}
 camera.beginGlance(origin,'thinking',0)
 const update=(sequence,x,clock)=>{
   const frame={...sample,sequence,sent_ms:now+clock,valid_until_ms:now+clock+1500}
   assert(camera.accept(frame,'hotaru',3,now+clock))
   return camera.update({...frame,type:'vision:object_update',state:'sample',x,y:0,
     intent_id:'test',sampled_ms:now+clock-15,valid_until_ms:now+clock+205},'test',now+clock,clock)
 }
 assert(update(2,.01,125))
 assert(update(3,.02,250))
 const xAt=t=>camera.look(now+t,t,false).target[0]/.30
 assert(Math.abs(xAt(335)-.02)<1e-6,'小幅抖动不放大')
 assert(update(4,.32,375))
 assert(xAt(455)>.32&&xAt(455)<=.420001,'明显移动的提前量须有上限')
 assert(update(5,.08,500))
 assert(Math.abs(xAt(580)-.08)<1e-6,'掉头时不能继续外推')
 assert(!update(6,.07,850),'画面停顿后，即使尚未重绘也不能重新接住断供的目标')
 assert(!camera.look(now+850,850,false).object)
 assert.equal(camera.look(now+1380,1380,false).pitch,0,'断供后不能在原排期点头')
 camera.clear()
 assert(camera.accept(sample,'hotaru',3,now))
 camera.beginGlance(origin,'thinking',0)
 for(let i=1;i<=6;i++)assert(update(i+1,.03*i,125*i))
 const returned=camera.look(now+1380,1380,false)
 assert(!returned.object&&returned.pitch<-.89,'正常跟随结束后不再要求位置续传')
 camera.clear()
 assert(!camera.requestedFocusMs)
 camera.beginGlance('moving','smile',0)
 assert(camera.previewPoint(10).x>.7&&camera.previewPoint(900).y<0&&camera.previewPoint(1700).x<-.7)
 assert(!camera.requestedFocusMs&&!camera.previewPoint(1800),'闭镜试演不得申请额外采集')
}

{
 const camera=new CameraAttention()
 const origin={observation_id:'o',sequence:1,x:0,y:.5,moving:true}
 const setup=()=>{
   camera.clear()
   assert(camera.accept(sample,'hotaru',3,now,0))
   camera.beginGlance(origin,'question',0)
 }
 const move=(seq,at,extra={})=>{
   const frame={...sample,sequence:seq,sent_ms:now+at,valid_until_ms:now+at+1500}
   assert(camera.accept(frame,'hotaru',3,now+at,at))
   return camera.update({...frame,type:'vision:object_update',state:'sample',x:0,y:.3,
     intent_id:'i',sampled_ms:now+at-15,valid_until_ms:now+at+205,...extra},'i',now+at,at)
 }
 const pitch=t=>camera.look(now+t,t,false).pitch
 setup()
 assert(!move(2,100,{intent_id:'other',lift:true}))
 assert(move(3,140,{lift:'true'}))
 assert.equal(pitch(290),0)
 assert(move(4,350,{lift:true}))
 assert(move(5,450,{lift:true}))
 assert(Math.abs(pitch(540)-2.8)<.001,'重复提示不能重播抬头')
 assert(move(6,550,{state:'lost'}))
 assert.equal(pitch(560),0)
 setup()
 assert(move(2,200))
 assert(move(3,440))
 assert(move(4,670,{lift:true}))
 assert.equal(pitch(770),0,'回看前来不及完成的动作不补播')
 assert.equal(camera.requestedFocusMs,810)
 assert(!camera.look(now+812,812,false).object)
 console.log('举物提示只消费一次，身份、时间、丢失和原时限检查通过')
}

const {AttentionPursuit}=load(root+'attentionPursuit.ts'),p=new AttentionPursuit()
p.step([.2,.1],16);assert(p.eyeX>p.headX&&p.headX>0,'eyes lead head')
for(let i=0;i<200;i++)p.step([.2,.1],16)
assert(Math.abs(p.headX-.2)<.002);const last=p.headX;p.step([-.2,-.1],16);assert(Math.abs(p.headX-last)<.02,'opposite target cannot snap')
for(let i=0;i<400;i++)p.step(null,16)
assert(Math.abs(p.headX)<.0001);p.reset();assert.equal(p.eyeX,0)
p.seed(.5,-.2,.1,0);p.step([-.1,.1],16);assert(Math.abs(p.headX-.5)<.025,'camera takeover starts at rendered material pose, not zero')
console.log('Attention pursuit: eyes lead head, stable settle, opposing targets and clean release passed')
const {commitPoseHandoff}=load(root+'poseHandoff.ts'),handoff={ParamAngleX:15,ParamBodyAngleX:0,ParamMouthOpenY:.8,ParamStall1:.9};let saved
const core={getModel:()=>({parameters:{ids:Object.keys(handoff)}}),setParameterValueById:(id,v)=>handoff[id]=v,saveParameters:()=>{saved={...handoff}}}
commitPoseHandoff(core,{ParamAngleX:-4,ParamBodyAngleX:.6,ParamMouthOpenY:0,ParamStall1:0})
assert.equal(saved.ParamAngleX,-4);assert.equal(saved.ParamBodyAngleX,.6);assert.equal(saved.ParamMouthOpenY,.8);assert.equal(saved.ParamStall1,.9)
console.log('SDK handoff: actual rendered head/body saved for next material fade-in; mouth and cloth preserved')

const {SpeechRhythm}=load(root+'speechRhythm.ts'),rhythm=new SpeechRhythm()
let t=0
for(let i=0;i<300;i++){t+=16;rhythm.step(t,16,i%2?.5:0,true,true)}
assert.equal(rhythm.count,1,'rapid syllables must not each trigger a nod')
for(let i=0;i<25;i++){t+=16;rhythm.step(t,16,0,true,true)}
rhythm.step(t+16,16,.6,true,true);assert.equal(rhythm.count,2,'actual phrase restart can produce a beat')
assert.equal(rhythm.step(t+32,16,.6,true,false),0,'full material owns the head')
assert.equal(rhythm.step(t+48,16,.6,false,true),0,'queued audio is not actual speech')
const beforeGap=rhythm.count
rhythm.step(t+5000,16,.6,true,true)
assert.equal(rhythm.count,beforeGap,'supply-gap recovery is not an expressive phrase restart')
for(let i=0;i<100;i++)rhythm.step(t+5100+i*16,16,0,true,true)
rhythm.step(t+6800,16,.6,true,true)
assert.equal(rhythm.count,beforeGap,'unbounded silent interval is not an artistic accent')
rhythm.reset();assert.equal(rhythm.count,0)
console.log('Speech rhythm: actual envelope, phrase restarts, syllable suppression, ownership, non-playing and cancellation passed')
const voice=fs.readFileSync('shell/src/renderer/src/composables/useVoiceInput.ts','utf8')
const mouthDriver=voice.slice(voice.indexOf('  function mouthLevel('),voice.indexOf('  async function ensureAudioCtxRunning'))
const playback={audioCtx:{state:'running',currentTime:10.04},mouthStart:10,mouthSliceMs:20,mouthVolumes:[.4,.4,.5],streamEntries:[],currentSource:{buffer:{duration:1}}}
vm.runInNewContext(ts.transpileModule(mouthDriver,{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText,playback)
const clockSource=voice.match(/const playbackClock=\(\)=>[^\n]+/)[0]
vm.runInNewContext(clockSource+';this.clock=playbackClock',playback)
assert.equal(playback.clock(),10.04);assert.equal(playback.sampleMouth(),1)
playback.audioCtx.state='suspended';assert.equal(playback.sampleMouth(),0,'suspended output cannot emit a fresh speech beat')
assert.equal(playback.clock(),10.04,'output graph clock must not be advanced by the wall clock')
const activeSource=voice.slice(voice.indexOf('  const playbackActive='),voice.indexOf('  const speaking ='))
vm.runInNewContext(compileActive(activeSource)+';this.active=playbackActive',playback)
function compileActive(s){return ts.transpileModule(s,{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText}
playback.currentSource={buffer:{duration:1}};playback.audioCtx.state='running'
assert(playback.active(),'running single source in its actual interval')
playback.audioCtx.currentTime=9.99;assert(!playback.active(),'scheduled source must not count before its start')
playback.audioCtx.currentTime=11.01;assert(!playback.active(),'ended source must not count while end callback is pending')
playback.streamEntries=[{start:12,end:13},{start:14,end:15}]
playback.audioCtx.currentTime=13.5;assert(!playback.active(),'gap between scheduled sources is buffering, not acoustic silence')
playback.audioCtx.currentTime=12.5;assert(playback.active())
playback.audioCtx.state='suspended';assert(!playback.active(),'device suspension cannot drive rhythm')
console.log('Production playback clock: real AudioContext time, suspended output silence and no predicted speech beats')
const storage=new Map(),prefScope={exports:{},require:name=>name==='vue'?{computed:get=>({get value(){return get()}})}:{useLocalStorage:(key,initial)=>{if(!storage.has(key))storage.set(key,{value:initial});return storage.get(key)}}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/composables/useEmbodiedPref.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,prefScope)
const prefs=prefScope.exports.useEmbodiedPref();assert.equal(prefs.config.value.semantic,false)
prefs.set('gazeAmount',1.2);prefs.set('semantic',true)
storage.get('yuiro-active-character').value='hotaru'
assert.equal(prefs.config.value.semantic,false);assert.equal(prefs.config.value.gazeAmount,.7)
prefs.set('headAmount',.65);storage.get('yuiro-active-character').value='hiyori'
assert.equal(prefs.config.value.gazeAmount,1.2);assert.equal(prefs.config.value.semantic,true)
prefs.set('gazeAmount',Infinity);assert.equal(prefs.config.value.gazeAmount,.7)
console.log('Embodied preferences: three controls persist per role, fractional values retained, experimental semantics off by default, invalid amplitude bounded')

{
 let scope={speech_id:'s1',generation:7}
 const mic=new CameraAttention(()=>scope&&{scope,turn:3,level:.4,at:10})
 const listening={...scope}
 const event={...sample,listening}
 assert(!a.accept(event,'hotaru',3,now,11),'未开麦不接收语音绑定注视')
 assert(mic.accept(event,'hotaru',3,now,11))
 assert(mic.target(now,12))
 scope={...scope,generation:8}
 assert(!mic.target(now,13),'代际变化立即放开视线')
 assert(!mic.accept({...event,sequence:2},'hotaru',3,now,14))
 scope={speech_id:'s2',generation:7}
 assert(!mic.accept({...event,sequence:3},'hotaru',3,now,15),'同一轮中的旧语音片段失效')
 assert(mic.accept({...event,listening:scope,sequence:4},'hotaru',3,now,16))
 assert(!mic.target(now,155),'采音停滞不得重放表演')
 assert(mic.accept({...event,listening:scope,sequence:5},'hotaru',3,now,18))
 scope=undefined
 assert(!mic.target(now,19))
 console.log('双人倾听视线随语音段、采音和代际释放')
}
