/** 模型实例内的轻表现；无网络/定时器，不拥有回合或音频时钟。 */
export class EmotionAfterglow {
  private started = -Infinity
  private duration = 0
  private slot = ''
  begin(slot:string, now:number, duration:number):boolean {
    if (!['happy','shy','playful','surprised','cry','tearful','tearful_smile','sobbing','sad','angry','nervous','affection','pale','panic',
      'sparkling','determined','puzzled','questioning','laughing'].includes(slot) || !(duration > 0)) {
      this.clear(); return false
    }
    this.slot=slot;this.started=now;this.duration=Math.min(12000,duration)
    return true
  }
  weight(now:number):number {
    if (!this.slot) return 0
    const progress=Math.max(0,Math.min(1,(now-this.started)/this.duration))
    // 起点与终点速度均为0，既不骤降，也不永远残留最后一点表情。
    return 1-progress*progress*(3-2*progress)
  }
  active():boolean { return !!this.slot }
  retime(now:number,duration:number):void {
    if(!this.slot)return
    if(!(duration>0)){this.clear();return}
    const progress=Math.max(0,Math.min(1,(now-this.started)/this.duration))
    this.duration=Math.min(12000,duration);this.started=now-progress*this.duration
  }
  clear():void { this.slot='';this.started=-Infinity;this.duration=0 }
}

/** 仅控制眼球的小幅游离；头、身体、眨眼、物理仍由原SDK与所有权管线负责。 */
export class CompanionGlance {
  x=0;y=0
  private targetX=0
  private targetY=0
  private next=0
  step(now:number,dt:number,allowed:boolean,strength:number,random:()=>number=Math.random):void {
    if (allowed && now>=this.next) {
      this.next=now+4200+random()*4800
      const away=random()>.45
      this.targetX=away?(random()*2-1)*.13:0
      this.targetY=away?(random()*2-1)*.065:0
    }
    if (!allowed) { this.targetX=0;this.targetY=0;this.next=0 }
    const alpha=1-Math.exp(-Math.max(0,Math.min(50,dt))/1000)
    const amount=Math.max(0,Math.min(1,Number.isFinite(strength)?strength:0))
    this.x+=(this.targetX*amount-this.x)*alpha
    this.y+=(this.targetY*amount-this.y)*alpha
  }
  reset():void {this.x=0;this.y=0;this.targetX=0;this.targetY=0;this.next=0}
}

/** 只轻调SDK呼吸的局部时间，不改变物理、眨眼、渲染或WebAudio时钟。 */
export function breathDelta(dtSeconds:number,now:number,enabled:boolean):number {
  if(!enabled)return Number.isFinite(dtSeconds)?Math.max(0,dtSeconds):0
  const dt=Number.isFinite(dtSeconds)?Math.max(0,Math.min(.05,dtSeconds)):0
  return dt*(enabled?1+.035*Math.sin(now/6700)+.02*Math.sin(now/11300):1)
}

/** 在原expression manager的合成位置混合权重，保留原眨眼/物理/嘴型顺序。 */
export function installExpressionWeight(manager:any,weight:()=>number):()=>void {
  if(typeof manager?.update!=='function')return ()=>{}
  const original=manager.update
  let scratch:Float32Array|null=null
  const update=function(this:any,core:any,...args:any[]){
    const amount=Math.max(0,Math.min(1,weight()))
    const values=core?.getModel?.()?.parameters?.values
    if(amount>=1 || !values)return original.call(this,core,...args)
    if(!scratch || scratch.length!==values.length)scratch=new Float32Array(values.length)
    scratch.set(values)
    const result=original.call(this,core,...args)
    for(let i=0;i<values.length;i++)values[i]=scratch[i]+(values[i]-scratch[i])*amount
    return result
  }
  manager.update=update
  return ()=>{if(manager.update===update)manager.update=original;scratch=null}
}

/** 余波到0后先撤旧队列；否则SDK再次fadeOut会把刚淡没的旧表情闪回一帧。 */
export function stopExpressionTail(manager:any):void {
  manager?.stopAllExpressions?.()
  if(manager?.defaultExpression)manager.currentExpression=manager.defaultExpression
}
