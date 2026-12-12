from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Callable, Protocol

from .model import Detection, Frame, GameState


class GestureBackend(Protocol):
    def foreground_package(self) -> str | None: ...
    def _gesture(self, kind: str, x: int, y: int, end_x: int | None, end_y: int | None, duration_ms: int) -> None: ...


@dataclass(frozen=True)
class ActionProposal:
    actor: str
    frame_id: str
    epoch: int
    expected_state: GameState
    kind: str
    x: float
    y: float
    end_x: float | None = None
    end_y: float | None = None
    duration_ms: int = 100
    requires_confirmation: bool = False

    @classmethod
    def from_dict(cls, data: dict) -> ActionProposal:
        allowed = set(cls.__dataclass_fields__)
        required = {"actor", "frame_id", "epoch", "expected_state", "kind", "x", "y", "requires_confirmation"}
        if not required <= set(data):
            raise ValueError("操作建议缺少必要字段。")
        if set(data) - allowed:
            raise ValueError("操作建议包含未知字段。")
        values = dict(data)
        values["expected_state"] = GameState(values["expected_state"])
        proposal = cls(**values)
        if proposal.actor not in ("combat", "rules", "ai") or not isinstance(proposal.frame_id, str) or not proposal.frame_id:
            raise ValueError("操作建议的来源或画面标识无效。")
        if proposal.actor == "ai" and proposal.expected_state not in (GameState.POPUP, GameState.INVENTORY, GameState.RESULT):
            raise ValueError("AI 不得生成战斗或常规状态的操作。")
        if type(proposal.epoch) is not int or type(proposal.requires_confirmation) is not bool:
            raise ValueError("操作建议字段类型不正确。")
        return proposal


class Controller:
    """The only input gateway: exclusive ownership, stale-plan rejection and dry-run default.

    This is an in-process policy boundary, not an isolation boundary for untrusted code.
    Phase 1 supports only bounded gestures. Persistent DOWN/MOVE/UP awaits a stream backend.
    """

    def __init__(self, backend: GestureBackend, *, package: str, configured_input: bool = False,
                 armed: bool = False, max_frame_age_ms: float = 1500,
                 max_gesture_ms: int = 1000, min_confidence: float = .95,
                 clock: Callable[[], float] = time.monotonic):
        self.backend, self.package = backend, package
        self.live = configured_input and armed
        self.max_frame_age_ms, self.max_gesture_ms = max_frame_age_ms, max_gesture_ms
        self.min_confidence, self.clock = min_confidence, clock
        self._lock = threading.RLock()
        self.frame: Frame | None = None
        self.detection = Detection(GameState.UNKNOWN, 0, "尚未观察")
        self.owner: str | None = None
        self.epoch = 0
        self.paused = True

    def observe(self, frame: Frame, detection: Detection) -> None:
        with self._lock:
            # Repeated or older frames cannot refresh observations or confirm a state.
            if self.frame and (frame.frame_id == self.frame.frame_id or frame.started <= self.frame.started):
                return
            changed = detection.state != self.detection.state
            self.frame, self.detection = frame, detection
            paused = detection.state in (GameState.UNKNOWN, GameState.DISCONNECTED)
            owner = None if paused else ("combat" if detection.state == GameState.FIGHT else "rules")
            if changed or paused != self.paused or self.owner == "ai":
                self.epoch += 1
                self.owner = owner
            self.paused = paused

    def pause(self, reason: str = "手动暂停") -> None:
        with self._lock:
            self.epoch += 1
            self.paused, self.owner = True, None
            self.detection = Detection(GameState.UNKNOWN, 0, reason)

    def delegate_ai(self) -> int:
        with self._lock:
            if self.paused or self.detection.state not in (GameState.POPUP, GameState.INVENTORY, GameState.RESULT):
                raise ValueError("当前状态不允许交给 AI。")
            self.epoch += 1
            self.owner = "ai"
            return self.epoch

    def execute(self, proposal: ActionProposal) -> dict:
        with self._lock:
            reason = self._validate(proposal)
            if reason:
                return {"status": "rejected", "reason": reason}
            frame = self.frame
            assert frame is not None
            x = min(frame.width - 1, int(proposal.x * frame.width))
            y = min(frame.height - 1, int(proposal.y * frame.height))
            ex = min(frame.width - 1, int(proposal.end_x * frame.width)) if proposal.end_x is not None else None
            ey = min(frame.height - 1, int(proposal.end_y * frame.height)) if proposal.end_y is not None else None
            if not self.live:
                return {"status": "dry_run", "kind": proposal.kind, "pixel": [x, y], "epoch": self.epoch}
            # Foreground queries are slow on ADB. Recheck freshness after this round trip.
            try:
                foreground = self.backend.foreground_package()
            except Exception:
                self.pause("前台校验失败，等待重新观察")
                raise
            if foreground != self.package:
                self.pause("目标游戏不在前台")
                return {"status": "rejected", "reason": "目标游戏不在前台"}
            if self._expired():
                self.pause("前台检查后画面已过期")
                return {"status": "rejected", "reason": "画面已过期"}
            try:
                self.backend._gesture(proposal.kind, x, y, ex, ey, proposal.duration_ms)
            except Exception:
                # Input may have partially reached the device. Do not retry blindly.
                self.pause("输入结果不确定，等待重新观察")
                raise
            # A new frame is mandatory after every real action.
            self.pause("已执行，等待新画面确认")
            return {"status": "executed", "kind": proposal.kind, "pixel": [x, y]}

    def _expired(self) -> bool:
        return self.frame is None or (self.clock() - self.frame.started) * 1000 > self.max_frame_age_ms

    def _validate(self, proposal: ActionProposal) -> str | None:
        if self.paused or self.frame is None:
            return "当前已暂停或没有有效画面"
        if proposal.actor != self.owner:
            return "当前控制权属于其他模块"
        if type(proposal.epoch) is not int or proposal.epoch != self.epoch:
            return "控制权已变更，旧建议作废"
        if proposal.frame_id != self.frame.frame_id or self._expired():
            return "建议引用的画面已过期"
        if proposal.expected_state != self.detection.state:
            return "游戏状态已经变化"
        if not math.isfinite(self.detection.confidence) or self.detection.confidence < self.min_confidence:
            return "识别匹配分数不足"
        if proposal.kind not in ("tap", "swipe", "long_press"):
            return "不允许的操作类型"
        if type(proposal.requires_confirmation) is not bool or proposal.requires_confirmation:
            return "该操作需要人工处理"
        points = [proposal.x, proposal.y]
        if proposal.kind == "swipe":
            if proposal.end_x is None or proposal.end_y is None:
                return "滑动必须指定终点"
            points += [proposal.end_x, proposal.end_y]
        elif proposal.end_x is not None or proposal.end_y is not None:
            return "此操作不接受额外终点"
        if any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in points):
            return "触控坐标无效"
        if type(proposal.duration_ms) is not int or not 1 <= proposal.duration_ms <= self.max_gesture_ms:
            return "手势时长超出限制"
        return None
