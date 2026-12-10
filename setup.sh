#!/usr/bin/env bash
# Set up RockShiny Studio (.venv with Python 3.12, PyTorch + Demucs v4, Shiny, Playwright)
set -euo pipefail
cd "$(dirname "$0")"

if command -v uv >/dev/null 2>&1; then
  uv venv --python 3.12 .venv
  uv pip install --python .venv/bin/python -r requirements.txt
  uv pip install --python .venv/bin/python --no-deps --no-build-isolation -e .
else
  python3 -m venv .venv
  .venv/bin/pip install --upgrade pip
  .venv/bin/pip install -r requirements.txt
  .venv/bin/pip install --no-deps --no-build-isolation -e .
fi

echo ""
.venv/bin/python -m rockshiny_studio check
echo "Ready! Run ./run.sh to launch RockShiny Studio."
