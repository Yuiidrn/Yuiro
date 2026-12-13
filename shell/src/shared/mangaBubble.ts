/** 同一条闭合轮廓绘制气泡与尖角。右侧尾巴由 SVG 水平翻转，不镜像文字。 */
export function mangaBubble(width:number,height:number,tail:number,radius:number,tipY?:number,below=false){
  const w=Math.max(40,width), h=Math.max(36,height)
  const t=Math.max(0,Math.min(tail,below?h-30:w-50))
  const x=6+(below?0:t), y=6, right=w-6, bottom=h-6-(below?t:0)
  // 根部和尖端各自共切线，短且圆润，缩到 0 时整段消失。
  const half=Math.min(14,(below?right-x:bottom-y)*.23,6+t*.65)
  const round=half*.48
  const r=Math.max(0,Math.min(radius,(right-x)/2-(below?half:0),(bottom-y)/2-(below?0:half)))
  const mid=w/2
  const base=Math.max(y+r+half,Math.min(bottom-r-half,tipY??(bottom+y)*.55))
  const tip=Math.max(y+2,Math.min(bottom-2,tipY??base))
  const centerTail=t&&below
    ? `H ${mid+half} C ${mid+half*.54} ${bottom} ${mid+round} ${h-5} ${mid} ${h-5} C ${mid-round} ${h-5} ${mid-half*.54} ${bottom} ${mid-half} ${bottom}` : ''
  const sideTail=t&&!below
    ? `V ${base+half} C ${x} ${base+half*.54} 5 ${tip+round} 5 ${tip} C 5 ${tip-round} ${x} ${base-half*.54} ${x} ${base-half}` : ''
  return `M ${x+r} ${y} H ${right-r} Q ${right} ${y} ${right} ${y+r} V ${bottom-r} Q ${right} ${bottom} ${right-r} ${bottom} ${centerTail} H ${x+r} Q ${x} ${bottom} ${x} ${bottom-r} ${sideTail} V ${y+r} Q ${x} ${y} ${x+r} ${y} Z`
}
