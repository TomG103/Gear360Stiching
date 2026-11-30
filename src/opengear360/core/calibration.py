"""Calibration parameters and platform-standard persistent storage."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import json
import logging
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import Any

from opengear360 import APP_NAME

logger = logging.getLogger(__name__)

# Parameter bounds (angles in degrees, offsets as fraction of lens radius)
BOUNDS: dict[str, tuple[float, float]] = {
    "yaw2": (-20.0, 20.0),
    "pitch2": (-20.0, 20.0),
    "roll2": (-20.0, 20.0),
    "fov_deg": (175.0, 220.0),
    "radius_scale": (0.85, 1.15),
    "k1": (-0.25, 0.25),
    "cx1_offset": (-0.1, 0.1),
    "cy1_offset": (-0.1, 0.1),
    "cx2_offset": (-0.1, 0.1),
    "cy2_offset": (-0.1, 0.1),
    "horizon_yaw": (-180.0, 180.0),
    "horizon_pitch": (-90.0, 90.0),
    "horizon_roll": (-90.0, 90.0),
}


def _clamp_finite(value: Any, default: float, low: float, high: float) -> float:
    """Validate finite numeric input and clamp to [low, high]."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return default
    fval = float(value)
    if not math.isfinite(fval):
        return default
    return max(low, min(high, fval))


@dataclass
class CalibrationParams:
    """Optical and alignment calibration parameters for dual-fisheye stitching.

    All angular quantities are expressed in degrees.
    """

    yaw2: float = 0.0
    pitch2: float = 0.0
    roll2: float = 0.0
    fov_deg: float = 195.0
    radius_scale: float = 1.0
    k1: float = 0.0
    cx1_offset: float = 0.0
    cy1_offset: float = 0.0
    cx2_offset: float = 0.0
    cy2_offset: float = 0.0
    horizon_yaw: float = 0.0
    horizon_pitch: float = 0.0
    horizon_roll: float = 0.0

    def clamped(self) -> CalibrationParams:
        """Return a sanitized copy with all fields validated and clamped."""
        defaults = CalibrationParams()
        kwargs: dict[str, float] = {}
        for field_name, (low, high) in BOUNDS.items():
            kwargs[field_name] = _clamp_finite(
                getattr(self, field_name),
                getattr(defaults, field_name),
                low,
                high,
            )
        return CalibrationParams(**kwargs)

    def to_dict(self) -> dict[str, float]:
        """Serialize sanitized parameters to a JSON-compatible dictionary."""
        return asdict(self.clamped())

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> CalibrationParams:
        """Deserialize parameters from a mapping with strict type and range checks."""
        if not isinstance(data, dict):
            return cls()
        defaults = cls()
        kwargs: dict[str, float] = {}
        for field_name, (low, high) in BOUNDS.items():
            kwargs[field_name] = _clamp_finite(
                data.get(field_name, getattr(defaults, field_name)),
                getattr(defaults, field_name),
                low,
                high,
            )
        return cls(**kwargs)

    def cache_key(self) -> tuple[float, ...]:
        """Return an exact hashable tuple representing all optical parameters."""
        c = self.clamped()
        return (
            round(c.yaw2, 6),
            round(c.pitch2, 6),
            round(c.roll2, 6),
            round(c.fov_deg, 6),
            round(c.radius_scale, 6),
            round(c.k1, 6),
            round(c.cx1_offset, 6),
            round(c.cy1_offset, 6),
            round(c.cx2_offset, 6),
            round(c.cy2_offset, 6),
            round(c.horizon_yaw, 6),
            round(c.horizon_pitch, 6),
            round(c.horizon_roll, 6),
        )


def get_config_dir() -> Path:
    """Return the platform-standard per-user configuration directory."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA")
        root = Path(base) if base else Path.home() / "AppData" / "Roaming"
        return root / APP_NAME
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / APP_NAME
    xdg = os.environ.get("XDG_CONFIG_HOME")
    root = Path(xdg) if xdg else Path.home() / ".config"
    return root / "opengear360"


class CalibrationStore:
    """Persistent JSON calibration store per camera profile."""

    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path is not None else get_config_dir() / "calibration.json"

    def _read_all(self) -> dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            logger.warning("Failed to read calibration store %s: %s", self.path, exc)
            return {}

    def _write_all(self, data: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(
            prefix=".calib_",
            suffix=".tmp",
            dir=str(self.path.parent),
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, sort_keys=True)
                fh.write("\n")
            os.replace(tmp_name, self.path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    def load(self, camera_model: str) -> CalibrationParams:
        """Load calibration for the given camera model, returning defaults if absent."""
        all_data = self._read_all()
        entry = all_data.get(camera_model)
        if isinstance(entry, dict):
            return CalibrationParams.from_dict(entry)
        return CalibrationParams()

    def save(self, camera_model: str, params: CalibrationParams) -> None:
        """Persist calibration for the given camera model atomically."""
        all_data = self._read_all()
        all_data[camera_model] = params.to_dict()
        self._write_all(all_data)

    def reset(self, camera_model: str) -> CalibrationParams:
        """Reset calibration for a camera model back to defaults."""
        default_params = CalibrationParams()
        self.save(camera_model, default_params)
        return default_params

    @staticmethod
    def export_preset(params: CalibrationParams, preset_path: Path | str) -> None:
        """Export calibration preset to a standalone JSON file."""
        target = Path(preset_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "format": "opengear360-calibration-v1",
            "params": params.to_dict(),
        }
        with target.open("w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")

    @staticmethod
    def import_preset(preset_path: Path | str) -> CalibrationParams:
        """Import calibration preset from a JSON file."""
        source = Path(preset_path)
        with source.open("r", encoding="utf-8") as fh:
            payload = json.load(fh)
        if not isinstance(payload, dict):
            raise ValueError("Invalid calibration preset format.")
        params_dict = payload.get("params", payload)
        if not isinstance(params_dict, dict):
            raise ValueError("Invalid calibration preset parameters.")
        return CalibrationParams.from_dict(params_dict)
