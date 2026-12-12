import type { Live2DManifest,MotionSlot } from '@shared'
import { resolveShortMotion } from './avatarSlots'

export type PerformanceScene='listening'|'speech'|'reply'|'agent'
export interface PerformanceDecision {
  scene:PerformanceScene;slot:string;reason:string;
  motion:{group:string;index:number;durationMs:number}|null
}

/** 不剪素材、不调整播放速度；同一真实槽位按不同场景预算稳定筛选。 */
export function decidePerformance(manifest:Live2DManifest|null,slot:MotionSlot|'',scene:PerformanceScene,
  maxMs:number,gate:string=''):PerformanceDecision {
  const result:PerformanceDecision={scene,slot,reason:gate,motion:null}
  if(gate)return result
  if(!slot){result.reason='no-semantic-motion';return result}
  if(!manifest){result.reason='manifest-not-ready';return result}
  const candidates=manifest.index.motion[slot]??[]
  if(!candidates.length){result.reason='slot-missing';return result}
  const known=candidates.map(c=>manifest.motions.find(m=>m.group===c.group&&m.index===c.index))
  if(!known.some(m=>m&&m.durationMs>0)){result.reason='duration-unknown';return result}
  const pick=resolveShortMotion(manifest,slot,maxMs)
  if(!pick){result.reason='over-scene-budget';return result}
  result.motion=pick;result.reason='selected-full-clip';return result
}

/** 仅迁移已确认语义，不给没有nod/comfort资源的角色猜动作。 */
export function replyMotionSlot(expression:string):MotionSlot|'' {
  const slots:Record<string,MotionSlot>={happy:'celebrate',surprised:'surprise',thinking:'thinking',sad:'downcast',angry:'angry',
    cry:'cry',tearful:'tearful',tearful_smile:'tearful',sobbing:'cry',nervous:'nervous',laughing:'smile',panic:'surprise',puzzled:'question',questioning:'question',determined:'celebrate'}
  return slots[expression]??(expression===''?'nod':'')
}
