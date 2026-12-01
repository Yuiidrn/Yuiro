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

/** 正式窗口和设置预览共用同一定位算法。 */
export function placeReplyPanel(anchor:UiRect,rawAnchor:UiRect,work:UiRect,size:{width:number;height:number},s:DetachedState['speech'],gap=12,outline:UiRect[]=[],occupied:UiRect[]=[]):UiRect|null {
  const offset=(a:UiRect,fixed:boolean)=>s.line?a.height*(s.line.mouthY-.14)-(s.line.rise??40)-s.line.fontSize*1.25-8:
    Number.isFinite(s.headY)?a.height*(s.headY!-.14)-(fixed?0:Math.min(size.height*.8,180)):a.height*((s.anchorY??.14)-.14)
  if(s.edgeAvoidance===false)return placeFixedReply(rawAnchor,size,s.side??'right',s.offsetX,s.offsetY+offset(rawAnchor,true),gap)
  const oy=s.offsetY+offset(anchor,false)
  let target=anchor
  if(outline.length){
    const top=anchor.y+anchor.height*.14+oy,bands=outline.filter(r=>r.y<top+size.height&&r.y+r.height>top)
    if(bands.length){const left=Math.min(...bands.map(r=>r.x)),right=Math.max(...bands.map(r=>r.x+r.width));target={...anchor,x:left,width:right-left}}
  }
  return placeDetached(target,work,size,s.side??'right',s.offsetX,oy,occupied,gap,outline.length?outline:[anchor])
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
