"""本机单人验证。相机帧只在一次推理期间驻留，不进入长期记忆。"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import secrets
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

if TYPE_CHECKING:
    from yuiro.vision_gesture import WaveClassifier, WaveTrack

MODEL_FILES = ("face_detection_yunet_2023mar.onnx", "face_recognition_sface_2021dec_int8.onnx")
SERVICE = "yuiro-vision-face-v1"
LEASE_SECONDS = 5
THRESHOLD = 0.55
SAMPLE_COUNT = 3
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


class FaceModels:
    def __init__(self):
        import cv2

        cv2.setNumThreads(1)
        self.cv = cv2
        self.detector = cv2.FaceDetectorYN.create(
            str(model_dir() / MODEL_FILES[0]), "", (320, 240), 0.85, 0.3, 20
        )
        self.recognizer = None
        self.attention = None
        self.nose_position: float | None = None
        self.measure_nod = False

    def inspect(self, jpeg: bytes, *, match: bool, lines: dict | None = None):
        import io

        from PIL import Image

        self.attention = None
        self.nose_position = None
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
            return "multiple", None
        face = faces[0]
        if min(face[2:4]) < 45 or frame.mean() < 35 or frame.mean() > 225:
            return "quality", None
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
        if not match:
            return "visible", None
        if self.recognizer is None:
            self.recognizer = self.cv.FaceRecognizerSF.create(str(model_dir() / MODEL_FILES[1]), "")
        crop = self.recognizer.alignCrop(frame, face)
        return "visible", unit_vector(self.recognizer.feature(crop))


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
    wave_state: str = "off"
    wave_classifier: WaveClassifier | None = None
    feedback: dict | None = None
    confirmed_at: float = 0
    speech_task: asyncio.Task | None = None
    speech_intent_id: str = ""
    follow: bool = False
    nod_track: NodTrack | None = None
    frames_seen: int = 0
    verified_once: bool = False
    nod_count: int = 0
    wave_count: int = 0
    return_count: int = 0
    attention_sequence: int = 0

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
        score = min(1.0, max(-1.0, max(float(vector @ sample) for sample in self.templates)))
        if score < THRESHOLD:
            self.streak = 0
            self.present = False
            return "unknown", False, score
        self.streak += 1
        if self.streak < 2:
            return "confirming", False, score
        entered = self.armed and not self.present
        self.present = True
        self.armed = False
        return "verified", entered, score
