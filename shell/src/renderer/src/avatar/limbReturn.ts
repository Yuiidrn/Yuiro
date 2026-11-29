/** 只归还肢体姿态；不改口型、眼睛、表情和物理附属参数。 */
export class LimbReturn {
  private rest:Record<string,number>={}
  private active=false
  capture(core:any):void {
    this.clear()
    const parameters=core.getModel().parameters
    for(let index=0;index<parameters.ids.length;index++){
      const id=parameters.ids[index]
      if(!/^(?:param(?:arm|hand|upperarm|forearm|ude)|hand_)|^ParamShoulder[LR]?$|_arm_Add$|^ParamBody(?:Angle|Position)|^ParamUpperBodyY$/i.test(id))continue
      const value=parameters.defaultValues?.[index]??core.getParameterValueById(id)
      if(Number.isFinite(value))this.rest[id]=value
    }
  }
  begin():void {this.active=true}
  /** 待机素材拥有长期姿态；其结束姿势成为临时动作的返回目标。 */
  adoptRest(core:any):void {
    if(!core)return
    for(const id of Object.keys(this.rest)){
      const value=core.getParameterValueById(id)
      if(Number.isFinite(value))this.rest[id]=value
    }
    this.active=false
  }
  cancel():void {this.active=false}
  clear():void {this.rest={};this.active=false}
  /** 在afterMotionUpdate、SDK saveParameters之前调用，避免loadParameters恢复旧姿态。 */
  step(core:any,dt:number,busy:boolean):void {
    if(!this.active||busy)return
    const alpha=1-Math.exp(-Math.max(0,Math.min(50,dt))/180)
    let settled=true
    for(const [id,target] of Object.entries(this.rest)){
      const from=core.getParameterValueById(id)
      const next=Math.abs(from-target)<.001?target:from+(target-from)*alpha
      core.setParameterValueById(id,next)
      if(Math.abs(next-target)>=.001)settled=false
    }
    if(settled)this.active=false
  }
}
