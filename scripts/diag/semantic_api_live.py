"""冷加载期间同时探测健康请求，测量进程隔离效果；结束释放可选模型。"""
import asyncio,json,argparse
from pathlib import Path
from appearance_thumbnails_live import connect,pages

async def main():
 parser=argparse.ArgumentParser();parser.add_argument('--output',default='2026-12-04-semantic-isolated-api-live.json');args=parser.parse_args()
 async def run(c,e):
  result=await e('''(async()=>{const headers={'x-yuiro-secret':await window.yuiro.getEngineSecret(),'Content-Type':'application/json'};
   const owner=await(await fetch('http://127.0.0.1:8200/api/vision/status',{headers})).json();
   const endpoint='http://127.0.0.1:8200/api/avatar/reaction';const reset=await fetch(endpoint,{method:'DELETE',headers});if(!reset.ok||(await reset.json()).status!=='released')throw Error('Cannot establish a cold cache');const rows=[];
   try{for(let i=0;i<60;i++){
    const start=performance.now();let healthMs=0;
    const [r]=await Promise.all([fetch(endpoint,{method:'POST',headers,body:JSON.stringify({text:'今天被同事当众指责，感觉特别委屈。',character_id:owner.character_id,character_revision:owner.revision})}),
      fetch('http://127.0.0.1:8200/health').then(r=>{healthMs=performance.now()-start;return r;})]);
    const data=await r.json();rows.push({http:r.status,ms:performance.now()-start,health_ms:healthMs,...data});
    if(data.status==='selected')break;await new Promise(ok=>setTimeout(ok,150));}
    const guard=await(await fetch(endpoint,{method:'POST',headers,body:JSON.stringify({text:'我并不难过。',character_id:owner.character_id,character_revision:owner.revision})})).json();
    return {scope:'actual local isolated candidate process; concurrent health probes; no Agent/TTS dispatch',rows,guard};
   }finally{const r=await fetch(endpoint,{method:'DELETE',headers});if(!r.ok||(await r.json()).status!=='released')throw Error('Model release failed');}})()''')
  Path('docs/plan',args.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
  assert result['rows'][-1]['status']=='selected' and result['guard']['reason']=='context-guard'
  print({'samples':len(result['rows']),'max_request_ms':round(max(x['ms'] for x in result['rows']),2),
    'max_health_ms':round(max(x['health_ms'] for x in result['rows']),2),'last_ms':round(result['rows'][-1]['ms'],2),'resources_released':True})
 await connect(next(p for p in pages() if 'index.html' in p['url']),run)

if __name__=='__main__':asyncio.run(main())
