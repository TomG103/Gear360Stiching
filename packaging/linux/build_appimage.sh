#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSION="1.0.0"
ARCH="$(uname -m)"
APP_ID="io.github.opengear360.OpenGear360"

cd "$REPO_ROOT"

PYTHON_BIN="${PYTHON_BIN:-$REPO_ROOT/.venv/bin/python}"
PYINSTALLER_BIN="${PYINSTALLER_BIN:-$REPO_ROOT/.venv/bin/pyinstaller}"
if [[ ! -x "$PYINSTALLER_BIN" ]]; then
  PYINSTALLER_BIN="$(command -v pyinstaller)"
fi

echo "==> Building PyInstaller bundle..."
rm -rf "$REPO_ROOT/build/opengear360" "$REPO_ROOT/dist/OpenGear360" "$REPO_ROOT/AppDir"
"$PYINSTALLER_BIN" --noconfirm --clean "$REPO_ROOT/packaging/pyinstaller/opengear360.spec"

echo "==> Assembling AppDir..."
APPDIR="$REPO_ROOT/AppDir"
mkdir -p "$APPDIR/usr/bin" \
         "$APPDIR/usr/lib/opengear360" \
         "$APPDIR/usr/share/applications" \
         "$APPDIR/usr/share/metainfo" \
         "$APPDIR/usr/share/icons/hicolor/512x512/apps" \
         "$APPDIR/usr/share/icons/hicolor/scalable/apps"

cp -a "$REPO_ROOT/dist/OpenGear360/." "$APPDIR/usr/lib/opengear360/"
cat > "$APPDIR/usr/bin/OpenGear360" <<'EOF'
#!/usr/bin/env bash
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
exec "$HERE/usr/lib/opengear360/OpenGear360" "$@"
EOF
chmod +x "$APPDIR/usr/bin/OpenGear360"

cat > "$APPDIR/AppRun" <<'EOF'
#!/usr/bin/env bash
HERE="$(dirname "$(readlink -f "${0}")")"
export PATH="$HERE/usr/bin:$PATH"
exec "$HERE/usr/lib/opengear360/OpenGear360" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cp "$REPO_ROOT/packaging/linux/${APP_ID}.desktop" "$APPDIR/${APP_ID}.desktop"
cp "$REPO_ROOT/packaging/linux/${APP_ID}.desktop" "$APPDIR/usr/share/applications/${APP_ID}.desktop"
cp "$REPO_ROOT/packaging/linux/${APP_ID}.metainfo.xml" "$APPDIR/usr/share/metainfo/${APP_ID}.metainfo.xml"
cp "$REPO_ROOT/packaging/linux/${APP_ID}.metainfo.xml" "$APPDIR/usr/share/metainfo/${APP_ID}.appdata.xml"
cp "$REPO_ROOT/assets/icons/opengear360.png" "$APPDIR/${APP_ID}.png"
cp "$REPO_ROOT/assets/icons/opengear360.png" "$APPDIR/usr/share/icons/hicolor/512x512/apps/${APP_ID}.png"
cp "$REPO_ROOT/assets/icons/opengear360.svg" "$APPDIR/usr/share/icons/hicolor/scalable/apps/${APP_ID}.svg"

APPIMAGETOOL="${APPIMAGETOOL:-$(command -v appimagetool || true)}"
if [[ -z "$APPIMAGETOOL" && -x "/tmp/appimagetool" ]]; then
  APPIMAGETOOL="/tmp/appimagetool"
fi
if [[ -z "$APPIMAGETOOL" ]]; then
  echo "Error: appimagetool not found on PATH or at /tmp/appimagetool" >&2
  exit 1
fi

APPIMAGE_RUNTIME="${APPIMAGE_RUNTIME:-}"
if [[ -z "$APPIMAGE_RUNTIME" && -f "/tmp/runtime-x86_64" ]]; then
  APPIMAGE_RUNTIME="/tmp/runtime-x86_64"
fi

if command -v appstreamcli >/dev/null 2>&1; then
  echo "==> Validating AppStream metadata (offline)..."
  appstreamcli validate --no-net "$APPDIR/usr/share/metainfo/${APP_ID}.metainfo.xml"
fi

TOOL_ARGS=(--no-appstream)
if [[ -n "$APPIMAGE_RUNTIME" ]]; then
  TOOL_ARGS+=(--runtime-file "$APPIMAGE_RUNTIME")
fi

OUT_APPIMAGE="$REPO_ROOT/dist/OpenGear360-${VERSION}-linux-${ARCH}.AppImage"
rm -f "$OUT_APPIMAGE"

echo "==> Packaging AppImage: $OUT_APPIMAGE"
export ARCH
if "$APPIMAGETOOL" "${TOOL_ARGS[@]}" "$APPDIR" "$OUT_APPIMAGE" 2>/dev/null; then
  true
else
  echo "==> Retrying appimagetool with --appimage-extract-and-run (no FUSE)..."
  "$APPIMAGETOOL" --appimage-extract-and-run "${TOOL_ARGS[@]}" "$APPDIR" "$OUT_APPIMAGE"
fi

chmod +x "$OUT_APPIMAGE"
echo "==> AppImage ready: $OUT_APPIMAGE"
