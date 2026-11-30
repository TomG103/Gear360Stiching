"""Core stitching, calibration, camera detection, video, and metadata modules."""

from opengear360.core.calibration import CalibrationParams, CalibrationStore
from opengear360.core.camera_profiles import (
    PROFILES,
    CameraProfile,
    detect_camera_model,
    get_profile,
)
from opengear360.core.metadata import (
    inject_mp4_spherical_metadata,
    process_image_metadata,
)
from opengear360.core.stitcher import (
    AlignmentResult,
    Gear360Stitcher,
    load_dual_fisheye_image,
    save_stitched_image,
)
from opengear360.core.video import VideoStitcher, find_ffmpeg

__all__ = [
    "AlignmentResult",
    "CalibrationParams",
    "CalibrationStore",
    "CameraProfile",
    "Gear360Stitcher",
    "PROFILES",
    "VideoStitcher",
    "detect_camera_model",
    "find_ffmpeg",
    "get_profile",
    "inject_mp4_spherical_metadata",
    "load_dual_fisheye_image",
    "process_image_metadata",
    "save_stitched_image",
]
