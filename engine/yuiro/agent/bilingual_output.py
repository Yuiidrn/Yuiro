"""既有 AgentLoop 的出口编码；工具执行与中文历史仍由原循环拥有。"""
from __future__ import annotations
import contextlib
import json
import re
from yuiro.audio.bilingual import PairParser

INSTRUCTION = (
    '【本轮出口传输协议，必须遵守】这不是直接显示给用户的文本。内部推理、工具参数、历史和记忆继续中文；'
    '下游会解码并只显示zh、朗读ja，所以不要输出JSON给用户的表达约束与此并不冲突。'
    '最终回答严格为一个JSON对象，唯一字段sentences是句对数组，格式：'
    '{"sentences":[{"ja":"自然、完整的日语朗读句子。","zh":"语义一致的中文显示句子。"}]}。'
    '按句向数组追加，每个对象只含ja和zh；无需等待整段才形成首个句对。'
    '先ja后zh，每句以句末标点结束；禁止围栏、额外字段、标签或JSON外文字。'
    '保留角色口吻，两种语言事实、态度、专名一致。'
    '需要操作时仍正常调用所提供工具，参数用中文，不能把工具调用写入JSON正文。'
    '工具与记忆仍按中文处理；此格式仅用于最终给用户的回答。'
)

def output_messages(messages):
    # 多system位置在兼容端点间不一致；协议进入首system，且不改复用的上下文快照。
    systems = [str(m.get('content', '')) for m in messages if m.get('role') == 'system']
    # 部分兼容端点仅稳定遵守首system；把传输约束放在汇总system的末尾。
    result = [dict(m) for m in messages if m.get('role') != 'system']
    return [{'role':'system','content':'\n\n'.join(systems) + '\n' + INSTRUCTION}, *result]


class EnvelopeParser:
    """增量校验JSON外壳，但每个完整句对可立即交付，不等待数组闭合。"""
    def __init__(self):
        self.pending = ''
        self.total = 0
        self.state = 'prefix'
        self.allow_end = True
        self.pairs = PairParser('ja_first')
        self.ja_ready = False
        self.wrapper_normalized = False

    def feed(self, token, *, final=False):
        self.total += len(token)
        self.pending += token
        if self.total > 32768:
            raise ValueError('bilingual envelope budget')
        result = []
        while True:
            self.pending = self.pending.lstrip()
            if self.state == 'prefix':
                match = re.match(r'\{\s*"sentences"\s*:\s*\[', self.pending)
                if not match:
                    if len(self.pending) > 128 or final:
                        raise ValueError('bilingual envelope prefix')
                    break
                self.pending = self.pending[match.end():]
                self.state = 'pair'
            elif self.state == 'pair':
                if self.pending.startswith(']') and self.allow_end:
                    self.pending = self.pending[1:]
                    self.state = 'end'
                    continue
                match = re.search(r'"ja"\s*:\s*', self.pending)
                if match and not self.ja_ready:
                    try:
                        value, _ = json.JSONDecoder().raw_decode(self.pending[match.end():])
                        self.ja_ready = isinstance(value, str)
                    except json.JSONDecodeError:
                        pass
                try:
                    _, end = json.JSONDecoder().raw_decode(self.pending)
                except json.JSONDecodeError:
                    if len(self.pending) > 4096 or final:
                        raise ValueError('bilingual incomplete pair')
                    break
                result.extend(self.pairs.feed(self.pending[:end], final=True))
                self.pending = self.pending[end:]
                self.state = 'separator'
            elif self.state == 'separator':
                if not self.pending:
                    break
                if self.pending[0] == ',':
                    self.pending = self.pending[1:]
                    self.state = 'pair'
                    self.allow_end = False
                elif self.pending[0] == ']':
                    self.pending = self.pending[1:]
                    self.state = 'end'
                else:
                    raise ValueError('bilingual separator')
            elif self.state == 'end':
                if not self.pending:
                    break
                if self.pending[0] != '}':
                    raise ValueError('bilingual envelope end')
                self.pending = self.pending[1:]
                self.state = 'closed'
            else:
                # 个别兼容网关漏出末尾代码围栏；只容忍这一精确外壳，不容忍正文/标签。
                if self.pending:
                    suffix = self.pending.strip()
                    if suffix == '```':
                        self.pending = ''
                        self.wrapper_normalized = True
                    elif not final and '```'.startswith(suffix):
                        break
                    else:
                        raise ValueError('bilingual trailing text')
                break
        if final and (self.state != 'closed' or not self.pairs.count or self.pending.strip()):
            raise ValueError('bilingual incomplete envelope')
        return result


async def paired_stream(source, trace=None):
    from yuiro.agent import LLMChunk
    parser = EnvelopeParser()
    tool_seen = False
    async with contextlib.aclosing(source):
        async for chunk in source:
            if chunk.kind == 'token':
                if tool_seen:
                    continue
                if trace is not None and chunk.content:
                    trace.mark('llm_provider_first_token')
                pairs = parser.feed(chunk.content)
                if parser.wrapper_normalized and trace is not None:
                    trace.mark('bilingual_wrapper_normalized')
                if parser.ja_ready and trace is not None:
                    trace.mark('bilingual_ja_ready')
                for pair in pairs:
                    if trace is not None:
                        trace.mark('bilingual_pair_ready')
                    yield LLMChunk(kind='sentence', content=pair['zh'], speech_text=pair['ja'])
            else:
                if chunk.kind == 'tool_call':
                    tool_seen = True
                yield chunk
        if not tool_seen:
            for pair in parser.feed('', final=True):
                yield LLMChunk(kind='sentence', content=pair['zh'], speech_text=pair['ja'])
            if not parser.pairs.count:
                raise ValueError('bilingual empty final answer')
