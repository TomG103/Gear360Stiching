"""Tests for calibration validation, clamping, storage, and presets."""

from __future__ import annotations

import math
from pathlib import Path

from opengear360.core.calibration import CalibrationParams, CalibrationStore


def test_calibration_clamping_and_nan_rejection() -> None:
    params = CalibrationParams.from_dict(
        {
            "yaw2": 999.0,
            "pitch2": -999.0,
            "roll2": float("nan"),
            "fov_deg": "malicious",  # type: ignore[dict-item]
            "radius_scale": True,  # type: ignore[dict-item]
            "k1": float("inf"),
        }
    )
    assert params.yaw2 == 20.0
    assert params.pitch2 == -20.0
    assert params.roll2 == 0.0
    assert params.fov_deg == 195.0
    assert params.radius_scale == 1.0
    assert math.isfinite(params.k1) and params.k1 == 0.0


def test_calibration_store_roundtrip_and_corrupt_recovery(tmp_path: Path) -> None:
    store_path = tmp_path / "calibration.json"
    store = CalibrationStore(store_path)

    # Defaults when missing
    assert store.load("Gear 360 (2017)") == CalibrationParams()

    custom = CalibrationParams(yaw2=1.25, pitch2=-0.75, roll2=0.5, horizon_roll=3.0)
    store.save("Gear 360 (2017)", custom)
    loaded = store.load("Gear 360 (2017)")
    assert loaded == custom

    # Preset export / import
    preset_path = tmp_path / "preset.json"
    CalibrationStore.export_preset(custom, preset_path)
    imported = CalibrationStore.import_preset(preset_path)
    assert imported == custom

    # Corrupt file falls back gracefully
    store_path.write_text("{corrupt json", encoding="utf-8")
    assert store.load("Gear 360 (2017)") == CalibrationParams()
