"""本地表演分类离线实验：从ModelScope取量化模型，不下载机器人动作/训练权重。"""
import hashlib
import json
import urllib.parse
import urllib.request
from pathlib import Path

REPO = 'HuggingFaceM4/reachy-gestures'
FILES = ['README.md', 'config.json', 'gesture_heads.npz', 'gesture_labels.json',
         'tokenizer.json', 'tokenizer_config.json', 'model_qint8.onnx']


def main():
    root = Path(__file__).resolve().parents[3]
    target = root / '.env-local/models/performance-reachy'
    target.mkdir(parents=True, exist_ok=True)
    base = f'https://modelscope.cn/api/v1/models/{REPO}/repo'
    with urllib.request.urlopen(base + '/files?Revision=master&Recursive=true', timeout=20) as r:
        catalog = {f['Path']: f for f in json.load(r)['Data']['Files']}
    records = []
    for name in FILES:
        entry = catalog[name]
        expected = entry['Sha256']
        dest = target / name
        if not dest.exists() or hashlib.sha256(dest.read_bytes()).hexdigest() != expected:
            query = urllib.parse.urlencode({'Revision': entry['Revision'], 'FilePath': name})
            temp = dest.with_suffix(dest.suffix + '.partial')
            with urllib.request.urlopen(base + '?' + query, timeout=60) as r, temp.open('wb') as out:
                while data := r.read(1024 * 1024):
                    out.write(data)
            if temp.stat().st_size != entry['Size'] or hashlib.sha256(temp.read_bytes()).hexdigest() != expected:
                raise ValueError('模型文件校验失败: ' + name)
            temp.replace(dest)
        if name == 'README.md' and 'license: apache-2.0' not in dest.read_text(encoding='utf-8'):
            raise ValueError('模型授权需要重新核对')
        records.append(dict(file=name, revision=entry['Revision'], sha256=expected, bytes=entry['Size']))
        print('ready', name, entry['Size'], flush=True)
    (target / 'source.json').write_text(json.dumps(dict(repo=REPO, mirror='ModelScope', files=records), indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
