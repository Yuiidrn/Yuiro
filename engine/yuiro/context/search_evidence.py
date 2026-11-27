"""检索时间意图与小上下文证据投影；不执行网络请求。"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta, timezone

_DATE = re.compile(r"(20\d{2})[-年/](\d{1,2})[-月/](\d{1,2})日?")


def requested_day(query: str, now: datetime | None = None) -> date | None:
    explicit = list(_DATE.finditer(query))
    if explicit:
        if len({m.groups() for m in explicit}) > 1 or re.search(
            r"\d(?:日|号)?\s*(?:至|到|~|～|—)\s*\d", query
        ):
            return None  # 范围不能误当作某一天；保留原query，不承诺单日鲜度。
        return date(*(int(v) for v in explicit[-1].groups()))
    today = (now or datetime.now(UTC)).astimezone(timezone(timedelta(hours=8))).date()
    for word, days in [("前天", 2), ("昨天", 1), ("今天", 0), ("今日", 0)]:
        if word in query:
            return today - timedelta(days=days)
    return None


def is_generic_briefing(query: str) -> bool:
    # 只分解已识别的宽泛简报。北京/AI等剩余实体必须留给原query，不能被泛新闻覆盖。
    if requested_day(query) is None:
        return False
    if not re.search(r"什么|哪些|大事|趣事", query):
        return False
    remainder = _DATE.sub("", query)
    remainder = re.sub(
        r"今天|今日|昨天|前天|发生|什么|哪些|大事|趣事|新闻|热点|有趣|看看|一下|帮我|告诉我|介绍|请|还|都|又|了|有|的|事",
        "",
        remainder,
    )
    return not remainder.strip(" \t\r\n，。？！?!、:：")


def compact_briefing(result: str) -> str:
    """原始链接保留在完整回执；有限上下文优先保住所有条目的摘要、日期和ID。"""
    try:
        data = json.loads(result)
    except (ValueError, TypeError):
        return result
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("retrieval"), dict)
    ):
        return result
    view = {k: data[k] for k in ("status", "as_of", "freshness", "note", "error_code") if k in data}
    for key in view:
        view[key] = str(view[key])[: 320 if key == "note" else 32]
    view["event_time_verified"] = False
    view["notice"] = (
        "发布日期不等于事件发生日期；仅以目标日期匹配的来源回答，缺证据则说明不足。URL在完整回执中，不编造链接。"
    ) if dated_evidence(data) else "仅依据本轮材料。未知发布日期不等于无效资料；不把传闻当事实，不凭空补造链接。"
    rows = data.get("results") if isinstance(data.get("results"), list) else []
    view["results"] = [
        {
            "source_id": str(row.get("source_id") or "")[:12],
            "title": str(row.get("title") or "")[:80],
            "snippet": str(row.get("snippet") or "")[:160],
            "published_at": re.sub(
                r"[^0-9TZtz:+./\- ]", "", str(row.get("published_at") or "")[:64]
            ),
            "freshness": str(row.get("freshness", "unknown"))[:16],
        }
        for row in rows[:5]
        if isinstance(row, dict)
    ]
    while True:
        output = json.dumps(view, ensure_ascii=False)
        if len(output) <= 1950:
            return output
        for row in view["results"]:
            row["snippet"] = row["snippet"][: len(row["snippet"]) // 2]
            row["title"] = row["title"][: len(row["title"]) // 2]


def dated_evidence(data: dict) -> bool:
    return data.get('retrieval', {}).get('mode') in ('daily_briefing', 'dated_query')


def prepare_search_result(raw: str) -> str:
    """所有联网回执统一证据契约，不要求普通实体资料发表于今天。"""
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError('non-object receipt')
    except (ValueError, TypeError):
        data = {'status': 'error', 'error_code': 'invalid_receipt'}
    if not isinstance(data.get('retrieval'), dict):
        data['retrieval'] = {'mode': 'source_query'}
    rows = data.get('results')
    data['results'] = [r for r in rows[:5] if isinstance(r, dict)] if isinstance(rows, list) else []
    for index, row in enumerate(data['results'], 1):
        row['source_id'] = f'S{index}'
    if data.get('status') == 'ok' and not data['results']:
        data['status'] = 'empty'
    return json.dumps(data, ensure_ascii=False)


def search_feedback(data: dict | None) -> tuple[str, str]:
    if data is None:
        return 'searching', '正在联网检索…'
    status = data.get('status')
    if status == 'not_searched':
        return 'not_searched', '本轮未启用联网检索，尚未联网核实。'
    if status == 'insufficient':
        return 'insufficient', '已有来源，但证据不足以形成可靠结论。'
    if status == 'ok' and data.get('results'):
        return 'sources', f"已返回 {len(data['results'])} 条来源，正在核对整理…"
    if status == 'empty':
        return 'empty', '本次检索没有返回结果；不能据此判断对象不存在。'
    if status in ('need_choice', 'pending'):
        return 'ambiguous', '检索对象有歧义，需要补充线索。'
    return 'failed', '联网检索未完成；不能当作“没有相关资料”。'


def evidence_fallback(data: dict) -> str:
    state, text = search_feedback(data)
    if state != 'sources':
        return text
    rows = data.get('results', [])
    if dated_evidence(data):
        rows = [r for r in rows if r.get('freshness') == 'fresh']
    if not rows:
        return '这次未检索到符合目标日期的资料，不能凭空补出结果。'
    return '检索返回了以下来源，但目前不足以形成可靠结论，内容尚未交叉核实：\n' + '\n'.join(
        f"- {str(r.get('title') or '未命名来源')[:120]}" for r in rows[:3])
