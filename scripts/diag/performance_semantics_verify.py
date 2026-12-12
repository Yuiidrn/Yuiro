"""验证生产候选器：开发样例与冻结规则后的新增样例分开，不宣称泛化准确率。"""
import json,os,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'engine'))
from yuiro.avatar.semantics import SemanticReactionSelector
from performance_semantics_bench import CASES

NEW_CASES=[
 ('concern','今天像被抽空了一样，什么都不想做。'),
 ('concern','努力了很久还是被拒绝，心里堵得慌。'),
 ('concern','大事な約束を忘れられて、寂しかった。'),
 ('concern','誰かに少しだけ慰めてほしい。'),
 ('joy','之前害怕做不好的事情，今天居然顺利做好了！'),
 ('joy','拿到录取通知的那一刻，我差点跳起来。'),
 ('joy','ずっと夢だったことが、やっと叶ったよ。'),
 ('warm','还好你一直愿意听我说话。'),
 ('warm','そばにいてくれるだけで十分だよ。'),
 ('reflect','留下来还是去新的地方，我一直想不明白。'),
 ('neutral','小说里主角刚刚失去了朋友。'),
 ('neutral','请把网页的文字整理成表格。'),
 ('neutral','关闭音乐，然后打开浏览器。'),
 ('neutral','最近我没有失眠了，睡得很好。'),
 ('neutral','我不是在倾诉，只是在测试这个词。'),
 ('neutral','彼女は悲しいと言っていた。'),
 ('neutral','这是角色台词：我非常喜欢你。'),
 ('neutral','今日はニュースを検索してほしい。'),
 ('neutral','下一首歌的名字叫开心。'),
 ('neutral','人造卫星进入了预定轨道。'),
]

def main():
 path=Path(os.environ.get('YUIRO_MODELS_DIR',ROOT/'.env-local/models'))/'performance-minilm'
 started=time.perf_counter();selector=SemanticReactionSelector(path);load=(time.perf_counter()-started)*1000
 report={'scope':'production guarded CPU candidate selector, offline synthetic samples, similarity not probability','load_ms':round(load,2),'sets':{}}
 for name,cases in [('development',CASES),('new_after_frozen_gate',NEW_CASES)]:
  rows=[]
  for expected,text in cases:
   now=time.perf_counter();result=selector.choose(text)
   rows.append({'expected':expected,'text':text,**result,'ms':round((time.perf_counter()-now)*1000,2)})
  selected=[r for r in rows if r['status']=='selected']
  report['sets'][name]={'count':len(rows),'selected':len(selected),'correct_selected':sum(r['category']==r['expected'] for r in selected),
   'false_emotion_on_neutral':sum(r['expected']=='neutral' for r in selected),'rows':rows}
 (ROOT/'docs/plan/2026-12-04-performance-semantics-guarded.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print({name:{k:v for k,v in s.items() if k!='rows'} for name,s in report['sets'].items()})

if __name__=='__main__':main()
