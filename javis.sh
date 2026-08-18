#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -x "${HOME}/miniconda3/envs/javis/bin/python" ]]; then
  PY="${HOME}/miniconda3/envs/javis/bin/python"
elif [[ -x "${ROOT}/.venv/bin/python" ]]; then
  PY="${ROOT}/.venv/bin/python"
else
  PY="$(command -v python3)"
fi

export PYTHONPATH="${ROOT}${PYTHONPATH:+:${PYTHONPATH}}"
cd "${ROOT}"

if ! "${PY}" -c "import fastapi, sounddevice, faster_whisper, openai, numpy" >/dev/null 2>&1; then
  echo "Installing Javis dependencies into ${PY} …"
  "${PY}" -m pip install -r "${ROOT}/requirements.txt"
fi

echo "Javis HUD → http://127.0.0.1:7749"
echo "Say javis, hold space, or type below the core."
exec "${PY}" -m javis "$@"
