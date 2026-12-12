"""授权同框时，仅用当前人声段和短时嘴部开合决定视线。"""

from __future__ import annotations

import importlib.util
import math
import weakref
from collections import deque
from itertools import pairwise
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from yuiro.vision_pair import PairFrame

MODEL_NAME = "face_landmarker.task"
Scope = tuple[str, int, str]
Openings = tuple[float, float]


def speaker_ready() -> bool:
    from yuiro.vision_face import model_dir

    return (model_dir() / MODEL_NAME).is_file() and importlib.util.find_spec("mediapipe") is not None


class MouthMeter:
    """逐个测量已验证目标。每张脸重新定位，避免两人共享视频跟踪状态。"""

    def __init__(self):
        import mediapipe as mp

        from yuiro.vision_face import model_dir

        self.mp = mp
        vision = mp.tasks.vision
        self.model = vision.FaceLandmarker.create_from_options(
            vision.FaceLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(model_dir() / MODEL_NAME)),
                num_faces=1,
            )
        )
        self.close = weakref.finalize(self, self.model.close)
        self.close.atexit = False

    def measure(self, rgb, pair: PairFrame) -> Openings | None:
        import numpy as np

        h, w = rgb.shape[:2]
        openings = []
        for face in pair:
            x, y = face.center
            size = round(max(w * face.box[2], h * face.box[3]) * 1.55)
            size = min(size, w, h)
            left = max(0, min(w - size, round(x * w - size / 2)))
            top = max(0, min(h - size, round(y * h - size / 2)))
            image = self.mp.Image(
                image_format=self.mp.ImageFormat.SRGB,
                data=np.ascontiguousarray(rgb[top:top + size, left:left + size]),
            )
            found = self.model.detect(image).face_landmarks
            if len(found) != 1:
                return None
            points = found[0]
            # 鼻尖与原框中心必须相近，开合距离按眼外角距离归一化。
            nose = points[1]
            if (abs(nose.x * size + left - x * w) > w * face.box[2] * .32
                    or abs(nose.y * size + top - y * h) > h * face.box[3] * .32):
                return None

            def distance(i, j, pts=points):
                return math.hypot(pts[i].x - pts[j].x, pts[i].y - pts[j].y)

            eyes = distance(33, 263)
            if not .16 <= eyes <= .62:
                return None
            openings.append(distance(13, 14) / eyes)
        return openings[0], openings[1]


class SpeakerAttention:
    """只保留同一语音段最近半秒的开合。拒绝单次偏移、两人同时活动和断帧。"""

    def __init__(self):
        self.history: deque[tuple[float, Openings]] = deque(maxlen=9)
        self.recheck_until = -math.inf
        self.proposal: int | None = None
        self.scope: Scope | None = None
        self.target: int | None = None
        self.last_side: int | None = None
        self.last_change = self.last_match = self.conflict = -math.inf

    def reset(self):
        self.history.clear()
        self.recheck_until = -math.inf
        self.proposal = None
        self.scope = self.target = None
        self.last_side = None
        self.last_change = self.last_match = self.conflict = -math.inf

    def lost(self, at: float):
        # 只保留短暂的复核期限。上一张脸、语音段与动作依据全部释放。
        if self.history:
            self.reset()
            self.recheck_until = at + .8

    def _handoff_window(self, at: float) -> list[tuple[float, Openings]]:
        # 只在明确的旧目标已经释放时检查另一侧。停顿后只允许较长窗的连续复核。
        age = at - self.last_match
        if self.target is not None or self.last_side is None or age > 1.4:
            return []
        recent = [(t, pair) for t, pair in self.history if at - t < .35]
        # 接话动作很明确时只需相邻两次变化。上一位必须几乎静止，
        # 不能用短窗绕过断样、持续冲突和首次确认。
        if age <= .7 and len(recent) >= 3 and .16 <= at - recent[-3][0] < .26:
            short = recent[-3:]
            quiet = [p[self.last_side] for _, p in short]
            active = [p[1 - self.last_side] for _, p in short]
            if (max(quiet) <= .14 and max(quiet) - min(quiet) <= .012
                    and max(active) - min(active) >= .08
                    and all(abs(a - b) >= .013 for a, b in pairwise(active))):
                return short
        if len(recent) < 4 or at - recent[0][0] < .24:
            return []
        quiet = [p[self.last_side] for _, p in recent]
        active = [p[1 - self.last_side] for _, p in recent]
        if sum(abs(a - b) >= .013 for a, b in pairwise(active)) < 2:
            return []
        still = max(quiet) - min(quiet)
        motion = max(active) - min(active)
        # 旧侧接近闭合且变化很小，另一侧开合幅度至少是它的 2.5 倍。
        # 避免半秒长窗里遗留的旧动作反复续期冲突。
        if max(quiet) <= .10 and still <= .020 and motion >= .05:
            return recent
        if age <= .7 and motion >= .06 and still < (.025 if max(quiet) < .08 else .012):
            return recent
        return []

    def _yielding(self, at: float, side: int) -> bool:
        """新方向尚不足以接管，旧方向已停顿。此时只释放，不猜测接话者。"""
        if len(self.history) < 4 or not .16 <= at - self.history[-4][0] < .36:
            return False
        recent = list(self.history)[-4:]
        quiet = [p[side] for _, p in recent]
        active = [p[1 - side] for _, p in recent]
        still = max(quiet) - min(quiet)
        return (still <= .014 and max(active) - min(active) >= max(.020, 1.7 * still)
                and sum(abs(a - b) >= .018 for a, b in pairwise(active)) >= 2)

    def step(self, scope: Scope, at: float, values: Openings | None) -> int | None:
        if values is None or not all(0 <= x <= .7 for x in values):
            self.lost(at)
            return None
        if self.scope is not None and self.scope != scope:
            self.reset()
        if self.history and not 0 < at - self.history[-1][0] <= .25:
            self.lost(at)
        self.scope = scope
        if self.history and at - self.history[-1][0] < .045:
            return self.target
        if not self.history and at < self.recheck_until:
            # 从恢复采样算起，避免空档耗尽复核时间。
            self.recheck_until = at + .8
        self.history.append((at, values))
        while at - self.history[0][0] > .52:
            self.history.popleft()
        if len(self.history) < 3:
            self.target = None
            return None
        spans = []
        changes = []
        for side in (0, 1):
            series = [pair[side] for _, pair in self.history]
            spans.append(max(series) - min(series))
            changes.append([t for ((_, a), (t, b)) in pairwise(self.history)
                            if abs(a[side] - b[side]) >= .013])
        winner = int(spans[1] > spans[0])
        recent = self._handoff_window(at)
        if recent and self.last_side is not None:
            winner = 1 - self.last_side
        dominant = (spans[winner] >= .045 and spans[winner] > 2 * spans[1 - winner]
                    and at - self.conflict >= .3)
        competing = min(spans) >= .032
        if competing and not recent:
            self.target = None
            if at - self.last_match > .7:
                self.recheck_until = at + .8
            self.conflict = at
        elif ((recent or dominant) and len(changes[winner]) >= 2
              and at - changes[winner][-1] <= .15
              and (self.target == winner or at - self.last_change >= .4)):
            # 断样或长时间冲突后的第一份判断可能只是双人同时说话中的短暂停顿。
            # 至少连续两次同向，弱动作还要覆盖 320 ms 的观察。
            # 冲突后看回原侧也需连续确认。停顿超过 700 ms 不能凭一次短窗直接换边。
            returning = (self.target is None and self.last_side == winner
                         and at - self.conflict < .7)
            # 长窗已经独立满足准入时，短窗不能反过来延迟本可交付的目标。
            shortcut = bool(recent) and (competing or not dominant)
            recheck = at < self.recheck_until or (shortcut and at - self.last_match > .7)
            if ((returning or recheck) and self.proposal != winner) or (
                recheck and at - self.history[0][0] < .32 and spans[winner] < .12
            ):
                self.proposal = winner
                return None
            self.recheck_until = -math.inf
            if self.target != winner:
                self.last_change = at
            if recent:
                # 只在正式交接时退掉上一位的动作，防止下一帧再被旧冲突抢回。
                self.history.clear()
                self.history.extend(recent)
                self.conflict = -math.inf
            self.last_side = self.target = winner
            self.last_match = changes[winner][-1]
        self.proposal = None
        if at - self.last_match > .32 or (
            self.target is not None and self._yielding(at, self.target)
        ):
            self.target = None
        return self.target
