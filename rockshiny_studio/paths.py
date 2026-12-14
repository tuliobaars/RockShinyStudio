"""
paths.py -- where RockShiny Studio keeps things.

  ROOT          the project folder (index.html, studio/, inst/studio/)
  STUDIO        studio/: the library (presets, songs, riffs)
  ASSETS        inst/studio/: the browser side (JS, CSS)
  cache_dir()   songs taken apart on request (server.py, the Shiny app): ROCKSHINY_STUDIO_CACHE,
                else ~/.cache/rockshiny-studio (XDG_CACHE_HOME, %LOCALAPPDATA% on Windows)
  models_dir()  Demucs' weights: ROCKSHINY_DEMUCS_REPO, else models/demucs/ in the project (not in
                the repository: put the .th files there)
"""
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STUDIO = os.path.join(ROOT, "studio")
ASSETS = os.path.join(ROOT, "inst", "studio")


def cache_dir():
    d = os.environ.get("ROCKSHINY_STUDIO_CACHE")
    if not d:
        if sys.platform.startswith("win"):
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        else:
            base = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
        d = os.path.join(base, "rockshiny-studio")
    os.makedirs(d, exist_ok=True)
    return os.path.realpath(d)


def models_dir():
    return os.environ.get("ROCKSHINY_DEMUCS_REPO") or os.path.join(ROOT, "models", "demucs")
