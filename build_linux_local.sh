#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")" && pwd)
cd "$root"
python_bin=${PYTHON:-python}
"$python_bin" build.py
dist="$root/build/dist"
tool=${APPIMAGETOOL:-"$root/build/appimagetool-1.9.1"}
if [[ -z ${APPIMAGETOOL:-} ]]; then
    if [[ ! -f $tool ]]; then
        curl --fail --location --retry 3 https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage -o "$tool.part"
        mv "$tool.part" "$tool"
    fi
    echo "ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0  $tool" | sha256sum --check
    chmod +x "$tool"
fi
appdir=$(mktemp -d)
trap 'rm -rf "$appdir"' EXIT

mkdir -p "$appdir/usr/lib"
cp -a "$dist/ASCIIStudio" "$appdir/usr/lib/"
ln -s usr/lib/ASCIIStudio/ASCIIStudio "$appdir/AppRun"
cp "$root/ascii_studio/icon.png" "$appdir/ascii-studio.png"
cat > "$appdir/ascii-studio.desktop" <<'DESKTOP'
[Desktop Entry]
Type=Application
Name=ASCII Studio
Exec=ASCIIStudio
Icon=ascii-studio
Categories=Graphics;
Terminal=false
DESKTOP
mkdir -p "$appdir/usr/bin"
ln -s ../lib/ASCIIStudio/ASCIIStudio "$appdir/usr/bin/ASCIIStudio"
mkdir -p "$appdir/usr/share/applications"
cp "$appdir/ascii-studio.desktop" "$appdir/usr/share/applications/"
output="$dist/ASCIIStudio-Linux-X64.AppImage"
if ! ARCH=x86_64 "$tool" --comp zstd "$appdir" "$output"; then
    ARCH=x86_64 "$tool" --appimage-extract-and-run --comp zstd "$appdir" "$output"
fi
