"""两人同框的短时注视。只接收已经通过逐张比对的几何信息。"""

from __future__ import annotations

import math
from dataclasses import dataclass

MAX_GAP = 0.55
MAX_INFERENCE = 0.35
GLANCE_SECONDS = 1.2
MIN_DWELL = 0.85


@dataclass(frozen=True, slots=True)
class PairFace:
    # 单位为画面宽高比例，左上角坐标。
    box: tuple[float, float, float, float]
    confidence: float

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2

    @property
    def size(self) -> float:
        return math.sqrt(self.box[2] * self.box[3])

    def attention(self) -> dict:
        x, y = self.center
        return {"x": x * 2 - 1, "y": y * 2 - 1, "confidence": self.confidence}


# 固定按本人、熟人排列，不依赖检测顺序或画面中的左右次序。
PairFrame = tuple[PairFace, PairFace]


def separated(pair: PairFrame) -> bool:
    for face in pair:
        x, y, w, h = face.box
        if not (0 <= x < x + w <= 1 and 0 <= y < y + h <= 1 and 0.85 <= face.confidence <= 1):
            return False
    a, b = pair
    # 靠得太近或左右交叉时暂不交付，防止把遮挡误作靠近。
    return abs(a.center[0] - b.center[0]) >= max(0.22, (a.box[2] + b.box[2]) * 0.5)


class PairAttention:
    """先向新来的人转眼，然后看回原来的人。明显靠近需连续两次。"""

    def __init__(self) -> None:
        self.last: PairFrame | None = None
        self.at = 0.0
        self.anchor = 0
        self.target = 0
        self.since: float | None = None
        self.intro = False
        self.baseline = (0.0, 0.0)
        self.approach = False

    def reset(self) -> None:
        self.last = self.since = None
        self.at = 0.0
        self.approach = self.intro = False
        self.baseline = (0.0, 0.0)
        self.anchor = self.target = 0

    def look_back(self, target: int) -> None:
        """物品短看结束后，沿用探身切换的停留规则，避免下一帧弹回。"""
        if self.since is not None and not self.intro and not self.approach:
            self.target = target
            self.since = self.at

    def step(self, pair: PairFrame, now: float, previous: str) -> int | None:
        if not separated(pair):
            self.reset()
            return None
        if self.last and (
            not 0 < now - self.at <= MAX_GAP
            or any(
                math.dist(a.center, b.center) > 0.2 for a, b in zip(self.last, pair, strict=True)
            )
        ):
            self.reset()
            previous = ""
        before, self.last = self.last, pair
        self.at = now
        sizes = pair[0].size, pair[1].size
        if before is None:
            self.anchor = 1 if previous == "friend" else 0
            self.baseline = sizes
            return None
        if self.since is None:
            self.intro = True
            self.target = 1 - self.anchor
            self.since = now
        if self.intro:
            if now - self.since >= GLANCE_SECONDS:
                self.intro = False
                self.target = self.anchor
                self.since = now
            return self.target

        other = 1 - self.target
        growth = [size / base for size, base in zip(sizes, self.baseline, strict=True)]
        # 比较每个人自身的尺度变化，镜头整体变焦或两人一起动时不抢视线。
        if (
            now - self.since >= MIN_DWELL
            and growth[other] >= 1.20
            and growth[other] - growth[self.target] >= 0.16
        ):
            if self.approach:
                self.target = other
                self.since = now
                self.approach = False
            else:
                self.approach = True
        else:
            self.approach = False
            # 缓慢适应新的站位。短时探身不会立即重设基线。
            self.baseline = tuple(
                0.96 * b + 0.04 * s for b, s in zip(self.baseline, sizes, strict=True)
            )
        return self.target
