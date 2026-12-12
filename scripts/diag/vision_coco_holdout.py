"""离线复跑 COCO val2017 的 345 张留出图。首次取公开样本可加 --download。

使用 scripts/setup/downloads/download_object_model.py 安装正式模型。数据来自
https://huggingface.co/datasets/merve/coco 。只写本地缓存与校验清单，不上传图像。
先排除 244 张开发图。一次只输出一个类别，按图计数，含大目标分组与中心落框数。
三种门槛均走正式 ObjectDetector.locate，计时覆盖 JPEG 解码到选出中心。
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import random
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro import vision_objects as objects

CACHE = ROOT / ".env-local/vision-bench2"
ANNOTATIONS = "e8c7f7908f1d7278341fae127d0da654f102f11bd7b21d8aeefa635b8c810b6f"
MANIFEST = "c3beaea416151fa11c64c8b0debb619eb595cad5d1887f069e4d2007114a5a44"
DEV_MANIFEST = "80484b4641ba4c403d4b9595575a9d8417ce59d5207feca00ab5f70a06d57637"
COCO = {17: "cat", 18: "dog", 47: "cup", 77: "phone", 84: "book"}
# 负例中额外覆盖有人、家具或电子设备的场景。
CONTEXT = {1, 63, 64, 65, 67, 72, 73, 74, 75, 76, 85}
GROUPS = (
    "phone_large",
    "phone_small",
    "book_large",
    "book_small",
    "cat",
    "dog",
    "cup",
    "context",
    "other",
)


def read_sample(path: Path, remote: str, limit: int, download: bool) -> bytes:
    if path.exists():
        with path.open("rb") as stream:
            data = stream.read(limit + 1)
        if len(data) <= limit:
            return data
        raise SystemExit(f"文件过大 {path}")
    if not download:
        raise SystemExit(f"缺少 {path}，可加 --download 获取公开数据")
    sources = (
        f"https://hf-mirror.com/datasets/merve/coco/resolve/main/{remote}",
        f"https://huggingface.co/datasets/merve/coco/resolve/main/{remote}",
    )
    if remote.startswith("val2017/"):
        sources += (f"https://images.cocodataset.org/{remote}",)
    for url in sources:
        try:
            with urllib.request.urlopen(url, timeout=15) as response:
                data = response.read(limit + 1)
        except OSError:
            continue
        if data and len(data) <= limit and not data.lstrip().startswith(b"<"):
            path.write_bytes(data)
            return data
    raise SystemExit(f"下载失败 {remote}")


def select(data: dict, *, include_development: bool = False):
    images = {item["id"]: item for item in data["images"]}
    boxes = defaultdict(lambda: defaultdict(list))
    for annotation in data["annotations"]:
        boxes[annotation["image_id"]][annotation["category_id"]].append(
            annotation["bbox"]
        )

    def group(idx: int) -> str | None:
        classes = boxes[idx].keys() & COCO.keys()
        targets = classes & {77, 84}
        if len(targets) == 1:
            key = next(iter(targets))
            area = max(w * h for _, _, w, h in boxes[idx][key])
            large = area >= 0.03 * images[idx]["width"] * images[idx]["height"]
            return COCO[key] + ("_large" if large else "_small")
        if len(classes) == 1:
            return COCO[next(iter(classes))]
        if not classes:
            return "context" if CONTEXT.intersection(boxes[idx]) else "other"
        return None

    def split(seed, counts, exclude=()):
        ids = sorted(images.keys() - set(exclude))
        random.Random(seed).shuffle(ids)
        buckets = defaultdict(list)
        for idx in ids:
            buckets[group(idx)].append(idx)
        return {
            idx: key
            for key, n in zip(GROUPS, counts, strict=True)
            for idx in buckets[key][:n]
        }

    development = split(20261212, (32, 24, 32, 24, 12, 12, 12, 48, 48))
    heldout = split(20261213, (13, 36, 32, 36, 20, 20, 20, 96, 72), development)
    if len(development) != 244 or len(heldout) != 345:
        raise SystemExit("分层样本数量不符")
    if include_development:
        return development, heldout, boxes
    return heldout, boxes


def load(cache: Path, download: bool, *, development: bool = False):
    folder = "images" if development else "heldout"
    digest = DEV_MANIFEST if development else MANIFEST
    if download:
        (cache / folder).mkdir(parents=True, exist_ok=True)
    raw = read_sample(
        cache / "coco-val.json",
        "annotations/instances_val2017.json",
        21_000_000,
        download,
    )
    if hashlib.sha256(raw).hexdigest() != ANNOTATIONS:
        raise SystemExit("标注文件校验失败")
    dev, heldout, boxes = select(json.loads(raw), include_development=True)
    selected = dev if development else heldout

    def fetch(idx):
        name = f"{idx:012d}.jpg"
        return read_sample(
            cache / folder / name, f"val2017/{name}", 2_000_000, download
        )

    with ThreadPoolExecutor(max_workers=6) as pool:
        samples = dict(zip(selected, pool.map(fetch, selected), strict=True))
    manifest = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {idx:012d}.jpg\n"
        for idx, data in samples.items()
    ).encode()
    if hashlib.sha256(manifest).hexdigest() != digest:
        raise SystemExit(f"{folder} 样本清单校验失败")
    (cache / f"{folder}.sha256").write_bytes(manifest)
    frames = []
    for idx, data in samples.items():
        with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
            frame = image.convert("RGB")
            frame.thumbnail((416, 312))
            target = io.BytesIO()
            frame.save(target, "JPEG", quality=75)
            truth = {COCO[k]: v for k, v in boxes[idx].items() if k in COCO}
            frames.append((idx, selected[idx], image.size, truth, target.getvalue()))
    return frames


def evaluate(detector, frames):
    counts = {k: Counter(present=0, hit=0, inside=0, false=0) for k in COCO.values()}
    large = {k: Counter(present=0, hit=0) for k in ("phone", "book")}
    errors, timings = [], []
    for idx, group, (width, height), truth, jpeg in frames:
        for label in truth:
            counts[label]["present"] += 1
        start = time.perf_counter()
        result = detector.locate(jpeg)
        timings.append((time.perf_counter() - start) * 1000)
        if group.endswith("_large"):
            bucket = group.split("_")[0]
            large[bucket]["present"] += 1
            large[bucket]["hit"] += int(result is not None and result.label == bucket)
        if result is None:
            continue
        label = result.label
        if label not in truth:
            counts[label]["false"] += 1
            errors.append((idx, label))
            continue
        counts[label]["hit"] += 1
        x, y = (result.x + 1) * width / 2, (result.y + 1) * height / 2
        counts[label]["inside"] += int(
            any(l <= x <= l + w and t <= y <= t + h for l, t, w, h in truth[label])
        )
    return {
        "thresholds": dict(objects.MIN_SCORE_BY_LABEL),
        "counts": counts,
        "large": large,
        "unannotated": errors,
        "p50_p95_ms": np.percentile(timings, [50, 95]).round(2).tolist(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--cache", type=Path, default=CACHE)
    args = parser.parse_args()
    frames = load(args.cache, args.download)
    detector = objects.ObjectDetector()
    for *_, jpeg in frames[:4]:
        detector.locate(jpeg)
    report = {
        "images": len(frames),
        "sha256": MANIFEST,
        "model_sha256": objects.MODEL_SHA256,
        "default_threshold": objects.MIN_SCORE,
    }
    for key, override in (
        ("baseline", {}),
        ("experimental", {"book": 0.4, "phone": 0.4}),
    ):
        with patch.dict(objects.MIN_SCORE_BY_LABEL, override, clear=True):
            report[key] = evaluate(detector, frames)
    report["production"] = evaluate(detector, frames)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
