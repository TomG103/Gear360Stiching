"""Command-line interface for OpenGear360 batch photo and video stitching."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path
import sys
from typing import Sequence

from opengear360 import APP_NAME, __version__
from opengear360.core.calibration import CalibrationParams, CalibrationStore
from opengear360.core.camera_profiles import detect_camera_model, get_profile
from opengear360.core.metadata import process_image_metadata
from opengear360.core.stitcher import (
    Gear360Stitcher,
    load_dual_fisheye_image,
    save_stitched_image,
)
from opengear360.core.video import VideoStitcher

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS


def collect_media_files(inputs: Sequence[str]) -> list[Path]:
    """Expand input files and directories into a deduplicated list of supported media."""
    collected: list[Path] = []
    seen: set[Path] = set()
    for raw in inputs:
        path = Path(raw)
        if path.is_dir():
            for child in sorted(path.rglob("*")):
                if child.is_file() and child.suffix.lower() in SUPPORTED_EXTENSIONS:
                    resolved = child.resolve()
                    if resolved not in seen:
                        seen.add(resolved)
                        collected.append(child)
        elif path.is_file() and path.suffix.lower() in SUPPORTED_EXTENSIONS:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                collected.append(path)
    return collected


def resolve_output_path(
    src_path: Path,
    output_arg: Path | None,
    multi_file: bool,
    target_ext: str,
    overwrite: bool = False,
) -> Path:
    """Determine a safe non-clobbering output path for a photo or video."""
    stem_name = f"{src_path.stem}_stitched{target_ext}"
    if output_arg is None:
        candidate = src_path.parent / stem_name
    elif multi_file or output_arg.is_dir() or output_arg.suffix == "":
        output_arg.mkdir(parents=True, exist_ok=True)
        candidate = output_arg / stem_name
    else:
        output_arg.parent.mkdir(parents=True, exist_ok=True)
        candidate = output_arg

    # Never overwrite the source input file
    if candidate.resolve() == src_path.resolve():
        candidate = candidate.with_name(f"{candidate.stem}_out{candidate.suffix}")

    if not overwrite and candidate.exists():
        idx = 1
        while True:
            alt = candidate.with_name(f"{candidate.stem}_{idx}{candidate.suffix}")
            if not alt.exists() and alt.resolve() != src_path.resolve():
                candidate = alt
                break
            idx += 1

    return candidate


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="opengear360",
        description=f"{APP_NAME} {__version__} - Stitch Samsung Gear 360 dual-fisheye photos and videos.",
    )
    parser.add_argument(
        "--version",
        "-v",
        action="version",
        version=f"{APP_NAME} {__version__}",
    )
    parser.add_argument(
        "--cli",
        action="store_true",
        help="Run headless in CLI mode instead of launching the desktop GUI.",
    )
    parser.add_argument(
        "inputs",
        nargs="*",
        help="Input dual-fisheye image/video files or folders.",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help="Output file path (single file) or output directory.",
    )
    parser.add_argument(
        "--camera",
        choices=["auto", "2017", "2016", "custom"],
        default="auto",
        help="Camera profile (default: auto).",
    )
    parser.add_argument(
        "--scale",
        type=int,
        default=100,
        help="Output resolution scale percentage 10-100 (default: 100).",
    )
    parser.add_argument(
        "--blend",
        choices=["multiband", "feather"],
        default="multiband",
        help="Blending algorithm (default: multiband).",
    )
    parser.add_argument(
        "--auto-align",
        action="store_true",
        help="Run 3D feature-based alignment per file.",
    )
    parser.add_argument(
        "--no-exposure-comp",
        action="store_true",
        help="Disable automatic exposure/color balancing between lenses.",
    )
    parser.add_argument(
        "--format",
        choices=["jpg", "png"],
        default="jpg",
        help="Output image format for photos (default: jpg).",
    )
    parser.add_argument(
        "--jpeg-quality",
        type=int,
        default=95,
        help="JPEG output quality 50-100 (default: 95).",
    )
    parser.add_argument(
        "--video-crf",
        type=int,
        default=20,
        help="H.264 CRF quality for video output 14-32 (default: 20).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing output files instead of adding a numeric suffix.",
    )
    return parser


def run_cli(argv: Sequence[str] | None = None) -> int:
    """Execute CLI batch stitching and return POSIX exit status."""
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if not args.inputs:
        parser.print_help()
        return 1

    files = collect_media_files(args.inputs)
    if not files:
        print("Error: No supported photo (.jpg/.png/.webp) or video (.mp4/.mov) files found.", file=sys.stderr)
        return 1

    scale = max(10, min(100, int(args.scale))) / 100.0
    store = CalibrationStore()
    multi = len(files) > 1
    failures = 0

    for idx, src in enumerate(files, start=1):
        print(f"[{idx}/{len(files)}] Processing {src.name}...")
        try:
            is_video = src.suffix.lower() in VIDEO_EXTENSIONS
            if is_video:
                import cv2

                cap = cv2.VideoCapture(str(src))
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                cap.release()
                model_name = (
                    detect_camera_model(src, w, h)
                    if args.camera == "auto"
                    else get_profile(args.camera).name
                )
                calib = store.load(model_name)
                stitcher = Gear360Stitcher(
                    camera_model=model_name,
                    calibration=calib,
                    blend_mode=args.blend,
                    exposure_compensation=not args.no_exposure_comp,
                )
                out_path = resolve_output_path(src, args.output, multi, ".mp4", overwrite=args.overwrite)
                vstitcher = VideoStitcher(stitcher, crf=args.video_crf)
                vstitcher.stitch_video(
                    src,
                    out_path,
                    scale_factor=scale,
                    auto_align_first_frame=args.auto_align,
                    log_callback=lambda msg: print(f"  {msg}"),
                )
                print(f"  Saved video: {out_path}")
            else:
                img = load_dual_fisheye_image(src)
                h, w = img.shape[:2]
                model_name = (
                    detect_camera_model(src, w, h)
                    if args.camera == "auto"
                    else get_profile(args.camera).name
                )
                calib = store.load(model_name)
                stitcher = Gear360Stitcher(
                    camera_model=model_name,
                    calibration=calib,
                    blend_mode=args.blend,
                    exposure_compensation=not args.no_exposure_comp,
                )
                if args.auto_align:
                    res = stitcher.find_misalignment(img)
                    print(f"  {res.message}")
                    if res.success:
                        calib.yaw2 = res.yaw2
                        calib.pitch2 = res.pitch2
                        calib.roll2 = res.roll2
                        stitcher.set_calibration(calib)

                out_w = max(64, int(round(w * scale)) & ~1)
                out_h = max(32, (out_w // 2) & ~1)
                stitched = stitcher.stitch(img, out_width=out_w, out_height=out_h)

                target_ext = ".png" if args.format == "png" else ".jpg"
                out_path = resolve_output_path(src, args.output, multi, target_ext, overwrite=args.overwrite)
                save_stitched_image(out_path, stitched, jpeg_quality=args.jpeg_quality)
                process_image_metadata(src, out_path, out_w, out_h)
                print(f"  Saved image: {out_path}")
        except Exception as exc:
            failures += 1
            logging.error("Failed processing %s: %s", src.name, exc)

    return 1 if failures else 0
