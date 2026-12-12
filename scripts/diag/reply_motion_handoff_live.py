"""实际桌宠延迟一次 SDK 启动回执，验证连续情绪交接。"""
import asyncio
import json
from pathlib import Path

from appearance_thumbnails_live import connect, pages


async def verify(call, evaluate):
    result = await evaluate("""(async()=>{
      const s=document.querySelector('#app')._vnode.component.refs.petComponent;
      if(s.$props.presence!=='idle'||s.getCompanionState().performanceBusy||s.getReplyFeedbackState().active||
         !s.getModelPath().includes('016_casual_spring_01'))throw Error('需要空闲日常装 Hotaru');
      const mm=s.$.setupState.model.internalModel.motionManager;
      const orig=mm.startMotion,own=Object.hasOwn(mm,'startMotion');
      let release,observed=false;
      const gate=new Promise(resolve=>release=resolve);
      mm.startMotion=async function(...args){
        const accepted=await orig.apply(this,args);
        observed=true;await gate;return accepted;
      };
      const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
      const state=()=>({face:s.getAvatarState().expression,queued:s.getReplyFeedbackState().queuedMotion});
      try{
        const at=performance.now();
        if(!s.playReplyFeedback('sobbing'))throw Error('首次表演被占用');
        for(let i=0;i<100&&!observed;i++)await wait(30);
        if(!observed)throw Error('未取得 SDK 回执');
        if(!s.playReplyFeedback('nervous'))throw Error('紧张反馈被占用');
        const waiting=state();
        if(!s.playReplyFeedback('affection'))throw Error('心动反馈被占用');
        const latest=state();
        s.playAgentReaction({expression_slot:'happy',motion_slot:'thinking',source:'activity'});
        release();await wait(80);
        return {waiting,latest,settled:state(),starts:s.getCompanionState().decisions
          .filter(d=>d.atMs>=at&&d.reason==='started').map(d=>d.slot)};
      }finally{
        release();
        if(own)mm.startMotion=orig;else delete mm.startMotion;
        s.cancelPerformance();
      }
    })()""")
    print(result)
    assert result["waiting"]["queued"] == "nervous"
    assert result["latest"] == result["settled"] == {"face": "exp_heart01", "queued": None}
    assert result["starts"] == ["cry"]
    Path("docs/plan/2026-12-09-reply-motion-handoff.json").write_text(
        json.dumps(result, indent=2), encoding="utf-8",
    )


if __name__ == "__main__":
    asyncio.run(connect(next(p for p in pages() if p["title"] == "Yuiro"), verify))
