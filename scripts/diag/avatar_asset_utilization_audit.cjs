// 只读盘点：文件存在/登记、种类映射、默认候选是不同层次的覆盖。
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm')
const ts=require('../../shell/node_modules/typescript')
function sharedModule(name){
 const scope={exports:{}}
 const source=fs.readFileSync(`shell/src/shared/${name}.ts`,'utf8')
 vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,scope)
 return scope.exports
}
const infer=sharedModule('live2dInfer'),{HOTARU_OUTFITS}=sharedModule('outfits'),root=path.resolve('shell/src/renderer/public/live2d')
function files(dir){return fs.readdirSync(dir,{withFileTypes:true}).flatMap(e=>e.isDirectory()?files(path.join(dir,e.name)):[path.join(dir,e.name)])}
const models=files(root).filter(p=>p.endsWith('.model3.json'))
const rows=models.map(model=>{
 const refs=JSON.parse(fs.readFileSync(model,'utf8')).FileReferences,base=path.dirname(model)
 const registered=new Set(),missing=[]
 function check(file){const p=path.resolve(base,file);registered.add(p.toLowerCase());if(!fs.existsSync(p))missing.push(file)}
 const webPath='/live2d/'+path.relative(root,model).replaceAll('\\','/')
 const profile=HOTARU_OUTFITS.includes(webPath)?'hotaru':undefined
 const expressions=(refs.Expressions||[]).map(e=>{check(e.File);return {name:e.Name,file:e.File,kind:infer.parseExpressionName(e.Name),slot:infer.inferExpressionSlot(e.Name,profile)}})
 const motions=Object.entries(refs.Motions||{}).flatMap(([group,items])=>items.map((m,index)=>{
  check(m.File);const name=infer.parseMotionName(m.File);return {group,index,file:m.File,kind:name.word,direction:name.direction,slot:infer.inferMotionSlot(group,m.File)}
 }))
 const defaults={};for(const e of expressions)if(e.slot&&!defaults[e.slot])defaults[e.slot]=e.name
 const kinds={expression:{},motion:{}}
 for(const [domain,items] of [['expression',expressions],['motion',motions]])for(const item of items){
  const k=kinds[domain][item.kind]??={count:0,bySlot:{}}
  k.count++;(k.bySlot[item.slot||'unmapped']??=[]).push(domain==='expression'?item.name:`${item.group}#${item.index}`)
 }
 const unregistered=files(base).filter(p=>/\.(?:motion3|exp3)\.json$/.test(p)&&!registered.has(p.toLowerCase())).map(p=>path.relative(base,p).replaceAll('\\','/'))
 const moc=fs.readFileSync(path.resolve(base,refs.Moc))
 return {model:path.relative(root,model).replaceAll('\\','/'),mocVersion:moc[4],expressions:expressions.length,motions:motions.length,missing,unregistered,
  expressionDefaults:defaults,kinds,unmappedExpressionKinds:[...new Set(expressions.filter(e=>!e.slot).map(e=>e.kind))],
  unmappedMotionKinds:[...new Set(motions.filter(m=>!m.slot).map(m=>m.kind))],
  unmappedMotions:motions.filter(m=>!m.slot).map(m=>({group:m.group,index:m.index,file:m.file}))}
})
const report=JSON.stringify({scope:'current disk/model3/production name inference; availability and semantic candidate coverage, not proof of natural dialogue usage',models:rows},null,2)
if(process.argv[2])fs.writeFileSync(process.argv[2],report+'\n')
for(const r of rows)console.log(JSON.stringify({model:r.model,expressions:r.expressions,motions:r.motions,missing:r.missing.length,unregistered:r.unregistered.length,defaults:r.expressionDefaults,unmappedExpressionKinds:r.unmappedExpressionKinds,unmappedMotionKinds:r.unmappedMotionKinds}))
