/** 回复姿态，不播放随机待机；目标用现有平滑器从实际末帧接入。 */
export function replyPose(slot:string,elapsedMs:number,mouth:number):Record<string,number>{
  const poses:Record<string,[number,number,number]>={happy:[0,3,0],sad:[-3,-5,-2],thinking:[4,1,-4],shy:[-4,-2,3],surprised:[0,5,0]}
  const [x,y,z]=poses[slot]??[0,1,0]
  const entrance=elapsedMs<1100?Math.sin(Math.PI*Math.max(0,elapsedMs)/1100)**2:0
  return {ParamAngleX:x,ParamAngleY:y-4*entrance-Math.max(0,Math.min(1,mouth))*.8,ParamAngleZ:z}
}
