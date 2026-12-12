import type { ListeningSample } from './listeningReaction'
import type { VisionAttentionFrame, VisionObjectFocus, VisionObjectUpdate } from '../../../shared/engine-protocol'

export type PreviewSide = 'left' | 'right' | 'moving'
interface Point { x:number; y:number }
interface MovingPoint extends Point {
  sequence:number; sampled:number; received:number
  vx:number; vy:number
}
interface Glance {
  origin: VisionObjectFocus | PreviewSide
  start: number
  dwell: number
  roll: number
  pitch: number
  point?:MovingPoint
  liftAt?:number
  returned?:boolean
  invalidated?:boolean
}

// 正值抬头，负值点头。只消费已有语义表演，不需要知道镜头前是谁。
const returnPitch: Record<string,number> = {
  smile:-1.8, celebrate:-2.6, greet:-2.1, question:1.5, thinking:-.9, surprise:2.3,
}

function monotonic(now:number) {
  return typeof performance==='undefined'?now:performance.now()
}

/** 闭镜试演的圆点和角色用同一时钟。起止均有停留，便于看清眼睛和头部交接。 */
function movingPreview(elapsed:number):Point {
  const t=Math.max(0,Math.min(1,(elapsed-230)/1320))
  return {x:.78*Math.cos(Math.PI*t), y:.48-.85*Math.sin(Math.PI*t)**2}
}

/** 已验证本地观察的短期几何目标；不存图像、不推断人的情绪。 */
export class CameraAttention {
  constructor(private readonly sample?:()=>ListeningSample | undefined) {}
  private currentSpeech(frame:VisionAttentionFrame,clock:number) {
    if(frame.listening===undefined)return true
    const sample=this.sample?.()
    return !!sample?.scope && !!frame.listening && !!frame.listening.speech_id &&
      frame.listening.speech_id===sample.scope.speech_id &&
      frame.listening.generation===sample.scope.generation &&
      clock>=sample.at && clock-sample.at<140
  }
  private frame:VisionAttentionFrame|null=null
  private glance:Glance|null=null
  private stopped=new Set<string>()
  private newest=0
  private deadline=0
  private sequences=new Map<string,number>()
  private expire(now:number,clock:number) {
    // 系统校时不能延长旧目标，也不能让之前的未来时间戳挡住新会话。
    const rollback=this.newest>now+250
    if(rollback)this.newest=0
    if(this.frame&&(rollback||!this.currentSpeech(this.frame,clock)||clock>=this.deadline||now>=this.frame.valid_until_ms)){
      this.frame=null
      if(this.glance&&typeof this.glance.origin!=='string')this.glance.invalidated=true
    }
  }
  accept(f:VisionAttentionFrame,role:string,revision:number,now=Date.now(),clock=monotonic(now)):boolean {
    this.expire(now,clock)
    if(!this.currentSpeech(f,clock)||f.character_id!==role||f.character_revision!==revision||typeof f.observation_id!=='string'||!f.observation_id||
      !Number.isSafeInteger(f.sequence)||f.sequence<0||!Number.isFinite(f.sent_ms)||!Number.isFinite(f.valid_until_ms)||
      f.sent_ms>now+250||f.valid_until_ms<=now||f.valid_until_ms-f.sent_ms>2000||f.valid_until_ms<=f.sent_ms)return false
    if(this.stopped.has(f.observation_id)||!['sample','lost','end'].includes(f.state)||
      f.sequence<=(this.sequences.get(f.observation_id)??-1)||f.sent_ms<this.newest)return false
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
    this.deadline=clock+f.valid_until_ms-Math.max(now,f.sent_ms)
    this.frame={...f,x:Math.max(-1,Math.min(1,f.x!)),y:Math.max(-1,Math.min(1,f.y!))}
    return true
  }
  target(now=Date.now(),clock=monotonic(now)):[number,number]|null {
    this.expire(now,clock)
    if(!this.frame)return null
    return [this.frame.x!,this.frame.y!]
  }
  matches(focus:VisionObjectFocus, now=Date.now(),clock=monotonic(now)):boolean {
    this.expire(now,clock)
    return !!this.frame &&
      focus.observation_id===this.frame.observation_id && focus.sequence===this.frame.sequence &&
      [focus.x,focus.y].every(n=>Number.isFinite(n)&&Math.abs(n)<=1)
  }
  get looking(){return this.glance!==null}
  get requestedFocusMs(){
    const g=this.glance
    return g&&typeof g.origin!=='string'&&g.origin.moving?g.dwell:0
  }
  previewPoint(clock:number) {
    const g=this.glance
    return g?.origin==='moving'&&clock-g.start<g.dwell?movingPreview(clock-g.start):null
  }

  /** 检测结果只能更新当前表演的当前帧。位置流无权开始或续期表演。 */
  update(f:VisionObjectUpdate, intentId:string|undefined, now:number, clock:number):boolean {
    this.expire(now,clock)
    const g=this.glance, face=this.frame
    if(!g||typeof g.origin==='string'||!g.origin.moving||!face||g.returned||g.invalidated||
      clock-(g.point?.received??g.start)>340||
      !intentId||f.intent_id!==intentId||clock-g.start>=g.dwell||
      f.character_id!==face.character_id||f.character_revision!==face.character_revision||
      f.observation_id!==g.origin.observation_id||f.observation_id!==face.observation_id||
      face.valid_until_ms<=now||f.sequence!==face.sequence||
      f.sequence<=(g.point?.sequence??g.origin.sequence)||
      !Number.isSafeInteger(f.sampled_ms)||!Number.isSafeInteger(f.valid_until_ms)||
      f.sampled_ms>now+50||f.valid_until_ms<=now||
      f.valid_until_ms<=f.sampled_ms||f.valid_until_ms-f.sampled_ms>250||
      (g.point&&f.sampled_ms<=g.point.sampled))return false
    if(f.state==='lost'){
      g.returned=true
      return true
    }
    if(f.state!=='sample'||![f.x,f.y].every(v=>Number.isFinite(v)&&Math.abs(v)<=1))return false
    const last=g.point
    const dt=last?f.sampled_ms-last.sampled:0
    const dx=f.x-(last??g.origin).x, dy=f.y-(last??g.origin).y
    const shift=Math.hypot(dx,dy)
    if(shift>.45)return false
    // 同一段跟随最多抬头一次。落点太晚时只更新位置，不推迟回看。
    if(f.lift===true && g.liftAt===undefined && g.start+g.dwell-clock>=180)g.liftAt=clock
    // 只补偿短时间内明显的移动。跳帧、微抖和掉头时取消预测，保留真实落点。
    const moving=last&&dt>=80&&dt<=190&&shift>.035&&dx*last.vx+dy*last.vy>=0
    g.point={x:f.x,y:f.y,sequence:f.sequence,sampled:f.sampled_ms,received:clock,
      vx:moving?dx/dt:0,vy:moving?dy/dt:0}
    return true
  }

  /** 只持有一次短表演。先看物品，再回到同次会话最新的人脸位置。 */
  beginGlance(origin:VisionObjectFocus|PreviewSide, action:string, start:number):number {
    const dwell=origin==='moving'?1800:action==='surprise'?560:action==='thinking'?920:action==='question'?810:700
    const roll=action==='question'?4:action==='thinking'?3.2:action==='celebrate'?2:1.5
    this.glance={origin,start,dwell,roll,pitch:returnPitch[action]??0}
    return dwell+850
  }
  look(now:number, clock:number, mirror:boolean) {
    this.expire(now,clock)
    if(!this.glance||this.glance.invalidated)return null
    const {origin,start,dwell,roll,pitch}=this.glance
    const elapsed=Math.max(0,clock-start)
    const moving=this.glance.point
    if(typeof origin!=='string'&&origin.moving&&Math.min(clock,start+dwell)-(moving?.received??start)>340)
      this.glance.returned=true
    const object=elapsed<dwell&&!this.glance.returned
    let x:number,y:number
    if(typeof origin==='string'){
      // 调试台的左、右指画面上的方向；完全不需要摄像头帧。
      const p=this.previewPoint(clock)
      x=p?.x??(object?(origin==='left'?-.82:.82):0)
      y=p?.y??(object ? .58 : -.12)
    }else{
      if(!this.frame||this.frame.observation_id!==origin.observation_id||
        this.frame.valid_until_ms<now)return null
      const point=object?moving??origin:this.frame
      x=point.x!
      y=point.y!
      if(object&&moving){
        const speed=Math.hypot(moving.vx,moving.vy)
        const ahead=speed?Math.min(80,.10/speed,Math.max(0,now-moving.sampled)):0
        x=Math.max(-1,Math.min(1,x+moving.vx*ahead))
        y=Math.max(-1,Math.min(1,y+moving.vy*ahead))
      }
      if(mirror)x=-x
    }
    const target:[number,number]=[x*(object ? .30 : .16),-y*(object ? .24 : .13)]
    // 注视落稳后略侧头，回看前先松开。角度叠在头部基准上，不影响口型和眨眼。
    const t=Math.max(0,Math.min(1,(elapsed-90)/(dwell-90)))
    // 先把目光送回人脸，再用余下的停留时间回应。丢失或断供时只收回视线。
    const beat=(elapsed-dwell-200)/520
    const accent=!this.glance.returned && beat>0 && beat<1
      ? pitch*Math.sin(Math.PI*beat)**2 : 0
    const lift=this.glance.liftAt
    const arc=lift===undefined?0:(clock-lift)/Math.min(380,start+dwell+100-lift)
    const raised=!this.glance.returned && arc>0 && arc<1 ? 2.8*Math.sin(Math.PI*arc)**2 : 0
    return {target,object,tilt:object?-x*roll*Math.sin(Math.PI*t)**2:0,pitch:accent+raised}
  }
  finishGlance(){this.glance=null}
  clear(){this.frame=null;this.newest=0;this.stopped.clear();this.sequences.clear();this.finishGlance()}
}
