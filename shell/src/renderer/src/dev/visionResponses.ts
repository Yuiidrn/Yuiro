interface Attention {
  event:'return'|'wave'
  mode:'shadow'|'live'
  reason:string
}

interface Playback {
  intent_id:string
  phase:string
  reason?:string
  start_ms?:number
  voice_phase?:string
  voice_start_ms?:number
}

export interface VisionResponse extends Attention {
  at:number
  playback?:Playback
}

// 帧接口在裁决当帧给出本次动作 ID，之后的帧重复返回该动作的最新回执。
export function updateResponses(previous:VisionResponse[] | undefined, decision:Attention | undefined,
                                receipt:Playback | undefined, at:number):VisionResponse[] | undefined {
  if (decision) {
    const {event,mode,reason} = decision
    const entry = {event,mode,reason,at,playback:mode==='live' ? receipt : undefined}
    return [entry,...(previous ?? []).slice(0,4)]
  }
  const latest = previous?.[0]
  const last = latest?.playback
  if (!previous || !latest || !receipt || !last || receipt.intent_id !== last.intent_id) return previous
  if (receipt.phase === last.phase && receipt.reason === last.reason && receipt.start_ms === last.start_ms
      && receipt.voice_phase === last.voice_phase && receipt.voice_start_ms === last.voice_start_ms) return previous
  return [{...latest,playback:receipt},...previous.slice(1)]
}
