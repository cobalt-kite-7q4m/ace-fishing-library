from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import subprocess
import time

import cv2
import numpy as np

from .model import Frame


class DeviceError(RuntimeError):
    pass


class AdbClient:
    """Explicit device binding. Never restarts the shared ADB server or chooses a fallback."""

    def __init__(self, executable: str, serial: str, timeout_s: float = 8):
        self.executable, self.serial, self.timeout_s = executable, serial, timeout_s

    def _run(self, args: list[str], *, bound: bool = True) -> bytes:
        command = [self.executable]
        if bound:
            command += ["-s", self.serial]
        command += args
        try:
            result = subprocess.run(
                command, capture_output=True, timeout=self.timeout_s,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise DeviceError(f"ADB 无法完成请求：{exc}") from exc
        if result.returncode:
            message = result.stderr.decode("utf-8", errors="replace").strip()
            raise DeviceError(message or f"ADB 返回 {result.returncode}")
        return result.stdout

    def _text(self, args: list[str], *, bound: bool = True) -> str:
        return self._run(args, bound=bound).decode("utf-8", errors="replace").strip()

    def devices(self) -> list[dict[str, str]]:
        rows = self._text(["devices", "-l"], bound=False).splitlines()
        return [
            {"serial": parts[0], "status": parts[1], "details": " ".join(parts[2:])}
            for row in rows[1:] if (parts := row.split()) and len(parts) >= 2
        ]

    def connected(self) -> bool:
        return any(row["serial"] == self.serial and row["status"] == "device" for row in self.devices())

    def info(self, package: str) -> dict:
        devices = self.devices()
        report: dict = {"serial": self.serial, "transports": devices, "connected": self.connected()}
        if not report["connected"]:
            return report
        for key, prop in (("android", "ro.build.version.release"), ("sdk", "ro.build.version.sdk"), ("model", "ro.product.model")):
            report[key] = self._text(["shell", "getprop", prop])
        report["display"] = self._text(["shell", "wm", "size"])
        report["density"] = self._text(["shell", "wm", "density"])
        packages = self._text(["shell", "pm", "list", "packages", "acefishing"])
        report["fishing_packages"] = [p.removeprefix("package:") for p in packages.splitlines() if p.startswith("package:")]
        report["target_installed"] = package in report["fishing_packages"]
        if report["target_installed"]:
            dump = self._text(["shell", "dumpsys", "package", package])
            report["game_version"] = next(iter(re.findall(r"versionName=([^\s]+)", dump)), "unknown")
        focus = self._text(["shell", "dumpsys", "window", "windows"])
        report["foreground"] = [line.strip() for line in focus.splitlines() if "mCurrentFocus" in line or "mFocusedApp" in line]
        return report

    def foreground_package(self) -> str | None:
        text = self._text(["shell", "dumpsys", "window", "windows"])
        for line in text.splitlines():
            if "mCurrentFocus=" in line:
                found = re.search(r"\s([\w.]+)/[\w.$]+", line)
                return found.group(1) if found else None
        return None

    def capture(self) -> Frame:
        started = time.monotonic()
        captured_at = datetime.now(timezone.utc).isoformat()
        png = self._run(["exec-out", "screencap", "-p"])
        received = time.monotonic()
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DeviceError("设备未返回有效 PNG 截图。")
        image = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise DeviceError("设备截图无法解码。")
        image.setflags(write=False)
        return Frame(image, png, started, received, time.monotonic(), self.serial, captured_at=captured_at)

    def _gesture(self, kind: str, x: int, y: int, end_x: int | None, end_y: int | None, duration_ms: int) -> None:
        """Internal output adapter. Call only through Controller, never from an AI provider."""
        if kind == "tap":
            args = ["shell", "input", "tap", str(x), str(y)]
        elif kind in ("swipe", "long_press"):
            args = ["shell", "input", "swipe", str(x), str(y), str(end_x if end_x is not None else x), str(end_y if end_y is not None else y), str(duration_ms)]
        else:
            raise ValueError("不支持的手势")
        self._run(args)
