"""本机逐人验证。相机帧只在一次推理期间驻留，不进入长期记忆。"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import time
import weakref
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from yuiro.vision_pair import PairAttention, PairFace, separated

if TYPE_CHECKING:
    from yuiro.vision_gesture import WaveClassifier, WaveTrack
    from yuiro.vision_scene import ObjectObservation
    from yuiro.vision_speaker import MouthMeter, SpeakerAttention

MODEL_FILES = ("face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec_int8.onnx")
SERVICE = "yuiro-vision-face-v1"
LEASE_SECONDS = 5
THRESHOLD = 0.55
# 两份模板都相似时，宁可暂不回应。经验值，需用经同意的独立样本校准。
MATCH_MARGIN = 0.08
SAMPLE_COUNT = 3
PARALLEL_PAIR = (getattr(os, "process_cpu_count", os.cpu_count)() or 1) >= 4
NOD_DIP = .12
NOD_RETURN = .05


def model_dir() -> Path:
    root = Path(__file__).resolve().parents[2]
    return Path(os.environ.get("YUIRO_MODELS_DIR", root / ".env-local" / "models")) / "face"


def keychain():
    import keyring

    backend = keyring.get_keyring()
    if type(backend).__module__ not in {
        "keyring.backends.Windows", "keyring.backends.macOS", "keyring.backends.SecretService",
    }:
        raise RuntimeError("人脸模板需要可用的系统钥匙串")
    return keyring


def template_key(role: str, profile: str) -> str:
    """保留已录入本人的钥匙串键，熟人只使用固定槽位，不持有姓名。"""
    if profile == "self":
        return role
    if profile == "friend":
        return f"{role}:friend"
    raise ValueError("未知人脸槽位")


def similarity(vector, samples: list[np.ndarray] | tuple[np.ndarray, ...]) -> float:
    return max((float(vector @ sample) for sample in samples), default=-1.0)


def match_profile(vector, primary, friends) -> tuple[str, float]:
    """单人与双人共用门槛。没有通过比对时绝不按人脸的左右位置补全身份。"""
    profile = "self"
    score = similarity(vector, primary)
    alternate = similarity(vector, friends)
    if not np.isfinite(score) or not np.isfinite(alternate):
        return "unknown", -1.0
    if alternate > score:
        profile, score, alternate = "friend", alternate, score
    score = min(1.0, score)
    if score < THRESHOLD:
        return "unknown", score
    if score - alternate < MATCH_MARGIN:
        return "ambiguous", score
    return profile, score


def load_template(role: str) -> list[np.ndarray]:
    password = keychain().get_password(SERVICE, role)
    if password is None:
        return []
    vectors = []
    for value in json.loads(password):
        sample = np.frombuffer(base64.b64decode(value, validate=True), dtype=np.int8)
        if sample.size != 128:
            raise ValueError("模板格式已变化，请重新录入")
        vectors.append(unit_vector(sample))
    return vectors


def save_template(role: str, vectors: list[np.ndarray]) -> None:
    values = [base64.b64encode(np.rint(v * 127).astype(np.int8).tobytes()).decode()
              for v in vectors]
    keychain().set_password(SERVICE, role, json.dumps(values, separators=(",", ":")))


def delete_template(role: str) -> None:
    vault = keychain()
    if vault.get_password(SERVICE, role) is not None:
        vault.delete_password(SERVICE, role)


def unit_vector(value) -> np.ndarray:
    vec = np.asarray(value, dtype=np.float32).reshape(-1)
    norm = np.linalg.norm(vec)
    if not np.isfinite(norm) or norm == 0:
        raise ValueError("特征不可用")
    return vec / norm


class _FaceEncoder:
    """每条推理路径独占一个 OpenCV 网络。只在实际提取特征时加载权重。"""

    def __init__(self, cv):
        self.cv = cv
        self.recognizer = None

    def __call__(self, frame, face):
        if self.recognizer is None:
            self.recognizer = self.cv.FaceRecognizerSF.create(str(model_dir() / MODEL_FILES[1]), "")
        crop = self.recognizer.alignCrop(frame, face)
        return unit_vector(self.recognizer.feature(crop))


class FaceModels:
    def __init__(self):
        import cv2

        cv2.setNumThreads(1)
        self.cv = cv2
        self.detector = cv2.FaceDetectorYN.create(
            str(model_dir() / MODEL_FILES[0]), "", (320, 240), 0.85, 0.3, 20
        )
        self._feature = _FaceEncoder(cv2)
        self._parallel = PARALLEL_PAIR
        self._worker: ThreadPoolExecutor | None = None
        self._verified_points: np.ndarray | None = None
        self.attention = None
        self.nose_position: float | None = None
        self.measure_nod = False
        self.measure_scene = False
        self.measure_pair_scene = False
        self.scene_histogram: tuple[float, ...] | None = None

    def _pair_features(self, frame, faces):
        if not self._parallel:
            return (self._feature(frame, face) for face in faces)
        if self._worker is None:
            self._other = _FaceEncoder(self.cv)
            self._worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="vision-pair")
            # 租约释放且在途帧结束后退出，不在事件循环中等待原生调用。
            weakref.finalize(self, self._worker.shutdown, wait=False)
        # 外层 face_job 串行接收帧。主路失败也要收齐另一条路径，避免取消后留下在途帧。
        pending = self._worker.submit(self._other, frame, faces[1])
        try:
            first = self._feature(frame, faces[0])
        except BaseException:
            pending.exception()  # 保留主路异常，包括取消。
            raise
        return first, pending.result()

    def _measure_scene(self, frame):
        # 复用解码像素。只取不含位置的 16 档亮度分布，用于安排下一次采样。
        gray = self.cv.cvtColor(frame, self.cv.COLOR_BGR2GRAY)
        hist = self.cv.calcHist([gray], [0], None, [16], [0, 256])
        self.scene_histogram = tuple((hist.ravel() / gray.size).tolist())

    def _pair(self, frame, faces, templates):
        if (not np.isfinite(faces).all() or np.min(faces[:, 2:4]) < 45
                or not 35 <= frame.mean() <= 225):
            return None
        h, w = frame.shape[:2]
        points = tuple(PairFace(tuple(float(v) / scale for v, scale in
                                     zip(face[:4], (w, h, w, h), strict=True)), float(face[-1]))
                       for face in faces)
        if not separated(points):
            return None
        matched = {}
        for vector, point in zip(self._pair_features(frame, faces), points, strict=True):
            profile, _ = match_profile(vector, *templates)
            if profile not in {"self", "friend"} or profile in matched:
                return None
            matched[profile] = point
        return matched["self"], matched["friend"]

    def inspect(self, jpeg: bytes, *, match: bool, lines: dict | None = None,
                pair_templates=None, mouth=None):
        import io

        from PIL import Image

        self.attention = None
        self.nose_position = None
        self.scene_histogram = None
        with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as image:
            if image.width * image.height > 640 * 480:
                raise ValueError("相机帧尺寸超出限制")
            image.thumbnail((320, 240))
            rgb = np.asarray(image.convert("RGB"))
        frame = self.cv.cvtColor(rgb, self.cv.COLOR_RGB2BGR)
        self.detector.setInputSize((frame.shape[1], frame.shape[0]))
        _, faces = self.detector.detect(frame)
        if faces is None:
            return "absent", None
        if len(faces) != 1:
            self._verified_points = None
            if len(faces) == 2 and pair_templates and match:
                pair = self._pair(frame, faces, pair_templates)
                if pair:
                    if mouth is not None:
                        return "pair_motion", (pair, mouth.measure(rgb, pair))
                    if self.measure_scene and self.measure_pair_scene:
                        # 同框物品只看两人之间。只用这个区域判断画面变化，
                        # 避免背景稀释小物品的变化，也避免因一侧人脸活动而抢帧。
                        h, w = frame.shape[:2]
                        x1, x2 = sorted(round(f.center[0] * w) for f in pair)
                        y = round((max(f.center[1] for f in pair) + .10) * h)
                        if h - y >= 16 and x2 - x1 >= 16:
                            self._measure_scene(frame[y:, x1:x2])
                    return "pair", pair
            return "multiple", None
        face = faces[0]
        if min(face[2:4]) < 45 or not 35 <= frame.mean() <= 225:
            return "quality", None
        if self.measure_scene:
            self._measure_scene(frame)
        if lines is not None:
            height, width = frame.shape[:2]
            lines["box"] = [round(float(value) / scale, 4) for value, scale
                            in zip(face[:4], (width, height, width, height))]
            lines["face"] = [[round(float(x) / width, 4), round(float(y) / height, 4)]
                             for x, y in face[4:14].reshape(5, 2)]
        if self.measure_nod:
            self.nose_position = nose_position(face)
            if lines is not None and self.nose_position is not None:
                lines["nose_ratio"] = round(self.nose_position, 4)
        # 仅提供画面中的单人位置；不把位置或五点检测当成情绪/精确眼动识别。
        self.attention = {
            "x": float(np.clip((face[0] + face[2] / 2) / frame.shape[1] * 2 - 1, -1, 1)),
            "y": float(np.clip((face[1] + face[3] / 2) / frame.shape[0] * 2 - 1, -1, 1)),
            "confidence": float(np.clip(face[-1], 0, 1)),
        }
        # 单模板短时跟踪只在五点仍接近上次比对的位置时复用。位置变化只能使缓存失效，
        # 不能据此确认身份。两人快速交接可能没有空镜头，不能只依赖“离开过”。
        points = face[4:14].reshape(5, 2)
        if not match and self._verified_points is not None:
            delta = points - self._verified_points
            match = np.max(np.sum(delta * delta, axis=1)) > (.06 * min(face[2:4])) ** 2
        if not match:
            return "visible", None
        vector = self._feature(frame, face)
        self._verified_points = points.copy()
        return "visible", vector


def nose_position(face) -> float | None:
    """鼻尖在眼中点到嘴中点轴上的投影，抵消整体平移、缩放和侧倾。"""
    eyes = (face[4:6] + face[6:8]) / 2
    eye_line = face[6:8] - face[4:6]
    axis = (face[10:12] + face[12:14]) / 2 - eyes
    offset = face[8:10] - eyes
    length = float(axis @ axis)
    eye_width = float(eye_line @ eye_line)
    if length < 64 or eye_width < 100 or abs(float(offset @ eye_line)) > .32 * eye_width:
        return None
    position = float(offset @ axis) / length
    return position if 0 < position < 1.25 else None


@dataclass
class NodTrack:
    baseline: float | None = None
    settled: int = 0
    lowering_at: float | None = None
    dipped_at: float | None = None
    previous_at: float = 0
    cooldown_until: float = 0

    def guide(self, position: float | None, now: float):
        """返回本帧下探幅度（1 表示达到门槛）和当前要越过的鼻尖投影位置。"""
        if (position is None or self.baseline is None or now - self.previous_at > .65
                or self.settled < 3 or now < self.cooldown_until):
            return None
        lowered = self.dipped_at is not None
        if lowered and now - self.dipped_at > 1.3:
            return None
        if self.lowering_at is not None and now - self.lowering_at > .65:
            return None
        return (round((position - self.baseline) / NOD_DIP, 3),
                round(self.baseline + (NOD_RETURN if lowered else NOD_DIP), 4))

    def observe(self, position: float | None, now: float) -> str:
        interval = now - self.previous_at
        if position is None or interval > .65:
            self.baseline = self.dipped_at = self.lowering_at = None
            self.settled = 0
        self.previous_at = now
        if position is None:
            return "waiting"
        if self.baseline is None:
            self.baseline = position
        delta = position - self.baseline
        if self.dipped_at is not None:
            elapsed = now - self.dipped_at
            if elapsed > 1.3:
                self.baseline = position
                self.dipped_at = None
                self.settled = 0
            elif delta < NOD_RETURN:
                self.dipped_at = None
                if elapsed >= .12:
                    self.cooldown_until = now + 2
                    return "confirmed"
            else:
                return "lowered"
        elif self.settled >= 3 and now >= self.cooldown_until:
            # 刚开始低头时短暂固定基线，让连续小步的位移也能累计到下探线。
            if self.lowering_at is not None and now - self.lowering_at > .65:
                self.lowering_at = None
                self.baseline = position
                self.settled = 0
                return "settling"
            if delta >= NOD_DIP:
                self.lowering_at = None
                self.dipped_at = now
                return "lowered"
            if delta >= .04:
                if self.lowering_at is None:
                    self.lowering_at = now
                return "lowering"
            self.lowering_at = None
        # 保持 8 FPS 时原本的平滑速度，帧率变化时按实际经过的时间更新。
        weight = 1 - .78 ** (max(0, interval) / .125)
        self.baseline += weight * (position - self.baseline)
        self.settled = self.settled + 1 if abs(delta) < .07 else 0
        return "ready" if self.settled >= 3 else "settling"


@dataclass
class FaceLease:
    owner: tuple
    mode: str
    greet: bool = False
    caption: bool = True
    voice: bool = False
    return_after_s: int = 30
    templates: list[np.ndarray] = field(default_factory=list)
    token: str = field(default_factory=lambda: secrets.token_urlsafe(24))
    observation_id: str = field(default_factory=lambda: secrets.token_hex(16))
    # 注视的帧序覆盖整个相机会话，回应的 observation_id 随在场人的中断更新。
    attention_id: str = field(default_factory=lambda: secrets.token_hex(16))
    expires: float = field(default_factory=lambda: time.monotonic() + LEASE_SECONDS)
    models: FaceModels | None = None
    samples: list[np.ndarray] = field(default_factory=list)
    last_sample: float = 0.0
    absent_since: float | None = None
    observed_absence_s: float = 0.0
    armed: bool = False
    present: bool = False
    streak: int = 0
    last_frame: float = 0.0
    last_match: float = 0.0
    timer: asyncio.TimerHandle | None = None
    wave_track: WaveTrack | None = None
    wave_requested: bool = False
    wave_state: str = "off"
    wave_classifier: WaveClassifier | None = None
    feedback: dict | None = None
    confirmed_at: float = 0
    speech_task: asyncio.Task | None = None
    speech_intent_id: str = ""
    follow: bool = False
    nod_track: NodTrack | None = None
    frames_seen: int = 0
    processing_frame: bool = False
    verified_once: bool = False
    nod_count: int = 0
    wave_count: int = 0
    return_count: int = 0
    attention_sequence: int = 0
    enroll_profile: str = "self"
    friend_templates: list[np.ndarray] = field(default_factory=list)
    candidate: str = "self"
    objects: ObjectObservation | None = None
    pair: PairAttention | None = None
    mouth: MouthMeter | None = None
    speaker: SpeakerAttention | None = None

    @property
    def profile(self) -> str:
        return self.candidate if self.present else ""

    def observe(self, detection: str, vector, now: float) -> tuple[str, bool, float | None]:
        if self.last_frame and now - self.last_frame > 1.4:
            self.present = False
            self.armed = False
            self.streak = 0
            self.absent_since = None
            self.observed_absence_s = 0
        self.last_frame = now
        if detection == "absent":
            self.present = False
            self.streak = 0
            if self.absent_since is None:
                self.absent_since = now
            self.observed_absence_s = now - self.absent_since
            if self.observed_absence_s >= 2.0:
                self.present = False
                self.armed = True
            return "absent", False, None
        if self.absent_since is not None and detection == "visible":
            self.observed_absence_s = now - self.absent_since
            if self.observed_absence_s >= 2.0:
                self.present = False
                self.armed = True
        self.absent_since = None
        if vector is None:
            if detection == "visible" and self.present:
                return "tracking", False, None
            self.present = False
            self.streak = 0
            return detection, False, None
        profile, score = match_profile(vector, self.templates, self.friend_templates)
        if profile in {"unknown", "ambiguous"}:
            self.streak = 0
            self.present = False
            return profile, False, score
        if profile != self.candidate:
            self.present = False
            self.streak = 0
            self.candidate = profile
        self.streak += 1
        if self.streak < 2:
            return "confirming", False, score
        entered = self.armed and not self.present
        self.present = True
        self.armed = False
        return "verified", entered, score
