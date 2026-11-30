"""Tests for Samsung Gear 360 camera profile resolution and auto-detection."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import piexif
from PIL import Image

from opengear360.core.camera_profiles import detect_camera_model, get_profile


def test_detect_by_exif(tmp_path: Path) -> None:
    jpg_2017 = tmp_path / "r210.jpg"
    jpg_2016 = tmp_path / "c200.jpg"
    Image.fromarray(np.zeros((100, 200, 3), dtype=np.uint8)).save(jpg_2017, "JPEG")
    Image.fromarray(np.zeros((100, 200, 3), dtype=np.uint8)).save(jpg_2016, "JPEG")

    piexif.insert(piexif.dump({"0th": {piexif.ImageIFD.Model: b"SM-R210"}}), str(jpg_2017))
    piexif.insert(piexif.dump({"0th": {piexif.ImageIFD.Model: b"SM-C200"}}), str(jpg_2016))

    assert detect_camera_model(jpg_2017, 200, 100) == "Gear 360 (2017)"
    assert detect_camera_model(jpg_2016, 200, 100) == "Gear 360 (2016)"


def test_detect_by_resolution_heuristic() -> None:
    assert detect_camera_model(None, 7776, 3888) == "Gear 360 (2016)"
    assert detect_camera_model(None, 3840, 1920) == "Gear 360 (2016)"
    assert detect_camera_model(None, 5472, 2736) == "Gear 360 (2017)"
    assert detect_camera_model(None, 4096, 2048) == "Gear 360 (2017)"


def test_normalized_profile_scaling() -> None:
    p = get_profile("2017")
    cx1, cy1, cx2, cy2, r = p.resolve_geometry(5472, 2736)
    assert round(cx1) == 1368
    assert round(cy1) == 1368
    assert round(cx2) == 4104
    assert round(r) == 1350
