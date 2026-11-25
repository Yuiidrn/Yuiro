"""有限真实供给采样：不播放、不采音、不改配置，不重试失败请求。"""
import asyncio
import io
import json
import sys
import time
import wave
from dataclasses import replace
from pathlib import Path

sys.path.insert(0, str(Path('engine').resolve()))
from yuiro.audio.fish import build_fish_provider
from yuiro.audio.fish_transport import close_fish_http_client
from yuiro.characters import CharacterStore
from yuiro.config import load_config


async def main():
    path = Path('engine/config.toml')
    cfg = CharacterStore(path).resolve('hotaru', load_config(path, with_character=False))
    rows = []
    texts = ['こんにちは、今日はいい天気ですね。',
             '昔々、山のふもとの小さな村に一人の女の子が住んでいました。ある日、小鳥を見つけました。']
    for transport in ('http', 'websocket'):
        tts = build_fish_provider(replace(cfg.tts, fish_transport=transport, segment_streaming=True))
        for index, text in enumerate(texts):
            start = time.monotonic()
            row = {'transport': transport, 'sample': index + 1, 'text': 'short' if index == 0 else 'long',
                   'connection': 'first' if index == 0 else ('pooled' if transport == 'http' else 'new'),
                   'chunks': 0, 'audio_s': 0.0, 'first_s': None, 'max_gap_s': 0.0, 'status': 'ok'}
            session = None
            try:
                async with asyncio.timeout(25):
                    if transport == 'websocket':
                        session = tts.open_sentence_session()
                        async def source(value):
                            yield value
                        stream = session.stream(source(text))
                    else:
                        stream = tts.synthesize_stream(text)
                    last = None
                    async for segment in stream:
                        now = time.monotonic() - start
                        if row['first_s'] is None:
                            row['first_s'] = round(now, 3)
                        if last is not None:
                            row['max_gap_s'] = max(row['max_gap_s'], round(now - last, 3))
                        last = now
                        with wave.open(io.BytesIO(segment.wav), 'rb') as wav:
                            row['audio_s'] += wav.getnframes() / wav.getframerate()
                        row['chunks'] += 1
            except TimeoutError:
                row['status'] = 'timeout'
            except Exception as exc:  # noqa: BLE001 — 只记录类型，不泄露凭证和文本。
                row['status'] = type(exc).__name__
            finally:
                if session is not None:
                    await session.close()
            row['elapsed_s'] = round(time.monotonic() - start, 3)
            row['audio_s'] = round(row['audio_s'], 3)
            rows.append(row)
            print(json.dumps(row), flush=True)
    await close_fish_http_client()
    Path('docs/plan/2026-11-24-fish-supply-matrix.json').write_text(
        json.dumps({'scope': '4 sequential requests; no playback or microphone; max 25s each',
                    'samples': rows}, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    asyncio.run(main())
