"""正常文字入口真实LLM/TTS与表演事件观测；不采麦、不接受工具审批。"""
import asyncio,json,sys,time
from pathlib import Path
from appearance_thumbnails_live import pages,connect
ROOT=Path(__file__).resolve().parents[2]
async def main():
 pet=next(p for p in pages() if p['title']=='Yuiro' and p['type']=='page')
 process=await asyncio.create_subprocess_exec(sys.executable,'scripts/diag/runtime_renderer_live.py',
   '--samples','1','--expected-role','hotaru','--prompt','请只用一句话回复：“太好了，我很开心！”不要调用工具。',
   '--output','2026-11-25-companion-real-reply.json',stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.STDOUT)
 done=asyncio.create_task(process.communicate());rows=[];start=time.monotonic();settled=None
 async def observe(c,e):
  nonlocal settled
  while time.monotonic()-start<75:
   row=await e("(()=>{const a=[...document.querySelectorAll('*')].find(e=>e.__vueParentComponent?.setupState.sendText).__vueParentComponent.setupState;return {presence:a.presence,recording:a.isRecording,state:a.petComponent?.getCompanionState?.()}})()")
   row['elapsed_s']=round(time.monotonic()-start,3);rows.append(row)
   if done.done() and settled is None:settled=time.monotonic()
   if settled and time.monotonic()-settled>6:break
   await asyncio.sleep(.08)
 await connect(pet,observe)
 logs=await done;(ROOT/'.env-local/companion-real-reply.log').write_bytes(logs[0])
 report={'scope':'actual normal chat:user -> existing AgentLoop -> confirmed sentence -> Fish HTTP -> WebAudio; periodic avatar observations; no microphone','exit_code':process.returncode,'rows':rows}
 report['sdk_started']=any(any(d['reason']=='started' for d in (r.get('state') or {}).get('decisions',[])) for r in rows)
 report['afterglow_seen']=any((r.get('state') or {}).get('afterglow') for r in rows)
 report['microphone_closed']=all(not r['recording'] for r in rows)
 out=ROOT/'docs/plan/companion-live/real-reply.json';out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print({k:v for k,v in report.items() if k not in ['rows']})
 assert process.returncode==0 and report['sdk_started'] and report['afterglow_seen'] and report['microphone_closed']
if __name__=='__main__':asyncio.run(main())
