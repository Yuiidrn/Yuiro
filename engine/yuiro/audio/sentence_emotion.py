"""保守的句子语义线索；不确定时不改变表情，不发起额外模型请求。"""
from __future__ import annotations

import re

_AMBIGUOUS = re.compile(r'[「」『』“”"‘’]|不是|不太|不再|并不|没有|没那么|不开心|不高兴|うれしくない|嬉しくない|悲しくない|怒ってない|ません|ないかも')
_PATTERNS = (
    ('happy', re.compile(r'^(?:我|真的|好|太|わたしは|私は|本当に|とても|すごく)?(?:很开心|很高兴|好开心|太开心|开心极了|嬉しい|うれしい|楽しい)(?:です)?(?:[！!。.!〜～\s]|$)')),
    ('sad', re.compile(r'^(?:我|真的|好|太|わたしは|私は|本当に|とても)?(?:很难过|好难过|很伤心|悲しい|かなしい)(?:です)?(?:[！!。.!〜～\s]|$)')),
    ('excited', re.compile(r'^(?:我|真的|好|太|本当に|とても)?(?:好惊讶|太惊讶|びっくりした)(?:[！!。.!〜～\s]|$)')),
)


def sentence_emotion(text: str) -> str | None:
    text = text.strip()
    if not text or _AMBIGUOUS.search(text):
        return None
    for emotion, pattern in _PATTERNS:
        if pattern.search(text):
            return emotion
    return None
