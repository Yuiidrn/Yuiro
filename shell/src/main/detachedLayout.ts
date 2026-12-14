import type { UiRect, DetachedState } from '../shared/detachedUi'
export function overlaps(a: UiRect, b: UiRect): boolean {
  return a.x < b.x+b.width && a.x+a.width > b.x && a.y < b.y+b.height && a.y+a.height > b.y
}
/** 演出列表默认靠模型右侧，允许通过横向偏移手动调整。 */
export function placeSongClips(
  anchor: UiRect, work: UiRect, size: {width:number;height:number},
  offsetX: number, offsetY: number, occupied: UiRect[],
): UiRect | null {
  const edge = 8, gap = 12
  const width = Math.ceil(size.width), height = Math.ceil(size.height)
  const minX = work.x + edge
  const maxX = work.x + work.width - edge - width
  const minY = work.y + edge
  const maxY = work.y + work.height - edge - height
  if (maxX < minX || maxY < minY) return null
  const dx = Number.isFinite(offsetX) ? Math.max(-400, Math.min(160, offsetX)) : 0
  const dy = Number.isFinite(offsetY) ? Math.max(-240, Math.min(240, offsetY)) : 0
  const x = Math.max(minX, Math.min(maxX, Math.round(anchor.x + anchor.width + gap + dx)))
  const ys = [anchor.y + dy, ...occupied.flatMap(r => [r.y + r.height + gap, r.y - height - gap])]
  for (const y of ys) {
    const rect = {x, y: Math.min(maxY, Math.max(minY, Math.round(y))), width, height}
    if (!occupied.some(r => overlaps(r, rect))) return rect
  }
  return null
}
/** All coordinates are Electron screen DIP, including negative-origin displays. */
export function placeDetached(anchor: UiRect, work: UiRect, size: {width:number;height:number}, side: 'left'|'right', ox=0, oy=0, occupied: UiRect[]=[], requestedGap=12,protectedRects:UiRect[]=[anchor]): UiRect | null {
  const gap=Number.isFinite(requestedGap)?Math.max(4,Math.min(48,requestedGap)):12, edge=8
  const width=Math.min(size.width,work.width-edge*2), height=Math.min(size.height,work.height-edge*2)
  const clampX=(x:number)=>Math.round(Math.max(work.x+edge,Math.min(x,work.x+work.width-width-edge)))
  const clampY=(y:number)=>Math.round(Math.max(work.y+edge,Math.min(y,work.y+work.height-height-edge)))
  const left=anchor.x-width-gap, right=anchor.x+anchor.width+gap
  const top=anchor.y-height-gap, bottom=anchor.y+anchor.height+gap
  const y=anchor.y+anchor.height*.14+oy
  const candidates = side==='left' ? [[left+ox,y],[right+ox,y]] : [[right+ox,y],[left+ox,y]]
  candidates.push([anchor.x+ox,top+oy],[anchor.x+ox,bottom+oy])
  // If both windows need the same side, stack without covering the character.
  for(const r of occupied) candidates.push([r.x,r.y+r.height+gap],[r.x,r.y-height-gap])
  // Three panels can exhaust the preferred sides. Search obstacle boundaries
  // before hiding: a free corner may still exist on the same work area.
  const xs=[left+ox,right+ox,work.x+edge,work.x+work.width-width-edge]
  const ys=[y,top+oy,bottom+oy,work.y+edge,work.y+work.height-height-edge]
  for(const r of occupied){xs.push(r.x-width-gap,r.x+r.width+gap);ys.push(r.y-height-gap,r.y+r.height+gap)}
  const extra:number[][]=[]
  for(const x of xs)for(const cy of ys)extra.push([x,cy])
  const distance=([x,y]:number[])=>Math.hypot(clampX(x)+width/2-anchor.x-anchor.width/2,clampY(y)+height/2-anchor.y-anchor.height/2)
  extra.sort((a,b)=>distance(a)-distance(b))
  candidates.push(...extra)
  for(const [x,y] of candidates){
    const r={x:clampX(x),y:clampY(y),width:Math.round(width),height:Math.round(height)}
    if(!protectedRects.some(o=>overlaps(r,o)) && !occupied.some(o=>overlaps(r,o)))return r
  }
  // Never fall back to covering the model on unusually small displays.
  return null
}

/** 固定锚点模式：不裁剪、不换侧、不根据轮廓/工作区改位置。 */
export function placeFixedReply(anchor:UiRect,size:{width:number;height:number},side:'left'|'right'='right',ox=0,oy=0,gap=12):UiRect {
  return {x:Math.round((side==='left'?anchor.x-size.width-gap:anchor.x+anchor.width+gap)+ox),
    y:Math.round(anchor.y+anchor.height*.14+oy),width:Math.ceil(size.width),height:Math.ceil(size.height)}
}

type Speech = DetachedState['speech']
const clamp = (value:number, lo:number, hi:number) => Math.max(lo, Math.min(hi, value))

/**
 * 先按可见头顶和可用高度选方向，逐字增加的实际宽高不参与选边。
 * 头顶空间足够时向上生长，达到上边界后在框内滚动。空间过小时退到脸侧。
 * 返回的宽度含侧尖，给独立窗口和缩略预览同一套排版约束。
 */
export function replySpace(anchor:UiRect, raw:UiRect, work:UiRect, s:Speech, gap=12, outline:UiRect[]=[]) {
  const left=work.x+8, right=work.x+work.width-8, upper=work.y+8, lower=work.y+work.height-8
  const requested=s.side??'right'
  const automatic=requested==='top'||!!s.edgeAvoidance
  const bands=outline.length ? outline : [anchor]
  const crown=Math.min(...bands.map(r=>r.y))
  const head=raw.y+raw.height*(s.headY??s.anchorY??.22)
  const face=bands.filter(r=>r.y<=head && r.y+r.height>=crown)
  const faceCenter=face.length ? (Math.min(...face.map(r=>r.x))+Math.max(...face.map(r=>r.x+r.width)))/2 : raw.x+raw.width/2
  const tail=Math.min(120,Math.max(0,s.tailLength??0))
  if(requested==='top' && !s.line){
    // 手动微调以头顶为原点。上移到屏幕边缘时保留可读高度，横向贴边时只平移。
    const minHeight=Math.min(s.maxHeight??Infinity,90+tail)
    const base=Math.floor(crown-gap)
    if(Math.min(lower,base+Math.max(0,s.offsetY))-upper>=minHeight){
      const tip=clamp(base+Math.round(s.offsetY),upper+minHeight,lower)
      return {tailSide:'bottom' as const, x:faceCenter+s.offsetX, y:tip,
        width:Math.min(s.width,right-left), height:tip-upper, automatic:true}
    }
  }
  const horizontal=automatic ? bands : [raw]
  const lhs=Math.min(...horizontal.map(r=>r.x))-gap+(automatic?Math.min(s.offsetX,gap-2):s.offsetX)
  const rhs=Math.max(...horizontal.map(r=>r.x+r.width))+gap+(automatic?Math.max(s.offsetX,2-gap):s.offsetX)
  const width=Math.min(right-left,s.width+tail)
  const preferLeft=requested==='left'
  const spaceLeft=lhs-left, spaceRight=right-rhs
  const onLeft=automatic && (preferLeft?spaceLeft:spaceRight)<width
    ? spaceLeft>spaceRight : preferLeft
  const available=onLeft?spaceLeft:spaceRight
  return {
    tailSide:onLeft?'right' as const:'left' as const,
    x:onLeft?lhs:rhs, y:head+s.offsetY,
    width:automatic ? Math.floor(Math.min(width,Math.max(100,available))) : width,
    height:lower-upper, automatic,
  }
}

/** 尖角基于最终落点计算，避免首帧或跨屏时沿用上一次窗口位置。 */
export function replyPointer(anchor:UiRect, raw:UiRect, p:UiRect, space:ReturnType<typeof replySpace>, s:Speech) {
  if(!s.line && s.side==='top' && space.tailSide==='bottom')return {tailSide:space.tailSide,tipY:undefined}
  const tailSide=p.x+p.width/2<anchor.x+anchor.width/2?'right' as const:'left' as const
  return {tailSide,tipY:s.headY===undefined ? undefined : Math.round(raw.y+raw.height*s.headY-p.y)}
}

/** 正式窗口和设置预览共用同一定位算法。 */
export function placeReplyPanel(anchor:UiRect,rawAnchor:UiRect,work:UiRect,size:{width:number;height:number},s:DetachedState['speech'],gap=12,outline:UiRect[]=[],occupied:UiRect[]=[]):UiRect|null {
  if(!s.line && (s.side==='top'||s.tailLength!==undefined)){
    const area=replySpace(anchor,rawAnchor,work,s,gap,outline)
    const width=Math.min(Math.ceil(size.width),area.width)
    const height=Math.min(Math.ceil(size.height),area.height)
    const isTop=area.tailSide==='bottom'
    const x=area.x-(isTop?width/2:area.tailSide==='right'?width:0)
    const y=area.y-(isTop?height:Number.isFinite(s.headY)?Math.min(64,height*.56):0)
    const bounds={
      x:Math.round(area.automatic?clamp(x,work.x+8,work.x+work.width-8-width):x),
      y:Math.round(area.automatic?clamp(y,work.y+8,work.y+work.height-8-height):y),
      width,height,
    }
    // 只有显式下移的头顶气泡可进入头发区域。自动换侧仍需避开角色。
    if(area.automatic && !(isTop && s.offsetY>0) && (outline.length?outline:[anchor]).some(r=>overlaps(bounds,r)))return null
    return occupied.some(r=>overlaps(bounds,r)) ? null : bounds
  }
  const side=s.side==='left'?'left':'right'
  const offset=(a:UiRect,fixed:boolean)=>s.line?a.height*(s.line.mouthY-.14)-(s.line.rise??40)-s.line.fontSize*1.25-8:
    Number.isFinite(s.headY)?a.height*(s.headY!-.14)-(fixed?0:Math.min(size.height*.8,180)):a.height*((s.anchorY??.14)-.14)
  if(s.edgeAvoidance===false)return placeFixedReply(rawAnchor,size,side,s.offsetX,s.offsetY+offset(rawAnchor,true),gap)
  const oy=s.offsetY+offset(anchor,false)
  let target=anchor
  if(outline.length){
    const top=anchor.y+anchor.height*.14+oy,bands=outline.filter(r=>r.y<top+size.height&&r.y+r.height>top)
    if(bands.length){const left=Math.min(...bands.map(r=>r.x)),right=Math.max(...bands.map(r=>r.x+r.width));target={...anchor,x:left,width:right-left}}
  }
  return placeDetached(target,work,size,side,s.offsetX,oy,occupied,gap,outline.length?outline:[anchor])
}

export function placeResultPanel(anchor: UiRect, work: UiRect, size: {width: number; height: number},
  card: NonNullable<DetachedState['results']>, gap = 12, outline: UiRect[] = [], occupied: UiRect[] = []): UiRect | null {
  const top = anchor.y + anchor.height * .14 + card.offsetY
  const height = Math.min(size.height, work.height - 16)
  const visibleTop = Math.max(work.y + 8, Math.min(top, work.y + work.height - height - 8))
  const bands = outline.filter(r => r.y < visibleTop + height && r.y + r.height > visibleTop)
  const left = bands.length ? Math.min(...bands.map(r => r.x)) : anchor.x
  const right = bands.length ? Math.max(...bands.map(r => r.x + r.width)) : anchor.x + anchor.width
  const towardsModel = card.side === 'left' ? card.offsetX : -card.offsetX
  const clearance = Math.max(4, Math.min(48, gap))
  const offsetX = Math.min(towardsModel, clearance - 4) * (card.side === 'left' ? 1 : -1)
  return placeDetached({...anchor, x:left, width:right-left}, work, size, card.side, offsetX,
    card.offsetY, occupied, clearance, outline.length ? outline : [anchor])
}
