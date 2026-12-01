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

    def inspect(self, jpeg: bytes, *, match: bool):
        import io

        from PIL import Image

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
        if not match:
            return "visible", None
        if self.recognizer is None:
            self.recognizer = self.cv.FaceRecognizerSF.create(str(model_dir() / MODEL_FILES[1]), "")
        crop = self.recognizer.alignCrop(frame, face)
        return "visible", unit_vector(self.recognizer.feature(crop))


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
    wave_classifier: WaveClassifier | None = None
    feedback: dict | None = None
    confirmed_at: float = 0
    speech_task: asyncio.Task | None = None
    speech_intent_id: str = ""

    def observe(self, detection: str, vector, now: float) -> tuple[str, bool, float | None]:
        if self.last_frame and now - self.last_frame > 1.4:
            self.streak = 0
            self.absent_since = None
            self.observed_absence_s = 0
        self.last_frame = now
        if detection == "absent":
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
