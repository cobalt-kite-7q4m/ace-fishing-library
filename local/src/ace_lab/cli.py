from __future__ import annotations

import argparse
import importlib.metadata
import json
import math
from pathlib import Path
import sys
import time

import cv2
import numpy as np

from .adb import DeviceError
from .config import load_config
from .model import Frame
from .runtime import Observer, make_client
from .storage import atomic_write, write_json
from .vision import RuleEngine


def output(value) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def read_image(path: Path) -> Frame:
    png = path.read_bytes()
    image = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError("无法读取图片")
    image.setflags(write=False)
    now = time.monotonic()
    return Frame(image, png, now, now, now, "replay")


def parser() -> argparse.ArgumentParser:
    root = Path(__file__).resolve().parents[2]
    cli = argparse.ArgumentParser(description="Ace Fishing 本地观察与自动化基础架构")
    cli.add_argument("--config", type=Path, default=root / "config.toml")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("devices", help="列出设备；不自动选择或切换设备")
    commands.add_parser("doctor", help="检查设备、环境和游戏安装情况")
    snap = commands.add_parser("snapshot", help="截图一次，不执行任何触控")
    snap.add_argument("--output", type=Path)
    bench = commands.add_parser("benchmark", help="测量截图和解码耗时，不测触控延迟")
    bench.add_argument("--samples", type=int, default=20)
    bench.add_argument("--interval", type=float, default=.1)
    observe = commands.add_parser("observe", help="定时观察，保存状态和最新截图；只读")
    observe.add_argument("--seconds", type=float, default=60)
    observe.add_argument("--record", action="store_true", help="额外保存有限数量的帧用于离线研究")
    replay = commands.add_parser("replay", help="对已有截图离线运行识别规则")
    replay.add_argument("--image", type=Path, required=True)
    replay.add_argument("--profile", type=Path)
    sample = commands.add_parser("sample", help="从截图中读取局部 RGB，帮助后续标定")
    sample.add_argument("--image", type=Path, required=True)
    sample.add_argument("--x", type=float, required=True, help="横坐标比例 0–1")
    sample.add_argument("--y", type=float, required=True, help="纵坐标比例 0–1")
    sample.add_argument("--radius", type=int, default=2)
    return cli


def run(args) -> int:
    config = load_config(args.config)
    client = make_client(config)
    if args.command == "devices":
        output(client.devices())
    elif args.command == "doctor":
        report = client.info(config.package)
        report.update({
            "python": sys.version.split()[0], "python_executable": sys.executable,
            "packages": {name: importlib.metadata.version(name) for name in ("numpy", "opencv-python-headless", "acefishing-lab")},
            "profile": str(config.profile), "profile_rules": len(RuleEngine(config.profile).rules),
            "observation_only": True, "live_input_configured": config.allow_input,
            "note": "诊断和观察命令始终不触控；配置中的 allow_input 不会改变这一点。",
        })
        write_json(config.artifacts / "doctor.json", report)
        output(report)
        return 0 if report["connected"] else 2
    elif args.command == "snapshot":
        frame = client.capture()
        path = args.output or config.artifacts / "snapshot.png"
        atomic_write(path, frame.png)
        write_json(path.with_suffix(".json"), frame.metadata())
        output({"image": str(path.resolve()), **frame.metadata(), "input_enabled": False})
    elif args.command == "benchmark":
        if not 1 <= args.samples <= 1000 or not math.isfinite(args.interval) or args.interval < 0:
            raise ValueError("样本数必须为 1–1000，间隔必须是有限非负数。")
        rows, failures = [], []
        for index in range(args.samples):
            try:
                frame = client.capture()
                rows.append(frame.metadata())
            except DeviceError as exc:
                failures.append({"sample": index + 1, "error": str(exc)})
            if index + 1 < args.samples:
                time.sleep(args.interval)
        summary: dict = {
            "serial": config.serial, "attempted": args.samples,
            "successful": len(rows), "failures": failures, "samples": rows,
            "measurement": "ADB 截图请求至主机解码完成；不是设备到输入的闭环延迟，也不是游戏 FPS",
            "input_enabled": False,
        }
        if rows:
            summary["resolution"] = [rows[-1]["width"], rows[-1]["height"]]
            for field in ("transport_ms", "decode_ms", "capture_total_ms"):
                values = [row[field] for row in rows]
                summary[field] = {key: round(float(np.percentile(values, pct)), 2) for key, pct in (("p50", 50), ("p95", 95), ("p99", 99))}
        write_json(config.artifacts / "benchmark.json", summary)
        output({key: value for key, value in summary.items() if key != "samples"})
        return 0 if not failures else 2
    elif args.command == "observe":
        if not math.isfinite(args.seconds) or not 0 < args.seconds <= 86400:
            raise ValueError("观察时长必须为 0–86400 秒。")
        observer = Observer(config, record=args.record)
        def status(row):
            print(f"{row['state']:12} | {row.get('capture_total_ms', '-')} ms | {row['reason']}", flush=True)
        result = observer.run(args.seconds, callback=status)
        output(result)
        return 0 if result["failures"] == 0 else 2
    elif args.command == "replay":
        frame = read_image(args.image)
        detection = RuleEngine(args.profile or config.profile).classify(frame)
        output({"state": detection.state.value, "match_score": detection.confidence, "reason": detection.reason,
                "width": frame.width, "height": frame.height, "source": "offline", "input_enabled": False})
    elif args.command == "sample":
        if any(not math.isfinite(v) or not 0 <= v <= 1 for v in (args.x, args.y)) or not 0 <= args.radius <= 100:
            raise ValueError("坐标比例必须为 0–1，半径必须为 0–100。")
        frame = read_image(args.image)
        x, y = min(frame.width - 1, int(args.x * frame.width)), min(frame.height - 1, int(args.y * frame.height))
        radius = args.radius
        patch = frame.image[max(0, y-radius):y+radius+1, max(0, x-radius):x+radius+1]
        rgb = np.median(patch, axis=(0, 1))[::-1].astype(int).tolist()
        output({"pixel": [x, y], "median_rgb": rgb, "patch_size": list(patch.shape[:2])})
    return 0


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    try:
        return run(parser().parse_args(argv))
    except KeyboardInterrupt:
        print("已停止观察。", file=sys.stderr)
        return 130
    except (DeviceError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"无法完成：{exc}", file=sys.stderr)
        return 2
