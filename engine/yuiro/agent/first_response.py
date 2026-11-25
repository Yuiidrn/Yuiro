"""首响输入预算：本地判定、不请求额外路由模型；不确定时保留全部工具。"""
from __future__ import annotations

import json
import re

from yuiro.context.item import estimate_tokens

EXPAND_TOOL = 'request_capabilities'
EXPAND_SCHEMA = {'type': 'function', 'function': {
    'name': EXPAND_TOOL,
    'description': '需要读取、查询或执行真实操作时，先请求完整工具表；本调用不执行任何外部操作。',
    'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
}}
_PHATIC = re.compile(r'^(?:你好|嗨|早安|晚安|早上好|晚上好|谢谢|谢谢你)[呀啊哦呢！!。～~\s]*$')
_SOCIAL = re.compile(r'陪我(?:聊|休息)|夸夸我|讲(?:一个|个|一段)?(?:故事|笑话)|安慰我|今天有点累')
_OPERATIONS = re.compile(r'打开|关闭|播放|搜索|查找|联网|天气|新闻|文件|目录|删除|账号|收藏|推荐|记得|记住|上次|之前|我的|日记|系统|工具|任务|提醒')


def input_profile(text: str) -> dict:
    phatic = bool(_PHATIC.fullmatch(text.strip()))
    intent = re.sub(r'不要(?:调用|使用)工具', '', text)
    social = phatic or bool(_SOCIAL.search(intent) and not _OPERATIONS.search(intent))
    recall = bool(re.search(r'记得|上次|之前|回忆|我的|我们.*聊过', text))
    return {'compact_tools': social, 'memory_budget_s': 0.0 if phatic else 1.2 if recall else .35,
            'memory_top_k': 3 if recall else 2}


def input_audit(messages, schemas):
    """分项为本地估算；供应商usage才是请求实际token总数。"""
    system = '\n'.join(str(m.get('content', '')) for m in messages if m.get('role') == 'system')
    all_text = json.dumps(messages, ensure_ascii=False, separators=(',', ':'))
    tools = json.dumps(schemas or [], ensure_ascii=False, separators=(',', ':'))
    return {'message_est_tokens': estimate_tokens(all_text), 'system_est_tokens': estimate_tokens(system),
            'tool_est_tokens': estimate_tokens(tools), 'tool_bytes': len(tools.encode()),
            'visible_tools': len(schemas or [])}
