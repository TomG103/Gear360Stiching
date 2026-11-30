#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
VERSION="1.0.0"
ARCH="$(uname -m)"

cd "$REPO_ROOT"

if command -v sips >/dev/null 2>&1 && command -v iconutil >/dev/null 2>&1; then
  ICONSET="$REPO_ROOT/build/OpenGear360.iconset"
  rm -rf "$ICONSET"
  mkdir -p "$ICONSET"
  SRC_PNG="$REPO_ROOT/assets/icons/opengear360.png"
  for sz in 16 32 128 256 512; do
    sips -z "$sz" "$sz" "$SRC_PNG" --out "$ICONSET/icon_${sz}x${sz}.png" >/dev/null
    sz2=$((sz * 2))
    if [[ "$sz2" -le 512 ]]; then
      sips -z "$sz2" "$sz2" "$SRC_PNG" --out "$ICONSET/icon_${sz}x${sz}@2x.png" >/dev/null
    fi
  done
  iconutil -c icns "$ICONSET" -o "$REPO_ROOT/assets/icons/opengear360.icns"
fi

pyinstaller --noconfirm --clean "$REPO_ROOT/packaging/pyinstaller/opengear360.spec"

DMG_STAGING="$REPO_ROOT/build/dmg_staging"
rm -rf "$DMG_STAGING"
mkdir -p "$DMG_STAGING"
cp -R "$REPO_ROOT/dist/OpenGear360.app" "$DMG_STAGING/"
ln -s /Applications "$DMG_STAGING/Applications"

OUT_DMG="$REPO_ROOT/dist/OpenGear360-${VERSION}-macos-${ARCH}.dmg"
rm -f "$OUT_DMG"
hdiutil create -volname "OpenGear360 ${VERSION}" -srcfolder "$DMG_STAGING" -ov -format UDZO "$OUT_DMG"
echo "macOS DMG created: $OUT_DMG"
