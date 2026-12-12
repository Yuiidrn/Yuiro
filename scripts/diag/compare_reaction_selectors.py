"""同一语境门控、同一合成样例下对照两种本地候选；不接触真实用户文本。"""
import json
import time
from pathlib import Path

from performance_semantics_bench import CASES
from performance_semantics_verify import NEW_CASES
from reachy_gestures_bench import FRESH
from yuiro.avatar.gesture_semantics import GestureClassifier
from yuiro.avatar.semantics import SemanticReactionSelector

ROOT = Path(__file__).resolve().parents[2]


def main():
    report = {'scope': 'same production context guard, synthetic samples; not independent model-training holdout', 'models': {}}
    for name, cls, directory in [('prototype', SemanticReactionSelector, 'performance-minilm'),
                                 ('trained', GestureClassifier, 'performance-reachy')]:
        started = time.perf_counter()
        model = cls(ROOT / '.env-local/models' / directory)
        summary = {'load_ms': round((time.perf_counter() - started) * 1000, 2), 'sets': {}}
        for group, cases in [('old_development', CASES), ('old_new', NEW_CASES), ('new_frozen', FRESH)]:
            rows = []
            for expected, text in cases:
                started = time.perf_counter()
                result = model.choose(text)
                prediction = result.get('category', 'neutral') if result['status'] == 'selected' else 'neutral'
                rows.append({'expected': expected, 'text': text, 'prediction': prediction, **result,
                             'ms': round((time.perf_counter() - started) * 1000, 2)})
            selected = [row for row in rows if row['status'] == 'selected']
            summary['sets'][group] = {'count': len(rows), 'selected': len(selected),
                                     'correct_selected': sum(row['prediction'] == row['expected'] for row in selected),
                                     'false_emotion_on_neutral': sum(row['expected'] == 'neutral' for row in selected),
                                     'missed_non_neutral': sum(row['prediction'] == 'neutral' and row['expected'] != 'neutral' for row in rows),
                                     'rows': rows}
        report['models'][name] = summary
        print(name, {key: {k: v for k, v in val.items() if k != 'rows'} for key, val in summary['sets'].items()})
        del model
    (ROOT / 'docs/plan/2026-12-04-reaction-selector-comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
