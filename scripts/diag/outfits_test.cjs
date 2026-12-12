const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript');const ctx={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/shared/outfits.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,ctx);const {HOTARU_OUTFITS,canWearOutfit,outfitCompatible}=ctx.exports
function manifest(p){
 const d=JSON.parse(fs.readFileSync('shell/src/renderer/public'+p)).FileReferences
 return {motions:Object.entries(d.Motions||{}).flatMap(([group,items])=>items.map((m,index)=>({group,index,file:m.File}))),expressions:(d.Expressions||[]).map(e=>({name:e.Name}))}

}
const a=manifest(HOTARU_OUTFITS[0]),b=manifest(HOTARU_OUTFITS[1]);assert(outfitCompatible(a,b));assert(canWearOutfit('hotaru',HOTARU_OUTFITS[1],HOTARU_OUTFITS[0]));assert(!canWearOutfit('hiyori',HOTARU_OUTFITS[1],'/live2d/hiyori/Hiyori.model3.json'));assert(!outfitCompatible(a,manifest('/live2d/Hotaru Shiomi/016_live-mode_live_01/016_live-mode_live_01.model3.json')));b.motions[0].index=999;assert(!outfitCompatible(a,b));console.log('Outfits: real costume index/name compatibility, scene rejection and cross-role protection passed')
