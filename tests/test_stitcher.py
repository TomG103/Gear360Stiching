"""Tests for dual-fisheye stitching, blending, exposure compensation, and 3D alignment."""

from __future__ import annotations

import numpy as np

from conftest import forward_project_dual_fisheye
from opengear360.core.calibration import CalibrationParams
from opengear360.core.stitcher import Gear360Stitcher


def test_roundtrip_stitch_accuracy_multiband_and_feather(synthetic_equirect: np.ndarray) -> None:
    dual = forward_project_dual_fisheye(synthetic_equirect, src_w=1600, src_h=800)

    for blend_mode in ("multiband", "feather"):
        stitcher = Gear360Stitcher(
            camera_model="Gear 360 (2017)",
            blend_mode=blend_mode,
            exposure_compensation=False,
        )
        stitched = stitcher.stitch(dual, out_width=1200, out_height=600)
        assert stitched.shape == synthetic_equirect.shape

        # Compare interior latitudes where resolution distortion is minimal
        mae = float(
            np.mean(
                np.abs(
                    stitched[40:-40].astype(np.float32)
                    - synthetic_equirect[40:-40].astype(np.float32)
                )
            )
        )
        assert mae < 12.0, f"High round-trip MAE ({mae:.2f}) in {blend_mode} mode"


def test_horizontal_wrap_seam_continuity(synthetic_equirect: np.ndarray) -> None:
    dual = forward_project_dual_fisheye(synthetic_equirect, src_w=1600, src_h=800)
    stitcher = Gear360Stitcher(camera_model="Gear 360 (2017)", blend_mode="multiband")
    stitched = stitcher.stitch(dual, out_width=1200, out_height=600)

    # Left column x=0 and right column x=W-1 represent adjacent longitudes across +-180 deg
    edge_diff = float(
        np.mean(np.abs(stitched[:, 0].astype(np.float32) - stitched[:, -1].astype(np.float32)))
    )
    assert edge_diff < 8.0


def test_odd_dimensions_multiband_blend(synthetic_equirect: np.ndarray) -> None:
    dual = forward_project_dual_fisheye(synthetic_equirect, src_w=1000, src_h=500)
    stitcher = Gear360Stitcher(camera_model="Gear 360 (2017)", blend_mode="multiband")
    stitched = stitcher.stitch(dual, out_width=642, out_height=321)
    assert stitched.shape == (321, 642, 3)


def test_exposure_compensation_balances_brightness() -> None:
    uniform_scene = np.full((600, 1200, 3), 160, dtype=np.uint8)
    dual = forward_project_dual_fisheye(
        uniform_scene, src_w=1200, src_h=600, lens2_gain=0.78
    )
    stitcher_off = Gear360Stitcher(
        camera_model="Gear 360 (2017)", blend_mode="feather", exposure_compensation=False
    )
    stitcher_on = Gear360Stitcher(
        camera_model="Gear 360 (2017)", blend_mode="feather", exposure_compensation=True
    )

    out_off = stitcher_off.stitch(dual, out_width=800, out_height=400)
    out_on = stitcher_on.stitch(dual, out_width=800, out_height=400)

    # Compare front center (x=400) vs back center (x=0) mean brightness
    front_mean_off = float(out_off[100:300, 360:440].mean())
    back_mean_off = float(out_off[100:300, 0:40].mean())
    front_mean_on = float(out_on[100:300, 360:440].mean())
    back_mean_on = float(out_on[100:300, 0:40].mean())

    assert abs(front_mean_on - back_mean_on) < 3.0
    assert abs(front_mean_on - back_mean_on) < abs(front_mean_off - back_mean_off)


def test_map_cache_reuses_arrays(synthetic_equirect: np.ndarray) -> None:
    dual = forward_project_dual_fisheye(synthetic_equirect, src_w=1200, src_h=600)
    stitcher = Gear360Stitcher(camera_model="Gear 360 (2017)")
    stitcher.stitch(dual, out_width=800, out_height=400)
    id_before = id(stitcher._map1_x)
    stitcher.stitch(dual, out_width=800, out_height=400)
    assert id(stitcher._map1_x) == id_before

    # Changing calibration invalidates cache
    stitcher.set_calibration(CalibrationParams(yaw2=1.5))
    stitcher.stitch(dual, out_width=800, out_height=400)
    assert id(stitcher._map1_x) != id_before


def test_3d_kabsch_auto_alignment_recovery(synthetic_equirect: np.ndarray) -> None:
    true_yaw, true_pitch, true_roll = 3.0, -2.0, 1.5
    dual_misaligned = forward_project_dual_fisheye(
        synthetic_equirect,
        src_w=2048,
        src_h=1024,
        yaw2_deg=true_yaw,
        pitch2_deg=true_pitch,
        roll2_deg=true_roll,
    )

    stitcher = Gear360Stitcher(camera_model="Gear 360 (2017)")
    result = stitcher.find_misalignment(dual_misaligned)
    assert result.success, result.message
    assert result.inliers >= 12
    assert abs(result.yaw2 - true_yaw) < 0.6, f"yaw2={result.yaw2} vs {true_yaw}"
    assert abs(result.pitch2 - true_pitch) < 0.6, f"pitch2={result.pitch2} vs {true_pitch}"
    assert abs(result.roll2 - true_roll) < 0.6, f"roll2={result.roll2} vs {true_roll}"
