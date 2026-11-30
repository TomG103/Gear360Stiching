"""Background QThread worker for batch photo and video stitching."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import threading
import cv2
from PySide6.QtCore import QThread, Signal

from opengear360.cli import VIDEO_EXTENSIONS, resolve_output_path
from opengear360.core.calibration import CalibrationParams
from opengear360.core.camera_profiles import detect_camera_model
from opengear360.core.metadata import process_image_metadata
from opengear360.core.stitcher import (
    Gear360Stitcher,
    load_dual_fisheye_image,
    save_stitched_image,
)
from opengear360.core.video import VideoStitcher

logger = logging.getLogger(__name__)


@dataclass
class BatchJobConfig:
    files: list[Path]
    camera_selection: str  # "Auto-Detect" or explicit profile name
    calibration: CalibrationParams
    blend_mode: str
    exposure_compensation: bool
    scale_factor: float
    auto_align_per_item: bool
    output_dir: Path | None
    image_format: str  # "jpg" or "png"
    jpeg_quality: int
    video_crf: int
    overwrite: bool = False


class BatchWorker(QThread):
    """Processes queued photos and videos asynchronously with cooperative cancellation."""

    progress = Signal(int)
    log = Signal(str)
    itemStarted = Signal(int)
    itemFinished = Signal(int, bool, str)
    batchFinished = Signal(int, int, bool)  # succeeded, failed, cancelled

    def __init__(self, config: BatchJobConfig, parent=None) -> None:
        super().__init__(parent)
        self.config = config
        self._cancel_event = threading.Event()

    def cancel(self) -> None:
        self._cancel_event.set()

    def run(self) -> None:
        files = self.config.files
        total = len(files)
        succeeded = 0
        failed = 0
        cancelled = False

        stitcher = Gear360Stitcher(
            camera_model=(
                "Gear 360 (2017)"
                if self.config.camera_selection == "Auto-Detect"
                else self.config.camera_selection
            ),
            calibration=self.config.calibration,
            blend_mode=self.config.blend_mode,  # type: ignore[arg-type]
            exposure_compensation=self.config.exposure_compensation,
        )

        for idx, src in enumerate(files):
            if self._cancel_event.is_set():
                cancelled = True
                break

            self.itemStarted.emit(idx)
            self.log.emit(f"[{idx + 1}/{total}] Processing {src.name}...")

            try:
                is_video = src.suffix.lower() in VIDEO_EXTENSIONS
                if is_video:
                    self._process_video(idx, total, src, stitcher)
                else:
                    self._process_image(src, stitcher)
                succeeded += 1
                self.itemFinished.emit(idx, True, "Done")
            except InterruptedError:
                cancelled = True
                self.itemFinished.emit(idx, False, "Cancelled")
                self.log.emit(f"Cancelled during {src.name}.")
                break
            except Exception as exc:
                failed += 1
                logger.error("Error processing %s: %s", src, exc, exc_info=True)
                safe_msg = str(exc) if isinstance(exc, (ValueError, RuntimeError, FileNotFoundError)) else "Processing failed."
                self.itemFinished.emit(idx, False, "Failed")
                self.log.emit(f"Error ({src.name}): {safe_msg}")

            self.progress.emit(int(((idx + 1) / max(1, total)) * 100))

        self.batchFinished.emit(succeeded, failed, cancelled)

    def _resolve_camera(self, src: Path, w: int, h: int, stitcher: Gear360Stitcher) -> None:
        if self.config.camera_selection == "Auto-Detect":
            model = detect_camera_model(src, w, h)
        else:
            model = self.config.camera_selection
        stitcher.set_camera_model(model)
        stitcher.set_calibration(self.config.calibration)

    def _process_image(self, src: Path, stitcher: Gear360Stitcher) -> None:
        img = load_dual_fisheye_image(src)
        h, w = img.shape[:2]
        self._resolve_camera(src, w, h, stitcher)

        if self.config.auto_align_per_item:
            res = stitcher.find_misalignment(img)
            self.log.emit(f"  {res.message}")
            if res.success:
                calib = stitcher.calibration
                calib.yaw2 = res.yaw2
                calib.pitch2 = res.pitch2
                calib.roll2 = res.roll2
                stitcher.set_calibration(calib)

        out_w = max(64, int(round(w * self.config.scale_factor)) & ~1)
        out_h = max(32, (out_w // 2) & ~1)
        stitched = stitcher.stitch(img, out_width=out_w, out_height=out_h)

        target_ext = ".png" if self.config.image_format == "png" else ".jpg"
        out_path = resolve_output_path(
            src,
            self.config.output_dir,
            multi_file=True,
            target_ext=target_ext,
            overwrite=self.config.overwrite,
        )
        save_stitched_image(out_path, stitched, jpeg_quality=self.config.jpeg_quality)
        process_image_metadata(src, out_path, out_w, out_h)
        self.log.emit(f"  Saved {out_path.name} ({out_w}x{out_h})")

    def _process_video(self, idx: int, total: int, src: Path, stitcher: Gear360Stitcher) -> None:
        cap = cv2.VideoCapture(str(src))
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        self._resolve_camera(src, w, h, stitcher)

        out_path = resolve_output_path(
            src,
            self.config.output_dir,
            multi_file=True,
            target_ext=".mp4",
            overwrite=self.config.overwrite,
        )
        vstitcher = VideoStitcher(stitcher, crf=self.config.video_crf)

        def on_frame(cur: int, frame_total: int) -> None:
            frac = cur / max(1, frame_total)
            overall = int(((idx + frac) / max(1, total)) * 100)
            self.progress.emit(min(99, overall))

        vstitcher.stitch_video(
            src,
            out_path,
            scale_factor=self.config.scale_factor,
            auto_align_first_frame=self.config.auto_align_per_item,
            progress_callback=on_frame,
            log_callback=lambda msg: self.log.emit(f"  {msg}"),
            cancel_event=self._cancel_event,
        )
        self.log.emit(f"  Saved video {out_path.name}")
