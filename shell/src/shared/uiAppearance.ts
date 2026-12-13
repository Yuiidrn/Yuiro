/** 有界的显示偏好；旧宽度/透明度/位置键继续由原 composable 管理。 */
export type PaletteChoice='auto'|'cream'|'lily'|'forest'|'butter'|'pearl'
export const UI_APPEARANCE_DEFAULTS = {
  skin:'auto' as PaletteChoice,roleSkins:{} as Partial<Record<'hotaru'|'hiyori',PaletteChoice>>,theme:'light' as 'light'|'dark'|'auto', gap:12, speechSide:'top' as 'top'|'left'|'right',
  speech:{fontSize:15,lineHeight:1.55,maxHeight:400,radius:16,padding:14,comic:true,delivery:'type' as 'type'|'instant',speed:26,bubbleStyle:'soft' as 'soft'|'ink',ornaments:true,ornamentAlpha:.85,tail:10,roundedTail:true,edgeAvoidance:false,headAnchored:true,anchorY:.14,border:0,
    mode:'bubble' as 'bubble'|'line',font:'system' as 'system'|'serif'|'hand'|'mono',weight:400,tracking:0,align:'left' as 'left'|'center'|'right',paragraphGap:.55,customInk:false,ink:'#ffffff',shadowColor:'#000000',shadowSize:1.5,lineColor:'#ffffff',lineWidth:1.2,lineRise:40,lineBend:.25,calibratedMouth:true,mouthX:.7,mouthY:.16},
  island:{size:44,gap:60,distance:50,alpha:.66,radius:50,offsetY:0,duration:280},
  results:{fontSize:12,lineHeight:1.5,maxHeight:420,radius:16,padding:12,compact:false,
    stackPlayers:false,showAvailableNote:true,showOfficialPage:true,seconds:20},
  source:{independent:false,width:280,fontSize:12,maxHeight:380,summaryLines:3,showDate:true,seconds:40},
}
export type UiAppearance=typeof UI_APPEARANCE_DEFAULTS
export type PanelKind='speech'|'music'|'source'
const obj=(v:unknown):Record<string,unknown>=>v&&typeof v==='object'&&!Array.isArray(v)?v as Record<string,unknown>:{}
const n=(v:unknown,def:number,lo:number,hi:number)=>typeof v==='number'&&Number.isFinite(v)?Math.max(lo,Math.min(hi,v)):def
const b=(v:unknown,def:boolean)=>typeof v==='boolean'?v:def
const color=(v:unknown,def:string)=>typeof v==='string'&&/^#[0-9a-f]{6}$/i.test(v)?v:def
function paletteChoice(input:unknown):PaletteChoice {
  return input==='pearl'||input==='forest'||input==='butter'||input==='cream'||input==='lily'?input:'auto'
}
export function normalizeUiAppearance(value:unknown):UiAppearance {
  const p=obj(value),s=obj(p.speech),r=obj(p.results),q=obj(p.source),i=obj(p.island),d=UI_APPEARANCE_DEFAULTS
  const saved=obj(p.roleSkins)
  const roleSkins:UiAppearance['roleSkins']={}
  for(const id of ['hotaru','hiyori'] as const){
    if(saved[id]!==undefined)roleSkins[id]=paletteChoice(saved[id])
  }
  // 迁移早期隐藏的 48px 和上一版默认的 22px。新版允许再次手调回 22px。
  const legacyTail = s.delivery===undefined && s.tail===48 && s.comic===false
  return {
    skin:paletteChoice(p.skin),roleSkins,theme:p.theme==='auto'||p.theme==='dark'?p.theme:'light',gap:n(p.gap,d.gap,4,48),speechSide:p.speechSide==='left'||p.speechSide==='right'?p.speechSide:d.speechSide,
    speech:{fontSize:n(s.fontSize,15,10,36),lineHeight:n(s.lineHeight,1.55,1,2.5),maxHeight:n(s.maxHeight,400,80,900),radius:n(s.radius,16,0,100),padding:n(s.padding,14,4,48),comic:legacyTail || b(s.comic,true),delivery:s.delivery==='instant'?'instant':'type',speed:Math.round(n(s.speed,26,8,60)),bubbleStyle:s.bubbleStyle==='ink'?'ink':'soft',ornaments:b(s.ornaments,true),ornamentAlpha:n(s.ornamentAlpha,d.speech.ornamentAlpha,0,1),tail:legacyTail || (!s.roundedTail && s.tail===22) ? d.speech.tail : n(s.tail,d.speech.tail,0,120),roundedTail:true,edgeAvoidance:b(s.edgeAvoidance,false),headAnchored:b(s.headAnchored,true),anchorY:n(s.anchorY,.14,-.8,1.2),border:n(s.border,0,0,4),
      mode:s.mode==='line'?'line':'bubble',font:s.font==='serif'||s.font==='hand'||s.font==='mono'?s.font:'system',weight:n(s.weight,400,300,800),tracking:n(s.tracking,0,-.5,6),align:s.align==='center'||s.align==='right'?s.align:'left',paragraphGap:n(s.paragraphGap,.55,.1,2),customInk:b(s.customInk,false),ink:color(s.ink,'#ffffff'),shadowColor:color(s.shadowColor,'#000000'),shadowSize:n(s.shadowSize,1.5,0,5),lineColor:color(s.lineColor,'#ffffff'),lineWidth:n(s.lineWidth,1.2,.5,4),lineRise:n(s.lineRise,40,0,240),lineBend:n(s.lineBend,.25,0,.8),calibratedMouth:b(s.calibratedMouth,true),mouthX:n(s.mouthX,.7,.5,.95),mouthY:n(s.mouthY,.16,.02,.4)},
    island:{size:n(i.size,44,28,80),gap:n(i.gap,60,32,120),distance:n(i.distance,50,12,180),alpha:n(i.alpha,.66,.05,1),radius:n(i.radius,50,0,50),offsetY:n(i.offsetY,0,-200,200),duration:n(i.duration,280,0,600)},
    results:{fontSize:n(r.fontSize,12,11,20),lineHeight:n(r.lineHeight,1.5,1.2,2),maxHeight:n(r.maxHeight,420,160,440),radius:n(r.radius,16,0,32),padding:n(r.padding,12,8,24),compact:b(r.compact,false),stackPlayers:b(r.stackPlayers,false),showAvailableNote:b(r.showAvailableNote,true),showOfficialPage:b(r.showOfficialPage,true),seconds:n(r.seconds,20,0,120)},
    source:{independent:b(q.independent,false),width:n(q.width,280,160,420),fontSize:n(q.fontSize,12,11,20),maxHeight:n(q.maxHeight,380,160,440),summaryLines:Math.round(n(q.summaryLines,3,1,8)),showDate:b(q.showDate,true),seconds:n(q.seconds,40,0,120)},
  }
}
// 配色可以手选，角色纹样始终跟随实际角色。
export function roleSkin(role:string){return role==='hotaru'?'lily':'cream'}
// 旧版手选色保留为初值；后续修改仅写入对应角色。
export function selectedPalette(p:UiAppearance,skin:'cream'|'lily'){
  return p.roleSkins[skin==='lily'?'hotaru':'hiyori'] ?? p.skin
}
export function resolvePalette(choice:UiAppearance['skin'],skin:'cream'|'lily'){
  return choice==='auto' ? (skin==='lily'?'pearl':'butter') : choice
}
const palettes={
  pearl:{
    light:{rgb:'255, 255, 255',text:'#333740',accent:'#505967',border:'#d2d6dd',highlight:'#8891a1',wash:'#f0f2f5'},
    dark:{rgb:'36, 39, 46',text:'#f8f9fc',accent:'#d6dce6',border:'#767c86',highlight:'#b5bdcc',wash:'#373c46'},
  },
  forest:{
    light:{rgb:'255, 255, 255',text:'#35434c',accent:'#506e62',border:'#a9bbba',highlight:'#93aaa1',wash:'#e7efea'},
    dark:{rgb:'29, 35, 43',text:'#f2e7d6',accent:'#b8cdc4',border:'#73888c',highlight:'#bad3c5',wash:'#2b3939'},
  },
  butter:{
    light:{rgb:'255, 252, 245',text:'#29221c',accent:'#8a5a12',border:'#cbb78e',highlight:'#e09a3e',wash:'#faf0dd'},
    dark:{rgb:'36, 32, 29',text:'#f2e7d6',accent:'#edc48b',border:'#79644b',highlight:'#dbac73',wash:'#403427'},
  },
  lily:{
    light:{rgb:'255, 255, 255',text:'#2b2c42',accent:'#6259ac',border:'#c0c2e9',highlight:'#829bc9',wash:'#edf0ff'},
    dark:{rgb:'34, 35, 57',text:'#f3f2ff',accent:'#c4c5ff',border:'#7779a6',highlight:'#a4d1e4',wash:'#373754'},
  },
  cream:{
    light:{rgb:'255, 255, 255',text:'#492f40',accent:'#b33860',border:'#f1b5c4',highlight:'#309ebf',wash:'#ffedf2'},
    dark:{rgb:'48, 32, 44',text:'#ffecf4',accent:'#ffadc4',border:'#a76b87',highlight:'#83dcee',wash:'#472f41'},
  },
}
export function dockAppearance(choice:UiAppearance['skin'],skin:'cream'|'lily',theme:string){
  const palette=resolvePalette(choice,skin)
  const c=palettes[palette][theme==='dark'?'dark':'light']
  return {'--chat-paper':c.rgb,'--chat-text':c.text,'--chat-accent':c.accent,
    '--chat-border':c.border,'--chat-highlight':c.highlight,'--chat-wash':c.wash}
}
export function panelAppearance(p:UiAppearance,kind:PanelKind,petTheme:string,skin:'cream'|'lily'='cream'):Record<string,string> {
  const dark=p.theme==='dark'||(p.theme==='auto'&&petTheme==='dark')
  const base=kind==='speech'?p.speech:p.results
  const font=kind==='source'&&p.source.independent?p.source.fontSize:base.fontSize
  const height=kind==='source'&&p.source.independent?p.source.maxHeight:base.maxHeight
  const c=palettes[resolvePalette(selectedPalette(p,skin),skin)][dark?'dark':'light']
  return {'--panel-rgb':c.rgb,'--panel-text':c.text,'--panel-accent':c.accent,
    '--panel-border':c.border,'--panel-highlight':c.highlight,'--panel-wash':c.wash,
    '--panel-font':`${font}px`,'--panel-line':String(base.lineHeight),'--panel-height':`${height}px`,
    '--panel-radius':`${base.radius}px`,'--panel-padding':`${base.padding}px`,
    '--panel-row':p.results.compact?'2px':'6px','--source-lines':String(p.source.summaryLines)}
}
