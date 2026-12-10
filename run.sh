#!/usr/bin/env bash
# Launch RockShiny Studio using its local .venv (Demucs v4 enabled).
# Usage:
#   ./run.sh                                    # launch local server (http://127.0.0.1:8765)
#   ./run.sh app                                # launch Shiny app (http://127.0.0.1:8000)
#   ./run.sh midi SONG.mp3 -o out.mid           # separate with Demucs v4 & export MIDI
#   ./run.sh decompose SONG.mp3 -o parts/       # separate stems, notes & presets
#   ./run.sh check                              # verify Python, FFmpeg, and Demucs v4 status
set -euo pipefail
cd "$(dirname "$0")"

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "No .venv found. Run ./setup.sh first." >&2
  exit 1
fi

exec "$PY" -m rockshiny_studio "$@"
