export interface ReplyCue {offset:number;emotion:string;word:string}
const rules:[string,RegExp][]=[
 ['surprised',/忽然|突然|意外|陌生|驚|突然|没想到|居然|竟然|天哪|惊讶|びっくり/g],
 ['shy',/害羞|不好意思|脸红|恥ずかし/g],
 ['sad',/害怕|放弃|失落|怖|諦め|难过|伤心|遗憾|心疼|悲しい/g],
 ['happy',/终于|晨光|彩虹|照亮|珍贵|希望|微笑|笑了|ついに|ようやく|美しい|大切|輝|开心|高兴|太好了|太棒了|真棒|好耶|谢谢|恭喜|做到了|好呀|嬉しい|ありがとう/g],
 ['thinking',/犹豫|迟疑|拿不准|可是|决定|原来|明白|迷って|迷い|ためら|気づ|让我想想|我想一下|我来查|整理一下|对比一下|不过|但是|接下来|换个角度|首先/g],
]
/** 只读已确认文本，偏移用于去重，不代表音频词时间戳。 */
export class ReplyCueStream {
 private text=''
 private scanned=0
 reset(){this.text='';this.scanned=0}
 consume(value:string,full=false):ReplyCue[]{
  if(full){if(!value.startsWith(this.text))return [];this.text=value.slice(0,64000)}
  else this.text=(this.text+value).slice(0,64000)
  const safe=this.text.replace(/```[\s\S]*?(?:```|$)|`[^`]*(?:`|$)|[「“"][^」”"]*(?:[」”"]|$)/g,m=>' '.repeat(m.length))
  const result:ReplyCue[]=[]
  for(const [emotion,pattern] of rules){
   pattern.lastIndex=0
   for(const match of safe.matchAll(pattern)){
    const at=match.index!,end=at+match[0].length
    if(end<=this.scanned)continue
    const prefix=safe.slice(Math.max(0,at-6),at)
    if(/(?:不|没|并非|不是|别|不太|不怎么|没有)(?:觉得|感到|会|很|太)?$/.test(prefix))continue
    result.push({offset:at,emotion,word:match[0]})
   }
  }
  this.scanned=safe.length
  return result.sort((a,b)=>a.offset-b.offset).slice(-32)
 }
}
