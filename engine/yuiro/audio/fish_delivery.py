"""把少量可信语气提示加到 Fish 请求的朗读文本。"""

import re

from yuiro.audio.sentence_emotion import sentence_emotion

_EMOTION_CUES = {"happy": "happy", "sad": "soft tone", "excited": "surprised"}
_COMFORT = re.compile(
    r"^(?:大丈夫だよ|ゆっくりでいいよ|無理しなくていいよ|そばにいるよ|"
    r"慢慢来|别着急|不用勉强|我会陪着你)(?=[、，。！？!?,\s]|$)"
)
_LITERAL = re.compile(r"[\[\]［］「」『』“”\"‘’`]|<\|")


def fish_delivery_text(text: str, *, enabled: bool) -> str:
    if not enabled or _LITERAL.search(text):
        return text
    cue = _EMOTION_CUES.get(sentence_emotion(text) or "")
    if cue is None and _COMFORT.match(text.strip()):
        cue = "soft tone"
    return f"[{cue}] {text}" if cue else text
