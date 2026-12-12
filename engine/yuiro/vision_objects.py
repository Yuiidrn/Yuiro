"""镜头实物观察。单帧只定位一个白名单目标，连续确认状态随观察租约释放。"""
from __future__ import annotations

import hashlib
import importlib.util
import io
import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from yuiro.vision_face import model_dir

# 两个固定版本均使用 YOLOX 416，COCO 连续索引。旧安装和无参调用保留 Nano。
MODEL_NAME = "yolox_nano.onnx"
MODEL_SIZE = 3_659_407
MODEL_SHA256 = "c789161ed43c8269fcd4e67c67eeeb4e80c622da2eb296a20bc6007bd18a0b7d"
LABELS = {15: "cat", 16: "dog", 41: "cup", 67: "phone", 73: "book"}
MIN_SCORE = 0.6
# 两个模型的书本分数都偏低，手机等其他物品按各自模型的门槛控制误触。
MIN_SCORE_BY_LABEL = {"book": 0.40}
MIN_MARGIN = 0.08
MAX_GAP_S = 1.2
RELEASE_S = 1.5
COOLDOWN_S = 12.0


@dataclass(frozen=True, slots=True)
class ObjectModel:
    filename: str
    size: int
    sha256: str
    min_score: float


# 下载器与推理共用白名单。选择模型只接受键，外部输入不能控制文件名和地址。
MODELS = {
    "nano": ObjectModel(MODEL_NAME, MODEL_SIZE, MODEL_SHA256, MIN_SCORE),
    "tiny": ObjectModel(
        "yolox_tiny.onnx",
        20_219_662,
        "427cc366d34e27ff7a03e2899b5e3671425c262ea2291f88bb942bc1cc70b0f7",
        0.70,
    ),
}


def objects_ready(model: str = "nano") -> bool:
    """状态面板只检查安装条件。完整性验证放在实际加载的工作线程内。"""
    spec = MODELS.get(model)
    if spec is None:
        return False
    try:
        path = model_dir() / spec.filename
        return (
            path.is_file()
            and path.stat().st_size == spec.size
            and importlib.util.find_spec("onnxruntime") is not None
        )
    except OSError:
        return False


def valid_weights(data: bytes, model: str = "nano") -> bool:
    spec = MODELS.get(model)
    return (
        spec is not None
        and len(data) == spec.size
        and hashlib.sha256(data).hexdigest() == spec.sha256
    )


@dataclass(frozen=True, slots=True)
class ObjectDetection:
    """原画面中最可信目标的中心，与人脸注视坐标一致。左上 (-1,-1)，右下 (1,1)。"""

    label: str
    x: float
    y: float
    confidence: float
    # 宽高占原画面比例。仅本机手和物品的位置比较使用，不传给桌宠。
    width: float = 0
    height: float = 0


def _decode(jpeg: bytes) -> Image.Image:
    if len(jpeg) > 100_000:
        raise ValueError("相机帧超过 100 KB")
    with Image.open(io.BytesIO(jpeg), formats=["JPEG"]) as frame:
        if frame.width * frame.height > 640 * 480 or max(frame.size) > 640:
            raise ValueError("相机帧尺寸超出限制")
        return frame.convert("RGB")


def _tensor(frame: Image.Image) -> tuple[np.ndarray, tuple[int, int]]:
    # 对齐 YOLOX ONNX 输入：左上对齐、等比缩放、BGR 0–255、114 填充。
    ratio = 416 / max(frame.size)
    size = tuple(max(1, int(length * ratio)) for length in frame.size)
    image = frame.resize(size, Image.Resampling.BILINEAR)
    blob = np.full((1, 3, 416, 416), 114, dtype=np.float32)
    blob[0, :, :image.height, :image.width] = np.asarray(image)[:, :, ::-1].transpose(2, 0, 1)
    return blob, image.size


def _prepare(jpeg: bytes) -> tuple[np.ndarray, tuple[int, int]]:
    return _tensor(_decode(jpeg))


def _input(jpeg: bytes) -> np.ndarray:
    return _prepare(jpeg)[0]


def _candidate_floor(min_score: float = MIN_SCORE) -> float:
    return min((min_score, *MIN_SCORE_BY_LABEL.values())) - MIN_MARGIN


def _winner(rows: np.ndarray, min_score: float = MIN_SCORE) -> tuple[str, int, float] | None:
    """同时记录类别与胜出行。不能按类别回查最大值，那个框可能因歧义已被剔除。"""
    scores = np.zeros(80, dtype=np.float32)
    positions = {}
    # 先在全部 80 类内比较，避免把背景或人的次选标签当成实物。
    confidence = rows.max(axis=1)
    for position in np.flatnonzero((confidence >= _candidate_floor(min_score)) & (confidence <= 1)):
        row = rows[position]
        index = int(row.argmax())
        if (index in LABELS and row[index] > scores[index]
                and row[index] - np.partition(row, -2)[-2] >= MIN_MARGIN):
            scores[index] = row[index]
            positions[index] = int(position)
    best = int(scores.argmax())
    label = LABELS.get(best)
    if (label and scores[best] >= MIN_SCORE_BY_LABEL.get(label, min_score)
            and scores[best] - np.partition(scores, -2)[-2] >= MIN_MARGIN):
        return label, positions[best], float(scores[best])
    return None


def _label(heads: list[np.ndarray]) -> str | None:
    if not heads:
        return None
    rows = heads[0][0] if len(heads) == 1 else np.concatenate(heads, axis=1)[0]
    winner = _winner(rows)
    return winner[0] if winner else None


def _locate(
    rows: np.ndarray, size: tuple[int, int], min_score: float = MIN_SCORE
) -> ObjectDetection | None:
    # 类别概率不超过 1。用物体存在概率提前过滤，同时保留门槛以下可能影响分差的次选。
    presence = rows[:, 4]
    indices = np.flatnonzero((presence >= _candidate_floor(min_score)) & (presence <= 1))
    if not indices.size:
        return None
    candidates = rows[indices]
    winner = _winner(candidates[:, 4:5] * candidates[:, 5:], min_score)
    if not winner:
        return None
    label, position, score = winner
    index = int(indices[position])
    # 仅还原胜出行的中心和尺寸，无需解码整张网格。
    for stride in (8, 16, 32):
        side = 416 // stride
        if index < side * side:
            row, col = divmod(index, side)
            x = (col + float(candidates[position, 0])) * stride / size[0]
            y = (row + float(candidates[position, 1])) * stride / size[1]
            if 0 <= x <= 1 and 0 <= y <= 1:
                w, h = map(float, candidates[position, 2:4])
                if -10 < w < 10 and -10 < h < 10:
                    return ObjectDetection(label, x * 2 - 1, y * 2 - 1, score,
                                           math.exp(w) * stride / size[0],
                                           math.exp(h) * stride / size[1])
                return ObjectDetection(label, x * 2 - 1, y * 2 - 1, score)
            return None  # 填充区或非有限坐标不能引导视线。
        index -= side * side
    return None


class ObjectDetector:
    spec = MODELS["nano"]

    def __init__(self, model: str = "nano"):
        if model not in MODELS:
            raise ValueError("未知的实物模型")
        self.spec = MODELS[model]
        import onnxruntime as ort

        with (model_dir() / self.spec.filename).open("rb") as stream:
            data = stream.read(self.spec.size + 1)
        if not valid_weights(data, model):
            raise ValueError("实物模型校验失败，请重新下载")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 1
        options.inter_op_num_threads = 1
        options.log_severity_level = 3
        self._session = ort.InferenceSession(data, options, providers=["CPUExecutionProvider"])
        model_input = self._session.get_inputs()[0]
        if model_input.shape != [1, 3, 416, 416]:
            raise ValueError("实物模型输入不匹配")
        self._input_name = model_input.name
        if self._session.get_outputs()[0].shape != [1, 3549, 85]:
            raise ValueError("实物模型输出不匹配")

    def _infer(self, frame: Image.Image) -> tuple[np.ndarray, tuple[int, int]]:
        tensor, size = _tensor(frame)
        return self._session.run(None, {self._input_name: tensor})[0][0], size

    def locate(self, jpeg: bytes) -> ObjectDetection | None:
        return _locate(*self._infer(_decode(jpeg)), self.spec.min_score)

    def scan_phone(
        self, jpeg: bytes, hint: ObjectDetection | None,
    ) -> tuple[ObjectDetection | None, ObjectDetection | None]:
        """返回正常检测和下一帧取景参考。弱框不进入检测结果，每帧只推理一次。"""
        frame = _decode(jpeg)
        if hint is None:
            rows, size = self._infer(frame)
            found = _locate(rows, size, self.spec.min_score)
            if found:
                return found, None
            weak = _locate(rows, size, .15)
            if (weak and weak.label == "phone" and weak.confidence < self.spec.min_score
                    and .04 <= weak.width <= .35 and .04 <= weak.height <= .45):
                return None, weak
            return None, None

        # 在原 JPEG 解码结果上取方形区域。紧靠边界时平移取景框，按实际原点还原。
        w, h = frame.size
        side = max(1, round(min(w, h) * .72))
        left = min(w-side, max(0, round(((hint.x+1)*w - side)/2)))
        top = min(h-side, max(0, round(((hint.y+1)*h - side)/2)))
        patch = frame.crop((left, top, left+side, top+side))
        local = _locate(*self._infer(patch), self.spec.min_score)
        if not local or local.label != "phone":
            return None, None
        item = ObjectDetection(
            local.label, (2*left + (local.x+1)*side)/w - 1, (2*top + (local.y+1)*side)/h - 1,
            local.confidence, local.width*side/w, local.height*side/h,
        )
        if math.hypot(item.x - hint.x, item.y - hint.y) > .25:
            return None, None
        return item, item

    def detect(self, jpeg: bytes) -> str | None:
        found = self.locate(jpeg)
        return found.label if found else None


@dataclass
class ObjectTrack:
    """同一人在场期间连续两次命中才触发。遮挡、断帧、冷却结束都不补发。"""

    previous: str | None = None
    last_at: float | None = None
    latched: str | None = None
    blank_since: float | None = None
    cooldowns: dict[str, float] = field(default_factory=dict)

    def observe(self, label: str | None, now: float) -> str | None:
        if not math.isfinite(now) or (self.last_at is not None and now <= self.last_at):
            return None
        if self.last_at is not None and now - self.last_at > MAX_GAP_S:
            # 不把暂停分析当成物体已离开。
            self.previous = None
            self.blank_since = None
        self.last_at = now
        if label not in LABELS.values():
            self.previous = None
            if self.blank_since is None:
                self.blank_since = now
            if now - self.blank_since >= RELEASE_S:
                self.latched = None
            return None
        self.blank_since = None
        confirmed = self.previous == label
        self.previous = label
        if not confirmed or self.latched == label:
            return None
        self.latched = label
        if now < self.cooldowns.get(label, 0):
            return None
        self.cooldowns[label] = now + COOLDOWN_S
        return label
