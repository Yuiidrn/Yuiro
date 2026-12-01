import type { Live2DManifest } from '@shared'
export interface SongCue {at:number;text?:string;translation?:string;motion?:string;index?:number;expression?:string}
export interface SongClip {id:string;title:string;start:number;end:number;volume:number;cues:string;cover?:string}
export function parseSongCues(text:string,manifest:Live2DManifest):SongCue[]{
  const rows=JSON.parse(text||'[]')
  if(!Array.isArray(rows)||rows.length>300)throw Error('时间轴最多300项')
  return rows.map((r:any)=>{
    if(!r||!Number.isFinite(r.at)||r.at<0||r.at>600)throw Error('at须为原歌曲的秒数')
    if(r.text!==undefined&&(typeof r.text!=='string'||r.text.length>500))throw Error('歌词过长或格式错误')
    if(r.translation!==undefined&&(typeof r.translation!=='string'||r.translation.length>500))throw Error('译文格式错误')
    if(r.motion!==undefined&&!manifest.motions.some(m=>m.group===r.motion&&m.index===r.index))throw Error('动作必须来自当前模型的真实组与索引')
    if(r.expression!==undefined&&r.expression!==''&&!manifest.expressions.some(e=>e.name===r.expression))throw Error('当前模型没有该表情')
    return {at:r.at,text:r.text,translation:r.translation,motion:r.motion,index:r.index,expression:r.expression}
  }).sort((a:SongCue,b:SongCue)=>a.at-b.at)
}
export function clipBounds(start:number,end:number,duration:number):void{
  if(![start,end,duration].every(Number.isFinite)||start<0||end<=start||end>duration||end-start>180)throw Error('片段须在音频范围内，长度不超过180秒')
}
/** 接管裁切起点前最近的歌词与演出，不把前奏中的所有动作补播一遍。 */
export function cuesAtStart(cues:SongCue[],start:number):SongCue[]{
  const result:SongCue[]=[]
  for(const key of ['text','motion','expression'] as const){
    const found=[...cues].reverse().find(c=>c.at<=start&&c[key]!==undefined)
    if(found&&!result.includes(found))result.push(found)
  }
  return result.sort((a,b)=>a.at-b.at)
}
