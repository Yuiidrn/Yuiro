/** 一个注视目标，眼先头后；参数合成仍由Canvas物理前阶段负责。 */
export class AttentionPursuit {
  eyeX=0;eyeY=0;headX=0;headY=0
  private pitch=0
  private limitedYawRate=0
  seed(headX:number,headY:number,eyeX:number,eyeY:number){
    const valid=(n:number)=>Number.isFinite(n)?Math.max(-1,Math.min(1,n)):0
    this.headX=valid(headX);this.headY=valid(headY);this.eyeX=valid(eyeX);this.eyeY=valid(eyeY)
  }
  step(target:[number,number]|null,dtMs:number,mouse=false,headAmount=1,pitchDegrees?:number,face=false,object=false){
    const dt=Math.max(0,Math.min(50,Number.isFinite(dtMs)?dtMs:0))
    const bound=(n:number|undefined)=>Number.isFinite(n)?Math.max(-.4,Math.min(.4,n!)):0
    const x=bound(target?.[0]),y=bound(target?.[1])
    // 镜头样本稀疏，用目标误差调响应，避免差分速度随补帧忽快忽慢。
    // 大幅转移迅速跟随，接近落点时放缓，压住小幅噪声。眼球合成倍率为 2。
    const priorEye=this.eyeX
    const dx=x-priorEye,dy=y-this.eyeY
    const distance=Math.hypot(dx,dy)
    const t=Math.max(0,Math.min(1,(distance-.003)/.027))
    const tau=170-110*t*t*(3-2*t)
    const eyeStep=distance>0?Math.min(1-Math.exp(-dt/tau),dt/1000/distance):0
    this.eyeX+=dx*eyeStep
    this.eyeY+=dy*eyeStep

    // 幅度只缩放目标，保留上帧实际头角；单帧最多按 45°/s 推进。
    const scale=Number.isFinite(headAmount)?Math.max(0,Math.min(1.5,headAmount)):1
    // seed 来自上一帧最终姿态。先扣除上次点头，再叠本帧值，防止逐帧累积。
    // 失去所有权时沿用真实姿态平滑交接，不补播余下动作。
    const accent=Number.isFinite(pitchDegrees)
    const prior=accent?this.pitch:0
    const next=accent?pitchDegrees!*scale/30:0
    const hx=x*scale-this.headX,hy=y*scale-(this.headY-prior)
    const turn=Math.hypot(hx,hy)
    // 镜头里的人换边时加快横向转头。小幅移动和落点附近仍用慢速，保留眼睛先行。
    const shift=face?Math.max(0,Math.min(1,(Math.abs(hx)-.025)/.055)):0
    const headTau=mouse?140:480-210*shift*shift*(3-2*shift)
    const headStep=turn>0?Math.min(1-Math.exp(-dt/headTau),1.5*dt/1000/turn):0
    // 换边时眼球也有限速。用它到达中线的剩余路程限制水平转速，避免大幅注视时头抢先。
    let headDx=hx*headStep
    const side=Math.sign(x)
    const crossing=(face||object)&&Math.abs(x)>.04&&side*priorEye<.03&&side*this.headX<0
    if(crossing){
      const crossingMs=1000*(.03-side*priorEye)*distance/Math.abs(dx)
      const cap=Math.abs(this.headX)*dt/(crossingMs+Math.max(dt,20))
      headDx=Math.sign(headDx)*Math.min(Math.abs(headDx),cap)
    }
    // 眼球越过中线后逐步解除限速，避免头部在一帧内重新加速到追踪速度。
    if((face||object)&&this.limitedYawRate*headDx>0){
      const cap=(Math.abs(this.limitedYawRate)+.004*dt)*dt/1000
      headDx=Math.sign(headDx)*Math.min(Math.abs(headDx),cap)
    }
    this.limitedYawRate=dt>0&&Math.abs(headDx)<Math.abs(hx*headStep)?headDx*1000/dt:0
    this.headX+=headDx
    const headDy=hy*headStep
    if(accent){
      const limit=Math.sqrt(Math.max(0,(1.5*dt/1000)**2-headDx**2))
      const delta=Math.max(-limit,Math.min(limit,headDy+next-prior))
      this.pitch=prior+delta-headDy
      this.headY+=delta
    }else{
      this.pitch=0
      this.headY+=headDy
    }
  }
  /** 身体只跟随已经转出的头角，不直接追检测框。单位为模型参数的度数。 */
  bodyYaw(from:number,base:number,dtMs:number):number {
    const dt=Math.max(0,Math.min(50,Number.isFinite(dtMs)?dtMs:0))
    // 小幅扫视留给眼睛和头。底帧呼吸只能微调幅度，不能把身体推向相反方向。
    const yaw=this.headX*30
    const breath=1+Math.max(-4,Math.min(4,base))*.025
    const turn=Math.sign(yaw)*Math.min(3,Math.max(0,Math.abs(yaw)-.45)*.42*breath)
    const delta=(turn-from)*(1-Math.exp(-dt/155))
    return from+Math.max(-.016*dt,Math.min(.016*dt,delta))
  }
  /** 看物品时让头部侧倾优先于 SDK 的大幅呼吸摇摆。保留原表演时限。 */
  glanceRoll(from:number,base:number,tilt:number,dtMs:number):number {
    const dt=Math.max(0,Math.min(50,Number.isFinite(dtMs)?dtMs:0))
    const goal=tilt+Math.max(-.4,Math.min(.4,base*.10))
    const delta=(goal-from)*(1-Math.exp(-dt/105))
    return from+Math.max(-.028*dt,Math.min(.028*dt,delta))
  }
  reset(){this.eyeX=0;this.eyeY=0;this.headX=0;this.headY=0;this.pitch=0;this.limitedYawRate=0}
}
