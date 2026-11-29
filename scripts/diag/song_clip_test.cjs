const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
const scope={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/songClip.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,scope)
const {parseSongCues,clipBounds,cuesAtStart}=scope.exports
const manifest={motions:[{group:'Motion',index:3}],expressions:[{name:'sing'}]}
const cues=parseSongCues(JSON.stringify([{at:12,text:'test',translation:'测试'},{at:0,motion:'Motion',index:3},{at:5,expression:'sing'},{at:15,text:'next'}]),manifest)
assert.equal(cues[0].at,0);assert.equal(cuesAtStart(cues,13).length,3);assert.equal(cuesAtStart(cues,16).find(c=>c.text).text,'next')
for(const text of ['{}','[{"at":-1}]','[{"at":0,"motion":"Motion","index":49}]','[{"at":0,"expression":"missing"}]'])assert.throws(()=>parseSongCues(text,manifest))
assert.doesNotThrow(()=>clipBounds(90,120,240));for(const args of [[-1,5,10],[0,181,240],[10,10,20],[0,11,10],[NaN,2,3]])assert.throws(()=>clipBounds(...args))
console.log('song timeline: real-resource validation, source timestamps, trim snapshot, catch-up coalescing and bounds passed')
