"""
Shared by the Studio's Python tests: the package on the path, and the synthetic
WAV fixtures (rockshiny_studio/fixtures.py), written once per run
into a temporary folder -- every fixture is made from a known timbre, so each
test compares what the analysis finds with the truth.
"""
import atexit
import math
import os
import shutil
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PY = ROOT
if PY not in sys.path:
    sys.path.insert(0, PY)

from rockshiny_studio import fixtures as FX  # noqa: E402

# the tests never touch the user's cache, and take songs apart with the numpy engine unless they say
# otherwise (Demucs is slow on a CPU: test_studio_stems.py runs it on a short song)
_CACHE = tempfile.mkdtemp(prefix="rs-studio-test-cache-")
atexit.register(shutil.rmtree, _CACHE, True)
os.environ["ROCKSHINY_STUDIO_CACHE"] = _CACHE
os.environ.setdefault("ROCKSHINY_STUDIO_ENGINE", "dsp")

_dir = None
_made = {}
_timbres = {}


def tmpdir():
    global _dir
    if _dir is None:
        _dir = tempfile.mkdtemp(prefix="rs-studio-test-")
        atexit.register(shutil.rmtree, _dir, True)
    return _dir


def fixture(name):
    """(path, truth) of a fixture, written on first use."""
    if name not in _made:
        _made[name] = FX.make(name, tmpdir())
    return _made[name]


def timbre(name, **kw):
    """extract_timbre() of a fixture (cached per arguments)."""
    from rockshiny_studio import extract_timbre
    k = (name, tuple(sorted(kw.items())))
    if k not in _timbres:
        _timbres[k] = extract_timbre(fixture(name)[0], **kw)
    return _timbres[k]


def cents(f, ref):
    return 1200 * math.log2(f / ref)


def db(x):
    return 20 * math.log10(x) if x > 0 else -math.inf
