export type AttentionStyle='engaged'|'reflective'|'averted'
export type HeadRhythm='gentle'|'measured'|'lively'
export interface ExpressionDirection {
  emotion:string; attention:AttentionStyle; rhythm:HeadRhythm; intensity:number;
  reason:string; speaker:'say'|'react'
}
/** 程序头身采用父情绪节奏，资源解析仍保留独立种类。缺少素材不能靠此虚构动作。 */
export function expressionMood(kind:string):string {
  const moods:Record<string,string>={cry:'sad',tearful:'sad',tearful_smile:'shy',sobbing:'sad',nervous:'thinking',affection:'shy',pale:'sad',panic:'surprised',
    sparkling:'happy',determined:'playful',singing:'happy',dizzy:'surprised',shadow:'angry',
    puzzled:'thinking',questioning:'thinking',laughing:'happy',bored:''}
  return moods[kind]??kind
}

/** 表演配方只给意图，不写模型参数、不假设角色有某个动作。 */
export function deliveryDirection(emotion:string):ExpressionDirection {
  const styles:Record<string,[AttentionStyle,HeadRhythm,number]>={
    happy:['engaged','lively',.85],surprised:['engaged','lively',1],
    sad:['engaged','gentle',.5],shy:['averted','gentle',.55],
    thinking:['reflective','measured',.65],angry:['engaged','measured',.7],
  }
  const [attention,rhythm,intensity]=styles[expressionMood(emotion)]??['engaged','measured',.6]
  return {emotion,attention,rhythm,intensity,reason:'confirmed-reply',speaker:'say'}
}

/** 本地保守语境规则，不冒充通用语义模型。引用、解释/翻译任务不当作用户亲历。 */
export function listeningDirection(text:string):ExpressionDirection|null {
  const t=text.slice(0,1800).replace(/```[\s\S]*?(?:```|$)|`[^`]*`|[「“"][^」”"]*[」”"]/g,'')
  if(/(?:翻译|解释|定义|举例|怎么说|什么意思|訳して|意味を|翻訳|他说|她说|故事|小说|引用)/.test(t))return null
  if(/(?:没有|不再|并不|不太|没那么|もう).{0,3}(?:难过|伤心|疲惫|焦虑|害怕|つら|悲し)/.test(t))return null
  const own=/(?:我|今天|最近|刚刚|私|今日|最近)/.test(t)
  if(own&&/(?:失败|失利|失眠|难过|伤心|累了|疲惫|焦虑|害怕|失去|落ち込|つらい|疲れ|悲しい)/.test(t))
    return {emotion:'thinking',attention:'engaged',rhythm:'gentle',intensity:.42,reason:'concern-for-user',speaker:'react'}
  const clauses=t.split(/[，,。.!！?？、；;\n]+/u)
  const sharingGoodNews=clauses.some(clause=>
    /(?:成功|终于完成|考过|通过了|开心|高兴|合格|できた|嬉しい)/.test(clause)&&
    !/(?:没|没有|未能|不太|不).{0,3}(?:成功|完成|开心|高兴|考过|通过)|(?:告诉我|跟我说|有什么|有没有|你(?:今天|最近|现在)?(?:也|还|很|真|好)?(?:开心|高兴))/.test(clause))
  if(own&&sharingGoodNews)
    return {emotion:'happy',attention:'engaged',rhythm:'gentle',intensity:.6,reason:'share-users-good-news',speaker:'react'}
  const warm=/(?:谢谢你|有你真好|多亏(?:有)?你(?:在|陪|帮|鼓励|支持)|幸好有你|有你(?:在|陪).{0,6}(?:安心|踏实)|喜欢你|ありがとう|そばにいて)/
  // “不知道怎么办了。谢谢你陪我”里的否定只管前一句。
  if(clauses.some(clause=>
    warm.test(clause)&&!/(?:不|别|没有|并非|才怪|嫌い)/.test(clause)))
    return {emotion:'shy',attention:'averted',rhythm:'gentle',intensity:.5,reason:'warm-acknowledgement',speaker:'react'}
  return null
}

export function semanticListeningDirection(category:string):ExpressionDirection|null {
  const values:Record<string,ExpressionDirection>={
    concern:{emotion:'thinking',attention:'engaged',rhythm:'gentle',intensity:.42,reason:'local-semantic-concern',speaker:'react'},
    joy:{emotion:'happy',attention:'engaged',rhythm:'gentle',intensity:.6,reason:'local-semantic-joy',speaker:'react'},
    warm:{emotion:'shy',attention:'averted',rhythm:'gentle',intensity:.5,reason:'local-semantic-warm',speaker:'react'},
    reflect:{emotion:'thinking',attention:'reflective',rhythm:'measured',intensity:.45,reason:'local-semantic-reflect',speaker:'react'},
  }
  return values[category]??null
}

/** 对话目光以意图决定，眼先到、头后随由实际平滑器实现。 */
export function attentionOffset(style:AttentionStyle,elapsedMs:number):[number,number] {
  const t=Math.max(0,elapsedMs)/1000
  if(style==='averted')return [-.13*(.55+.45*Math.sin(t*.6)**2),-.045]
  if(style==='reflective')return [.1*(.6+.4*Math.sin(t*.45)**2),.065]
  return [.025*Math.sin(t*.6),.012*Math.sin(t*.43)]
}
