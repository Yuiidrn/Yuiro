"""对公开回放改变采样相位，按每次选择统计交接和歧义。只输出时间与计数。"""

import json
import math
import statistics
import tempfile
from collections import Counter
from itertools import product
from pathlib import Path

from speaker_replay import ROOT, FaceModels, SpeakerReplay

from yuiro.vision_speaker import MouthMeter, SpeakerAttention


def evaluate(samples, gaps, first, offset):
    tracker = SpeakerAttention()
    counts = Counter()
    handoff = None
    for stamp, _, busy, tracking, _ in samples:
        ms = stamp + offset
        if not tracking:
            tracker.lost(ms / 1000)
            continue
        assert busy
        picked = tracker.step(("probe", 1, "speech"), ms / 1000, gaps[ms // 40])
        if ms < 6000:
            expected = first if ms < 3000 else 1 - first
            counts["solo"] += 1
            if picked == expected:
                counts["hits"] += 1
                if ms >= 3000 and handoff is None:
                    handoff = ms - 3000
            elif picked is not None:
                counts["opposite"] += 1
                if ms >= 3100 or ms < 3000:
                    counts["oppositeOutsideFirst100"] += 1
        else:
            key = "transition" if ms < 6400 else "overlap" if ms < 8400 else "still"
            counts[key] += 1
            counts[key + "Picks"] += int(picked is not None)
    assert handoff is not None
    return handoff, counts


def summarize(runs):
    times = [ms for ms, _ in runs]
    totals = Counter()
    for _, counts in runs:
        totals.update(counts)
    return {
        "runs": len(runs), "p50": statistics.median(times),
        "p95": sorted(times)[math.ceil(.95 * len(times)) - 1], "max": max(times),
        "counts": dict(totals),
    }


def cuts(cache):
    """换起点与切入位置。沿用相同视频，但独立于最初八组的采样时序。"""
    totals = Counter()
    handoffs = []
    for (reverse, _), (_, _, gaps) in cache.items():
        original = int(reverse)
        for start in range(0, 21, 4):
            for reply in range(0, 20, 4):
                for phase in range(0, 90, 10):
                    for both in (False, True):
                        tracker = SpeakerAttention()
                        first = None
                        for ms in range(phase, 3350, 90):
                            index = start + ms // 40
                            if ms >= 1800:
                                index = (150 if both else 75) + reply + (ms - 1800) // 40
                            pick = tracker.step(("probe", 1, "speech"), ms / 1000, gaps[index])
                            if ms < 1800:
                                continue
                            if both:
                                key = "transition" if ms < 2200 else "overlap"
                                totals[key] += 1
                                if pick is not None:
                                    totals[key + ("Old" if pick == original else "New")] += 1
                            elif pick == 1 - original and first is None:
                                first = ms - 1800
                            elif ms >= 1900 and pick == original:
                                totals["oppositeAfter100"] += 1
                        if not both:
                            totals["runs"] += 1
                            if first is not None:
                                handoffs.append((first, Counter()))
    return {**summarize(handoffs), "counts": dict(totals)}


def controls(cache, *, jitter=False):
    """独立平移两人的开合序列。对照为原人继续说话，另一人保持原来的听者口型。"""
    counts = Counter()
    schedules = [(80, 100, 110, 70, 130)] if jitter else [(75,), (95,), (120,)]
    phases = (5, 25, 60) if jitter else (10, 45, 70)
    for (reverse, _), (_, _, gaps) in cache.items():
        old = int(reverse)
        for steps, start, offset, phase in product(
            schedules, range(0, 30, 5), range(0, 25, 3), phases
        ):
            counts["runsPerMode"] += 1
            solo, both = SpeakerAttention(), SpeakerAttention()
            stamp, index = phase, 0
            while stamp < 3150:
                at = stamp / 1000
                if stamp < 1800:
                    values = gaps[start + stamp // 40]
                    solo.step(("probe", 1, "speech"), at, values)
                    both.step(("probe", 1, "speech"), at, values)
                else:
                    i = (stamp - 1800) // 40
                    # 第 150 帧起双方均运动，前 75 帧中另一人的口型固定但仍有检测抖动。
                    continuing = gaps[150 + start // 2 + i][old]
                    for tracker, base in ((solo, 0), (both, 150)):
                        partner = gaps[base + offset + i][1 - old]
                        pair = (partner, continuing) if old else (continuing, partner)
                        pick = tracker.step(("probe", 1, "speech"), at, pair)
                        mode = "solo" if tracker is solo else (
                            "transition" if stamp < 2200 else "overlap")
                        counts[mode] += 1
                        if pick is not None:
                            counts[mode + ("Old" if pick == old else "New")] += 1
                stamp += steps[index % len(steps)]
                index += 1
    return dict(counts)


def check_canvas_cases(cache):
    """固定旧版与新版各自最慢的切入点。画布的输入须与当前引擎逐次一致。"""
    path = Path(__file__).with_name("speaker_tail_cases.json")
    cases = json.loads(path.read_text())
    assert {(row["rightFirst"], row["reply"]) for row in cases} == set(
        product((False, True), (0, 8))
    )
    for row in cases:
        gaps = cache[False, row["rightFirst"]][2]
        track = SpeakerAttention()
        choices = []
        for ms in range(50, 4550, 90):
            index = ms // 40 if ms < 1800 else 75 + row["reply"] + (ms - 1800) // 40
            choices.append(track.step(("probe", 1, "speech"), ms / 1000, gaps[index]))
        assert choices == row["after"]


def sweep():
    evidence = ROOT.parents[1] / "docs/plan/2026-12-12-speaker-attention-evidence.json"
    cases = json.loads(evidence.read_text())["cases"]
    meter, model = MouthMeter(), FaceModels()
    fixed, varied = [], []
    # 相同场景可能出现多次。按帧号在内存复用数值，避免重复跑推理。
    cache = {}
    with tempfile.TemporaryDirectory() as tmp:
        # 原时序只有三种组合。补足左右与先后同时交换的第四组，参与切换起点测试。
        for key in product((False, True), repeat=2):
            replay = SpeakerReplay("probe", Path(tmp) / "test.wav", *key)
            cache[key] = replay, tuple([v] for v in replay.templates), {}
        for case in cases:
            key = case["reverse"], case.get("rightFirst", False)
            replay, templates, gaps = cache[key]
            on = case["rows"][1]
            first = int(on["moves"][0]["who"] == "friend")
            for offset in range(-100, 101, 5):
                for stamp, _, _, tracking, _ in on["samples"]:
                    i = (stamp + offset) // 40
                    if not tracking or i in gaps:
                        continue
                    assert 0 <= i < len(replay.frames)
                    kind, value = model.inspect(replay.frames[i], match=True,
                                                pair_templates=templates, mouth=meter)
                    assert kind == "pair_motion"
                    gaps[i] = value[1]
                run = evaluate(on["samples"], gaps, first, offset)
                if offset == 0:
                    fixed.append(run)
                varied.append(run)
    for replay, templates, gaps in cache.values():
        for i in range(210):
            if i not in gaps:
                kind, value = model.inspect(replay.frames[i], match=True,
                                            pair_templates=templates, mouth=meter)
                assert kind == "pair_motion"
                gaps[i] = value[1]
    check_canvas_cases(cache)
    return {"fixed": summarize(fixed), "fixedMs": [t for t, _ in fixed],
            "shifted": summarize(varied), "cuts": cuts(cache), "controls": controls(cache),
            "jitter": controls(cache, jitter=True)}


if __name__ == "__main__":
    result = sweep()
    print(json.dumps(result))
    assert not result["fixed"]["counts"].get("opposite")
    assert not result["shifted"]["counts"].get("oppositeOutsideFirst100")
    assert result["shifted"]["counts"]["overlapPicks"] == 0
    assert result["shifted"]["counts"]["stillPicks"] == 0
    assert result["shifted"]["p95"] <= 445 and result["shifted"]["max"] <= 480
    assert result["cuts"]["runs"] == result["cuts"]["counts"]["runs"] == 1080
    assert result["cuts"]["p95"] < 940 and result["cuts"]["max"] < 1200
    assert result["cuts"]["counts"]["oppositeAfter100"] < 393
    assert not result["cuts"]["counts"].get("overlapOld")
    assert not result["cuts"]["counts"].get("overlapNew")
    # 同一人的继续发言至少维持旧版覆盖量，冲突后的选择须低于原记录。
    for key, runs, solo, overlap in (("controls", 1944, 27954, 43), ("jitter", 648, 8865, 20)):
        counts = result[key]
        assert counts["runsPerMode"] == runs
        assert not counts.get("soloNew") and counts["soloOld"] >= solo
        assert counts.get("overlapOld", 0) + counts.get("overlapNew", 0) < overlap
