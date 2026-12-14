#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
LOG_FILE="${REPO_ROOT}/data/daily.log"

UV_BIN="${UV_BIN:-}"
if [[ -z "${UV_BIN}" || ! -x "${UV_BIN}" ]]; then
  UV_BIN="$(command -v uv || true)"
fi
if [[ -z "${UV_BIN}" && -x "${HOME}/.local/bin/uv" ]]; then
  UV_BIN="${HOME}/.local/bin/uv"
fi
if [[ -z "${UV_BIN}" || ! -x "${UV_BIN}" ]]; then
  echo "ERROR: 'uv' executable not found in PATH or ${HOME}/.local/bin/uv." >&2
  exit 1
fi

mkdir -p "${REPO_ROOT}/data"
cd "${REPO_ROOT}"

START_TS="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
{
  echo "============================================================"
  echo "[${START_TS}] Starting robotics-radar daily pipeline ($*)"
} >> "${LOG_FILE}"

set +e
"${UV_BIN}" run radar daily "$@" >> "${LOG_FILE}" 2>&1
EXIT_CODE=$?
set -e

END_TS="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
echo "[${END_TS}] Finished robotics-radar daily pipeline (exit_code=${EXIT_CODE})" >> "${LOG_FILE}"

exit "${EXIT_CODE}"
