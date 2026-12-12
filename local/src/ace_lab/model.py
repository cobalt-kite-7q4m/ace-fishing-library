from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import StrEnum
import time
from typing import Any
import uuid

import numpy as np


class GameState(StrEnum):
    UNKNOWN = "UNKNOWN"
    READY = "READY"
    CASTING = "CASTING"
    FIGHT = "FIGHT"
    RESULT = "RESULT"
    POPUP = "POPUP"
    INVENTORY = "INVENTORY"
    DISCONNECTED = "DISCONNECTED"


@dataclass(frozen=True)
class Frame:
    image: np.ndarray = field(repr=False, compare=False)
    png: bytes = field(repr=False, compare=False)
    started: float
    received: float
    decoded: float
    source: str
    frame_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    captured_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    @property
    def width(self) -> int:
        return self.image.shape[1]

    @property
    def height(self) -> int:
        return self.image.shape[0]

    def metadata(self) -> dict[str, Any]:
        return {
            "frame_id": self.frame_id, "captured_at": self.captured_at,
            "source": self.source, "width": self.width, "height": self.height,
            "transport_ms": round((self.received - self.started) * 1000, 2),
            "decode_ms": round((self.decoded - self.received) * 1000, 2),
            "capture_total_ms": round((self.decoded - self.started) * 1000, 2),
        }

    def age_ms(self) -> float:
        # The request start is conservative; the device's exact exposure time is unknown.
        return (time.monotonic() - self.started) * 1000


@dataclass(frozen=True)
class Detection:
    state: GameState
    confidence: float
    reason: str


class StateTracker:
    """Require consecutive observations for recognized states; fail closed immediately."""

    def __init__(self, confirmations: int = 2):
        self.confirmations = confirmations
        self.candidate = GameState.UNKNOWN
        self.count = 0

    def update(self, detection: Detection) -> Detection:
        if detection.state in (GameState.UNKNOWN, GameState.DISCONNECTED):
            self.candidate, self.count = GameState.UNKNOWN, 0
            return detection
        if detection.state != self.candidate:
            self.candidate, self.count = detection.state, 1
        else:
            self.count += 1
        if self.count < self.confirmations:
            return Detection(GameState.UNKNOWN, 0, f"等待连续帧确认：{detection.state}")
        return detection
