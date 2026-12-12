/** 仅用于隔离求值验证；不写当前画布模型，不解析/修改moc私有格式。 */
export interface CoreInput {parameters:Float32Array;parts:Float32Array}
export interface CoreGeometry {
  vertices:Float32Array;opacities:Float32Array;orders:Int32Array;drawOrders:Int32Array;
  flags:Uint8Array;multiply:Float32Array;screen:Float32Array;computeMs:number;copyMs:number
}
export function evaluateCore(model:any,input:CoreInput):CoreGeometry {
  if(input.parameters.length!==model.parameters.values.length||input.parts.length!==model.parts.opacities.length||
    !input.parameters.every(Number.isFinite)||!input.parts.every(Number.isFinite))throw Error('Core输入不匹配')
  model.parameters.values.set(input.parameters);model.parts.opacities.set(input.parts)
  const start=performance.now();model.update()
  const computed=performance.now(),d=model.drawables
  const vertices=new Float32Array(d.vertexPositions.reduce((n:number,p:Float32Array)=>n+p.length,0))
  let offset=0;for(const positions of d.vertexPositions){vertices.set(positions,offset);offset+=positions.length}
  const result={vertices,opacities:d.opacities.slice(),orders:d.renderOrders.slice(),drawOrders:d.drawOrders.slice(),
    flags:d.dynamicFlags.slice(),multiply:d.multiplyColors?.slice()??new Float32Array(),screen:d.screenColors?.slice()??new Float32Array(),
    computeMs:computed-start,copyMs:0}
  // 动态标志随帧变化，先与几何一起取样，再为下一帧清空。
  d.resetDynamicFlags()
  result.copyMs=performance.now()-computed
  return result
}
export function compareGeometry(a:CoreGeometry,b:CoreGeometry){
  let maximum=0,values=0,bytes=0
  for(const key of ['vertices','opacities','orders','drawOrders','flags','multiply','screen'] as const){
    if(a[key].length!==b[key].length)throw Error('Core输出长度不同: '+key)
    bytes+=b[key].byteLength
    for(let i=0;i<a[key].length;i++){
      if(!Number.isFinite(a[key][i])||!Number.isFinite(b[key][i]))throw Error('Core输出非有限值')
      maximum=Math.max(maximum,Math.abs(a[key][i]-b[key][i]));values++
    }
  }
  return {maximum,values,bytes}
}
