import type {AvatarSemanticWarmRequest,AvatarSemanticWarmResult} from '../../../shared/engine-protocol'

/** 本地可选模型的开关生命周期；不拥有对话/回合，不让输入等待预热。 */
export class SemanticWarmup {
  private revision=0
  private controller:AbortController|undefined
  private chain:Promise<void>=Promise.resolve()
  private needsRelease=false
  constructor(private request:(body:AvatarSemanticWarmRequest,signal:AbortSignal)=>Promise<AvatarSemanticWarmResult>,
    private release:()=>Promise<void>,private publish:(status:string)=>void,
    private pause:(signal:AbortSignal)=>Promise<void>=signal=>new Promise(resolve=>{
      if(signal.aborted){resolve();return}
      const done=()=>{clearTimeout(timer);signal.removeEventListener('abort',done);resolve()}
      const timer=setTimeout(done,250);signal.addEventListener('abort',done,{once:true})
    })){}
  sync(enabled:boolean,owner:{character_id:string;character_revision:number}):Promise<void>{
    const ticket=++this.revision
    this.controller?.abort()
    const controller=new AbortController();this.controller=controller
    // 串行化释放与重新启用，防止迟到DELETE清掉刚启动的新加载。
    this.chain=this.chain.catch(()=>{}).then(async()=>{
      if(ticket!==this.revision)return
      if(!enabled){
        if(this.needsRelease){await this.release();this.needsRelease=false}
        if(ticket===this.revision)this.publish('off')
        return
      }
      this.publish('warming')
      try{
        for(let i=0;i<24&&!controller.signal.aborted;i++){
          this.needsRelease=true
          const result=await this.request({warm_only:true,...owner},controller.signal)
          if(ticket!==this.revision||controller.signal.aborted)return
          if(result.status!=='warming'){this.publish(result.status);return}
          await this.pause(controller.signal)
        }
        if(ticket===this.revision&&!controller.signal.aborted)this.publish('deferred')
      }catch{
        if(ticket===this.revision&&!controller.signal.aborted)this.publish('unavailable')
      }
    }).catch(()=>{if(ticket===this.revision)this.publish('unavailable')})
    return this.chain
  }
}
