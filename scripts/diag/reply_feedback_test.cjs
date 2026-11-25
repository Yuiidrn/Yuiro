const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
const out={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/replyFeedback.ts','utf8')),out)
assert.equal(out.exports.replyExpression('我很开心！'),'happy')
assert.equal(out.exports.replyExpression('我不开心。'),undefined)
assert.equal(out.exports.replyExpression('太棒了，真为你高兴！'),'happy')
assert.equal(out.exports.replyExpression('おめでとう！'),'happy')
assert.equal(out.exports.replyExpression('他说“太棒了”，我并不认同。'),undefined)
const source=fs.readFileSync('shell/src/renderer/src/App.vue','utf8')
const body='function presentReplyFeedback'+source.split('function presentReplyFeedback')[1].split('const sentenceExpression=')[0]
const calls=[],scope={replyFeedbackShown:false,lastReplyExpression:undefined,resultCharacterSwitching:false,replyExpression:out.exports.replyExpression,petComponent:{value:{playReplyFeedback:(v,g)=>{calls.push(v);return true}}}}
vm.runInNewContext(compile(body),scope)
scope.presentReplyFeedback('我很开心！');scope.presentReplyFeedback('最终重复回复')
assert.deepEqual(calls,['happy'])
scope.replyFeedbackShown=false;scope.presentReplyFeedback('普通回复');assert.equal(calls.length,2)
scope.replyFeedbackShown=false;scope.resultCharacterSwitching=true;scope.presentReplyFeedback('旧角色回复');assert.equal(calls.length,2)
scope.resultCharacterSwitching=false;scope.replyFeedbackShown=false
scope.petComponent.value.playReplyFeedback=()=>false
scope.presentReplyFeedback('我很开心！');assert.equal(scope.replyFeedbackShown,false,'拒绝不能消耗本轮反馈')
scope.petComponent.value.playReplyFeedback=(v)=>{calls.push(v);return true}
scope.presentReplyFeedback('普通开场');scope.presentReplyFeedback('让我想想。');assert.equal(calls.at(-1),'thinking','最终回复可以补上表情')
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
