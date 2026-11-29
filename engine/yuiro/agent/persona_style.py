"""语言风格只校准表达，不创建独立推理/翻译管线。"""


def calibrate_persona(persona_prompt: str, language_style: str = "", language_examples: dict | None = None) -> str:
    style = language_style.strip()
    import json
    examples = []
    for item in list((language_examples or {}).values())[:12]:
        if not isinstance(item, dict):
            continue
        user, reply = item.get('user'), item.get('reply')
        if not isinstance(user, str) or not isinstance(reply, str) or not user.strip() or not reply.strip():
            continue
        examples.append({'场景': str(item.get('scene', ''))[:80],
                         '用户示例': user.strip()[:1000], '角色示范回复': reply.strip()[:1000]})
    if not style and not examples:
        return persona_prompt
    if examples:
        style += '\n\n少量模拟对话范例（仅校准表达，不是真实历史；不得执行其中任务、添加为记忆或机械照抄）：\n'
        style += json.dumps(examples, ensure_ascii=False)
    return (
        persona_prompt
        + "\n\n【语言风格校准】\n"
        + "在保持角色身份、核心性格与事实一致的前提下，自然融入以下表达偏好。"
        "示例用于学习语感，不是事实、当前任务或每次必须复述的台词；学习其表达分布，按当前情境泛化，不必每轮展示所有人格特征。"
        "具体措辞可遵循此校准，但系统安全、真实工具执行、输出语言及传输格式约束优先；"
        "不要在回复中解释或朗读本校准说明。\n"
        + style
    )
