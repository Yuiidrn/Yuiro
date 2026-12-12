"""CCDb-HG 公开示例的点头预览回放。原图只从本地 .env-local/vision-fixtures 读取。"""
import argparse
import hashlib
import io
import json
import math
import sys
import time
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from PIL import Image, ImageSequence

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro.vision_face import FaceModels, NOD_DIP, NodTrack

# 作者 GIF 是多镜头剪辑。每次转场都重建基线，从各镜头自己的起点按指定帧率采样。
CUTS = {
    "nods": [33, 72, 89, 112, 152, 172, 195, 215],
    "shakes": [18, 33, 75, 88, 108, 143, 176],
    "tilt": [17, 28, 52, 66, 79, 94, 104, 115, 128, 139],
    "turn": [18, 44, 73, 95, 112, 133, 150],
    "up_down": [31, 41, 65],
}


def replay(folder: Path, compare_pose: bool, fps: int):
    face = FaceModels()
    face.measure_nod = True
    results = {}
    pose_cost = []
    hashes = {}
    with ExitStack() as stack:
        if compare_pose:
            import mediapipe as mp
            vision = mp.tasks.vision
            model = folder / "face_landmarker.task"
            hashes[model.name] = hashlib.sha256(model.read_bytes()).hexdigest()
            pose = stack.enter_context(vision.FaceLandmarker.create_from_options(
                vision.FaceLandmarkerOptions(base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
                                             output_facial_transformation_matrixes=True)))
        for kind, cuts in CUTS.items():
            path = folder / f"CCDb_{kind}.gif"
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
            samples = usable = ms = 0
            comparable = 0
            peak = 0
            cases = ["five12", "five6"] + (["pitch4", "pitch8"] if compare_pose else [])
            hits = {key: [] for key in cases}
            with Image.open(path) as source:
                for index, frame in enumerate(ImageSequence.Iterator(source)):
                    if index == 0 or index in cuts:
                        target = ms
                        tracks = {key: NodTrack() for key in cases}
                    duration = frame.info["duration"]
                    if ms >= target:
                        target += 1000/fps
                        samples += 1
                        rgb = frame.convert("RGB")
                        rgb.thumbnail((320, 240))
                        jpeg = io.BytesIO()
                        rgb.save(jpeg, "JPEG", quality=75)
                        face.inspect(jpeg.getvalue(), match=False)
                        ratio = face.nose_position
                        usable += int(ratio is not None)
                        values = {"five12": ratio, "five6": None if ratio is None else ratio * 2}
                        if compare_pose:
                            pitch = None
                            if ratio is not None:
                                start = time.perf_counter()
                                jpeg.seek(0)
                                with Image.open(jpeg) as image:
                                    pixels = np.asarray(image.convert("RGB"))
                                result = pose.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels))
                                pose_cost.append((time.perf_counter()-start)*1000)
                                if result.facial_transformation_matrixes:
                                    x, y, z = result.facial_transformation_matrixes[0][:3, 2]
                                    pitch = math.degrees(math.atan2(-y, math.hypot(x,z)))
                            for degrees in (4, 8):
                                values[f"pitch{degrees}"] = None if pitch is None else pitch*NOD_DIP/degrees
                        for key, value in values.items():
                            if key == "five12" and (guide := tracks[key].guide(value, ms/1000+1)):
                                comparable += 1
                                peak = max(peak, guide[0])
                            if tracks[key].observe(value, ms/1000+1) == "confirmed":
                                hits[key].append(index)
                    ms += duration
            results[kind] = {"segments":len(cuts)+1, "sampled":samples, "usable":usable,
                             "comparable":comparable, "maxDipPercent":round(peak*100), "hitsAtFrames":hits}
    return {"fps":fps, "clips":results, "sha256":hashes,
            "extraPoseP95Ms":round(float(np.percentile(pose_cost,95)),2) if pose_cost else None}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--pose", action="store_true", help="对照本地 Face Landmarker 姿态矩阵")
    parser.add_argument("--fps", choices=(8,25), type=int, default=8, help="产品采样档或示例原始帧率")
    parser.add_argument("--fixtures", type=Path, default=ROOT/".env-local/vision-fixtures")
    args = parser.parse_args()
    print(json.dumps(replay(args.fixtures, args.pose, args.fps), indent=2))
