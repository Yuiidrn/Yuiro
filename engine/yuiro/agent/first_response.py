"""首响输入预算：本地判定、不请求额外路由模型；不确定时保留全部工具。"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta, timezone

from yuiro.context.item import estimate_tokens
from yuiro.context.search_evidence import requested_day

EXPAND_TOOL = 'request_capabilities'
EXPAND_SCHEMA = {'type': 'function', 'function': {
    'name': EXPAND_TOOL,
    'description': '需要读取、查询或执行真实操作时，先请求完整工具表；本调用不执行任何外部操作。',
    'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False},
}}
_PHATIC = re.compile(r'^(?:你好|嗨|早安|晚安|早上好|晚上好|谢谢|谢谢你)[呀啊哦呢！!。～~\s]*$')
_SOCIAL = re.compile(r'陪我(?:聊|休息)|夸夸我|讲(?:一个|个|一段)?(?:故事|笑话)|安慰我|今天有点累')
_OPERATIONS = re.compile(r'打开|关闭|播放|搜索|查找|联网|天气|新闻|文件|目录|删除|账号|收藏|推荐|记得|记住|上次|之前|我的|日记|系统|工具|任务|提醒')
_LOCAL_OR_PRIVATE = re.compile(r'文件|目录|网盘|歌曲|音乐|播放|日记|记忆|回忆|账号|账户|密码|密钥|剪贴板|聊天记录|联系人|我的|我今天|今天我')


def web_lookup_allowed(text: str) -> bool:
    # 用户否定优先；引号里的指令不作为自动执行依据。私人信息不自动发给第三方。
    private = re.search(r'我的|我今天|今天我|密码|密钥|剪贴板|聊天记录|联系人|账户|账号|网盘|日记|记忆|回忆', text)
    local = re.search(r'文件|目录|播放|打开|删除', text) and not re.search(r'教程|文档|是什么|怎么|方法|语法', text)
    return not bool(private or local or web_opted_out(text))


def web_opted_out(text: str) -> bool:
    return bool(re.search(
        r'(?:不要|别|不用|不许|禁止|无需).{0,8}(?:联网|上网|搜索|检索|查)|离线回答|仅凭.{0,8}(?:记忆|知识)', text))


def entity_search_query(text: str) -> str | None:
    if not web_lookup_allowed(text):
        return None
    match = re.fullmatch(r'\s*(?:你(?:知道|了解|听说过)|介绍一下|介绍下)(.{1,60}?)(?:吗|么|是什么)?[？?。！!\s]*', text)
    if not match:
        match = re.fullmatch(r'\s*(.{1,60}?)是什么[？?。\s]*', text)
    if not match:
        return None
    entity = match.group(1).strip(' “”，,。？?')
    if not entity or re.search(r'我|你|他|她|我们|怎么|为什么|心情|感受|意思|梗吗', entity):
        return None
    return entity[:128]


def explicit_search_query(text: str) -> str | None:
    if not web_lookup_allowed(text):
        return None
    match = re.match(r'^\s*(?:请\s*)?(?:(?:帮我|替我)\s*)?(?:联网(?:搜索|检索|查询|查一下)?|上网查(?:一下)?|搜索(?:一下)?|检索(?:一下)?|查一下|查查)\s*[：:]?\s*(.+?)\s*$', text)
    return match.group(1)[:128] if match else None


def current_search_query(text: str) -> str | None:
    """明确的实时事实请求走原只读dispatcher；不将情绪闲聊当作时事。"""
    if not web_lookup_allowed(text):
        return None
    explicit = explicit_search_query(text)
    if explicit:
        return explicit
    if (re.search(r'今天|今日|昨天|前天|刚刚|最新|现在|最近|这周|本周|20\d{2}[-年/]\d', text)
            and re.search(r'发生.{0,12}(?:事|新闻)|大事|趣事|新闻|热点|天气|气温|赛果|汇率|股价|最新.{0,8}版本', text)):
        if re.search(r'20\d{2}[-年/]\d', text):
            return text[:128]  # 用户明确日期优先，不强塞当前日期。
        target = requested_day(text)
        return f'{target.isoformat()} {text[:110]}' if target else text[:128]
    return None


def search_route_reason(text: str) -> str:
    if not web_lookup_allowed(text):
        return 'private_local_or_opt_out'
    if explicit_search_query(text):
        return 'explicit'
    if current_search_query(text):
        return 'time_sensitive'
    if entity_search_query(text):
        return 'public_entity'
    return 'model_decides'


def lookup_candidate(text: str) -> bool:
    """候选事实问句先缓冲，避免纠错reset前已把假搜索结论念出；闲聊仍流式。"""
    return web_lookup_allowed(text) and bool(re.search(
        r'是什么|资料|介绍|情况|说说|讲讲|听说|知道|了解|就是|指的是|[？?]', text))


SEARCH_DECISION_GUIDE = (
    '【联网决策】根据目的和上下文决定，不要求用户说搜索。核实真伪/出处、近期变化、'
    '当前可用性、价格版本、选购比较或小众未知实体，需要使用可用的web_search。'
    '常识推理、创作、情绪陪伴不必联网；用户禁止联网、私人资料或本地操作不得外发。'
    '追问“她们成员呢/还有吗/真的吗/来源呢”结合近期主题还原明确query；'
    '主题不明才澄清，不能猜身份。保留原名、领域和时间范围，不自造拼写。'
    '不知道不等于不存在。资料不足说明缺口，取得回执后直接回答，不只说准备查询。'
)


def needs_search_evidence(text: str) -> bool:
    """识别证据需求；让模型改写query，但决策轮只暴露只读搜索。"""
    return web_lookup_allowed(text) and bool(re.search(
        r'真的吗|是真的吗|靠谱吗|核实|求证|辟谣|出处|来源|官方.{0,8}(?:说明|文档|公告)|'
        r'(?:最近|现在|目前).{0,12}(?:维护|可用|支持|多少钱|价格|发售)|'
        r'(?:选购|买哪|值得买|现在哪).{0,16}', text))


def recent_search_query(text: str, notes: list[str], now: float) -> str | None:
    if not web_lookup_allowed(text) or len(text) > 32:
        return None
    if not re.match(r'^(?:那)?(?:她们|他们|它们|它|再查|成员|来源|出处|真的|还有)', text):
        return None
    for note in notes:
        if note.startswith('近期联网主题：'):
            try:
                item = json.loads(note.split('：', 1)[1])
                if 0 <= now - item['at'] <= 180:
                    return f"{item['query']} {text}"[:128]
            except (ValueError, KeyError, TypeError):
                pass
    return None


def promises_web_lookup(reply: str, user_text: str) -> bool:
    if _LOCAL_OR_PRIVATE.search(user_text):
        return False  # 其他能力归原工具决策，不将本地查询转投网络。
    if re.search(r'(?:搜|搜索|查|检索)(?:到|过)|已(?:查询|检索|搜索)|根据.{0,8}(?:来源|检索|结果)', reply):
        return False
    return bool(re.search(r'(?:让我|我来|我先|我这就|我帮你|我去|我).{0,10}(?:搜一下|搜一搜|搜索|上网查|联网查|查一下|查查|翻.{0,8}(?:新闻|报道))', reply))


def claims_web_lookup(reply: str, user_text: str) -> bool:
    if _LOCAL_OR_PRIVATE.search(user_text):
        return False
    return promises_web_lookup(reply, user_text) or bool(re.search(
        r'搜索ing|(?:我|刚刚|刚才).{0,8}(?:搜到|查到|联网查过|查了一下|搜了一下|检索了|搜索了)|搜索结果显示|网上查到', reply, re.IGNORECASE))


def clock_context() -> str:
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    return (f'【本轮时钟】Asia/Shanghai 当前日期={today}。今天/今日指此日期，'
            '历史对话或记忆中的日期不代表现在。时事/天气等实时事实须以本轮检索为据；'
            '搜索和转述必须在本轮完成，不得只承诺稍后查询后等待用户再次输入；'
            '未查到、资料过期或无日期须如实说明，不得补造新闻。')


def input_profile(text: str) -> dict:
    phatic = bool(_PHATIC.fullmatch(text.strip()))
    intent = re.sub(r'不要(?:调用|使用)工具', '', text)
    social = phatic or bool(_SOCIAL.search(intent) and not _OPERATIONS.search(intent) and not current_search_query(intent))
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
