"""
synth.py -- additive synthesis: the reference for what a timbre sounds like.

(The model ran in the browser too in RockShiny Studio 0.2; the page now plays sampler presets);
this is its numpy twin, used to make test fixtures with a known truth and to
check that extract -> render -> extract gives the timbre back.

Envelope (ADSR), the shape everything in the Studio agrees on, in seconds from
the note-on and linear amplitude (1 = the peak):

  attack   linear ramp 0 -> 1 in `attack`
  decay    exponential approach to `sustain`; `decay` is the time it takes to
           get within 60 dB of it (Web Audio: setTargetAtTime(S, tA, decay / ln 1000))
  sustain  held while the key is down (until `gate`)
  release  exponential fall from the level at the gate; `release` is the time
           it takes to fall 60 dB (setTargetAtTime(0, gate, release / ln 1000))

A plucked or struck sound is sustain 0: it dies away over `decay` even while
the key is held (decay = its 60 dB decay time, T60).

Harmonics: amplitude `amp[h]` (relative; the strongest is 1) at frequency
h * f0 * sqrt(1 + B h^2) (B: inharmonicity, stiff strings). Played at another
pitch, `formants=True` keeps the spectral envelope where it is (the body's
resonances stay put, as when a real instrument plays another note); False
keeps each harmonic's amplitude (the whole spectrum moves with the pitch).
"""
import math

import numpy as np

LN1000 = math.log(1000.0)          # 60 dB: decay and release times are 60 dB times
DEFAULT_RELEASE = 0.1              # s, when a sound's release was not measured


def adsr_level(t, attack, decay, sustain, release, gate):
    """Envelope level at times `t` (s from the note-on; array or scalar), key up at `gate`."""
    t = np.asarray(t, dtype=np.float64)
    A, S = max(float(attack), 0.0), min(max(float(sustain), 0.0), 1.0)
    tau_d, tau_r = max(float(decay), 0.0) / LN1000, max(float(release), 0.0) / LN1000

    def held(u):                                   # the level while the key is down
        u = np.asarray(u, dtype=np.float64)
        up = np.clip(u / A, 0.0, 1.0) if A > 0 else np.ones_like(u)
        if tau_d > 0:
            down = S + (1.0 - S) * np.exp(-np.maximum(u - A, 0.0) / tau_d)
        else:
            down = np.full_like(u, S)
        return np.where(u < 0, 0.0, np.where(u < A, up, down))

    gate = max(float(gate), 0.0)
    off = float(held(gate))
    if tau_r > 0:
        rel = off * np.exp(-np.maximum(t - gate, 0.0) / tau_r)
    else:
        rel = np.zeros_like(t)
    return np.where(t < gate, held(t), rel)


def note_length(adsr, gate):
    """Seconds from the note-on until the note is 60 dB down: the release after the
    gate, or (sustain 0) the end of the decay if that comes first."""
    end = gate + _release(adsr)
    if adsr["sustain"] <= 0:
        end = min(end, adsr["attack"] + adsr["decay"])
    return end


def _release(adsr):
    r = adsr.get("release")
    return DEFAULT_RELEASE if r is None else float(r)


# ---- harmonic amplitudes at any pitch -------------------------------------------------------

def _envelope_points(h):
    """(log f, log amp) of the harmonics that are present (amp > 0), sorted by frequency."""
    f = np.asarray(h["freq"], dtype=np.float64)
    a = np.asarray(h["amp"], dtype=np.float64)
    ok = (a > 0) & (f > 0)
    order = np.argsort(f[ok])
    return np.log(f[ok][order]), np.log(a[ok][order])


def spectral_envelope(h, freqs):
    """The spectral envelope through the harmonics that are present, at `freqs` (Hz):
    log-amplitude interpolated over log-frequency; below the lowest harmonic it is
    flat, above the highest it continues with the slope of the top harmonics
    (between 0 and -48 dB per octave)."""
    lf, la = _envelope_points(h)
    freqs = np.asarray(freqs, dtype=np.float64)
    if not len(lf):
        return np.zeros_like(freqs)
    x = np.log(np.maximum(freqs, 1e-9))
    y = np.interp(x, lf, la)                         # flat beyond both ends ...
    k = min(4, len(lf))
    if k >= 2:                                       # ... except the top, which rolls off
        slope = np.polyfit(lf[-k:], la[-k:], 1)[0]
    else:
        slope = -12.0 / 20.0 * math.log(10) / math.log(2)   # -12 dB / octave in ln(amp) per ln(f)
    slope = min(0.0, max(slope, -48.0 / 20.0 * math.log(10) / math.log(2)))
    top = x > lf[-1]
    y[top] = la[-1] + slope * (x[top] - lf[-1])
    return np.exp(y)


def harmonic_amps(timbre, f0, formants=True, max_freq=20000.0):
    """Amplitudes of harmonics 1..N of `timbre` played at `f0` Hz (N = harmonics
    measured; those above `max_freq` are 0). Not normalised."""
    h = timbre["harmonics"]
    n = np.asarray(h["n"], dtype=np.float64)
    amp = np.asarray(h["amp"], dtype=np.float64)
    src = float((timbre.get("pitch") or {}).get("f0") or 0.0)
    B = float((timbre.get("pitch") or {}).get("inharmonicity") or 0.0)
    freq_new = n * f0 * np.sqrt(1.0 + B * n * n)
    if formants and src > 0:
        freq_src = n * src * np.sqrt(1.0 + B * n * n)
        e_src = spectral_envelope(h, freq_src)
        e_new = spectral_envelope(h, freq_new)
        out = np.where(e_src > 0, amp * e_new / np.where(e_src > 0, e_src, 1.0), 0.0)
    else:
        out = amp.copy()
    out[freq_new >= max_freq] = 0.0
    return out


# ---- a preset's controls: what the synth plays ---------------------------------------------------
#
# Partial h of a note at f0 has
#   level  = harmonic_amps(timbre, f0, formants)[h]            the measured partial, formants kept or not
#          * 10 ^ (brightness * log2(h) / 20)                   tilt: dB per octave of partial number
#          * 10 ^ (-hollow / 20)  if h is even                  the even partials down (a hollow sound)
#          * 10 ^ (partialDb[h] / 20)                           the partial's own edit
#          * (h <= partials)                                    how many partials are played
#   frequency = h f0 sqrt(1 + inharmonicity h^2), moved by the sweep, the vibrato and the unison detune.

def partial_levels(timbre, f0, controls, max_freq=20000.0):
    """The levels of partials 1..N of a note at f0 Hz played with `controls` (not normalised)."""
    c = controls
    B = float(c.get("inharmonicity", 0.0) or 0.0)
    t = dict(timbre, pitch=dict(timbre.get("pitch") or {}, inharmonicity=B))
    a = harmonic_amps(t, f0, formants=bool(c.get("formants", True)), max_freq=max_freq)
    h = np.arange(1, len(a) + 1, dtype=np.float64)
    a = a * 10.0 ** (float(c.get("brightness", 0.0)) * np.log2(h) / 20.0)
    a = np.where(h % 2 == 0, a * 10.0 ** (-float(c.get("hollow", 0.0)) / 20.0), a)
    pdb = np.zeros(len(a))
    edits = c.get("partialDb") or []
    pdb[:min(len(a), len(edits))] = np.asarray(edits[:len(a)], dtype=np.float64)
    a = a * 10.0 ** (pdb / 20.0)
    a[h > int(c.get("partials", len(a)))] = 0.0
    return a


def noise_density(bands_f, bands_db, f, iterations=4):
    """Power density (dB) at frequencies f for noise whose third-octave band powers are
    bands_db (dB, relative; -120: empty): log-frequency interpolation between the bands'
    centres, corrected band by band (a few times) until the bands' powers are the target's
    -- a steep spectrum (a snare's high-passed edge) would otherwise be off by several dB."""
    bf = np.asarray(bands_f, dtype=np.float64)
    tdb = np.asarray(bands_db, dtype=np.float64)
    valid = tdb > -120
    lf, lx = np.log(bf), np.log(np.maximum(f, 1e-9))
    edges = [(f >= a) & (f < b) for a, b in zip(bf * 2 ** (-1 / 6.0), bf * 2 ** (1 / 6.0))]
    dens = np.where(valid, tdb - 10.0 * np.log10(bf), -300.0)
    for _ in range(iterations):
        d = np.interp(lx, lf, dens, left=-300, right=-300)
        p = 10.0 ** (d / 10.0)
        bp = np.array([p[m].sum() if m.any() else 0.0 for m in edges])
        ok = valid & (bp > 0)
        if not ok.any():
            break
        bdb = 10.0 * np.log10(np.maximum(bp, 1e-300))
        err = (tdb - tdb[ok].max()) - (bdb - bdb[ok].max())
        dens = np.where(ok, dens + err, dens)
    return np.interp(lx, lf, dens, left=-300, right=-300)


def shaped_noise(bands_f, bands_db, n, sr, seed=1, rate=1.0):
    """n samples of noise whose third-octave band powers are bands_db (noise_density()),
    RMS 1. `rate` shifts the spectrum (as playing the noise faster)."""
    rng = np.random.default_rng(seed)
    N = 1 << int(math.ceil(math.log2(max(n, 2))))
    f = np.fft.rfftfreq(N, 1.0 / sr)
    mag = 10.0 ** (noise_density(np.asarray(bands_f, dtype=np.float64) * rate, bands_db, f) / 20.0)
    mag[0] = 0.0
    X = mag * np.exp(2j * np.pi * rng.random(len(f)))
    x = np.fft.irfft(X, n=N)[:n]
    rms = float(np.sqrt(np.mean(x * x))) or 1.0
    return x / rms


def unison_offsets(voices, detune):
    """The unison voices' detune (cents), spread evenly around 0."""
    v = max(1, int(voices))
    return [0.0] if v == 1 else list(np.linspace(-detune, detune, v))


def render_preset(preset, midi=None, gate=None, sr=44100, onset=0.1, duration=None, seed=1, gain=0.5):
    """A note played with a preset (presets.py): MIDI note `midi` (default: the sound's own,
    its root), key held `gate` s (default: as measured). Mirrors the browser's synth."""
    c = preset["controls"]
    T = preset["timbre"]
    root = float(c.get("root", 60.0))
    midi = root if midi is None else float(midi)
    midi += 12 * int(c.get("octave", 0))
    f0 = 440.0 * 2 ** ((midi - 69) / 12.0)
    gate = float(c.get("gate", 1.0)) if gate is None else float(gate)
    adsr = {"attack": c["attack"], "decay": c["decay"], "sustain": c["sustain"], "release": c["release"]}
    if duration is None:
        duration = onset + note_length(adsr, gate) + 0.05
    n = int(round(duration * sr))
    t = np.arange(n) / float(sr)
    u = t - onset
    env = adsr_level(u, c["attack"], c["decay"], c["sustain"], c["release"], gate)
    out = np.zeros(n)
    amps = partial_levels(T, f0, c, max_freq=min(20000.0, sr / 2 * 0.98)) if (T.get("pitch") and c.get("tone", True)) else np.zeros(0)
    if len(amps) and amps.sum() > 0:
        rng = np.random.default_rng(seed)
        B = float(c.get("inharmonicity", 0.0) or 0.0)
        H = np.arange(1, len(amps) + 1, dtype=np.float64)
        stretch = H * np.sqrt(1.0 + B * H * H)
        cents = np.zeros(n)
        if c.get("sweep"):
            cents += 100.0 * float(c["sweep"]) * np.exp(-np.maximum(u, 0) / max(float(c.get("sweepTime", 0.03)), 1e-4))
        if c.get("vibrato"):
            cents += float(c["vibrato"]) * np.sin(2 * np.pi * float(c.get("rate", 5.5)) * np.maximum(u, 0))
        norm = math.sqrt(float(np.sum(amps * amps)))
        offs = unison_offsets(c.get("unison", 1), float(c.get("detune", 0.0)))
        for d in offs:
            phase = 2 * np.pi * np.cumsum(f0 * 2.0 ** ((cents + d) / 1200.0)) / sr
            ph0 = rng.uniform(0, 2 * np.pi, len(amps))
            for k, a in enumerate(amps):
                if a > 0 and stretch[k] * f0 < sr / 2 * 0.98:
                    out += (a / norm) * np.sin(stretch[k] * phase + ph0[k])
        out /= math.sqrt(len(offs))
    nz = T.get("noise") or {}
    level = float(c.get("noise", -90.0))
    if level > -60 and nz.get("f") is not None and np.max(nz.get("db", [-120])) > -120:
        rate = 2 ** ((midi - root) / 12.0) if not T.get("pitch") else 1.0
        nzs = 10 ** (level / 20.0) * math.sqrt(0.5) * shaped_noise(nz["f"], nz["db"], n, sr, seed + 7, rate)
        nd = float(c.get("noiseDecay", 0.0) or 0.0)
        if nd > 0:                                     # its own decay (a kick's click): 60 dB in noiseDecay s
            nzs *= np.exp(-np.maximum(u - float(c["attack"]), 0.0) * LN1000 / nd)
        out += nzs
    return gain * 10 ** (float(c.get("volume", 0.0)) / 20.0) * env * out


# ---- rendering ------------------------------------------------------------------------------

def tone(sr, duration, f0, amps, adsr, gate, onset=0.0, inharmonicity=0.0, vibrato=0.0, rate=5.5,
         jitter=0.0, noise=None, seed=1, gain=0.5, phases="random"):
    """One note, additive: harmonics `amps` (h = 1, 2, ...) of `f0` under the ADSR,
    starting at `onset` s in a buffer of `duration` s. The harmonic part has an RMS of
    gain / sqrt(2) at envelope level 1, whatever the harmonics.

      vibrato  depth in cents (sine at `rate` Hz, faded in over 0.3 s, as in the test singer)
      jitter   slow random pitch drift, cents (standard deviation)
      noise    background white noise over the whole buffer, dB re the note's RMS at level 1
               (None: none)
      phases   "random" (seeded) or "zero"
    """
    rng = np.random.default_rng(seed)
    n = int(round(duration * sr))
    t = np.arange(n) / float(sr)
    u = t - onset                                     # time from the note-on
    amps = np.asarray(amps, dtype=np.float64)
    H = np.arange(1, len(amps) + 1, dtype=np.float64)
    stretch = H * np.sqrt(1.0 + inharmonicity * H * H)
    # instantaneous fundamental: vibrato (faded in) + a slow drift
    cents = np.zeros(n)
    if vibrato:
        cents += vibrato * np.sin(rng.uniform(0, 2 * np.pi) + 2 * np.pi * rate * np.maximum(u, 0)) * np.clip(u / 0.3, 0, 1)
    if jitter:
        steps = rng.normal(0.0, 1.0, n // 256 + 2)
        drift = np.zeros_like(steps)
        for i in range(1, len(steps)):                 # AR(1): smooth, with a standard deviation of `jitter`
            drift[i] = 0.9 * drift[i - 1] + math.sqrt(1 - 0.81) * steps[i]
        cents += jitter * np.repeat(drift, 256)[:n]
    f = f0 * np.power(2.0, cents / 1200.0)
    phase = 2 * np.pi * np.cumsum(f) / sr
    ph0 = rng.uniform(0, 2 * np.pi, len(amps)) if phases == "random" else np.zeros(len(amps))
    norm = math.sqrt(float(np.sum(amps * amps))) or 1.0
    x = np.zeros(n)
    nyq = sr / 2.0
    for k, a in enumerate(amps):
        if a == 0 or stretch[k] * f0 >= nyq * 0.98:
            continue
        x += a * np.sin(stretch[k] * phase + ph0[k])
    env = adsr_level(u, adsr["attack"], adsr["decay"], adsr["sustain"], adsr.get("release", DEFAULT_RELEASE), gate)
    x *= gain * env / norm
    if noise is not None:
        x += rng.normal(0.0, 1.0, n) * (gain / math.sqrt(2.0)) * 10 ** (noise / 20.0)
    return x


def render(timbre, f0=None, midi=None, gate=None, sr=44100, onset=0.1, duration=None, formants=True,
           seed=1, gain=0.5):
    """A note played with a timbre (extract_timbre()'s result): at `f0` Hz or MIDI
    note `midi` (default: the timbre's own pitch), key held `gate` s (default: as in
    the sample). Returns float64 samples."""
    p = timbre.get("pitch") or {}
    if f0 is None:
        f0 = 440.0 * 2 ** ((midi - 69) / 12.0) if midi is not None else p.get("f0")
    if not f0:
        raise ValueError("this timbre has no pitch: give f0 or midi")
    a = timbre["adsr"]
    gate = a["gate"] if gate is None else gate
    release = a["release"] if a.get("release") is not None else DEFAULT_RELEASE
    if duration is None:
        duration = onset + note_length(dict(a, release=release), gate) + 0.05
    amps = harmonic_amps(timbre, f0, formants=formants, max_freq=min(20000.0, sr / 2.0 * 0.98))
    adsr = {"attack": a["attack"], "decay": a["decay"], "sustain": a["sustain"], "release": release}
    return tone(sr, duration, f0, amps, adsr, gate, onset=onset, inharmonicity=float(p.get("inharmonicity") or 0.0),
                seed=seed, gain=gain)
