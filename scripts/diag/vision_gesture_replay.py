"""用 MediaPipe 官方手部样图离线对比 IMAGE / VIDEO。输入文件放入 .env-local/vision-fixtures。"""
import argparse
import hashlib
import io
import json
import math
import statistics
import sys
import time
from pathlib import Path

import mediapipe as mp
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "engine"))
from yuiro.vision_face import FaceModels, model_dir
from yuiro.vision_gesture import MODEL_NAME, WaveClassifier, WaveTrack, palm_position


def frames(continuity=False):
    directory = ROOT / ".env-local/vision-fixtures"
    files = [directory / name for name in ("right_hands.jpg", "fist.jpg")]
    hashes = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    with Image.open(files[0]) as hands, Image.open(files[1]) as closed:
        opened = hands.crop((0, 0, hands.width // 2, hands.height))
        sequence = [-42, -21, 0, 21, 42, 21, 0, -21, -42, -21, 0, 21, 42]
        cases = {}
        for name, source, offsets in (
            ("wave", opened, sequence), ("still", opened, [0]*len(sequence)),
            ("movingFist", closed, sequence), ("twoHands", hands, sequence),
        ):
            source = source.convert("RGB")
            source.thumbnail((310, 232))
            cases[name] = []
            for dx in offsets:
                canvas = Image.new("RGB", (416, 312), (190, 190, 190))
                canvas.paste(source, ((canvas.width-source.width)//2+dx, (canvas.height-source.height)//2))
                cases[name].append(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(canvas)))
    if continuity:
        wave = cases["wave"]
        left = [mp.Image(image_format=mp.ImageFormat.SRGB,
                         data=np.ascontiguousarray(np.flip(im.numpy_view(), axis=1))) for im in wave]
        blank = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((312,416,3), dtype=np.uint8))
        cases.update({
            "shortOcclusion": wave[:9] + [blank]*2 + wave[9:],
            "switchHands": wave[:9] + left[9:],
            "releaseAndRepeat": wave + [blank]*8 + wave,
            "doubleHandInterruption": wave[:9] + cases["twoHands"][6:8] + wave[9:],
            "newWaveAfterOcclusion": wave[:9] + [blank]*3 + wave,
        })
    return cases, hashes


def compose_camera_samples(cases):
    """将同一张样片人脸和手部动作组合为与调试台一致的 JPEG 尺寸与编码。"""
    from vision_render_budget import fixture

    with Image.open(io.BytesIO(fixture())) as img:
        portrait = img.crop((81, 42, 207, 198)).resize((120, 150))

    def encode(hand=None, face=True):
        canvas = Image.new("RGB", (416, 312), (190, 190, 190))
        if hand is not None:
            canvas.paste(Image.fromarray(hand.numpy_view()).resize((348, 261)), (68, 48))
        if face:
            canvas.paste(portrait, (0, 0))
        buffer = io.BytesIO()
        canvas.save(buffer, "JPEG", quality=80)
        return buffer.getvalue()

    return {key: [encode(frame) for frame in images] for key, images in cases.items()}, encode(), encode(face=False)


def run(mode, cases):
    vision = mp.tasks.vision
    options = vision.GestureRecognizerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_dir()/MODEL_NAME)),
        running_mode=vision.RunningMode[mode], num_hands=2,
    )
    blank = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.zeros((312,416,3), dtype=np.uint8))
    times = []
    results = {}
    timestamp = 1000
    cpu = 0.
    with vision.GestureRecognizer.create_from_options(options) as model:
        def infer(image):
            return model.recognize(image) if mode == "IMAGE" else model.recognize_for_video(image, timestamp)
        for name, images in cases.items():
            for _ in range(3):
                timestamp += 125
                infer(blank)
            track = WaveTrack()
            detections = palms = 0
            for image in images:
                timestamp += 125
                start = time.perf_counter()
                cpu_start = time.process_time()
                position = palm_position(infer(image))
                detections += track.observe(position, timestamp / 1000)
                cpu += time.process_time() - cpu_start
                times.append((time.perf_counter()-start)*1000)
                palms += position is not None
            results[name] = {"confirmed": detections, "palmFrames": palms}
    return {"mode": mode, "cases": results, "frames": len(times),
            "medianMs": round(statistics.median(times), 2),
            "p95Ms": round(sorted(times)[math.ceil(.95*len(times))-1], 2),
            "cpuMsPerFrame": round(cpu*1000/len(times), 2)}


def check_preview(cases):
    from vision_render_budget import fixture

    guides = {}
    face = FaceModels()
    status, _ = face.inspect(fixture(), match=False, lines=guides)
    assert status == "visible" and len(guides["face"]) == 5
    hand = WaveClassifier()
    try:
        encoded = io.BytesIO()
        Image.fromarray(cases["wave"][0].numpy_view()).save(encoded, "JPEG")
        assert hand.palm(encoded.getvalue(), lines=guides) and len(guides["hand"]) == 21
    finally:
        hand.close()
    return {key:len(value) for key,value in guides.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--continuity", action="store_true", help="附加遮挡、换手及重新挥手片段")
    parser.add_argument("--portrait", action="store_true", help="在同一画面中同时放置人脸与手掌")
    args = parser.parse_args()
    cases, hashes = frames(args.continuity)
    preview_points = check_preview(cases)
    if args.portrait:
        images, _, _ = compose_camera_samples(cases)
        cases = {key: [mp.Image(image_format=mp.ImageFormat.SRGB, data=np.array(Image.open(io.BytesIO(frame))))
                       for frame in sequence] for key, sequence in images.items()}
    print(json.dumps({"fixtureSha256": hashes, "portrait":args.portrait, "previewPoints": preview_points,
                      "runs": [run(mode, cases) for mode in ("IMAGE","VIDEO","VIDEO","IMAGE")]},
                     indent=2))
