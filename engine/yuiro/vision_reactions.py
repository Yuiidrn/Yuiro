"""人和物品的本地短句与语义表演。观察路由和关镜试演共用。"""

WAVE_GREETING = "你好呀。"
RETURN_GREETING = "你回来啦。"
FRIEND_PERFORMANCE = "celebrate"
FRIEND_WAVE = "嗨，又见面啦！"
FRIEND_RETURN = "你来啦，快坐。"
OBJECT_REACTIONS = {
    # 物品只触发短表演和可选气泡，不把观察内容送到语音服务。
    "cat": ("猫咪也来打招呼啦！", "surprise", "A kitty came to say hi!", "猫ちゃんも来たね！"),
    "dog": ("好像有只小狗？", "celebrate", "Is that a dog?", "わんちゃんかな？"),
    "cup": ("我也想喝一口。", "smile", "I'd love a sip, too.", "私も一口ほしいな。"),
    "book": ("在看哪一页呀？", "thinking", "Which page are you on?", "今、何ページ？"),
    "phone": ("给我也看一眼？", "question", "Can I take a peek?", "私にも見せて？"),
}
FRIEND_OBJECT_REACTIONS = {
    "cat": (
        "猫咪也跟你来做客啦！",
        "celebrate",
        "The cat came to visit too!",
        "猫ちゃんも遊びに来てくれたね！",
    ),
    "dog": (
        "替我摸摸小狗的头吧。",
        "smile",
        "Give the pup a pat for me.",
        "わんちゃんの頭、私の分もなでてね。",
    ),
    "cup": ("杯子里装的是什么呀？", "question", "What's in your cup?", "カップの中は何かな？"),
    "book": (
        "咦，你还带了本书！",
        "surprise",
        "Oh, you brought a book!",
        "あっ、本を持ってきたんだ！",
    ),
    "phone": (
        "要是有人在那头，替我问声好！",
        "greet",
        "If someone's on the line, say hi for me!",
        "もし電話中なら、相手の人によろしくね！",
    ),
}


def _cards(table: dict) -> dict:
    return {
        label: {"text": text, "performance": performance}
        for label, (text, performance, *_) in table.items()
    }


VISUAL_REACTIONS = {
    "self": {"text": RETURN_GREETING, "performance": "greet"},
    "friend": {"text": FRIEND_RETURN, "performance": FRIEND_PERFORMANCE},
    **_cards(OBJECT_REACTIONS),
}
FRIEND_OBJECT_CARDS = _cards(FRIEND_OBJECT_REACTIONS)
_GREETINGS = {
    WAVE_GREETING: {"zh": WAVE_GREETING, "en": "Hi there!", "ja": "こんにちは。"},
    RETURN_GREETING: {"zh": RETURN_GREETING, "en": "Welcome back!", "ja": "おかえり。"},
    FRIEND_WAVE: {"en": "Hey, good to see you again!", "ja": "やあ、また会えたね！"},
    FRIEND_RETURN: {"en": "Come in, take a seat.", "ja": "いらっしゃい、座ってね。"},
    **{
        zh: {"en": en, "ja": ja}
        for table in (OBJECT_REACTIONS, FRIEND_OBJECT_REACTIONS)
        for zh, _, en, ja in table.values()
    },
}


def greeting_outputs(text: str, language) -> tuple[str, str, bool]:
    variants = _GREETINGS.get(text)
    if variants is None:
        return text, text, False
    caption = variants.get(language.display_language, text)
    spoken = (
        caption
        if language.speak_language == "auto"
        else variants.get(language.speak_language, text)
    )
    return caption, spoken, True


def visual_reaction(profile: str, item: str | None, *, waved: bool) -> dict:
    """只在本机用已确认的身份选表演。表演和台词都不包含模板标识。"""
    if item:
        return (FRIEND_OBJECT_CARDS if profile == "friend" else VISUAL_REACTIONS)[item]
    card = VISUAL_REACTIONS[profile or "self"]
    if waved:
        return {**card, "text": FRIEND_WAVE if profile == "friend" else WAVE_GREETING}
    return card


def preview_cards(cards: dict, language) -> dict:
    """预览无需读取模板内容，使用和实际气泡相同的显示语言。"""
    if not language:
        return cards
    return {
        key: {**card, "text": greeting_outputs(card["text"], language)[0]}
        for key, card in cards.items()
    }
