"""
sampler.py -- sampler presets: recorded notes (taken out of a song, or rendered by the
instrument models of stdlib.py) played at any pitch, the way GarageBand's instruments
work. A preset keeps the actual sound, so a bass taken out of a song sounds like that
bass, and a piano sounds like a piano, at every pitch of its range.

A preset ("rockshiny-preset/2", engine "sampler"):

  {format, id, name, family, category, tags, description, source {...}, quality,
   sampler: {zones: [{root, lo, hi, sample, tune, gain, loop: [start, end] | null,
                     vlo, vhi (optional: a velocity layer, 0..1)}],
             kit: {<midi key>: {name, sample, gain, group}} (drum kits),
             oneShot: bool (drums: a hit plays out whatever the key does),
             samples: "samples/<id>.js" (their audio), rate, count},
   controls: {...} (CONTROLS below: what the Smart Controls change),
   timbre: {...} (optional: the measurement of the sound, timbre.py)}

A zone plays its sample resampled by 2^((midi - root - tune/100) / 12); `loop` (seconds)
is repeated while the key is held (sustained sounds), else the sample plays out.
The samples of a preset are MP3 (every browser decodes it; browsers and FFmpeg trim the
encoder delay, so an attack stays at the start), kept as base64 in one script per
preset -- `RSStudio.samples("<id>", [...])` -- which a page opened from disk can load.

  z = zone_from_note(x, sr, midi=45.1)           # a note -> a zone (root 45, tune +10 cents)
  p = sampler_preset("Edyn Bass", "Bass", [z, ...], family="From songs")
  write_preset_files(p, "studio/presets")        # <family>/<id>.json + samples/<id>.js
  y = render_sampler(p, midi=52, gate=1.0)       # played by the reference sampler (numpy)
"""
import base64
import json
import math
import os
import re
import unicodedata

import numpy as np

FORMAT = "rockshiny-preset/2"
SAMPLE_VBR = 4                    # the samples' MP3 quality (LAME -V; VBR: a note's quiet tail costs little)
SAMPLE_RATE = 32000               # notes' samples at 32 kHz (MP3 keeps ~16 kHz of them anyway); drum kits at their own
SAMPLES_FORMAT = "rockshiny-samples/1"

# key: (label, group, min, max, scale, unit, default) -- the Smart Controls; the page has the same
# table (inst/studio/studio-sampler.js CONTROLS): keep them in step.
CONTROLS = {
    "attack": ("Attack", "Envelope", 0.0, 4.0, "pow", "s", 0.0),
    "decay": ("Decay", "Envelope", 0.05, 20.0, "log", "s", 1.0),
    "sustain": ("Sustain", "Envelope", 0.0, 1.0, "lin", "%", 1.0),
    "release": ("Release", "Envelope", 0.01, 8.0, "log", "s", 0.3),
    "cutoff": ("Tone", "Tone", 80.0, 20000.0, "log", "Hz", 20000.0),
    "resonance": ("Resonance", "Tone", 0.0, 18.0, "lin", "dB", 0.0),
    "drive": ("Drive", "Tone", 0.0, 1.0, "lin", "%", 0.0),
    "chorus": ("Chorus", "Space", 0.0, 1.0, "lin", "%", 0.0),
    "reverb": ("Reverb", "Space", 0.0, 1.0, "lin", "%", 0.15),
    "vibrato": ("Vibrato", "Pitch", 0.0, 60.0, "lin", "cents", 0.0),
    "rate": ("Rate", "Pitch", 0.5, 10.0, "log", "Hz", 5.5),
    "octave": ("Octave", "Pitch", -3, 3, "int", "", 0),
    "tune": ("Tune", "Pitch", -100.0, 100.0, "lin", "cents", 0.0),
    "volume": ("Volume", "Output", -24.0, 12.0, "lin", "dB", 0.0),
    "velocity": ("Velocity", "Output", 0.0, 1.0, "lin", "%", 0.6),
}
NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def note_name(m):
    r = int(round(m))
    return f"{NOTE_NAMES[r % 12]}{r // 12 - 1}"


def slug(text):
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "preset"


def default_controls(**kw):
    c = {k: v[6] for k, v in CONTROLS.items()}
    for k, v in kw.items():
        if k not in CONTROLS:
            raise KeyError(k)
        lo, hi = CONTROLS[k][2], CONTROLS[k][3]
        c[k] = int(round(v)) if CONTROLS[k][4] == "int" else float(min(max(v, lo), hi))
    return c


# ---- preparing samples ---------------------------------------------------------------------------------

def envelope_db(x, sr, win=0.01):
    """RMS level (dB re the peak) in windows of `win` s: (levels, hop in samples)."""
    hop = max(1, int(win * sr))
    n = len(x) // hop
    if n == 0:
        return np.array([-120.0]), hop
    e = np.sqrt(np.mean(x[: n * hop].reshape(n, hop) ** 2, axis=1) + 1e-20)
    return 20 * np.log10(e / (e.max() + 1e-20)), hop


def trim(x, sr, floor_db=-60.0, pre=0.004, fade=0.02, max_len=None):
    """A note cut to where it sounds: from just before its onset to where it falls under
    floor_db (re its peak), faded out; normalised to a 0.9 peak. Stereo stays stereo."""
    x = np.asarray(x, dtype=np.float64)
    mono = x.mean(axis=1) if x.ndim > 1 else x
    lev, hop = envelope_db(mono, sr, 0.005)
    on = np.nonzero(lev > -40)[0]
    if not len(on):
        return x[:0]
    a = max(0, on[0] * hop - int(pre * sr))
    above = np.nonzero(lev > floor_db)[0]
    b = min(len(x), (above[-1] + 1) * hop)
    if max_len:
        b = min(b, a + int(max_len * sr))
    y = x[a:b].copy()
    shape = (slice(None),) + ((None,) if y.ndim > 1 else ())
    nf = min(len(y), int(fade * sr))
    if nf > 1:
        y[-nf:] *= (np.cos(np.linspace(0, np.pi / 2, nf)) ** 2)[shape]
    ni = min(len(y), int(0.0015 * sr))
    if ni > 1:
        y[:ni] *= np.linspace(0, 1, ni)[shape]                  # (no click at the cut)
    peak = np.max(np.abs(y)) if len(y) else 0
    return (0.9 * y / peak) if peak > 0 else y


def find_loop(x, sr, f0=None, t_min=None, t_max=None, length=None):
    """Loop points (start, end: samples) in the steady part of a sustained sound, and the
    sound with the loop's seam crossfaded (the end blends into what follows the start), so
    it repeats without a click. Searched between t_min and t_max (s); the loop is a whole
    number of periods of f0 (when known), about `length` s long (default 0.25-1 s)."""
    x = np.asarray(x, dtype=np.float64)
    n = len(x)
    t_min = 0.3 * n / sr if t_min is None else t_min
    t_max = 0.92 * n / sr if t_max is None else t_max
    a0, a1 = int(t_min * sr), int(t_max * sr)
    if a1 - a0 < int(0.12 * sr):
        return None, x
    span = a1 - a0
    L = int(length * sr) if length else int(min(1.0, max(0.25, 0.5 * span / sr)) * sr)
    L = min(L, int(0.8 * span))
    if f0:
        per = sr / f0
        L = max(int(round(round(L / per) * per)), int(round(per)))
    W = max(64, min(int(0.02 * sr), L // 4))
    best, best_c = None, -2.0
    for s in np.linspace(a0 + W, a1 - L - W, 40).astype(int):
        if s < W or s + L + W > n:
            continue
        for d in range(-8, 9, 2) if not f0 else (0,):
            e = s + L + d
            u, v = x[s - W:s + W], x[e - W:e + W]
            c = float(np.dot(u, v) / (np.linalg.norm(u) * np.linalg.norm(v) + 1e-12))
            ra = np.sqrt(np.mean(x[max(0, s - 4 * W):s + 4 * W] ** 2)) + 1e-12     # (the same level at both ends:
            rb = np.sqrt(np.mean(x[e - 4 * W:min(n, e + 4 * W)] ** 2)) + 1e-12     # no pulse as the loop repeats)
            c -= 0.08 * abs(20 * np.log10(rb / ra))
            if c > best_c:
                best, best_c = (s, e), c
    if best is None:
        return None, x
    s, e = best
    y = x.copy()
    X = min(int(0.1 * sr), (e - s) // 3)                   # crossfade: the loop's last X samples fade into what precedes s
    if X > 8:
        w = np.sin(np.linspace(0, np.pi / 2, X)) ** 2
        y[e - X:e] = y[e - X:e] * (1 - w) + x[s - X:s] * w
    k = min(len(y) - e, len(x) - s)                      # after the loop end: what follows the start (a player
    y[e:e + k] = x[s:s + k]                              # interpolating across the end reads the start's continuation)
    return (s, e), y


def zone_from_note(x, sr, midi, loop=False, f0=None, max_len=6.0, floor_db=-60.0):
    """A note (samples) -> a zone {root, tune, audio, loop, ...}: root = the nearest key,
    tune = its offset (cents). loop=True finds loop points in its steady part."""
    root = int(round(midi))
    y = trim(x, sr, floor_db=floor_db, max_len=max_len)
    z = dict(root=root, lo=root, hi=root, tune=round(100.0 * (midi - root), 1), gain=0.0, loop=None, audio=y.astype(np.float32), sr=sr)
    if loop and len(y) > 0.3 * sr:
        pts, y2 = find_loop(y, sr, f0 or 440.0 * 2 ** ((midi - 69) / 12))
        if pts:
            z["audio"] = y2[: pts[1] + int(0.05 * sr)].astype(np.float32)   # (nothing after the loop is ever played)
            z["loop"] = [round(pts[0] / sr, 5), round(pts[1] / sr, 5)]
    return z


def spread_zones(zones, lo=0, hi=127):
    """Key ranges: each zone from halfway to the previous root to halfway to the next (within
    its velocity layer: zones with the same vlo..vhi)."""
    layers = {}
    for z in zones:
        layers.setdefault((z.get("vlo"), z.get("vhi")), []).append(z)
    out = []
    for _k, zl in sorted(layers.items(), key=lambda kv: (kv[0][0] or 0.0)):
        zs = sorted(zl, key=lambda z: z["root"])
        for i, z in enumerate(zs):
            z["lo"] = lo if i == 0 else (zs[i - 1]["root"] + z["root"]) // 2 + 1
            z["hi"] = hi if i == len(zs) - 1 else (z["root"] + zs[i + 1]["root"]) // 2
        out += zs
    return out


# ---- the preset --------------------------------------------------------------------------------------------

def sampler_preset(name, category, zones, family=None, tags=(), source=None, quality=None, pid=None, controls=None,
                   description="", kit=None, one_shot=False, timbre=None, version=None):
    """A sampler preset from zones (zone_from_note()) -- or, for a drum kit, `kit`:
    {midi key: dict(name, audio, sr, gain, group)}. Audio stays in the zones until
    write_preset_files() encodes it."""
    p = dict(format=FORMAT, id=pid or slug(name), name=name, family=family or category, category=category,
             version=version or name, tags=list(tags), description=description, source=source or {}, quality=quality,
             engine="sampler", sampler=dict(zones=zones, kit=kit, oneShot=bool(one_shot or kit)),
             controls=default_controls(**(controls or {})))
    if timbre:
        p["timbre"] = timbre
    return p


def _audio_items(p):
    """(where, audio, sr) for every sample of a preset, in order: zones, then kit pieces."""
    out = []
    for z in p["sampler"].get("zones") or []:
        out.append(z)
    kit = p["sampler"].get("kit") or {}
    for k in sorted(kit, key=lambda k: int(k)):
        out.append(kit[k])
    return out


def encode_preset_samples(p, bitrate=80, encoder=None, vbr=None, rate=None):
    """Encode the audio of a preset's zones / kit pieces as MP3 (base64); the zones then
    refer to their sample by index (a kit piece with `same_as` shares another key's sample).
    Returns the list of base64 strings."""
    from .audio_io import encode_mp3
    to = None if p["sampler"].get("kit") else rate                      # (drums keep their top: the source's rate)
    enc = encoder or (lambda y, sr: encode_mp3(y, sr, bitrate=bitrate, vbr=vbr, rate=to if to and to < sr else None))
    b64, rate = [], None
    for it in _audio_items(p):
        if "audio" in it:
            y, sr = it.pop("audio"), it.pop("sr")
            it["len"] = round(len(y) / float(sr), 4)
            b64.append(base64.b64encode(enc(y, sr)).decode("ascii"))
            it["sample"] = len(b64) - 1
            rate = rate or (to if to and to < sr else sr)
    kit = p["sampler"].get("kit") or {}
    for k, it in kit.items():
        if "same_as" in it:
            src = kit[it.pop("same_as")]
            it["sample"], it["len"] = src["sample"], src.get("len")
    p["sampler"]["count"] = len(b64)
    p["sampler"]["rate"] = rate
    return b64


def preset_json(p, pretty=False):
    def clean(o):
        if isinstance(o, float):
            return None if (math.isnan(o) or math.isinf(o)) else round(o, 6)
        if isinstance(o, dict):
            return {str(k): clean(v) for k, v in o.items() if not isinstance(v, np.ndarray)}
        if isinstance(o, (list, tuple)):
            return [clean(v) for v in o]
        if isinstance(o, (np.floating,)):
            return clean(float(o))
        if isinstance(o, (np.integer,)):
            return int(o)
        return o
    if p.get("timbre") is not None and not isinstance(p["timbre"], str):
        from .timbre import to_json
        p = dict(p, timbre=json.loads(to_json(p["timbre"])))
    return json.dumps(clean(p), indent=1 if pretty else None, separators=None if pretty else (",", ":"), ensure_ascii=False)


def samples_script(pid, b64, mime="audio/mpeg"):
    """The samples of a preset as a script a page opened from disk can load."""
    data = json.dumps(["data:%s;base64,%s" % (mime, s) for s in b64])
    return ("/* RockShiny Studio samples: %s (%s) */\n(window.RSStudioSamples = window.RSStudioSamples || []).push([%s,%s]);\n"
            % (pid, SAMPLES_FORMAT, json.dumps(pid), data))


def read_samples_script(path):
    """(id, [base64, ...]) of a samples script."""
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    m = re.search(r"\.push\(\[(\".*?\"),(\[.*\])\]\);", txt, re.S)
    if not m:
        raise ValueError("not a samples script: " + path)
    return json.loads(m.group(1)), [u.split(",", 1)[1] for u in json.loads(m.group(2))]


def write_preset_files(p, outdir, bitrate=80, b64=None, vbr=SAMPLE_VBR, rate=SAMPLE_RATE):
    """<outdir>/<family>/<id>.json and <outdir>/samples/<id>.js; returns (json path, samples path)."""
    if b64 is None:
        b64 = encode_preset_samples(p, bitrate=bitrate, vbr=vbr, rate=rate)
    rel = "samples/%s.js" % p["id"]
    p["sampler"]["samples"] = rel
    os.makedirs(os.path.join(outdir, "samples"), exist_ok=True)
    with open(os.path.join(outdir, rel), "w", encoding="utf-8") as f:
        f.write(samples_script(p["id"], b64))
    sub = os.path.join(outdir, slug(p["family"]))
    os.makedirs(sub, exist_ok=True)
    jp = os.path.join(sub, p["id"] + ".json")
    with open(jp, "w", encoding="utf-8") as f:
        f.write(preset_json(p) + "\n")
    return jp, os.path.join(outdir, rel)


def load_preset(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def preset_sample_data(p, root):
    """The base64 samples of a preset written under `root` (its samples script)."""
    rel = p["sampler"].get("samples")
    if not rel:
        return []
    return read_samples_script(os.path.join(root, rel))[1]


# ---- the reference sampler (numpy): what the page plays, for tests and renders ---------------------------------

def decode_samples(b64):
    from .audio_io import decode_bytes
    out = []
    for s in b64:
        y, sr = decode_bytes(base64.b64decode(s), ".mp3", mono=True)
        out.append((y.astype(np.float64), sr))
    return out


def pick_zone(zones, midi, velocity=None):
    """The zone a note plays: of the zones for its velocity (a zone's vlo..vhi, 0..1: velocity
    layers; zones without them take every velocity), the one whose key range holds the note,
    else the nearest root."""
    if velocity is not None:
        layer = [z for z in zones if z.get("vlo", 0.0) <= velocity <= z.get("vhi", 1.0)]
        zones = layer or zones
    inside = [z for z in zones if z["lo"] <= midi <= z["hi"]]
    if inside:
        return min(inside, key=lambda z: abs(z["root"] - midi))
    return min(zones, key=lambda z: abs(z["root"] - midi)) if zones else None


def adsr_gain(t, c, gate, natural_release=None):
    """The controls' envelope on top of the sample's own: a fade-in over `attack`, a fall
    from 1 to `sustain` over `decay` (time constant decay / 5, i.e. -43 dB in `decay` when
    sustain is 0), and after the key is let go a release to silence over `release` (s)."""
    a, d, s, r = max(c["attack"], 0.0), max(c["decay"], 1e-3), c["sustain"], max(c["release"], 1e-3)
    g = np.ones_like(t)
    if a > 0:
        g *= np.clip(t / a, 0, 1)
    g *= s + (1 - s) * np.exp(-np.maximum(t - a, 0) / (d / 5.0))
    if gate is not None:
        at = gate
        g_at = (min(at / a, 1.0) if a > 0 else 1.0) * (s + (1 - s) * math.exp(-max(at - a, 0) / (d / 5.0)))
        rel = t >= at
        g[rel] = g_at * np.exp(-(t[rel] - at) / (r / 6.9))    # (-60 dB in `release`)
    return g


def render_sampler(p, midi=60, gate=1.0, velocity=0.8, sr=None, tail=None, samples=None):
    """Play one note of a sampler preset (numpy): resampled zone, loop while held, the
    controls' envelope, tone (a low-pass), volume. Returns (samples, sample rate).
    `samples`: decode_samples() of the preset's data (else read from nothing: an error)."""
    if samples is None:
        raise ValueError("render_sampler() needs the decoded samples (decode_samples())")
    c = dict(default_controls(), **(p.get("controls") or {}))
    sp = p["sampler"]
    if sp.get("kit"):
        piece = (sp["kit"] or {}).get(str(int(midi))) or (sp["kit"] or {}).get(int(midi))
        if piece is None:
            return np.zeros(1), samples[0][1] if samples else 44100
        y, rate = samples[piece["sample"]]
        out = y * 10 ** (piece.get("gain", 0.0) / 20)
        out = out * (1 - c["velocity"] + c["velocity"] * velocity) * 10 ** (c["volume"] / 20)
        return out, rate
    z = pick_zone(sp["zones"], midi + 12 * int(c["octave"]), velocity)
    y, rate = samples[z["sample"]]
    sr = sr or rate
    played = midi + 12 * int(c["octave"]) + c["tune"] / 100.0
    ratio = 2 ** ((played - z["root"] - z.get("tune", 0) / 100.0) / 12) * rate / sr
    loop = z.get("loop")
    dur = (gate if gate is not None else len(y) / rate / ratio) + (tail if tail is not None else c["release"] + 0.05)
    n = int(dur * sr)
    pos = np.arange(n) * ratio                                     # source positions (samples)
    if c["vibrato"] > 0:
        t = np.arange(n) / sr
        dev = 2 ** (c["vibrato"] / 1200 * np.sin(2 * np.pi * c["rate"] * t)) - 1
        pos = pos + np.cumsum(dev) * ratio
    if loop:
        ls, le = loop[0] * rate, loop[1] * rate
        over = pos >= le
        pos[over] = ls + np.mod(pos[over] - ls, le - ls)
    inside = pos < len(y) - 1
    i0 = np.floor(pos[inside]).astype(int)
    fr = pos[inside] - i0
    out = np.zeros(n)
    out[inside] = y[i0] * (1 - fr) + y[i0 + 1] * fr
    t = np.arange(n) / sr
    out *= adsr_gain(t, c, gate)
    if c["cutoff"] < 19000:                                        # (a one-pole low-pass, twice)
        k = math.exp(-2 * math.pi * c["cutoff"] / sr)
        for _ in range(2):
            acc, res = 0.0, np.empty_like(out)
            for i in range(n):
                acc = (1 - k) * out[i] + k * acc
                res[i] = acc
            out = res
    vel = 1 - c["velocity"] + c["velocity"] * velocity
    out *= vel * 10 ** ((c["volume"] + z.get("gain", 0.0)) / 20)
    return out, sr
