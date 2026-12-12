"""同一观察租约内的低频物品分析。人脸、注视和手势均不等它返回。"""

from __future__ import annotations

import asyncio
import math
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from yuiro.logger import vlog
from yuiro.vision_lift import LIFT_ITEMS, HandReading, LiftTrack
from yuiro.vision_objects import ObjectDetection, ObjectDetector, ObjectTrack

if TYPE_CHECKING:
    from yuiro.vision_face import FaceLease
    from yuiro.vision_pair import PairFrame

SAMPLE_PERIOD = 0.4
CONFIRM_PERIOD = 0.10  # 8 FPS 的复核帧可直接使用，常驻物品仍按低频采样。
MAX_SAMPLE_AGE = 1.2
MAX_CENTER_SHIFT = 0.45  # 单轴全幅为 2。避免把画面两侧的同类目标拼成一次确认。
CHANGE_THRESHOLD = 0.08  # 亮度直方图的全变差距离。变化本身不能确认物品。
CHANGE_COOLDOWN = 1.2
PHONE_PROBE_BUDGET = .015  # 仅当全幅推理足够快时，在该帧的后台任务内追加一次局部定位。
PHONE_HINT_TTL = .45
HAND_BUDGET = .035
HAND_RETRY_RESERVE = .012
UPDATE_TTL_MS = 220  # 单次位置在两帧之间有效，慢结果不补发。
PAIR_ITEM_TTL = .38  # 同框短看时，最多容忍约三个 125 ms 采样间隔。


def between_faces(pair: PairFrame, item: ObjectDetection) -> bool:
    """只看两人之间、低于两张脸中心的物品，不推断持有人。"""
    left, right = sorted(face.center[0] for face in pair)
    x, y = (item.x + 1) / 2, (item.y + 1) / 2
    return (left + .08 < x < right - .08
            and max(face.center[1] for face in pair) + .10 < y <= 1
            and .5 <= item.confidence <= 1)


def nearer_face(pair: PairFrame, item: ObjectDetection) -> int | None:
    """只比较水平方向。两人连线中间三分之一留空，不推断物品归属。"""
    x = (item.x + 1) / 2
    a, b = (abs(x - face.center[0]) for face in pair)
    if 2 * min(a, b) >= max(a, b):
        return None
    return int(b < a)


@dataclass
class ObjectPursuit:
    """只在已经起播的物品表演内有效。失去目标后不重新捕获。"""

    intent_id: str
    until: float
    target: ObjectDetection
    missed: bool = False
    lift: LiftTrack | None = None

    def active(self, lease: FaceLease, now: float) -> bool:
        receipt = lease.feedback
        return bool(
            lease.present and lease.follow and lease.greet and now < self.until
            and receipt and receipt["intent_id"] == self.intent_id and receipt["phase"] == "started"
        )

    def move(self, found: ObjectDetection | None) -> str | None:
        # 容许一次漏检。换类别或同类中心突跳时直接回看，不追向另一件物品。
        if found is None and not self.missed:
            self.missed = True
            return None
        if (not found or found.label != self.target.label
                or math.hypot(found.x - self.target.x, found.y - self.target.y) > MAX_CENTER_SHIFT):
            return "lost"
        self.missed = False
        self.target = found
        return "sample"


@dataclass
class ObjectObservation:
    detector: ObjectDetector | None = None
    track: ObjectTrack = field(default_factory=ObjectTrack)
    stage: str = "waiting_face"
    label: str | None = None
    sampled_at: float = -float("inf")
    elapsed_ms: int | None = None
    detection: ObjectDetection | None = None
    pending: ObjectDetection | None = None
    confirm_next: bool = False
    histogram: tuple[float, ...] | None = None
    last_change: float = -float("inf")
    model: str = "nano"
    follow_movement: bool = False
    lift_objects: bool = False
    pursuit: ObjectPursuit | None = None
    pair_objects: bool = False
    in_pair: bool = False
    glance_until: float = 0
    glance_label: str | None = None
    glance_from: float = 0
    return_target: int | None = None
    located_at: float = -math.inf
    phone_hint: ObjectDetection | None = None
    phone_until: float = -math.inf
    last_probe: float = -math.inf

    @property
    def glance_deadline(self) -> float:
        return min(self.glance_until, self.located_at + PAIR_ITEM_TTL)

    @property
    def check_lift(self) -> bool:
        return bool(self.pursuit and self.pursuit.lift and not self.pursuit.lift.raised)

    def start_pursuit(self, lease: FaceLease, duration_ms: int | None) -> None:
        record = lease.feedback
        now = time.monotonic()
        if (not self.follow_movement or self.detection is None or self.stage != "confirmed"
                or not record or record.get("focus_sequence") != lease.attention_sequence
                or not lease.follow or not lease.greet or not lease.present
                or now >= record["deadline"] or type(duration_ms) is not int
                or not 0 < duration_ms <= 1000):
            return
        # 从排期时刻算上限，迟到的起播回执不延长采集。
        until = record["queued_at"] + duration_ms / 1000
        if now < until:
            self.pursuit = ObjectPursuit(record["intent_id"], until, self.detection)
            if self.lift_objects and self.detection.label in LIFT_ITEMS:
                self.pursuit.lift = LiftTrack()

    def reset(self, stage: str) -> None:
        self.in_pair = False
        self.glance_until = 0
        self.glance_label = None
        self.return_target = None
        self.glance_from = 0
        self.located_at = -math.inf
        self.phone_hint = None
        self.phone_until = self.last_probe = -math.inf
        if self.stage == "unavailable":
            return
        if self.stage != stage:
            self.track = ObjectTrack()
        self.detection = self.pending = self.label = self.elapsed_ms = None
        self.confirm_next = False
        self.histogram = None
        self.pursuit = None
        self.stage = stage

    def pair_step(
        self, state, lease: FaceLease, jpeg: bytearray, started: float,
        histogram: tuple[float, ...] | None,
    ) -> tuple[dict, ObjectDetection | None, int | None]:
        """双人已复核且空闲。复用检测器，候选与单人表演严格分离。"""
        report, candidate, stamp = self.step(
            state, lease, jpeg, started, verified=True, busy=False, pair=True, histogram=histogram,
        )
        now = time.monotonic()
        if candidate and now - stamp <= .45:
            self.glance_label = candidate.label
            self.glance_until = stamp + (.95 if candidate.label in {"cat", "dog"} else .75)
            self.glance_from = stamp
            self.return_target = nearer_face(lease.pair.last, candidate)
        item = self.detection
        if (not item or item.label != self.glance_label or now + .05 >= self.located_at + PAIR_ITEM_TTL
                or not between_faces(lease.pair.last, item)):
            self.glance_label = None
            self.return_target = None
            return report, None, None
        # 必须在短看全程稳定偏向同一侧。移到中间、跨侧后本次不再选人。
        if nearer_face(lease.pair.last, item) != self.return_target:
            self.return_target = None
        if now + .05 >= self.glance_until:
            target, self.return_target = self.return_target, None
            self.glance_label = None
            # 至少一次后续定位。过期的观察不在恢复时补做方向交接。
            if (self.located_at - self.glance_from < CONFIRM_PERIOD
                    or now - self.glance_until > .15):
                target = None
            return report, None, target
        # 只在已确认物品的短看期间复核，空闲和回看人后恢复低频。
        report["recheck"] = True
        return report, item, None

    def step(
        self,
        state,
        lease: FaceLease,
        jpeg: bytearray,
        started: float,
        *,
        verified: bool,
        busy: bool,
        histogram: tuple[float, ...] | None = None,
        pair: bool = False,
        face_y: float | None = None,
        hand: HandReading | None = None,
    ) -> tuple[dict, ObjectDetection | None, float]:
        """只在下一帧仍确认原来的人或同框组合时消费候选。跨租约也不排队。"""
        now = time.monotonic()
        if self.in_pair != pair:
            self.reset("waiting_face")
        if not verified or busy:
            self.reset("paused" if busy else "waiting_face")
        elif now - self.sampled_at > MAX_SAMPLE_AGE:
            self.reset("searching")
        self.in_pair = pair and verified and not busy

        if self.pursuit and not self.pursuit.active(lease, now):
            self.pursuit = None
        report = {"stage": self.stage, "label": self.label, "elapsed_ms": self.elapsed_ms}
        if self.pursuit:
            report.update(tracking=True, recheck=True)
            if self.pursuit.lift and self.pursuit.lift.raised:
                report["raised"] = True
        candidate, stamp = self.pending, self.sampled_at
        self.pending = None
        watching = self.in_pair and self.glance_label is not None and now < self.glance_deadline
        different = (
            histogram is not None and self.histogram is not None
            and sum(abs(a - b) for a, b in zip(histogram, self.histogram)) >= 2 * CHANGE_THRESHOLD
        )
        # 最后一帧恰好撤走时，即使检测仍在冷却或在途也不按旧位置选人。
        if self.in_pair and different:
            self.return_target = None
        changed = different and (watching or started - self.last_change >= CHANGE_COOLDOWN)
        if started >= self.phone_until:
            self.phone_hint = None
        retry = self.phone_hint is not None and not self.pursuit and not candidate
        fast = self.confirm_next or changed or self.pursuit is not None or watching or retry
        if self.confirm_next or retry:
            # 传输耗时波动时，125 ms 采样可能提前抵达，仍须维持复核节拍。
            report["recheck"] = True
        if (
            verified
            and not busy
            and not (candidate and self.follow_movement)
            and self.stage != "unavailable"
            and not getattr(state, "object_job", None)
            and started - self.sampled_at >= (CONFIRM_PERIOD if fast else SAMPLE_PERIOD)
            and now - started < SAMPLE_PERIOD
        ):
            self.sampled_at = started
            self.histogram = histogram
            if changed:
                self.last_change = started
            if fast or self.detector is None or self.stage in {"paused", "waiting_face"}:
                report["recheck"] = True
            if (self.confirm_next and not self.pursuit) or (watching and changed):
                # 连续确认或短看时画面突变。允许提前复核人在场，变化本身不能认定物品。
                report["verify_person"] = True
            self.confirm_next = False
            if self.detector is None:
                self.stage = "loading"
            else:
                self.stage = "searching"
            state.object_job = asyncio.create_task(
                self._run(state, lease, self.track, bytes(jpeg), started,
                          self.pursuit, lease.attention_sequence, face_y, hand)
            )
            if not candidate:
                report["stage"] = self.stage
        return report, candidate, stamp

    async def _locate(
        self, lease: FaceLease, jpeg: bytes, started: float, before: float,
        pursuit: ObjectPursuit | None, eligible: Callable[[], bool],
    ) -> tuple[ObjectDetection | None, ObjectDetection | None]:
        """单人举物时允许 Nano 局部复核。跟随只沿用已确认的取景。"""
        detector = self.detector
        assert detector is not None
        hint = self.phone_hint
        can_probe = (
            self.lift_objects and self.follow_movement and self.model == "nano"
            and not self.in_pair and lease.greet and lease.follow
            and (hint is not None or (
                not pursuit and started - self.last_probe >= CHANGE_COOLDOWN
            ))
        )
        if not can_probe:
            return await asyncio.to_thread(detector.locate, jpeg), None

        found, following = await asyncio.to_thread(detector.scan_phone, jpeg, hint)
        if hint is None and following and eligible():
            self.last_probe = started
            if time.monotonic() - before <= PHONE_PROBE_BUDGET:
                # 同一帧只给 track 一份证据。第二次确认必须来自后续采样。
                vlog("vision", "物品定位 · 当前帧局部复核")
                found, following = await asyncio.to_thread(detector.scan_phone, jpeg, following)
            else:
                vlog("vision", "物品定位 · 下一帧局部复核")
        if following and time.monotonic() - started >= PHONE_HINT_TTL:
            return None, None
        return found, following

    async def _run(self, state, lease, track: ObjectTrack, jpeg: bytes, started: float,
                   pursuit: ObjectPursuit | None, sequence: int, face_y: float | None,
                   hand: HandReading | None) -> None:
        def current() -> bool:
            roles = state.characters
            return (
                getattr(state, "face_lease", None) is lease
                and lease.objects is self
                and not roles.switching
                and lease.owner == (roles.store.active(), roles.revision)
                and time.monotonic() < lease.expires
            )

        def eligible() -> bool:
            return (
                current()
                and track is self.track
                and (lease.present if not self.in_pair else (
                    self.pair_objects and lease.pair is not None and lease.pair.since is not None
                    and lease.pair.last is not None
                    and time.monotonic() - started < .45
                ))
                and time.monotonic() - started < MAX_SAMPLE_AGE
                and not state.vision_interaction_busy()
                and (pursuit is None or (
                    self.pursuit is pursuit and pursuit.active(lease, time.monotonic())
                    and lease.attention_sequence == sequence
                    and (time.monotonic() - started) * 1000 < UPDATE_TTL_MS
                ))
            )

        owner = asyncio.current_task()
        lift = pursuit.lift if pursuit else None

        async def measure_hand(classifier, reading: HandReading | None, deadline: float):
            # 单任务串行使用手势模型。当前帧的物品定位同时运行，复核也不能延长截止时间。
            retry = False
            try:
                if state.object_job is not owner or not eligible():
                    return None
                if reading is None:
                    _, reading = await asyncio.to_thread(classifier.grip, jpeg)
                if (reading.empty and lift and time.monotonic() <= deadline - HAND_RETRY_RESERVE
                        and state.object_job is owner and eligible() and lift.claim_retry(started)):
                    retry = True
                    _, reading = await asyncio.to_thread(classifier.grip, jpeg, mirror=True)
                    if state.object_job is owner and eligible():
                        status = "单手" if reading.sample else "无结果"
                        if time.monotonic() > deadline:
                            status = "超时"
                        vlog("vision", f"举物镜像复核 · {status}")
                return reading if time.monotonic() <= deadline else None
            except Exception as exc:  # noqa: BLE001 — 可选复核失败不禁用正常手势。
                if state.object_job is owner and eligible():
                    if not retry:
                        lease.wave_state = "unavailable"
                    vlog("vision", f"举起动作观察失败 retry={retry} type={type(exc).__name__}")
                return None
            finally:
                if state.wave_job is asyncio.current_task():
                    state.wave_job = None

        hand_job = None
        try:
            if not eligible():
                return
            if self.detector is None:
                before = time.monotonic()
                detector = await asyncio.to_thread(ObjectDetector, self.model)
                if not current():
                    return
                self.detector = detector
                vlog("vision", f"物品模型就绪 · {round((time.monotonic() - before) * 1000)} ms")
            if not eligible():
                return
            before = time.monotonic()
            deadline = before + HAND_BUDGET
            if (self.check_lift and lease.wave_classifier is not None and face_y is not None
                    and lease.wave_state == "ready" and not getattr(state, "wave_job", None)
                    and not getattr(state, "face_job", None)
                    and (not lease.wave_requested or (hand and hand.empty))):
                # 挥手已经测过原图时，只有明确的零手结果才可能需要侧路复核。
                hand_job = state.wave_job = asyncio.create_task(
                    measure_hand(lease.wave_classifier, hand, deadline)
                )
            found, next_hint = await self._locate(
                lease, jpeg, started, before, pursuit, eligible
            )
            if not eligible():
                return
            self.elapsed_ms = round((time.monotonic() - before) * 1000)
            if hand_job and found:
                # 慢手部推理不能拖住位置更新。过预算就只跟随，旧结果不留到下一帧。
                await asyncio.wait({hand_job}, timeout=max(0, deadline - time.monotonic()))
                if not eligible():
                    return
                if hand_job.done():
                    hand = hand_job.result()
            # 常驻物品仍要偶尔复核以免当成离开。未在跟随时立即恢复全幅观察。
            self.phone_hint = (
                None if found and not pursuit and track.latched == "phone" else next_hint
            )
            self.phone_until = started + PHONE_HINT_TTL
            if self.in_pair and found and not between_faces(lease.pair.last, found):
                found = None
            if pursuit:
                phase = pursuit.move(found)
                raised = lift and lift.observe(
                    found if phase == "sample" else None, hand.sample if hand else None,
                    face_y, started,
                )
                if not phase:
                    return
                if phase == "lost":
                    self.pursuit = None
                    self.detection = self.label = None
                # 此处仅更新已有表演，不写待确认目标、打扰冷却或新的 Presence 意图。
                sampled = int((time.time() - (time.monotonic() - started)) * 1000)
                update = {
                    "type": "vision:object_update", "intent_id": pursuit.intent_id,
                    "character_id": lease.owner[0], "character_revision": lease.owner[1],
                    "observation_id": lease.attention_id, "sequence": sequence,
                    "sampled_ms": sampled, "valid_until_ms": sampled + UPDATE_TTL_MS,
                    "state": phase,
                }
                if phase == "sample":
                    update.update(x=found.x, y=found.y)
                    if raised:
                        update["lift"] = True
                        vlog("vision", "物品跟随 · 手和物品一起上移")
                try:
                    sent = await state.vision_attention_broadcast(update)
                    if sent == 0 and self.pursuit is pursuit:
                        self.pursuit = None
                except Exception as exc:  # noqa: BLE001 — 连接断开不影响模型可用性。
                    if self.pursuit is pursuit:
                        self.pursuit = None
                    vlog("vision", f"跟随位置未送达 type={type(exc).__name__}")
                return
            label = found.label if found else None
            prior = self.detection
            jumped = (found and prior and label == prior.label
                      and math.hypot(found.x - prior.x, found.y - prior.y) > MAX_CENTER_SHIFT)
            if jumped:
                track.previous = None
                self.glance_label = None
            self.detection = found
            if self.in_pair:
                self.located_at = started if found else -math.inf
            # 只有新类别首次出现时才抢下一帧复核。常驻物品和空场景仍低频分析。
            self.confirm_next = bool(
                label and (label != self.label or jumped) and label != track.latched
            )
            self.label = label
            self.pending = found if track.observe(label, started) else None
            self.stage = "confirmed" if self.pending else "searching"
            if self.pending:
                vlog("vision", f"物品连续确认 · 推理 {self.elapsed_ms} ms")
        except Exception as exc:  # noqa: BLE001 — 可选推理失败只降级本次观察，取消仍向上传播。
            if eligible():
                self.reset("unavailable")
                self.detector = None
                vlog("vision", f"物品识别不可用 type={type(exc).__name__}")
        finally:
            if getattr(state, "object_job", None) is asyncio.current_task():
                state.object_job = None
