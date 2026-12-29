#!/usr/bin/env bash
set -euo pipefail

APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXEC_BIN="${APP_DIR}/Ingest"
ICON_FILE="${APP_DIR}/ui/ingest.png"
if [[ ! -f "${ICON_FILE}" && -f "${APP_DIR}/_internal/ui/ingest.png" ]]; then
  ICON_FILE="${APP_DIR}/_internal/ui/ingest.png"
fi

if [[ ! -x "${EXEC_BIN}" ]]; then
  echo "Error: Ingest binary not found or not executable at ${EXEC_BIN}" >&2
  exit 1
fi

DESKTOP_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
mkdir -p "${DESKTOP_DIR}"
DESKTOP_FILE="${DESKTOP_DIR}/ingest.desktop"

cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=Ingest
Comment=Local desktop media downloader and editor workflow pipeline
Exec="${EXEC_BIN}"
Icon=${ICON_FILE}
Terminal=false
Categories=AudioVideo;Utility;
StartupNotify=true
EOF

chmod 644 "${DESKTOP_FILE}"
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${DESKTOP_DIR}" || true
fi

echo "Installed desktop launcher: ${DESKTOP_FILE}"
