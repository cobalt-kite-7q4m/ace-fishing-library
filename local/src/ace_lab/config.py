from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
import tomllib


@dataclass(frozen=True)
class Config:
    root: Path
    adb_path: str
    serial: str
    package: str
    timeout_s: float
    interval_s: float
    max_frame_age_ms: float
    artifacts: Path
    record_frames: bool
    max_saved_frames: int
    profile: Path
    allow_input: bool
    max_gesture_ms: int
    min_confidence: float


def load_config(path: Path) -> Config:
    path = path.resolve()
    with path.open("rb") as stream:
        data = tomllib.load(stream)
    device, capture = data["device"], data["capture"]
    vision, control = data["vision"], data["control"]
    root = path.parent
    config = Config(
        root, str(device["adb_path"]), str(device["serial"]),
        str(device["package"]), float(device.get("timeout_s", 8)),
        float(capture.get("interval_s", 1)),
        float(capture.get("max_frame_age_ms", 1500)),
        (root / capture.get("artifacts_dir", "artifacts")).resolve(),
        capture.get("record_frames", False), int(capture.get("max_saved_frames", 120)),
        (root / vision["profile_path"]).resolve(), control.get("allow_input", False),
        int(control.get("max_gesture_ms", 1000)),
        float(control.get("min_confidence", .95)),
    )
    if not config.serial.strip() or any(char.isspace() for char in config.serial):
        raise ValueError("device.serial 必须明确指定一个设备，不能留空。")
    if not config.package or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._" for c in config.package):
        raise ValueError("device.package 包名无效。")
    for name in ("timeout_s", "interval_s", "max_frame_age_ms"):
        value = getattr(config, name)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} 必须是有限正数。")
    if not 0 < config.min_confidence <= 1 or not 1 <= config.max_gesture_ms <= 2000:
        raise ValueError("控制阈值或手势时长超出允许范围。")
    if not 1 <= config.max_saved_frames <= 10000:
        raise ValueError("max_saved_frames 必须为 1–10000。")
    if type(config.allow_input) is not bool or type(config.record_frames) is not bool:
        raise ValueError("allow_input 和 record_frames 必须是布尔值。")
    return config
