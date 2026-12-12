"""离线回放聊天到第一包 WAV。仓库根目录执行 .venv/bin/python scripts/diag/first_sentence_audio.py [--before]。

模型输出、翻译、合成、WS 和会话外围操作均使用替身。模拟的延时只用于测量等待关系。
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import base64
import io
import json
import subprocess
import sys
import time
import traceback
import wave
from contextlib import redirect_stdout
from functools import lru_cache
from pathlib import Path
from statistics import median
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))

from yuiro.agent import AgentLoop, LLMChunk
from yuiro.audio import AudioSegment, split_sentences
from yuiro.audio.render import OutputRenderer
from yuiro.runtime import TraceContext
from yuiro.runtime.session import AgentSession
from yuiro.tools import ToolRegistry

BASE = '1cb29801b5b3faad1922891a70a0d0fe2ff30eaf'
CASES = {
    'mixed': ('嗯。I am here.', ' 陪', '你再聊一会儿吧。'),
    'english': ('I am here.', ' Let', ' us watch the stars.'),
    'chinese': ('我就在这里。', '陪', '你再聊一会儿吧。'),
    'abbreviation': ('Please ask Dr.', ' Lin', ' about your schedule.'),
}


def source(path, before):
    if before:
        return subprocess.check_output(['git', 'show', f'{BASE}:{path}'], cwd=ROOT, text=True)
    return (ROOT / path).read_text(encoding='utf-8')


@lru_cache
def production(before=False):
    """只编译实际入口，避开 main 的启动、模型初始化和本地配置。"""
    tree = ast.parse(source('engine/yuiro/main.py', before))
    names = {'_agent_reply', '_render_display_text', '_speak_reply',
             '_render_reply_sentence', '_sentence_emotion', 'chat_worker'}
    nodes = [n for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    assert len(nodes) == len(names)
    return compile(ast.Module(body=nodes, type_ignores=[]), 'production chat', 'exec')


class Probe:
    def __init__(self, chunks, before=False):
        self.chunks = chunks
        self.frames = []
        self.spoken = []
        self.audio_tasks = {}
        self.agent_tasks = {}
        self.session = AgentSession('probe')
        self.renderer = OutputRenderer(self, speak_language='ja', cache_size=0)
        state = SimpleNamespace(
            agent_loop=AgentLoop(self, ToolRegistry(), None),
            output_renderer=self.renderer, voice_pipeline=SimpleNamespace(_tts=self),
            app_config=SimpleNamespace(
                tts=SimpleNamespace(reply_tts_enabled=True),
                netease=SimpleNamespace(enabled=False),
                language=SimpleNamespace(direct_bilingual=False),
            ),
        )
        gate = asyncio.Event()
        gate.set()
        queue = asyncio.Queue()
        queue.put_nowait({'type': 'chat:user', 'text': '陪我聊聊',
                          'stream_reply': True, 'reply_request_id': 'r'})
        queue.put_nowait(None)
        scope = {
            'app': SimpleNamespace(state=state), 'ws': self, 'session_id': 'probe',
            'session': self.session, 'TraceContext': TraceContext,
            'chat_queue': queue, 'control_gate': gate, 'control_epoch': 0,
            'log_ring': SimpleNamespace(emit=lambda *_: None), 'vlog': lambda *_: None,
            '_reply_speak_tasks': self.audio_tasks, '_reply_agent_tasks': self.agent_tasks,
            '_prepare_text_turn': lambda _: asyncio.sleep(0), '_note_memory_idle': lambda: None,
            '_interaction_reward': lambda: asyncio.sleep(0),
            '_media_identity': lambda sid: ('demo', 1, sid),
            '_avatar_generation': lambda _: self.session.generation,
            'split_sentences': split_sentences,
            'time': time, 'asyncio': asyncio, 'base64': base64, 'json': json, 'traceback': traceback,
        }
        exec(production(before), scope)  # noqa: S102
        self.worker = scope['chat_worker']

    async def stream_text(self, messages, **kwargs):
        if kwargs.get('temperature') == 0:
            await asyncio.sleep(.025)
            yield LLMChunk(kind='token', content='テストです。')
        else:
            for delay, text in zip((.010, .010, .120), self.chunks, strict=True):
                await asyncio.sleep(delay)
                yield LLMChunk(kind='token', content=text)
        yield LLMChunk(kind='done')

    async def synthesize_segment(self, text):
        self.spoken.append(text)
        await asyncio.sleep(.035)
        data = io.BytesIO()
        with wave.open(data, 'wb') as wav:
            wav.setparams((1, 2, 24000, 0, 'NONE', ''))
            wav.writeframes(b'\x00\x04' * 480)
        return AudioSegment(wav=data.getvalue(), sample_rate=24000, volumes=[.03125])

    async def send_json(self, frame):
        self.frames.append(frame)

    async def run(self):
        try:
            async with asyncio.timeout(3):
                await self.worker()
                await asyncio.gather(*self.audio_tasks.values())
        finally:
            for task in self.audio_tasks.values():
                task.cancel()
            await asyncio.gather(*self.audio_tasks.values(), return_exceptions=True)

    def result(self):
        sentences = [f['text'] for f in self.frames if f['type'] == 'chat:sentence']
        audio = [f for f in self.frames if f['type'] == 'tts:reply_audio']
        assert ''.join(sentences) == ''.join(self.chunks)
        assert [f['text'] for f in self.frames if f['type'] == 'chat:assistant'] == [''.join(sentences)]
        assert all(f['generation'] == self.session.generation for f in audio)
        assert len(audio) == len(sentences) == len(self.spoken) == self.renderer.stats['calls']
        assert [f['sentence_index'] for f in audio] == list(range(len(audio)))
        assert [f['sentence_text'] for f in audio] == [s.strip() for s in sentences]
        assert len([f for f in self.frames if f['type'] == 'tts:reply_end']) == 1
        with wave.open(io.BytesIO(base64.b64decode(audio[0]['wav']))) as wav:
            assert wav.getnframes() == 480
        timing = audio[0]['stages_ms']
        return {
            'first_sentence_ms': timing['first_presentation'],
            'first_audio_ms': timing['tts_first_audio'],
            'before_tail': 'agent_end' not in timing,
            'sentences': len(sentences),
        }


async def benchmark(args):
    if args.before:
        # 仅在独立探针进程切换本次改动涉及的两个文件，不动工作树。
        from yuiro.audio import speech_text

        exec(source('engine/yuiro/audio/speech_text.py', True), vars(speech_text))  # noqa: S102
    result = {'revision': BASE if args.before else 'workspace', 'samples': args.samples,
              'delays_ms': {'tokens': [10, 10, 120], 'translation': 25, 'tts': 35}}
    for case, chunks in CASES.items():
        rows = []
        for _ in range(args.samples + 1):
            probe = Probe(chunks, args.before)
            await probe.run()
            rows.append(probe.result())
        rows = rows[1:]
        result[case] = {
            key: round(median(r[key] for r in rows), 2)
            for key in ('first_sentence_ms', 'first_audio_ms', 'sentences')
        }
        result[case]['early'] = sum(r['before_tail'] for r in rows)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before', action='store_true')
    parser.add_argument('--samples', type=int, default=5)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error('样本数须为正')
    with redirect_stdout(sys.stderr):
        metrics = asyncio.run(benchmark(args))
    print(json.dumps(metrics, ensure_ascii=False, indent=2))
