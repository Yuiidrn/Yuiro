/** 从正在播放的实际口型包络识别语句重起，不把每个音节都变成点头。 */
export class SpeechRhythm {
  private quietMs=500
  private lastBeat=-Infinity
  private started=-Infinity
  private hasOutput=false
  count=0
  step(now:number,dtMs:number,mouth:number,speaking:boolean,allowed:boolean):number {
    const dt=Math.max(0,Math.min(50,Number.isFinite(dtMs)?dtMs:0))
    if(!speaking||!allowed){this.quietMs=this.hasOutput?0:500;this.started=-Infinity;return 0}
    this.hasOutput=true
    const energy=Number.isFinite(mouth)?Math.max(0,Math.min(1,mouth)):0
    if(energy<.07)this.quietMs+=dt
    else if(energy>.18){
      // 数秒无声可能是供给/设备问题，不能替它制造艺术停顿的重音。
      if(this.quietMs>=280&&this.quietMs<=1200&&now-this.lastBeat>=1800){this.started=now;this.lastBeat=now;this.count++}
      this.quietMs=0
    }
    const phase=(now-this.started)/1050
    return phase>=0&&phase<1?Math.sin(Math.PI*phase)**2:0
  }
  reset(){this.quietMs=500;this.lastBeat=-Infinity;this.started=-Infinity;this.hasOutput=false;this.count=0}
}
