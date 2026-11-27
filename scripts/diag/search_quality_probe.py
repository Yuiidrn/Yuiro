"""四题、两种query的短检索诊断；公开结果留证，不记录密钥。

domain/词面覆盖是代理指标，不冒充人工相关性或开放网络Recall。
"""
import asyncio
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'engine'))


async def main():
    from yuiro.keychain import load_search_key
    from yuiro.tools.web_tool import DeepSeekSearchProvider, WebSearchTool

    today = datetime.now(ZoneInfo('Asia/Shanghai')).date().isoformat()
    cases = [
        ('taskgroup', 'Python asyncio TaskGroup 官方 文档',
         'site:docs.python.org/3/library/asyncio-task.html TaskGroup',
         'docs.python.org', ['taskgroup', 'async with', 'cancel']),
        ('fts5', 'SQLite FTS5 bm25 官方文档',
         'site:sqlite.org/fts5.html bm25', 'sqlite.org', ['fts5', 'bm25', 'rank']),
        ('vue', 'Vue watch watchEffect 区别 官方文档',
         'site:vuejs.org/guide/essentials/watchers.html watchEffect watch',
         'vuejs.org', ['watcheffect', 'watch', 'depend']),
        ('news', f'今天 人工智能 新闻 {today}',
         f'今天 人工智能 模型 发布 新闻 {today}', '',
         ['人工智能', '模型', '发布']),
    ]
    provider = DeepSeekSearchProvider(api_key=load_search_key(), max_attempts=2)
    tool = WebSearchTool(provider=provider)
    report = {'as_of': today, 'scope': '4 fixed topics, paired queries; no LLM answer evaluation',
              'runs': []}
    for cid, base, focused, domain, facets in cases:
        for variant, query in [('baseline', base), ('focused', focused)]:
            start = time.perf_counter()
            payload = json.loads(await tool.run({'query': query}, 'quality-probe'))
            rows = payload.get('results', [])
            text = '\n'.join(r.get('title', '') + ' ' + r.get('snippet', '') for r in rows).lower()
            domains = [urlsplit(r.get('url', '')).hostname or '' for r in rows]
            report['runs'].append({
                'case': cid, 'variant': variant, 'query': query,
                'elapsed_ms': round((time.perf_counter()-start)*1000, 2),
                'docs_domain_hit': any(d == domain or d.endswith('.'+domain) for d in domains) if domain else None,
                'lexical_facet_coverage': sum(f.lower() in text for f in facets)/len(facets),
                'facets': facets, 'payload': payload,
            })
    path = ROOT / 'docs/plan/2026-11-26-search-quality.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps([{k: r[k] for k in ('case', 'variant', 'elapsed_ms', 'docs_domain_hit',
                                        'lexical_facet_coverage')} for r in report['runs']]))


if __name__ == '__main__':
    asyncio.run(main())
