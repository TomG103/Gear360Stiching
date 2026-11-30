"""High-accuracy dual-fisheye to equirectangular stitching and 3D auto-alignment."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
from pathlib import Path
from typing import Literal
import cv2
import numpy as np
from PIL import Image

from opengear360.core.calibration import CalibrationParams
from opengear360.core.camera_profiles import CameraProfile, get_profile

logger = logging.getLogger(__name__)

# Security limits to prevent DoS via oversized files or decompression bombs
MAX_IMAGE_FILE_BYTES = 200 * 1024 * 1024  # 200 MB
MAX_IMAGE_PIXELS = 150_000_000  # 150 MP

BlendMode = Literal["multiband", "feather"]
InterpMode = Literal["lanczos4", "cubic", "linear"]

_INTERP_MAP: dict[str, int] = {
    "lanczos4": cv2.INTER_LANCZOS4,
    "cubic": cv2.INTER_CUBIC,
    "linear": cv2.INTER_LINEAR,
}


@dataclass(frozen=True)
class AlignmentResult:
    """Outcome of 3D feature-based misalignment estimation."""

    success: bool
    yaw2: float
    pitch2: float
    roll2: float
    inliers: int
    mean_error_deg: float
    message: str


def rotation_matrix_deg(yaw_deg: float, pitch_deg: float, roll_deg: float) -> np.ndarray:
    """Build 3x3 rotation matrix R = R_yaw(Y) @ R_pitch(X) @ R_roll(Z) from degrees."""
    y = math.radians(yaw_deg)
    p = math.radians(pitch_deg)
    r = math.radians(roll_deg)

    cy, sy = math.cos(y), math.sin(y)
    cp, sp = math.cos(p), math.sin(p)
    cr, sr = math.cos(r), math.sin(r)

    r_yaw = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]], dtype=np.float64)
    r_pitch = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]], dtype=np.float64)
    r_roll = np.array([[cr, -sr, 0.0], [sr, cr, 0.0], [0.0, 0.0, 1.0]], dtype=np.float64)
    return r_yaw @ r_pitch @ r_roll


def decompose_rotation_deg(rot: np.ndarray) -> tuple[float, float, float]:
    """Decompose R = R_yaw @ R_pitch @ R_roll into (yaw, pitch, roll) in degrees."""
    sin_p = float(np.clip(-rot[1, 2], -1.0, 1.0))
    pitch = math.asin(sin_p)
    cos_p = math.cos(pitch)
    if abs(cos_p) > 1e-6:
        yaw = math.atan2(float(rot[0, 2]), float(rot[2, 2]))
        roll = math.atan2(float(rot[1, 0]), float(rot[1, 1]))
    else:
        yaw = math.atan2(float(-rot[2, 0]), float(rot[0, 0]))
        roll = 0.0
    return math.degrees(yaw), math.degrees(pitch), math.degrees(roll)


def _kabsch_so3(src_pts: np.ndarray, dst_pts: np.ndarray) -> np.ndarray:
    """Find optimal rotation R in SO(3) minimizing sum || R @ src_i - dst_i ||^2."""
    h = dst_pts.T @ src_pts
    u, _, vt = np.linalg.svd(h)
    det_sign = 1.0 if np.linalg.det(u @ vt) >= 0.0 else -1.0
    d = np.diag([1.0, 1.0, det_sign])
    return u @ d @ vt


def _equirect_uv_to_unit_sphere(u: np.ndarray, v: np.ndarray, width: int, height: int) -> np.ndarray:
    """Convert equirectangular pixel coordinates (u, v) to 3D unit vectors (N, 3)."""
    lon = ((u + 0.5) / float(width) - 0.5) * (2.0 * math.pi)
    lat = -((v + 0.5) / float(height) - 0.5) * math.pi
    cos_lat = np.cos(lat)
    x = cos_lat * np.sin(lon)
    y = np.sin(lat)
    z = cos_lat * np.cos(lon)
    return np.stack((x, y, z), axis=-1)


def load_dual_fisheye_image(file_path: str | Path) -> np.ndarray:
    """Safely validate and decode a dual-fisheye image into BGR uint8 ndarray."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path.name}")

    file_size = path.stat().st_size
    if file_size <= 0:
        raise ValueError(f"Empty image file: {path.name}")
    if file_size > MAX_IMAGE_FILE_BYTES:
        raise ValueError(
            f"File {path.name} exceeds maximum allowed size ({MAX_IMAGE_FILE_BYTES // (1024 * 1024)} MB)."
        )

    old_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        with Image.open(path) as probe:
            w, h = probe.size
            if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                raise ValueError(f"Image dimensions {w}x{h} exceed safety limit.")
    except Image.DecompressionBombError as exc:
        raise ValueError(f"Image {path.name} rejected as oversized decompression bomb.") from exc
    finally:
        Image.MAX_IMAGE_PIXELS = old_max

    raw_bytes = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    img = cv2.imdecode(raw_bytes, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Unable to decode image file: {path.name}")
    return img


def save_stitched_image(
    out_path: str | Path,
    image_bgr: np.ndarray,
    jpeg_quality: int = 95,
) -> None:
    """Safely encode and write a BGR uint8 image to disk (Unicode-path safe)."""
    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ext = path.suffix.lower()

    if ext in {".jpg", ".jpeg"}:
        quality = max(50, min(100, int(jpeg_quality)))
        ok, buf = cv2.imencode(".jpg", image_bgr, [cv2.IMWRITE_JPEG_QUALITY, quality])
    elif ext == ".png":
        ok, buf = cv2.imencode(".png", image_bgr, [cv2.IMWRITE_PNG_COMPRESSION, 4])
    elif ext == ".webp":
        quality = max(50, min(100, int(jpeg_quality)))
        ok, buf = cv2.imencode(".webp", image_bgr, [cv2.IMWRITE_WEBP_QUALITY, quality])
    else:
        ok, buf = cv2.imencode(".jpg", image_bgr, [cv2.IMWRITE_JPEG_QUALITY, 95])

    if not ok:
        raise RuntimeError(f"Failed to encode output image: {path.name}")
    path.write_bytes(buf.tobytes())


class Gear360Stitcher:
    """Dual-fisheye to equirectangular stitcher with multi-band blending and 3D alignment."""

    def __init__(
        self,
        camera_model: str = "Gear 360 (2017)",
        calibration: CalibrationParams | None = None,
        blend_mode: BlendMode = "multiband",
        exposure_compensation: bool = True,
        interpolation: InterpMode = "cubic",
    ) -> None:
        self.profile: CameraProfile = get_profile(camera_model)
        self.camera_model: str = self.profile.name
        self.calibration: CalibrationParams = (calibration or CalibrationParams()).clamped()
        self.blend_mode: BlendMode = blend_mode
        self.exposure_compensation: bool = exposure_compensation
        self.interpolation: InterpMode = interpolation if interpolation in _INTERP_MAP else "cubic"

        self._last_map_key: tuple[object, ...] | None = None
        self._map1_x: np.ndarray | None = None
        self._map1_y: np.ndarray | None = None
        self._map2_x: np.ndarray | None = None
        self._map2_y: np.ndarray | None = None
        self._map1_fixed_xy: np.ndarray | None = None
        self._map1_fixed_interp: np.ndarray | None = None
        self._map2_fixed_xy: np.ndarray | None = None
        self._map2_fixed_interp: np.ndarray | None = None

        self.mask1: np.ndarray | None = None
        self.mask2: np.ndarray | None = None
        self.blend_w1: np.ndarray | None = None
        self.blend_w2: np.ndarray | None = None
        self._out_width: int = self.profile.native_width
        self._out_height: int = self.profile.native_height

    def set_camera_model(self, camera_model: str) -> None:
        """Update camera profile and invalidate map cache if changed."""
        new_profile = get_profile(camera_model)
        if new_profile.name != self.profile.name:
            self.profile = new_profile
            self.camera_model = new_profile.name
            self._last_map_key = None

    def set_calibration(self, calibration: CalibrationParams) -> None:
        """Update optical calibration parameters (clamped)."""
        self.calibration = calibration.clamped()

    def update_maps(
        self,
        src_width: int,
        src_height: int,
        out_width: int | None = None,
        out_height: int | None = None,
    ) -> None:
        """Compute (or reuse cached) spherical remapping LUTs and smooth blend weights."""
        if out_width is None:
            out_width = src_width
        if out_height is None:
            out_height = max(2, out_width // 2)

        calib = self.calibration.clamped()
        cache_key = (
            self.profile.name,
            int(src_width),
            int(src_height),
            int(out_width),
            int(out_height),
            self.interpolation,
            calib.cache_key(),
        )
        if cache_key == self._last_map_key and self._map1_x is not None:
            return

        self._last_map_key = cache_key
        self._out_width = int(out_width)
        self._out_height = int(out_height)
        w = self._out_width
        h = self._out_height

        cx1, cy1, cx2, cy2, base_radius = self.profile.resolve_geometry(src_width, src_height)
        radius = base_radius * calib.radius_scale
        cx1 += calib.cx1_offset * base_radius
        cy1 += calib.cy1_offset * base_radius
        cx2 += calib.cx2_offset * base_radius
        cy2 += calib.cy2_offset * base_radius

        half_fov_rad = math.radians(calib.fov_deg * 0.5)
        k1 = calib.k1
        k1_norm = 1.0 + k1 if abs(1.0 + k1) > 1e-4 else 1.0

        # Build equirectangular ray grid at pixel centers
        u = np.arange(w, dtype=np.float32)
        v = np.arange(h, dtype=np.float32)
        lon = ((u + 0.5) / float(w) - 0.5) * (2.0 * np.pi)
        lat = -((v + 0.5) / float(h) - 0.5) * np.pi

        cos_lat = np.cos(lat)[:, None]
        sin_lat = np.sin(lat)[:, None]
        sin_lon = np.sin(lon)[None, :]
        cos_lon = np.cos(lon)[None, :]

        x_world = cos_lat * sin_lon
        y_world = np.broadcast_to(sin_lat, (h, w)).copy()
        z_world = cos_lat * cos_lon

        # Apply optional global horizon leveling
        if calib.horizon_yaw != 0.0 or calib.horizon_pitch != 0.0 or calib.horizon_roll != 0.0:
            r_horizon = rotation_matrix_deg(
                calib.horizon_yaw, calib.horizon_pitch, calib.horizon_roll
            ).astype(np.float32)
            pts_w = np.stack((x_world, y_world, z_world), axis=-1) @ r_horizon.T
            x_world = pts_w[..., 0]
            y_world = pts_w[..., 1]
            z_world = pts_w[..., 2]

        # Front lens (+Z)
        m1x, m1y, theta1, mask1 = self._project_hemisphere(
            x_world, y_world, z_world, cx1, cy1, radius, half_fov_rad, k1, k1_norm
        )

        # Back lens (-Z) with lens-2 misalignment rotation
        pts2_base = np.stack((-x_world, y_world, -z_world), axis=-1)
        if calib.yaw2 != 0.0 or calib.pitch2 != 0.0 or calib.roll2 != 0.0:
            r_lens2 = rotation_matrix_deg(calib.yaw2, calib.pitch2, calib.roll2).astype(np.float32)
            pts2_rot = pts2_base @ r_lens2.T
            x2, y2, z2 = pts2_rot[..., 0], pts2_rot[..., 1], pts2_rot[..., 2]
        else:
            x2, y2, z2 = pts2_base[..., 0], pts2_base[..., 1], pts2_base[..., 2]

        m2x, m2y, theta2, mask2 = self._project_hemisphere(
            x2, y2, z2, cx2, cy2, radius, half_fov_rad, k1, k1_norm
        )

        self._map1_x = m1x
        self._map1_y = m1y
        self._map2_x = m2x
        self._map2_y = m2y

        # Convert to fixed-point maps for fast linear/cubic remap
        if self.interpolation in {"linear", "cubic"}:
            self._map1_fixed_xy, self._map1_fixed_interp = cv2.convertMaps(
                m1x, m1y, cv2.CV_16SC2
            )
            self._map2_fixed_xy, self._map2_fixed_interp = cv2.convertMaps(
                m2x, m2y, cv2.CV_16SC2
            )
        else:
            self._map1_fixed_xy = None
            self._map1_fixed_interp = None
            self._map2_fixed_xy = None
            self._map2_fixed_interp = None

        self.mask1 = mask1
        self.mask2 = mask2

        # Vectorized smooth Hermite angular blending weights (pole-safe & seam-continuous)
        d1 = np.clip(half_fov_rad - theta1, 0.0, None)
        d2 = np.clip(half_fov_rad - theta2, 0.0, None)
        denom = d1 + d2
        t = np.where(denom > 1e-8, d1 / np.maximum(denom, 1e-8), 0.5)
        w1 = (t * t * (3.0 - 2.0 * t)).astype(np.float32)
        w1 = np.where(mask1 & (~mask2), 1.0, w1)
        w1 = np.where((~mask1) & mask2, 0.0, w1)
        w1 = np.where((~mask1) & (~mask2), 0.0, w1)

        w2 = np.where(mask1 | mask2, 1.0 - w1, 0.0).astype(np.float32)
        self.blend_w1 = w1[:, :, None]
        self.blend_w2 = w2[:, :, None]

    @staticmethod
    def _project_hemisphere(
        x: np.ndarray,
        y: np.ndarray,
        z: np.ndarray,
        cx: float,
        cy: float,
        radius: float,
        half_fov_rad: float,
        k1: float,
        k1_norm: float,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        theta = np.arccos(np.clip(z, -1.0, 1.0))
        mask = theta <= half_fov_rad
        u_t = theta / half_fov_rad
        if k1 != 0.0:
            r = radius * (u_t + k1 * (u_t ** 3)) / k1_norm
        else:
            r = radius * u_t

        rho = np.hypot(x, y)
        safe_rho = np.where(rho > 1e-6, rho, 1.0)
        ux = np.where(rho > 1e-6, x / safe_rho, 0.0)
        uy = np.where(rho > 1e-6, y / safe_rho, 0.0)

        map_x = np.where(mask, cx + r * ux, -1.0).astype(np.float32)
        map_y = np.where(mask, cy - r * uy, -1.0).astype(np.float32)
        return map_x, map_y, theta, mask

    def _remap_lens(self, image: np.ndarray, lens: int) -> np.ndarray:
        interp_flag = _INTERP_MAP[self.interpolation]
        if lens == 1:
            if self._map1_fixed_xy is not None:
                return cv2.remap(
                    image,
                    self._map1_fixed_xy,
                    self._map1_fixed_interp,
                    interp_flag,
                    borderMode=cv2.BORDER_CONSTANT,
                    borderValue=(0, 0, 0),
                )
            return cv2.remap(
                image,
                self._map1_x,
                self._map1_y,
                interp_flag,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0),
            )
        if self._map2_fixed_xy is not None:
            return cv2.remap(
                image,
                self._map2_fixed_xy,
                self._map2_fixed_interp,
                interp_flag,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=(0, 0, 0),
            )
        return cv2.remap(
            image,
            self._map2_x,
            self._map2_y,
            interp_flag,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0, 0, 0),
        )

    def estimate_exposure_gains(
        self, img1_f: np.ndarray, img2_f: np.ndarray
    ) -> tuple[np.ndarray, np.ndarray]:
        """Compute symmetric per-channel exposure gains (g1, g2) across the overlap zone."""
        w1 = self.blend_w1[:, :, 0]
        overlap = (w1 > 0.05) & (w1 < 0.95)
        valid = (
            overlap
            & (img1_f.min(axis=2) > 10.0)
            & (img1_f.max(axis=2) < 245.0)
            & (img2_f.min(axis=2) > 10.0)
            & (img2_f.max(axis=2) < 245.0)
        )
        if int(np.count_nonzero(valid)) < 100:
            ones = np.ones((1, 1, 3), dtype=np.float32)
            return ones, ones

        mean1 = img1_f[valid].mean(axis=0)
        mean2 = img2_f[valid].mean(axis=0)
        ratio = np.clip(mean2 / np.maximum(mean1, 1.0), 0.75, 1.35)
        g1 = np.sqrt(ratio).astype(np.float32).reshape(1, 1, 3)
        g2 = (1.0 / g1).astype(np.float32)
        return g1, g2

    @staticmethod
    def _multiband_blend(
        img1_f: np.ndarray, img2_f: np.ndarray, w1: np.ndarray, levels: int = 4
    ) -> np.ndarray:
        """Laplacian pyramid blend with horizontal circular wrap padding for seamless 360 edges."""
        h, width, _ = img1_f.shape
        pad = min(32, max(4, width // 4))

        p1 = cv2.copyMakeBorder(img1_f, 0, 0, pad, pad, cv2.BORDER_WRAP)
        p2 = cv2.copyMakeBorder(img2_f, 0, 0, pad, pad, cv2.BORDER_WRAP)
        pw = cv2.copyMakeBorder(w1[:, :, 0], 0, 0, pad, pad, cv2.BORDER_WRAP)

        g1: list[np.ndarray] = [p1]
        g2: list[np.ndarray] = [p2]
        gw: list[np.ndarray] = [pw[:, :, None]]

        for _ in range(levels - 1):
            ch, cw = g1[-1].shape[:2]
            if min(ch, cw) < 16:
                break
            g1.append(cv2.pyrDown(g1[-1]))
            g2.append(cv2.pyrDown(g2[-1]))
            down_w = cv2.pyrDown(gw[-1][:, :, 0])
            gw.append(down_w[:, :, None])

        num_levels = len(g1)
        l1: list[np.ndarray] = []
        l2: list[np.ndarray] = []
        for idx in range(num_levels - 1):
            th, tw = g1[idx].shape[:2]
            up1 = cv2.pyrUp(g1[idx + 1], dstsize=(tw, th))
            up2 = cv2.pyrUp(g2[idx + 1], dstsize=(tw, th))
            l1.append(g1[idx] - up1)
            l2.append(g2[idx] - up2)
        l1.append(g1[-1])
        l2.append(g2[-1])

        blended_pyr = [
            l1[idx] * gw[idx] + l2[idx] * (1.0 - gw[idx])
            for idx in range(num_levels)
        ]

        acc = blended_pyr[-1]
        for idx in range(num_levels - 2, -1, -1):
            th, tw = blended_pyr[idx].shape[:2]
            acc = cv2.pyrUp(acc, dstsize=(tw, th)) + blended_pyr[idx]

        cropped = acc[:, pad : pad + width, :]
        return np.clip(cropped, 0.0, 255.0).astype(np.uint8)

    def stitch(
        self,
        image: np.ndarray,
        out_width: int | None = None,
        out_height: int | None = None,
        external_gains: tuple[np.ndarray, np.ndarray] | None = None,
    ) -> np.ndarray:
        """Stitch a dual-fisheye BGR frame into an equirectangular BGR image."""
        src_h, src_w = image.shape[:2]
        if out_width is None:
            out_width = self._out_width
        if out_height is None:
            out_height = max(2, out_width // 2)

        self.update_maps(src_w, src_h, out_width=out_width, out_height=out_height)

        img1 = self._remap_lens(image, 1).astype(np.float32)
        img2 = self._remap_lens(image, 2).astype(np.float32)

        if external_gains is not None:
            g1, g2 = external_gains
            img1 = np.clip(img1 * g1, 0.0, 255.0)
            img2 = np.clip(img2 * g2, 0.0, 255.0)
        elif self.exposure_compensation:
            g1, g2 = self.estimate_exposure_gains(img1, img2)
            img1 = np.clip(img1 * g1, 0.0, 255.0)
            img2 = np.clip(img2 * g2, 0.0, 255.0)

        if self.blend_mode == "multiband":
            return self._multiband_blend(img1, img2, self.blend_w1)

        blended = img1 * self.blend_w1 + img2 * self.blend_w2
        return np.clip(blended, 0.0, 255.0).astype(np.uint8)

    def find_misalignment(self, image: np.ndarray) -> AlignmentResult:
        """Estimate lens 2 (yaw2, pitch2, roll2) misalignment using 3D RANSAC-Kabsch."""
        src_h, src_w = image.shape[:2]
        align_w, align_h = 1600, 800

        saved_calib = self.calibration
        saved_interp = self.interpolation
        try:
            zero_calib = CalibrationParams(
                yaw2=0.0,
                pitch2=0.0,
                roll2=0.0,
                fov_deg=saved_calib.fov_deg,
                radius_scale=saved_calib.radius_scale,
                k1=saved_calib.k1,
                cx1_offset=saved_calib.cx1_offset,
                cy1_offset=saved_calib.cy1_offset,
                cx2_offset=saved_calib.cx2_offset,
                cy2_offset=saved_calib.cy2_offset,
                horizon_yaw=0.0,
                horizon_pitch=0.0,
                horizon_roll=0.0,
            )
            self.calibration = zero_calib
            self.interpolation = "linear"
            self.update_maps(src_w, src_h, out_width=align_w, out_height=align_h)

            img1 = self._remap_lens(image, 1)
            img2 = self._remap_lens(image, 2)
            gray1 = cv2.cvtColor(img1, cv2.COLOR_BGR2GRAY)
            gray2 = cv2.cvtColor(img2, cv2.COLOR_BGR2GRAY)

            overlap_mask = ((self.mask1 & self.mask2).astype(np.uint8)) * 255
            # Dilate-erode slightly to ignore extreme outer edge distortions
            kernel = np.ones((5, 5), np.uint8)
            overlap_mask = cv2.erode(overlap_mask, kernel, iterations=1)

            kp1, kp2, good_matches = self._match_overlap_features(gray1, gray2, overlap_mask)
            if len(good_matches) < 12:
                return AlignmentResult(
                    success=False,
                    yaw2=saved_calib.yaw2,
                    pitch2=saved_calib.pitch2,
                    roll2=saved_calib.roll2,
                    inliers=len(good_matches),
                    mean_error_deg=0.0,
                    message="Not enough overlapping features detected for auto-alignment.",
                )

            pts1 = np.array([kp1[m.queryIdx].pt for m in good_matches], dtype=np.float64)
            pts2 = np.array([kp2[m.trainIdx].pt for m in good_matches], dtype=np.float64)

            p1_world = _equirect_uv_to_unit_sphere(pts1[:, 0], pts1[:, 1], align_w, align_h)
            p2_world = _equirect_uv_to_unit_sphere(pts2[:, 0], pts2[:, 1], align_w, align_h)

            # Transform to back-lens base frame: M_back = diag(-1, 1, -1)
            m_back = np.array([-1.0, 1.0, -1.0], dtype=np.float64)
            q1 = p1_world * m_back
            q2 = p2_world * m_back

            # Pre-filter extreme gross mismatches (> 25 deg apart)
            dots = np.clip(np.sum(q1 * q2, axis=1), -1.0, 1.0)
            angular_diff = np.degrees(np.arccos(dots))
            plausible = angular_diff <= 25.0
            q1 = q1[plausible]
            q2 = q2[plausible]

            if len(q1) < 12:
                return AlignmentResult(
                    success=False,
                    yaw2=saved_calib.yaw2,
                    pitch2=saved_calib.pitch2,
                    roll2=saved_calib.roll2,
                    inliers=len(q1),
                    mean_error_deg=0.0,
                    message="Too few plausible feature matches after geometric filtering.",
                )

            best_rot, inlier_mask, mean_err_deg = self._ransac_kabsch(q1, q2)
            inlier_count = int(np.count_nonzero(inlier_mask))
            if best_rot is None or inlier_count < 12:
                return AlignmentResult(
                    success=False,
                    yaw2=saved_calib.yaw2,
                    pitch2=saved_calib.pitch2,
                    roll2=saved_calib.roll2,
                    inliers=inlier_count,
                    mean_error_deg=mean_err_deg,
                    message=f"Auto-alignment failed to reach consensus ({inlier_count} inliers).",
                )

            yaw2_deg, pitch2_deg, roll2_deg = decompose_rotation_deg(best_rot)
            total_angle = math.degrees(
                math.acos(max(-1.0, min(1.0, (float(np.trace(best_rot)) - 1.0) * 0.5)))
            )
            if total_angle > 15.0:
                return AlignmentResult(
                    success=False,
                    yaw2=saved_calib.yaw2,
                    pitch2=saved_calib.pitch2,
                    roll2=saved_calib.roll2,
                    inliers=inlier_count,
                    mean_error_deg=mean_err_deg,
                    message=f"Rejected implausible alignment angle ({total_angle:.1f}° > 15°).",
                )

            return AlignmentResult(
                success=True,
                yaw2=round(yaw2_deg, 3),
                pitch2=round(pitch2_deg, 3),
                roll2=round(roll2_deg, 3),
                inliers=inlier_count,
                mean_error_deg=round(mean_err_deg, 3),
                message=(
                    f"Aligned: yaw={yaw2_deg:+.2f}°, pitch={pitch2_deg:+.2f}°, "
                    f"roll={roll2_deg:+.2f}° ({inlier_count} inliers, err={mean_err_deg:.2f}°)"
                ),
            )
        finally:
            self.calibration = saved_calib
            self.interpolation = saved_interp
            self._last_map_key = None

    @staticmethod
    def _match_overlap_features(
        gray1: np.ndarray, gray2: np.ndarray, overlap_mask: np.ndarray
    ) -> tuple[list[cv2.KeyPoint], list[cv2.KeyPoint], list[cv2.DMatch]]:
        """Detect and ratio-filter features in the equirectangular overlap mask."""
        detectors: list[tuple[object, int]] = []
        if hasattr(cv2, "AKAZE_create"):
            detectors.append((cv2.AKAZE_create(), cv2.NORM_HAMMING))
        if hasattr(cv2, "SIFT_create"):
            detectors.append((cv2.SIFT_create(nfeatures=2500), cv2.NORM_L2))
        if hasattr(cv2, "ORB_create"):
            detectors.append((cv2.ORB_create(nfeatures=3000), cv2.NORM_HAMMING))

        for detector, norm_type in detectors:
            kp1, des1 = detector.detectAndCompute(gray1, overlap_mask)
            kp2, des2 = detector.detectAndCompute(gray2, overlap_mask)
            if des1 is None or des2 is None or len(des1) < 12 or len(des2) < 12:
                continue
            bf = cv2.BFMatcher(norm_type, crossCheck=False)
            raw_matches = bf.knnMatch(des1, des2, k=2)
            good: list[cv2.DMatch] = []
            for pair in raw_matches:
                if len(pair) == 2:
                    m, n = pair
                    if m.distance < 0.75 * n.distance:
                        good.append(m)
            if len(good) >= 20:
                return list(kp1), list(kp2), good
        return [], [], []

    @staticmethod
    def _ransac_kabsch(
        q1: np.ndarray,
        q2: np.ndarray,
        max_iters: int = 400,
        threshold_deg: float = 1.5,
    ) -> tuple[np.ndarray | None, np.ndarray, float]:
        """Solve SO(3) rotation between 3D unit vector pairs using deterministic RANSAC."""
        n = len(q1)
        rng = np.random.default_rng(42)
        best_inliers = np.zeros(n, dtype=bool)
        best_count = 0
        best_rot: np.ndarray | None = None

        for _ in range(max_iters):
            idx = rng.choice(n, size=3, replace=False)
            rot = _kabsch_so3(q1[idx], q2[idx])
            pred = q1 @ rot.T
            dots = np.clip(np.sum(pred * q2, axis=1), -1.0, 1.0)
            err_deg = np.degrees(np.arccos(dots))
            inliers = err_deg <= threshold_deg
            count = int(np.count_nonzero(inliers))
            if count > best_count:
                best_count = count
                best_inliers = inliers
                best_rot = rot

        if best_rot is None or best_count < 6:
            return None, best_inliers, 0.0

        # Refit on all consensus inliers
        refined_rot = _kabsch_so3(q1[best_inliers], q2[best_inliers])
        pred = q1 @ refined_rot.T
        dots = np.clip(np.sum(pred * q2, axis=1), -1.0, 1.0)
        err_deg = np.degrees(np.arccos(dots))
        final_inliers = err_deg <= threshold_deg
        if int(np.count_nonzero(final_inliers)) >= 6:
            refined_rot = _kabsch_so3(q1[final_inliers], q2[final_inliers])
            pred = q1[final_inliers] @ refined_rot.T
            dots = np.clip(np.sum(pred * q2[final_inliers], axis=1), -1.0, 1.0)
            mean_err = float(np.degrees(np.arccos(dots)).mean())
            return refined_rot, final_inliers, mean_err

        mean_err = float(err_deg[best_inliers].mean())
        return best_rot, best_inliers, mean_err
