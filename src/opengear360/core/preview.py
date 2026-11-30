"""Interactive 360° rectilinear viewport projection and calibration overlays."""

from __future__ import annotations

import math
import cv2
import numpy as np

from opengear360.core.calibration import CalibrationParams
from opengear360.core.camera_profiles import CameraProfile
from opengear360.core.stitcher import Gear360Stitcher, rotation_matrix_deg


def render_rectilinear_view(
    equirect_bgr: np.ndarray,
    yaw_deg: float = 0.0,
    pitch_deg: float = 0.0,
    fov_deg: float = 95.0,
    out_w: int = 800,
    out_h: int = 450,
) -> np.ndarray:
    """Project an equirectangular BGR image onto a rectilinear 360° camera viewport."""
    eq_h, eq_w = equirect_bgr.shape[:2]
    fov_deg = max(35.0, min(130.0, float(fov_deg)))
    pitch_deg = max(-89.0, min(89.0, float(pitch_deg)))

    f = 0.5 * out_w / math.tan(math.radians(fov_deg * 0.5))
    u = np.arange(out_w, dtype=np.float32) - (out_w - 1) * 0.5
    v = (out_h - 1) * 0.5 - np.arange(out_h, dtype=np.float32)

    gx, gy = np.meshgrid(u, v)
    gz = np.full_like(gx, f)
    norm = np.sqrt(gx * gx + gy * gy + gz * gz)
    dirs = np.stack((gx / norm, gy / norm, gz / norm), axis=-1)

    rot = rotation_matrix_deg(yaw_deg, pitch_deg, 0.0).astype(np.float32)
    world_dirs = dirs @ rot.T
    wx = world_dirs[..., 0]
    wy = world_dirs[..., 1]
    wz = world_dirs[..., 2]

    lon = np.arctan2(wx, wz)  # [-pi, pi]
    lat = np.arcsin(np.clip(wy, -1.0, 1.0))  # [-pi/2, pi/2]

    map_x = ((lon / (2.0 * math.pi) + 0.5) * eq_w - 0.5).astype(np.float32)
    map_y = ((-lat / math.pi + 0.5) * eq_h - 0.5).astype(np.float32)

    # Wrap horizontally across 360 degrees
    map_x = np.mod(map_x, float(eq_w)).astype(np.float32)
    map_y = np.clip(map_y, 0.0, float(eq_h - 1)).astype(np.float32)

    return cv2.remap(
        equirect_bgr,
        map_x,
        map_y,
        cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_WRAP,
    )


def draw_lens_overlay(
    dual_fisheye_bgr: np.ndarray,
    profile: CameraProfile,
    calibration: CalibrationParams,
) -> np.ndarray:
    """Draw lens boundary circles and optical center crosshairs on a dual-fisheye image."""
    vis = dual_fisheye_bgr.copy()
    h, w = vis.shape[:2]
    calib = calibration.clamped()
    cx1, cy1, cx2, cy2, base_r = profile.resolve_geometry(w, h)
    r = max(4, int(round(base_r * calib.radius_scale)))
    c1 = (int(round(cx1 + calib.cx1_offset * base_r)), int(round(cy1 + calib.cy1_offset * base_r)))
    c2 = (int(round(cx2 + calib.cx2_offset * base_r)), int(round(cy2 + calib.cy2_offset * base_r)))

    thickness = max(2, min(w, h) // 400)
    cross = max(10, r // 18)

    # Cyan for front lens, amber for back lens
    cyan = (230, 212, 45)
    amber = (36, 190, 251)

    cv2.circle(vis, c1, r, cyan, thickness, lineType=cv2.LINE_AA)
    cv2.line(vis, (c1[0] - cross, c1[1]), (c1[0] + cross, c1[1]), cyan, thickness, lineType=cv2.LINE_AA)
    cv2.line(vis, (c1[0], c1[1] - cross), (c1[0], c1[1] + cross), cyan, thickness, lineType=cv2.LINE_AA)

    cv2.circle(vis, c2, r, amber, thickness, lineType=cv2.LINE_AA)
    cv2.line(vis, (c2[0] - cross, c2[1]), (c2[0] + cross, c2[1]), amber, thickness, lineType=cv2.LINE_AA)
    cv2.line(vis, (c2[0], c2[1] - cross), (c2[0], c2[1] + cross), amber, thickness, lineType=cv2.LINE_AA)
    return vis


def draw_seam_overlay(equirect_bgr: np.ndarray, stitcher: Gear360Stitcher) -> np.ndarray:
    """Highlight overlap seam boundaries on an equirectangular image."""
    if stitcher.blend_w1 is None:
        return equirect_bgr
    vis = equirect_bgr.copy()
    w1 = stitcher.blend_w1[:, :, 0]
    if w1.shape[:2] != vis.shape[:2]:
        w1 = cv2.resize(w1, (vis.shape[1], vis.shape[0]), interpolation=cv2.INTER_NEAREST)

    center_seam = np.abs(w1 - 0.5) < 0.035
    vis[center_seam] = (
        0.45 * vis[center_seam] + 0.55 * np.array([212, 212, 45], dtype=np.float32)
    ).astype(np.uint8)
    return vis
