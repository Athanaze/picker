#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV_PY="${SCRIPT_DIR}/.venv/bin/python"

if [[ ! -x "${VENV_PY}" ]]; then
  echo "[sim2real] Virtual environment missing at ${SCRIPT_DIR}/.venv"
  echo "[sim2real] Creating Python 3.12 venv and installing CUDA dependencies..."
  UV_BIN="$(command -v uv || echo "${HOME}/.local/bin/uv")"
  "${UV_BIN}" venv --python 3.12 "${SCRIPT_DIR}/.venv"
  "${UV_BIN}" pip install \
    --python "${VENV_PY}" \
    --extra-index-url https://download.pytorch.org/whl/cu124 \
    --index-strategy unsafe-best-match \
    -r "${SCRIPT_DIR}/requirements.txt"
fi

export HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false
export PYTORCH_CUDA_ALLOC_CONF="expandable_segments:True"

exec "${VENV_PY}" "${SCRIPT_DIR}/sim2real_server.py" "$@"
