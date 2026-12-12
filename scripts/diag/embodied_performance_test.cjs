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
assert(a.accept({...sample,observation_id:'new',sequence:1},'hotaru',3,now));a.clear();assert.equal(a.target(now),null)
console.log('Camera admission: owner/revision/TTL/finite bounds, lost/stop/late-frame fences and restart passed')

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
const mouthDriver=voice.slice(voice.indexOf('  function driveMouth(): void {'),voice.indexOf('  async function ensureAudioCtxRunning'))
const playback={audioCtx:{state:'running',currentTime:10.04},mouthStart:10,mouthSliceMs:20,mouthVolumes:[.3,.4,.5],streamEntries:[],mouthOpen:{value:0},playbackClock:{value:0},requestAnimationFrame:()=>1,mouthRaf:0}
vm.runInNewContext(ts.transpileModule(mouthDriver,{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText,playback)
const clockSource=voice.match(/const playbackClock=\(\)=>[^\n]+/)[0]
vm.runInNewContext(clockSource+';this.clock=playbackClock',playback)
playback.driveMouth();assert.equal(playback.clock(),10.04);assert.equal(playback.mouthOpen.value,1)
playback.audioCtx.state='suspended';playback.driveMouth();assert.equal(playback.mouthOpen.value,0,'suspended output cannot emit a fresh speech beat')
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
