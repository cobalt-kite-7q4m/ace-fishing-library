import json
import time

import cv2
import numpy as np
import pytest

from ace_lab.model import Detection, Frame, GameState, StateTracker
from ace_lab.vision import RuleEngine


def frame(image):
    now = time.monotonic()
    return Frame(image, b"", now, now, now, "test")


def engine(tmp_path, rules, resolution=None):
    path = tmp_path / "profile.json"
    path.write_text(json.dumps({"resolution": resolution, "rules": rules}), encoding="utf-8")
    return RuleEngine(path)


def color_rule(state="READY"):
    return {"state": state, "conditions": [{"type": "color", "roi": [0, 0, 1, 1], "rgb": [255, 0, 0], "tolerance": 10, "threshold": .95}]}


def test_color_is_rgb_not_bgr(tmp_path):
    image = np.full((20, 40, 3), [0, 0, 255], dtype=np.uint8)
    assert engine(tmp_path, [color_rule()]).classify(frame(image)).state == GameState.READY


def test_resolution_mismatch_fails_closed(tmp_path):
    image = np.full((20, 40, 3), [0, 0, 255], dtype=np.uint8)
    result = engine(tmp_path, [color_rule()], [1280, 720]).classify(frame(image))
    assert result.state == GameState.UNKNOWN


def test_conflicting_states_are_unknown(tmp_path):
    image = np.full((20, 40, 3), [0, 0, 255], dtype=np.uint8)
    result = engine(tmp_path, [color_rule(), color_rule("FIGHT")]).classify(frame(image))
    assert result.state == GameState.UNKNOWN


def test_empty_profile_is_never_a_game_state(tmp_path):
    assert engine(tmp_path, []).classify(frame(np.zeros((20, 40, 3), np.uint8))).state == GameState.UNKNOWN


def test_unknown_interrupts_consecutive_confirmation():
    tracker = StateTracker()
    ready = Detection(GameState.READY, 1, "ready")
    assert tracker.update(ready).state == GameState.UNKNOWN
    assert tracker.update(ready).state == GameState.READY
    assert tracker.update(Detection(GameState.UNKNOWN, 0, "bad")).state == GameState.UNKNOWN
    assert tracker.update(ready).state == GameState.UNKNOWN


def test_constant_color_template_is_rejected(tmp_path):
    image = np.full((4, 4, 3), [0, 0, 255], dtype=np.uint8)
    ok, png = cv2.imencode(".png", image)
    assert ok
    (tmp_path / "flat.png").write_bytes(png.tobytes())
    with pytest.raises(ValueError):
        engine(tmp_path, [{"state": "READY", "conditions": [{"type": "template", "roi": [0, 0, 1, 1], "path": "flat.png"}]}])


def test_template_matches_inside_roi(tmp_path):
    rng = np.random.default_rng(42)
    template = rng.integers(0, 255, (5, 5, 3), dtype=np.uint8)
    _, png = cv2.imencode(".png", template)
    (tmp_path / "anchor.png").write_bytes(png.tobytes())
    image = np.zeros((20, 40, 3), np.uint8)
    image[8:13, 15:20] = template
    detector = engine(tmp_path, [{"state": "RESULT", "conditions": [{"type": "template", "roi": [0, 0, 1, 1], "path": "anchor.png", "threshold": .99}]}])
    assert detector.classify(frame(image)).state == GameState.RESULT
