"""离线回放 scikit-image 0.24 公开样图，--coco128 额外核对 128 张图的标注框。

将官方包 skimage/data 的 coffee.png、chelsea.png、brick.png 放入
.env-local/vision-fixtures，或用 --fixtures 指向该 data 目录。脚本不联网、不开镜头。
可选 coco128.zip 置于同目录，来源 https://docs.ultralytics.com/datasets/detect/coco128/ 。
"""

import argparse
import hashlib
import io
import json
import math
import statistics
import sys
import time
import zipfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro import vision_objects as objects

SAMPLES = {
    "coffee.png": (
        "cup",
        "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7",
    ),
    "chelsea.png": (
        "cat",
        "596aa1e7cb875eb79f437e310381d26b338a81c2da23439704a73c4651e8c4bb",
    ),
    "brick.png": (
        None,
        "7966caf324f6ba843118d98f7a07746d22f6a343430add0233eca5f6eaaa8fcf",
    ),
}


def samples(directory: Path):
    for name, (expected, digest) in SAMPLES.items():
        data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"公开样图校验失败 {name}")
        with Image.open(io.BytesIO(data)) as source:
            frame = source.convert("RGB")
            frame.thumbnail((416, 312))
            stream = io.BytesIO()
            frame.save(stream, "JPEG", quality=75)
        yield name, stream.getvalue(), expected


def offset_crops(detector, frames):
    """在四个不同位置裁剪同一场景，完整保留主体，测与原图推理中心的偏移。"""
    result = {}
    for name, jpeg, expected in frames:
        if expected is None:
            continue
        base = detector.locate(jpeg)
        with Image.open(io.BytesIO(jpeg)) as image:
            image.thumbnail((288, 192))
            scene = Image.new("RGB", (544, 432), (114, 114, 114))
            scene.paste(image, (128, 120))
            cx = 128 + (base.x + 1) * image.width / 2
            cy = 120 + (base.y + 1) * image.height / 2
        correct = 0
        errors = []
        for left, top in ((0, 0), (128, 0), (0, 120), (128, 120)):
            frame = scene.crop((left, top, left + 416, top + 312))
            stream = io.BytesIO()
            frame.save(stream, "JPEG", quality=75)
            obj = detector.locate(stream.getvalue())
            if obj and obj.label == expected:
                x = left + (obj.x + 1) * frame.width / 2
                y = top + (obj.y + 1) * frame.height / 2
                errors.append(round(math.hypot(x - cx, y - cy), 2))
                if obj.x * (cx - left - 208) > 0 and obj.y * (cy - top - 156) > 0:
                    correct += 1
        result[name] = {"crops": 4, "correct_quadrant": correct, "offset_px": errors}
    return result


def coco128(archive: Path):
    """YOLO 格式的物体中心和宽高都相对原图归一化，等比缩图后仍可直接比较。"""
    if hashlib.sha256(archive.read_bytes()).hexdigest() != (
        "61e5e3028863d8ffc3b81d6a514603954889f0edd5e4b44c4ce60b2da99aeb8e"
    ):
        raise SystemExit("COCO128 样本包校验失败")
    with zipfile.ZipFile(archive) as data:
        names = set(data.namelist())
        for name in sorted(names):
            if not name.endswith(".jpg"):
                continue
            key = name.replace("/images/", "/labels/").replace(".jpg", ".txt")
            rows = data.read(key).decode().splitlines() if key in names else []
            boxes = {}
            for row in rows:
                category, x, y, width, height = map(float, row.split())
                label = objects.LABELS.get(int(category))
                if label:
                    boxes.setdefault(label, []).append((x, y, width, height))
            with Image.open(io.BytesIO(data.read(name))) as source:
                frame = source.convert("RGB")
                frame.thumbnail((416, 312))
                stream = io.BytesIO()
                frame.save(stream, "JPEG", quality=75)
            yield stream.getvalue(), boxes, frame.size


def compare_centers(detector, archive):
    counts = {
        label: {"present": 0, "hit": 0, "false": 0, "inside_box": 0}
        for label in objects.LABELS.values()
    }
    errors = []
    frames = 0
    for jpeg, boxes, (width, height) in coco128(archive):
        frames += 1
        for label in boxes:
            counts[label]["present"] += 1
        found = detector.locate(jpeg)
        if not found:
            continue
        count = counts[found.label]
        if found.label not in boxes:
            count["false"] += 1
            continue
        count["hit"] += 1
        x, y = (found.x + 1) / 2, (found.y + 1) / 2
        targets = boxes[found.label]
        if any(abs(cx - x) <= w / 2 and abs(cy - y) <= h / 2 for cx, cy, w, h in targets):
            count["inside_box"] += 1
        # 多个同类物品时取最近的标注中心。归一到整张图的对角线长度。
        distance = min(
            math.hypot((x - cx) * width, (y - cy) * height) for cx, cy, _, _ in targets
        )
        errors.append(distance / math.hypot(width, height) * 100)
    if frames != 128:
        raise SystemExit("COCO128 读取张数异常")
    return counts, {
        "hits": len(errors),
        "median_diagonal_pct": round(statistics.median(errors), 3) if errors else None,
        "max_diagonal_pct": round(max(errors), 3) if errors else None,
    }


def reference(detector, jpeg):
    """改造前的同权重基线，计算全部候选×类别分数，仅选出类别。"""
    tensor = objects._input(jpeg)
    output = detector._session.run(None, {detector._input_name: tensor})[0]
    return objects._label([output[:, :, 4:5] * output[:, :, 5:]])


def percentiles(values):
    return {
        "frames": len(values),
        "p50_ms": round(statistics.median(values), 2),
        "p95_ms": round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixtures", type=Path, default=ROOT / ".env-local/vision-fixtures"
    )
    parser.add_argument("--coco128", action="store_true")
    args = parser.parse_args()
    frames = list(samples(args.fixtures))
    t0 = time.perf_counter()
    detector = objects.ObjectDetector()
    t1 = time.perf_counter()
    first = detector.locate(frames[0][1])
    t2 = time.perf_counter()
    if not first or first.label != frames[0][2]:
        raise SystemExit("首帧未能识别杯子")
    timings, baseline, labels = [], [], {}
    for i in range(20):
        for name, jpeg, expected in frames:
            for old in ((True, False) if i % 2 == 0 else (False, True)):
                start = time.perf_counter()
                if old:
                    label = reference(detector, jpeg)
                    baseline.append((time.perf_counter() - start) * 1000)
                else:
                    obj = detector.locate(jpeg)
                    timings.append((time.perf_counter() - start) * 1000)
                    label = obj.label if obj else None
                if label != expected:
                    raise SystemExit(f"{name} 预期 {expected}，实际 {label}")
                labels[name] = label
    result = {
        "model": objects.MODEL_NAME,
        "threshold": objects.MIN_SCORE,
        "threshold_overrides": objects.MIN_SCORE_BY_LABEL,
        "labels": labels,
        "init_ms": round((t1 - t0) * 1000, 2),
        "first_ms": round((t2 - t1) * 1000, 2),
        **percentiles(timings),
        "label_reference": percentiles(baseline),
        "offset_crops": offset_crops(detector, frames),
    }
    if args.coco128:
        result["coco128"], result["center_error"] = compare_centers(
            detector, args.fixtures / "coco128.zip"
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
