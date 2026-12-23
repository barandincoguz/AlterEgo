#!/bin/sh
# Build and bundle AlterEgo.app (macOS 26+, Swift 6, Command Line Tools compatible).
# Signed with a stable local identity (imza.sh) so macOS permissions survive rebuilds.
set -eu

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
PKG_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
cd "$PKG_DIR"

CONFIG="${ALTEREGO_UI_CONFIG:-release}"
OUT_DIR="$PKG_DIR/build"
APP_BUNDLE="$OUT_DIR/AlterEgo.app"

echo "==> swift build -c $CONFIG --product AlterEgo"
swift build -c "$CONFIG" --product AlterEgo
BIN_DIR="$(swift build -c "$CONFIG" --show-bin-path)"

rm -rf "$APP_BUNDLE"
mkdir -p "$APP_BUNDLE/Contents/MacOS" "$APP_BUNDLE/Contents/Resources"
cp "$BIN_DIR/AlterEgo" "$APP_BUNDLE/Contents/MacOS/AlterEgo"
cp "$PKG_DIR/Resources/Info.plist" "$APP_BUNDLE/Contents/Info.plist"
cp "$PKG_DIR/Resources/AppIcon.icns" "$APP_BUNDLE/Contents/Resources/AppIcon.icns"
printf 'APPL????' > "$APP_BUNDLE/Contents/PkgInfo"

plutil -lint "$APP_BUNDLE/Contents/Info.plist" >/dev/null

# codesign kimliği yalnız arama listesindeki zincirlerde bulur: derleme sürerken eklenir, çıkışta liste geri konur.
SIGN_ID="$("$SCRIPT_DIR/imza.sh")"
KC="$HOME/Library/Keychains/alterego-imza.keychain-db"
listele() { security list-keychains -d user | sed -e 's/^[[:space:]]*"//' -e 's/"$//' | grep -v '/alterego-imza\.keychain-db$' || true; }
ayarla() { set --; while IFS= read -r k; do [ -z "$k" ] || set -- "$@" "$k"; done; if [ "$#" -gt 0 ]; then security list-keychains -d user -s "$@"; fi; }
ESKI="$(listele)"
trap 'printf "%s\n" "$ESKI" | ayarla' EXIT
printf '%s\n%s\n' "$ESKI" "$KC" | ayarla
codesign --force --timestamp=none --keychain "$KC" --sign "$SIGN_ID" "$APP_BUNDLE"
codesign --verify --strict "$APP_BUNDLE"

echo "==> Hazır: $APP_BUNDLE"
codesign -dv "$APP_BUNDLE" 2>&1 | grep -E '^(Identifier|Signature)' || true
