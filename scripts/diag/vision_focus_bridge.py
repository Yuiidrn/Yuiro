"""实物注视诊断。只从标准输入接收场景选择，公开样本经进程内 HTTP 发给真实观察路由。"""

import asyncio
import base64
import hashlib
import json
import sys
from contextlib import nullcontext, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import httpx
import numpy as np
from fastapi import FastAPI
from vision_scene_replay import FaceModels, frames
from yuiro.avatar.runtime import AvatarRuntime
from yuiro.presence import PresenceRuntime
from yuiro.vision import broadcast_visual_intent, receive_visual_playback, router


def moving_frames(photos):
    """位置变化只发生在公开物品图一侧，左侧人像始终静止。提前编码，计时不含造样。"""
    result = {}
    for label in ("cup", "cat"):
        src = cv2.imdecode(np.frombuffer(photos["self", label], dtype=np.uint8), 1)
        for lift in range(0, 121, 30):
            scene = src.copy()
            scene[:, 176:] = 180
            scene[120-lift:300-lift, 176:] = src[120:300, 176:]
            result[label, lift] = cv2.imencode(
                ".jpg", scene, [cv2.IMWRITE_JPEG_QUALITY, 75]
            )[1].tobytes()
    return result


def lift_frames(photos, height=236, *, cup=False, center=293):
    """公开手持实物样图，只有物品区或人脸与物品区一起上移。"""
    directory = Path(__file__).resolve().parents[2] / ".env-local/vision-bench2/images"
    src = directory / ("000000276055.jpg" if cup else "000000450686.jpg")
    digest = ("e5ccfb9ce6af7dcdb972a85127b646f066a84de1a8d17f1bc3d24a63b1c18f1a" if cup
              else "bd0e2e7da80e4187d4c34cee847b0c528f9942f8fd7e21860b64f1f6c20d386e")
    assert hashlib.sha256(src.read_bytes()).hexdigest() == digest
    source = cv2.imread(str(src))
    if cup:
        source = source[140:365, 242:467]
    width = round(height * source.shape[1] / source.shape[0])
    left = center - width // 2
    held = cv2.resize(source, (width, height))
    result = {}
    for profile in ("self", "friend"):
        blank = cv2.imdecode(np.frombuffer(photos[profile, None], np.uint8), 1)
        for pan in (True, False):
            for offset in (0, 20, 40, 60):
                image = np.full_like(blank, 180)
                top = 80-offset if pan else 20
                image[top:top+200, :170] = blank[20:220, :170]
                image[310-height-offset:310-offset, left:left+width] = held
                result[profile, pan, offset] = cv2.imencode(
                    ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75]
                )[1].tobytes()
    return result


def pair_frames(photos):
    """裁切公开样图中的人像。合成相同、换位和单侧探身场景。"""
    a, b = [cv2.imdecode(np.frombuffer(photos[who, None], np.uint8), 1)[20:220, :170]
            for who in ("self", "friend")]
    result = {}
    for name, left, right, size in [
        ("both", a, b, 108), ("lean", a, b, 150), ("duplicate", a, a, 108),
        ("swap", b, a, 108), ("solo", a, None, 108), ("friend", None, b, 108),
    ]:
        image = np.full((240, 320, 3), 180, np.uint8)
        for src, center, w in ((left, 80, 108), (right, 240, size)):
            if src is None:
                continue
            h = int(w / .85)
            x, y = center - w // 2, 110 - h // 2
            image[y:y+h, x:x+w] = cv2.resize(src, (w, h))
        result[name] = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])[1].tobytes()
    for label in ("cup", "cat", None):
        image = np.full((240, 320, 3), 180, np.uint8)
        for pos, person in ((6, a), (206, b)):
            image[5:132, pos:pos+108] = cv2.resize(person, (108, 127))
        src = cv2.imdecode(np.frombuffer(photos["self", label], np.uint8), 1)
        image[129:237, 88:232] = cv2.resize(src[120:300, 176:], (144, 108))
        result["shared_" + (label or "blank")] = cv2.imencode(
            ".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75]
        )[1].tobytes()
        for order, people in (("normal", (a, b)), ("reverse", (b, a))):
            for side, offset in (("left", -46), ("right", 46)):
                scene = np.full_like(image, 180)
                for pos, person in zip((6, 206), people, strict=True):
                    scene[5:132, pos:pos+108] = cv2.resize(person, (108, 127))
                scene[129:237, 88+offset:232+offset] = image[129:237, 88:232]
                key = f"{order}_{side}_{label or 'blank'}"
                result[key] = cv2.imencode(
                    ".jpg", scene, [cv2.IMWRITE_JPEG_QUALITY, 75]
                )[1].tobytes()
    return result


async def main(output):
    photos = frames()
    moved = moving_frames(photos)
    lifted = None
    baseline = False
    pairs = pair_frames(photos)
    models = FaceModels()
    templates = {}
    for profile in ("self", "friend"):
        status, vector = models.inspect(photos[profile, None], match=True)
        assert status == "visible" and vector is not None
        templates[profile] = vector
    app = FastAPI()
    app.include_router(router)
    state = app.state
    state.app_config = SimpleNamespace(
        server=SimpleNamespace(shared_secret="fixture"),
        language=SimpleNamespace(display_language="zh", speak_language="auto"),
        presence=SimpleNamespace(enabled=True),
        tts=SimpleNamespace(reply_tts_enabled=True),
    )
    events = []

    async def push(data):
        events.append(data)
        return 1

    async def present(payload):
        await broadcast_visual_intent(state, payload, push, state.vision_interaction_busy)

    state.vision_attention_broadcast = push
    state.vision_interaction_busy = lambda: False
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/vision/face/",
        headers={"x-yuiro-secret": "fixture"},
    ) as client:
        while line := await asyncio.to_thread(sys.stdin.readline):
            cmd = json.loads(line)
            result = {}
            if cmd["op"] == "fixture":
                photo = (pairs[cmd["pair_scene"]] if "pair_scene" in cmd
                         else photos[cmd["profile"], cmd["label"]])
                result = {"jpeg": base64.b64encode(photo).decode("ascii")}
            elif cmd["op"] == "start":
                # 诊断分组前等上组清理完毕。停止和 end 的交付不等原生资源析构。
                if closing := getattr(state, "wave_job", None):
                    await closing
                baseline = bool(cmd.get("baseline"))
                role = cmd["role"]
                assert role in {"hotaru", "hiyori"}
                state.characters = SimpleNamespace(
                    store=SimpleNamespace(active=lambda role=role: role),
                    revision=1, switching=False,
                )
                state.avatar = AvatarRuntime()
                state.presence = PresenceRuntime(broadcast=present)
                state.presence.recently_active = lambda _: False

                def template(key):
                    return [templates["friend" if key.endswith(":friend") else "self"]]

                shared = bool(cmd.get("shared"))
                model = cmd.get("model", "nano")
                assert model in {"nano", "tiny"}
                with patch("yuiro.vision_face.load_template", side_effect=template):
                    response = await client.post(
                        "start?mode=observe&revision=1&greet=true"
                        f"&objects={shared or 'pair' not in cmd}&pair_objects={shared}"
                        f"&pair_attention={bool(cmd.get('pair'))}"
                        "&familiar=true&follow=true&voice=true"
                        f"&lift_objects={bool(cmd.get('hand'))}&wave={bool(cmd.get('wave'))}"
                        f"&follow_objects={bool(cmd.get('moving'))}&object_model={model}"
                    )
                response.raise_for_status()
                client.headers["x-vision-lease"] = response.json()["token"]
            elif cmd["op"] == "frame":
                busy = bool(cmd.get("busy"))
                state.vision_interaction_busy = lambda busy=busy: busy
                if "pair_scene" in cmd:
                    photo = pairs[cmd["pair_scene"]]
                elif "jpeg" in cmd:
                    photo = base64.b64decode(cmd["jpeg"], validate=True)
                elif "phone" in cmd:
                    if lifted is None:
                        height = 220 if cmd.get("recover") else 188 if cmd.get("small") else 236
                        lifted = (lift_frames(photos, 226, cup=True) if cmd.get("cup")
                                  else lift_frames(photos, height))
                    photo = lifted[cmd["profile"], cmd.get("pan", False), cmd["phone"]]
                elif "lift" in cmd:
                    photo = moved[cmd["label"], cmd["lift"]]
                else:
                    photo = photos[cmd["profile"], cmd["label"]]
                # 对照组维持 400 ms 常规检测，不因画面变化提前采样。
                with (patch("yuiro.vision_scene.CHANGE_THRESHOLD", 2)
                      if cmd.get("fixed") else nullcontext()):
                    response = await client.post("frame?lines=true", content=photo)
                response.raise_for_status()
                result = response.json()
                if "jpeg" in cmd:
                    # 只读公开造样时嵌入的灰阶帧号，核对面板实际传来的字节。
                    img = cv2.imdecode(np.frombuffer(photo, dtype=np.uint8), 0)
                    result["mark"] = round((float(img[3:13, -13:-3].mean()) - 20) / 30)
            elif cmd["op"] == "updates":
                # 仅在帧路由已返回后冲刷诊断管道，产品路由不等待物品任务。
                if task := getattr(state, "object_job", None):
                    await task
                if baseline and state.face_lease.objects.pursuit:
                    lift = state.face_lease.objects.pursuit.lift
                    if lift:
                        lift.retried = True
            elif cmd["op"] == "receipt":
                assert receive_visual_playback(state, cmd["receipt"])
            elif cmd["op"] == "stop":
                response = await client.delete("lease")
                response.raise_for_status()
                if task := getattr(state, "object_job", None):
                    await task
                await asyncio.sleep(0)
                assert state.face_lease is None
            else:
                raise ValueError("未知的诊断请求")
            print(json.dumps({"data": result, "events": events}), file=output, flush=True)
            events.clear()
        if closing := getattr(state, "wave_job", None):
            await closing


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        asyncio.run(main(sys.__stdout__))
