"""单人已经看到物品后，检查近旁一只手和物品是否一起上移。仅保留短时相对位置。"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from yuiro.vision_objects import ObjectDetection

LIFT_ITEMS = {"cup", "book", "phone"}


@dataclass(frozen=True, slots=True)
class HandSample:
    center: tuple[float, float]
    tips: tuple[tuple[float, float], ...]


@dataclass(frozen=True, slots=True)
class HandReading:
    """仅明确检出零只手才允许换方向重测。双手、无效点和跳帧均不能重测。"""

    sample: HandSample | None
    empty: bool = False


def hand_sample(points) -> HandSample | None:
    """只用单手检测结果。握物时手掌经常不张开，不能依赖挥手标签。"""
    if not points or len(points) != 21:
        return None
    palm = [points[i] for i in (0, 5, 9, 13, 17)]
    tips = tuple((points[i][0], points[i][1]) for i in (4, 8, 12, 16, 20))
    if not all(0 <= x <= 1 and 0 <= y <= 1 for x, y in (*palm, *tips)):
        return None
    if not .025 <= math.dist(palm[1], palm[-1]) <= .45:
        return None
    return HandSample((sum(x for x, _ in palm) / 5, sum(y for _, y in palm) / 5), tips)


@dataclass(frozen=True, slots=True)
class _Position:
    at: float
    item: tuple[float, float]
    palm: tuple[float, float]
    face_y: float


@dataclass
class LiftTrack:
    previous: _Position | None = None
    start: _Position | None = None
    raised: bool = False
    retried: bool = False

    def claim_retry(self, at: float) -> bool:
        """至少两次真实握持且上一段已共同上移。只允许重测一次，当前帧仍需独立验证。"""
        last = self.previous
        if (self.raised or self.retried or not last or not self.start or self.start is last
                or not .08 <= at - last.at <= .22):
            return False
        self.retried = True
        return True

    def observe(self, item: ObjectDetection | None, hand: HandSample | None,
                face_y: float | None, at: float) -> bool:
        if self.raised:
            return False
        last, self.previous = self.previous, None
        if (not item or item.label not in LIFT_ITEMS or not hand or face_y is None
                or not -1 <= face_y <= 1 or not math.isfinite(at)
                or not .04 <= item.width <= .65 or not .04 <= item.height <= .75):
            self.start = None
            return False
        x, y = (item.x + 1) / 2, (item.y + 1) / 2
        # 至少两个指尖在框内或紧靠边缘，掌心不能离开物品附近。
        if (abs(hand.center[0] - x) > item.width / 2 + .10
                or abs(hand.center[1] - y) > item.height / 2 + .12
                or sum(abs(px-x) <= item.width / 2 + .025 and abs(py-y) <= item.height / 2 + .025
                       for px, py in hand.tips) < 2):
            self.start = None
            return False
        current = self.previous = _Position(at, (x, y), hand.center, (face_y+1)/2)
        if not last or not .08 <= at - last.at <= .22:
            self.start = current
            return False
        dx, dy = x - last.item[0], last.item[1] - y
        hx, hy = hand.center[0] - last.palm[0], last.palm[1] - hand.center[1]
        # 连续两段同向，扣掉相机和人脸一起移动的部分。
        if (min(dy, hy) < .015 or math.hypot(dx-hx, dy-hy) > .05
                or min(dy, hy) - (last.face_y - current.face_y) < .012):
            self.start = current
            return False
        start = self.start
        if start and start is not last:
            rise = min(start.item[1] - y, start.palm[1] - hand.center[1])
            if rise >= .085 and rise - (start.face_y - current.face_y) >= .075:
                self.raised = True
                self.previous = self.start = None
                return True
        return False
