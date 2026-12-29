#!/usr/bin/env bash
set -euo pipefail

BUNDLE_TOOLS=0
for arg in "$@"; do
  case "${arg}" in
    --bundle-tools) BUNDLE_TOOLS=1 ;;
    *)
      echo "Unknown option: ${arg}" >&2
      echo "Usage: ./build_linux.sh [--bundle-tools]" >&2
      exit 1
      ;;
  esac
done

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${ROOT}"

echo "=== Ingest Portable Linux Build ==="
python3 -m PyInstaller --version

rm -rf "${ROOT}/build" "${ROOT}/dist/Ingest"
python3 -m PyInstaller "${ROOT}/Ingest-Linux.spec" --noconfirm

DIST_APP="${ROOT}/dist/Ingest"
BIN_DIR="${DIST_APP}/bin"
mkdir -p "${BIN_DIR}" "${DIST_APP}/ui"

if [[ -f "${ROOT}/ui/ingest.png" ]]; then
  cp "${ROOT}/ui/ingest.png" "${DIST_APP}/ui/ingest.png"
fi
if [[ -f "${ROOT}/install_desktop.sh" ]]; then
  cp "${ROOT}/install_desktop.sh" "${DIST_APP}/install_desktop.sh"
  chmod +x "${DIST_APP}/install_desktop.sh"
fi

# Keep dist/Ingest spotless (no personal data, logs, settings, or cookies)
rm -rf "${DIST_APP}/data" "${DIST_APP}/logs" "${DIST_APP}/settings.json" "${DIST_APP}/cookies.txt"

copy_tool() {
  local name="$1"
  local path=""
  path="$(command -v "${name}" || true)"
  if [[ "${BUNDLE_TOOLS}" -eq 1 && -n "${path}" && -f "${path}" ]]; then
    # For yt-dlp, avoid bundling a Python script shim that needs a venv on target PC
    if [[ "${name}" == "yt-dlp" ]] && head -c 2 "${path}" 2>/dev/null | grep -q "^#!"; then
      echo "  [SKIP]    ${name} (${path} is a script shim; install standalone binary to bundle)"
      return
    fi
    cp "${path}" "${BIN_DIR}/${name}"
    chmod +x "${BIN_DIR}/${name}"
    echo "  [BUNDLED] ${name} <- ${path}"
  elif [[ -n "${path}" ]]; then
    echo "  [PATH]    ${name} (${path}; pass --bundle-tools to copy)"
  else
    echo "  [MISSING] ${name} (install on target PC or place in bin/)"
  fi
}

echo "Tool status:"
copy_tool ffmpeg
copy_tool ffprobe
copy_tool deno
copy_tool yt-dlp

echo "Build OK: ${DIST_APP}/Ingest"
du -sh "${DIST_APP}" || true
