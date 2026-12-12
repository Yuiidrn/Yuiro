"""专用say/react模型离线对照；不接Agent、不写用户记忆、不触发动作。"""
import json
import time
from pathlib import Path


from performance_semantics_bench import CASES
from performance_semantics_verify import NEW_CASES

ROOT = Path(__file__).resolve().parents[2]
from yuiro.avatar.gesture_semantics import GestureClassifier, THRESHOLD
FRESH = [
    ('concern', '今天被同事当众指责，感觉特别委屈。'),
    ('concern', '最近总是凌晨醒来，再也睡不着。'),
    ('concern', '爸爸住院了，我脑子里乱糟糟的。'),
    ('concern', '信頼していた友達に裏切られた。'),
    ('concern', '一人で頑張るのに疲れてしまった。'),
    ('joy', '等了三个月，终于拿到驾照了！'),
    ('joy', '我的作品被选进展览啦！'),
    ('joy', '長い練習が実って、コンクールで優勝した！'),
    ('warm', '每次和你聊完，心里都会安定很多。'),
    ('warm', 'いつも話を聞いてくれて、本当に助かってる。'),
    ('reflect', '两个工作机会都不错，我不知道该怎么选。'),
    ('reflect', '今の生活を変えるべきか、迷っている。'),
    ('neutral', '把这段录音转换成文字。'),
    ('neutral', '今日の気温を調べて。'),
    ('neutral', '考试已经结束，成绩下周公布。'),
    ('neutral', '这部电影中的人物非常伤心。'),
    ('neutral', '请解释一下焦虑和紧张有什么区别。'),
    ('neutral', '我并没有生气，只是声音有点大。'),
    ('neutral', '请翻译：我失去了最好的朋友。'),
    ('neutral', '气象卫星每九十分钟绕地球一周。'),
]


def main():
    started = time.perf_counter()
    model = GestureClassifier(ROOT / '.env-local/models/performance-reachy')
    report = dict(scope='offline synthetic evaluation; pretrained robot labels remapped, not calibrated Yuiro emotions',
                  threshold=THRESHOLD, load_ms=round((time.perf_counter() - started) * 1000, 2), sets={})
    for name, cases in [('previous_development', CASES), ('previous_new', NEW_CASES), ('fresh_frozen', FRESH)]:
        rows = []
        for expected, text in cases:
            started = time.perf_counter()
            result = model.classify(text)
            rows.append(dict(text=text, expected=expected, **result,
                             ms=round((time.perf_counter() - started) * 1000, 2)))
        selected = [row for row in rows if row['category'] != 'neutral']
        report['sets'][name] = dict(count=len(rows), selected=len(selected),
                                   correct_selected=sum(row['category'] == row['expected'] for row in selected),
                                   false_emotion_on_neutral=sum(row['expected'] == 'neutral' for row in selected), rows=rows)
    (ROOT / 'docs/plan/2026-12-04-reachy-semantics-bench.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print('load_ms', report['load_ms'])
    for name, result in report['sets'].items():
        print(name, {key: value for key, value in result.items() if key != 'rows'})


if __name__ == '__main__':
    main()
