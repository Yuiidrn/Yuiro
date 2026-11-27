"""单次冷启动/推理/闲置释放；不打开麦克风，不写对话；健康探针200ms间隔。"""
import argparse
import asyncio
import json
import math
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
    parser.add_argument('phase', choices=['baseline', 'isolated'])
    args = parser.parse_args()
    cfg = load_config(ROOT / 'engine/config.toml')
    headers = {'x-yuiro-secret': cfg.server.shared_secret}
    report = {'phase': args.phase, 'scope': 'one model cold start + synthetic silence, no microphone',
              'health_samples': []}
    async with httpx.AsyncClient(base_url='http://127.0.0.1:8200', headers=headers,
                                 trust_env=False, timeout=5) as client:
        # 等已有嵌入模型ready，避免把其冷加载混入语音增量；不保存用户记忆正文。
        for _ in range(200):
            try:
                state = (await client.get('/api/status')).json()['voice_pipeline']
                if state.get('memory_model_ready'):
                    break
            except httpx.HTTPError:
                pass
            await asyncio.sleep(.3)
        report['before'] = state
        owner = next(c.pid for c in psutil.net_connections('tcp') if c.status == 'LISTEN' and c.laddr.port == 8200)
        process = psutil.Process(owner)

        def snapshot():
            rows = []
            for p in [process, *process.children(recursive=True)]:
                try:
                    m = p.memory_info()
                    rows.append({'pid': p.pid, 'rss': m.rss, 'private': m.private})
                except psutil.Error:
                    pass
            return rows

        report['before_processes'] = snapshot()
        running = True

        async def health():
            while running:
                started = time.perf_counter()
                row = {}
                try:
                    row['http'] = (await client.get('/health', timeout=.5)).status_code
                except httpx.HTTPError as exc:
                    row['error'] = type(exc).__name__
                row['ms'] = round((time.perf_counter()-started)*1000, 3)
                row['main_rss'] = process.memory_info().rss
                report['health_samples'].append(row)
                await asyncio.sleep(.2)

        sampler = asyncio.create_task(health())
        try:
            started = time.perf_counter()
            async with websockets.connect('ws://127.0.0.1:8200/ws/audio', additional_headers=headers) as ws:
                async with asyncio.timeout(60):
                    while True:
                        message = json.loads(await ws.recv())
                        if message.get('type') == 'pipeline:state':
                            if message.get('state') == 'ready':
                                break
                            if message.get('state') == 'error':
                                raise RuntimeError('voice warmup failed')
                report['ready_ms'] = round((time.perf_counter()-started)*1000, 2)
                report['loaded_processes'] = snapshot()
                # 在ASR推理期间投喂8个静音VAD帧，验证两个通道可共存。
                inference = asyncio.create_task(client.post('/api/diary/transcribe', content=bytes(32000),
                    headers={'content-type': 'application/octet-stream'}, timeout=30))
                for _ in range(8):
                    await ws.send(bytes(1024))
                    await asyncio.sleep(.01)
                response = await inference
                report['inference_http'] = response.status_code
                report['after_inference'] = snapshot()
                report['worker_state'] = (await client.get('/api/status')).json()['voice_pipeline']
                await ws.send(json.dumps({'type': 'audio:input_state', 'active': False}))
                # 保持WS开放，模拟真实“关麦但仍接收播放”场景。
                if args.phase == 'isolated':
                    async with asyncio.timeout(10):
                        while True:
                            message = json.loads(await ws.recv())
                            if message.get('type') == 'pipeline:state' and message.get('state') == 'init':
                                break
                    report['released_processes'] = snapshot()
                    report['released_state'] = (await client.get('/api/status')).json()['voice_pipeline']
        finally:
            running = False
            await sampler
    values = sorted(s['ms'] for s in report['health_samples'])
    report['health_summary'] = {'count': len(values),
        'errors': sum('error' in r for r in report['health_samples']),
        'p95_ms': values[max(0, math.ceil(len(values)*.95)-1)], 'max_ms': max(values)}
    out = ROOT / f'docs/plan/2026-11-26-voice-cold-{args.phase}.json'
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('phase', 'ready_ms', 'health_summary')}))


if __name__ == '__main__':
    asyncio.run(main())
