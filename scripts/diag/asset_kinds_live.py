"""用已启动的开发桌宠测确认文本到表情、动作与实际模型截图。"""
import argparse
import asyncio
import base64
import io
import json
from pathlib import Path

from appearance_thumbnails_live import connect, pages
from PIL import Image, ImageDraw

CASES = (
    ("有一点害羞呢。", "shy", "exp_shy01"),
    ("听得我有点心动。", "affection", "exp_heart01"),
    ("我忍不住流泪。", "cry", "exp_cry01"),
    ("我忍不住笑出声！", "laughing", "exp_bsmile01"),
    ("我有点紧张。", "nervous", "exp_anxiety01"),
    ("我眼睛都亮了！", "sparkling", "exp_kirakira01"),
)


TEAR_CASES = (
    ("我的眼眶湿了。", "tearful", "exp_cry05"),
    ("我含着泪微笑。", "tearful_smile", "exp_cry03"),
    ("我忍不住哭出了声。", "sobbing", "exp_cry02"),
)


async def verify(call, evaluate, tears=False):
    root = "document.querySelector('#app')._vnode.component"
    stage = root + ".refs.petComponent"
    app = root + ".setupState"
    role = await evaluate("localStorage.getItem('yuiro-active-character')")
    assert role == "hotaru" and await evaluate(
        f"{stage}.$props.presence==='idle'&&!document.querySelector('.mic-btn.recording')"
        f"&&!{stage}.getReplyFeedbackState().active&&!{stage}.getCompanionState().performanceBusy"
    ), "需要 Hotaru 空闲且麦克风关闭"
    model = await evaluate(f"{stage}.getModelPath()")
    assert "016_casual_spring_01/" in model or "016_live_01/" in model
    rows = []
    portraits = []
    await call("Page.bringToFront")
    try:
        for text, kind, expected in (TEAR_CASES if tears else CASES):
            start = await evaluate("performance.now()")
            await evaluate(f"{app}.resetReplyPerformance();{app}.presentReplyFeedback({json.dumps(text)})")
            await asyncio.sleep(1)
            state = await evaluate(f"""(()=>{{const s={stage};return {{
              slot:s.getReplyFeedbackState().slot,expression:s.getAvatarState().expression,
              decisions:s.getCompanionState().decisions.filter(d=>d.atMs>={start}),direction:s.getEmbodimentState().direction,
              physics_mismatches:s.getPhysicsPoseState().mismatches
            }}}})()""")
            assert state["slot"] == kind and state["expression"] == expected, state
            assert state["physics_mismatches"] == 0, state
            if tears or kind in ("cry", "laughing", "nervous"):
                assert any(d["reason"] == "started" for d in state["decisions"]), state
            rows.append({"reply": text, **state})
            # WebGL 默认帧缓冲在合成后可能被清除，取同一动画帧的真实画布。
            data = await evaluate(f"new Promise(ok=>requestAnimationFrame(()=>ok({stage}.capturePreview(true))))")
            portrait = Image.open(io.BytesIO(base64.b64decode(data.split(",")[1]))).convert("RGBA")
            assert portrait.getchannel("A").getbbox(), f"{kind} 未捕获到模型"
            portraits.append(portrait)
            # 跨过正式回复动作的冷却，独立测每个场景。
            await evaluate(f"{app}.resetReplyPerformance()")
            if tears or kind in ("cry", "laughing"):
                await asyncio.sleep(4)
    finally:
        await evaluate(f"{app}.resetReplyPerformance()")
    out = Path("docs/plan")
    sheet = Image.new("RGB", (540, 205 * ((len(rows)+2)//3)), "#e8efef")
    draw = ImageDraw.Draw(sheet)
    for i, (portrait, row) in enumerate(zip(portraits, rows, strict=True)):
        x, y = (i % 3) * 180, (i // 3) * 205
        sheet.paste(portrait, (x, y), portrait)
        draw.text((x + 8, y + 182), row["expression"], fill="#192525")
    name = "hotaru-confirmed-tears" if tears else "hotaru-expression-kinds"
    sheet.save(out / f"2026-12-09-{name}.png")
    report = "avatar-confirmed-tears" if tears else "avatar-confirmed-kinds"
    (out / f"2026-12-09-{report}.json").write_text(json.dumps({
        "scope": "开发桌宠的真实确认文本入口与渲染帧；未调用 LLM、TTS 或麦克风",
        "model": model, "rows": rows,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print([(r["slot"], r["expression"], [d["reason"] for d in r["decisions"]]) for r in rows])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--tears", action="store_true")
    args = parser.parse_args()
    asyncio.run(connect(next(p for p in pages() if p["title"] == "Yuiro"),
                        lambda call, evaluate: verify(call, evaluate, args.tears)))
