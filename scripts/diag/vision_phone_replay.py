"""复测手机局部取景。固定公开样本，重复静帧只测定位稳定性，不代表实时视频。"""

import json
import sys
import time
from collections import Counter
from contextlib import redirect_stdout

import numpy as np
from vision_coco_unseen import load
from vision_focus_bridge import frames, lift_frames
from yuiro.vision_gesture import WaveClassifier
from yuiro.vision_lift import LiftTrack
from yuiro.vision_objects import ObjectDetector


def scan(detector, jpeg, hint=None):
    found, following = detector.scan_phone(jpeg, hint)
    if hint is None and following:
        return detector.scan_phone(jpeg, following)
    return found, following


def stills():
    samples = load(False)
    detector = ObjectDetector()
    for *_, jpeg in samples[:5]:
        detector.locate(jpeg)
    stats = Counter()
    timings = {"full": [], "probe": [], "crop": []}
    for i, (_, width, height, truth, jpeg) in enumerate(samples):
        stats["phone_present"] += int("phone" in truth)
        stats["no_object"] += int(not truth)
        for mode in (["full", "probe"] if i % 2 else ["probe", "full"]):
            start = time.perf_counter()
            if mode == "full":
                original = detector.locate(jpeg)
            else:
                found, hint = detector.scan_phone(jpeg, None)
            timings[mode].append((time.perf_counter()-start)*1000)
        assert original == found
        if hint:
            stats["weak"] += 1
            stats["weak_no_object"] += int(not truth)
            for _ in range(2):
                start = time.perf_counter()
                found, hint = detector.scan_phone(jpeg, hint)
                timings["crop"].append((time.perf_counter()-start)*1000)
                if not found:
                    break
        if not found or found.label != "phone":
            continue
        mode = "original" if original else "additional"
        stats[mode] += 1
        if "phone" not in truth:
            stats[mode+"_false"] += 1
            stats[mode+"_false_no_object"] += int(not truth)
            continue
        x, y = (found.x+1)*width/2, (found.y+1)*height/2
        stats[mode+"_inside"] += int(any(
            l <= x <= l+w and t <= y <= t+h for l, t, w, h in truth["phone"]
        ))
    return {"samples": len(samples), "counts": stats, "p50_p95_ms": {
        name: np.percentile(values, [50, 95]).round(2).tolist()
        for name, values in timings.items() if values
    }}


def sweep(*, recovery=False):
    photos = frames()
    detector = ObjectDetector()
    hand = WaveClassifier(landmarks_only=recovery)
    rows = []
    try:
        for height in range(180, 245, 4 if recovery else 8):
            # 原尺寸原位置和未参与调试的中间尺寸、偏移位置分别计数。
            center = 293 if height % 8 == 4 else 281
            images = lift_frames(photos, height, center=center)
            for profile in ("self", "friend"):
                for motion in ("up", "pan", "down", "still"):
                    samples = []
                    for i in range(4):
                        offset = 0 if motion == "still" else (3-i if motion == "down" else i)*20
                        img = images[profile, motion == "pan", offset]
                        _, reading = hand.grip(img)
                        face = -2*offset/312 if motion == "pan" else 0
                        samples.append((img, reading, face))
                    result = [height, profile, motion]
                    for enabled in (False, True):
                        probe = recovery or enabled
                        hint = None
                        track = LiftTrack()
                        events = ""
                        for _ in range(2):
                            first = samples[0][0]
                            if probe:
                                item, hint = scan(detector, first, hint)
                            else:
                                item = detector.locate(first)
                            if not item or item.label != "phone":
                                break
                        else:
                            for i, (img, reading, face) in enumerate(samples):
                                if recovery and enabled and reading.empty and track.claim_retry(i*.125):
                                    _, reading = hand.grip(img, mirror=True)
                                grip = reading.sample
                                if hint:
                                    item, hint = detector.scan_phone(img, hint)
                                else:
                                    item = detector.locate(img)
                                raised = track.observe(item, grip, face, i*.125)
                                events += "L" if raised else "-" if not item else "H" if grip else "o"
                        result.append(events)
                    rows.append(result)
    finally:
        hand.close()
    return rows


if __name__ == "__main__":
    with redirect_stdout(sys.stderr):
        result = (sweep(recovery="--recovery" in sys.argv)
                  if "--sweep" in sys.argv else stills())
    print(json.dumps(result))
