"""Shared synthetic Gear 360 test fixtures and forward dual-fisheye renderer."""

from __future__ import annotations

import math
import cv2
import numpy as np
import pytest

from opengear360.core.camera_profiles import CameraProfile, PROFILE_2017
from opengear360.core.stitcher import rotation_matrix_deg


def make_textured_equirect(width: int = 1200, height: int = 600) -> np.ndarray:
    """Create a richly textured 360 equirectangular scene (for stitching & feature tests)."""
    rng = np.random.default_rng(12345)
    u = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    v = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]

    # Smooth sky-to-ground gradient + periodic sinusoids (seamless across lon=+-pi)
    b = 120.0 + 60.0 * np.cos(2.0 * np.pi * u) * np.sin(np.pi * v)
    g = 110.0 + 70.0 * np.sin(2.0 * np.pi * u) * np.sin(np.pi * v)
    r = np.broadcast_to(130.0 - 70.0 * np.cos(np.pi * v), (height, width))
    img = np.stack((b, g, r), axis=-1).clip(20, 235).astype(np.uint8)

    # Add crisp high-contrast circles & rectangles across the whole sphere (especially seam zones)
    for _ in range(280):
        cx = int(rng.integers(0, width))
        cy = int(rng.integers(int(height * 0.12), int(height * 0.88)))
        rad = int(rng.integers(6, 22))
        color = tuple(int(c) for c in rng.integers(30, 240, size=3))
        cv2.circle(img, (cx, cy), rad, color, -1, lineType=cv2.LINE_AA)
        # Wrap horizontally if near 0 or width
        if cx < rad + 4:
            cv2.circle(img, (cx + width, cy), rad, color, -1, lineType=cv2.LINE_AA)
        elif cx > width - rad - 4:
            cv2.circle(img, (cx - width, cy), rad, color, -1, lineType=cv2.LINE_AA)

    for _ in range(120):
        x1 = int(rng.integers(20, width - 40))
        y1 = int(rng.integers(int(height * 0.15), int(height * 0.85)))
        w = int(rng.integers(8, 28))
        h = int(rng.integers(8, 28))
        color = tuple(int(c) for c in rng.integers(20, 245, size=3))
        cv2.rectangle(img, (x1, y1), (x1 + w, y1 + h), color, 2, lineType=cv2.LINE_AA)

    return img


def forward_project_dual_fisheye(
    equirect_bgr: np.ndarray,
    src_w: int = 1600,
    src_h: int = 800,
    profile: CameraProfile = PROFILE_2017,
    fov_deg: float = 195.0,
    yaw2_deg: float = 0.0,
    pitch2_deg: float = 0.0,
    roll2_deg: float = 0.0,
    lens2_gain: float = 1.0,
) -> np.ndarray:
    """Render a synthetic dual-fisheye image from a ground-truth equirectangular panorama."""
    eq_h, eq_w = equirect_bgr.shape[:2]
    cx1, cy1, cx2, cy2, radius = profile.resolve_geometry(src_w, src_h)
    half_fov = math.radians(fov_deg * 0.5)

    fx = np.arange(src_w, dtype=np.float32)[None, :]
    fy = np.arange(src_h, dtype=np.float32)[:, None]

    out = np.zeros((src_h, src_w, 3), dtype=np.uint8)

    def render_circle(cx: float, cy: float, is_back: bool) -> tuple[np.ndarray, np.ndarray]:
        dx = fx - cx
        dy = cy - fy
        r = np.hypot(dx, dy)
        mask = r <= radius
        theta = (r / radius) * half_fov
        safe_r = np.where(r > 1e-6, r, 1.0)
        sin_t = np.sin(theta)
        qx = np.where(r > 1e-6, sin_t * (dx / safe_r), 0.0)
        qy = np.where(r > 1e-6, sin_t * (dy / safe_r), 0.0)
        qz = np.cos(theta)
        q = np.stack((qx, qy, qz), axis=-1)

        if is_back:
            rot = rotation_matrix_deg(yaw2_deg, pitch2_deg, roll2_deg).astype(np.float32)
            q_unrot = q @ rot  # inverse of R is R.T, row-vec * R == col-vec R.T @ q
            p_world = q_unrot * np.array([-1.0, 1.0, -1.0], dtype=np.float32)
        else:
            p_world = q

        lon = np.arctan2(p_world[..., 0], p_world[..., 2])
        lat = np.arcsin(np.clip(p_world[..., 1], -1.0, 1.0))
        mx = ((lon / (2.0 * math.pi) + 0.5) * eq_w - 0.5).astype(np.float32)
        my = ((-lat / math.pi + 0.5) * eq_h - 0.5).astype(np.float32)
        mx = np.mod(mx, float(eq_w)).astype(np.float32)
        my = np.clip(my, 0.0, float(eq_h - 1)).astype(np.float32)
        sampled = cv2.remap(equirect_bgr, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_WRAP)
        return sampled, mask

    s1, m1 = render_circle(cx1, cy1, is_back=False)
    s2, m2 = render_circle(cx2, cy2, is_back=True)

    out[m1] = s1[m1]
    if lens2_gain != 1.0:
        s2 = np.clip(s2.astype(np.float32) * lens2_gain, 0.0, 255.0).astype(np.uint8)
    out[m2] = s2[m2]
    return out


@pytest.fixture
def synthetic_equirect() -> np.ndarray:
    return make_textured_equirect(1200, 600)
