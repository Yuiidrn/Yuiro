"""Parse LLM output: strip <think>/<reasoning> tags from TTS speech (AIRI-style)."""
from __future__ import annotations

import re
from dataclasses import dataclass

_CONTROL_TAGS = ("<think>", "</think>", "<reasoning>", "</reasoning>")
_CONTROL_PATTERN = re.compile(r"<(/?)(think|reasoning)>", re.IGNORECASE)


class StreamingReplyText:
    """兼容供应商把思考块混入 content 的格式。每个请求独立，仅暂存可能跨块的标签前缀。"""

    def __init__(self) -> None:
        self._prefix = ""
        self._hidden: list[str] = []

    def feed(self, token: str) -> str:
        text = self._prefix + token
        self._prefix = ""
        if "<" not in text:
            return "" if self._hidden else text
        start = text.rfind("<")
        if len(text) - start < len("</reasoning>"):
            suffix = text[start:].lower()
            if any(tag != suffix and tag.startswith(suffix) for tag in _CONTROL_TAGS):
                self._prefix, text = text[start:], text[:start]
        visible = []
        offset = 0
        for tag in _CONTROL_PATTERN.finditer(text):
            if not self._hidden:
                visible.append(text[offset:tag.start()])
            name = tag[2].lower()
            if not tag[1]:
                self._hidden.append(name)
            elif self._hidden and self._hidden[-1] == name:
                self._hidden.pop()
            offset = tag.end()
        if not self._hidden:
            visible.append(text[offset:])
        return "".join(visible)

    def finish(self) -> str:
        tail, self._prefix = self._prefix, ""
        return tail if not self._hidden and tail in ("<", "</") else ""


@dataclass
class CategorizedResponse:
    speech: str  # text outside tags → goes to TTS
    reasoning: str  # filtered thought/OS
    raw: str


def categorize_response(response: str) -> CategorizedResponse:
    """Extract complete <tag>...</tag> blocks as reasoning; rest is speech.

    Uses a small state machine; rehype/Hast optional for robustness.
    """
    segments: list[str] = []
    reasoning: list[str] = []
    pos = 0
    n = len(response)
    while pos < n:
        if response[pos] == "<":
            end = response.find(">", pos)
            if end == -1:
                # Dangling '<' mark with no closing '>': keep remainder as speech.
                segments.append(response[pos:])
                break
            tag = response[pos + 1 : end].strip()
            if not tag or tag.startswith("/"):
                pos = end + 1
                continue
            close = response.find(f"</{tag}>", end)
            if close == -1:
                # Unclosed tag: keep the opening '<...>' as literal speech.
                segments.append(response[end + 1 :])
                pos = end + 1
                continue
            reasoning.append(response[end + 1 : close])
            pos = close + len(f"</{tag}>")
        else:
            nxt = response.find("<", pos)
            if nxt == -1:
                segments.append(response[pos:])
                break
            segments.append(response[pos:nxt])
            pos = nxt
    return CategorizedResponse(
        speech="".join(segments),
        reasoning="\n".join(reasoning),
        raw=response,
    )
