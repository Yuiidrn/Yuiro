"""对照 YOLOX Nano 与 Tiny。两批已用于开发的 COCO val2017 图片共 589 张。

使用 scripts/setup/downloads/download_object_model.py 分别安装默认模型与 --model tiny。
默认读取本地缓存；首次取图可加 --download。可加 --scenes 回放本地公开持物拼图。
每个模型预热后顺序测 JPEG 到目标中心。这里不启用相机、声卡、权限或引擎服务。
"""

import argparse
import json
import time
from pathlib import Path

import vision_coco_holdout as corpus


def scenes(detector):
    """与持物交互回放共用公开合成图，不调用人脸模型。"""
    from vision_scene_replay import frames

    result = []
    for (person, expected), jpeg in frames().items():
        found = detector.locate(jpeg)
        actual = found.label if found else None
        right = found.x > 0 if found else None
        passed = actual == expected and (expected is None or right)
        result.append(
            {
                "fixture": person,
                "expected": expected,
                "got": actual,
                "right_half": right,
                "passed": passed,
            }
        )
    return result


def compare(model, frames, *, with_scenes):
    start = time.perf_counter()
    detector = corpus.objects.ObjectDetector(model)
    loaded = time.perf_counter()
    detector.locate(frames[0][-1])
    first = time.perf_counter()
    for *_, jpeg in frames[1:4]:
        detector.locate(jpeg)

    values = corpus.evaluate(detector, frames)
    values.update(
        filename=detector.spec.filename,
        sha256=detector.spec.sha256,
        default_threshold=detector.spec.min_score,
        margin=corpus.objects.MIN_MARGIN,
        setup_ms=round((loaded - start) * 1000, 2),
        first_ms=round((first - loaded) * 1000, 2),
    )
    if with_scenes:
        values["scenes"] = scenes(detector)
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=corpus.CACHE)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--scenes", action="store_true")
    parser.add_argument("--tiny-first", action="store_true", help="复测时反转运行顺序")
    args = parser.parse_args()
    order = ["tiny", "nano"] if args.tiny_first else ["nano", "tiny"]
    frames = corpus.load(args.cache, args.download, development=True)
    frames.extend(corpus.load(args.cache, args.download))
    if len({idx for idx, *_ in frames}) != 589:
        raise SystemExit("开发样本数不符或存在重复")
    report = {
        "scope": "开发样本，单线程 CPU，同图顺序测量，不含相机采集和响应冷却",
        "images": len(frames),
        "manifests": [corpus.DEV_MANIFEST, corpus.MANIFEST],
        "order": order,
        "models": {
            model: compare(model, frames, with_scenes=args.scenes) for model in order
        },
    }
    print(json.dumps(report, indent=2, ensure_ascii=False))
    if args.scenes and any(
        not shot["passed"]
        for item in report["models"].values()
        for shot in item["scenes"]
    ):
        raise SystemExit("持物样图未全部通过，详见输出")


if __name__ == "__main__":
    main()
