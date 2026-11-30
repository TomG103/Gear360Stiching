"""Tests for JPEG EXIF/GPano XMP, PNG iTXt XMP, and MP4 GSpherical UUID metadata."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import numpy as np
import piexif
from PIL import Image
import cv2
import pytest

from opengear360.core.metadata import (
    _GSPHERICAL_UUID,
    inject_mp4_spherical_metadata,
    process_image_metadata,
)


def test_jpeg_exif_and_gpano_xmp_injection(tmp_path: Path) -> None:
    src = tmp_path / "src.jpg"
    dst = tmp_path / "dst.jpg"

    arr = np.full((200, 400, 3), 120, dtype=np.uint8)
    Image.fromarray(arr).save(src, "JPEG")
    exif = {
        "0th": {
            piexif.ImageIFD.Model: b"SM-R210",
            piexif.ImageIFD.Orientation: 6,
        },
        "Exif": {
            piexif.ExifIFD.PixelXDimension: 5472,
            piexif.ExifIFD.PixelYDimension: 2736,
        },
    }
    piexif.insert(piexif.dump(exif), str(src))

    Image.fromarray(np.full((400, 800, 3), 90, dtype=np.uint8)).save(dst, "JPEG")
    ok = process_image_metadata(src, dst, 800, 400)
    assert ok

    # Run a second time to verify no duplicate XMP APP1 segments
    ok2 = process_image_metadata(src, dst, 800, 400)
    assert ok2

    raw = dst.read_bytes()
    assert raw.count(b"http://ns.adobe.com/xap/1.0/\x00") == 1
    assert b'GPano:ProjectionType="equirectangular"' in raw
    assert b'GPano:FullPanoWidthPixels="800"' in raw
    assert b'GPano:FullPanoHeightPixels="400"' in raw

    loaded_exif = piexif.load(str(dst))
    assert loaded_exif["0th"][piexif.ImageIFD.Model] == b"SM-R210"
    assert loaded_exif["0th"][piexif.ImageIFD.Orientation] == 1
    assert loaded_exif["Exif"][piexif.ExifIFD.PixelXDimension] == 800
    assert loaded_exif["Exif"][piexif.ExifIFD.PixelYDimension] == 400

    # Must remain cleanly decodable
    with Image.open(dst) as im:
        assert im.size == (800, 400)


def test_png_itxt_xmp_injection(tmp_path: Path) -> None:
    src = tmp_path / "src.png"
    dst = tmp_path / "dst.png"
    Image.fromarray(np.zeros((100, 200, 3), dtype=np.uint8)).save(src, "PNG")
    Image.fromarray(np.zeros((200, 400, 3), dtype=np.uint8)).save(dst, "PNG")

    assert process_image_metadata(src, dst, 400, 200)
    assert process_image_metadata(src, dst, 400, 200)

    raw = dst.read_bytes()
    assert raw.count(b"XML:com.adobe.xmp\x00") == 1
    assert b'GPano:ProjectionType="equirectangular"' in raw

    with Image.open(dst) as im:
        assert im.size == (400, 200)


@pytest.mark.parametrize("faststart", [True, False])
def test_mp4_gspherical_injection(tmp_path: Path, faststart: bool) -> None:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        pytest.skip("ffmpeg not installed")

    mp4_path = tmp_path / f"sample_{faststart}.mp4"
    movflags = ["-movflags", "+faststart"] if faststart else []
    cmd = [
        ffmpeg,
        "-y",
        "-f", "lavfi",
        "-i", "testsrc=size=320x160:rate=10",
        "-t", "0.5",
        "-c:v", "libx264",
        "-pix_fmt", "yuv420p",
        *movflags,
        str(mp4_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    assert inject_mp4_spherical_metadata(mp4_path)
    # Idempotency check
    assert inject_mp4_spherical_metadata(mp4_path)

    raw = mp4_path.read_bytes()
    assert raw.count(_GSPHERICAL_UUID) == 1
    assert b"<GSpherical:ProjectionType>equirectangular</GSpherical:ProjectionType>" in raw

    # Verify video still decodes cleanly after stco/co64 offset updates
    cap = cv2.VideoCapture(str(mp4_path))
    assert cap.isOpened()
    frames = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            break
        assert frame.shape == (160, 320, 3)
        frames += 1
    cap.release()
    assert frames >= 4
