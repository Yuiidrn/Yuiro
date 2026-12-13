const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const ts=require('../../shell/node_modules/typescript')
const source=fs.readFileSync('shell/src/renderer/src/dev/components/AppearanceStudio.vue','utf8').split('<script setup lang="ts">')[1].split('</script>')[0]
const vue={ref:value=>({value}),computed:fn=>({get value(){return typeof fn==='function'?fn():fn.get()},set value(v){fn.set(v)}}),watch(){},onMounted(){},onBeforeUnmount(){}}
const store={sections:{persona:{}},character:{active_id:'hotaru',revision:1}}
const storage={},modules={}
const context={exports:{},console,setTimeout,clearTimeout,window:{yuiro:{}},require:name=>{
 if(modules[name.split('/').at(-1)])return modules[name.split('/').at(-1)]
 if(name==='vue')return vue
 if(name==='@vueuse/core')return {useLocalStorage:(key,value)=>storage[key]??={value}}
 if(name.endsWith('/stores/config'))return {useConfigStore:()=>store}
 if(name.endsWith('/useAvatarClickPref'))return {useAvatarClickPref:()=>({})}
 if(name.endsWith('/previewCache'))return {readPreview:async()=>'',writePreview:async()=>{}}
 if(name.endsWith('/avatarSlots'))return {resolveMotion:()=>null,resolveExpression:()=>({name:''})}
 return {}
}}
// 生产代码在独立作用域运行，使用同一个模拟角色和偏好存储。
function evaluate(code){
 const scope={...context,exports:{}}
 vm.runInNewContext(ts.transpileModule(code,{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,scope)
 return scope.exports
}
for(const path of ['shared/outfits','shared/songPerformance','shared/roleModels','renderer/src/dev/appearanceModels']){
 modules[path.split('/').at(-1)]=evaluate(fs.readFileSync('shell/src/'+path+'.ts','utf8'))
}
const {roleModelPath,rolePreviewPath,roleOutfitPath,defaultRoleModel,roleImportAllowed}=modules.roleModels
const [daily,live]=modules.outfits.HOTARU_OUTFITS,hiyori=defaultRoleModel('hiyori')
assert.equal(modules.outfits.replyMotif('hotaru',daily),'pins')
for(const model of [live,...modules.songPerformance.SONG_LIVE_MODELS]){
  assert.equal(modules.outfits.replyMotif('hotaru',model),'jasmine')
  assert.equal(modules.outfits.replyMotif('hiyori',model),'heart')
}
const [keyboard]=modules.songPerformance.SONG_LIVE_MODELS
const custom='/live2d/自定义 01/舞台.model3.json'
store.sections.persona.model_path=daily
const build=()=>evaluate(source+'\nexports.h={previewIntent,queueThumbnails,stopPreview,stage,loading,sendLive,scan,models,selected,current,modelImage,applyModel};').h
const h=build()
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms))
;(async()=>{
 let calls=0,cancelled=0
 h.loading.value=false
 h.stage.value={pausePreview(paused){assert.equal(paused,false)},preparePreview:async(_,valid)=>{calls++;return valid()},cancelPerformance(){cancelled++},applyAvatarIntent(){}}
 h.queueThumbnails()
 assert.equal(await h.previewIntent({motion:'manual'}),true)
 await sleep(230)
 assert.equal(calls,1,'scheduled batch must not supersede manual playback')
 h.queueThumbnails();h.stopPreview();await sleep(230)
 assert.equal(calls,1);assert.equal(cancelled,1)
 let release
 h.stage.value.preparePreview=async(_,valid)=>{await new Promise(r=>release=r);return valid()}
 const pending=h.previewIntent({motion:'slow'})
 h.stopPreview();release()
 assert.equal(await pending,false,'cancelled async preload must not become current')
 // 在切换过程中，即使第三方预加载无条件返回成功，也不能发送到桌宠。
 let sends=0
 context.window.yuiro.applyPetIntent=()=>{sends++}
 h.sendLive.value=true
 h.stage.value.preparePreview=()=>new Promise(r=>release=r)
 const queued=h.previewIntent({motion:'stale'})
 store.switching=true
 release(true)
 assert.equal(await queued,false)
 assert.equal(sends,0)
 assert.equal(h.selected.value,'')
 store.switching=false

 // 同角色换装与自定义模型保留，磁盘扫描、衣装偏好或转义路径不能越过角色边界。
 assert.equal(roleModelPath('hotaru',encodeURI(daily)),daily)
 assert.equal(roleModelPath('hotaru',encodeURI(custom)),custom)
 assert.equal(rolePreviewPath('hotaru',custom,custom,{}),custom)
 assert.equal(rolePreviewPath('hotaru',custom,daily,{}),'')
 assert.equal(rolePreviewPath('hiyori',custom,hiyori,{[custom]:'hotaru'}),'')
 assert.equal(roleOutfitPath('hotaru',daily,live),live)
 assert.equal(roleOutfitPath('hotaru',daily,keyboard),daily)
 assert.equal(roleOutfitPath('hotaru',daily,hiyori),daily)
 assert.equal(roleOutfitPath('hiyori',hiyori,live),hiyori)
 assert.equal(roleOutfitPath('hiyori',daily,live),'')
 assert.equal(roleModelPath('unknown',custom),'')
 assert.equal(roleImportAllowed('hotaru','/Users/hiyori/舞台','/Users/hiyori/舞台/主角.model3.json'),true)
 assert.equal(roleImportAllowed('hotaru','/Users/a/舞台','/Users/a/舞台/Hiyori.model3.json'),false)
 assert.equal(roleImportAllowed('hiyori',String.raw`D:\模型\外观`,String.raw`D:\模型\外观_live_01.model3.json`),false)
 assert.equal(roleImportAllowed('hiyori','/tmp/衣装','/tmp/衣装2/自定义.model3.json'),false)
 for(const path of [hiyori,'/live2d/a/Hiyori.model3.json','/live2d/a/%2e%2e/evil.model3.json','/live2d/a/%252e%252e/evil.model3.json','file:///evil.model3.json','/live2d/a/x?y.model3.json']){
   assert.equal(roleModelPath('hotaru',path),'')
 }
 for(const path of [daily,live,keyboard,'/live2d/a/016_live-mode_live_01_low.model3.json']){
   assert.equal(roleModelPath('hiyori',path),'')
 }
 const all=[daily,live,keyboard,hiyori,custom].map(path=>({path}))
 context.window.yuiro.scanLive2dModels=async()=>all
 await h.scan()
 assert.deepEqual(h.models.value.map(m=>m.path),[daily,live,keyboard])
 assert.equal(h.modelImage(hiyori),'')
 h.selected.value=hiyori
 assert.equal(h.selected.value,daily)
 const scope=modules.appearanceModels.useAppearanceModels()
 assert.equal(scope.registerImport(hiyori),false)
 assert.equal(scope.registerImport(custom),true)
 await h.scan()
 assert.deepEqual(h.models.value.map(m=>m.path),[daily,live,keyboard,custom])

 context.window.yuiro.scanLive2dModels=()=>new Promise(r=>release=r)
 const oldScan=h.scan()
 store.character={active_id:'hiyori',revision:2}
 store.sections.persona.model_path=hiyori
 context.window.yuiro.scanLive2dModels=async()=>all
 const next=build()
 await next.scan()
 assert.deepEqual(next.models.value.map(m=>m.path),[hiyori])
 assert.equal(next.modelImage(live),'')
 next.selected.value=daily
 assert.equal(next.selected.value,hiyori)
 store.character={active_id:'hotaru',revision:3}
 store.sections.persona.model_path=daily
 release(all)
 await oldScan
 assert.equal(h.models.value.length,0,'旧扫描不能在切回同名角色后重新生效')
 assert.equal(scope.registerImport(custom),false)
 console.log('外观舞台 · 预览调度、角色资源、换装、导入和跨修订取消通过。')
})().catch(e=>{console.error(e);process.exitCode=1})
