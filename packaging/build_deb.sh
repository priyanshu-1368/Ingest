#!/usr/bin/env bash
set -euo pipefail

RAW_VERSION="${1:-1.0.0}"
VERSION="${RAW_VERSION#v}"
if [[ ! "${VERSION}" =~ ^[0-9A-Za-z.+:~-]+$ ]]; then
  echo "Error: invalid Debian package version '${VERSION}'" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
DIST_APP="${REPO_ROOT}/dist/Ingest"
ICON_SRC="${REPO_ROOT}/ui/ingest.png"
OUT_DEB="${REPO_ROOT}/dist/ingest_${VERSION}_amd64.deb"

if [[ ! -f "${DIST_APP}/Ingest" ]]; then
  echo "Error: ${DIST_APP}/Ingest not found. Run packaging/build_linux.sh first." >&2
  exit 1
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "${STAGE}"' EXIT

PKG_ROOT="${STAGE}/ingest_${VERSION}_amd64"
mkdir -p \
  "${PKG_ROOT}/DEBIAN" \
  "${PKG_ROOT}/opt/ingest" \
  "${PKG_ROOT}/usr/bin" \
  "${PKG_ROOT}/usr/share/applications" \
  "${PKG_ROOT}/usr/share/icons/hicolor/512x512/apps"

cp -a "${DIST_APP}/." "${PKG_ROOT}/opt/ingest/"
chmod 755 "${PKG_ROOT}/opt/ingest/Ingest"
rm -rf \
  "${PKG_ROOT}/opt/ingest/data" \
  "${PKG_ROOT}/opt/ingest/logs" \
  "${PKG_ROOT}/opt/ingest/settings.json" \
  "${PKG_ROOT}/opt/ingest/cookies.txt"

ln -s /opt/ingest/Ingest "${PKG_ROOT}/usr/bin/ingest"

if [[ -f "${ICON_SRC}" ]]; then
  cp "${ICON_SRC}" "${PKG_ROOT}/usr/share/icons/hicolor/512x512/apps/ingest.png"
  chmod 644 "${PKG_ROOT}/usr/share/icons/hicolor/512x512/apps/ingest.png"
fi

cat > "${PKG_ROOT}/usr/share/applications/ingest.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Ingest
Comment=Local Cross-Platform Media Pipeline & Downloader
Exec=/opt/ingest/Ingest
Icon=ingest
Categories=AudioVideo;Network;Utility;
Terminal=false
StartupNotify=true
EOF
chmod 644 "${PKG_ROOT}/usr/share/applications/ingest.desktop"

cat > "${PKG_ROOT}/DEBIAN/control" <<EOF
Package: ingest
Version: ${VERSION}
Section: video
Priority: optional
Architecture: amd64
Maintainer: Priyanshu <priyanshu-1368@users.noreply.github.com>
Depends: libgtk-3-0 | libgtk-3-0t64, libwebkit2gtk-4.1-0 | libwebkit2gtk-4.0-37, gir1.2-gtk-3.0, gir1.2-webkit2-4.1 | gir1.2-webkit2-4.0
Recommends: ffmpeg, yt-dlp, xclip | wl-clipboard
Description: Ingest - Local Cross-Platform Media Pipeline & Downloader
 Fast, lightweight, local-only desktop media downloader and editor workflow
 pipeline built with Python, pywebview, yt-dlp, FFmpeg, and SQLite.
EOF
chmod 644 "${PKG_ROOT}/DEBIAN/control"

rm -f "${OUT_DEB}"
if dpkg-deb --help 2>&1 | grep -q -- "--root-owner-group"; then
  dpkg-deb --build --root-owner-group "${PKG_ROOT}" "${OUT_DEB}"
else
  dpkg-deb --build "${PKG_ROOT}" "${OUT_DEB}"
fi

echo "Built Debian package: ${OUT_DEB}"
dpkg-deb --info "${OUT_DEB}"
echo "--- Package contents (top 40 lines) ---"
CONTENTS_FILE="${STAGE}/contents.txt"
dpkg-deb --contents "${OUT_DEB}" > "${CONTENTS_FILE}"
head -n 40 "${CONTENTS_FILE}"
