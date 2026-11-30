# Changelog

All notable changes to OpenGear360 are documented in this file.

## [1.0.0] - 2026-11-30

### Added
- Complete architectural rebuild as the `opengear360` package (`src/opengear360/`).
- Modern PySide6 (Qt6) dark studio UI with 3-pane workspace:
  - Drag-and-drop photo/video queue with deduplication and keyboard removal.
  - Interactive 360° pan/tilt/zoom viewport, equirectangular seam view, and dual-fisheye source overlay.
  - Live calibration sliders for lens-2 `(yaw, pitch, roll)`, horizon leveling, FOV, radius scale, radial distortion `k1`, and lens center offsets.
  - Preset management (`Save Default`, `Reset`, `Import`, `Export`) using OS-standard user config directories.
- 3D RANSAC + Kabsch SVD auto-alignment (`find_misalignment`).
- 4-level Laplacian multi-band blending with horizontal circular wrap padding, plus smooth Hermite feather blending.
- Lens-to-lens exposure and white-balance gain compensation (with EMA smoothing for videos).
- MP4 dual-fisheye video stitching via FFmpeg preserving original audio and injecting `GSpherical` UUID metadata.
- Spec-compliant JPEG EXIF/GPano XMP and PNG `iTXt` XMP metadata injection.
- Headless `--cli` mode for scripted batch stitching.
- Automated `pytest` suite covering round-trip accuracy, 3D alignment recovery, metadata, video stitching, GUI smoke tests, and security/privacy checks.
- Cross-platform packaging and GitHub Actions CI/CD for Linux (AppImage, Flatpak, Arch PKGBUILD), macOS (`.dmg`), and Windows (`.exe`).
