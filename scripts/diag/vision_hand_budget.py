"""公开手机与单人样图。测手势模型的释放、首句争用和不同大小下的举起判定。"""

import asyncio
import json
import sys
import time
from contextlib import redirect_stdout
from types import SimpleNamespace

from vision_focus_bridge import frames, lift_frames
from vision_sentence_contention import CASES, Chat
from yuiro.vision import revoke_face
from yuiro.vision_face import FaceLease
from yuiro.vision_gesture import WaveClassifier
from yuiro.vision_lift import LiftTrack, hand_sample
from yuiro.vision_objects import ObjectDetector


def sweep(photos):
    """直接看相同 JPEG 序列的检测覆盖。几何基准为已知的位移量。"""
    hand = WaveClassifier()
    rows = []
    try:
        for name in ("nano", "tiny"):
            detector = ObjectDetector(name)
            for height in range(180, 245, 8):
                images = lift_frames(photos, height)
                for profile in ("self", "friend"):
                    for motion in ("up", "pan", "down"):
                        track = LiftTrack()
                        events = []
                        for i in range(4):
                            offset = (3-i if motion == "down" else i)*20
                            img = images[profile, motion == "pan", offset]
                            item = detector.locate(img)
                            lines = {}
                            hand.palm(img, lines=lines)
                            grip = hand_sample(lines.get("hand"))
                            face = -2*offset/312 if motion == "pan" else 0
                            raised = track.observe(item, grip, face, i*.125)
                            events.append("L" if raised else "-" if not item else "H" if grip else "o")
                        rows.append([name, height, profile, motion, "".join(events)])
    finally:
        hand.close()
    return rows


async def release(photos, chat):
    image = lift_frames(photos)["self", False, 0]
    rows = []
    for _ in range(12):
        state = SimpleNamespace()
        lease = state.face_lease = FaceLease(("fixture", 1), "observe")
        lease.wave_classifier = await asyncio.to_thread(WaveClassifier)
        await asyncio.to_thread(lease.wave_classifier.palm, image)
        await asyncio.sleep(.02)
        probe = Chat(CASES["mixed"]) if chat else None
        start = time.perf_counter()
        revoke_face(state, lease)
        row = {"revoke": round((time.perf_counter()-start)*1000, 3)}
        closing = getattr(state, "wave_job", None)
        if probe:
            turn = asyncio.create_task(probe.run())
            await asyncio.sleep(.01)
            row["tick"] = round((time.perf_counter()-start)*1000, 3)
            await turn
            row["audio"] = probe.result()["first_audio_ms"]
            row["still_closing"] = bool(closing and not closing.done())
        if closing:
            await closing
        row["joined"] = round((time.perf_counter()-start)*1000, 3)
        assert not getattr(state, "wave_job", None)
        rows.append(row)
    return rows


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        photos = frames()
        result = (sweep(photos) if "--sweep" in sys.argv
                  else asyncio.run(release(photos, "--chat" in sys.argv)))
    print(json.dumps(result))
