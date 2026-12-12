/** 资源分类只描述可识别语义，未知文件保留待分类，不臆造含义。 */
export function resourceCategory(slot:string):string{
  if(['greet','nod','look'].includes(slot))return '招呼与回应'
  if(['happy','playful','celebrate','sing','laughing','smile','sparkling','determined','singing'].includes(slot))return '愉快与庆祝'
  if(['thinking','question','questioning','puzzled','check','serious'].includes(slot))return '思考与关注'
  if(['comfort','shy','affection'].includes(slot))return '陪伴与含蓄'
  if(['cry','tearful','tearful_smile','sobbing','downcast','nervous','pale','panic','dizzy','shadow','deny','bored'].includes(slot))return '强情绪与戏剧表达'
  if(['sad','angry','surprise','surprised'].includes(slot))return '情绪变化'
  if(['idle','neutral'].includes(slot))return '日常待机'
  return '待分类'
}
export function resourceLabel(file:string,slot:string):string{
  const name=file.split('/').at(-1)?.replace(/\.(motion3|exp3)\.json$/,'')||file
  const tears:Record<string,string>={cry:'落泪',tearful:'泪光',tearful_smile:'含泪微笑',sobbing:'哭出声'}
  return `${tears[slot]??resourceCategory(slot)} · ${name}`
}
