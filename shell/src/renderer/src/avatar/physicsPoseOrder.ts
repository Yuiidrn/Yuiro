/** Cubism4：自然运动之后、物理evaluate之前提交注视/回复姿态。
 * 不改SDK包，不清空物理积分状态。返回卸载函数避免模型切换残留。
 */
export function installPhysicsPoseOrder(internal:any,apply:()=>void):()=>void{
  if(typeof internal?.updateNaturalMovements!=='function')throw Error('当前模型缺少可验证的物理前姿态阶段')
  const original=internal.updateNaturalMovements
  const wrapped=function(this:any,...args:any[]){const result=original.apply(this,args);apply();return result}
  internal.updateNaturalMovements=wrapped
  return ()=>{if(internal.updateNaturalMovements===wrapped)internal.updateNaturalMovements=original}
}
