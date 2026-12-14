"""
stems.py -- a song split into stems that add up to it: play every stem together and you
hear the original, sample for sample.

Two engines:

  demucs  Demucs v4 (Hybrid Transformer Demucs, Defossez et al. 2022; MIT -- vendored in
          vendor/demucs/). The six-source model htdemucs_6s separates drums, bass, vocals,
          guitar, piano and "other". Needs PyTorch and the model's weights: downloaded once
          from the internet by Demucs, or read from a folder (ROCKSHINY_DEMUCS_REPO, or
          `--demucs-repo`). What the model leaves out (mix - the sum of its stems) is added
          to "other", so the stems still add up to the mix exactly.
  dsp     numpy only (no model, no download): the mix's STFT is shared out by soft masks
          that add up to one in every time-frequency bin --
            1. (4096-point STFT) the percussive part (HPSS): the kick's low band, the snare's
               middle and the hi-hat's top, each gated around its own hits, the rest of the
               percussive part "percussion"; the kick also takes the low end of the sustained
               part while it sounds (an 808's boom), except what the bass notes claim;
            2. (8192-point STFT, finer in pitch) what is left: each lane of notes (bass,
               chords, keys, pad, lead) takes the partials of its notes (a comb over each
               note's harmonics, while it sounds and as it dies away); two lanes claiming the
               same bin share it;
            3. "other": everything no one claimed (voices, noises, what was not found).
          Each stage is a partition and the inverse STFT is linear: the stems add up to the
          mix (to float precision).

  st = separate("song.mp3")                          # Stems: st.stems {"drums": array (frames, 2), ...}
  st = separate(x, sr, engine="dsp", lanes={"bass": notes, ...}, drums={"Kick": onsets, ...})
  parts = split_drums(drums_stem, sr, onsets)        # a drum stem into kick / snare / hat / percussion
  err = exactness(x, st.stems.values())              # dB: how far the stems' sum is from the mix
"""
import math
import os
import shutil
import sys

import numpy as np

from . import separate as SEP

VENDOR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "vendor")
DEMUCS_MODEL = "htdemucs_6s"
DEMUCS_SOURCES = ("drums", "bass", "other", "vocals", "guitar", "piano")

# drums: (band weight of the STFT bins, gate time constant s)
DRUM_BANDS = {"Kick": ((0, 250), 0.16), "Snare": ((200, 7000), 0.14), "Hat": ((6500, 24000), 0.07)}


class Stems:
    """A song's stems: {name: float32 (frames, channels)}, all the mix's length; `engine` made them."""

    def __init__(self, sr, stems, engine, info=None):
        self.sr, self.stems, self.engine, self.info = sr, stems, engine, info or {}

    def __repr__(self):
        return "<Stems %s: %s>" % (self.engine, ", ".join(self.stems))

    def total(self):
        return sum(self.stems.values())


def _as2d(x):
    x = np.asarray(x, dtype=np.float32)
    return x[:, None] if x.ndim == 1 else x


def exactness(x, stems):
    """How far the sum of the stems is from the mix: the error's level re the mix (dB; -inf: exact)."""
    x = _as2d(x).astype(np.float64)
    s = np.zeros_like(x)
    for y in stems:
        y = _as2d(y)
        n = min(len(s), len(y))
        s[:n] += y[:n]
    err = np.sqrt(np.mean((x - s) ** 2))
    ref = np.sqrt(np.mean(x ** 2)) + 1e-20
    return 20 * math.log10(err / ref) if err > 0 else -math.inf


# ---- the engines ------------------------------------------------------------------------------------

QUALITIES = {"fast": ("htdemucs_6s",), "best": ("htdemucs_ft", "htdemucs_6s")}


def _model_repo(repo=None):
    from .paths import models_dir
    return repo or models_dir()


def _sigs(model):
    import re
    yml = os.path.join(VENDOR, "demucs", "remote", model + ".yaml")
    if not os.path.exists(yml):
        return []
    with open(yml, encoding="utf-8") as f:
        return re.findall(r"[0-9a-f]{8}", f.read())


def demucs_weights(model=DEMUCS_MODEL, repo=None):
    """Where the model's weights are on this machine: the models folder (models/demucs/ in the
    project, or ROCKSHINY_DEMUCS_REPO / repo: the .th files, and <model>.yaml -- written if
    missing), Demucs' download cache (PyTorch hub's checkpoints) or the Hugging Face cache; or
    None: they would have to be downloaded."""
    sigs = _sigs(model)
    repo = _model_repo(repo)
    if os.path.isdir(repo) and sigs and all(any(n.startswith(sig) and n.endswith(".th") for n in os.listdir(repo)) for sig in sigs):
        yml = os.path.join(repo, model + ".yaml")
        if not os.path.exists(yml):
            try:
                shutil.copyfile(os.path.join(VENDOR, "demucs", "remote", model + ".yaml"), yml)
            except OSError:
                return None
        return repo
    try:
        import torch
        hub = os.path.join(torch.hub.get_dir(), "checkpoints")
    except Exception:                                                             # noqa: BLE001
        hub = None
    if hub and os.path.isdir(hub) and sigs and all(any(n.startswith(sig) and n.endswith(".th") for n in os.listdir(hub)) for sig in sigs):
        return hub
    hf = os.path.join(os.environ.get("HF_HOME", os.path.join(os.path.expanduser("~"), ".cache", "huggingface")), "hub",
                      "models--adefossez--" + ("HTDemucs" if model == "htdemucs" else model.replace("htdemucs_", "HTDemucs-")))
    if os.path.isdir(os.path.join(hf, "snapshots")):
        for d, _dirs, files in os.walk(os.path.join(hf, "snapshots")):
            if any(f.endswith(".safetensors") for f in files):
                return hf
    return None


def demucs_quality(quality=None, repo=None):
    """The quality to use: "best" (htdemucs_ft for drums, bass, vocals, other -- four models fine-tuned
    one per source --, and htdemucs_6s to share "other" into guitar, piano, other) when both models
    are here, else "fast" (htdemucs_6s alone), else None. ROCKSHINY_DEMUCS_QUALITY picks one."""
    want = quality or os.environ.get("ROCKSHINY_DEMUCS_QUALITY") or "best"
    for q in ([want] + [k for k in ("best", "fast") if k != want]):
        if q in QUALITIES and all(demucs_weights(m, repo) for m in QUALITIES[q]):
            return q
    return None


def demucs_available(repo=None, model=DEMUCS_MODEL, download=False):
    """(True, "") when Demucs can run here: PyTorch importable, Demucs too, and its weights on
    this machine (or download=True: Demucs may fetch them); else (False, why). The engine "auto"
    never waits on a download: without the weights it takes the numpy engine."""
    try:
        import torch  # noqa: F401
    except Exception as e:                                                        # noqa: BLE001
        return False, "PyTorch is not installed (%s)" % e.__class__.__name__
    try:
        _demucs_modules()
    except Exception as e:                                                        # noqa: BLE001
        return False, "Demucs cannot be imported: %s" % e
    env = repo or os.environ.get("ROCKSHINY_DEMUCS_REPO")
    if env and not os.path.isdir(env):
        return False, "no Demucs model folder at %s" % env
    if not download and not demucs_weights(model, repo):
        return False, ("the %s weights are not on this machine (put its .th files in %s, or python3 -m rockshiny_studio "
                       "build --engine demucs downloads them)" % (model, _model_repo(repo)))
    return True, ""


def _demucs_modules():
    if VENDOR not in sys.path and os.path.isdir(os.path.join(VENDOR, "demucs")):
        sys.path.insert(0, VENDOR)
    from demucs.apply import apply_model                                           # noqa: E402
    from demucs.pretrained import get_model                                        # noqa: E402
    return get_model, apply_model


_MODELS = {}


def load_demucs(model=DEMUCS_MODEL, repo=None):
    """The Demucs model (a bag of models), loaded once per process: from the models folder when its
    weights are there, else as Demucs gets it (a download)."""
    key = (model, repo)
    if key not in _MODELS:
        get_model, _ = _demucs_modules()
        from pathlib import Path
        local = demucs_weights(model, repo)
        m = get_model(model, repo=Path(local) if local and local == _model_repo(repo) else None)
        m.eval()
        _MODELS[key] = m
    return _MODELS[key]


def _resample(x, sr_from, sr_to):
    """(frames, ch) float32 resampled (julius: a windowed sinc)."""
    if sr_from == sr_to:
        return x
    import torch
    import julius
    y = julius.resample_frac(torch.from_numpy(np.ascontiguousarray(x.T)), int(sr_from), int(sr_to))
    return y.numpy().T.astype(np.float32)


def _default_device(device=None):
    import torch
    want = device or os.environ.get("ROCKSHINY_DEMUCS_DEVICE")
    if want:
        return want
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


def _run(m, y, log, shifts=1, device=None):
    """A model's stems of y ((frames, 2) at its rate): (sources, frames, 2)."""
    import torch
    _, apply_model = _demucs_modules()
    wav = torch.from_numpy(np.ascontiguousarray(y.T))
    ref = wav.mean(0)
    mean, std = ref.mean(), ref.std() + 1e-8
    dev = _default_device(device)
    with torch.no_grad():
        out = apply_model(m, ((wav - mean) / std)[None], shifts=shifts, split=True, overlap=0.25,
                          device=dev, progress=False)
    return (out * std + mean)[0].cpu().numpy().transpose(0, 2, 1).astype(np.float32)


def share_by(x, guides, sr, n_fft=4096, hop=1024):
    """x ((frames, ch)) shared among the guides ({name: (frames, ch)}, the same length) by Wiener
    masks -- each bin to each guide in proportion to its power there --: {name: (frames, ch)}, adding
    up to x exactly (the last name takes the rest)."""
    x = _as2d(x)
    n = len(x)
    names = list(guides)
    out = {k: np.zeros_like(x) for k in names}
    for c in range(x.shape[1]):
        X = SEP.stft(x[:, c], n_fft, hop)
        P = {k: np.abs(SEP.stft(_as2d(g)[:, min(c, _as2d(g).shape[1] - 1)], n_fft, hop)) ** 2 for k, g in guides.items()}
        tot = sum(P.values()) + 1e-12
        for k in names[:-1]:
            out[k][:, c] = SEP.istft(X * (P[k] / tot), n_fft, hop, n)
    out[names[-1]] = (x - sum(out[k] for k in names[:-1])).astype(np.float32)
    return {k: v.astype(np.float32) for k, v in out.items()}


def separate_demucs(x, sr, model=None, repo=None, log=None, shifts=1, device=None, model_obj=None, quality=None):
    """Demucs' stems of x ((frames, ch), any rate): {source: (frames, ch)} at sr, adding up to x.
      quality "fast": htdemucs_6s -- drums, bass, vocals, guitar, piano, other;
      quality "best": htdemucs_ft (a model fine-tuned for each of drums, bass, vocals, other: the
        best stems) and htdemucs_6s, whose guitar, piano and other share out ft's "other" (Wiener
        masks), so the six stems are ft's quality and still add up to ft's "other".
    What the models leave out (x less the sum of the stems) goes to "other": they add up to x."""
    log = log or (lambda *a: None)
    x = _as2d(x)
    n, ch = x.shape
    xm = x if ch == 2 else np.repeat(x[:, :1], 2, axis=1) if ch == 1 else x[:, :2]
    if model_obj is not None:
        models = [model_obj]
    else:
        names = (model,) if model else QUALITIES[quality or demucs_quality(repo=repo) or "fast"]
        models = [load_demucs(nm, repo) for nm in names]
    raw = []
    for k, m in enumerate(models):
        msr = int(getattr(m, "samplerate", 44100))
        log("  Demucs: %s (%s)" % (", ".join(m.sources), "%d of %d" % (k + 1, len(models))))
        y = _resample(xm, sr, msr)
        out = _run(m, y, log, shifts, device)
        st = {}
        for name, s in zip(m.sources, out):
            z = _resample(s, msr, sr)
            st[name] = z[:n] if len(z) >= n else np.pad(z, ((0, n - len(z)), (0, 0)))
        raw.append(st)
    stems = dict(raw[0])
    if len(raw) > 1:                                          # ft's "other" shared by 6s' guitar, piano and other
        six = raw[1]
        log("  sharing “other” into guitar, piano, other")
        stems.update(share_by(stems["other"], {"guitar": six["guitar"], "piano": six["piano"], "other": six["other"]}, sr))
    if ch == 1:
        stems = {k: v.mean(axis=1, keepdims=True) for k, v in stems.items()}
    elif ch > 2:
        stems = {k: np.concatenate([v, np.zeros((n, ch - 2), np.float32)], axis=1) for k, v in stems.items()}
    rest = x - sum(stems.values())
    stems["other"] = (stems.get("other", 0) + rest).astype(np.float32)
    return stems


def cached_demucs(path, x, sr, log=None, quality=None, repo=None, cache=None):
    """separate_demucs() of a file, kept in the cache (by the file's md5 and the quality): a song
    taken apart again does not run the models again."""
    from .paths import cache_dir
    from .timbre import file_md5
    q = quality or demucs_quality(repo=repo) or "fast"
    d = cache or os.path.join(cache_dir(), "stems")
    os.makedirs(d, exist_ok=True)
    f = os.path.join(d, "%s-%s.npz" % (file_md5(path), q))
    if os.path.exists(f):
        try:
            z = np.load(f)
            st = {k: z[k] for k in z.files}
            if all(v.shape == _as2d(x).shape for v in st.values()):
                (log or (lambda *a: None))("  Demucs' stems from the cache")
                return st, q
        except Exception:                                                         # noqa: BLE001
            pass
    st = separate_demucs(x, sr, log=log, quality=q, repo=repo)
    try:
        np.savez(f + ".part.npz", **{k: v.astype(np.float32) for k, v in st.items()})
        os.replace(f + ".part.npz", f)
    except OSError:
        pass
    return st, q


# ---- masks --------------------------------------------------------------------------------------------

def _band(f, lo, hi, order=4):
    g = np.ones_like(f)
    if lo > 0:
        g = g / np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** (2 * order))
    if hi < 24000:
        g = g / np.sqrt(1 + (f / hi) ** (2 * order))
    return g


def _gate(times, onsets, tau, pre=0.01):
    """Per frame: 1 at a hit, dying away (time constant tau) until the next; 0 before the first."""
    g = np.zeros(len(times), np.float32)
    for o in onsets:
        t = o["t"] if isinstance(o, dict) else float(o)
        a = np.searchsorted(times, t - pre)
        b = np.searchsorted(times, t + 6 * tau)
        if b > a:
            g[a:b] = np.maximum(g[a:b], np.exp(-np.maximum(times[a:b] - t, 0) / tau))
    return g


def comb_weights(n_bins, bin_hz, notes, times, release=0.12, fmax=12000.0, width_cents=30.0, strength=False):
    """Per frame and bin, how much a lane's notes claim it (0..1): the harmonics of each note
    (flat over width_cents -- at least two bins either side -- then falling off over a bin), while it sounds and, after it
    ends, dying away (time constant `release`). strength=True also returns how loud the claim
    is expected to be (the note's velocity times 1/h for its h-th harmonic): where two lanes
    claim a bin, the louder claim gets the larger share (a lead's fundamental over the 8th
    harmonic of the bass under it)."""
    C = np.zeros((len(times), n_bins), np.float32)
    Pi = np.zeros((len(times), n_bins), np.float32) if strength else None
    k = np.arange(n_bins, dtype=np.float32)
    for nt in notes:
        f0 = float(nt.get("f0") or 440.0 * 2 ** ((nt["midi"] - 69) / 12.0))
        a = np.searchsorted(times, nt["start"] - 0.03)
        b = np.searchsorted(times, nt["end"] + 5 * release)
        if b <= a or f0 <= 0:
            continue
        tt = times[a:b]
        act = np.where(tt <= nt["end"], 1.0, np.exp(-(tt - nt["end"]) / release)).astype(np.float32)
        B = float(nt.get("B") or 0.0)
        comb = np.zeros(n_bins, np.float32)
        loud = np.zeros(n_bins, np.float32)
        vel = float(nt.get("vel") or 0.8)
        h = 1
        while True:
            fh = h * f0 * math.sqrt(1 + B * h * h)
            if fh > fmax or fh / bin_hz >= n_bins - 1:
                break
            w0 = max(2.0, fh * (2 ** (width_cents / 1200.0) - 1) / bin_hz)      # a flat top (the window's main lobe)
            c = fh / bin_hz
            lo, hi = max(0, int(c - w0 - 4)), min(n_bins, int(c + w0 + 4) + 2)
            g = np.exp(-0.5 * np.maximum(np.abs(k[lo:hi] - c) - w0, 0) ** 2)
            comb[lo:hi] = np.maximum(comb[lo:hi], g)
            loud[lo:hi] = np.maximum(loud[lo:hi], g * vel / h)
            h += 1
        C[a:b] = np.maximum(C[a:b], act[:, None] * comb[None, :])
        if strength:
            Pi[a:b] += act[:, None] * loud[None, :]
    return (C, Pi) if strength else C


def _istft_channels(X, mask, n_fft, hop, n):
    """Each channel's STFT (list) times a mask -> (frames, ch) float32."""
    return np.stack([SEP.istft(Xc * mask, n_fft, hop, n) for Xc in X], axis=1).astype(np.float32)


def split_drums(x, sr, onsets, percussive=None, bass_notes=(), n_fft=4096, hop=1024):
    """A drum stem -- or a whole mix, given its percussive mask (HPSS) -- shared into kick,
    snare and hat by band and by gates around each drum's hits (onsets: {kind: [{t}, ...]}).
    Returns {"Kick": (frames, ch), "Snare": ..., "Hat": ..., ["percussion": ...,] "rest": ...},
    adding up to x: for a drum stem "rest" is the rest of the kit (toms, cymbals); for a mix,
    "percussion" is the rest of its percussive part and "rest" what is not percussive -- less
    the low band the kick takes while it sounds (an 808's boom), except the partials of
    `bass_notes`."""
    x = _as2d(x)
    n = len(x)
    X = [SEP.stft(x[:, c], n_fft, hop) for c in range(x.shape[1])]
    frames, bins = X[0].shape
    times = np.arange(frames) * hop / sr
    f = np.arange(bins) * sr / n_fft
    shares = {}
    for kind, ((lo, hi), tau) in DRUM_BANDS.items():
        if onsets.get(kind):
            shares[kind] = _gate(times, onsets[kind], tau)[:, None] * _band(f, lo, hi).astype(np.float32)[None, :]
    if shares:
        over = np.maximum(sum(shares.values()), 1.0)
        shares = {k: v / over for k, v in shares.items()}
    masks = {}
    for kind, A in shares.items():
        M = A if percussive is None else percussive * A
        if kind == "Kick" and percussive is not None:
            bass = comb_weights(bins, sr / n_fft, bass_notes, times) if len(bass_notes) else 0.0
            M = M + (1 - percussive) * A * (1 - bass)
        masks[kind] = M
    if percussive is not None:
        masks["percussion"] = percussive * (1 - sum(shares.values())) if shares else percussive
    out = {k: _istft_channels(X, M, n_fft, hop, n) for k, M in masks.items()}
    out["rest"] = (x - sum(out.values())).astype(np.float32) if out else x.astype(np.float32)
    return out


def split_other(y_other, sr, groups, n_fft=8192, hop=2048):
    """Partition Demucs' "other" stem across discovered pitched sub-lanes ({id: notes}) using
    harmonic-comb Wiener masks, leaving ambient/unclaimed energy in "other" so all parts add
    up to y_other exactly."""
    x = _as2d(y_other)
    n = len(x)
    active = {k: v for k, v in (groups or {}).items() if v}
    if not active:
        return {"other": x.astype(np.float32)}
    X = [SEP.stft(x[:, c], n_fft, hop) for c in range(x.shape[1])]
    frames, bins = X[0].shape
    times = np.arange(frames) * hop / sr
    W = {name: comb_weights(bins, sr / n_fft, notes, times, strength=True) for name, notes in active.items()}
    claim = np.max(np.stack([c for c, _ in W.values()]), axis=0)
    loud = sum(p for _, p in W.values()) + 1e-12
    out = {}
    for name, (_c, p) in W.items():
        out[name] = _istft_channels(X, claim * p / loud, n_fft, hop, n)
    out["other"] = (x - sum(out.values())).astype(np.float32)
    return out


def separate_dsp(x, sr, lanes=None, drums=None, log=None, n_fft=8192, hop=2048):
    """The numpy engine: stems named after `lanes` ({name: notes}) and the drums ({kind: onsets}),
    plus "percussion" and "other"; they add up to x. See the module's docstring."""
    log = log or (lambda *a: None)
    x = _as2d(x)
    n = len(x)
    lanes, drums = lanes or {}, {k: v for k, v in (drums or {}).items() if v}
    # 1. the percussive part and the drums
    mono = x.mean(axis=1)
    Xm = SEP.stft(mono, 4096, 1024)
    H, P = SEP.hpss_masks(np.abs(Xm))
    del Xm
    stems = {}
    if drums:
        log("  sharing out the drums")
        parts = split_drums(x, sr, drums, percussive=P, bass_notes=lanes.get("bass") or ())
        tonal = parts.pop("rest")
        stems.update(parts)
    else:
        tonal = x.astype(np.float32)
    del H, P
    # 2. the notes' lanes, on a finer STFT
    if lanes:
        log("  sharing out the notes")
        X = [SEP.stft(tonal[:, c], n_fft, hop) for c in range(x.shape[1])]
        frames, bins = X[0].shape
        times = np.arange(frames) * hop / sr
        W = {name: comb_weights(bins, sr / n_fft, notes, times, strength=True) for name, notes in lanes.items() if notes}
        if W:
            claim = np.max(np.stack([c for c, _ in W.values()]), axis=0)           # how much is claimed at all
            loud = sum(p for _, p in W.values()) + 1e-12                           # shared by loudness
            for name, (c, p) in W.items():
                stems[name] = _istft_channels(X, claim * p / loud, n_fft, hop, n)
            del claim, loud
        del X, W
    # 3. the rest
    stems["other"] = (x - sum(stems.values())).astype(np.float32) if stems else x.astype(np.float32)
    return stems


def separate(x, sr=None, engine="auto", lanes=None, drums=None, log=None, model=None, repo=None):
    """Stems of a mix (a path, or samples and their rate). engine: "demucs", "dsp" or "auto"
    (Demucs when it can run, else dsp). The dsp engine needs the lanes' notes and the drums'
    onsets (decompose.py finds them)."""
    log = log or (lambda *a: None)
    if isinstance(x, str):
        from .audio_io import load_audio
        x, sr = load_audio(x)
    if engine == "auto":
        ok, why = demucs_available(repo)
        engine = "demucs" if ok else "dsp"
        if not ok:
            log("  (Demucs: %s -- the numpy engine instead)" % why)
    if engine == "demucs":
        try:
            st = separate_demucs(x, sr, model=model, repo=repo, log=log)
        except Exception as e:                                                     # noqa: BLE001
            if os.environ.get("ROCKSHINY_DEMUCS_STRICT"):
                raise
            log("  (Demucs could not run: %s -- the numpy engine instead)" % e)
            return Stems(sr, separate_dsp(x, sr, lanes, drums, log), "dsp", dict(fallback=str(e)))
        return Stems(sr, st, "demucs", dict(model=model or DEMUCS_MODEL))
    if engine != "dsp":
        raise ValueError("engine: demucs, dsp or auto (not %r)" % engine)
    return Stems(sr, separate_dsp(x, sr, lanes, drums, log), "dsp")
