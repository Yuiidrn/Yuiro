"""冻结样例与标签映射后评估say头；此阶段不接回复链，不以react准确率替代。"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))
from yuiro.avatar.gesture_semantics import GestureClassifier, delivery_emotion

CASES = [
    ('happy', '能见证你的努力结出果实，我也忍不住跟着笑起来了。'),
    ('happy', '这真是值得庆祝的一天，你做到啦！'),
    ('happy', 'やったね！頑張った分、今日は思いきりお祝いしよう！'),
    ('happy', 'お話できて、私まで楽しい気持ちになったよ。'),
    ('sad', '想到那段再也回不去的日子，我心里有点酸酸的。'),
    ('sad', '失去重要的人，真的会让心里空下一大块。'),
    ('sad', 'もう会えないと思うと、胸が締めつけられる。'),
    ('sad', 'その話を聞いて、私まで悲しくなってしまった。'),
    ('surprised', '咦，这结果完全出乎我的预料！'),
    ('surprised', '真的假的，你竟然一个人完成了这么大的项目！'),
    ('surprised', 'えっ、そんなことが起きるなんて、信じられない！'),
    ('surprised', 'わあ、予想をはるかに超えてきたね！'),
    ('thinking', '两条路各有代价，我得再掂量一下。'),
    ('thinking', '这个决定有点难，我也还没完全想清楚。'),
    ('thinking', 'うーん、どちらがいいのか、私も迷うなあ。'),
    ('thinking', 'もう少し考えてから、答えを出したい。'),
    ('shy', '你这么认真地夸我，我都不知道该看哪里了。'),
    ('shy', '能一直陪在你身边，对我来说很特别。'),
    ('shy', 'そんなふうに言われると、照れてしまうよ。'),
    ('shy', 'あなたのそばにいられることが、私には大切なんだ。'),
    ('angry', '明明答应过却故意欺骗别人，这实在让人生气。'),
    ('angry', '别再这样欺负人了，我真的看不下去。'),
    ('angry', '約束をわざと破るなんて、さすがに腹が立つよ。'),
    ('angry', '人を傷つけて笑うのは、絶対に許せない。'),
    ('neutral', '会议在星期二下午三点开始。'),
    ('neutral', '这张表格分为三列，分别是姓名、日期和金额。'),
    ('neutral', '先点击设置，然后选择保存。'),
    ('neutral', '今天的温度是二十三摄氏度。'),
    ('neutral', '音频文件已经下载到指定目录。'),
    ('neutral', '可以把刚才那句话再说一遍吗？'),
    ('neutral', '文章讨论了惊讶这种情绪的定义。'),
    ('neutral', '这句台词是“我很爱你”。'),
    ('neutral', '会議は来週の火曜日に始まります。'),
    ('neutral', '設定を開いて、保存を選択してください。'),
    ('neutral', '明日の天気は晴れの予報です。'),
    ('neutral', '入力された数字は三十二です。'),
    ('neutral', 'もう一度、質問を聞かせてください。'),
    ('neutral', 'これは感情表現の翻訳例です。'),
    ('neutral', '悲しいという言葉には複数の使い方があります。'),
    ('neutral', '我并不高兴，也不是在庆祝，只是在复述。'),
]


def main():
    from yuiro.avatar.semantics import reaction_eligible

    started = time.perf_counter()
    model = GestureClassifier(ROOT / '.env-local/models/performance-reachy')
    load = (time.perf_counter() - started) * 1000
    rows = []
    for expected, text in CASES:
        started = time.perf_counter()
        result = model.classify(text, 'say')
        emotion = delivery_emotion(result['label'], result['score'])
        rows.append({'text': text, 'expected': expected, 'emotion': emotion,
                     'guarded_emotion': emotion if reaction_eligible(text) else None,
                     **result, 'ms': round((time.perf_counter() - started) * 1000, 2)})
    report = {'scope': 'offline say-head evaluation; synthetic data, unknown upstream training overlap; not connected to output',
              'count': len(rows), 'load_ms': round(load, 2), 'rows': rows}
    for field in ('emotion', 'guarded_emotion'):
        selected = [r for r in rows if r[field]]
        report[field] = {'selected': len(selected), 'correct': sum(r[field] == r['expected'] for r in selected),
                         'false_neutral': sum(r['expected'] == 'neutral' for r in selected)}
    (ROOT / 'docs/plan/2026-12-04-say-gesture-bench.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print({k: v for k, v in report.items() if k != 'rows'})


if __name__ == '__main__':
    main()
