"""生成独立演示的原创合成音轨；不下载歌曲、不克隆人声。输出仅在 .env-local。"""
from pathlib import Path
import wave

import numpy as np


def main():
    out = Path(__file__).resolve().parents[2] / '.env-local/song-demo'
    out.mkdir(parents=True, exist_ok=True)
    rate, duration = 44100, 32
    piano = np.zeros(rate * duration)
    voice = np.zeros_like(piano)

    def frequency(midi):
        return 440 * 2 ** ((midi - 69) / 12)

    chords = [(60, 64, 67, 72), (57, 60, 64, 69),
              (53, 57, 60, 65), (55, 59, 62, 67)]
    for beat in range(96):
        at = beat * .3
        note = chords[(beat // 8) % 4][beat % 4]
        t = np.arange(int(rate * min(1.4, duration - at))) / rate
        f = frequency(note)
        tone = sum(np.sin(2 * np.pi * f * k * t) / k ** 1.8 for k in range(1, 6))
        envelope = (1 - np.exp(-t * 150)) * np.exp(-t * 3.6)
        begin = int(at * rate)
        piano[begin:begin + len(t)] += .17 * tone * envelope
    melody = [72, 76, 79, 76, 74, 72, 69, 72, 77, 76, 74, 71, 72]
    for n, note in enumerate(melody * 2):
        at = 5 + n * .8
        t = np.arange(int(rate * .65)) / rate
        f = frequency(note)
        tone = sum(np.sin(2 * np.pi * f * k * t) * (
            .08 + np.exp(-((f * k - 800) / 400) ** 2) +
            .5 * np.exp(-((f * k - 1200) / 500) ** 2)) / k
            for k in range(1, 12))
        envelope = np.minimum(1, t / .08) * np.minimum(1, (.65 - t) / .12)
        begin = int(at * rate)
        voice[begin:begin + len(t)] += .14 * tone * envelope
    fade = np.minimum(1, np.arange(len(piano)) / rate) * np.minimum(
        1, (len(piano) - np.arange(len(piano))) / (2 * rate))
    for name, signal in [('demo-piano-vowels.wav', piano + voice), ('demo-vowels.wav', voice)]:
        pcm = (np.clip(signal * fade, -.9, .9) * 32767).astype('<i2')
        with wave.open(str(out / name), 'wb') as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(rate)
            audio.writeframes(pcm.tobytes())
    print('已生成32秒合成钢琴/元音和同起点元音轨')


if __name__ == '__main__':
    main()
