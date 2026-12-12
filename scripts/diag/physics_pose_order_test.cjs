const fs=require('fs'),vm=require('vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript');const ctx={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/avatar/physicsPoseOrder.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,ctx)
const order=[];let body=0;const internal={updateNaturalMovements(){order.push('breath');body=1}};const original=internal.updateNaturalMovements
const restore=ctx.exports.installPhysicsPoseOrder(internal,()=>{order.push('controller');body=7})
internal.updateNaturalMovements();order.push('physics');assert.equal(body,7);order.push('render');assert.deepEqual(order,['breath','controller','physics','render']);restore();assert.equal(internal.updateNaturalMovements,original)
assert.throws(()=>ctx.exports.installPhysicsPoseOrder({},()=>{}));console.log('Pose phase: natural movement -> controller -> physics -> render; model unload restores wrapper')
