# OpenGear360

**OpenGear360** is a free, open-source desktop and CLI application for stitching dual-fisheye photos and MP4 videos from **Samsung Gear 360** cameras into standard **360° equirectangular** files with full spherical metadata.

Samsung officially discontinued the Gear 360 companion software and mobile apps, leaving otherwise great 360° hardware stranded. OpenGear360 replaces that workflow cleanly across **Linux (Arch/CachyOS, AppImage, Flatpak)**, **macOS**, and **Windows**.

---

## Key Features

- **Camera Profiles & Auto-Detection**
  - **Gear 360 (2017 / SM-R210)** — native `5472×2736` photos & `4096×2048` / `2880×1440` videos
  - **Gear 360 (2016 / SM-C200)** — native `7776×3888` photos & `3840×1920` videos
  - **Custom Dual-Fisheye** profile with tunable FOV, radius scale, radial distortion (`k1`), and per-lens center offsets
  - Automatic detection via EXIF `Model` tags and resolution heuristics
- **Accurate 3D Seam Alignment & Blending**
  - **3D RANSAC + Kabsch SVD Auto-Alignment** estimates back-lens `(yaw, pitch, roll)` in spherical 3D space
  - **4-Level Laplacian Multi-Band Blending** with circular horizontal wrap padding (eliminates the `±180°` wrap seam)
  - **Smooth Hermite Angular Feathering** option for fast video throughput
  - **Automatic Exposure & White-Balance Compensation** across front and back hemispheres (with EMA smoothing for video to prevent flicker)
  - **Global Horizon Leveling** (`Yaw`, `Pitch`, `Roll`)
- **Interactive 360° Preview Studio (PySide6 / Qt6)**
  - Real-time **360° Interactive** drag-to-pan & scroll-to-zoom rectilinear viewport
  - **Equirectangular** seam-overlay view and **Dual-Fisheye Source** lens-circle calibration view
  - Save, reset, import, and export JSON calibration presets (stored in standard per-user config directories)
- **Full 360° Metadata Injection**
  - **JPEG**: Copies source EXIF (resets `Orientation=1`, updates dimensions, drops un-stitched thumbnails) and injects clean `GPano` XMP (`UsePanoramaViewer=True`, `ProjectionType=equirectangular`)
  - **PNG**: Injects `GPano` XMP via `iTXt` chunk
  - **MP4 Video**: Stitches video streams via OpenCV + FFmpeg while preserving original audio, and injects a Google Spatial Media V1 `GSpherical` UUID atom (with `stco`/`co64` offset adjustment) for YouTube, VLC, and VR headsets
- **Batch Queue & Headless CLI**
  - Drag-and-drop folders or mixed photo/video batches with cooperative cancellation
  - Full `--cli` mode for automated scripting and headless servers

---

## Installation & Releases

Prebuilt packages are published on the GitHub **Releases** page:

| Platform | Package | Notes |
| --- | --- | --- |
| **Linux (Universal)** | `OpenGear360-1.0.0-linux-x86_64.AppImage` | `chmod +x` and run directly |
| **Linux (Flatpak)** | `OpenGear360-1.0.0-linux-x86_64.flatpak` | `flatpak install OpenGear360-*.flatpak` |
| **Arch Linux / CachyOS** | `packaging/linux/arch/PKGBUILD` | Build natively with `makepkg -si` |
| **macOS** | `OpenGear360-1.0.0-macos-arm64.dmg` | Drag `OpenGear360.app` to Applications |
| **Windows** | `OpenGear360-1.0.0-windows-x86_64.exe` | Portable standalone executable |

> **Video Stitching Note:** MP4 video stitching uses `ffmpeg`. On Linux/Arch install `ffmpeg` via your package manager; on macOS via `brew install ffmpeg`; on Windows ensure `ffmpeg.exe` is on your `PATH` (or placed alongside `OpenGear360.exe`). Photo stitching works out of the box with no external tools.

---

## Command-Line Usage

```bash
# Launch desktop GUI
opengear360

# Stitch a single photo with 3D auto-alignment
opengear360 --cli photo.jpg --auto-align

# Batch stitch a folder of photos and videos at 100% scale
opengear360 --cli ./Gear360_DCIM -o ./Stitched --blend multiband --scale 100

# Export PNG photos instead of JPEG
opengear360 --cli photo.jpg --format png
```

---

## Building From Source

### Requirements
- Python **3.10 – 3.13**
- `PySide6`, `opencv-python-headless`, `numpy`, `piexif`, `Pillow`
- Optional: `ffmpeg` on `PATH` for MP4 video stitching

```bash
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -e . --no-deps

# Run tests
QT_QPA_PLATFORM=offscreen pytest -v

# Launch app
python -m opengear360
```

### Packaging Scripts
- **Linux AppImage:** `./packaging/linux/build_appimage.sh`
- **Arch Linux Package:** `cd packaging/linux/arch && makepkg -si`
- **macOS `.dmg`:** `./packaging/macos/build_macos.sh`
- **Windows `.exe`:** `.\packaging\windows\build_windows.ps1`

---

## License

GNU General Public License v3.0 or later — see [LICENSE](LICENSE).
