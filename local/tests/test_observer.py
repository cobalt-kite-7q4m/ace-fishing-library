from dataclasses import replace
import time

import cv2
import numpy as np

from ace_lab.adb import DeviceError
from ace_lab.config import load_config
from ace_lab.model import Frame
from ace_lab.runtime import Observer


def test_disconnect_then_recover_preserves_read_only_mode(tmp_path):
    from pathlib import Path
    config = load_config(Path(__file__).resolve().parents[1] / "config.toml")
    config = replace(config, artifacts=tmp_path, allow_input=True)
    observer = Observer(config)
    image = np.zeros((10, 20, 3), np.uint8)
    _, png = cv2.imencode(".png", image)
    class FakeClient:
        broken = True
        def foreground_package(self):
            if self.broken:
                raise DeviceError("offline")
            return config.package
        def capture(self):
            now = time.monotonic()
            return Frame(image, png.tobytes(), now, now, now, "test")
    observer.client = FakeClient()
    try:
        lost = observer.step()
        assert lost["state"] == "DISCONNECTED" and lost["frame_stale"]
        observer.client.broken = False
        recovered = observer.step()
        assert recovered["state"] == "UNKNOWN"
        assert not recovered["input_enabled"]
        assert not observer.controller.live
        assert (tmp_path / "latest.png").exists()
    finally:
        observer.log.close()
