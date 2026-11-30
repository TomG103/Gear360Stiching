"""End-to-end tests for dual-fisheye MP4 video stitching with FFmpeg."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import cv2
import pytest

from opengear360.core.metadata import _GSPHERICAL_UUID
from opengear360.core.stitcher import Gear360Stitcher
from opengear360.core.video import VideoStitcher


def test_video_stitching_end_to_end(tmp_path: Path) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")

    src_mp4 = tmp_path / "dual_input.mp4"
    dst_mp4 = tmp_path / "stitched_output.mp4"

    # Generate a 1-second 640x320 dual-fisheye-like test MP4 with audio track
    subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f", "lavfi",
            "-i", "testsrc=size=640x320:rate=10",
            "-f", "lavfi",
            "-i", "sine=frequency=440:sample_rate=44100",
            "-t", "0.6",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            str(src_mp4),
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    stitcher = Gear360Stitcher("Gear 360 (2017)", blend_mode="feather")
    vstitcher = VideoStitcher(stitcher, ffmpeg_path=ffmpeg, crf=23, preset="ultrafast")
    progress_updates: list[tuple[int, int]] = []

    out = vstitcher.stitch_video(
        src_mp4,
        dst_mp4,
        scale_factor=0.5,
        progress_callback=lambda c, t: progress_updates.append((c, t)),
    )
    assert out == dst_mp4
    assert dst_mp4.is_file()
    assert len(progress_updates) >= 4
    assert _GSPHERICAL_UUID in dst_mp4.read_bytes()

    cap = cv2.VideoCapture(str(dst_mp4))
    assert cap.isOpened()
    assert int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) == 320
    assert int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) == 160
    cap.release()
