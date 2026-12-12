export interface ReplyCue {offset:number;emotion:string;word:string}
const rules:[string,RegExp][]=[
 ['tearful_smile',/含(?:着)?泪(?:水)?(?:微笑|笑了|笑起来)|破涕为笑|笑着流泪|泣き笑い/g],
 ['tearful',/眼眶(?:有点|一下子)?(?:湿了|湿润|发热)|眼(?:中|里)泛起泪光|泪眼朦胧|泣きそう/g],
 ['sobbing',/(?:忍不住)?哭(?:出(?:了)?声|得上气不接下气)|泣きじゃく/g],
 ['cry',/忍不住(?:流泪|哭)|眼泪(?:夺眶而出|止不住|掉下来)|泪流满面|哭了起来|哭泣|泣いてしま|涙が(?:こぼれ|止まら)/g],
 ['affection',/有点心动|怦然心动|心(?:里|头)(?:暖暖|甜甜|一暖|(?:突然|一下子)?(?:变得)?(?:好暖|很暖))|心都化了|(?:感觉|觉得|真的|很)幸福|胸がきゅん/g],
 ['nervous',/有点紧张|手心(?:都)?冒汗|心里直打鼓|緊張してきた/g],
 ['laughing',/忍不住笑出声|笑得(?:直不起腰|肚子疼)|笑出声来|吹き出しちゃった/g],
 ['panic',/我(?:一下子)?慌了|我慌得|手足无措|あわてちゃった/g],
 ['puzzled',/有点摸不着头脑|我也犯迷糊了|有点困惑/g],
 ['pale',/我的脸(?:都)?吓白了|我脸色发白/g],
 ['sparkling',/我已经迫不及待|我眼睛都亮了|目がきらきら/g],
 ['determined',/包在我身上|我下定决心|交给我吧/g],
 ['dizzy',/我有点晕乎乎|我头都转晕了|目が回りそう/g],
 ['angry',/我有点生气|我气得|气得我|腹が立ってきた/g],
 ['surprised',/忽然|突然|意外|陌生|驚|突然|没想到|居然|竟然|天哪|惊讶|びっくり/g],
 ['shy',/害羞|不好意思|脸红|脸(?:颊)?(?:都|有点)?(?:发烫|烫起来)|耳(?:尖|朵)(?:都)?红了|照れちゃ|恥ずかし/g],
 ['sad',/害怕|放弃|失落|怖|諦め|难过|伤心|遗憾|心疼|悲しい/g],
 ['happy',/终于|晨光|彩虹|照亮|珍贵|希望|微笑|笑了|ついに|ようやく|美しい|大切|輝|开心|高兴|太好了|太棒了|真棒|好耶|谢谢|恭喜|做到了|好呀|嬉しい|ありがとう/g],
 ['thinking',/犹豫|迟疑|拿不准|决定|想明白|迷って|迷い|ためら|気づ|让我想想|我想一下|我来查|整理一下|对比一下|换个角度/g],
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
  const matches:ReplyCue[]=[]
  for(const [emotion,pattern] of rules){
   pattern.lastIndex=0
   for(const match of safe.matchAll(pattern)){
    const at=match.index!,end=at+match[0].length
    if(end<=this.scanned)continue
    matches.push({offset:at,emotion,word:match[0]})
   }
  }
  this.scanned=safe.length
  // 整个“含泪微笑”只占一次线索。即使被否定，也别让内部的“微笑”再触发。
  matches.sort((a,b)=>a.offset-b.offset||b.word.length-a.word.length)
  const result:ReplyCue[]=[]
  let coveredUntil=0
  for(const cue of matches){
    if(cue.offset<coveredUntil)continue
    coveredUntil=cue.offset+cue.word.length
    const prefix=safe.slice(Math.max(0,cue.offset-16),cue.offset)
    if(/(?:不|没|并非|不是|别|不太|不怎么|没有|不想|不要|不会|不愿|不能|不必|不许|不用)(?:觉得|感到|会|很|太)?$/.test(prefix))continue
    if(['cry','tearful','tearful_smile','sobbing'].includes(cue.emotion)&&/(?:你|您|他|她|大家|孩子)(?:刚才|刚刚|当时|正在|还在|在|也|又|会|的)?$/.test(prefix))continue
    if(/^(?:では|じゃ)?(?:ない|ありません|なかった|ません)/.test(safe.slice(coveredUntil,coveredUntil+8)))continue
    result.push(cue)
  }
  return result.slice(-32)
 }
}
