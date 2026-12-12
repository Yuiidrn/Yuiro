const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const moduleScope={exports:{},AbortController,setTimeout,clearTimeout}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/semanticWarmup.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,moduleScope)
const {SemanticWarmup}=moduleScope.exports,owner={character_id:'hotaru',character_revision:2}
const flush=()=>new Promise(resolve=>setImmediate(resolve))
;(async()=>{
 let requests=[],released=0,status=[]
 const warm=new SemanticWarmup(async(body,signal)=>new Promise(resolve=>requests.push({body,signal,resolve})),async()=>{released++},s=>status.push(s),async()=>{})
 await warm.sync(false,owner);assert.equal(released,0,'default off does not load or release an unrelated cache')
 const loading=warm.sync(true,owner);await flush()
 assert.equal(requests.length,1);assert.equal(requests[0].body.warm_only,true);assert(!('text' in requests[0].body),'prewarm does not invent dialogue')
 const stopping=warm.sync(false,owner);assert(requests[0].signal.aborted)
 requests.shift().resolve({status:'ready'});await loading;await stopping
 assert(!status.includes('ready'),'late readiness after disabled cannot revive model status');assert.equal(released,1)
 status=[];const enabled=warm.sync(true,owner);await flush();requests.shift().resolve({status:'ready'});await enabled
 assert.equal(status.at(-1),'ready')
 const once=warm.sync(false,owner),twice=warm.sync(false,owner);await once;await twice;assert.equal(released,2,'repeated disable cannot lose required release')
 let releaseDone,starts=0
 const serial=new SemanticWarmup(async()=>{starts++;return {status:'ready'}},()=>new Promise(resolve=>releaseDone=resolve),()=>{},async()=>{})
 await serial.sync(true,owner);const off=serial.sync(false,owner);await flush()
 const on=serial.sync(true,{...owner,character_revision:3});await flush();assert.equal(starts,1,'new warmup waits for prior DELETE')
 releaseDone();await off;await on;assert.equal(starts,2)
 let steps=0;const states=[]
 const polling=new SemanticWarmup(async()=>({status:++steps===3?'ready':'warming'}),async()=>{},s=>states.push(s),async()=>{})
 await polling.sync(true,owner);assert.equal(steps,3);assert.equal(states.at(-1),'ready')
 const errors=[];const unavailable=new SemanticWarmup(async()=>{throw Error('offline')},async()=>{},s=>errors.push(s),async()=>{})
 await unavailable.sync(true,owner);assert.equal(errors.at(-1),'unavailable')
 console.log('Semantic warmup: no fake text, opt-in only, late ready drop, repeated disable, serialized release/re-enable, polling and offline failure passed')
})().catch(error=>{console.error(error);process.exitCode=1})
