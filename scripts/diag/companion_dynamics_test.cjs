const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict'),ts=require('../../shell/node_modules/typescript')
function load(path,dependencies={}){const scope={exports:{},Float32Array,require:n=>{if(n in dependencies)return dependencies[n];throw Error(n)}};vm.runInNewContext(ts.transpileModule(fs.readFileSync(path,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,scope);return scope.exports}
const d=load('shell/src/renderer/src/avatar/companionDynamics.ts')
const glow=new d.EmotionAfterglow()
assert.equal(glow.begin('happy',100,4000),true);assert.equal(glow.weight(100),1)
let previous=1;for(let t=100;t<=4100;t+=25){const next=glow.weight(t);assert(next<=previous&&next>=0);previous=next}
assert.equal(glow.weight(4100),0);glow.clear();assert.equal(glow.active(),false)
assert.equal(glow.begin('neutral',0,5000),false)
assert.equal(glow.begin('shy',0,3000),true);assert(glow.weight(1500)>0);glow.clear();assert.equal(glow.weight(1501),0)
assert(glow.begin('happy',2000,3000));assert.equal(glow.weight(2000),1,'same emotion must trigger again')
const held=glow.weight(3500);glow.retime(3500,1000);assert.equal(glow.weight(3500),held);assert.equal(glow.weight(4000),0);glow.retime(3500,0);assert.equal(glow.active(),false)
const glance=new d.CompanionGlance();const random=()=>.9
let maxDelta=0,last=0;for(let now=0;now<6000;now+=16){glance.step(now,16,true,1,random);maxDelta=Math.max(maxDelta,Math.abs(glance.x-last));last=glance.x;assert(Math.abs(glance.x)<=.13&&Math.abs(glance.y)<=.065)}
assert(glance.x>0&&maxDelta<.003)
for(let now=6000;now<14000;now+=16)glance.step(now,16,false,1,random)
assert(Math.abs(glance.x)<.0001);glance.reset();assert.equal(glance.x,0)
assert.equal(d.breathDelta(.016,100,false),.016)
for(let now=0;now<100000;now+=16){const dt=d.breathDelta(.016,now,true);assert(dt>=.016*.94&&dt<=.016*1.06)}
const values=new Float32Array([1,.3,.7]),core={getModel:()=>({parameters:{values}})}
const manager={update(c){values[0]=0;values[1]=.3;return true}}
const original=manager.update;let weight=.5;const dispose=d.installExpressionWeight(manager,()=>weight)
manager.update(core,1);assert.equal(values[0],.5);assert(Math.abs(values[1]-.3)<.00001,'mouth not touched by expression must remain unchanged')
weight=0;values[0]=1;manager.update(core,2);assert.equal(values[0],1)
dispose();assert.equal(manager.update,original)
const slots=load('shell/src/renderer/src/avatar/avatarSlots.ts',{'@shared':{EMOTION_TO_SLOT:{}}})
const plan=load('shell/src/renderer/src/avatar/performanceDecision.ts',{'./avatarSlots':slots})
const manifest={index:{motion:{nod:[{group:'Motion',index:34}],celebrate:[{group:'Motion',index:22}]}},motions:[{group:'Motion',index:34,durationMs:2100,direction:'C'},{group:'Motion',index:22,durationMs:2967,direction:'C'}]}
assert.equal(plan.decidePerformance(manifest,'nod','listening',2000).reason,'over-scene-budget')
assert.equal(plan.decidePerformance(manifest,'nod','reply',10000).motion.durationMs,2100)
assert.equal(plan.decidePerformance(manifest,'celebrate','reply',10000).motion.index,22)
assert.equal(plan.decidePerformance(manifest,'celebrate','reply',10000,'higher-priority-owner').motion,null)
assert.equal(plan.decidePerformance({...manifest,index:{motion:{}}},'nod','listening',2000).reason,'slot-missing')
assert.equal(plan.replyMotionSlot('shy'),'','do not guess a motion for missing semantic slot')
const requests=load('shell/src/renderer/src/avatar/expressionRequests.ts')
const neutral={},happy={};let plays=0
const em={reserveExpressionIndex:-1,currentExpression:neutral,defaultExpression:neutral,setExpression(){if(this.currentExpression===happy)return false;this.currentExpression=happy;plays++;return true},resetExpression(){}}
const restore=requests.installExpressionRequests(em)
assert(em.setExpression());em.resetExpression();assert(em.setExpression());assert.equal(plays,2,'reset must not suppress next identical expression')
restore()
console.log('Companion: continuous afterglow/repeat/cancel, bounded ownership-aware glance, breath clock isolation, expression blending, scene budgets and repeat-expression reset passed')

const presence=load('shell/src/renderer/src/avatar/presence.ts')
assert.equal(presence.mayPresentProactive('idle',false,false,false,false),true)
for(const state of ['listening','thinking','speaking'])assert.equal(presence.mayPresentProactive(state,false,false,false,false),false)
for(let blocked=0;blocked<4;blocked++){const flags=[false,false,false,false];flags[blocked]=true;assert.equal(presence.mayPresentProactive('idle',...flags),false)}
console.log('Proactive presentation: only idle/free, no recording/switching/reply/lease overlap passed')

const canvas=fs.readFileSync('shell/src/renderer/src/components/Live2DCanvas.vue','utf8')
const startGlow='function startAfterglow():boolean{'+canvas.split('function startAfterglow():boolean{')[1].split('const returnParameterIds')[0]
const scene={sdkMotionActive:false,replyMotionOwned:false,pendingAfterglow:'happy',expressionBaseline:{current:()=> 'happy'},manifest:{value:{expressions:[{name:'happy',slot:'happy'}]}},recordDecision:()=>{},idlePref:{reactiveEnabled:{value:true},afterglowEnabled:{value:true},afterglowMs:{value:3000}},intentLease:{accepts:()=>true},afterglow:new d.EmotionAfterglow(),performance:{now:()=>0}}
vm.runInNewContext(ts.transpileModule(startGlow+'globalThis.result=startAfterglow();',{compilerOptions:{target:ts.ScriptTarget.ES2022}}).outputText,scene)
assert.equal(scene.result,false,'persistent happy base must not fade out then flash back')
console.log('Afterglow base ownership: persistent non-neutral expression preserved')

const tailDefault={},tailOld={};let stopped=false
const tailManager={defaultExpression:tailDefault,currentExpression:tailOld,stopAllExpressions(){stopped=true}}
d.stopExpressionTail(tailManager);assert(stopped);assert.equal(tailManager.currentExpression,tailDefault)
console.log('Expression tail: old SDK queue cleared before baseline, no old-expression fade-out revival')
