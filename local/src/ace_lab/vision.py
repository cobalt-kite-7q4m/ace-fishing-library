from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np

from .model import Detection, Frame, GameState


class RuleEngine:
    """Local ROI color/template detection. Scores are match scores, not probabilities."""

    def __init__(self, profile: Path):
        self.root = profile.parent
        self.profile = json.loads(profile.read_text(encoding="utf-8-sig"))
        self.rules = self.profile.get("rules", [])
        self.templates: dict[str, np.ndarray] = {}
        self._validate()

    def _validate(self) -> None:
        resolution = self.profile.get("resolution")
        if resolution is not None and (not isinstance(resolution, list) or len(resolution) != 2 or any(type(x) is not int or x < 1 for x in resolution)):
            raise ValueError("profile.resolution 必须为 [宽, 高]。")
        for rule in self.rules:
            if not rule.get("enabled", True):
                continue
            if GameState(rule["state"]) in (GameState.UNKNOWN, GameState.DISCONNECTED):
                raise ValueError("识别规则不能声明 UNKNOWN 或 DISCONNECTED。")
            if not rule.get("conditions"):
                raise ValueError("规则必须至少含有一个图像条件。")
            for item in rule["conditions"]:
                roi = item["roi"]
                if len(roi) != 4 or any(type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1 for v in roi) or roi[0] >= roi[2] or roi[1] >= roi[3]:
                    raise ValueError("ROI 必须为 0–1 范围的 [左, 上, 右, 下]。")
                if item["type"] == "color":
                    rgb = item["rgb"]
                    if len(rgb) != 3 or any(type(v) is not int or not 0 <= v <= 255 for v in rgb):
                        raise ValueError("RGB 必须含 3 个 0–255 整数。")
                    tolerance = item.get("tolerance", 20)
                    if type(tolerance) is not int or not 0 <= tolerance <= 255:
                        raise ValueError("颜色容差必须为 0–255。")
                elif item["type"] == "template":
                    path = (self.root / item["path"]).resolve()
                    raw = path.read_bytes()
                    template = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                    if template is None or float(template.var(axis=(0, 1)).max()) < .001:
                        raise ValueError("模板图无效或没有可区分的图像特征。")
                    self.templates[item["path"]] = template
                else:
                    raise ValueError("只支持 color 或 template 条件。")
                threshold = item.get("threshold", .95)
                if not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 < threshold <= 1:
                    raise ValueError("匹配阈值必须在 0–1 之间。")

    def classify(self, frame: Frame) -> Detection:
        resolution = self.profile.get("resolution")
        if resolution and resolution != [frame.width, frame.height]:
            return Detection(GameState.UNKNOWN, 0, "画面分辨率与标定配置不符")
        matched: list[tuple[dict, float]] = []
        for rule in self.rules:
            if not rule.get("enabled", True):
                continue
            scores: list[float] = []
            for item in rule["conditions"]:
                x0, y0, x1, y1 = item["roi"]
                patch = frame.image[int(y0 * frame.height):int(y1 * frame.height), int(x0 * frame.width):int(x1 * frame.width)]
                if not patch.size:
                    break
                if item["type"] == "color":
                    bgr = np.array(item["rgb"][::-1], dtype=np.int16)
                    mask = np.abs(patch.astype(np.int16) - bgr).max(axis=2) <= item.get("tolerance", 20)
                    score = float(mask.mean())
                else:
                    template = self.templates[item["path"]]
                    if patch.shape[0] < template.shape[0] or patch.shape[1] < template.shape[1]:
                        break
                    score = float(cv2.matchTemplate(patch, template, cv2.TM_CCOEFF_NORMED).max())
                if not math.isfinite(score) or score < item.get("threshold", .95):
                    break
                scores.append(score)
            else:
                matched.append((rule, min(scores)))
        states = {rule["state"] for rule, _ in matched}
        if len(states) > 1:
            return Detection(GameState.UNKNOWN, 0, "多个不同状态规则冲突")
        if not matched:
            return Detection(GameState.UNKNOWN, 0, "尚未标定游戏界面" if not self.rules else "无规则匹配")
        rule, score = max(matched, key=lambda pair: pair[1])
        return Detection(GameState(rule["state"]), score, rule.get("name", rule["state"]))
