"""固定手机样图，比较正常手部、漏检复核和同开挥手的物品侧路耗时。"""
import asyncio
import json
import sys
import time
from contextlib import redirect_stdout
from types import SimpleNamespace

import numpy as np
from vision_focus_bridge import frames, lift_frames
from yuiro.vision_face import FaceLease
from yuiro.vision_gesture import WaveClassifier
from yuiro.vision_lift import LiftTrack
from yuiro.vision_objects import ObjectDetector
from yuiro.vision_scene import ObjectObservation, ObjectPursuit


async def replay(reverse=False):
    detector = ObjectDetector()
    photos = frames()
    images = {n: lift_frames(photos, n) for n in (220, 236)}
    rows = {}
    events = []

    async def emit(update):
        events.append(update)
        return 1

    for only in (True, False) if reverse else (False, True):
        classifier = WaveClassifier(landmarks_only=only)
        lease = FaceLease(("fixture", 1), "observe", present=True, greet=True, follow=True)
        lease.objects = scene = ObjectObservation(
            detector=detector, lift_objects=True, follow_movement=True,
        )
        lease.wave_classifier = classifier
        lease.wave_state = "ready"
        lease.feedback = {"intent_id": "test", "phase": "started"}
        state = SimpleNamespace(
            face_lease=lease, vision_attention_broadcast=emit, vision_interaction_busy=lambda: False,
            characters=SimpleNamespace(
                store=SimpleNamespace(active=lambda: "fixture"), switching=False, revision=1,
            ),
        )
        try:
            for size, samples in images.items():
                ticks = [samples["self", False, off] for off in (0, 20, 40)]
                items = [detector.locate(jpeg) for jpeg in ticks]
                grips = [classifier.grip(jpeg)[1] for jpeg in ticks]
                assert all(item and item.label == "phone" for item in items)
                assert grips[2].empty == (size == 220)
                modes = ["geometry"] if only else ["gesture", "wave"]
                # 同一输入交替开关复核。挥手模式从路由已经取得原图手势后开始计时。
                for mode in modes:
                    lease.wave_requested = mode == "wave"
                    for i in range(32):
                        for enable in (False, True) if i % 2 else (True, False):
                            key = f"{size}_{mode}_{'retry' if enable else 'base'}"
                            track = LiftTrack(retried=not enable)
                            now = time.monotonic()
                            for j in range(2):
                                track.observe(items[j], grips[j].sample, 0, now-.25+j*.125)
                            scene.pursuit = ObjectPursuit("test", now+.7, items[1], lift=track)
                            scene.sampled_at = now-.125
                            events.clear()
                            lease.attention_sequence += 1
                            start = time.perf_counter()
                            scene.step(
                                state, lease, bytearray(ticks[2]), now, verified=True, busy=False,
                                face_y=0, hand=grips[2] if lease.wave_requested else None,
                            )
                            await state.object_job
                            ms = (time.perf_counter()-start)*1000
                            if job := getattr(state, "wave_job", None):
                                await job
                            assert len(events) == 1 and events[0]["state"] == "sample"
                            if i >= 2:
                                rows.setdefault(key, []).append((ms, int("lift" in events[0])))
        finally:
            await asyncio.to_thread(classifier.close)
    return {key: {
        "n": len(data), "raised": sum(hit for _, hit in data),
        "p50_p95_ms": np.percentile([ms for ms, _ in data], [50, 95]).round(2).tolist(),
    } for key, data in rows.items()}


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        results = asyncio.run(replay("--reverse" in sys.argv))
    print(json.dumps(results))
