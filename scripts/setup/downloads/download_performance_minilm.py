"""仅下载表演选择实验所需的量化ONNX与tokenizer，优先ModelScope，缓存留在项目内。"""
import hashlib
import json
import os
import urllib.parse
import urllib.request
from pathlib import Path

REPO='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
FILES=['onnx/model_quint8_avx2.onnx','tokenizer.json','tokenizer_config.json',
       'special_tokens_map.json','config.json','README.md']

def main():
    root=Path(__file__).resolve().parents[3]
    target=Path(os.environ.get('YUIRO_MODELS_DIR',root/'.env-local/models'))/'performance-minilm'
    target.mkdir(parents=True,exist_ok=True)
    base=f'https://modelscope.cn/api/v1/models/{REPO}/repo'
    with urllib.request.urlopen(base+'/files?Revision=master&Recursive=true',timeout=20) as r:
        catalog={f['Path']:f for f in json.load(r)['Data']['Files']}
    manifest=[]
    for name in FILES:
        entry=catalog[name];dest=target/name;dest.parent.mkdir(parents=True,exist_ok=True)
        expected=entry.get('Sha256') or entry.get('SHA256')
        if not dest.exists() or dest.stat().st_size!=entry['Size']:
            query=urllib.parse.urlencode({'Revision':'master','FilePath':name})
            temp=dest.with_suffix(dest.suffix+'.partial')
            with urllib.request.urlopen(base+'?'+query,timeout=45) as r,temp.open('wb') as out:
                while data:=r.read(1024*1024):out.write(data)
            if temp.stat().st_size!=entry['Size']:raise ValueError('下载大小不符: '+name)
            temp.replace(dest)
        sha=hashlib.sha256(dest.read_bytes()).hexdigest()
        if expected and sha!=expected:raise ValueError('下载哈希不符: '+name)
        manifest.append({'file':name,'bytes':dest.stat().st_size,'sha256':sha,'source_sha256':expected})
        print('ready',name,dest.stat().st_size,flush=True)
    (target/'source.json').write_text(json.dumps({'repo':REPO,'mirror':'ModelScope','files':manifest},indent=2),encoding='utf-8')

if __name__=='__main__':main()
