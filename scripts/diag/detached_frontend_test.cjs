/* Exercise production layout, not a copied algorithm. Run from repo root. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict')
const {createRequire}=require('node:module'),path=require('node:path')
const ts=createRequire(path.resolve('shell/package.json'))('typescript')
const source=fs.readFileSync('shell/src/main/detachedLayout.ts','utf8')
const ctx={exports:{}};vm.runInNewContext(ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,ctx)
const {placeDetached,overlaps}=ctx.exports
const {placeResultPanel}=ctx.exports
const {placeSongClips}=ctx.exports
const stage={x:-780,y:180,width:290,height:440}
const stageWork={x:-1280,y:0,width:1280,height:850}
const stageSize={width:244,height:230}
const list=placeSongClips(stage,stageWork,stageSize,36,25,[])
assert.equal(list.x,-442)
assert.equal(list.y,205)
assert(!overlaps(list,stage))
const baseList=placeSongClips(stage,stageWork,stageSize,0,0,[])
assert.equal(baseList.x,-478)
assert.equal(placeSongClips(stage,stageWork,stageSize,-90,0,[]).x,baseList.x-90)
assert.equal(placeSongClips({...stage,x:-1260},stageWork,stageSize,-400,0,[]).x,stageWork.x+8)
assert.equal(placeSongClips({...stage,x:-290},stageWork,stageSize,0,0,[]).x,-252)
const occupiedList={x:list.x,y:list.y,width:list.width,height:list.height}
const shiftedSongList=placeSongClips(stage,stageWork,stageSize,36,25,[occupiedList])
assert(shiftedSongList && !overlaps(shiftedSongList,stage) && !overlaps(shiftedSongList,occupiedList))
console.log('Song clips: signed offsets, screen bounds and occupied area passed.')
let count=0
for(const origin of [0,-1920])for(const ax of [8,300,1500,1670])for(const ay of [8,350,650])for(const side of ['left','right']){
 const work={x:origin,y:0,width:1920,height:1080},a={x:origin+ax,y:ay,width:240,height:420}
 const r=placeDetached(a,work,{width:240,height:180},side)
 assert(r,'normal desktop must have room');assert(!overlaps(r,a))
 assert(r.x>=origin&&r.y>=0&&r.x+r.width<=origin+1920&&r.y+r.height<=1080)
 const second=placeDetached(a,work,{width:224,height:280},side,0,0,[r])
 if(second){assert(!overlaps(second,a));assert(!overlaps(second,r))}
 count++
}
assert.equal(placeDetached({x:0,y:0,width:320,height:300},{x:0,y:0,width:320,height:300},{width:200,height:200},'right'),null)
assert.equal(placeDetached({x:100,y:100,width:200,height:400},{x:0,y:0,width:1200,height:800},{width:200,height:200},'left').x,312)
console.log(`Detached layout: ${count} edge/negative-display scenarios + no-space/fallback passed.`)

const musicWork={x:-1200,y:0,width:1200,height:900}
const musicAnchor={x:-700,y:100,width:320,height:560}
const silhouette=[{x:-600,y:120,width:120,height:360}]
const musicSize={width:180,height:200}
const musicCard={side:'left',offsetX:0,offsetY:0}
const baseMusic=placeResultPanel(musicAnchor,musicWork,musicSize,musicCard,24,silhouette)
const closeMusic=placeResultPanel(musicAnchor,musicWork,musicSize,{...musicCard,offsetX:120},24,silhouette)
assert.equal(closeMusic.x-baseMusic.x,20,'inward adjustment must stop beside the silhouette')
assert(!overlaps(closeMusic,silhouette[0]))

const musicModule={exports:{}}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/renderer/src/utils/musicQueue.ts','utf8'),
 {compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,musicModule)
const {queueTarget,autoplayCandidate}=musicModule.exports
const tracks=[{song_id:'1',name:'Monody (Remix)',source:'netease_client_ui'},{song_id:'2',name:'Monody',artist:'TheFatRat / Laura Brehm',source:'netease_client_ui'}]
assert.equal(autoplayCandidate(tracks,'Monody TheFatRat','exact').song_id,'2')
assert.equal(autoplayCandidate(tracks,'Monody','review'),undefined)
assert.equal(autoplayCandidate([...tracks,{...tracks[1],song_id:'3'}],'Monody','exact'),undefined)
assert.equal(autoplayCandidate(tracks,'unknown','ranked').song_id,'1')
assert.equal(autoplayCandidate([{...tracks[0],source:'netease_client_daily'}],'Monody','ranked'),undefined)
assert.equal(queueTarget(tracks,'2','previous').song_id,'1')
assert.equal(queueTarget(tracks,'1','next').song_id,'2')
assert.equal(queueTarget(tracks,'2','next'),undefined)
assert.equal(queueTarget([tracks[0],tracks[0],tracks[1]],'1','shuffle').song_id,'2')
console.log('Music placement and queue: inward limit, exact/ranked/manual selection, and next/previous/shuffle passed.')

// Run the actual coordinator with an Electron boundary mock: sender/key/index/ready fencing.
const handlers={},created=[]
class Window {
 constructor(){this.handlers={};this.visible=false;this.bounds={x:300,y:100,width:420,height:560};this.sent=[];this.webContents={id:created.length+1,on(){},setWindowOpenHandler(){},send:(name,data)=>this.sent.push({name,data})};created.push(this)}
 on(n,fn){this.handlers[n]=fn}isDestroyed(){return false}isVisible(){return this.visible}isMinimized(){return false}
 setAlwaysOnTop(){}setContentProtection(){}setIgnoreMouseEvents(v){this.ignore=v}loadFile(){}loadURL(){}hide(){this.visible=false}showInactive(){this.visible=true}
 getBounds(){return this.bounds}setBounds(b){this.bounds=b}
}
const pet=new Window();created.length=0;pet.webContents.id=100;pet.visible=true
const electron={BrowserWindow:Window,ipcMain:{handle:(name,fn)=>handlers[name]=fn,on:(name,f)=>handlers[name]=f},screen:{getDisplayMatching:()=>({workArea:{x:0,y:0,width:1920,height:1080}}),on(){}}}
const lineScope={exports:{}};vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/shared/dialogueLine.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,lineScope)
const scope={exports:{},__dirname:'test',process:{env:{}},require:n=>n==='electron'?electron:n==='node:path'?path:n==='./detachedLayout'?ctx.exports:n==='../shared/dialogueLine'?lineScope.exports:null}
vm.runInNewContext(ts.transpileModule(fs.readFileSync('shell/src/main/detachedUi.ts','utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2022}}).outputText,scope)
scope.exports.registerDetachedUi(()=>pet)
const publish=s=>handlers['detached:publish']({sender:pet.webContents},s)
const state={key:'role-a-card-1',anchor:{x:80,y:0,width:240,height:500},viewport:{width:420,height:560},speech:{text:'reply',visible:true,width:190,alpha:.92,offsetX:0,offsetY:0},results:{title:'song',kind:'song',items:[{name:'track',song_id:'123'}],width:224,alpha:.92,side:'left',offsetX:0,offsetY:0}}
assert.equal(created.length,0)
handlers['detached:publish']({sender:{id:666}},state);assert.equal(created.length,0)
publish(state);assert.equal(created.length,2)
for(const win of created){handlers['detached:ready']({sender:win.webContents});assert.equal(win.visible,false,'must measure current-key content before first show');handlers['detached:size']({sender:win.webContents},{key:state.key,width:224,height:140});assert.equal(win.visible,true)}
const results=created[1]
function action(a,sender=results.webContents){handlers['detached:action']({sender},a)}
const valid={kind:'results',key:state.key,index:0}
action(valid);assert.equal(pet.sent.length,1)
action({...valid,key:'old'});action({...valid,index:-1});action({...valid,index:99});action({...valid,kind:'speech'});action(valid,{id:666});assert.equal(pet.sent.length,1)
publish({...state,key:'role-b-card-1'});action(valid);assert.equal(pet.sent.length,1,'old-role action must not forward')
publish({...state,key:'role-b-card-1',speech:{...state.speech,visible:false},results:null})
assert(created.every(w=>!w.visible),'empty state must hide both native windows')
console.log('Detached coordinator: lazy creation, measure-before-show, sender/key/index fencing and empty cleanup passed.')

// All three surfaces coexist, source clicks cannot become player commands.
const three={...state,key:'three',sources:{...state.results,title:'sources',kind:'source',items:[{title:'official',url:'https://www.electronjs.org/'}]}}
publish(three);assert.equal(created.length,3)
for(const win of created){handlers['detached:ready']({sender:win.webContents});handlers['detached:size']({sender:win.webContents},{key:three.key,width:224,height:300})}
assert(created.every(w=>w.visible),'three normal panels must fit')
for(let i=0;i<created.length;i++)for(let j=i+1;j<created.length;j++)assert(!overlaps(created[i].bounds,created[j].bounds))
const sources=created[2],beforeSource=pet.sent.length
action({kind:'sources',key:three.key,index:0,action:'pick'},sources.webContents)
assert.equal(pet.sent.length,beforeSource+1)
for(const command of ['client_play','client_pause','client_resume','open_official'])action({kind:'sources',key:three.key,index:0,action:command},sources.webContents)
action({kind:'results',key:three.key,index:0},sources.webContents)
assert.equal(pet.sent.length,beforeSource+1,'source sender cannot control music')
publish({...three,sources:null});assert(!sources.visible);assert(results.visible)
console.log('Three panels: non-overlap, source routing/player fencing and independent dismissal passed.')
const lineState={...three,key:'line-role',speech:{...three.speech,line:{mouthX:.7,mouthY:.16,fontSize:18,color:'#ffffff',stroke:1.2}}}
publish(lineState)
handlers['detached:size']({sender:created[0].webContents},{key:lineState.key,width:224,height:140})
const connector=created[3];assert(connector&&connector.ignore===true)
handlers['detached:ready']({sender:connector.webContents});assert(connector.visible)
const beforeLine=pet.sent.length
action({kind:'results',key:lineState.key,index:0},connector.webContents);assert.equal(pet.sent.length,beforeLine)
assert.equal(connector.sent.at(-1).name,'detached:line')
assert(!connector.sent.at(-1).data.path.includes('Z'))
publish({...lineState,key:'switched',speech:{...lineState.speech,visible:false},results:null,sources:null})
assert(!connector.visible,'role/content cleanup must hide click-through connector')
console.log('Dialogue connector: click-through only, one open curve, sender isolation and role cleanup passed.')

publish({...three,key:'owned',results:{...three.results,playback:{backend:'netease_client',song_id:'36308916',playback_id:'p',liked:false,status:'paused',can_stop:false}}})
const favoriteBefore=pet.sent.length
for(const command of ['client_like','client_unlike'])action({kind:'results',key:'owned',action:command})
assert.equal(pet.sent.length,favoriteBefore+2)
for(const command of ['client_like','client_unlike'])action({kind:'sources',key:'owned',action:command},sources.webContents)
action({kind:'results',key:'previous-role',action:'client_like'})
assert.equal(pet.sent.length,favoriteBefore+2)
publish({...three,key:'unowned'})
action({kind:'results',key:'unowned',action:'client_like'})
assert.equal(pet.sent.length,favoriteBefore+2)
console.log('Favorite actions: owned result sender only; source, stale role and unowned controls denied.')

const beforeRecovery=pet.sent.length
publish({...three,key:'music-recovery',results:{...three.results,musicNotice:{text:'连接未确认',recovery:'connect'}}})
action({kind:'results',key:'music-recovery',action:'music_connect'})
action({kind:'results',key:'music-recovery',action:'music_library'})
action({kind:'sources',key:'music-recovery',action:'music_connect'},sources.webContents)
action({kind:'results',key:'old',action:'music_connect'})
publish({...three,key:'music-recovery'})
action({kind:'results',key:'music-recovery',action:'music_connect'})
assert.equal(pet.sent.length,beforeRecovery+1,'only the active card recovery action may be forwarded')

const headState={...state,key:'head-stable',speech:{...state.speech,headY:.24}}
publish(headState)
for(let i=0;i<3;i++)handlers['detached:size']({sender:created[0].webContents},{key:headState.key,width:198,height:236})
const stableHeadCount=created[0].sent.length
for(let i=0;i<20;i++)handlers['detached:size']({sender:created[0].webContents},{key:headState.key,width:198,height:236})
assert.equal(created[0].sent.length,stableHeadCount,'unchanged measurements must not toggle tip payload endlessly')
assert(Number.isFinite(created[0].sent.at(-1).data.speech.tipY))
console.log('Head pointer: stable payload after measurement; no alternating IPC update loop.')

const fixed=ctx.exports.placeFixedReply({x:1800,y:-100,width:200,height:500},{width:240,height:180})
assert.equal(fixed.x,2012)
assert.equal(fixed.y,-30)
assert.equal(fixed.width,240)
const shifted=ctx.exports.placeFixedReply({x:1700,y:-80,width:200,height:500},{width:240,height:180})
assert.equal(shifted.x-fixed.x,-100)
assert.equal(shifted.y-fixed.y,20)
console.log('Fixed reply: offscreen geometry retained; dragging follows exact model delta.')

const {placeReplyPanel}=ctx.exports
for(const edgeAvoidance of [false,true])for(const x of [-100,0,1500])for(const height of [80,240]){
 const raw={x,y:-20,width:250,height:500},anchor={...raw,y:0,height:480},work={x:0,y:0,width:1920,height:1080}
 const settings={text:'',visible:true,width:224,alpha:.9,offsetX:3,offsetY:7,headY:.28,side:'right',edgeAvoidance}
 const p=placeReplyPanel(anchor,raw,work,{width:224,height},settings)
 if(!edgeAvoidance){assert.equal(p.x,x+250+12+3);assert.equal(p.y,-20+500*.28+7)}
 else if(p){assert(p.x>=0&&p.y>=0&&p.x+p.width<=1920&&p.y+p.height<=1080)}
}
const geometry=handlers['detached:geometry']()
assert(geometry.rawAnchor&&geometry.anchor&&geometry.work)
assert(!('text' in geometry),'geometry IPC must not leak reply text')
console.log('Shared preview/desktop placement: fixed, automatic, height changes, clipped model and geometry-only IPC passed.')

// 实际增长过程不能改变指向。包括负坐标屏、顶边、左右靠边和有限上方空间。
const {replySpace,replyPointer}=ctx.exports
for(const origin of [-1280,0]){
  const work={x:origin,y:30,width:1280,height:850}
  const actor={x:origin+510,y:240,width:260,height:620}
  const outline=[{x:actor.x+90,y:260,width:80,height:140},{x:actor.x+55,y:400,width:150,height:460}]
  const speech={...state.speech,side:'top',tailLength:22,width:250,headY:.25,edgeAvoidance:true}
  const size={width:184,height:110}
  for(const offsetY of [-40,0,36,64]){
    const shifted={...speech,offsetX:-31,offsetY}
    const p=placeReplyPanel(actor,actor,work,size,shifted,12,outline)
    assert.equal(p.x+p.width/2,actor.x+130-31)
    assert.equal(p.y+p.height,248+offsetY,'头顶微调按像素移动')
  }
  const wide={...speech,width:720,offsetX:100}
  const nearLeft={...actor,x:origin}
  assert.equal(replySpace(nearLeft,nearLeft,work,wide).tailSide,'bottom')
  const edge=placeReplyPanel(nearLeft,nearLeft,work,{width:720,height:120},wide)
  assert.equal(edge.x,work.x+8)
  assert.equal(edge.y+edge.height,nearLeft.y-12)
  const short={...speech,maxHeight:80}
  const lowRoom={...actor,y:work.y+8+12+85}
  assert.equal(replySpace(lowRoom,lowRoom,work,short).tailSide,'bottom')
  assert.notEqual(replySpace(lowRoom,lowRoom,work,speech).tailSide,'bottom')
  const raised=placeReplyPanel(actor,actor,work,{width:184,height:180},{...speech,offsetY:-1000},12,outline)
  assert.equal(raised.y,work.y+8)
  assert.equal(raised.height,90+speech.tailLength)
  const lowered=placeReplyPanel(actor,actor,work,size,{...speech,offsetY:1000},12,outline)
  assert.equal(lowered.y+lowered.height,work.y+work.height-8)
  for(const size of [{width:112,height:86},{width:230,height:130},{width:250,height:400}]){
    const area=replySpace(actor,actor,work,speech,12,outline)
    const p=placeReplyPanel(actor,actor,work,size,speech,12,outline)
    assert.equal(p.x+p.width/2,actor.x+130)
    assert.equal(p.y+p.height,248)
    assert(p.y>=work.y+8)
    assert.equal(replyPointer(actor,actor,p,area,speech).tailSide,'bottom')
    for(const x of [origin,origin+1020]){
      const clipped={...actor,x,y:work.y}
      const s=replySpace(clipped,clipped,work,speech)
      const b=placeReplyPanel(clipped,clipped,work,size,speech)
      const pointer=replyPointer(clipped,clipped,b,s,speech)
      assert(!overlaps(b,clipped))
      assert(b.x>=work.x+8&&b.x+b.width<=work.x+work.width-8)
      assert.equal(pointer.tailSide,x===origin?'left':'right')
      assert.equal(b.y+pointer.tipY,clipped.y+clipped.height*speech.headY)
    }
  }
}
console.log('宽高增长保持头顶尖角定点，双屏换侧与口部高度通过。')
