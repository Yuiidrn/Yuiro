const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText
const mod={exports:{}};vm.runInNewContext(compile(fs.readFileSync('shell/src/renderer/src/avatar/songClip.ts','utf8')),mod)
const events=[],contexts=[],rafs=new Map();let id=0,release,blocking=false
const props={role:'hotaru',model:'/test',ready:true,manifest:{motions:[{group:'Motion',index:3}],expressions:[]},prepare:async()=>{if(blocking)await new Promise(ok=>release=ok)}}
class Context{constructor(){this.currentTime=0;this.state='running';this.destination={};this.nodes=[];contexts.push(this)}async decodeAudioData(){return {duration:60,length:2646000,numberOfChannels:1}}async resume(){this.state='running'}async close(){this.state='closed'}createBufferSource(){const n={connect(){},disconnect(){},stop(){this.stopped=true},start(...args){this.args=args}};this.nodes.push(n);return n}createGain(){return {gain:{value:1},connect(){},disconnect(){}}}createAnalyser(){return {fftSize:512,connect(){},disconnect(){},getFloatTimeDomainData(a){a.fill(.1)}}}}
const ref=v=>({value:v});const storage=ref({'hotaru:/test':[{id:'one',title:'test',start:10,end:15,volume:.5,cues:JSON.stringify([{at:0,motion:'Motion',index:3},{at:10,text:'test'}])}]})
const scope={exports:{},defineProps:()=>props,defineEmits:()=>((...args)=>events.push({args,t:contexts.at(-1)?.currentTime})),defineExpose(){},AudioContext:Context,requestAnimationFrame:fn=>{rafs.set(++id,fn);return id},cancelAnimationFrame:i=>rafs.delete(i),localStorage:{getItem:()=>null},window:{addEventListener(){},removeEventListener(){}},document:{hidden:false,addEventListener(){},removeEventListener(){}},crypto:{randomUUID:()=> 'new'},require:n=>n==='vue'?{ref,computed:f=>({get value(){return f()}}),watch:(v,cb,opts)=>{if(opts?.immediate)cb()},onBeforeUnmount:fn=>scope.unmount=fn}:n==='@vueuse/core'?{useLocalStorage:()=>storage}:mod.exports}
const s=fs.readFileSync('shell/src/renderer/src/dev/components/SongClipCard.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0]
vm.runInNewContext(compile(s+'\nglobalThis.player={choose,play,stop,dispose,petActivity,get playing(){return playing.value},get mouth(){return 0}}'),scope)
const p=scope.player;const file={size:100,name:'fixture.wav',arrayBuffer:async()=>new ArrayBuffer(1)}
const choose=()=>p.choose({target:{files:[file],value:'x'}})
const frame=()=>{const tasks=[...rafs.values()];rafs.clear();tasks.forEach(fn=>fn())}
;(async()=>{
 await choose();await p.play();const ctx=contexts.at(-1),first=ctx.nodes.at(-1)
 assert.deepEqual(first.args,[.08,10,5]);frame();assert.equal(events.filter(e=>e.args[0]==='cue').length,0,'no cue before audio clock')
 ctx.currentTime=.09;frame();assert(events.some(e=>e.args[0]==='cue'));assert(events.some(e=>e.args[0]==='mouth'&&e.args[1]>0))
 p.stop();assert(first.stopped);assert.equal(rafs.size,0);assert.equal(events.at(-2).args[0],'mouth')
 blocking=true;const pending=p.play();await Promise.resolve();p.stop();const before=ctx.nodes.length;release();await pending;assert.equal(ctx.nodes.length,before,'cancelled preparation cannot start audio')
 blocking=false;await p.choose({target:{files:[file],value:'x'}},true);await p.play();assert.deepEqual(ctx.nodes.at(-2).args,ctx.nodes.at(-1).args,'main and silent vocal share the same playback clock');const latest=ctx.nodes.at(-1);first.onended();assert(p.playing,'old ended event cannot stop new playback')
 ctx.currentTime=20;frame();assert(!p.playing&&latest.stopped)
 await p.play();p.petActivity({key:'yuiro-avatar-status',newValue:'{"presence":"thinking"}'});assert(!p.playing,'desktop interaction takes precedence');await p.dispose();assert.equal(ctx.state,'closed');console.log('production song player: real-clock admission, RMS, trim, stop, preparation cancellation, stale end and context disposal passed')
})().catch(e=>{console.error(e);process.exitCode=1})
