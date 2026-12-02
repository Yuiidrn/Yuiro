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
const scanner=new Cue()
assert.deepEqual(Array.from(scanner.consume('先让我想想，不过没想到做到了，真开心！'),x=>x.emotion),['thinking','thinking','surprised','happy','happy'])
assert.equal(scanner.consume('先让我想想，不过没想到做到了，真开心！',true).length,0,'final text does not replay cues')
scanner.reset();assert.equal(scanner.consume('我不开心，他说“开心”，`开心`。').length,0)
scanner.reset();assert.equal(scanner.consume('真开').length,0);assert.equal(scanner.consume('心！').length,1,'word across chunks')
const source=fs.readFileSync('shell/src/renderer/src/App.vue','utf8')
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
assert.equal(pose('thinking',2000,0).ParamAngleZ,-4)
assert.equal(pose('sad',2000,0).ParamAngleY,-5)
assert(pose('happy',550,0).ParamAngleY<pose('happy',2000,0).ParamAngleY)
assert(pose('happy',2000,1).ParamAngleY<pose('happy',2000,0).ParamAngleY)
console.log('reply pose: content target, entrance and actual mouth response passed')

scope.resultCharacterSwitching=false;scope.replyCuesEnded=true;scope.presentReplyFeedback('真开心！',true);tick();assert.equal(calls.length,before,'late final after playback completion cannot resurrect performance');

scanner.reset();const story=scanner.consume('它心里一直在犹豫，忽然被吹进陌生的草丛。它有点害怕，后来终于看见了晨光和彩虹。');assert(new Set(story.map(x=>x.emotion)).size>=4,'real narrative must cover thinking, surprise, fear and positive turn');
