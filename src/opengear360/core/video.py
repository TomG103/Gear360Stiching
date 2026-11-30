"""Dual-fisheye MP4 video stitching powered by OpenCV + FFmpeg."""

from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Callable
import cv2
import numpy as np

from opengear360.core.metadata import inject_mp4_spherical_metadata
from opengear360.core.stitcher import Gear360Stitcher

logger = logging.getLogger(__name__)

MAX_VIDEO_FILE_BYTES = 16 * 1024 * 1024 * 1024  # 16 GB


def find_ffmpeg(explicit_path: str | Path | None = None) -> str | None:
    """Locate a working ffmpeg binary (explicit path, bundled binary, or system PATH)."""
    candidates: list[Path] = []
    if explicit_path is not None:
        candidates.append(Path(explicit_path))

    exe_name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / exe_name)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / exe_name)

    for candidate in candidates:
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)

    which_path = shutil.which("ffmpeg")
    return which_path


class VideoStitcher:
    """Frame-by-frame dual-fisheye video stitcher piping BGR24 frames into FFmpeg."""

    def __init__(
        self,
        stitcher: Gear360Stitcher,
        ffmpeg_path: str | None = None,
        crf: int = 20,
        preset: str = "medium",
    ) -> None:
        self.stitcher = stitcher
        self.ffmpeg_path = ffmpeg_path or find_ffmpeg()
        self.crf = max(14, min(32, int(crf)))
        self.preset = preset

    def stitch_video(
        self,
        input_path: str | Path,
        output_path: str | Path,
        scale_factor: float = 1.0,
        auto_align_first_frame: bool = False,
        progress_callback: Callable[[int, int], None] | None = None,
        log_callback: Callable[[str], None] | None = None,
        cancel_event: threading.Event | None = None,
    ) -> Path:
        """Stitch a dual-fisheye MP4/MOV file to equirectangular MP4 with audio and 360 metadata."""
        if not self.ffmpeg_path:
            raise RuntimeError(
                "FFmpeg executable not found. Please install FFmpeg and ensure it is on PATH."
            )

        src = Path(input_path)
        dst = Path(output_path)
        if not src.is_file():
            raise FileNotFoundError(f"Input video not found: {src.name}")
        if src.stat().st_size > MAX_VIDEO_FILE_BYTES:
            raise ValueError(f"Video {src.name} exceeds 16 GB safety limit.")

        cap = cv2.VideoCapture(str(src))
        if not cap.isOpened():
            raise RuntimeError(f"Unable to open video stream: {src.name}")

        proc: subprocess.Popen[bytes] | None = None
        completed = False
        try:
            src_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
            src_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
            fps = float(cap.get(cv2.CAP_PROP_FPS)) or 30.0
            total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
            if src_w <= 0 or src_h <= 0:
                raise RuntimeError(f"Invalid video dimensions ({src_w}x{src_h}) in {src.name}")

            scale = max(0.1, min(1.0, float(scale_factor)))
            # H.264 requires even dimensions
            out_w = max(64, int(round(src_w * scale)) & ~1)
            out_h = max(32, (out_w // 2) & ~1)

            ok, first_frame = cap.read()
            if not ok or first_frame is None:
                raise RuntimeError(f"Failed to read first frame from {src.name}")

            if auto_align_first_frame:
                if log_callback:
                    log_callback("Running 3D auto-alignment on reference frame...")
                res = self.stitcher.find_misalignment(first_frame)
                if res.success:
                    calib = self.stitcher.calibration
                    calib.yaw2 = res.yaw2
                    calib.pitch2 = res.pitch2
                    calib.roll2 = res.roll2
                    self.stitcher.set_calibration(calib)
                if log_callback:
                    log_callback(res.message)

            self.stitcher.update_maps(src_w, src_h, out_width=out_w, out_height=out_h)

            dst.parent.mkdir(parents=True, exist_ok=True)
            cmd = [
                self.ffmpeg_path,
                "-y",
                "-f", "rawvideo",
                "-vcodec", "rawvideo",
                "-pix_fmt", "bgr24",
                "-s", f"{out_w}x{out_h}",
                "-r", f"{fps:.6f}",
                "-i", "pipe:0",
                "-i", str(src),
                "-map", "0:v:0",
                "-map", "1:a?",
                "-c:v", "libx264",
                "-crf", str(self.crf),
                "-preset", self.preset,
                "-pix_fmt", "yuv420p",
                "-c:a", "copy",
                "-movflags", "+faststart",
                str(dst),
            ]

            startupinfo = None
            if sys.platform == "win32":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                shell=False,
                startupinfo=startupinfo,
            )

            ema_gains: tuple[np.ndarray, np.ndarray] | None = None
            frame_idx = 0
            current_frame: np.ndarray | None = first_frame

            while current_frame is not None:
                if cancel_event is not None and cancel_event.is_set():
                    raise InterruptedError("Video stitching cancelled by user.")

                if self.stitcher.exposure_compensation:
                    # Recompute smoothed gains every 10 frames to prevent flicker
                    if ema_gains is None or (frame_idx % 10 == 0):
                        img1_f = self.stitcher._remap_lens(current_frame, 1).astype(np.float32)
                        img2_f = self.stitcher._remap_lens(current_frame, 2).astype(np.float32)
                        g1, g2 = self.stitcher.estimate_exposure_gains(img1_f, img2_f)
                        if ema_gains is None:
                            ema_gains = (g1, g2)
                        else:
                            alpha = 0.25
                            ema_gains = (
                                (1.0 - alpha) * ema_gains[0] + alpha * g1,
                                (1.0 - alpha) * ema_gains[1] + alpha * g2,
                            )
                    stitched = self.stitcher.stitch(
                        current_frame,
                        out_width=out_w,
                        out_height=out_h,
                        external_gains=ema_gains,
                    )
                else:
                    stitched = self.stitcher.stitch(
                        current_frame,
                        out_width=out_w,
                        out_height=out_h,
                    )

                assert proc.stdin is not None
                proc.stdin.write(stitched.tobytes())

                frame_idx += 1
                if progress_callback:
                    progress_callback(frame_idx, max(total_frames, frame_idx))

                ok, next_frame = cap.read()
                current_frame = next_frame if ok else None

            if proc.stdin:
                proc.stdin.close()
                proc.stdin = None

            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            ret = proc.wait()
            if ret != 0:
                err_tail = stderr_bytes.decode("utf-8", errors="replace")[-600:]
                logger.error("FFmpeg failed (code %d): %s", ret, err_tail)
                raise RuntimeError(f"FFmpeg encoding failed with exit code {ret}.")

            inject_mp4_spherical_metadata(dst)
            completed = True
            return dst
        finally:
            cap.release()
            if proc is not None:
                try:
                    if proc.stdin:
                        proc.stdin.close()
                except Exception:
                    pass
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
            if not completed and dst.exists():
                try:
                    dst.unlink()
                except OSError:
                    pass
