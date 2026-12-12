import type { VisionAttentionFrame } from '../../../shared/engine-protocol'

/** 已验证本地观察的短期几何目标；不存图像、不推断人的情绪。 */
export class CameraAttention {
  private frame:VisionAttentionFrame|null=null
  private stopped=new Set<string>()
  private newest=0
  private sequences=new Map<string,number>()
  accept(f:VisionAttentionFrame,role:string,revision:number,now=Date.now()):boolean {
    if(f.character_id!==role||f.character_revision!==revision||typeof f.observation_id!=='string'||!f.observation_id||
      !Number.isSafeInteger(f.sequence)||f.sequence<0||!Number.isFinite(f.sent_ms)||!Number.isFinite(f.valid_until_ms)||
      f.sent_ms>now+250||f.valid_until_ms<now||f.valid_until_ms-f.sent_ms>2000||f.valid_until_ms<f.sent_ms)return false
    if(!['sample','lost','end'].includes(f.state)||f.sequence<=(this.sequences.get(f.observation_id)??-1)||f.sent_ms<this.newest)return false
    if(f.state==='sample'&&(!Number.isFinite(f.x)||!Number.isFinite(f.y)||!Number.isFinite(f.confidence)||Number(f.confidence)<.5||Number(f.confidence)>1))return false
    this.sequences.set(f.observation_id,f.sequence)
    if(this.sequences.size>64)this.sequences.delete(this.sequences.keys().next().value!)
    this.newest=f.sent_ms
    if(f.state==='lost'){
      if(this.frame?.observation_id===f.observation_id)this.frame=null
      return true
    }
    if(f.state==='end'){
      this.stopped.add(f.observation_id)
      if(this.stopped.size>64)this.stopped.delete(this.stopped.values().next().value!)
      if(this.frame?.observation_id===f.observation_id)this.frame=null
      return true
    }
    if(this.stopped.has(f.observation_id))return false
    this.frame={...f,x:Math.max(-1,Math.min(1,f.x!)),y:Math.max(-1,Math.min(1,f.y!))}
    return true
  }
  target(now=Date.now()):[number,number]|null {
    if(!this.frame||this.frame.valid_until_ms<now)return null
    return [this.frame.x!,this.frame.y!]
  }
  clear(){this.frame=null;this.newest=0;this.stopped.clear();this.sequences.clear()}
}
