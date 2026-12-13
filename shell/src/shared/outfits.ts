/** 衣装是同一角色的视觉资源，不改变引擎角色、会话或配置。 */
export const HOTARU_OUTFITS=[
 '/live2d/Hotaru Shiomi/016_casual_spring_01/016_casual_spring_01.model3.json',
 '/live2d/Hotaru Shiomi/016_live_01/016_live_01.model3.json',
]
export type ReplyMotif = 'pins'|'jasmine'|'heart'
export function replyMotif(role:string,path:string):ReplyMotif {
  if(role!=='hotaru')return 'heart'
  // 演出模式还有标准和轻量两套模型。只传纹样名给回复窗口。
  return /(?:^|\/)016_live(?:-mode_live)?_01(?:_low)?\.model3\.json$/i.test(path) ? 'jasmine' : 'pins'
}
export function canWearOutfit(role:string,path:string,base:string):boolean{
 return path===base||(role==='hotaru'&&HOTARU_OUTFITS.includes(path))
}
export function outfitCompatible(base:{motions:{group:string;index:number;file:string}[];expressions:{name:string}[]},target:typeof base):boolean{
 return base.motions.every(m=>target.motions.some(t=>t.group===m.group&&t.index===m.index&&t.file.split('/').pop()===m.file.split('/').pop()))
   &&base.expressions.every(e=>target.expressions.some(t=>t.name===e.name))
}
