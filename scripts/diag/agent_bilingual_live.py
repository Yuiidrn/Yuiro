"""真实LLM+原AgentLoop+只读工具桩；不连接系统后端、不写角色记忆。"""
import asyncio
import json
import sys
import time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'engine'))
from yuiro.agent import AgentLoop, OpenAIProvider
from yuiro.config import load_config
from yuiro.keychain import load_llm_key
from yuiro.runtime.trace import TraceContext

class Registry:
    def __init__(self): self.calls=[]
    def schemas(self,toolset=None):
        return [{'type':'function','function':{'name':'diagnostic_echo','description':'只读回传传入的中文样例，不操作系统',
            'parameters':{'type':'object','properties':{'text':{'type':'string'}},'required':['text']}}}]
    async def execute(self,name,args,task_id,approval_callback=None):
        self.calls.append({'name':name,'args':args})
        return json.dumps({'status':'ok','text':args.get('text','')},ensure_ascii=False)

async def main():
    cfg=load_config(ROOT/'engine/config.toml')
    class CapturedProvider(OpenAIProvider):
        async def stream_text(self, *args, **kwargs):
            raw=[]
            try:
                async for chunk in super().stream_text(*args, **kwargs):
                    if chunk.kind=='token': raw.append(chunk.content)
                    yield chunk
            finally:
                with (ROOT/'.env-local/critical-bilingual-raw.jsonl').open('a',encoding='utf-8') as capture:
                    capture.write(json.dumps(''.join(raw),ensure_ascii=False)+'\n')
    provider=CapturedProvider(cfg.llm.base_url,cfg.llm.model,load_llm_key() or '')
    registry=Registry()
    loop=AgentLoop(llm=provider,tools_registry=registry,memory_retriever=None,history_inject=True,
                   system_prompt=cfg.persona.system_prompt,persona_prompt=cfg.persona.persona_prompt)
    baseline='--baseline' in sys.argv
    report={'bilingual_enabled':not baseline,'scope':'actual configured LLM + original AgentLoop; readonly echo fixture through original dispatcher, no actual OS operations or persistent memory', 'samples':[]}
    try:
        for index,prompt in enumerate(['今天有点累，陪我休息一下吧。请用两句简短回应。',
              '请真正调用diagnostic_echo工具读取样例，text参数严格为今天很开心。工具没有返回之前不得回答，不能仿造返回。']):
            trace=TraceContext('controlled-pair','chat');start=time.perf_counter()
            row={'prompt':prompt,'sentences':[],'ordinary_text':'','resets':0,'status':'ok'}
            try:
                async with asyncio.timeout(40):
                    async for chunk in loop.send('controlled-pair',prompt,trace=trace,bilingual_output=not baseline):
                        if chunk.kind=='sentence': row['sentences'].append({'zh':chunk.content,'ja':chunk.speech_text})
                        elif chunk.kind=='reset': row['resets']+=1
                        elif chunk.kind=='token': row['ordinary_text']+=chunk.content
            except Exception as exc:
                row['status']=type(exc).__name__
            if 'bilingual_output_failed' in trace._marks: row['status']='format_failed'
            row.update(elapsed_s=round(time.perf_counter()-start,3),stages_ms=trace._marks,usage=trace.usage)
            report['samples'].append(row)
        report['tool_calls']=registry.calls
        report['history_chinese_only']=not any('"sentences"' in str(m) or '"ja"' in str(m) for m in loop._history.get('controlled-pair',[]))
        (ROOT/('docs/plan/2026-11-25-agent-baseline-live.json' if baseline else 'docs/plan/2026-11-25-agent-bilingual-live.json')).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps(report,ensure_ascii=False))
    finally:
        await provider._client.close()
if __name__=='__main__': asyncio.run(main())
