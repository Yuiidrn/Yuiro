"""可选本地手势识别。只保留短时掌心轨迹，不记录图像或关键点。"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import weakref
import zipfile
from dataclasses import dataclass

from yuiro.vision_face import model_dir
from yuiro.vision_lift import HandReading, hand_sample

MODEL_NAME = "gesture_recognizer.task"
MODEL_SIZE = 8_373_440
MODEL_SHA256 = "97952348cf6a6a4915c2ea1496b4b37ebabc50cbbf80571435643c455f2b0482"


def _landmark_model() -> bytes:
    """用安装器固定版本中的手部定位模型。先校验整包，再在内存读取固定成员。"""
    with (model_dir() / MODEL_NAME).open("rb") as stream:
        data = stream.read(MODEL_SIZE + 1)
    if len(data) != MODEL_SIZE or hashlib.sha256(data).hexdigest() != MODEL_SHA256:
        raise ValueError("手势模型校验失败，请重新下载")
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        return package.read("hand_landmarker.task")


def wave_ready() -> bool:
    return (model_dir() / MODEL_NAME).is_file() and importlib.util.find_spec("mediapipe") is not None


@dataclass
class WaveTrack:
    last_at: float = 0
    start_at: float = 0
    anchor: float = 0
    direction: int = 0
    sweeps: int = 0
    latched: bool = False
    hand: str = ""
    anchor_face: float = 0

    def bounds(self, width: float, face_x: float) -> tuple[float, float]:
        """手在画面中、相对脸部都越过最小摆幅时，才接纳该方向。"""
        step = max(0.022, width * 0.35)
        shifted = self.anchor + (face_x - self.anchor_face)
        return min(self.anchor, shifted) - step, max(self.anchor, shifted) + step

    def observe(self, palm: tuple[float, float, str] | None, now: float,
                *, face_x: float = 0) -> bool:
        if palm is None:
            # 未完成的摆动必须来自连续的同一只张开手掌。已确认的动作等手放下再解锁。
            if not self.latched or now - self.last_at > 0.6:
                self.hand = ""
                self.sweeps = 0
                self.latched = False
            return False
        x, width, hand = palm
        if hand != self.hand or now - self.last_at > 0.9:
            self.latched = False
            self.start_at, self.anchor, self.direction, self.sweeps = now, x, 0, 0
            self.anchor_face = face_x
        self.hand, self.last_at = hand, now
        if self.latched:
            return False
        if now - self.start_at > 2.5:
            self.start_at, self.anchor, self.direction, self.sweeps = now, x, 0, 0
            self.anchor_face = face_x
        left, right = self.bounds(width, face_x)
        if left < x < right:
            return False
        direction = 1 if x >= right else -1
        self.anchor, self.anchor_face = x, face_x
        if direction == self.direction:
            return False
        self.direction = direction
        if self.sweeps == 0:
            self.start_at = now
        self.sweeps += 1
        if self.sweeps < 3:
            return False
        self.latched = True
        return True


class WaveClassifier:
    def __init__(self, *, landmarks_only: bool = False):
        import mediapipe as mp

        vision = mp.tasks.vision
        self._mp = mp
        self._landmarks_only = landmarks_only
        if landmarks_only:
            self._recognizer = vision.HandLandmarker.create_from_options(
                vision.HandLandmarkerOptions(
                    base_options=mp.tasks.BaseOptions(model_asset_buffer=_landmark_model()),
                    num_hands=2,
                )
            )
        else:
            self._recognizer = vision.GestureRecognizer.create_from_options(
                vision.GestureRecognizerOptions(
                    base_options=mp.tasks.BaseOptions(model_asset_path=str(model_dir() / MODEL_NAME)),
                    num_hands=2,
                )
            )
        self.close = weakref.finalize(self, self._recognizer.close)
        self.close.atexit = False

    def _recognize(self, jpeg: bytes, *, mirror: bool = False):
        import numpy as np
        from PIL import Image

        with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as frame:
            if frame.width * frame.height > 640 * 480:
                return None
            frame.thumbnail((416, 312))
            rgb = np.asarray(frame.convert("RGB"))
        if mirror:
            rgb = np.ascontiguousarray(rgb[:, ::-1])
        image = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        if self._landmarks_only:
            return self._recognizer.detect(image)
        return self._recognizer.recognize(image)

    def palm(self, jpeg: bytes, *, lines: dict | None = None) -> tuple[float, float, str] | None:
        result = self._recognize(jpeg)
        if result is None:
            return None
        if lines is not None and len(result.hand_landmarks) == 1:
            lines["hand"] = [[round(p.x, 4), round(p.y, 4)] for p in result.hand_landmarks[0]]
        return None if self._landmarks_only else palm_position(result)

    def grip(
        self, jpeg: bytes, *, lines: dict | None = None, mirror: bool = False,
    ) -> tuple[tuple[float, float, str] | None, HandReading]:
        """跟随时共用原图手势。镜像复核只还原握持几何，不可用于挥手或辅助线。"""
        result = self._recognize(jpeg, mirror=mirror)
        if result is None or len(result.hand_landmarks) != 1:
            return None, HandReading(None, result is not None and not result.hand_landmarks)
        points = [[round(1-p.x if mirror else p.x, 4), round(p.y, 4)]
                  for p in result.hand_landmarks[0]]
        if lines is not None and not mirror:
            lines["hand"] = points
        palm = None if mirror or self._landmarks_only else palm_position(result)
        return palm, HandReading(hand_sample(points))


def palm_position(result) -> tuple[float, float, str] | None:
    if len(result.hand_landmarks) != 1 or not result.handedness or not result.handedness[0]:
        return None
    points = result.hand_landmarks[0]
    gesture = result.gestures[0][0] if result.gestures and result.gestures[0] else None
    palm_label = gesture and gesture.category_name == "Open_Palm" and gesture.score >= 0.55
    if not palm_label and not open_fingers(points):
        return None
    palm = [points[i].x for i in (0, 5, 9, 13, 17)]
    fingers = sum(points[i].x for i in (8, 12, 16, 20)) / 4
    center = sum(palm) / len(palm)
    return 0.65 * center + 0.35 * fingers, max(palm) - min(palm), result.handedness[0][0].category_name


def open_fingers(points) -> bool:
    """倾斜时分类标签会掉，用四指伸展几何作为保守补充。"""
    if len(points) != 21:
        return False

    def distance(a, b):
        return ((points[a].x - points[b].x) ** 2 + (points[a].y - points[b].y) ** 2) ** 0.5

    return all(
        distance(tip, 0) > 1.18 * distance(tip - 2, 0)
        and distance(tip, tip - 3) > 1.35 * distance(tip - 2, tip - 3)
        for tip in (8, 12, 16, 20)
    )
