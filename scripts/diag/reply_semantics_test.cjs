const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const app=fs.readFileSync('shell/src/renderer/src/App.vue','utf8')
const code=app.slice(app.indexOf('function cancelReplySemantic()'),app.indexOf('function clearReplyCues()'))
const requests=[],calls=[]
let enabled=true,accepted=1,allow=true
const scope={replySemanticSequence:0,replySemanticController:undefined,replyCuesEnded:false,resultCharacterSwitching:false,
 avatarGeneration:{value:1},sessionId:{value:'s'},activeCharacter:{value:'hotaru'},characterRevision:{value:2},replyCueQueue:[],
 replyFeedbackShown:false,lastReplyExpression:undefined,AbortController,AbortSignal,console:{log(){}},
 window:{yuiro:{getEngineSecret:async()=> 'fixture'}},
 fetch:async(url,options)=>new Promise(resolve=>requests.push({body:JSON.parse(options.body),resolve})),
 petComponent:{value:{getEmbodimentState:()=>({settings:{semantic:enabled}}),getReplyFeedbackState:()=>({accepted}),
 playReplyFeedback:(emotion)=>{if(!allow)return false;calls.push(emotion);accepted++;return true}}}}
vm.runInNewContext(ts.transpileModule(code,{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText,scope)
const flush=()=>new Promise(resolve=>setImmediate(resolve))
async function request(change=()=>{},result={status:'selected',emotion:'happy'}){
 scope.cancelReplySemantic();const work=scope.inferReplySemantics('努力终于有了回报。');await flush()
 const pending=requests.shift();assert.equal(pending.body.kind,'say');change()
 pending.resolve({ok:true,json:async()=>result});await work
}
;(async()=>{
 enabled=false;await scope.inferReplySemantics('普通句。');assert.equal(requests.length,0);enabled=true
 await request();assert.deepEqual(calls,['happy']);assert.equal(scope.lastReplyExpression,'happy')
 const before=calls.length
 await request(()=>scope.avatarGeneration.value++);assert.equal(calls.length,before)
 await request(()=>scope.characterRevision.value++);assert.equal(calls.length,before)
 await request(()=>scope.sessionId.value='new');assert.equal(calls.length,before)
 await request(()=>accepted++);assert.equal(calls.length,before,'newer lexical/material acceptance wins')
 await request(()=>scope.cancelReplySemantic());assert.equal(calls.length,before,'cancel fences even an HTTP stub that ignores abort')
 await request(()=>{enabled=false});enabled=true;assert.equal(calls.length,before)
 await request(()=>{scope.replyCuesEnded=true});scope.replyCuesEnded=false;assert.equal(calls.length,before)
 await request(()=>{scope.replyCueQueue=[{}]});scope.replyCueQueue=[];assert.equal(calls.length,before)
 await request(()=>{scope.resultCharacterSwitching=true});scope.resultCharacterSwitching=false;assert.equal(calls.length,before)
 await request(()=>{}, {status:'skipped'});assert.equal(calls.length,before,'no judgement keeps current mood')
 allow=false;await request();assert.equal(calls.length,before,'Avatar high-priority owner remains authoritative')
 console.log('Production reply semantic side path: opt-in, say direction, async result, generation/session/revision, newer cue, cancel/end/switch/disabled, abstention and Avatar ownership passed')
})().catch(error=>{console.error(error);process.exitCode=1})
