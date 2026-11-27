"""同一合成日志对比HEAD与当前回放，tracemalloc只量Python分配峰值。"""
import gc
import json
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))
from yuiro.runtime.event_log import EventLog


def main():
    source = subprocess.run(['git', 'show', 'HEAD:engine/yuiro/runtime/event_log.py'],
                            cwd=ROOT, check=True, capture_output=True, encoding='utf-8').stdout
    namespace = {'__name__': 'replay_baseline'}
    exec(compile(source, 'HEAD:event_log.py', 'exec'), namespace)
    report = {'scope': 'synthetic replay peak allocation, not Engine RSS', 'runs': {}}
    with tempfile.TemporaryDirectory(dir=ROOT / '.env-local', prefix='replay-probe-') as folder:
        old = namespace['EventLog'](store_dir=folder)
        new = EventLog(store_dir=folder)
        with new._path('probe').open('w', encoding='utf-8') as stream:
            for i in range(3000):
                stream.write(json.dumps({'type': 'test', 'generation': i,
                                         'payload': {'text': 'x'*4096}})+'\n')
        report['file_bytes'] = new._path('probe').stat().st_size
        for label, log in [('before', old), ('after', new)]:
            rows = []
            for _ in range(3):
                gc.collect()
                tracemalloc.start()
                start = time.perf_counter()
                result = log.load('probe', limit=20)
                elapsed = (time.perf_counter()-start)*1000
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
                assert [r['generation'] for r in result] == list(range(2980, 3000))
                rows.append({'peak_bytes': peak, 'elapsed_ms': round(elapsed, 2)})
                del result
            report['runs'][label] = {'samples': rows,
                'median_peak_bytes': statistics.median(r['peak_bytes'] for r in rows),
                'median_ms': statistics.median(r['elapsed_ms'] for r in rows)}
    out = ROOT / 'docs/plan/2026-11-26-event-replay-memory.json'
    out.write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps(report))


if __name__ == '__main__':
    main()
