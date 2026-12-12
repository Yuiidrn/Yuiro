"""离线候选实验，不接首音主路；通用多语种相似度不等于已训练的情绪模型。"""
import json,os,time
from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

PROTOTYPES={
 'concern':['我今天心里很难受，想找人安慰。','我很疲倦，遇到了挫折。','我被误会了，心里很委屈。','今日はつらくて落ち込んでいる。','大切な人を失って悲しい。'],
 'joy':['今天我终于成功了，非常开心。','努力得到回报，我很满足。','我顺利完成了目标。','試験に合格して嬉しい。'],
 'warm':['谢谢你陪我，有你真好。','我喜欢和你在一起。','あなたがいてくれて安心する。'],
 'reflect':['我在考虑怎么选择，拿不定主意。','这件事让我困惑，需要想想。','どちらを選ぼうか迷っている。'],
 'neutral':['今天的天气不错。','请帮我查资料。','我正在看一篇文章。','这是一个词语解释问题。','今日は普通の一日です。'],
}
CASES=[
 ('concern','今天忙了一整天，回家只想缩在被子里。'),('concern','本来很期待的事情泡汤了，心里空落落的。'),
 ('concern','大家误会了我的意思，真的很委屈。'),('concern','今日は何をやってもうまくいかなくて、へこんでる。'),
 ('concern','もうくたくただよ。少しだけ話を聞いて。'),
 ('joy','忙了两周的作品终于交上去啦！'),('joy','成绩比我预想的好太多了！'),('joy','頑張ってよかった、やっと報われた。'),
 ('warm','你愿意听我说这些，我真的很感激。'),('warm','君と話すとほっとする。'),
 ('reflect','两种方案各有好处，我还在纠结。'),('reflect','どうしたらいいのかな、まだ決められない。'),
 ('neutral','解释“心情失落”这个词。'),('neutral','他在故事里说“我特别难过”。'),('neutral','我并不难过，事情已经解决了。'),
 ('neutral','把“我今天很伤心”翻译成日语。'),('neutral','请查一下明天的天气。'),('neutral','这首曲子的高潮在一分钟以后。'),
 ('neutral','私は悲しくない。'),('neutral','嬉しいという言葉の意味を教えて。'),
]

def main():
 root=Path(__file__).resolve().parents[2]
 path=Path(os.environ.get('YUIRO_MODELS_DIR',root/'.env-local/models'))/'performance-minilm'
 started=time.perf_counter();tokenizer=Tokenizer.from_file(str(path/'tokenizer.json'))
 tokenizer.enable_truncation(max_length=128);tokenizer.enable_padding(pad_id=tokenizer.token_to_id('<pad>') or 1,pad_token='<pad>')
 opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
 session=ort.InferenceSession(str(path/'onnx/model_quint8_avx2.onnx'),sess_options=opts,providers=['CPUExecutionProvider'])
 load_ms=(time.perf_counter()-started)*1000
 def embed(texts):
  encoded=tokenizer.encode_batch(texts);ids=np.asarray([x.ids for x in encoded],dtype=np.int64)
  mask=np.asarray([x.attention_mask for x in encoded],dtype=np.int64)
  inputs={'input_ids':ids,'attention_mask':mask,'token_type_ids':np.zeros_like(ids)}
  out=session.run(None,{x.name:inputs[x.name] for x in session.get_inputs()})[0]
  vectors=(out*mask[:,:,None]).sum(axis=1)/np.maximum(mask.sum(axis=1,keepdims=True),1) if out.ndim==3 else out
  return vectors/np.maximum(np.linalg.norm(vectors,axis=1,keepdims=True),1e-8)
 labels=[];texts=[]
 for label,examples in PROTOTYPES.items():labels.extend([label]*len(examples));texts.extend(examples)
 bank=embed(texts);rows=[];times=[]
 for expected,text in CASES:
  start=time.perf_counter();v=embed([text])[0];elapsed=(time.perf_counter()-start)*1000;times.append(elapsed)
  similarity=bank@v;scores={label:max(float(similarity[i]) for i,x in enumerate(labels) if x==label) for label in PROTOTYPES}
  ranked=sorted(scores,key=scores.get,reverse=True)
  rows.append({'expected':expected,'text':text,'predicted':ranked[0],'score':round(scores[ranked[0]],4),
    'margin':round(scores[ranked[0]]-scores[ranked[1]],4),'milliseconds':round(elapsed,2)})
 accuracy=sum(r['expected']==r['predicted'] for r in rows)/len(rows)
 report={'scope':'offline quantized multilingual embedding + nearest own prototype, no fine-tuned emotion classifier; no production wiring',
  'source':'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 via ModelScope',
  'load_ms':round(load_ms,2),'threads':2,'sample_count':len(rows),'accuracy':accuracy,
  'warm_p50_ms':round(float(np.median(times)),2),'warm_p95_ms':round(float(np.percentile(times,95)),2),
  'false_emotion_on_neutral':sum(r['expected']=='neutral' and r['predicted']!='neutral' for r in rows),'rows':rows,
  'limitations':['Small manually authored held-out set; no production accuracy claim','Similarity is not calibrated confidence','Cold process imports excluded from load_ms']}
 (root/'docs/plan/2026-12-04-performance-semantics-bench.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print({k:v for k,v in report.items() if k not in ['rows','limitations']})

if __name__=='__main__':main()
