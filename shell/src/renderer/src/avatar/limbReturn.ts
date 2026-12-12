/** 只归还肢体姿态；不改口型、眼睛、表情和物理附属参数。 */
export class LimbReturn {
  private rest:Record<string,number>={}
  private active=false
  private held:Record<string,number>|null=null
  /** 用角色已确认idle素材的起始姿态替代moc零值，不猜手臂参数数值。 */
  seedAuthored(curves:{Id:string;Target?:string;Segments:number[]}[]):number {
    let count=0
    for(const curve of curves){
      if(curve.Target==='Parameter'&&curve.Id in this.rest&&Number.isFinite(curve.Segments?.[1])){
        this.rest[curve.Id]=curve.Segments[1];count++
      }
    }
    this.active=true;return count
  }
  captureTalk(core:any):void {
    this.held={}
    for(const id of Object.keys(this.rest))if(!/^ParamBody|^ParamUpperBody/i.test(id))this.held[id]=core.getParameterValueById(id)
  }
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
  clear():void {this.rest={};this.active=false;this.held=null}
  /** 在afterMotionUpdate、SDK saveParameters之前调用，避免loadParameters恢复旧姿态。 */
  step(core:any,dt:number,busy:boolean,talking=false):void {
    // 完整素材拥有手臂，不能因正在回复而在SDK动作后覆盖回胸前基姿。
    // 释放旧held，素材结束后从实际末帧平滑回落。
    if(busy){this.held=null;return}
    if(talking){
      if(!this.held)this.captureTalk(core)
      const blend=1-Math.exp(-Math.max(0,Math.min(50,dt))/600)
      for(const [id,from] of Object.entries(this.held!)){
        const next=from+(this.rest[id]-from)*blend
        this.held![id]=next;core.setParameterValueById(id,next)
      }
    }else this.held=null
    // 对话躯干由素材/回复姿态负责，回落器不能同时把它拉向idle。
    if(talking||!this.active||busy)return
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
