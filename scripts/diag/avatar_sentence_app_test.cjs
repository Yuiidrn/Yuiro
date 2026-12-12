const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
const model={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/sentenceExpression.ts','utf8')),model)
const source=fs.readFileSync('shell/src/renderer/src/App.vue','utf8')
const block=source.split('function clearSentenceExpression()')[1].split("const presence = ref<Presence>")[0]
const calls=[]
const scope={sentenceExpression:new model.exports.SentenceExpression(),sentenceOwner:null,
 playedCueSentence:-1,clearReplyCues(){},
 avatarGeneration:{value:2},sessionId:{value:'s'},activeCharacter:{value:'hotaru'},resultCharacterSwitching:false,
 petComponent:{value:{applySentenceEmotion:v=>calls.push(v),cancelPerformance(){}}},agentReactions:{reset(){}}}
vm.runInNewContext(compile('function clearSentenceExpression()'+block),scope)
const frame={session_id:'s',generation:2,reply_request_id:'r',sentence_index:0,sentence_start:true,sentence_emotion:'happy'}
scope.receiveSentenceEmotion(frame);assert.equal(calls.length,0,'早到不得提前表演')
scope.startSentenceExpression(frame);assert.deepEqual(calls,['happy'])
scope.startSentenceExpression(frame);assert.equal(calls.length,1,'重复句首不得重演')
scope.receiveSentenceEmotion({...frame,sentence_emotion:'sad'});assert.deepEqual(calls,['happy','sad'],'当前句更新')
scope.receiveSentenceEmotion({...frame,sentence_index:1,sentence_emotion:'happy'});scope.clearSentenceExpression()
scope.startSentenceExpression({...frame,sentence_index:1});assert.equal(calls.length,2,'取消后不得演出')
scope.receiveSentenceEmotion({...frame,generation:1});assert.equal(calls.length,2,'旧回合丢弃')
scope.receiveSentenceEmotion({...frame,character_id:'hiyori'});assert.equal(calls.length,2,'跨角色丢弃')
console.log('Production App sentence path: early/cache, playback, late, cancellation and stale guards passed')
