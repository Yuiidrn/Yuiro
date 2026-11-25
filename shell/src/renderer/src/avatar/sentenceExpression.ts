/** 句级判定仅能附着在已确认的回合；调用方负责播放时钟与角色身份。 */
export interface SentenceTurn {session_id:string;generation:number;reply_request_id?:string}
function sameTurn(a:SentenceTurn,b:SentenceTurn):boolean {
  return a.session_id===b.session_id && a.generation===b.generation &&
    (a.reply_request_id??'')===(b.reply_request_id??'')
}
export class SentenceExpression {
  private turn:SentenceTurn | null=null
  private current=-1
  private pending=new Map<number,string>()
  open(turn:SentenceTurn):void {this.turn={...turn};this.current=-1;this.pending.clear()}
  clear():void {this.turn=null;this.current=-1;this.pending.clear()}
  judge(turn:SentenceTurn,index:number,expression:string):string|null {
    if(!this.valid(turn,index)||!expression.trim()||index<this.current)return null
    if(index===this.current)return expression
    if(this.pending.size>=64&&!this.pending.has(index))return null
    this.pending.set(index,expression)
    return null
  }
  start(turn:SentenceTurn,index:number):string|null {
    if(!this.valid(turn,index)||index<=this.current)return null
    this.current=index
    for(const old of this.pending.keys())if(old<index)this.pending.delete(old)
    const expression=this.pending.get(index)??null
    this.pending.delete(index)
    return expression
  }
  private valid(turn:SentenceTurn,index:number):boolean {
    return !!this.turn&&sameTurn(this.turn,turn)&&Number.isSafeInteger(index)&&index>=0
  }
}
