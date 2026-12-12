"""展示文本不变；朗读出口去除链接与末尾参考列表。"""
import re

URL = re.compile(
    r"(?:https?://|www\.)[^\s<>，。！？；）】]+"
    r"|(?<![\w@])(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+"
    r"(?:com|cn|org|net|io|ai|dev|edu|gov|co)\b(?:[/?#][^\s<>，。！？；）】]+)?", re.IGNORECASE)

# 英文句点要等到下一句首字符。仅接受空白后的大写字母或紧随的汉字，
# 避免把未到齐的域名、数字和省略号当成完整句。与句点紧邻的后引号留在前句。
_BOUNDARY = re.compile(
    r'[。！？!?；;\n]|(?<=[a-zA-Z\u3400-\u9fff])\.[”’」』"]?(?=[ \t]+[A-Z\u3400-\u9fff]|[\u3400-\u9fff])'
)
_ABBREVIATION = re.compile(
    r'(?<![a-z])(?:[a-z]|mr|mrs|ms|dr|prof|sr|jr|st|rev|hon|gen|capt|lt|sgt|col|'
    r'inc|co|ltd|corp|fig|eq|vol|ch|no|vs|etc|dept|approx|jan|feb|mar|apr|jun|'
    r'jul|aug|sept?|oct|nov|dec)$', re.ASCII | re.IGNORECASE,
)


def speech_body(text: str) -> str:
    text = re.split(r"(?im)^\s*(?:#{1,6}\s*)?(?:参考来源|参考链接|来源链接|Sources|References)\s*[:：]?\s*$", text or "")[0]
    text = re.sub(r"(?m)^\s*\[[^\]]+\]:\s*https?://.*$", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\(https?://[^\s]*?\)", lambda m: "" if URL.search(m[1]) else m[1], text)
    text = URL.sub("", text)
    text = re.sub(r"\[\d+(?:[,，、\-]\d+)*\]", "", text)
    text = re.sub(r"(?im)^\s*(?:[-*]|\d+[.)、])?\s*(?:来源|链接|出处)\s*[:：]\s*$", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def sentence_boundary(text: str, *, min_len: int = 1) -> int:
    """跳过过短句界及URL内标点；短前缀可与后续完整句合并交付。"""
    links = URL.finditer(text)
    link = None
    for match in _BOUNDARY.finditer(text, max(0, min_len - 1)):
        start = match.start()
        if link is None or link.end() <= start:
            link = next(links, None)
            while link and link.end() <= start:
                link = next(links, None)
        if link and link.start() <= start:
            continue
        if text[start] == '.':
            # 只回看末词。单个字母同时覆盖人名首字母和 U.S. / e.g. 等缩写。
            if _ABBREVIATION.search(text, max(0, start - 8), start):
                continue
            # 不拆行内代码、链接标题或尚未闭合的内部注记。
            if text.count('`', 0, start) % 2 or any(
                text.rfind(left, 0, start) > text.rfind(right, 0, start)
                for left, right in ('[]', '()', '（）')
            ):
                continue
        return match.end() - 1
    return -1
