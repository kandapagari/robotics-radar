#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LABEL="com.robotics-radar.daily"
TEMPLATE_PLIST="${SCRIPT_DIR}/${LABEL}.plist.template"
DEST_DIR="${HOME}/Library/LaunchAgents"
DEST_PLIST="${DEST_DIR}/${LABEL}.plist"
DOMAIN="gui/$(id -u)"

if [[ "${1:-}" == "--uninstall" ]]; then
  echo "Unloading and removing ${LABEL} from ${DEST_PLIST}..."
  if launchctl print "${DOMAIN}/${LABEL}" >/dev/null 2>&1; then
    launchctl bootout "${DOMAIN}" "${DEST_PLIST}"
  fi
  rm -f "${DEST_PLIST}"
  echo "Uninstalled ${LABEL}."
  exit 0
fi

if [[ "${1:-}" != "" ]]; then
  echo "Usage: $0 [--uninstall]" >&2
  exit 2
fi

if [[ ! -f "${TEMPLATE_PLIST}" ]]; then
  echo "ERROR: Template plist not found at ${TEMPLATE_PLIST}" >&2
  exit 1
fi

UV_BIN="$(command -v uv || true)"
if [[ -z "${UV_BIN}" && -x "${HOME}/.local/bin/uv" ]]; then
  UV_BIN="${HOME}/.local/bin/uv"
fi
if [[ -z "${UV_BIN}" || ! -x "${UV_BIN}" ]]; then
  echo "ERROR: 'uv' executable not found in PATH or ${HOME}/.local/bin/uv." >&2
  exit 1
fi

mkdir -p "${DEST_DIR}"
TMP_PLIST="$(mktemp "${DEST_DIR}/${LABEL}.plist.XXXXXX")"
trap 'rm -f "${TMP_PLIST}"' EXIT

python3 - "${TEMPLATE_PLIST}" "${TMP_PLIST}" "${REPO_ROOT}" "${HOME}" "${UV_BIN}" <<'PY'
import sys
from pathlib import Path

src, dst, repo_root, home, uv_bin = sys.argv[1:6]
rendered = (
    Path(src)
    .read_text(encoding="utf-8")
    .replace("__REPO_ROOT__", repo_root)
    .replace("__HOME__", home)
    .replace("__UV_BIN__", uv_bin)
)
Path(dst).write_text(rendered, encoding="utf-8")
PY

plutil -lint "${TMP_PLIST}" >/dev/null
mv -f "${TMP_PLIST}" "${DEST_PLIST}"
trap - EXIT

if launchctl print "${DOMAIN}/${LABEL}" >/dev/null 2>&1; then
  launchctl bootout "${DOMAIN}" "${DEST_PLIST}"
fi

launchctl bootstrap "${DOMAIN}" "${DEST_PLIST}"
echo "Installed and loaded ${LABEL} (daily at 07:30) at ${DEST_PLIST}."
echo "Check status with: launchctl print ${DOMAIN}/${LABEL}"
echo "Uninstall with:    $0 --uninstall"
