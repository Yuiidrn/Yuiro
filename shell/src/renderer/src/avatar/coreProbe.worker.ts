import {evaluateCore,type CoreInput} from './coreGeometry'

let epoch=-1,model:any,moc:any
const channel=self as unknown as {postMessage:(value:unknown,transfer?:Transferable[])=>void}
self.onmessage=({data}:MessageEvent)=>{
  try{
    if(data.type==='init'){
      if(model)throw Error('probe already initialized')
      // 执行本项目已在用的同一份可分发Core；不下载、不改写其算法。
      const core=new Function(data.source+'\n;return Live2DCubismCore;')()
      moc=core.Moc.fromArrayBuffer(data.moc);if(!moc)throw Error('invalid moc')
      model=core.Model.fromMoc(moc);if(!model)throw Error('invalid model')
      epoch=data.epoch
      channel.postMessage({type:'ready',epoch,version:core.Version.csmGetVersion(),ids:Array.from(model.drawables.ids),
        vertexCounts:Array.from(model.drawables.vertexCounts)})
    }else if(data.type==='evaluate'&&data.epoch===epoch&&model){
      const geometry=evaluateCore(model,data.input as CoreInput)
      channel.postMessage({type:'geometry',epoch,frame:data.frame,geometry},
        [geometry.vertices.buffer,geometry.opacities.buffer,geometry.orders.buffer,geometry.drawOrders.buffer,
          geometry.flags.buffer,geometry.multiply.buffer,geometry.screen.buffer].map(buffer=>buffer as ArrayBuffer))
    }
  }catch(error){channel.postMessage({type:'error',epoch:data.epoch,frame:data.frame,message:String(error)})}
}
