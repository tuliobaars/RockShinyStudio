"""
stdlib.py -- the standard instruments of the preset library, made from scratch: each
one a model of how the instrument makes its sound, rendered note by note into
multi-samples (sampler.py) -- the way a sampled instrument library is recorded.

Families and their versions (GarageBand's browser: pick a family, then a version):

  Keyboards   Grand Piano, Bright Piano, Electric Piano, Harpsichord, Jazz Organ,
              Rock Organ, Church Organ, Accordion
  Mallets     Vibraphone, Marimba, Glockenspiel, Celesta
  Guitars     Steel-String Acoustic, Nylon-String Classical, Clean Electric, Crunch Guitar,
              Distortion Guitar
  Bass        Finger Bass, Pick Bass, Upright Bass, Synth Bass, Sub Bass
  Strings     String Ensemble, Slow Strings, Solo Violin, Solo Cello, Pizzicato Strings
  Brass       Trumpet, Trombone, French Horn, Brass Section
  Woodwinds   Flute, Clarinet, Alto Sax, Oboe
  Synths      Saw Lead, Square Lead, Supersaw, Warm Pad, Glass Pad, Pluck Synth, Chiptune
  Voices      Choir Aah, Choir Ooh, Solo Voice
  Drums       Acoustic Kit, Electronic Kit (808), Dance Kit (909)

The models:
  * struck and plucked strings, mallets: modal synthesis -- every partial a damped sine
    at its own frequency (stiff strings: f_n = n f0 sqrt(1 + B n^2)) and decay (higher
    partials die sooner), its level set by where the string is struck / plucked (a comb)
    and by the hammer / pick / finger; several strings per note detuned by a fraction of
    a cent (the slow beating of a real piano); hammer, pick and finger noise; a body's
    resonances (a guitar's, a violin's) as an equaliser;
  * bowed, blown and sung sounds, organs, synths: additive synthesis with time-varying
    partials -- the filter of a synth, the brightness of brass that grows with loudness,
    formants of a voice, a violin's body, are all levels of partials; unison voices with
    their own detuning and vibrato (an ensemble, a choir, a supersaw); breath and bow noise;
  * electric piano: FM (a decaying modulation index: the bark of a tine), with its bell;
  * drums: membranes (pitch glides, modes), snare wires and cymbals (filtered noise and
    clusters of inharmonic partials), the analogue 808 / 909 circuits' recipes.

Sustained sounds get loop points (sampler.find_loop()), so a held note holds.

  for p in standard_presets(): ...            # the presets with their audio (for write_preset_files())
  y = render_note("grand-piano", 60)          # one note of a model (numpy, 44.1 kHz)
"""
import math

import numpy as np

from .sampler import find_loop, sampler_preset, spread_zones, trim

SR = 44100


def hz(m):
    return 440.0 * 2.0 ** ((m - 69) / 12.0)


def _t(dur, sr=SR):
    return np.arange(int(dur * sr)) / sr


def _rng(seed):
    return np.random.default_rng(int(round(seed * 100)) % (2 ** 32))


# ---- building blocks ------------------------------------------------------------------------------------

def modal(freqs, amps, t60s, dur, sr=SR, phases=None, attack=0.0015, t60b=None, mix_b=0.0):
    """A sum of damped sines (a struck / plucked resonator): freqs (Hz), amps, t60s (s, to -60 dB).
    With t60b, each partial decays in two stages: (1 - mix_b) at t60 and mix_b at t60b (a piano's
    prompt sound and aftersound). A partial is computed only while it is above -90 dB."""
    n_all = int(dur * sr)
    out = np.zeros(n_all)
    ph = phases if phases is not None else np.zeros(len(freqs))
    tb = t60b if t60b is not None else [None] * len(freqs)
    amax = max([a for a in amps if a > 0] or [1.0])
    for f, a, T, p, T2 in zip(freqs, amps, t60s, ph, tb):
        if a <= 1e-4 * amax or f <= 0 or f >= 0.46 * sr:
            continue
        T = max(T, 1e-3)
        life = max(T, T2 or 0) * 1.5                           # (-90 dB)
        n = min(n_all, int(life * sr) + 1)
        t = np.arange(n) / sr
        e = np.exp(-6.908 * t / T)
        if T2:
            e = (1 - mix_b) * e + mix_b * np.exp(-6.908 * t / T2)
        out[:n] += a * e * np.sin(2 * np.pi * f * t + p)
    if attack > 0:
        k = min(n_all, int(attack * sr))
        out[:k] *= np.sin(np.linspace(0, np.pi / 2, k)) ** 2
    return out


def additive(f0, dur, levels, sr=SR, ratios=None, vib_depth=0.0, vib_rate=5.5, vib_delay=0.0, vib_phase=0.0,
             detune=0.0, phases=None, ctrl=64, pitch_env=None):
    """Harmonic (or given-ratio) partials whose levels change with time: levels(n_idx, t_ctrl,
    freqs) -> array (partials x control frames). The pitch moves with vibrato (depth cents,
    rate Hz, fading in after vib_delay), a detune (cents) and pitch_env(t) (cents)."""
    n_samp = int(dur * sr)
    t = np.arange(n_samp) / sr
    cents = np.full(n_samp, float(detune))
    if vib_depth > 0:
        fade = np.clip((t - vib_delay) / 0.35, 0, 1)
        cents = cents + vib_depth * fade * np.sin(2 * np.pi * vib_rate * t + vib_phase)
    if pitch_env is not None:
        cents = cents + pitch_env(t)
    inst = f0 * 2.0 ** (cents / 1200.0)
    phase1 = 2 * np.pi * np.cumsum(inst) / sr                          # the fundamental's phase
    if ratios is None:
        nmax = max(1, int(0.45 * sr / (f0 * 2 ** (max(cents.max(), 0) / 1200))))
        ratios = np.arange(1, min(nmax, 80) + 1, dtype=float)
    ratios = np.asarray(ratios, dtype=float)
    ratios = ratios[ratios * f0 * 2 ** (max(cents.max(), 0) / 1200) < 0.46 * sr]
    tc = np.arange(0, n_samp + ctrl, ctrl) / sr
    L = levels(np.arange(len(ratios)), tc, ratios * f0)                  # (partials, frames)
    out = np.zeros(n_samp)
    ph = phases if phases is not None else np.zeros(len(ratios))
    idx = np.arange(n_samp) / ctrl
    for k, r in enumerate(ratios):
        if not np.any(L[k] > 1e-5):
            continue
        a = np.interp(idx, np.arange(L.shape[1]), L[k])
        out += a * np.sin(r * phase1 + ph[k % len(ph)])
    return out


def noise(dur, sr=SR, seed=1):
    return _rng(seed).standard_normal(int(dur * sr))


def eq(x, sr, gain):
    """A static filter (zero phase): gain(freqs) -> linear gains, applied in the frequency domain."""
    n = len(x)
    if n == 0:
        return x
    N = 1 << int(math.ceil(math.log2(n + 1)))
    X = np.fft.rfft(x, N)
    f = np.fft.rfftfreq(N, 1 / sr)
    return np.fft.irfft(X * gain(f), N)[:n]


def peak(f, fc, db, q):
    """A resonance (dB) at fc with quality q, as a gain curve over f."""
    bw = fc / q
    return 10 ** (db / 20 * 1.0 / (1 + ((f - fc) / (bw / 2)) ** 2))


def lowpass(f, fc, order=2):
    return 1.0 / np.sqrt(1 + (f / fc) ** (2 * order))


def highpass(f, fc, order=2):
    return 1.0 / np.sqrt(1 + (fc / np.maximum(f, 1e-3)) ** (2 * order))


def bandpass(f, lo, hi, order=2):
    return lowpass(f, hi, order) * highpass(f, lo, order)


def env_exp(t, t60):
    return np.exp(-6.908 * t / t60)


def ramp(t, attack):
    return np.clip(t / max(attack, 1e-4), 0, 1) ** 1.5 if attack > 0 else np.ones_like(t)


def burst(dur, sr, seed, decay, band=None, lp=None):
    """A noise burst that decays (time constant `decay` s), optionally band-limited."""
    x = noise(dur, sr, seed) * np.exp(-_t(dur, sr) / decay)
    if band:
        x = eq(x, sr, lambda f: bandpass(f, band[0], band[1]))
    elif lp:
        x = eq(x, sr, lambda f: lowpass(f, lp))
    return x


def formants(f, spec):
    """A vowel's (or a body's) resonances [(fc, bandwidth, dB)] as a gain curve."""
    g = np.ones_like(f)
    for fc, bw, db in spec:
        g = g + (10 ** (db / 20) - 1) / (1 + ((f - fc) / (bw / 2)) ** 2)
    return g


def saturate(x, drive):
    return np.tanh(drive * x) / math.tanh(drive) if drive > 0 else x


def norm(x, level=0.9):
    p = np.max(np.abs(x)) if len(x) else 0
    return x * (level / p) if p > 0 else x


# ---- struck and plucked strings -----------------------------------------------------------------------------

def string_pluck(m, beta, tilt, t1, loss_f, B=2e-5, seed=1, dur=3.0, pickup=None, body=None, pick_noise=0.0,
                 pick_band=(2000, 9000), polar=True):
    """A plucked string: partials shaped by the pluck point (beta), a tilt (n^-tilt), a pickup
    position (a comb), decays t1 / (1 + (f_n / loss_f)^1.5); two polarisations a third of a
    cent apart; a pick's click; a body (an equaliser)."""
    f0 = hz(m)
    n = np.arange(1, 81)
    fn = n * f0 * np.sqrt(1 + B * n ** 2)
    amp = np.abs(np.sin(np.pi * n * beta)) * n ** -tilt
    if pickup:
        amp = amp * (0.25 + np.abs(np.sin(np.pi * n * pickup)))
    T = t1 / (1 + (fn / loss_f) ** 1.5)
    rng = _rng(seed + m)
    x = modal(fn, amp, T, dur, phases=rng.uniform(0, 0.3, len(n)))
    if polar:
        x = 0.7 * x + 0.3 * modal(fn * 2 ** (0.35 / 1200), amp, T * 1.3, dur, phases=rng.uniform(0, 0.3, len(n)))
    if pick_noise:
        b = burst(0.03, SR, seed + 3 * m, 0.003, band=pick_band) * pick_noise
        x[:len(b)] += b
    if body:
        x = eq(x, SR, body)
    return x


GUITAR_BODY = lambda f: peak(f, 100, 6, 3) * peak(f, 205, 4, 3) * peak(f, 410, 3, 2) * peak(f, 800, -2, 2) * peak(f, 2500, 2, 1.5)
NYLON_BODY = lambda f: peak(f, 95, 5, 3) * peak(f, 200, 4, 3) * peak(f, 420, 2, 2) * lowpass(f, 5500, 1)
VIOLIN_BODY = lambda f: peak(f, 280, 7, 3) * peak(f, 460, 4, 3) * peak(f, 1000, -3, 2) * peak(f, 2800, 6, 2) * lowpass(f, 7500, 2)
CELLO_BODY = lambda f: peak(f, 110, 4, 2) * peak(f, 220, 6, 3) * peak(f, 600, 3, 2) * peak(f, 1800, 3, 2) * lowpass(f, 5000, 2)
CAB = lambda f: highpass(f, 90, 2) * peak(f, 1600, 4, 1.2) * lowpass(f, 4500, 3)


def guitar(kind, m, seed=1):
    f0 = hz(m)
    if kind == "steel":
        return string_pluck(m, 0.13, 0.85, float(np.clip(7 * 2 ** (-(m - 40) / 24), 1.5, 8)), 2200, 3e-5, seed, 3.2 if m < 60 else 2.4,
                            body=GUITAR_BODY, pick_noise=0.08)
    if kind == "nylon":
        return string_pluck(m, 0.2, 1.2, float(np.clip(5 * 2 ** (-(m - 40) / 24), 1.2, 6)), 1100, 1e-5, seed, 3.0 if m < 60 else 2.2,
                            body=NYLON_BODY, pick_noise=0.02, pick_band=(800, 3000))
    if kind == "clean":
        x = string_pluck(m, 0.11, 0.9, float(np.clip(9 * 2 ** (-(m - 40) / 24), 2, 10)), 2600, 3e-5, seed, 3.4, pickup=0.09,
                         pick_noise=0.05)
        return eq(x, SR, lambda f: highpass(f, 70) * lowpass(f, 6500, 2) * peak(f, 2200, 3, 1.5))
    # overdriven: a long-sustaining electric string through a clipping stage and a cabinet
    drive = 7.0 if kind == "crunch" else 22.0
    x = string_pluck(m, 0.1, 0.8, 30.0, 3000, 3e-5, seed, 3.0, pickup=0.1, pick_noise=0.04, polar=True)
    t = _t(3.0)
    x = x * (1 + 0.004 * np.sin(2 * np.pi * 5.2 * t) * np.clip(t - 0.6, 0, 1))      # (a little hand vibrato)
    x = norm(x, 1.0)
    y = saturate(eq(x, SR, lambda f: highpass(f, 120, 1)), drive)
    body = CAB if kind == "crunch" else (lambda f: CAB(f) * peak(f, 700, -5, 1.2) * peak(f, 3000, 3, 2))
    return eq(y, SR, body)


def bass_note(kind, m, seed=1):
    f0 = hz(m)
    if kind == "finger":
        x = string_pluck(m, 0.3, 1.35, float(np.clip(6 * 2 ** (-(m - 28) / 24), 2, 7)), 700, 1e-5, seed, 3.0, pickup=0.2,
                         pick_noise=0.05, pick_band=(80, 500))
        return eq(x, SR, lambda f: highpass(f, 35) * peak(f, 90, 2, 1.5) * lowpass(f, 4000, 1))
    if kind == "pick":
        x = string_pluck(m, 0.12, 1.0, float(np.clip(5 * 2 ** (-(m - 28) / 24), 1.8, 6)), 1500, 2e-5, seed, 2.8, pickup=0.15,
                         pick_noise=0.1, pick_band=(1500, 6000))
        return eq(x, SR, lambda f: highpass(f, 35) * peak(f, 800, 3, 1.5) * lowpass(f, 5000, 1))
    if kind == "upright":
        x = string_pluck(m, 0.25, 1.5, float(np.clip(2.6 * 2 ** (-(m - 28) / 24), 1.0, 3)), 520, 1e-5, seed, 2.4,
                         pick_noise=0.12, pick_band=(60, 400))
        return eq(x, SR, lambda f: highpass(f, 35) * peak(f, 95, 5, 2) * peak(f, 190, 4, 2) * peak(f, 520, 2, 2) * lowpass(f, 3000, 2))
    if kind == "synth":                                       # a saw through a resonant low-pass that closes
        def lv(k, tc, fr):
            n = k + 1
            fc = 220 + 2200 * np.exp(-tc / 0.22)
            H = 1 / np.sqrt(1 + (fr[:, None] / fc[None, :]) ** 8) * (1 + 1.2 / (1 + ((fr[:, None] - fc[None, :]) / (0.2 * fc[None, :])) ** 2))
            return (1.0 / n)[:, None] * H * np.clip(tc / 0.004, 0, 1)[None, :]
        return additive(f0, 2.0, lv) + 0.4 * additive(f0, 2.0, lv, detune=-8)
    # sub: a sine and a little of its octave, gently saturated
    t = _t(2.0)
    x = np.sin(2 * np.pi * f0 * t) + 0.12 * np.sin(4 * np.pi * f0 * t)
    x *= ramp(t, 0.008)
    return saturate(x, 1.4)


def harpsichord(m, seed=1):
    f0 = hz(m)
    t1 = float(np.clip(6 * 2 ** (-(m - 41) / 24), 1.0, 6))
    x = 0.0
    for dc, lvl, mul in ((-3.0, 0.5, 1), (3.0, 0.5, 1), (0.0, 0.3, 2)):     # two 8' strings and a 4'
        mm = m + 12 * math.log2(mul)
        if hz(mm) > 5000:
            continue
        x = x + lvl * string_pluck(mm + dc / 100, 0.09, 0.45, t1 / mul ** 0.5, 3500, 4e-5, seed + int(mul), 3.0 if m < 60 else 2.0,
                                   pick_noise=0.15, pick_band=(3000, 10000), polar=False)
    return eq(x, SR, lambda f: peak(f, 200, 3, 2) * peak(f, 1000, 2, 1.5) * highpass(f, 60))


def epiano(m, seed=1):
    """A tine electric piano: FM with a decaying index, and the tine's bell."""
    f0 = hz(m)
    dur = 4.0 if m < 60 else 2.8
    t = _t(dur)
    T = float(np.clip(6 * 2 ** (-(m - 40) / 24), 1.5, 7))
    A = env_exp(t, T) * ramp(t, 0.002)
    I = 1.5 * (0.35 + 0.65 * np.exp(-t / 0.25))
    x = A * np.sin(2 * np.pi * f0 * t + I * np.sin(2 * np.pi * f0 * t))
    x += 0.22 * env_exp(t, 0.35) * np.sin(2 * np.pi * min(7.2 * f0, 9000) * t)
    x += 0.05 * env_exp(t, 0.05) * np.sin(2 * np.pi * min(14.1 * f0, 12000) * t)
    return saturate(x, 1.3)


def mallet(kind, m, seed=1):
    f0 = hz(m)
    R = {"vibraphone": ([1, 4.0, 10.0], [1, 0.25, 0.06], [4.0, 1.2, 0.4]),
         "marimba": ([1, 3.93, 9.2], [1, 0.35, 0.12], [1.1, 0.3, 0.1]),
         "glockenspiel": ([1, 2.76, 5.40, 8.93], [1, 0.5, 0.3, 0.15], [3.0, 1.5, 0.8, 0.4]),
         "celesta": ([1, 2.0, 3.0, 4.1], [1, 0.3, 0.12, 0.08], [2.2, 1.0, 0.6, 0.4])}[kind]
    scale = float(np.clip(2 ** (-(m - 60) / 24), 0.4, 2.0))
    fr = [r * f0 for r in R[0]]
    dur = 3.5 if kind != "marimba" else 1.8
    x = modal(fr, R[1], [T * scale for T in R[2]], dur)
    if kind == "vibraphone":
        t = _t(dur)
        x *= 1 - 0.28 * (0.5 - 0.5 * np.cos(2 * np.pi * 5.0 * t))          # the motor's tremolo
    click = burst(0.02, SR, seed + m, 0.002, lp=1200 if kind == "marimba" else 6000) * (0.08 if kind == "marimba" else 0.04)
    x[:len(click)] += click
    return x


# ---- sustained sounds ---------------------------------------------------------------------------------------

def organ(kind, m, seed=1):
    f0 = hz(m)
    dur = 2.4
    t = _t(dur)
    if kind in ("jazz", "rock"):
        foot = [0.5, 1, 1.5, 2, 3, 4, 5, 6, 8]
        bars = [8, 8, 8, 0, 0, 0, 0, 0, 0] if kind == "jazz" else [8, 8, 8, 8, 0, 0, 0, 0, 0]
        x = np.zeros(len(t))
        for r, b in zip(foot, bars):
            if b and r * f0 < 16000:
                x += 10 ** ((b - 8) * 3 / 20) * np.sin(2 * np.pi * r * f0 * t)
        if kind == "rock":                                   # percussion (the 2nd harmonic, decaying) and some drive
            x += 0.8 * env_exp(t, 0.6) * np.sin(4 * np.pi * f0 * t)
            x = saturate(x / 3.0, 1.8)
        click = burst(0.01, SR, seed + m, 0.0015, band=(1000, 8000)) * 0.2
        x[:len(click)] += click * np.max(np.abs(x))
        return x * ramp(t, 0.004), 0.5 * f0
    if kind == "church":
        def lv(k, tc, fr):
            n = k + 1
            a = n ** -1.1 * (1.0 + 0.4 * (n % 2))
            return a[:, None] * (1 - np.exp(-tc / 0.045))[None, :] * lowpass(fr, 5000, 1)[:, None]
        x = additive(f0, dur, lv) + 0.5 * additive(2 * f0, dur, lv, detune=1.5) + 0.3 * additive(4 * f0, dur, lv, detune=-1.0)
        chiff = burst(0.12, SR, seed + m, 0.03, band=(2 * f0, 6 * f0 + 1000)) * 0.15
        x[:len(chiff)] += chiff * np.max(np.abs(x))
        return x, f0
    # accordion: two reeds a few cents apart (the musette's beating), reedy spectrum
    def lv(k, tc, fr):
        n = k + 1
        return (n ** -0.8)[:, None] * formants(fr, [(1200, 900, 8), (2600, 1200, 5)])[:, None] * lowpass(fr, 6000, 1)[:, None] \
            * (1 - np.exp(-tc / 0.03))[None, :]
    x = additive(f0, dur, lv) + 0.8 * additive(f0, dur, lv, detune=12)
    return x, None


def strings(kind, m, seed=1):
    f0 = hz(m)
    dur = 3.2
    rng = _rng(seed + m)
    body = VIOLIN_BODY if kind != "cello" else CELLO_BODY
    if kind == "ensemble":
        voices, att, vd, vr = 8, 0.22, 7.0, 5.5
    else:
        voices, att, vd, vr = 1, 0.12, 14.0, 5.6

    def lv(k, tc, fr):
        n = k + 1
        return (1.0 / n)[:, None] * lowpass(fr, 7000, 2)[:, None] * (1 - np.exp(-tc / att))[None, :]
    x = np.zeros(int(dur * SR))
    for v in range(voices):
        x += additive(f0, dur, lv, vib_depth=vd * rng.uniform(0.7, 1.2), vib_rate=vr * rng.uniform(0.9, 1.1),
                      vib_delay=0.0 if voices > 1 else 0.25, vib_phase=rng.uniform(0, 2 * np.pi),
                      detune=rng.uniform(-7, 7) if voices > 1 else 0.0, phases=rng.uniform(0, 2 * np.pi, 80))
    x = eq(x / voices ** 0.5, SR, body)
    bow = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 2000, 7000)) * (1 - np.exp(-_t(dur) / att))
    x = x + 0.015 * bow * np.max(np.abs(x))
    return x


def brass(kind, m, seed=1):
    """Brass: a bright spectrum that opens during the attack (the "blat") and a formant;
    a lip scoop into the note; vibrato after a moment."""
    f0 = hz(m)
    dur = 2.6
    form, lpf, bright = {"trumpet": ((1300, 900, 7), 8000, 0.55), "trombone": ((650, 500, 6), 5000, 0.7),
                         "horn": ((420, 350, 5), 3000, 1.0)}[kind]

    def lv(k, tc, fr):
        n = k + 1
        opening = 1 - 0.6 * np.exp(-tc / 0.06)                       # brighter once the lips buzz fully
        slope = np.exp(-(n[:, None] - 1) * bright / opening[None, :])
        return slope * formants(fr, [form])[:, None] * lowpass(fr, lpf, 2)[:, None] * (1 - np.exp(-tc / 0.035))[None, :]
    scoop = lambda t: -35 * np.exp(-t / 0.04)
    rng = _rng(seed + m)
    x = additive(f0, dur, lv, vib_depth=6, vib_rate=5.0, vib_delay=0.35, vib_phase=rng.uniform(0, 6.28), pitch_env=scoop)
    x += 0.01 * eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 1000, 5000)) * np.max(np.abs(x))
    return x


def brass_section(m, seed=1):
    rng = _rng(seed + m)
    x = 0.0
    for v, kind in enumerate(["trumpet", "trumpet", "trombone", "trombone"] if m < 72 else ["trumpet"] * 3):
        y = brass(kind, m + rng.uniform(-0.08, 0.08), seed + 11 * v)
        d = int(rng.uniform(0, 0.015) * SR)
        y = np.concatenate([np.zeros(d), y[:len(y) - d]])
        x = x + y
    return x


def woodwind(kind, m, seed=1):
    f0 = hz(m)
    dur = 2.6
    rng = _rng(seed + m)
    if kind == "flute":
        amps = np.array([1, 0.35, 0.12, 0.05, 0.025, 0.012])
        def lv(k, tc, fr):
            return amps[k][:, None] * (1 - np.exp(-tc / 0.06))[None, :]
        x = additive(f0, dur, lv, ratios=np.arange(1, 7), vib_depth=10, vib_rate=5.0, vib_delay=0.3, vib_phase=rng.uniform(0, 6.28))
        breath = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, f0, 6 * f0 + 2000, 1)) * (0.04 + 0.1 * np.exp(-_t(dur) / 0.05))
        return x + breath * np.max(np.abs(x))
    if kind == "clarinet":
        def lv(k, tc, fr):
            n = k + 1
            odd = np.where(n % 2 == 1, 1.0, np.where(fr > 1800, 0.5, 0.08))
            return (odd / n)[:, None] * lowpass(fr, 4500, 2)[:, None] * (1 - np.exp(-tc / 0.04))[None, :]
        x = additive(f0, dur, lv, vib_depth=3, vib_rate=5.0, vib_delay=0.5)
    elif kind == "sax":
        def lv(k, tc, fr):
            n = k + 1
            return (n ** -0.9)[:, None] * formants(fr, [(1000, 700, 7), (2600, 1400, 5)])[:, None] * lowpass(fr, 6000, 2)[:, None] \
                * (1 - np.exp(-tc / 0.035))[None, :]
        x = additive(f0, dur, lv, vib_depth=14, vib_rate=5.4, vib_delay=0.35, vib_phase=rng.uniform(0, 6.28))
    else:                                                    # oboe: nasal, a weak fundamental
        def lv(k, tc, fr):
            n = k + 1
            a = np.where(n == 1, 0.35, n ** -0.6)
            return a[:, None] * formants(fr, [(1100, 500, 10), (2800, 900, 6)])[:, None] * lowpass(fr, 7000, 2)[:, None] \
                * (1 - np.exp(-tc / 0.03))[None, :]
        x = additive(f0, dur, lv, vib_depth=8, vib_rate=5.5, vib_delay=0.4)
    breath = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 1500, 6000)) * 0.02
    return x + breath * np.max(np.abs(x))


def synth(kind, m, seed=1):
    f0 = hz(m)
    dur = 2.4
    rng = _rng(seed + m)
    if kind == "pluck":
        def lv(k, tc, fr):
            n = k + 1
            fc = 350 + 6000 * np.exp(-tc / 0.12)
            return (1.0 / n)[:, None] / np.sqrt(1 + (fr[:, None] / fc[None, :]) ** 4) * env_exp(tc, 1.4)[None, :] \
                * np.clip(tc / 0.002, 0, 1)[None, :]
        return additive(f0, 2.0, lv) + 0.6 * additive(f0, 2.0, lv, detune=9)
    if kind == "chip":
        def lv(k, tc, fr):
            n = k + 1
            return np.where(n % 2 == 1, 1.0 / n, 0.0)[:, None] * np.clip(tc / 0.002, 0, 1)[None, :]
        return additive(f0, dur, lv)
    if kind == "square":
        def lv(k, tc, fr):
            n = k + 1
            return (np.where(n % 2 == 1, 1.0, 0.18) / n)[:, None] * lowpass(fr, 5000, 2)[:, None] * np.clip(tc / 0.005, 0, 1)[None, :]
        return additive(f0, dur, lv, vib_depth=8, vib_rate=5.5, vib_delay=0.5) + 0.5 * additive(f0, dur, lv, detune=6)
    if kind == "glass":
        def lv(k, tc, fr):
            a = np.array([1, 0.5, 0.3, 0.25, 0.15, 0.12])[k]
            return a[:, None] * (1 - np.exp(-tc / 0.35))[None, :]
        r = [1, 2, 3, 4.01, 5.98, 8.0]
        return additive(f0, dur, lv, ratios=r) + 0.7 * additive(f0, dur, lv, ratios=r, detune=7, vib_depth=4, vib_rate=0.7)
    n_voices, spread, fc, att = {"saw": (2, 7, 4500, 0.004), "supersaw": (7, 22, 7000, 0.006), "pad": (5, 11, 1600, 0.5)}[kind]

    def lv(k, tc, fr):
        n = k + 1
        return (1.0 / n)[:, None] * (1 / np.sqrt(1 + (fr / fc) ** 4) * (1 + 0.6 / (1 + ((fr - fc) / (0.25 * fc)) ** 2)))[:, None] \
            * (1 - np.exp(-tc / att))[None, :]
    x = 0.0
    for v in range(n_voices):
        d = 0.0 if n_voices == 1 else spread * (2 * v / (n_voices - 1) - 1)
        x = x + additive(f0, dur, lv, detune=d, phases=rng.uniform(0, 6.28, 80),
                         vib_depth=5 if kind == "saw" else 0, vib_rate=5.5, vib_delay=0.5)
    return x


VOWELS = {"a": [(730, 90, 18), (1090, 110, 12), (2440, 170, 6), (3400, 250, 2), (4000, 300, 0)],
          "u": [(320, 70, 18), (800, 100, 8), (2240, 200, 0), (3300, 250, -2), (4000, 300, -4)]}


def voice(vowel, m, voices=6, seed=1):
    f0 = hz(m)
    dur = 3.0
    rng = _rng(seed + m)
    shift = 1.0 + max(0.0, (m - 60) / 48.0)                   # higher voices: formants a little higher
    spec = [(fc * shift, bw, db) for fc, bw, db in VOWELS[vowel]]

    def lv(k, tc, fr):
        n = k + 1
        return (n ** -1.1)[:, None] * formants(fr, spec)[:, None] * lowpass(fr, 6000, 2)[:, None] * (1 - np.exp(-tc / 0.18))[None, :]
    x = 0.0
    for v in range(voices):
        x = x + additive(f0, dur, lv, vib_depth=rng.uniform(12, 22), vib_rate=rng.uniform(4.6, 5.6), vib_delay=0.2,
                         vib_phase=rng.uniform(0, 6.28), detune=rng.uniform(-9, 9) if voices > 1 else 0.0,
                         phases=rng.uniform(0, 6.28, 80))
    breath = eq(noise(dur, SR, seed + m), SR, lambda f: formants(f, spec) * bandpass(f, 300, 8000)) * 0.03
    return x + breath * np.max(np.abs(x))


# ---- drums ----------------------------------------------------------------------------------------------------

def glide_sine(f_start, f_end, tau, dur, amp_t60, sr=SR):
    t = _t(dur, sr)
    f = f_end + (f_start - f_end) * np.exp(-t / tau)
    return np.sin(2 * np.pi * np.cumsum(f) / sr) * env_exp(t, amp_t60)


def metallic(dur, seed, decay, band=(6500, 12000), freqs=(205.3, 304.4, 369.6, 522.7, 540.0, 800.0), mul=1.0):
    """The 808's cymbal: six square waves at unrelated pitches, band-passed, with noise."""
    t = _t(dur)
    x = np.zeros(len(t))
    for f in freqs:
        ff = f * mul
        for k in range(1, 40, 2):
            if k * ff > 19000:
                break
            x += np.sin(2 * np.pi * k * ff * t) / k
    x = x / len(freqs) + 0.5 * noise(dur, SR, seed)
    x = eq(x, SR, lambda f: bandpass(f, band[0], band[1], 2))
    return x * env_exp(t, decay) * ramp(t, 0.0008)


def cymbal(dur, seed, t60, lo=300, hi=9000, n=60, bell=None):
    rng = _rng(seed)
    fr = np.exp(rng.uniform(math.log(lo), math.log(hi), n))
    amps = rng.uniform(0.2, 1.0, n) / np.sqrt(fr / lo)
    T = t60 * rng.uniform(0.5, 1.2, n)
    x = modal(fr, amps, T, dur, phases=rng.uniform(0, 6.28, n))
    if bell:
        x += modal(bell[0], bell[1], bell[2], dur)
    hiss = eq(noise(dur, SR, seed + 1), SR, lambda f: highpass(f, 4000, 2)) * env_exp(_t(dur), t60 * 0.7)
    return x + 0.3 * hiss * np.max(np.abs(x))


def kit_piece(kit, name, seed=1):
    """One drum of a kit -> samples (44.1 kHz)."""
    t = lambda d: _t(d)
    if kit == "acoustic":
        if name == "Kick":
            body = glide_sine(110, 55, 0.035, 0.5, 0.32) + 0.3 * glide_sine(176, 90, 0.03, 0.5, 0.15)
            click = burst(0.02, SR, seed, 0.004, band=(1500, 7000)) * 0.25
            body[:len(click)] += click
            return saturate(body, 1.3)
        if name == "Snare":
            tone = modal([185, 330], [1, 0.6], [0.15, 0.1], 0.45)
            wires = eq(noise(0.45, SR, seed), SR, lambda f: bandpass(f, 1500, 9000)) * env_exp(t(0.45), 0.28)
            stick = burst(0.01, SR, seed + 1, 0.002, band=(2000, 10000)) * 0.6
            x = 0.6 * tone + 0.8 * wires
            x[:len(stick)] += stick
            return x
        if name == "Side Stick":
            x = modal([820, 1650, 2600], [1, 0.5, 0.3], [0.04, 0.03, 0.02], 0.12) + burst(0.12, SR, seed, 0.004, band=(1500, 8000)) * 0.5
            return x
        if name == "Clap":
            x = np.zeros(int(0.4 * SR))
            for k, off in enumerate([0, 0.009, 0.019, 0.028]):
                b = burst(0.05, SR, seed + k, 0.006, band=(900, 3000))
                i = int(off * SR)
                x[i:i + len(b)] += b
            tail = burst(0.35, SR, seed + 9, 0.08, band=(900, 3000)) * 0.5
            x[int(0.028 * SR):int(0.028 * SR) + len(tail)] += tail[:len(x) - int(0.028 * SR)]
            return x
        if name.endswith("Tom"):
            fe = {"Low Floor Tom": 80, "High Floor Tom": 95, "Low Tom": 115, "Low-Mid Tom": 135, "Hi-Mid Tom": 160, "High Tom": 190}[name]
            x = glide_sine(fe * 1.35, fe, 0.06, 0.9, 0.65) + 0.35 * glide_sine(fe * 1.59 * 1.3, fe * 1.59, 0.05, 0.9, 0.32) \
                + 0.2 * glide_sine(fe * 2.14 * 1.3, fe * 2.14, 0.04, 0.9, 0.22)
            stick = burst(0.02, SR, seed, 0.003, band=(1500, 8000)) * 0.2
            x[:len(stick)] += stick
            return x
        if name == "Closed Hat":
            return metallic(0.25, seed, 0.07, band=(7000, 14000), mul=1.8)
        if name == "Pedal Hat":
            return metallic(0.2, seed, 0.05, band=(6000, 12000), mul=1.8) * 0.7
        if name == "Open Hat":
            return metallic(0.9, seed, 0.5, band=(6500, 14000), mul=1.8)
        if name == "Crash":
            return cymbal(3.0, seed, 2.2, 400, 10000)
        if name == "Ride":
            return cymbal(3.0, seed, 2.8, 500, 9000, bell=([620, 1480, 2780], [0.6, 0.4, 0.3], [1.5, 1.0, 0.8])) * 0.8
        if name == "Ride Bell":
            return cymbal(2.5, seed, 2.0, 500, 9000, n=30, bell=([620, 1480, 2780, 3920], [1.2, 0.9, 0.6, 0.3], [2.0, 1.5, 1.0, 0.7]))
        if name == "Tambourine":
            x = np.zeros(int(0.35 * SR))
            for k in range(5):
                b = metallic(0.3, seed + k, 0.1, band=(6000, 15000), mul=2.7 + 0.1 * k)
                i = int(0.006 * k * SR)
                x[i:i + len(b)] += b[:len(x) - i]
            return x
        if name == "Cowbell":
            return kit_piece("808", "Cowbell", seed)
    if kit in ("808", "909"):
        if name == "Kick":
            if kit == "808":
                return saturate(glide_sine(130, 48, 0.045, 1.2, 0.95), 1.5)
            body = glide_sine(250, 55, 0.018, 0.6, 0.45)
            click = burst(0.015, SR, seed, 0.002, band=(2000, 10000)) * 0.35
            body[:len(click)] += click
            return saturate(body, 2.0)
        if name == "Snare":
            if kit == "808":
                tone = modal([238, 476], [1, 0.5], [0.12, 0.08], 0.4)
                sn = eq(noise(0.4, SR, seed), SR, lambda f: highpass(f, 2500)) * env_exp(t(0.4), 0.18)
                return 0.7 * tone + 0.6 * sn
            tone = modal([190, 340], [0.8, 0.5], [0.1, 0.07], 0.4)
            sn = eq(noise(0.4, SR, seed), SR, lambda f: bandpass(f, 1200, 12000)) * env_exp(t(0.4), 0.22)
            return 0.5 * tone + 0.9 * sn
        if name == "Clap":
            return kit_piece("acoustic", "Clap", seed + 5)
        if name == "Rim":
            return modal([1700, 2400], [1, 0.3], [0.03, 0.02], 0.1)
        if name.endswith("Tom"):
            fe = {"Low Tom": 90, "Mid Tom": 130, "High Tom": 180}[name]
            return glide_sine(fe * 1.6, fe, 0.08, 0.8, 0.6)
        if name == "Closed Hat":
            return metallic(0.2, seed, 0.05 if kit == "808" else 0.06, band=(7000, 13000))
        if name == "Open Hat":
            return metallic(0.8, seed, 0.45 if kit == "808" else 0.35, band=(7000, 13000))
        if name == "Cowbell":
            tt = t(0.5)
            x = (np.sign(np.sin(2 * np.pi * 540 * tt)) + np.sign(np.sin(2 * np.pi * 800 * tt))) * 0.5
            x = eq(x, SR, lambda f: peak(f, 800, 12, 3) * bandpass(f, 400, 3000, 1))
            return x * (0.6 * env_exp(tt, 0.06) + 0.4 * env_exp(tt, 0.35))
        if name == "Crash":
            return cymbal(2.5, seed, 1.8, 3000, 12000, n=40)
        if name == "Ride":
            return cymbal(2.5, seed, 2.2, 2000, 10000, n=40) * 0.7
    raise KeyError(f"{kit}: {name}")


KITS = {
    "acoustic": {35: "Kick", 36: "Kick", 37: "Side Stick", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Floor Tom",
                 42: "Closed Hat", 43: "High Floor Tom", 44: "Pedal Hat", 45: "Low Tom", 46: "Open Hat", 47: "Low-Mid Tom",
                 48: "Hi-Mid Tom", 49: "Crash", 50: "High Tom", 51: "Ride", 53: "Ride Bell", 54: "Tambourine", 56: "Cowbell"},
    "808": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat",
            43: "Low Tom", 45: "Mid Tom", 46: "Open Hat", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 56: "Cowbell"},
    "909": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat",
            43: "Low Tom", 45: "Mid Tom", 46: "Open Hat", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 51: "Ride"},
}
HAT_GROUP = {"Closed Hat", "Pedal Hat", "Open Hat"}


# ---- the catalogue ------------------------------------------------------------------------------------------

# id: (family, name, category, (low, high) range, zone step (semitones), kind "decay" | "sustain", render, controls, tags, text)
def _d(fn):
    return lambda m: (fn(m), None)


CATALOGUE = {
    "grand-piano": ("Keyboards", "Grand Piano", "Keys", (21, 108), 5, "decay", _d(lambda m: piano_note(m, 1.0)),
                    dict(release=0.35, reverb=0.22), ["acoustic", "classic"], "A concert grand: stiff strings (their partials a little sharp), three strings a note beating slowly, the hammer's knock."),
    "bright-piano": ("Keyboards", "Bright Piano", "Keys", (21, 108), 6, "decay", _d(lambda m: piano_note(m, 1.7)),
                     dict(release=0.3, reverb=0.15), ["acoustic", "pop"], "A piano struck nearer the end of its strings, with harder hammers: for pop and rock."),
    "electric-piano": ("Keyboards", "Electric Piano", "Keys", (28, 96), 5, "decay", _d(epiano),
                       dict(release=0.3, chorus=0.35, reverb=0.2), ["electric", "soul"], "A tine electric piano: soft when played gently, a bell-like bark when hit."),
    "harpsichord": ("Keyboards", "Harpsichord", "Keys", (29, 89), 5, "decay", _d(harpsichord),
                    dict(release=0.15, reverb=0.25), ["baroque"], "Plucked by quills: two 8-foot strings and a 4-foot one, bright and quick."),
    "jazz-organ": ("Keyboards", "Jazz Organ", "Keys", (36, 96), 6, "sustain", lambda m: organ("jazz", m),
                   dict(release=0.06, chorus=0.5, reverb=0.18), ["tonewheel", "drawbars 888000000"], "A tonewheel organ with the first three drawbars out, key click, rotating-speaker chorus."),
    "rock-organ": ("Keyboards", "Rock Organ", "Keys", (36, 96), 6, "sustain", lambda m: organ("rock", m),
                   dict(release=0.06, chorus=0.6, drive=0.3, reverb=0.15), ["tonewheel", "overdrive"], "Four drawbars, percussion and an overdriven amplifier."),
    "church-organ": ("Keyboards", "Church Organ", "Keys", (36, 96), 6, "sustain", lambda m: organ("church", m),
                     dict(release=0.4, reverb=0.55), ["pipe organ"], "Principal pipes at 8, 4 and 2 feet, with the chiff of air starting to speak."),
    "accordion": ("Keyboards", "Accordion", "Keys", (41, 89), 6, "sustain", lambda m: organ("accordion", m),
                  dict(release=0.12, reverb=0.15), ["musette", "folk"], "Two reeds a few cents apart: the musette's shimmer."),
    "vibraphone": ("Mallets", "Vibraphone", "Keys", (53, 89), 6, "decay", _d(lambda m: mallet("vibraphone", m)),
                   dict(release=0.8, reverb=0.25), ["jazz"], "Aluminium bars and the motor's tremolo."),
    "marimba": ("Mallets", "Marimba", "Keys", (45, 96), 6, "decay", _d(lambda m: mallet("marimba", m)),
                dict(release=0.4, reverb=0.2), ["wooden"], "Rosewood bars tuned to the fundamental and the fourth partial, soft mallets."),
    "glockenspiel": ("Mallets", "Glockenspiel", "Keys", (72, 108), 6, "decay", _d(lambda m: mallet("glockenspiel", m)),
                     dict(release=1.0, reverb=0.3), ["bells"], "Steel bars: bright, ringing, inharmonic overtones."),
    "celesta": ("Mallets", "Celesta", "Keys", (60, 108), 6, "decay", _d(lambda m: mallet("celesta", m)),
                dict(release=0.8, reverb=0.35), ["bells", "music box"], "Hammers on steel plates with wooden resonators: a music box's sweetness."),
    "steel-guitar": ("Guitars", "Steel-String Acoustic", "Pluck", (40, 84), 5, "decay", _d(lambda m: guitar("steel", m)),
                     dict(release=0.25, reverb=0.15), ["acoustic", "folk"], "Steel strings picked near the bridge, a spruce top's resonances."),
    "nylon-guitar": ("Guitars", "Nylon-String Classical", "Pluck", (40, 84), 5, "decay", _d(lambda m: guitar("nylon", m)),
                     dict(release=0.25, reverb=0.2), ["classical", "bossa"], "Nylon strings plucked with the fingers over the sound hole: round and warm."),
    "clean-guitar": ("Guitars", "Clean Electric", "Pluck", (40, 86), 5, "decay", _d(lambda m: guitar("clean", m)),
                     dict(release=0.2, chorus=0.25, reverb=0.18), ["electric", "funk"], "A bridge pickup into a clean amplifier."),
    "crunch-guitar": ("Guitars", "Crunch Guitar", "Lead", (40, 86), 5, "sustain", _d(lambda m: guitar("crunch", m)),
                      dict(release=0.15, reverb=0.12), ["electric", "rock", "overdrive"], "An overdriven amplifier just breaking up, through a 4x12 cabinet."),
    "distortion-guitar": ("Guitars", "Distortion Guitar", "Lead", (40, 86), 5, "sustain", _d(lambda m: guitar("distortion", m)),
                          dict(release=0.15, reverb=0.12), ["electric", "metal", "distortion"], "High gain, scooped mids: sustains for ever."),
    "finger-bass": ("Bass", "Finger Bass", "Bass", (28, 67), 5, "decay", _d(lambda m: bass_note("finger", m)),
                    dict(release=0.12), ["electric", "funk", "pop"], "A four-string electric bass played with the fingers."),
    "pick-bass": ("Bass", "Pick Bass", "Bass", (28, 67), 5, "decay", _d(lambda m: bass_note("pick", m)),
                  dict(release=0.1), ["electric", "rock"], "Played with a pick: more attack, more mids."),
    "upright-bass": ("Bass", "Upright Bass", "Bass", (28, 64), 5, "decay", _d(lambda m: bass_note("upright", m)),
                     dict(release=0.15, reverb=0.12), ["acoustic", "jazz"], "A double bass plucked: woody thump and a short bloom."),
    "synth-bass": ("Bass", "Synth Bass", "Bass", (24, 67), 6, "sustain", lambda m: (bass_note("synth", m), hz(m)),
                   dict(release=0.08), ["analogue", "electronic"], "A sawtooth through a resonant low-pass filter that closes on every note."),
    "sub-bass": ("Bass", "Sub Bass", "Bass", (24, 60), 6, "sustain", lambda m: (bass_note("sub", m), hz(m)),
                 dict(release=0.1), ["808", "electronic"], "A pure low sine with a touch of saturation: felt more than heard."),
    "string-ensemble": ("Strings", "String Ensemble", "Pad", (36, 96), 5, "sustain", lambda m: (strings("ensemble", m), None),
                        dict(release=0.6, reverb=0.35), ["orchestral"], "A string section: eight players, each with their own tuning and vibrato."),
    "slow-strings": ("Strings", "Slow Strings", "Pad", (36, 96), 5, "sustain", "string-ensemble",
                     dict(attack=0.9, release=1.4, reverb=0.45), ["orchestral", "pad"], "The ensemble swelling in slowly: a string pad."),
    "solo-violin": ("Strings", "Solo Violin", "Lead", (55, 96), 5, "sustain", lambda m: (strings("violin", m), None),
                    dict(release=0.35, reverb=0.3), ["orchestral", "solo"], "One violin, bowed, its vibrato coming in after the attack; the body's resonances."),
    "solo-cello": ("Strings", "Solo Cello", "Lead", (36, 76), 5, "sustain", lambda m: (strings("cello", m), None),
                   dict(release=0.4, reverb=0.3), ["orchestral", "solo"], "A cello bowed: dark, singing."),
    "pizzicato-strings": ("Strings", "Pizzicato Strings", "Pluck", (36, 91), 6, "decay",
                          _d(lambda m: eq(string_pluck(m, 0.25, 1.3, float(np.clip(1.4 * 2 ** (-(m - 48) / 24), 0.4, 1.8)), 900, 1e-5, 5, 1.6),
                                          SR, VIOLIN_BODY)), dict(release=0.3, reverb=0.35), ["orchestral"], "Strings plucked with a finger."),
    "trumpet": ("Brass", "Trumpet", "Lead", (52, 84), 5, "sustain", lambda m: (brass("trumpet", m), None),
                dict(release=0.15, reverb=0.2), ["solo", "jazz"], "Bright and brassy; it opens up as it starts, a lip scoop into the note."),
    "trombone": ("Brass", "Trombone", "Lead", (40, 72), 5, "sustain", lambda m: (brass("trombone", m), None),
                 dict(release=0.18, reverb=0.2), ["solo"], "Lower, rounder brass."),
    "french-horn": ("Brass", "French Horn", "Pad", (41, 77), 5, "sustain", lambda m: (brass("horn", m), None),
                    dict(release=0.3, reverb=0.35), ["orchestral"], "Mellow and distant: the bell faces away."),
    "brass-section": ("Brass", "Brass Section", "Lead", (45, 84), 5, "sustain", lambda m: (brass_section(m), None),
                      dict(release=0.15, reverb=0.22), ["funk", "soul"], "Trumpets and trombones together, a little loose: a horn section."),
    "flute": ("Woodwinds", "Flute", "Lead", (60, 96), 5, "sustain", lambda m: (woodwind("flute", m), None),
              dict(release=0.15, reverb=0.25), ["orchestral"], "Nearly pure tone and the breath around it; vibrato after a moment."),
    "clarinet": ("Woodwinds", "Clarinet", "Lead", (50, 89), 5, "sustain", lambda m: (woodwind("clarinet", m), None),
                 dict(release=0.12, reverb=0.2), ["orchestral", "jazz"], "A cylindrical bore: odd harmonics, hollow low notes."),
    "alto-sax": ("Woodwinds", "Alto Sax", "Lead", (49, 81), 5, "sustain", lambda m: (woodwind("sax", m), None),
                 dict(release=0.12, reverb=0.2), ["jazz", "soul"], "A conical brass body and a reed: rich, breathy, with vibrato."),
    "oboe": ("Woodwinds", "Oboe", "Lead", (58, 91), 5, "sustain", lambda m: (woodwind("oboe", m), None),
             dict(release=0.12, reverb=0.25), ["orchestral"], "A double reed: nasal, penetrating."),
    "saw-lead": ("Synths", "Saw Lead", "Lead", (36, 96), 6, "sustain", lambda m: (synth("saw", m), None),
                 dict(release=0.12, reverb=0.15), ["analogue", "electronic"], "Two sawtooths slightly apart through an open filter."),
    "square-lead": ("Synths", "Square Lead", "Lead", (36, 96), 6, "sustain", lambda m: (synth("square", m), None),
                    dict(release=0.1, reverb=0.15), ["analogue", "electronic"], "A hollow square wave with some vibrato."),
    "supersaw": ("Synths", "Supersaw", "Lead", (36, 96), 6, "sustain", lambda m: (synth("supersaw", m), None),
                 dict(release=0.25, chorus=0.3, reverb=0.3), ["trance", "edm"], "Seven sawtooths spread wide: the trance lead."),
    "warm-pad": ("Synths", "Warm Pad", "Pad", (36, 96), 6, "sustain", lambda m: (synth("pad", m), None),
                 dict(attack=0.4, release=1.5, chorus=0.4, reverb=0.45), ["analogue", "ambient"], "Detuned sawtooths behind a dark filter, fading in."),
    "glass-pad": ("Synths", "Glass Pad", "Pad", (36, 96), 6, "sustain", lambda m: (synth("glass", m), None),
                  dict(release=1.8, reverb=0.5), ["digital", "ambient"], "Bell-like partials that bloom slowly."),
    "pluck-synth": ("Synths", "Pluck Synth", "Pluck", (36, 96), 6, "decay", _d(lambda m: synth("pluck", m)),
                    dict(release=0.25, reverb=0.2), ["edm", "house"], "A filter snapping shut on every note."),
    "chiptune": ("Synths", "Chiptune", "Lead", (36, 108), 6, "sustain", lambda m: (synth("chip", m), hz(m)),
                 dict(release=0.03), ["8-bit", "game"], "A bare square wave, as game consoles played it."),
    "choir-aah": ("Voices", "Choir Aah", "Voice", (48, 84), 5, "sustain", lambda m: (voice("a", m), None),
                  dict(release=0.6, reverb=0.45), ["choir", "vocal"], "Six voices singing \u201caah\u201d, each with their own vibrato."),
    "choir-ooh": ("Voices", "Choir Ooh", "Voice", (48, 84), 5, "sustain", lambda m: (voice("u", m), None),
                  dict(release=0.6, reverb=0.45), ["choir", "vocal"], "Six voices singing \u201cooh\u201d: softer, rounder."),
    "solo-voice": ("Voices", "Solo Voice", "Voice", (48, 84), 5, "sustain", lambda m: (voice("a", m, voices=1), None),
                   dict(release=0.35, reverb=0.3), ["vocal"], "One voice on \u201cah\u201d."),
    "acoustic-kit": ("Drums", "Acoustic Kit", "Kick", None, None, "kit", "acoustic", dict(reverb=0.12), ["kit", "rock"],
                     "A rock kit: kick, snare, toms, hi-hats, crash and ride (General MIDI keys: C2 kick, D2 snare, F#2 hi-hat)."),
    "electronic-kit": ("Drums", "Electronic Kit (808)", "Kick", None, None, "kit", "808", dict(reverb=0.08), ["kit", "hip hop", "808"],
                       "The analogue drum machine of hip hop: booming kick, snappy snare, sizzling hats, cowbell."),
    "dance-kit": ("Drums", "Dance Kit (909)", "Kick", None, None, "kit", "909", dict(reverb=0.08), ["kit", "house", "techno"],
                  "The house and techno machine: a punchy kick, noisy snare, bright hats."),
}


def zone_roots(lo, hi, step):
    """Roots from lo to hi every `step` semitones (the last one at hi)."""
    r = list(range(lo + step // 2, hi + 1, step))
    if not r or r[-1] < hi - step // 2:
        r.append(hi - step // 2 if hi - step // 2 > (r[-1] if r else lo) else hi)
    return r


def render_note(pid, midi, vel=0.8):
    """One note of a catalogue instrument: (samples -- (frames,) or, stereo, (frames, 2) --, loop f0 or None)."""
    spec = CATALOGUE[pid]
    fn = spec[6]
    if isinstance(fn, str):
        return render_note(fn, midi, vel)
    y, lf = fn(midi, vel) if getattr(fn, "layers", False) else fn(midi)
    return np.asarray(y, dtype=np.float64), lf


VEL_LAYERS = ((0.0, 0.62, 0.45, -3.0), (0.62, 1.0, 1.0, 0.0))       # (from, to, velocity rendered, gain dB)


def _kit_source(kit):
    from .stdlib_extra import KITS2, kit_piece2
    if kit in KITS:
        return KITS[kit], kit_piece
    return KITS2[kit], kit_piece2


def build_preset(pid, seed_base=1, log=None):
    """A catalogue instrument as a sampler preset (zones with their audio); instruments with
    velocity layers get a soft and a hard zone per root."""
    family, name, cat, rng_, step, kind, fn, ctl, tags, text = CATALOGUE[pid]
    src = dict(method="modelled: %s" % text, song=None)
    if kind == "kit":
        keys, piece_fn = _kit_source(fn)
        kit = {}
        rendered = {}
        for key, piece in sorted(keys.items()):
            if piece not in rendered:
                rendered[piece] = trim(piece_fn(fn, piece, seed=seed_base + len(rendered)), SR, floor_db=-55, max_len=3.0)
            kit[str(key)] = dict(name=piece, audio=rendered[piece].astype(np.float32), sr=SR, gain=0.0,
                                 group="hat" if piece in HAT_GROUP else None)
        # one sample per piece: keys sharing a piece share its audio (encoded once)
        first = {}
        for key, z in kit.items():
            if z["name"] in first:
                z["same_as"] = first[z["name"]]
                del z["audio"], z["sr"]
            else:
                first[z["name"]] = key
        return sampler_preset(name, cat, [], family=family, tags=tags, source=src, quality=1.0, pid=pid, controls=ctl,
                              description=text, kit=kit, one_shot=True)
    if isinstance(fn, str):                                   # the same samples as another instrument
        p = sampler_preset(name, cat, [], family=family, tags=tags, source=src, quality=1.0, pid=pid, controls=ctl, description=text)
        p["sampler"]["same_as"] = fn
        return p
    zones = []
    layers = VEL_LAYERS if getattr(fn, "layers", False) else ((None, None, None, 0.0),)
    for r in zone_roots(rng_[0], rng_[1], step):
        for vlo, vhi, vel, gdb in layers:
            y, lf = fn(r, vel) if vel is not None else fn(r)
            if log:
                log("    %s %s%s" % (name, r, "" if vel is None else " v%.2f" % vel))
            if kind == "sustain":
                y = trim(y, SR, floor_db=-70, max_len=None)
                pts, y2 = find_loop(y, SR, lf, t_min=0.45 * len(y) / SR, t_max=0.95 * len(y) / SR)
                z = dict(root=r, lo=r, hi=r, tune=0.0, gain=0.0, loop=None, audio=y.astype(np.float32), sr=SR)
                if pts:
                    z["audio"] = y2[: pts[1] + int(0.05 * SR)].astype(np.float32)
                    z["loop"] = [round(pts[0] / SR, 5), round(pts[1] / SR, 5)]
            else:
                y = trim(y, SR, floor_db=-62, max_len=6.0)
                z = dict(root=r, lo=r, hi=r, tune=0.0, gain=gdb, loop=None, audio=y.astype(np.float32), sr=SR)
            if vel is not None:
                z["vlo"], z["vhi"] = vlo, vhi
            zones.append(z)
    zones = spread_zones(zones, lo=max(0, rng_[0] - 12), hi=min(127, rng_[1] + 12))
    return sampler_preset(name, cat, zones, family=family, tags=tags, source=src, quality=1.0, pid=pid, controls=ctl,
                          description=text)


FAMILIES = ["Keyboards", "Mallets", "Guitars", "Bass", "Strings", "Brass", "Woodwinds", "Synths", "Voices", "World", "Drums", "Percussion"]


def standard_ids():
    return list(CATALOGUE)


# ---- the extra instruments (stdlib_extra.py): the piano model with a soundboard and velocity layers,
# and some hundred more instruments and kits -- merged into CATALOGUE (whichever module is imported first)
_MERGED = []


def _merge_extra(X):
    global CATALOGUE
    if _MERGED:
        return
    _MERGED.append(True)
    CATALOGUE["grand-piano"] = ("Keyboards", "Grand Piano", "Keys", (21, 108), 5, "decay", X._v(lambda m, v: X.piano2(m, v, "grand")),
                                dict(release=0.35, reverb=0.22), ["acoustic", "classic"], "A concert grand. " + X.PIANO_TEXT)
    CATALOGUE["bright-piano"] = ("Keyboards", "Bright Piano", "Keys", (21, 108), 6, "decay", X._v(lambda m, v: X.piano2(m, v, "bright")),
                                 dict(release=0.3, reverb=0.15), ["acoustic", "pop"],
                                 "A grand with harder hammers, struck nearer the end of its strings: for pop and rock. " + X.PIANO_TEXT)
    order = list(CATALOGUE)
    for k, v in X.EXTRA.items():
        CATALOGUE[k] = v
    # each family's versions together (the keyboards: pianos, electric pianos, organs, reeds), the new ones
    # after the old ones of their family
    keys = ["grand-piano", "bright-piano", "upright-piano", "ballad-piano", "stage-piano", "honky-tonk", "felt-piano", "electric-grand",
            "toy-piano", "electric-piano", "suitcase-ep", "wurli", "fm-epiano", "lofi-keys", "clavinet", "harpsichord", "jazz-organ",
            "rock-organ", "gospel-organ", "full-organ", "combo-organ", "church-organ", "pipe-flutes", "harmonium", "accordion", "melodica"]
    merged = dict(sorted(CATALOGUE.items(), key=lambda kv: (FAMILIES.index(kv[1][0]), keys.index(kv[0]) if kv[0] in keys else 99,
                                                            0 if kv[0] in order else 1)))
    CATALOGUE.clear()
    CATALOGUE.update(merged)


import sys as _sys  # noqa: E402

_x = _sys.modules.get(__package__ + ".stdlib_extra")
if _x is None or hasattr(_x, "EXTRA"):                   # (else stdlib_extra is being imported: it merges at its end)
    from . import stdlib_extra as _x
    _merge_extra(_x)
