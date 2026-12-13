/** SDK的reset/同表情早退不会撤销加载预约；新指令必须先使旧预约失效。 */
export function installExpressionRequests(manager:any):()=>void {
  if(!manager||typeof manager.setExpression!=='function'||typeof manager.resetExpression!=='function'
    ||typeof manager.reserveExpressionIndex!=='number')return ()=>{}
  const set=manager.setExpression,reset=manager.resetExpression
  const invalidate=()=>{manager.reserveExpressionIndex=-1}
  const setCurrent=function(this:any,...args:any[]){
    invalidate()
    const request=set.apply(this,args)
    // 换装销毁旧模型时，SDK 仍可能向已释放的 expressions 写入刚返回的资源。
    // 仅把已销毁管理器的过期结果视为未应用，当前模型的错误仍交给调用方。
    if(typeof request?.catch!=='function')return request
    return request.catch((error:unknown)=>{
      if(disposed && this.destroyed && !this.expressions)return false
      throw error
    })
  }
  const resetCurrent=function(this:any,...args:any[]){
    invalidate()
    const result=reset.apply(this,args)
    // SDK reset只切队列，currentExpression仍指向旧表情；再次选同表情会被错误早退。
    if('currentExpression' in this && this.defaultExpression)this.currentExpression=this.defaultExpression
    return result
  }
  manager.setExpression=setCurrent;manager.resetExpression=resetCurrent
  let disposed=false
  return ()=>{
    if(disposed)return
    disposed=true;invalidate()
    if(manager.setExpression===setCurrent)manager.setExpression=set
    if(manager.resetExpression===resetCurrent)manager.resetExpression=reset
  }
}
