/** 一个注视目标，眼先头后；参数合成仍由Canvas物理前阶段负责。 */
export class AttentionPursuit {
  eyeX=0;eyeY=0;headX=0;headY=0
  seed(headX:number,headY:number,eyeX:number,eyeY:number){
    const valid=(n:number)=>Number.isFinite(n)?Math.max(-1,Math.min(1,n)):0
    this.headX=valid(headX);this.headY=valid(headY);this.eyeX=valid(eyeX);this.eyeY=valid(eyeY)
  }
  step(target:[number,number]|null,dtMs:number){
    const dt=Math.max(0,Math.min(50,Number.isFinite(dtMs)?dtMs:0))
    const bound=(n:number|undefined)=>Number.isFinite(n)?Math.max(-.4,Math.min(.4,n!)):0
    const x=bound(target?.[0]),y=bound(target?.[1])
    this.eyeX+=(x-this.eyeX)*(1-Math.exp(-dt/140))
    this.eyeY+=(y-this.eyeY)*(1-Math.exp(-dt/140))
    this.headX+=(x-this.headX)*(1-Math.exp(-dt/480))
    this.headY+=(y-this.headY)*(1-Math.exp(-dt/480))
  }
  reset(){this.eyeX=0;this.eyeY=0;this.headX=0;this.headY=0}
}
