"""按阶段采集引擎/worker驻留，prepare只打开音频WS，不打开麦克风或发送PCM。"""
import argparse
import asyncio
import json
import sys
import time
from pathlib import Path

import httpx
import psutil
import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))


async def main():
    from yuiro.config import load_config
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=['before', 'text_only', 'final_text', 'prepare', 'warm', 'first_inference', 'repeat_inference'])
    args = parser.parse_args()
    cfg = load_config(ROOT / 'engine/config.toml')
    report = {'phase': args.phase, 'scope': 'process RSS/private snapshots, no microphone/PCM'}
    headers = {'x-yuiro-secret': cfg.server.shared_secret}
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8200', headers=headers,
                                 trust_env=False, timeout=8) as client:
        for _ in range(40):
            try:
                if (await client.get('/health')).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(.25)
        if args.phase in ('prepare', 'warm'):
            started = time.perf_counter()
            async with websockets.connect('ws://127.0.0.1:8200/ws/audio', additional_headers=headers) as ws:
                async with asyncio.timeout(45):
                    while True:
                        state = json.loads(await ws.recv())
                        if state.get('type') == 'pipeline:state':
                            if state.get('state') == 'ready':
                                break
                            if state.get('state') == 'error':
                                raise RuntimeError('ASR warmup failed')
            report['prepare_ms'] = round((time.perf_counter()-started)*1000, 2)
        if args.phase in ('first_inference', 'repeat_inference'):
            started = time.perf_counter()
            reply = await client.post('/api/diary/transcribe', content=b'\0'*32000,
                                      headers={'content-type': 'application/octet-stream'}, timeout=30)
            report['inference'] = {'fixture': 'one second synthetic silence, no real speech',
                'http': reply.status_code, 'elapsed_ms': round((time.perf_counter()-started)*1000, 2),
                'accepted_transcript': reply.json().get('ok')}
        # 同一组只读检索使嵌入worker实际推理一次；不保留用户记忆正文。
        begin = time.perf_counter()
        replies = await asyncio.gather(*(client.get('/api/memory/search', params={'q': q, 'top_k': 3})
                                        for q in ('你好', '今天的计划', '喜欢什么')))
        report['retrieval_ok'] = [r.status_code == 200 and r.json().get('ok') for r in replies]
        report['retrieval_failure_notes'] = [r.json().get('note') for r in replies
                                             if not r.json().get('ok')]
        report['retrieval_batch_ms'] = round((time.perf_counter()-begin)*1000, 2)
        report['voice_pipeline'] = (await client.get('/api/status')).json().get('voice_pipeline')
        owner = next(c.pid for c in psutil.net_connections('tcp') if c.status == 'LISTEN' and c.laddr.port == 8200)
        process = psutil.Process(owner)
        rows = []
        for p in [process, *process.children(recursive=True)]:
            try:
                m = p.memory_info()
                rows.append({'pid': p.pid, 'rss': m.rss, 'private': m.private})
            except psutil.Error:
                pass
        report['processes'] = rows
        report['health'] = (await client.get('/health')).status_code
    path = ROOT / f'docs/plan/2026-11-26-voice-residency-{args.phase}.json'
    path.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    asyncio.run(main())
