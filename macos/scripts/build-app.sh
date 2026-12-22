#!/bin/sh
# Build and bundle YerelAjan.app (macOS 26+, Swift 6, Command Line Tools compatible).
# Uses ad-hoc signing without unnecessary entitlements, sandbox exceptions, or background helpers.
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PKG_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PKG_DIR"

CONFIG="${YERELAJAN_UI_CONFIG:-release}"
OUT_DIR="$PKG_DIR/build"
APP_BUNDLE="$OUT_DIR/YerelAjan.app"

echo "==> swift build -c $CONFIG --product YerelAjan"
swift build -c "$CONFIG" --product YerelAjan
BIN_DIR="$(swift build -c "$CONFIG" --show-bin-path)"

rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
cp "$BIN_DIR/YerelAjan" "$APP_BUNDLE/Contents/MacOS/YerelAjan"
cp "$PKG_DIR/Resources/Info.plist" "$APP_BUNDLE/Contents/Info.plist"
printf 'APPL????' > "$APP_BUNDLE/Contents/PkgInfo"

plutil -lint "$APP_BUNDLE/Contents/Info.plist" >/dev/null
codesign --force --sign - "$APP_BUNDLE"
codesign --verify --strict "$APP_BUNDLE"

echo "==> Hazır: $APP_BUNDLE"
codesign -dv "$APP_BUNDLE" 2>&1 | grep -E '^(Identifier|Signature)' || true
