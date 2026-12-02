/** 回复呈现时的本地轻反馈，不等待翻译、合成或额外模型请求。 */
export function replyExpression(text:string):string|undefined {
  const value=text.trim()
  if(!value||/[「」“”"]|不开心|不高兴|并不|不是/.test(value))return
  const rules:[string,RegExp][]=[
    ['surprised',/好惊讶|太惊讶|吓我一跳|没想到|びっくり/],
    ['shy',/害羞|不好意思|脸红|恥ずかし/],
    ['sad',/很难过|好难过|很伤心|悲しい/],
    ['happy',/很开心|很高兴|好开心|太开心|替你开心|为你开心|真为你高兴|太好了|太棒了|真棒|好耶|谢谢你|嘿嘿|好呀|做到了|顺利完成|嬉しい|ありがとう|よかった|おめでとう/],
    ['thinking',/让我想想|让我想一想|我想一想|我想一下|我想想|我考虑一下|我来查|我查一下|帮你找|整理一下|对比一下|考えて/],
  ]
  return rules.find(([,pattern])=>pattern.test(value))?.[0]
}
