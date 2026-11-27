"""单次真实control链路验证；独立session，不播放音频，答复后取消后台朗读。

会经过正式记忆/对话写入路径；仅发送公开实体问题，不修改配置或角色。
"""
import asyncio
import json
import sys
import time
from pathlib import Path

import websockets

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))


async def main():
    from yuiro.config import load_config

    cfg = load_config(ROOT / 'engine/config.toml')
    frames = []
    started = time.perf_counter()
    async with websockets.connect('ws://127.0.0.1:8200/ws/control',
        additional_headers={'x-yuiro-secret': cfg.server.shared_secret}, max_size=8 * 1024 * 1024) as ws:
        async with asyncio.timeout(30):
            while True:
                frame = json.loads(await ws.recv())
                if frame.get('type') == 'session:ready':
                    break
            await ws.send(json.dumps({'type': 'chat:user', 'text': '联网检索：millsage',
                'web_search': True, 'stream_reply': False}))
            while True:
                frame = json.loads(await ws.recv())
                kind = frame.get('type')
                if kind in ('agent:activity', 'agent:result'):
                    frames.append({k: frame.get(k) for k in
                        ('type', 'search_state', 'text', 'kind', 'generation')})
                    if kind == 'agent:result':
                        frames[-1]['item_count'] = len(frame.get('items') or [])
                elif kind == 'chat:assistant':
                    answer = frame.get('source_text') or frame.get('text')
                    break
            await ws.send(json.dumps({'type': 'interrupt'}))
            while True:
                frame = json.loads(await ws.recv())
                if frame.get('type') == 'interrupt:complete':
                    break
    result = {'scope': 'one real authenticated control turn; no microphone/player',
        'elapsed_ms': round((time.perf_counter()-started)*1000, 2), 'frames': frames, 'answer': answer,
        'interrupt_complete': True}
    path = ROOT / 'docs/plan/2026-11-27-search-control-live.json'
    path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())
