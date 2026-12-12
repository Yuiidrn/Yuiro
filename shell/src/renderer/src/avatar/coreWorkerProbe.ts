import {compareGeometry,evaluateCore,type CoreInput,type CoreGeometry} from './coreGeometry'

/** 不进入生产绘制的Core侧车实验；只有一个在途请求，终止即清理。 */
export async function runCoreWorkerProbe(options:{modelUrl:string;coreUrl:string;epoch:number;input:CoreInput;frames?:number;
  ids:string[];minimum:Float32Array;maximum:Float32Array;signal:AbortSignal}){
  const {signal,epoch}=options
  // 开发环境的模型路径以 /live2d/ 开头，解析同目录的 moc 需要完整基址。
  const modelUrl=new URL(options.modelUrl,document.baseURI)
  const [settings,source]=await Promise.all([
    fetch(modelUrl,{signal}).then(r=>{if(!r.ok)throw Error('model settings unavailable');return r.json()}),
    fetch(options.coreUrl,{signal}).then(r=>{if(!r.ok)throw Error('same Core unavailable');return r.text()}),
  ])
  const mocUrl=new URL(settings.FileReferences.Moc,modelUrl).href
  const bytes=await fetch(mocUrl,{signal}).then(r=>{if(!r.ok)throw Error('moc unavailable');return r.arrayBuffer()})
  if(signal.aborted)throw Error('probe cancelled')
  const core=(globalThis as any).Live2DCubismCore
  const moc=core.Moc.fromArrayBuffer(bytes.slice(0));if(!moc)throw Error('reference moc unavailable')
  let reference:any
  let worker:Worker|undefined,pending:{frame:number;resolve:(value:any)=>void;reject:(error:Error)=>void;timer:ReturnType<typeof setTimeout>}|undefined
  const close=()=>{
    worker?.terminate();worker=undefined
    if(pending){clearTimeout(pending.timer);pending.reject(Error('Core probe cancelled'));pending=undefined}
  }
  signal.addEventListener('abort',close,{once:true})
  try{
    reference=core.Model.fromMoc(moc)
    if(!reference)throw Error('reference model unavailable')
    worker=new Worker(new URL('./coreProbe.worker.ts',import.meta.url),{type:'module'})
    worker.onmessage=({data})=>{
      if(data.epoch!==epoch||!pending)return
      if(data.type==='error'){
        if(data.frame!==undefined&&data.frame!==pending.frame)return
        clearTimeout(pending.timer);pending.reject(Error(data.message));pending=undefined
      }else if((data.type==='ready'&&pending.frame===-1)||(data.type==='geometry'&&data.frame===pending.frame)){
        clearTimeout(pending.timer);pending.resolve(data);pending=undefined
      }
    }
    worker.onerror=()=>{if(pending){clearTimeout(pending.timer);pending.reject(Error('Core worker error'));pending=undefined}}
    const request=(data:any,transfer:Transferable[]=[],timeout=10000)=>new Promise<any>((resolve,reject)=>{
      if(signal.aborted||!worker){reject(Error('Core probe cancelled'));return}
      if(pending){reject(Error('Core probe busy'));return}
      const timer=setTimeout(()=>{pending=undefined;close();reject(Error('Core probe timeout'))},timeout)
      pending={frame:data.frame??-1,resolve,reject,timer}
      worker.postMessage(data,transfer)
    })
    const began=performance.now()
    const ready=await request({type:'init',epoch,source,moc:bytes},[bytes])
    const startupMs=performance.now()-began
    if(ready.version!==core.Version.csmGetVersion()||JSON.stringify(ready.ids)!==JSON.stringify(Array.from(reference.drawables.ids))||
      JSON.stringify(ready.vertexCounts)!==JSON.stringify(Array.from(reference.drawables.vertexCounts)))throw Error('Core topology/version mismatch')
    const rows=[]
    const count=Math.min(240,Math.max(1,Math.trunc(options.frames??8)||8))
    for(let frame=0;frame<count;frame++){
      if(signal.aborted)throw Error('Core probe cancelled')
      const parameters=options.input.parameters.slice()
      for(const [id,value] of [['ParamAngleX',Math.sin(frame)*18],['ParamAngleY',Math.cos(frame)*12],
        ['ParamAngleZ',Math.sin(frame*.6)*6],['ParamMouthOpenY',frame%2*.65]] as const){
        const index=options.ids.indexOf(id)
        if(index>=0)parameters[index]=Math.max(options.minimum[index],Math.min(options.maximum[index],value))
      }
      const input={parameters,parts:options.input.parts.slice()}
      const main=evaluateCore(reference,input)
      const sent=performance.now()
      const reply=await request({type:'evaluate',epoch,frame,input},[],3000)
      const roundTripMs=performance.now()-sent,geometry=reply.geometry as CoreGeometry
      const comparison=compareGeometry(main,geometry)
      rows.push({frame,mainMs:main.computeMs,mainCopyMs:main.copyMs,workerMs:geometry.computeMs,
        workerCopyMs:geometry.copyMs,roundTripMs,...comparison})
    }
    return {scope:'independent same-Core same-moc parameter/geometry equivalence; does not render worker output',
      epoch,version:ready.version,startupMs,rows}
  }finally{
    signal.removeEventListener('abort',close);close();reference?.release();moc._release()
  }
}
