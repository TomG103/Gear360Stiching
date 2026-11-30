"""Camera geometry profiles and automatic model detection for Samsung Gear 360."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import logging
import piexif

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraProfile:
    """Normalized dual-fisheye optical geometry profile.

    All center and radius values are normalized so a profile scales accurately
    across full-resolution photos, downscaled previews, and video streams.

    Attributes:
        name: Human-readable profile name.
        short_id: Short CLI identifier ("2017", "2016", "custom").
        native_width: Native dual-fisheye full-resolution photo width in pixels.
        native_height: Native dual-fisheye full-resolution photo height in pixels.
        cx1_norm: Front lens center X as a fraction of total image width.
        cy1_norm: Front lens center Y as a fraction of total image height.
        cx2_norm: Back lens center X as a fraction of total image width.
        cy2_norm: Back lens center Y as a fraction of total image height.
        radius_norm: Lens circle radius as a fraction of (src_height / 2).
        default_fov_deg: Nominal fisheye field-of-view in degrees.
        exif_models: Substrings in EXIF Model tag matching this camera.
    """

    name: str
    short_id: str
    native_width: int
    native_height: int
    cx1_norm: float = 0.25
    cy1_norm: float = 0.50
    cx2_norm: float = 0.75
    cy2_norm: float = 0.50
    radius_norm: float = 0.986842
    default_fov_deg: float = 195.0
    exif_models: tuple[str, ...] = ()

    def resolve_geometry(self, src_width: int, src_height: int) -> tuple[float, float, float, float, float]:
        """Compute pixel-space lens centers and radius for a given source frame size."""
        half_h = src_height * 0.5
        cx1 = src_width * self.cx1_norm
        cy1 = src_height * self.cy1_norm
        cx2 = src_width * self.cx2_norm
        cy2 = src_height * self.cy2_norm
        # Use half_h (or src_width / 4) to keep circular geometry consistent on 2:1 dual-fisheye frames
        radius = min(half_h, src_width * 0.25) * self.radius_norm
        return cx1, cy1, cx2, cy2, radius


PROFILE_2017 = CameraProfile(
    name="Gear 360 (2017)",
    short_id="2017",
    native_width=5472,
    native_height=2736,
    cx1_norm=0.25,
    cy1_norm=0.50,
    cx2_norm=0.75,
    cy2_norm=0.50,
    radius_norm=1350.0 / 1368.0,
    default_fov_deg=195.0,
    exif_models=("SM-R210", "Gear 360 (2017)"),
)

PROFILE_2016 = CameraProfile(
    name="Gear 360 (2016)",
    short_id="2016",
    native_width=7776,
    native_height=3888,
    cx1_norm=0.25,
    cy1_norm=0.50,
    cx2_norm=0.75,
    cy2_norm=0.50,
    radius_norm=1910.0 / 1944.0,
    default_fov_deg=195.0,
    exif_models=("SM-C200", "Gear 360"),
)

PROFILE_CUSTOM = CameraProfile(
    name="Custom Dual-Fisheye",
    short_id="custom",
    native_width=5472,
    native_height=2736,
    cx1_norm=0.25,
    cy1_norm=0.50,
    cx2_norm=0.75,
    cy2_norm=0.50,
    radius_norm=0.985,
    default_fov_deg=195.0,
    exif_models=(),
)

PROFILES: dict[str, CameraProfile] = {
    PROFILE_2017.name: PROFILE_2017,
    PROFILE_2016.name: PROFILE_2016,
    PROFILE_CUSTOM.name: PROFILE_CUSTOM,
}

SHORT_ID_TO_PROFILE: dict[str, str] = {
    "2017": PROFILE_2017.name,
    "2016": PROFILE_2016.name,
    "custom": PROFILE_CUSTOM.name,
}


def get_profile(camera_model: str) -> CameraProfile:
    """Look up a CameraProfile by display name or short id, defaulting to 2017."""
    if camera_model in PROFILES:
        return PROFILES[camera_model]
    key = camera_model.strip().lower()
    if key in SHORT_ID_TO_PROFILE:
        return PROFILES[SHORT_ID_TO_PROFILE[key]]
    return PROFILE_2017


def _read_exif_model(file_path: str | Path) -> str:
    """Safely extract the EXIF camera Model string from a JPEG file if available."""
    path = Path(file_path)
    if path.suffix.lower() not in {".jpg", ".jpeg"}:
        return ""
    try:
        exif_dict = piexif.load(str(path))
        raw_model = exif_dict.get("0th", {}).get(piexif.ImageIFD.Model, b"")
        if isinstance(raw_model, bytes):
            return raw_model.decode("utf-8", errors="ignore").strip("\x00 ").strip()
        return str(raw_model).strip()
    except Exception:
        return ""


def detect_camera_model(
    file_path: str | Path | None = None,
    width: int | None = None,
    height: int | None = None,
) -> str:
    """Detect whether media came from Gear 360 (2017) or Gear 360 (2016).

    Checks EXIF Model tags first (SM-R210 vs SM-C200), then falls back to
    known native photo/video resolutions.
    """
    if file_path is not None:
        exif_model = _read_exif_model(file_path)
        if exif_model:
            upper = exif_model.upper()
            if "SM-R210" in upper or "2017" in upper:
                return PROFILE_2017.name
            if "SM-C200" in upper or "GEAR 360" in upper:
                return PROFILE_2016.name

    if width is not None and height is not None:
        # 2016 SM-C200 native photo (7776x3888) and 4K video (3840x1920)
        if (width, height) in {(7776, 3888), (3840, 1920)}:
            return PROFILE_2016.name
        # 2017 SM-R210 native photo (5472x2736) and 4K/2.8K video (4096x2048, 2880x1440)
        if (width, height) in {(5472, 2736), (4096, 2048), (2880, 1440)}:
            return PROFILE_2017.name
        if width >= 7000:
            return PROFILE_2016.name

    return PROFILE_2017.name
