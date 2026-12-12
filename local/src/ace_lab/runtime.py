from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import threading
import time
from typing import Protocol

from .adb import AdbClient, DeviceError
from .config import Config
from .control import Controller
from .model import Detection, Frame, GameState, StateTracker
from .storage import EventLog, atomic_write, write_json
from .vision import RuleEngine


def make_client(config: Config) -> AdbClient:
    return AdbClient(config.adb_path, config.serial, config.timeout_s)


class FrameSource(Protocol):
    def capture(self) -> Frame: ...


class Observer:
    """Sequential capture/recognition: no backlog, no implicit action execution."""

    def __init__(self, config: Config, *, record: bool = False, frame_source: FrameSource | None = None):
        self.config, self.client = config, make_client(config)
        self.frame_source = frame_source
        self.engine, self.tracker = RuleEngine(config.profile), StateTracker()
        self.controller = Controller(self.client, package=config.package, configured_input=config.allow_input,
                                     max_frame_age_ms=config.max_frame_age_ms,
                                     max_gesture_ms=config.max_gesture_ms, min_confidence=config.min_confidence)
        self.record = record or config.record_frames
        self.log = EventLog(config.artifacts / "events.jsonl")
        self.sequence = 0
        self.latencies: list[float] = []

    def step(self) -> dict:
        try:
            # For observation only: capture current content, but never classify another app as the game.
            foreground = self.client.foreground_package()
            frame = (self.frame_source or self.client).capture()
            started = time.perf_counter()
            raw = self.engine.classify(frame) if foreground == self.config.package else Detection(GameState.UNKNOWN, 0, "目标游戏不在前台")
            detection = self.tracker.update(raw)
            self.controller.observe(frame, detection)
            processing_ms = (time.perf_counter() - started) * 1000
            self.sequence += 1
            metadata = frame.metadata()
            metadata.update({
                "state": detection.state.value, "match_score": detection.confidence,
                "reason": detection.reason, "raw_state": raw.state.value,
                "foreground": foreground, "target_foreground": foreground == self.config.package,
                "processing_ms": round(processing_ms, 3), "frame_age_ms": round(frame.age_ms(), 2),
                "mode": "observe_only", "input_enabled": False, "epoch": self.controller.epoch,
                "owner": self.controller.owner, "frame_stale": False, "sequence": self.sequence,
            })
            atomic_write(self.config.artifacts / "latest.png", frame.png)
            if self.record:
                directory = self.config.artifacts / "frames"
                atomic_write(directory / f"{frame.frame_id}.png", frame.png)
                write_json(directory / f"{frame.frame_id}.json", metadata)
                # Retention applies only to artifacts produced by this recorder.
                files = sorted(directory.glob("*.png"), key=lambda p: p.stat().st_mtime)
                for old in files[:-self.config.max_saved_frames]:
                    old.unlink(missing_ok=True)
                    old.with_suffix(".json").unlink(missing_ok=True)
            self.latencies.append(metadata["capture_total_ms"])
            self.latencies = self.latencies[-1000:]
        except DeviceError as exc:
            self.controller.pause("设备断开或截图失败")
            self.tracker.update(Detection(GameState.DISCONNECTED, 0, str(exc)))
            metadata = {
                "state": "DISCONNECTED", "reason": str(exc), "mode": "observe_only",
                "input_enabled": False, "frame_stale": True, "owner": None,
                "epoch": self.controller.epoch, "sequence": self.sequence,
                "at": datetime.now(timezone.utc).isoformat(),
            }
        write_json(self.config.artifacts / "latest.json", metadata)
        self.log.emit("observation", **metadata)
        return metadata

    def run(self, seconds: float, *, stop: threading.Event | None = None, callback=None) -> dict:
        stop = stop or threading.Event()
        deadline = time.monotonic() + seconds
        count = failures = 0
        last: dict = {}
        try:
            while not stop.is_set() and time.monotonic() < deadline:
                started = time.monotonic()
                last = self.step()
                count += 1
                failures += last["state"] == "DISCONNECTED"
                if callback:
                    callback(last)
                remaining = min(self.config.interval_s - (time.monotonic() - started), deadline - time.monotonic())
                if remaining > 0:
                    stop.wait(remaining)
        finally:
            self.controller.pause("观察已结束")
            self.log.emit("session_end", iterations=count, failures=failures)
            self.log.close()
        return {"iterations": count, "failures": failures, "last_state": last.get("state"), "input_enabled": False}
