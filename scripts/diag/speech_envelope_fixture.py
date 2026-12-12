"""从本机已校验的公开回放截取 2.4 秒原声，只交给静音诊断子进程。"""

import base64
import io
import json
import sys
import wave

import numpy as np
from speaker_replay import clip

from yuiro.audio.providers import TTSProvider


def audio_parts(name):
    _, audio = clip(name)
    result = []
    for i in range(5):
        start = 32000 + i * 15360
        part = audio[start:start + 15360]
        assert len(part) == 15360
        samples = np.frombuffer(part, dtype="<i2").astype(np.float32) / 32768
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as output:
            output.setparams((1, 2, 16000, 0, "NONE", ""))
            output.writeframes(part)
        result.append({
            "wav": base64.b64encode(buffer.getvalue()).decode("ascii"),
            "volumes": TTSProvider._slice_rms(samples, 16000, 20),
            "streaming": True, "stream_id": "probe", "slice_ms": 20, "sample_rate": 16000,
        })
    return result


if __name__ == "__main__":
    # 由父进程在内存管道接收，不将音频写进可见日志。
    if sys.argv[1:] != ["--pipe"] or sys.stdout.isatty():
        raise SystemExit("仅供 --lips --speech 静音回放调用")
    print(json.dumps([audio_parts(key) for key in ("a", "b")]))
