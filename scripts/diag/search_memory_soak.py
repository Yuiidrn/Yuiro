"""实际服务混合只读负载，进程内存元数据；结束恢复原角色。"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import psutil

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'engine'))


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--duration', type=float, default=30)
    parser.add_argument('--interval', type=float, default=5)
    parser.add_argument('--switch-roles', action='store_true')
    parser.add_argument('--output', default=None, help='独立输出文件名，默认按时间区分批次')
    args = parser.parse_args()
    if not 0 <= args.duration <= 300 or args.interval <= 0:
        parser.error('duration 必须为 0–300 秒，interval 必须大于 0')
    from yuiro.config import load_config
    cfg=load_config(ROOT/'engine/config.toml')
    out=ROOT/'docs/plan'/(args.output or f'search-memory-quick-{time.time_ns()}.json')
    report={'scope':'short actual Engine memory/search probe; no microphone or acoustic playback', 'samples':[]}
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8200',trust_env=False,
        headers={'x-yuiro-secret':cfg.server.shared_secret},timeout=20) as client:
        for _ in range(120):
            try:
                if (await client.get('/health')).status_code==200:break
            except httpx.HTTPError:pass
            await asyncio.sleep(.5)
        original=(await client.get('/api/characters')).json()['active_id']
        started=time.monotonic()
        try:
            rounds = int(args.duration / args.interval) + 1
            for index in range(rounds):
                row={'index':index,'elapsed_s':round(time.monotonic()-started,3)}
                if args.switch_roles and index == max(1, rounds // 2):
                    role='hiyori' if original != 'hiyori' else 'hotaru'
                    r=await client.post('/api/characters/switch',json={'id':role})
                    row['switch_status']=r.status_code
                t=time.perf_counter()
                try:
                    replies=await asyncio.gather(*(client.get('/api/memory/search',params={'q':q,'top_k':3}) for q in ('你好','今天的计划','喜欢什么')))
                    row['retrieval_ok']=[r.status_code==200 and r.json().get('ok') is True for r in replies]
                    row['retrieval_batch_ms']=round((time.perf_counter()-t)*1000,3)
                    if index%15==0:
                        r=await client.post('/api/search/test',json={'query':'今日新闻 2026年11月26日'})
                        v=r.json();row['search']={'http':r.status_code,'status':v.get('status'),'freshness':v.get('freshness'),'count':v.get('count'),'latency_ms':v.get('latency_ms')}
                    if index%10==0:
                        task=asyncio.create_task(client.get('/api/memory/search',params={'q':'取消验证'}))
                        await asyncio.sleep(.001);task.cancel();await asyncio.gather(task,return_exceptions=True)
                        row['cancelled_read']=True
                    state=(await client.get('/api/runtime')).json()
                    row['observation']=state.get('observation')
                    owner=next(c.pid for c in psutil.net_connections('tcp') if c.status=='LISTEN' and c.laddr.port==8200)
                    p=psutil.Process(owner); row['processes']=[]
                    for child in [p,*p.children(recursive=True)]:
                        try:
                            m=child.memory_info();row['processes'].append({'pid':child.pid,'rss':m.rss,'private':getattr(m,'private',None),'handles':child.num_handles(),'threads':child.num_threads()})
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass  # 短命辅助进程退出不应掩盖 Engine 健康检查。
                    row['health']=(await client.get('/health')).status_code
                except Exception as exc:  # noqa: BLE001 — 不存响应正文/凭证
                    row['error']=type(exc).__name__
                report['samples'].append(row)
                out.write_text(json.dumps(report,indent=2),encoding='utf-8')
                if index%3==0:print(json.dumps({k:row.get(k) for k in ('index','elapsed_s','health','error','retrieval_batch_ms')}),flush=True)
                if index < rounds - 1:
                    await asyncio.sleep(max(0,args.interval*(index+1)-(time.monotonic()-started)))
            report['duration_s']=round(time.monotonic()-started,3)
        finally:
            r=await client.post('/api/characters/switch',json={'id':original})
            report['restored_role']=original;report['restore_status']=r.status_code
            out.write_text(json.dumps(report,indent=2),encoding='utf-8')


if __name__=='__main__':asyncio.run(main())
