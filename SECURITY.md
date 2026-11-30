# Security Policy

## Reporting a Vulnerability

If you discover a security issue in OpenGear360 (such as unsafe media parsing, path traversal, or memory exhaustion), please open a private security advisory on GitHub or report the issue without publishing exploit payloads publicly until a fix is released.

## Design Safeguards

- **File Size & Pixel Limits:** Dual-fisheye image loading enforces strict file size (`200 MB`) and decoded pixel count (`150 MP`) limits to mitigate decompression-bomb denial-of-service attacks.
- **No Shell Execution:** FFmpeg subprocess calls always pass argument arrays with `shell=False`.
- **Safe Output Paths:** Output path resolution never overwrites source input files and appends numeric suffixes if a destination already exists unless overwrite is explicitly requested.
- **Configuration Validation:** Calibration JSON files are validated for finite numeric types and clamped to safe physical bounds, using atomic temporary-file writes.
- **UI Sanitization:** Log output uses `QPlainTextEdit` to prevent HTML/rich-text injection from untrusted filenames.
