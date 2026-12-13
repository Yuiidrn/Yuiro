import { app, BrowserWindow, ipcMain, screen } from 'electron'
import { join } from 'node:path'
import type { DetachedAction, DetachedState, UiKind, UiRect } from '../shared/detachedUi'
import { replyPointer, replySpace, placeReplyPanel, placeResultPanel, placeSongClips } from './detachedLayout'
import { dialogueLine } from '../shared/dialogueLine'

/** Lazy presentation windows; no Engine connection, Agent or playback ownership. */
export function registerDetachedUi(getPet:()=>BrowserWindow|null):void {
  let state:DetachedState|null=null
  const windows:Partial<Record<UiKind,BrowserWindow>>={}
  const sizes:Record<UiKind,{width:number;height:number}>={speech:{width:220,height:120},results:{width:250,height:240},sources:{width:250,height:240},songClips:{width:242,height:240}}
  const ready=new Set<UiKind>()
  const delivered:Partial<Record<UiKind,string>>={}
  const measuredKey:Partial<Record<UiKind,string>>={}
  let currentSpeechId:string|undefined
  let boundPet:BrowserWindow|null=null
  const kinds:UiKind[]=['speech','results','sources','songClips']
  let connector:BrowserWindow|null=null,lineReady=false
  function hide():void {for(const w of Object.values(windows))if(!w.isDestroyed())w.hide();connector?.hide()}
  function drawLine(anchor:UiRect,text:UiRect):UiRect|null {
    const s=state?.speech.line
    if(!state||!s){connector?.hide();return null}
    if(![s.mouthX,s.mouthY,s.fontSize,s.stroke].every(Number.isFinite)||s.mouthX<.5||s.mouthX>.95||s.mouthY<.02||s.mouthY>.4||s.fontSize<10||s.fontSize>36||s.stroke<.5||s.stroke>4||!/^#[0-9a-f]{6}$/i.test(s.color)){connector?.hide();return null}
    if(!Number.isFinite(s.rise??40)||!Number.isFinite(s.bend??.25)||(s.rise??40)<0||(s.rise??40)>240||(s.bend??.25)<0||(s.bend??.25)>.8){connector?.hide();return null}
    const l=dialogueLine(anchor,text,s.mouthX,s.mouthY,s.fontSize,s.bend??.25)
    if(!connector||connector.isDestroyed()){
      connector=new BrowserWindow({parent:getPet()??undefined,show:false,frame:false,transparent:true,alwaysOnTop:true,skipTaskbar:true,hasShadow:false,focusable:false,resizable:false,webPreferences:{preload:join(__dirname,'../preload/index.mjs'),sandbox:false,backgroundThrottling:false}})
      connector.setIgnoreMouseEvents(true,{forward:true});connector.setAlwaysOnTop(true,'screen-saver');connector.setContentProtection(!(process.env['YUIRO_UI_CAPTURE']==='1'&&!app.isPackaged))
      connector.webContents.setWindowOpenHandler(()=>({action:'deny'}));connector.webContents.on('will-navigate',e=>e.preventDefault())
      connector.on('closed',()=>{connector=null;lineReady=false})
      connector.webContents.on('render-process-gone',()=>{connector?.hide();lineReady=false})
      if(process.env['ELECTRON_RENDERER_URL'])void connector.loadURL(`${process.env['ELECTRON_RENDERER_URL']}/detached.html?kind=connector`)
      else void connector.loadFile(join(__dirname,'../renderer/detached.html'),{query:{kind:'connector'}})
    }
    if(!lineReady)return l
    connector.setBounds({x:Math.floor(l.x),y:Math.floor(l.y),width:Math.ceil(l.width),height:Math.ceil(l.height)})
    connector.webContents.send('detached:line',{key:state.key,path:l.path,width:l.width,height:l.height,color:s.color,stroke:s.stroke})
    if(!connector.isVisible())connector.showInactive()
    return l
  }
  function ensure(kind:UiKind):BrowserWindow {
    if(windows[kind]&&!windows[kind]!.isDestroyed())return windows[kind]!
    const w=new BrowserWindow({parent:getPet()??undefined,width:250,height:240,show:false,frame:false,transparent:true,alwaysOnTop:true,skipTaskbar:true,hasShadow:false,roundedCorners:false,focusable:true,resizable:false,
      webPreferences:{preload:join(__dirname,'../preload/index.mjs'),sandbox:false,backgroundThrottling:false}})
    windows[kind]=w
    w.setAlwaysOnTop(true,'screen-saver')
    w.setContentProtection(!(process.env['YUIRO_UI_CAPTURE']==='1'&&!app.isPackaged))
    w.webContents.setWindowOpenHandler(()=>({action:'deny'}))
    w.webContents.on('will-navigate',e=>e.preventDefault())
    w.on('closed',()=>{delete windows[kind];ready.delete(kind);delete delivered[kind]})
    w.webContents.on('render-process-gone',()=>{ready.delete(kind);w.hide();delete delivered[kind]})
    if(process.env['ELECTRON_RENDERER_URL'])void w.loadURL(`${process.env['ELECTRON_RENDERER_URL']}/detached.html?kind=${kind}`)
    else void w.loadFile(join(__dirname,'../renderer/detached.html'),{query:{kind}})
    return w
  }
  function senderKind(id:number):UiKind|undefined {return kinds.find(k=>windows[k]?.webContents.id===id)}
  function layout():void {
    const pet=getPet()
    if(!state||!pet||pet.isDestroyed()||!pet.isVisible()||pet.isMinimized()){hide();return}
    if(boundPet!==pet){
      boundPet=pet
      pet.on('move',layout);pet.on('resize',layout);pet.on('hide',hide);pet.on('minimize',hide);pet.on('show',layout)
      pet.webContents.on('did-start-loading',()=>{state=null;hide()})
      pet.webContents.on('render-process-gone',()=>{state=null;hide()})
      pet.on('closed',()=>{state=null;connector?.destroy();for(const w of Object.values(windows))if(!w.isDestroyed())w.destroy()})
    }
    const b=pet.getBounds(), sx=b.width/state.viewport.width,sy=b.height/state.viewport.height
    const a=state.anchor
    // Only visible model portion is protected; off-window model geometry is not desktop content.
    const x=Math.max(0,a.x),y=Math.max(0,a.y)
    const anchor={x:b.x+x*sx,y:b.y+y*sy,width:Math.max(1,Math.min(state.viewport.width,a.x+a.width)-x)*sx,height:Math.max(1,Math.min(state.viewport.height,a.y+a.height)-y)*sy}
    const validOutline=Array.isArray(state.outline)&&state.outline.length&&state.outline.length<=16&&state.outline.every(r=>[r.x,r.y,r.width,r.height].every(Number.isFinite)&&r.width>0&&r.height>0&&r.x>=-8&&r.y>=-8&&r.x+r.width<=state!.viewport.width+8&&r.y+r.height<=state!.viewport.height+8)
    const outline=validOutline?state.outline!.map(r=>({x:b.x+r.x*sx,y:b.y+r.y*sy,width:r.width*sx,height:r.height*sy})):[]
    const work=screen.getDisplayMatching(b).workArea
    const rawAnchor={x:b.x+a.x*sx,y:b.y+a.y*sy,width:a.width*sx,height:a.height*sy}
    const occupied:UiRect[]=[]
    for(const kind of kinds){
      const content=kind==='speech' ? (state.speech.visible&&state.speech.text.trim()?state.speech:null) : state[kind]
      if(!content){
        const win=windows[kind]
        win?.hide()
        if(kind==='speech'){
          connector?.hide()
          currentSpeechId=undefined
          // 隐藏窗口不会卸载 Vue。撤回时同时清除已显示文字并中止旧的逐字任务。
          if(win && ready.has(kind) && delivered[kind]){
            delete delivered[kind]
            delete measuredKey[kind]
            win.webContents.send('detached:state',{key:state.key,speech:{...state.speech,visible:false,text:'',sources:[]},results:null})
          }
        }
        continue
      }
      const w=ensure(kind)
      if(!ready.has(kind))continue
      const payload={key:state.key,speech:{...state.speech},results:state.results,sources:state.sources,
        songClips:kind==='songClips'?state.songClips:undefined}
      const p=kind==='speech'?placeReplyPanel(anchor,rawAnchor,work,sizes.speech,state.speech,state.gap,outline,occupied)
        :kind==='songClips'?placeSongClips(anchor,work,sizes[kind],state[kind]!.offsetX,state[kind]!.offsetY,occupied)
        :placeResultPanel(anchor,work,sizes[kind],state[kind]!,state.gap,outline,occupied)
      if(kind==='speech'){
        const space=replySpace(anchor,rawAnchor,work,state.speech,state.gap,outline)
        payload.speech.width=space.width
        payload.speech.availableHeight=space.height
        Object.assign(payload.speech,p?replyPointer(anchor,rawAnchor,p,space,state.speech):{tailSide:space.tailSide})
      }
      const continuing=kind==='speech' && !!currentSpeechId && currentSpeechId===state.speech.id
      if(kind==='speech')currentSpeechId=state.speech.id
      const serialized=JSON.stringify(payload)
      if(delivered[kind]!==serialized){
        delivered[kind]=serialized
        w.webContents.send('detached:state',payload)
      }
      if(measuredKey[kind]!==state.key){
        // 流式追加仍在同一气泡内。等新尺寸到达前保持已显示的窗口，避免每句话闪烁。
        if(!continuing){w.hide();if(kind==='speech')connector?.hide()}
        continue
      }
      if(!p){w.hide();if(kind==='speech')connector?.hide();continue}
      occupied.push(p)
      const old=w.getBounds()
      if(old.x!==p.x||old.y!==p.y||old.width!==p.width||old.height!==p.height)w.setBounds(p)
      if(!w.isVisible())w.showInactive()
      if(kind==='speech'){const line=drawLine(anchor,p);if(line)occupied.push(line)}
    }
  }
  ipcMain.handle('detached:geometry',()=>{
    const pet=getPet();if(!pet||pet.isDestroyed()||!state)return null
    const b=pet.getBounds(),sx=b.width/state.viewport.width,sy=b.height/state.viewport.height,a=state.anchor
    const x=Math.max(0,a.x),y=Math.max(0,a.y)
    return {replyBounds:windows.speech?.isVisible()?windows.speech.getBounds():null,rawAnchor:{x:b.x+a.x*sx,y:b.y+a.y*sy,width:a.width*sx,height:a.height*sy},
      anchor:{x:b.x+x*sx,y:b.y+y*sy,width:Math.max(1,Math.min(state.viewport.width,a.x+a.width)-x)*sx,height:Math.max(1,Math.min(state.viewport.height,a.y+a.height)-y)*sy},
      outline:(state.outline??[]).map(r=>({x:b.x+r.x*sx,y:b.y+r.y*sy,width:r.width*sx,height:r.height*sy})),
      work:screen.getDisplayMatching(b).workArea,
      songClipsBounds:windows.songClips?.isVisible()?windows.songClips.getBounds():null}
  })
  ipcMain.on('detached:publish',(e,s:DetachedState)=>{
    if(e.sender!==getPet()?.webContents)return
    if(!s||!s.viewport||![s.viewport.width,s.viewport.height,s.anchor?.x,s.anchor?.y,s.anchor?.width,s.anchor?.height].every(Number.isFinite)||s.viewport.width<=0||s.viewport.height<=0)return
    state=s;layout()
  })
  ipcMain.on('detached:ready',(e)=>{if(e.sender===connector?.webContents){lineReady=true;layout();return}const kind=senderKind(e.sender.id);if(!kind)return;ready.add(kind);delete delivered[kind];layout()})
  ipcMain.on('detached:size',(e,s:{width:number;height:number;key:string})=>{
    const kind=senderKind(e.sender.id);if(!kind||![s?.width,s?.height].every(Number.isFinite))return
    if(s.key!==state?.key)return
    const next={width:Math.max(100,Math.min(1024,Math.ceil(s.width))),height:Math.max(40,Math.min(1000,Math.ceil(s.height)))}
    if(measuredKey[kind]===s.key&&sizes[kind].width===next.width&&sizes[kind].height===next.height)return
    measuredKey[kind]=s.key
    sizes[kind]=next;layout()
  })
  ipcMain.on('detached:action',(e,a:DetachedAction)=>{
    const kind=senderKind(e.sender.id)
    if(!kind||!state||a?.kind!==kind||a.key!==state.key)return
    if(a.action && !['pick','open_official','client_play','client_pause','client_resume','client_like','client_unlike','previous','next','shuffle','save_queue','queue_loop','shuffle_loop','music_connect','music_library'].includes(a.action))return
    const recovery=a.action==='music_connect'?'connect':a.action==='music_library'?'library':null
    if(recovery&&(kind!=='results'||state.results?.musicNotice?.recovery!==recovery))return
    const mode=a.action==='queue_loop'||a.action==='shuffle_loop'
    const control=mode||a.action==='client_pause'||a.action==='client_resume'||a.action==='client_like'||a.action==='client_unlike'
    if(control&&(kind!=='results'||!state.results?.playback))return
    if(mode&&!state.results?.playback?.playlist_id)return
    const queueAction=a.action==='previous'||a.action==='next'||a.action==='shuffle'||a.action==='save_queue'
    if(queueAction&&(kind!=='results'||state.results?.kind!=='song'||!state.results.items.length))return
    if((kind==='sources'||kind==='songClips')&&a.action&&a.action!=='pick')return
    if(!a.dismiss&&!control&&!queueAction&&!recovery&&(kind==='speech'||!Number.isInteger(a.index)||a.index!<0||a.index!>=(state[kind]?.items.length??0)))return
    getPet()?.webContents.send('detached:action',a)
  })
  screen.on('display-metrics-changed',layout)
  screen.on('display-added',layout)
  screen.on('display-removed',layout)
}
