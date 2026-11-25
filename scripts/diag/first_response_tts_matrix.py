"""固定已准备日语输入的有界真实采样；不播放、不采音、不重试，不修改角色配置。"""
import asyncio
import contextlib
import io
import json
import sys
import time
import wave
from dataclasses import replace
from datetime import datetime, UTC
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))
from yuiro.audio.fish import build_fish_provider
from yuiro.audio.fish_transport import close_fish_http_client
from yuiro.characters import CharacterStore
from yuiro.config import load_config

SHORT = 'こんにちは、今日はいい天気ですね。'
LONG = '昔々、山のふもとの小さな村に一人の女の子が住んでいました。ある日、小鳥を見つけました。'

async def main():
    path = ROOT / 'engine/config.toml'
    cfg = CharacterStore(path).resolve('hotaru', load_config(path, with_character=False))
    short_only='--http-short-only' in sys.argv
    out = ROOT / ('docs/plan/2026-11-25-fixed-japanese-tts-key-timing.json' if short_only else 'docs/plan/2026-11-25-fixed-japanese-tts.json')
    report = {'captured_at_utc':datetime.now(UTC).isoformat(),
              'scope':'fixed Japanese; first/pool refers to this process connection, not service/model cache; 25s/request; no retries/playback/mic',
              'inputs':{'short':SHORT,'long':LONG},'samples':[]}
    cases = [('http','short',SHORT),('http','short',SHORT),('http','short',SHORT),
             ('http','long',LONG),('http','long',LONG),
             ('http','split',SHORT),('websocket','short',SHORT),('websocket','short',SHORT)]
    if short_only: cases=cases[:3]
    providers = {}
    for number,(transport,kind,text) in enumerate(cases,1):
        first = transport not in providers
        if first:
            providers[transport] = build_fish_provider(replace(cfg.tts,fish_transport=transport,segment_streaming=True))
        provider = providers[transport]
        row = {'sample':number,'transport':transport,'input':kind,
               'connection':'new' if first or transport=='websocket' else 'pool-reuse',
               'status':'ok','first_playable_s':None,'chunks':0,'audio_s':0.,'max_gap_s':0.,'arrivals_s':[]}
        start=time.perf_counter();session=None;last=None
        try:
            async with asyncio.timeout(25):
                if transport=='websocket':
                    session=provider.open_sentence_session()
                    async def source():
                        yield text
                    stream=session.stream(source())
                elif kind=='split':
                    from yuiro.audio.output import sentence_audio
                    async def source():
                        yield SHORT
                        yield '一緒にゆっくり休みましょう。'
                    stream=sentence_audio(provider,source())
                else:
                    stream=provider.synthesize_stream(text)
                async with contextlib.aclosing(stream):
                    async for part in stream:
                        at=time.perf_counter()-start
                        row['arrivals_s'].append(round(at,4))
                        if row['first_playable_s'] is None:
                            row['first_playable_s']=round(at,4)
                        if last is not None:
                            row['max_gap_s']=max(row['max_gap_s'],round(at-last,4))
                        last=at
                        if part.timings:
                            row.setdefault('provider_timings',[]).append(part.timings)
                        with wave.open(io.BytesIO(part.wav)) as wav:
                            row['audio_s']+=wav.getnframes()/wav.getframerate()
                        row['chunks']+=1
        except TimeoutError:
            row['status']='timeout'
        except Exception as exc:
            row['status']=type(exc).__name__
        finally:
            if session is not None:
                await session.close()
        row['elapsed_s']=round(time.perf_counter()-start,4)
        row['audio_s']=round(row['audio_s'],4)
        row['supply_audio_per_wall']=round(row['audio_s']/max(.001,row['elapsed_s']),4)
        row['failure_or_slow']=row['status']!='ok' or row['supply_audio_per_wall']<1 or row['max_gap_s']>1
        report['samples'].append(row)
        out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
        print(json.dumps({k:v for k,v in row.items() if k not in ['arrivals_s','provider_timings']}),flush=True)
    await close_fish_http_client()

if __name__=='__main__':
    asyncio.run(main())
