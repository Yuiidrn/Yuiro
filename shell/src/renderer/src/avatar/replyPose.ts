/** 回复专用头身轨道：不播随机idle，不写手臂/表情/口型/布料。
 * 仅在素材/高优先级均未占用时采样，换情绪由画布从实际帧平滑接入。
 * mouth来自真实播放口型；文字回复有轻微姿态，但不伪造语音节拍。
 */
export interface ReplyPoseStyle { character?:string; speaker?:'say'|'react'; reason?:string }
/** 已确认表达的短起势，不循环、不占用眉眼/嘴型；不是词级音频对齐。 */
export function replyBeat(slot:string,cueMs:number,style:ReplyPoseStyle={}):[number,number,number]{
  if(!Number.isFinite(cueMs)||cueMs<0)return [0,0,0]
  const concern=style.speaker==='react'&&/concern/.test(style.reason??'')
  const profiles:Record<string,[number,number,number]>={
    happy:[.3,-1.8,-.6],surprised:[-.4,2,.5],thinking:[1.1,.2,-1.2],
    shy:[-1.4,-.6,1.1],sad:[-.3,-1,-.3],angry:[.2,-1.2,-.4],
  }
  const target=concern?[.1,-.45,-.15]:profiles[slot]??[0,-1.2,0]
  const pace=style.character==='hotaru'?1.15:style.character==='hiyori'?.95:1
  const attack=750*pace,release=(slot==='shy'?1500:1100)*pace
  if(cueMs>=attack+release)return [0,0,0]
  const smooth=(p:number)=>p*p*p*(p*(p*6-15)+10)
  const weight=cueMs<attack?smooth(cueMs/attack):1-smooth((cueMs-attack)/release)
  return target.map(v=>v*weight) as [number,number,number]
}
export function replyPose(slot:string,elapsedMs:number,mouth:number,strength=1,cueElapsedMs=elapsedMs,style:ReplyPoseStyle={}):Record<string,number>{
  const profiles:Record<string,[number,number,number,number]>={
    happy:[0,3,-1,1],sad:[-3,-5,-2,.38],thinking:[4,1,-4,.6],
    shy:[-4,-2,3,.48],surprised:[0,5,0,1.1],angry:[1,-1,-2,.8],
  }
  // 只调节已有头身参数的节奏，不暗示角色具备额外动作素材。
  const concern=style.speaker==='react'&&/concern/.test(style.reason??'')
  const [x,y,z,energy]=concern?[.4,-.6,-.5,.32]:profiles[slot]??[0,1,0,.7]
  const hotaru=style.character==='hotaru',hiyori=style.character==='hiyori'
  const pace=hotaru?.82:hiyori?1.06:1
  const lateral=hotaru?.78:hiyori?1.05:1
  const t=Math.max(0,Number.isFinite(elapsedMs)?elapsedMs:0)/1000*pace
  const amount=Math.max(0,Math.min(1.5,Number.isFinite(strength)?strength:1))
  const voice=Math.max(0,Math.min(1,Number.isFinite(mouth)?mouth:0))
  const cue=Math.max(0,Number.isFinite(cueElapsedMs)?cueElapsedMs:0)
  const beat=replyBeat(slot,cue,style)
  const envelope=energy*amount
  // 慢周期错开，头部先行、躯干小幅跟随，长回复不在入场后定格。
  const turn=(Math.sin(t*1.13)*2.3+Math.sin(t*.47)*1.1)*envelope
  const tilt=Math.sin(t*.83)*1.5*envelope
  return {
    ParamAngleX:(x*amount+turn+beat[0]*amount)*lateral,
    ParamAngleY:y*amount+(Math.sin(t*1.41)*1.2-voice*.9)*envelope+beat[1]*amount,
    ParamAngleZ:(z*amount+tilt+beat[2]*amount)*lateral,
    ParamBodyAngleX:(x*.14+Math.sin(t*.73)*.85+beat[0]*.08)*amount*lateral,
    ParamBodyAngleZ:(z*.12+Math.sin(t*.59)*.55+beat[2]*.08)*amount*lateral,
  }
}
