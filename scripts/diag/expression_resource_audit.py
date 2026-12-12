"""盘点exp3写入域；静态重叠不能直接当作渲染冲突或可叠加证明。"""
import json
from pathlib import Path


def audit():
    rows = []
    for role, root in [
        ('hiyori', Path('shell/src/renderer/public/live2d/hiyori')),
        ('hotaru', Path('shell/src/renderer/public/live2d/Hotaru Shiomi/016_live_01')),
    ]:
        expressions = []
        for path in sorted(root.rglob('*.exp3.json')):
            data = json.loads(path.read_text(encoding='utf-8-sig'))
            parameters = data.get('Parameters', [])
            effective = [p['Id'] for p in parameters if
                         p.get('Blend', 'Add') not in ('Add', 'Multiply') or
                         (p.get('Blend', 'Add') == 'Add' and abs(p['Value']) > 1e-5) or
                         (p.get('Blend') == 'Multiply' and abs(p['Value'] - 1) > 1e-5)]
            expressions.append(dict(name=path.stem, file=path.as_posix(),
                                    fade_in_s=data.get('FadeInTime'),
                                    fade_out_s=data.get('FadeOutTime'),
                                    ids=sorted(p['Id'] for p in parameters),
                                    effective_ids=sorted(effective)))
        pairs = []
        for i, a in enumerate(expressions):
            for b in expressions[i + 1:]:
                shared = set(a['ids']) & set(b['ids'])
                effective = set(a['effective_ids']) & set(b['effective_ids'])
                if shared:
                    pairs.append(dict(a=a['name'], b=b['name'], shared=len(shared),
                                      effective_shared=sorted(effective)))
        rows.append(dict(role=role, expressions=expressions, overlapping_pairs=pairs))
    output = Path('docs/plan/2026-12-04-expression-conflicts.json')
    output.write_text(json.dumps(dict(scope='static exp3 overlap; Add0 and Multiply1 excluded from effective domains; not rendered compatibility', roles=rows),
                                     ensure_ascii=False, indent=2), encoding='utf-8')
    for row in rows:
        print(row['role'], 'expressions', len(row['expressions']), 'overlap pairs',
              len(row['overlapping_pairs']), 'effective overlap pairs',
              sum(bool(p['effective_shared']) for p in row['overlapping_pairs']))


if __name__ == '__main__':
    audit()
