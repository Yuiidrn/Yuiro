/** 把真正显示的头/身姿态交给SDK的下一动作淡入基帧；不碰口型/布料。 */
export function commitPoseHandoff(core:any,pose:Record<string,number>|null):void {
  if(!pose||typeof core?.saveParameters!=='function')return
  const ids=new Set<string>(core.getModel().parameters.ids)
  for(const [id,value] of Object.entries(pose)){
    if(ids.has(id)&&Number.isFinite(value)&&/^Param(?:Angle[XYZ]|BodyAngle[XZ]|EyeBall[XY])$/.test(id))core.setParameterValueById(id,value)
  }
  core.saveParameters()
}
