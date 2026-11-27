"""只读进程树采样及最多三次公开搜索，不保存凭证/响应正文。"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import psutil

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'engine'))


async def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--skip-search',action='store_true')
    parser.add_argument('--output',default='2026-11-26-search-memory-evidence.json')
    args=parser.parse_args()
    from yuiro.config import load_config
    from yuiro.keychain import load_search_key
    from yuiro.tools.web_tool import DeepSeekSearchProvider
    cfg = load_config(ROOT/'engine/config.toml')
    report = {'head':'04c1e4b', 'scope':'idle startup tree, no role switch/microphone/history writes',
              'config':{'search_enabled':cfg.search.enabled,'search_timeout_s':cfg.search.timeout_s,
                        'refine':cfg.search.refine_results,'tts':cfg.tts.provider},
              'snapshots':[], 'search':[]}
    path = ROOT/'docs/plan'/args.output
    started = time.monotonic()
    def save():
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    async with httpx.AsyncClient(trust_env=False,timeout=3) as client:
        for index in range(13):
            rows=[]
            listeners = [c for c in psutil.net_connections('tcp') if c.status=='LISTEN' and c.laddr.port==8200]
            if listeners:
                parent=psutil.Process(listeners[0].pid)
                for p in [parent,*parent.children(recursive=True)]:
                    try:
                        m=p.memory_info()
                        rows.append({'pid':p.pid,'parent':p.ppid(),'name':p.name(),
                                     'rss':m.rss,'private':getattr(m,'private',None),
                                     'threads':p.num_threads(),'handles':p.num_handles()})
                    except psutil.Error:
                        pass
            for p in psutil.process_iter(['name','cmdline']):
                try:
                    if p.info['name'].lower()=='electron.exe' and 'Yuiro' in ' '.join(p.info['cmdline'] or []):
                        m=p.memory_info();rows.append({'pid':p.pid,'name':'electron.exe','rss':m.rss,'private':getattr(m,'private',None)})
                except psutil.Error:
                    pass
            report['snapshots'].append({'elapsed_s':round(time.monotonic()-started,2),'processes':rows})
            save()
            if index<12:
                await asyncio.sleep(5)
        try:
            report['health']=(await client.get('http://127.0.0.1:8200/health')).status_code
            state=(await client.get('http://127.0.0.1:8200/api/runtime')).json()
            report['observation']=state.get('observation')
        except httpx.HTTPError:
            report['health']='unavailable'
    if args.skip_search:
        report['search_status']='explicitly skipped';save();return
    key=load_search_key()
    if key:
        provider=DeepSeekSearchProvider(api_key=key,timeout_s=cfg.search.timeout_s)
        for query in ['Python 官方发布说明','2026年11月26日 今日新闻 最新','2026年11月26日 今日新闻 最新']:
            begin=time.perf_counter()
            try:
                value=await provider.search(query,3)
                report['search'].append({'query':query,'elapsed_ms':round((time.perf_counter()-begin)*1000,1),
                    'count':len(value['results']),'dates':[v['published_at'] for v in value['results']]})
            except Exception as exc:  # noqa: BLE001 — 诊断只保留已净化的错误分类
                report['search'].append({'query':query,'elapsed_ms':round((time.perf_counter()-begin)*1000,1),
                                         'error_type':type(exc).__name__,'reason':str(exc) if type(exc).__name__=='SearchUnavailable' else 'redacted'})
            save()
    else:
        report['search_status']='key unavailable; no external calls'
    save()
    print(json.dumps({'snapshots':len(report['snapshots']),'health':report.get('health'),'search':report['search']},ensure_ascii=False))


if __name__=='__main__':
    asyncio.run(main())
