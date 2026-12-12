const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
const out={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/replyFeedback.ts','utf8')),out)
assert.equal(out.exports.replyExpression('我很开心！'),'happy')
assert.equal(out.exports.replyExpression('我不开心。'),undefined)
assert.equal(out.exports.replyExpression('太棒了，真为你高兴！'),'happy')
assert.equal(out.exports.replyExpression('おめでとう！'),'happy')
assert.equal(out.exports.replyExpression('他说“太棒了”，我并不认同。'),undefined)
const cueModule={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/replyCues.ts','utf8')),cueModule)
const Cue=cueModule.exports.ReplyCueStream
for(const [phrase,kind] of [
 ['说得我有一点害羞。','shy'],['听得我有点心动。','affection'],['今天我忍不住流泪。','cry'],
 ['我有点紧张。','nervous'],['我忍不住笑出声！','laughing'],['我眼睛都亮了！','sparkling'],
 ['被你这么说，心里暖暖的，像被阳光晒过的琴键一样。','affection'],['诶，我的脸颊有点发烫。','shy'],
 ['包在我身上！','determined'],['我一下子慌了。','panic'],['我有点生气。','angry'],
]){
 assert.equal(new Cue().consume(phrase)[0]?.emotion,kind,phrase)
}
for(const [line, expected] of [
 ['我眼眶湿了。','tearful'],['我含着泪微笑。','tearful_smile'],['我忍不住哭出了声。','sobbing'],
 ['我含泪笑了。','tearful_smile'],['ちょっと泣きそう。','tearful'],
]){
 assert.deepEqual(Array.from(new Cue().consume(line), c=>c.emotion),[expected],line)
}
for(const phrase of ['不要哭泣。','你忍不住哭了，我陪你。','请解释“泪流满面”。','泣きそうじゃない。','她含泪微笑。','不要含泪笑了。','你的眼眶湿了。']){
 assert.equal(new Cue().consume(phrase).length,0,phrase)
 assert.notEqual(out.exports.replyExpression(phrase),'cry',phrase)
}
const scanner=new Cue()
assert.deepEqual(Array.from(scanner.consume('先让我想想，不过没想到做到了，真开心！'),x=>x.emotion),['thinking','surprised','happy','happy'])
assert.deepEqual(Array.from(new Cue().consume('心里突然变得好暖。我忍不住哭出了声，原来大家一直都在等我。现在有点酸酸的，但是很幸福。'),x=>x.emotion),['affection','sobbing','affection'])
assert.equal(scanner.consume('先让我想想，不过没想到做到了，真开心！',true).length,0,'final text does not replay cues')
scanner.reset();assert.equal(scanner.consume('我不开心，他说“开心”，`开心`。').length,0)
scanner.reset();assert.equal(scanner.consume('真开').length,0);assert.equal(scanner.consume('心！').length,1,'word across chunks')
const source=fs.readFileSync('shell/src/renderer/src/App.vue','utf8')
// 使用实际控制通道的分支，重放工具前草稿结束和最终回答先后共用同一个请求编号。
const resetBranch=source.slice(source.indexOf("if(msg.type==='chat:reset'){"),source.indexOf("} else if (msg.type === 'chat:sentence')"))
const endBranch=source.slice(source.indexOf("if (msg.type === 'tts:reply_end') {"),source.indexOf("} else if (msg.type === 'emotion:set')"))
const rollback={activeReplyRequest:'turn',replyStreamFinished:false,replyCuesEnded:false,avatarGeneration:{value:2},sessionId:{value:'s'},
 acceptsReplySpeech:(m,s,g)=>m.session_id===s&&m.generation>=g,
 resetPlaybackSession(){rollback.activeReplyRequest='';rollback.replyCuesEnded=true},
 hideSpeech(){rollback.replyCuesEnded=true},resetReplyPerformance(){rollback.replyCuesEnded=false},
 endReplyAudio(){rollback.replyCuesEnded=true;return true}}
vm.runInNewContext(compile('function receive(msg){'+resetBranch+'} else '+endBranch+'}}'),rollback)
const event={session_id:'s',generation:2}
rollback.receive({...event,type:'chat:reset'})
assert.equal(rollback.activeReplyRequest,'turn')
rollback.receive({...event,type:'tts:reply_end',reason:'agent_reset'})
assert.equal(rollback.replyCuesEnded,false)
assert.equal(rollback.replyStreamFinished,false)
rollback.receive({...event,type:'tts:reply_end'})
assert.equal(rollback.replyCuesEnded,true)
assert.equal(rollback.replyStreamFinished,true)
rollback.receive({...event,generation:1,type:'chat:reset'})
assert.equal(rollback.replyCuesEnded,true,'stale rollback cannot reopen performance')
const body=source.slice(source.indexOf('const replyCueStream='),source.indexOf('const sentenceExpression='))
const calls=[],timers=new Map();let sequence=0
const scope={replyCuesEnded:false,ReplyCueStream:Cue,replyFeedbackShown:false,lastReplyExpression:undefined,resultCharacterSwitching:false,replyExpression:out.exports.replyExpression,avatarGeneration:{value:1},sessionId:{value:'s'},activeCharacter:{value:'hotaru'},characterRevision:{value:1},setTimeout:fn=>{timers.set(++sequence,fn);return sequence},clearTimeout:id=>timers.delete(id),petComponent:{value:{playReplyFeedback:(v,g)=>{calls.push([v,g]);return true}}}}
vm.runInNewContext(compile(body),scope)
const tick=()=>{const jobs=[...timers.values()];timers.clear();jobs.forEach(fn=>fn())}
scope.presentReplyFeedback('让我想想，没想到成功了，真开心！');assert.equal(calls[0][0],'thinking')
tick();assert.equal(calls.at(-1)[0],'surprised');tick();assert.equal(calls.at(-1)[0],'happy');assert(calls.every(x=>x[1]===true),'later words can request motion')
const before=calls.length;scope.presentReplyFeedback('让我想想，没想到成功了，真开心！',true);tick();assert.equal(calls.length,before)
scope.presentReplyFeedback('不过有些遗憾。');scope.avatarGeneration.value++;tick();assert.equal(calls.length,before,'old generation cues cannot run')
scope.clearReplyCues();scope.replyFeedbackShown=false;scope.resultCharacterSwitching=true;scope.presentReplyFeedback('好开心');assert.equal(calls.length,before)
console.log('reply cues: distributed sequence, quote/code/negation filters, split words, final dedup, generation fencing, switch cleanup passed')
assert.equal(out.exports.replyExpression('哇，没想到会这样！'),'surprised')
assert.equal(out.exports.replyExpression('有一点害羞呢'),'shy')
console.log('reply presentation: immediate, once per turn, text/voice shared function and switching guard passed')
const poseModule={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/replyPose.ts','utf8')),poseModule)
const pose=poseModule.exports.replyPose
const beat=poseModule.exports.replyBeat
for(const character of ['hiyori','hotaru','unknown'])for(const emotion of ['happy','sad','thinking','shy','surprised','angry','']){
 assert(beat(emotion,0,{character}).every(v=>v===0))
 assert.deepEqual(Array.from(beat(emotion,6000,{character})),[0,0,0],'short beat cannot loop into sustained mood')
 const samples=Array.from({length:230},(_,i)=>beat(emotion,i*16,{character}))
 for(let i=1;i<samples.length;i++)for(let j=0;j<3;j++)assert(Math.abs(samples[i][j]-samples[i-1][j])<.09,'smooth rise/release within both role profiles')
}
assert(beat('surprised',750)[1]>0&&beat('happy',750)[1]<0,'surprise recoil and happy acknowledgement are different beats')
assert(beat('shy',750)[0]<0&&beat('thinking',750)[0]>0,'averting and reflecting cannot share a generic nod')
assert(Math.abs(beat('thinking',750,{speaker:'react',reason:'concern-for-user'})[2])<.2,'concern is not self-reflective tilt')
assert(pose('thinking',2000,0).ParamAngleZ<-2)
assert(pose('sad',2000,0).ParamAngleY<-3)
assert(pose('happy',550,0).ParamAngleY<pose('happy',2000,0).ParamAngleY)
assert(pose('happy',2000,1).ParamAngleY<pose('happy',2000,0).ParamAngleY)
console.log('reply pose: content target, entrance and actual mouth response passed')
for(const mood of ['happy','sad','thinking','shy','surprised','angry','']){
  const frames=Array.from({length:1800},(_,i)=>pose(mood,i*16,.4,1))
  const late=frames.slice(300).map(p=>p.ParamAngleX)
  assert(Math.max(...late)-Math.min(...late)>.8,'long replies retain motion after entrance: '+mood)
  for(let i=0;i<frames.length;i++)for(const [id,v] of Object.entries(frames[i])){
    assert(Number.isFinite(v)&&Math.abs(v)<15)
    assert(!/Arm|Hand|Eye|Mouth|Stall/i.test(id),'head/body track cannot own material arms, expression, mouth or cloth')
    if(i)assert(Math.abs(v-frames[i-1][id])<.12,'continuous head/body targets, not per-frame jitter')
  }
}
assert(Math.abs(pose('happy',5000,0,0).ParamBodyAngleX)===0,'strength=0 disables procedural body motion')
for(const character of ['hiyori','hotaru','unknown'])for(const slot of ['happy','sad','thinking','shy','angry']){
 const zero=pose(slot,2200,.8,0,500,{character});assert(Object.values(zero).every(v=>v===0),'zero amplitude removes emotional baseline as well as sway')
 const concern=pose('thinking',2200,0,1,2200,{character,speaker:'react',reason:'concern-for-user'})
 assert(Math.abs(concern.ParamAngleZ)<1.2,'concern attends to user instead of large self-reflective tilt')
 const frames=Array.from({length:300},(_,i)=>pose(slot,i*16,.4,1,i*16,{character}))
 for(let i=1;i<frames.length;i++)for(const id of Object.keys(frames[i]))assert(Math.abs(frames[i][id]-frames[i-1][id])<.13,'role cadence remains continuous')
}
assert.notDeepEqual(pose('happy',3000,.3,1,3000,{character:'hiyori'}),pose('happy',3000,.3,1,3000,{character:'hotaru'}),'independent character cadence')
console.log('continuous reply: six emotions plus neutral, long text motion, bounded changes and separate parameter ownership passed')

scope.resultCharacterSwitching=false;scope.replyCuesEnded=true;scope.presentReplyFeedback('真开心！',true);tick();assert.equal(calls.length,before,'late final after playback completion cannot resurrect performance');

scanner.reset();const story=scanner.consume('它心里一直在犹豫，忽然被吹进陌生的草丛。它有点害怕，后来终于看见了晨光和彩虹。');assert(new Set(story.map(x=>x.emotion)).size>=4,'real narrative must cover thinking, surprise, fear and positive turn');
