#!/usr/bin/env bash
# Pack dist/Richard (PyInstaller output) into dist/Richard-<version>-x86_64.AppImage
# Usage: packaging/build_appimage.sh 1.2.0
set -euo pipefail
VERSION="$1"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
APPDIR="$ROOT/build/Richard.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/lib"
cp -r "$ROOT/dist/Richard" "$APPDIR/usr/lib/richard"
# Use the computer's own copies of these: every Linux desktop has them, and the build machine's
# (older) copies clash with newer distros' plugins - e.g. Arch's PipeWire ALSA plugin loaded into
# an old bundled libasound crashes the app the moment it opens the microphone.
# (Pillow's own renamed copies, like libxcb-<hash>.so, are left alone. libstdc++ stays bundled so
# older distros still work.)
for lib in libasound.so.2 libpulse.so.0 'libpulsecommon-*.so' libpulse-simple.so.0 \
           libX11.so.6 libX11-xcb.so.1 libxcb.so.1 libXau.so.6 libXdmcp.so.6 \
           libfontconfig.so.1 libfreetype.so.6 libexpat.so.1 libz.so.1 libdbus-1.so.3 libsystemd.so.0; do
  rm -f "$APPDIR/usr/lib/richard/_internal/"$lib
done
cp "$ROOT/assets/richard-icon.png" "$APPDIR/richard.png"
cp "$ROOT/assets/richard-icon.png" "$APPDIR/.DirIcon"

cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/lib/richard/Richard" "$@"
EOF
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/richard.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Richard
Comment=Voice assistant with a desktop buddy
Exec=Richard
Icon=richard
Categories=Utility;
Terminal=false
X-AppImage-Version=$VERSION
EOF

# Fixed versions, checked before use: the packing tool, and the small runtime it puts inside the AppImage
# (left alone, the tool downloads whatever runtime is newest).
fetch() {   # fetch <file> <sha256> <url>
  [ -f "$1" ] || curl -fsSL -o "$1" "$3"
  echo "$2  $1" | sha256sum -c - || { rm -f "$1"; echo "$1 isn't the expected file"; exit 1; }
}
TOOL="$ROOT/build/appimagetool-1.9.1"
RUNTIME="$ROOT/build/appimage-runtime-20251108"
fetch "$TOOL" ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0 \
  https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage
fetch "$RUNTIME" 2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d \
  https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
chmod +x "$TOOL"
ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$TOOL" --no-appstream --runtime-file "$RUNTIME" \
  "$APPDIR" "$ROOT/dist/Richard-$VERSION-x86_64.AppImage"
echo "built dist/Richard-$VERSION-x86_64.AppImage"
