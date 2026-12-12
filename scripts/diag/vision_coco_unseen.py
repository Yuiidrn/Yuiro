"""COCO val2017 独立验证。首次加 --download 缓存公开图片，--verify-only 只核验数据。

排除先前开发集 244 张和留出集 345 张，锁定其余所有手机与书本样本，再分层补足
猫、狗、杯和背景。每张图只允许一个胜出标签，但各类标注数可重叠。误报按未标注
计，背景误报另报。模型和阈值在首轮验证前固定，脚本不提供调参或逐图错误导出。
数据来源 https://cocodataset.org/#download 与 https://huggingface.co/datasets/merve/coco 。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import PIL
from PIL import Image

if __package__:
    from . import vision_coco_holdout as prior
else:
    import vision_coco_holdout as prior


GROUPS = {
    "phone": 82,
    "book": 79,
    "phone_book": 27,
    "cat": 80,
    "dog": 80,
    "cup": 90,
    "context": 180,
    "other": 132,
}
SPLIT = "492efebd078676089b6f81ae48da0ba231d25735ace9a57f1bab4da3249ba4f0"
MANIFEST = "0c8c786cab1e00d8ea511392312201f7abb02873e9d8debe005a5b577d8b87f1"
FROZEN = {
    "nano": ("c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d", 0.60),
    "tiny": ("427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7", 0.70),
}


def select(data: dict):
    development, heldout, boxes = prior.select(data, include_development=True)
    images = {image["id"]: image for image in data["images"]}
    ids = sorted(images.keys() - development.keys() - heldout.keys())
    random.Random(20261214).shuffle(ids)
    remaining = GROUPS.copy()
    unseen = {}
    for idx in ids:
        classes = boxes[idx].keys() & prior.COCO.keys()
        if classes & {77, 84}:
            unseen[idx] = (
                "phone_book" if {77, 84} <= classes else ("phone" if 77 in classes else "book")
            )
            continue
        if len(classes) > 1:
            continue
        if classes:
            key = prior.COCO[next(iter(classes))]
        else:
            key = "context" if prior.CONTEXT.intersection(boxes[idx]) else "other"
        if remaining[key]:
            unseen[idx] = key
            remaining[key] -= 1

    digest = hashlib.sha256(json.dumps(list(unseen.items())).encode()).hexdigest()
    if len(development.keys() | heldout.keys() | unseen.keys()) != 244 + 345 + 750:
        raise SystemExit("三批样本发生重叠或数量变化")
    if digest != SPLIT or Counter(unseen.values()) != GROUPS:
        raise SystemExit("验证集编号或分组不符")
    return unseen, images, boxes


def load(download: bool):
    cache = prior.CACHE
    directory = cache / "unseen"
    if download:
        directory.mkdir(parents=True, exist_ok=True)
    raw = prior.read_sample(
        cache / "coco-val.json", "annotations/instances_val2017.json", 21_000_000, download
    )
    if hashlib.sha256(raw).hexdigest() != prior.ANNOTATIONS:
        raise SystemExit("标注文件校验失败")
    unseen, images, boxes = select(json.loads(raw))

    def fetch(idx):
        name = f"{idx:012d}.jpg"
        data = prior.read_sample(directory / name, f"val2017/{name}", 2_000_000, download)
        return name, data

    with ThreadPoolExecutor(max_workers=8) as pool:
        sources = list(pool.map(fetch, unseen))
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sources
    ).encode()
    if hashlib.sha256(manifest).hexdigest() != MANIFEST:
        raise SystemExit("验证集图片清单校验失败")
    if download:
        (cache / "unseen.sha256").write_bytes(manifest)

    frames = []
    for idx, (name, data) in zip(unseen, sources, strict=True):
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
            width, height = image.size
            meta = images[idx]
            if (width, height) != (meta["width"], meta["height"]):
                raise SystemExit(f"图像尺寸与标注不符 {name}")
            # 与上轮留出集相同的 416×312 外接尺寸、等比缩放和 JPEG 压缩。
            frame = image.convert("RGB")
            frame.thumbnail((416, 312))
            target = io.BytesIO()
            frame.save(target, "JPEG", quality=75)
            truth = {prior.COCO[k]: v for k, v in boxes[idx].items() if k in prior.COCO}
            frames.append((unseen[idx], width, height, truth, target.getvalue()))
    return frames


def evaluate(detectors, frames):
    # 使用相同字节，并逐帧交换两种模型的先后次序。冷启动、预热和计分不计入推理时间。
    for detector in detectors.values():
        for *_, jpeg in frames[:4]:
            detector.locate(jpeg)
    counts = {
        key: {label: Counter(present=0, hit=0, inside=0, false=0) for label in prior.COCO.values()}
        for key in detectors
    }
    large = {
        key: {label: Counter(present=0, hit=0) for label in ("phone", "book")} for key in detectors
    }
    totals = {
        key: Counter(hit=0, inside=0, false=0, negative_false=0, abstain=0) for key in detectors
    }
    timings = {key: [] for key in detectors}
    paired = Counter(both=0, nano_only=0, tiny_only=0, neither=0)
    order = list(detectors)
    for _, width, height, truth, jpeg in frames:
        correct = set()
        for key in order:
            start = time.perf_counter()
            result = detectors[key].locate(jpeg)
            timings[key].append((time.perf_counter() - start) * 1000)
            for label, boxes in truth.items():
                counts[key][label]["present"] += 1
                if (
                    label in large[key]
                    and max(w * h for _, _, w, h in boxes) >= 0.03 * width * height
                ):
                    large[key][label]["present"] += 1
                    large[key][label]["hit"] += int(result is not None and result.label == label)
            if result is None:
                totals[key]["abstain"] += 1
                continue
            label = result.label
            if label not in truth:
                totals[key]["false"] += 1
                totals[key]["negative_false"] += int(not truth)
                counts[key][label]["false"] += 1
                continue
            x, y = (result.x + 1) * width / 2, (result.y + 1) * height / 2
            inside = any(l <= x <= l + w and t <= y <= t + h for l, t, w, h in truth[label])
            for counter in (counts[key][label], totals[key]):
                counter["hit"] += 1
                counter["inside"] += int(inside)
            correct.add(key)
        order.reverse()
        if truth:
            outcome = "both" if len(correct) == 2 else "neither"
            if len(correct) == 1:
                outcome = next(iter(correct)) + "_only"
            paired[outcome] += 1

    return {
        "paired_hits": paired,
        **{
            key: {
                "totals": totals[key],
                "counts": counts[key],
                "large": large[key],
                "p50_p95_p99_ms": np.percentile(timings[key], [50, 95, 99]).round(2).tolist(),
            }
            for key in detectors
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true", help="补齐缺失的公开样本")
    parser.add_argument("--verify-only", action="store_true", help="仅核验数据，不加载模型")
    args = parser.parse_args()
    frames = load(args.download)
    report = {
        "images": len(frames),
        "groups": Counter(group for group, *_ in frames),
        "negative": sum(not truth for _, _, _, truth, _ in frames),
        "split_sha256": SPLIT,
        "manifest_sha256": MANIFEST,
        "pillow": PIL.__version__,
        "frames_sha256": hashlib.sha256(
            b"".join(hashlib.sha256(jpeg).digest() for *_, jpeg in frames)
        ).hexdigest(),
    }
    if not args.verify_only:
        import onnxruntime as ort

        objects = prior.objects
        models = {
            key: (objects.MODELS[key].sha256, objects.MODELS[key].min_score) for key in FROZEN
        }
        if (
            models != FROZEN
            or objects.MIN_SCORE_BY_LABEL != {"book": 0.4}
            or objects.MIN_MARGIN != 0.08
        ):
            raise SystemExit("正式模型或门槛已变更，不能与首次盲测混用")
        report.update(
            onnxruntime=ort.__version__,
            models=models,
            thresholds=objects.MIN_SCORE_BY_LABEL,
            min_margin=objects.MIN_MARGIN,
        )
        detectors = {key: objects.ObjectDetector(key) for key in FROZEN}
        report.update(evaluate(detectors, frames))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
