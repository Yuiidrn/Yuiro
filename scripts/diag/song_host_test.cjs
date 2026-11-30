const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
const protocol={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/shared/songPerformance.ts','utf8')),protocol)
const api=protocol.exports,model=api.SONG_LIVE_MODELS[0]
const good={requestId:'one',characterId:'hotaru',modelPath:model,clipId:'demo'}
assert(api.validSongRequest(good))
for(const value of [null,{}, {...good,characterId:'hiyori'},{...good,modelPath:'/elsewhere'},{...good,clipId:''}])assert(!api.validSongRequest(value))
const owner={characterId:'hotaru',characterRevision:1,sessionId:'session',generation:3,modelPath:'/daily'}
for(const field of Object.keys(owner))assert(!api.sameSongOwner(owner,{...owner,[field]:'changed'}))
const state=[],statuses=[],motions=[],watches=[]
const props={owner:{...owner},blocked:false,stage:{cancelPerformance(){},getModelPath:()=>model,getCompanionState:()=>({ready:true}),getAvatarState:()=>({until:0}),preloadSong:async()=>{},applyAvatarIntent:v=>motions.push(v)}}
const scope={exports:{},defineProps:()=>props,defineEmits:()=>((event,v)=>state.push(v)),defineExpose:v=>scope.exposed=v,console:{log(){}},window:{setTimeout,addEventListener(){},removeEventListener(){},yuiro:{reportSongStatus:s=>statuses.push(s),inspectPetModel:async()=>({motions:[],expressions:[]})}},document:{addEventListener(){},removeEventListener(){}},clearTimeout,Error,require:n=>n==='vue'?{ref:v=>({value:v}),nextTick:async()=>{},watch:(_s,fn)=>watches.push(fn),onBeforeUnmount(){}}:n.includes('songPerformance')?api:{}}
const src=fs.readFileSync('shell/src/renderer/src/components/DesktopSongHost.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0]
vm.runInNewContext(compile(src+'\nglobalThis.host={start,stop,cue,prepare,visibility,setPanel:v=>panel.value=v}'),scope)
const h=scope.host
h.setPanel({stop(){},async playSaved(){await h.prepare([])}})
;(async()=>{
 props.blocked=true;await h.start(good);assert.equal(statuses.at(-1).state,'error');assert(!state.at(-1)?.active)
 props.blocked=false;await h.start(good);assert.equal(statuses.at(-1).state,'playing');assert(state.at(-1).active)
 h.cue({at:0,motion:'Motion',index:3});assert.equal(motions.length,1)
 scope.exposed.stopRequest('foreign');assert(state.at(-1).active)
 props.owner={...owner,generation:4};watches.forEach(w=>w());assert.equal(statuses.at(-1).state,'cancelled');assert(!state.at(-1).active)
 h.cue({at:5,motion:'Motion',index:6});assert.equal(motions.length,1,'cancelled cue discarded')
 props.owner={...owner};let release
 scope.window.yuiro.inspectPetModel=()=>new Promise(r=>release=r)
 const pending=h.start({...good,requestId:'two'});h.stop();release({});await pending
 assert(!state.at(-1).active);assert.notEqual(statuses.at(-1).state,'playing','late inspection cannot resurrect playback')
 scope.window.yuiro.inspectPetModel=async()=>({});h.setPanel({stop(){},async playSaved(){throw Error('missing audio')}})
 await h.start({...good,requestId:'three'});assert.equal(statuses.at(-1).state,'error');assert(!state.at(-1).active)
 h.setPanel({stop(){},async playSaved(){await h.prepare([])}});await h.start({...good,requestId:'four'})
 scope.document.hidden=true;h.visibility();assert(!state.at(-1).active)
 console.log('desktop song host: role/model admission, full owner fencing, late inspection, stale cues, foreign stop, missing audio, hidden cleanup passed')
})().catch(e=>{console.error(e);process.exitCode=1})
