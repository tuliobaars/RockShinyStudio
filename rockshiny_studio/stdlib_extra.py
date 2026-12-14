"""
stdlib_extra.py -- more instruments for the standard library (stdlib.py): a piano model with
a soundboard, velocity layers and its variants (upright, honky-tonk, felt, electric grand,
toy), more keyboards, guitars, basses, orchestral and world instruments, synthesizers, and
many more drum kits. Every model renders one note (numpy, 44.1 kHz) like those of stdlib.py.

The piano (piano2()), the way a piano makes its sound:
  * the hammer: a felt pulse whose length (and so the brightness of the note) depends on how
    hard the key is struck -- soft notes are darker, not only quieter (two velocity layers);
  * the strings: one to three per note, a cent or so apart (their partials beat, each at its
    own rate), stiff (partials stretched: f_n = n f0 sqrt(1 + B n^2), B growing up the
    keyboard), struck an eighth of their length from the end (a comb in the spectrum);
  * two decays: a quick one while the string's vertical motion drives the bridge, then the
    slow aftersound of its horizontal motion;
  * the soundboard: everything is heard through it -- a dense set of wooden resonances
    (an impulse response of a few hundred decaying modes), which gives the attack its knock
    and the tone its body; the hammer's thump on the key bed goes through it too.
"""
import math

import numpy as np

from .stdlib import (SR, _rng, _t, additive, bandpass, burst, env_exp, eq, formants, glide_sine, highpass, hz, lowpass, metallic,
                     modal, noise, norm, peak, ramp, saturate, string_pluck, cymbal)

_SOUNDBOARD = {}


def soundboard_ir(kind="grand", seconds=0.1, seed=7):
    """A soundboard's (or a body's) impulse response: a direct part and a dense set of wooden modes
    (900, log-spaced 60 Hz - 7 kHz), well damped (t60 6-50 ms, shorter up high), louder around
    100-400 Hz and falling off above 2.5 kHz. Dense and short: the knock of the attack and the
    colour of the tone -- not a resonance that would swell (a note's level peaks at once)."""
    key = (kind, seconds, seed)
    if key in _SOUNDBOARD:
        return _SOUNDBOARD[key]
    rng = np.random.default_rng(seed)
    n = int(seconds * SR)
    t = np.arange(n) / SR
    lo, hi, count = {"grand": (60, 7000, 900), "upright": (80, 6000, 700), "small": (160, 8000, 500)}[kind]
    f = np.exp(rng.uniform(math.log(lo), math.log(hi), count))
    t60 = np.clip(0.05 * (150.0 / f) ** 0.5, 0.006, 0.05)
    env = (f / (f + 90.0)) / (1 + (f / 2500.0) ** 2) * (1 + 1.2 / (1 + ((f - 220) / 180.0) ** 2))
    amp = rng.rayleigh(1.0, count) * env
    ph = rng.uniform(0, 2 * np.pi, count)
    ir = np.zeros(n)
    for fi, ai, ti, pi in zip(f, amp, t60, ph):
        m = min(n, int(ti * 1.6 * SR))
        ir[:m] += ai * np.exp(-6.908 * t[:m] / ti) * np.sin(2 * np.pi * fi * t[:m] + pi)
    ir /= np.sqrt(np.sum(ir ** 2)) + 1e-12
    direct = np.zeros(n)
    direct[0] = 1.0
    out = 0.85 * direct + 0.25 * ir * 12.0 / math.sqrt(SR / 1000.0)
    _SOUNDBOARD[key] = out
    return out


def convolve(x, h):
    n = len(x) + len(h) - 1
    N = 1 << int(math.ceil(math.log2(n)))
    return np.fft.irfft(np.fft.rfft(x, N) * np.fft.rfft(h, N), N)[:len(x)]


def piano2(m, vel=0.8, kind="grand", seed=1, dur=None, stereo=True):
    """One piano note (see the module's docstring), stereo: the soundboard heard from two places (two
    impulse responses), the bass a little to the left, the treble to the right -- as a piano is
    recorded. kind: grand, bright, upright, honky (its unison strings out of tune), felt (a felt
    strip between hammer and strings), electric (an electric grand: short strings, a pickup)."""
    f0 = hz(m)
    rng = _rng(seed * 31 + m + int(vel * 100))
    B = 10 ** (-4.3 + 0.024 * (m - 21)) * (1.6 if kind in ("upright", "electric") else 1.0)
    # how long it rings: the aftersound of the fundamental (t60), ~20 s at middle C, shorter up high
    T1 = float(np.clip(22.0 * 2 ** (-(m - 60) / 12 * 0.55), 1.5, 40.0))
    if kind == "felt":
        T1 *= 0.5
    if kind in ("electric", "upright"):
        T1 *= 0.75
    dur = dur or float(np.clip(0.45 * T1, 2.2, 8.0))
    # the hammer: harder (louder) -> a brighter spectrum
    bright = {"grand": 1.0, "bright": 1.6, "upright": 0.95, "honky": 1.35, "felt": 0.35, "electric": 1.5}[kind]
    fc = (900.0 + 2.5 * f0) * (0.35 + 1.65 * vel ** 2) * bright
    beta = {"grand": 1 / 7.5, "bright": 1 / 8.5, "upright": 1 / 7.0, "honky": 1 / 8.0, "felt": 1 / 7.0, "electric": 1 / 9.0}[kind]
    nmax = int(min(90, 0.45 * SR / f0))
    n = np.arange(1, nmax + 1)
    fn = n * f0 * np.sqrt(1 + B * n ** 2)
    keep = fn < 0.45 * SR
    n, fn = n[keep], fn[keep]
    tilt = float(np.clip(1.3 + (m - 64) * 0.03, 0.8, 2.0))            # (bass notes richer, treble purer)
    amp = np.abs(np.sin(np.pi * n * beta)) ** 0.5 * n ** -tilt / np.sqrt(1 + (fn / fc) ** 3)
    if m < 36:
        amp[0] *= 0.45                                           # (a bass string barely radiates its fundamental)
    # two decays per partial: the prompt sound (the vertical motion, feeding the soundboard: quick) and
    # the aftersound (the horizontal: slow); higher partials die sooner (losses grow with frequency)
    loss = 1 + (fn / 2000.0) ** 1.2
    Tp = 0.25 * T1 / loss
    Ta = T1 / loss
    after = 0.2 if m < 90 else 0.35
    # unison strings, a little apart
    strings = 1 if m < 32 else 2 if m < 44 else 3
    spread = {"honky": 9.0, "electric": 0.4}.get(kind, 1.1)
    dets = [0.0] if strings == 1 else list(rng.normal(0, spread, strings))
    if kind == "honky" and strings > 1:
        dets = [0.0, 7.0 + rng.uniform(-2, 2), -6.0 + rng.uniform(-2, 2)][:strings]
    x = np.zeros(int(dur * SR))
    for dc in dets:
        fk = fn * 2 ** (dc / 1200.0)
        ph = rng.uniform(-0.3, 0.3, len(n))
        x += modal(fk, amp, Tp, dur, phases=ph, attack=0.0008, t60b=Ta, mix_b=after) / len(dets)
    # the hammer's knock and the key bed's thump
    pk = np.max(np.abs(x))
    knock = burst(0.08, SR, seed + 7 * m, 0.008 + 0.008 * (1 - vel), band=(150, 1500 + 2500 * vel)) * 0.045 * vel ** 1.5
    x[:len(knock)] += knock * pk / (np.max(np.abs(knock)) / (0.045 * vel ** 1.5) + 1e-12)
    if m < 76 and kind != "electric":
        thump = modal([55.0, 92.0, 140.0], [1.0, 0.6, 0.3], [0.06, 0.05, 0.04], 0.14, attack=0.001) * 0.05 * vel
        x[:len(thump)] += thump * pk
    # the soundboard, heard from two places
    sb = {"grand": "grand", "bright": "grand", "honky": "upright", "upright": "upright", "felt": "upright", "electric": "small"}[kind]
    chans = [convolve(x, soundboard_ir(sb, seed=7)), convolve(x, soundboard_ir(sb, seed=11))] if stereo else [convolve(x, soundboard_ir(sb))]
    out = []
    for y in chans:
        if kind == "electric":                                   # a piezo pickup: less body, a presence peak
            y = eq(0.5 * y + 0.5 * x, SR, lambda f: highpass(f, 90, 1) * peak(f, 2800, 4, 1.2) * lowpass(f, 9000, 2))
        elif kind == "felt":
            y = eq(y, SR, lambda f: lowpass(f, 2600, 2) * peak(f, 180, 2, 1.5))
        elif kind == "upright":
            y = eq(y, SR, lambda f: peak(f, 350, 2.5, 1.5) * peak(f, 4000, -2, 1))
        elif kind == "bright":
            y = eq(y, SR, lambda f: peak(f, 4500, 3, 0.8))
        out.append(y)
    if not stereo:
        return out[0]
    pan = float(np.clip((m - 64) / 60.0, -0.45, 0.45))                  # (the player's view: bass left, treble right)
    gl, gr = math.cos((0.5 + pan) * math.pi / 2) * math.sqrt(2), math.sin((0.5 + pan) * math.pi / 2) * math.sqrt(2)
    return np.stack([out[0] * gl, out[1] * gr], axis=1)


def toy_piano(m, vel=0.8, seed=1):
    """Metal rods struck by small hammers: a strong fundamental and inharmonic overtones."""
    f0 = hz(m)
    fr = [f0, 2.76 * f0, 5.40 * f0, 8.93 * f0, 3.9 * f0]
    am = [1.0, 0.45, 0.2, 0.08, 0.12]
    T = [1.6 * (2 ** (-(m - 60) / 24)), 0.5, 0.25, 0.12, 0.3]
    fr, am, T = zip(*[(a, b, c) for a, b, c in zip(fr, am, T) if a < 18000])
    x = modal(list(fr), list(am), list(T), 2.0, attack=0.0005)
    click = burst(0.02, SR, seed + m, 0.002, band=(2000, 9000)) * 0.08
    x[:len(click)] += click
    return convolve(x, soundboard_ir("small", 0.2))


# ---- building blocks ------------------------------------------------------------------------------------------

WAVES = {
    "saw": lambda n, pw: 1.0 / n,
    "square": lambda n, pw: np.where(n % 2 == 1, 1.0 / n, 0.0),
    "pulse": lambda n, pw: np.abs(np.sin(np.pi * n * pw)) / n * 2,
    "triangle": lambda n, pw: np.where(n % 2 == 1, 1.0 / n ** 2, 0.0),
    "sine": lambda n, pw: np.where(n == 1, 1.0, 0.0),
}


def analog(f0, dur, wave="saw", pw=0.5, voices=1, spread=0.0, fc=(20000, 20000, 0.1), res=0.0, order=2, att=0.005,
           dec=None, sus=1.0, vib=0.0, vib_rate=5.5, vib_delay=0.4, sub=0.0, seed=1, pitch_env=None, keytrack=0.0):
    """A subtractive synthesizer voice, as partials: a waveform (saw, square, pulse of width pw,
    triangle, sine), `voices` copies `spread` cents apart, a low-pass whose cutoff goes from
    fc[0] to fc[1] with time constant fc[2] (Hz; keytrack: the cutoff follows the pitch) and
    a resonance peak `res` (x the cutoff's level), an envelope (attack, decay to sustain), a
    sub-oscillator an octave down."""
    rng = _rng(seed + f0)
    c0, c1, ctau = fc
    kt = (f0 / 261.6) ** keytrack

    def lv(k, tc, fr):
        n = (k + 1).astype(float)
        a = WAVES[wave](n, pw)
        cut = (c1 + (c0 - c1) * np.exp(-tc / max(ctau, 1e-4))) * kt
        H = 1.0 / np.sqrt(1 + (fr[:, None] / cut[None, :]) ** (2 * order))
        if res > 0:
            H = H * (1 + res / (1 + ((fr[:, None] - cut[None, :]) / (0.18 * cut[None, :])) ** 2))
        e = np.clip(tc / max(att, 1e-4), 0, 1) ** 1.3
        if dec:
            e = e * (sus + (1 - sus) * np.exp(-np.maximum(tc - att, 0) / dec))
        return a[:, None] * H * e[None, :]
    x = 0.0
    for v in range(voices):
        d = 0.0 if voices == 1 else spread * (2 * v / (voices - 1) - 1)
        x = x + additive(f0, dur, lv, detune=d, phases=rng.uniform(0, 6.28, 200), vib_depth=vib, vib_rate=vib_rate * rng.uniform(0.95, 1.05),
                         vib_delay=vib_delay, vib_phase=rng.uniform(0, 6.28), pitch_env=pitch_env)
    if sub:
        x = x + sub * analog(f0 / 2, dur, "square" if wave != "sine" else "sine", fc=fc, order=order, att=att, dec=dec, sus=sus, seed=seed + 3) \
            * voices ** 0.5
    return x / voices ** 0.5


def fm(f0, dur, ratio=1.0, index=(3.0, 0.5, 0.3), amp=(0.002, 1.5, 0.0), ratio2=None, index2=(0.0, 0.0, 0.1), bell=None, feedback=0.0):
    """Two-operator FM (a carrier at f0 and a modulator at ratio x f0): the modulation index goes
    from index[0] to index[1] (time constant index[2]); amp: (attack, t60, sustain level)."""
    t = _t(dur)
    I = index[1] + (index[0] - index[1]) * np.exp(-t / index[2])
    mod = np.sin(2 * np.pi * ratio * f0 * t)
    if ratio2:
        I2 = index2[1] + (index2[0] - index2[1]) * np.exp(-t / index2[2])
        mod = mod + I2 / max(I.max(), 1e-6) * np.sin(2 * np.pi * ratio2 * f0 * t)
    x = np.sin(2 * np.pi * f0 * t + I * mod)
    a, t60, s = amp
    e = ramp(t, a) * (s + (1 - s) * env_exp(t, t60)) if t60 else ramp(t, a)
    y = x * e
    if bell:
        r, lvl, T = bell
        y = y + lvl * env_exp(t, T) * np.sin(2 * np.pi * min(r * f0, 15000) * t) * ramp(t, 0.001)
    return y


def room(x, size=0.6, mix=0.25, seed=5):
    """A room's early reflections and a short tail (convolution with decaying noise)."""
    n = int(size * SR)
    t = np.arange(n) / SR
    ir = noise(size, SR, seed) * np.exp(-6.9 * t / size) * 0.08
    ir = eq(ir, SR, lambda f: lowpass(f, 6000, 1) * highpass(f, 120, 1))
    for d, g in ((0.011, 0.5), (0.017, 0.35), (0.023, 0.3), (0.031, 0.22)):
        ir[int(d * SR)] += g
    y = convolve(np.concatenate([x, np.zeros(n)]), ir)
    out = np.concatenate([x, np.zeros(n)]) * (1 - mix) + y * mix * 3
    return out


def lofi(x, bits=8, rate=11025, cutoff=5000, drive=1.8, hiss=0.003, seed=3):
    """An old sampler: fewer bits, a lower rate (sample-and-hold: aliasing), a darker filter, some grit."""
    hold = max(1, int(round(SR / rate)))
    y = np.repeat(x[::hold], hold)[:len(x)]
    q = 2.0 ** (bits - 1)
    y = np.round(norm(y, 0.95) * q) / q
    y = eq(y, SR, lambda f: lowpass(f, cutoff, 2) * highpass(f, 40, 1))
    y = saturate(y, drive)
    return y + hiss * noise(len(y) / SR, SR, seed)[:len(y)]


def add(*xs):
    """Signals of different lengths, summed (the shorter ones padded with silence)."""
    n = max(len(x) for x in xs)
    out = np.zeros(n)
    for x in xs:
        out[:len(x)] += x
    return out


def membrane(f0, dur, t60=0.5, ratios=(1.0, 1.59, 2.14, 2.30, 2.65), amps=(1.0, 0.5, 0.35, 0.25, 0.2), glide=0.0, glide_tau=0.04,
             stick=0.2, stick_band=(1500, 8000), seed=1, body=None):
    """A drum head: its circular modes (Bessel ratios), decaying (higher modes sooner), the pitch
    falling a little after the hit (glide: fraction of f0), a stick's click."""
    t = _t(dur)
    x = np.zeros(len(t))
    for r, a in zip(ratios, amps):
        f = f0 * r * (1 + glide * np.exp(-t / glide_tau))
        x += a * np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(t, t60 / r ** 0.6)
    if stick:
        b = burst(0.03, SR, seed, 0.003, band=stick_band) * stick
        x[:len(b)] += b
    if body:
        x = eq(x, SR, body)
    return x * ramp(t, 0.0005)


def snare_drum(tone=185.0, t60=0.18, wires=0.8, wire_t=0.25, band=(1500, 9000), dur=0.5, stick=0.6, seed=1):
    tt = _t(dur)
    x = 0.6 * modal([tone, tone * 1.78], [1, 0.6], [t60, t60 * 0.7], dur)
    x += wires * eq(noise(dur, SR, seed), SR, lambda f: bandpass(f, band[0], band[1])) * env_exp(tt, wire_t)
    s = burst(0.01, SR, seed + 1, 0.002, band=(2000, 10000)) * stick
    x[:len(s)] += s
    return x


def kick_drum(f_start=120, f_end=50, tau=0.035, t60=0.35, click=0.25, drive=1.3, dur=0.6, seed=1):
    x = glide_sine(f_start, f_end, tau, dur, t60) + 0.25 * glide_sine(f_start * 1.6, f_end * 1.6, tau * 0.8, dur, t60 * 0.45)
    c = burst(0.02, SR, seed, 0.003, band=(1500, 7000)) * click
    x[:len(c)] += c
    return saturate(x, drive)


def clap(seed=1, spread=(0, 0.009, 0.019, 0.028), tail=0.08, band=(900, 3000)):
    x = np.zeros(int(0.45 * SR))
    for k, off in enumerate(spread):
        b = burst(0.05, SR, seed + k, 0.006, band=band)
        i = int(off * SR)
        x[i:i + len(b)] += b
    t = burst(0.4, SR, seed + 9, tail, band=band) * 0.5
    i = int(spread[-1] * SR)
    x[i:i + len(t)] += t[:len(x) - i]
    return x


def shaker(dur=0.18, seed=1, band=(3000, 12000), attack=0.02, decay=0.05):
    t = _t(dur)
    e = np.clip(t / attack, 0, 1) * np.exp(-np.maximum(t - attack, 0) / decay)
    return eq(noise(dur, SR, seed), SR, lambda f: bandpass(f, band[0], band[1])) * e


# ---- keyboards ---------------------------------------------------------------------------------------------------

def tonewheel(m, bars, perc=None, drive=0.0, click=0.2, seed=1, dur=2.4, leak=0.0):
    """A tonewheel organ: nine drawbars (16', 5 1/3', 8', 4', 2 2/3', 2', 1 3/5', 1 1/3', 1'),
    each 0-8 (3 dB a step); percussion (the 2nd or 3rd harmonic, decaying); key click; drive."""
    f0 = hz(m)
    t = _t(dur)
    foot = [0.5, 1.5, 1, 2, 3, 4, 5, 6, 8]
    x = np.zeros(len(t))
    for r, b in zip(foot, bars):
        if b and r * f0 < 16000:
            x += 10 ** ((b - 8) * 3 / 20) * np.sin(2 * np.pi * r * f0 * t)
    if perc:
        h, T = perc
        x += 0.9 * env_exp(t, T) * np.sin(2 * np.pi * h * f0 * t)
    if leak:
        x += leak * noise(dur, SR, seed + m) * 0.02
    x = x / max(1.0, sum(10 ** ((b - 8) * 3 / 20) for b in bars if b) ** 0.7)
    if drive:
        x = saturate(x, 1 + 3 * drive)
    if click:
        c = burst(0.01, SR, seed + m, 0.0015, band=(1000, 8000)) * click
        x[:len(c)] += c * np.max(np.abs(x))
    return x * ramp(t, 0.004), 0.5 * f0


def reed_organ(m, kind="harmonium", seed=1):
    f0 = hz(m)
    dur = 2.4
    if kind == "harmonium":
        def lv(k, tc, fr):
            n = k + 1
            return (n ** -0.7)[:, None] * formants(fr, [(900, 700, 6), (2300, 1200, 4)])[:, None] * lowpass(fr, 5000, 1)[:, None] \
                * (1 - np.exp(-tc / 0.06))[None, :]
        x = additive(f0, dur, lv) + 0.6 * additive(f0, dur, lv, detune=4)
        return x, None
    if kind == "combo":                                        # a transistor organ: square-ish, bright, vibrato
        def lv(k, tc, fr):
            n = k + 1
            return (np.where(n % 2 == 1, 1.0, 0.35) / n)[:, None] * lowpass(fr, 6000, 2)[:, None] * np.clip(tc / 0.003, 0, 1)[None, :]
        return additive(f0, dur, lv, vib_depth=12, vib_rate=6.5, vib_delay=0.0) + 0.5 * additive(2 * f0, dur, lv, vib_depth=12, vib_rate=6.5), None
    if kind == "flute":                                        # pipe organ flutes: nearly pure, a chiff
        def lv(k, tc, fr):
            a = np.array([1.0, 0.12, 0.06, 0.03, 0.02, 0.01])[k]
            return a[:, None] * (1 - np.exp(-tc / 0.05))[None, :]
        x = additive(f0, dur, lv, ratios=np.arange(1, 7)) + 0.6 * additive(2 * f0, dur, lv, ratios=np.arange(1, 7), detune=1)
        chiff = burst(0.08, SR, seed + m, 0.02, band=(2 * f0, 5 * f0 + 1500)) * 0.25
        x[:len(chiff)] += chiff * np.max(np.abs(x))
        return x, f0
    # melodica: a free reed blown through a mouthpiece
    def lv(k, tc, fr):
        n = k + 1
        return (n ** -0.6)[:, None] * formants(fr, [(1400, 900, 7)])[:, None] * lowpass(fr, 6000, 2)[:, None] * (1 - np.exp(-tc / 0.03))[None, :]
    x = additive(f0, dur, lv, vib_depth=4, vib_rate=5.0, vib_delay=0.3)
    br = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 1000, 5000)) * 0.02
    return x + br * np.max(np.abs(x)), None


def epiano2(m, kind="rhodes", vel=0.8, seed=1):
    f0 = hz(m)
    dur = 4.0 if m < 60 else 3.0
    t = _t(dur)
    if kind == "rhodes":                                     # a suitcase: a warm tine, bark with velocity, tremolo
        T = float(np.clip(7 * 2 ** (-(m - 40) / 24), 1.6, 8))
        I = (0.4 + 1.6 * vel ** 2) * (0.3 + 0.7 * np.exp(-t / 0.3))
        x = env_exp(t, T) * ramp(t, 0.002) * np.sin(2 * np.pi * f0 * t + I * np.sin(2 * np.pi * f0 * t))
        x += 0.12 * vel * env_exp(t, 0.25) * np.sin(2 * np.pi * min(6.9 * f0, 9000) * t)
        x *= 1 - 0.22 * (0.5 - 0.5 * np.cos(2 * np.pi * 4.2 * t))
        return saturate(x, 1.2)
    if kind == "wurli":                                       # a reed struck and picked up: reedy, odd harmonics, bark
        T = float(np.clip(4 * 2 ** (-(m - 40) / 24), 1.0, 5))
        def lv(k, tc, fr):
            n = k + 1
            bark = (0.2 + 0.8 * vel) * np.exp(-tc / 0.2)
            a = np.where(n % 2 == 1, 1.0, 0.4) * n ** -1.4
            return a[:, None] * (0.6 + bark[None, :] * (n[:, None] > 1)) * env_exp(tc, T)[None, :] * np.clip(tc / 0.003, 0, 1)[None, :]
        return saturate(additive(f0, dur, lv), 1.8)
    if kind == "fm":                                          # the FM electric piano: a 1:1 pair and a 14:1 bell
        return fm(f0, dur, 1.0, (2.2 * vel, 0.25, 0.6), (0.001, float(np.clip(6 * 2 ** (-(m - 48) / 24), 1.5, 7)), 0.0),
                  bell=(14.0, 0.18 * vel, 0.12))
    raise KeyError(kind)


def clavinet(m, seed=1):
    x = string_pluck(m, 0.06, 0.5, float(np.clip(2.4 * 2 ** (-(m - 48) / 24), 0.6, 3)), 4500, 4e-5, seed, 2.0, pickup=0.08,
                     pick_noise=0.12, pick_band=(2000, 8000), polar=False)
    return eq(x, SR, lambda f: highpass(f, 150, 1) * peak(f, 1200, 6, 1.5) * lowpass(f, 7000, 2))


# ---- mallets and bells ------------------------------------------------------------------------------------------------

def bars_struck(m, kind, seed=1):
    f0 = hz(m)
    R = {"xylophone": ([1, 3.0, 6.1, 10.3], [1, 0.5, 0.2, 0.1], [0.6, 0.2, 0.08, 0.04], 0.08, 6000),
         "tubular": ([1, 2.0, 3.0, 4.16, 5.43, 6.8], [1.0, 0.75, 0.55, 0.35, 0.2, 0.1], [6.0, 4.5, 3.0, 2.0, 1.2, 0.8], 0.03, 9000),
         "kalimba": ([1, 5.8, 14.3], [1, 0.3, 0.1], [1.6, 0.2, 0.05], 0.05, 3000),
         "musicbox": ([1, 5.4, 13.0, 3.0], [1, 0.4, 0.15, 0.1], [1.8, 0.4, 0.1, 0.6], 0.04, 9000),
         "handpan": ([1, 2.0, 3.0, 2.99], [1, 0.6, 0.3, 0.2], [3.0, 2.0, 1.2, 1.0], 0.06, 1500),
         "crotales": ([1, 2.4, 4.4, 6.8], [1, 0.4, 0.25, 0.1], [5.0, 2.5, 1.2, 0.6], 0.02, 12000)}[kind]
    scale = float(np.clip(2 ** (-(m - 60) / 24), 0.4, 2.2))
    fr, am, T = [], [], []
    for r, a, tt in zip(*R[:3]):
        if r * f0 < 18000:
            fr.append(r * f0), am.append(a), T.append(tt * scale)
    dur = max(T) * 1.1 + 0.2
    x = modal(fr, am, T, min(dur, 6.0), attack=0.0006)
    c = burst(0.02, SR, seed + m, 0.002, lp=R[4]) * R[3]
    x[:len(c)] += c
    if kind == "kalimba":
        x = convolve(x, soundboard_ir("small", 0.15))
    if kind == "handpan":
        t = _t(len(x) / SR)
        x *= 1 + 0.05 * np.sin(2 * np.pi * 3.0 * t)
    return x


def steel_drum(m, seed=1):
    f0 = hz(m)
    t = _t(2.2)
    x = np.zeros(len(t))
    for r, a, T in ((1.0, 1.0, 1.2), (2.0, 0.6, 0.8), (3.01, 0.35, 0.5), (4.02, 0.2, 0.3), (5.03, 0.1, 0.2)):
        if r * f0 < 16000:
            x += a * np.sin(2 * np.pi * r * f0 * t * (1 + 0.004 * np.exp(-t / 0.05))) * env_exp(t, T * float(np.clip(2 ** (-(m - 60) / 24), 0.5, 1.6)))
    c = burst(0.02, SR, seed + m, 0.002, band=(800, 5000)) * 0.1
    x[:len(c)] += c
    return x * ramp(t, 0.001)


# ---- plucked strings: guitars and the world's ------------------------------------------------------------------------

def guitar2(kind, m, seed=1):
    f0 = hz(m)
    if kind == "12string":
        a = string_pluck(m, 0.13, 0.85, float(np.clip(7 * 2 ** (-(m - 40) / 24), 1.5, 8)), 2400, 3e-5, seed, 3.0, pick_noise=0.08)
        b = string_pluck(m + 12 + 0.06 if m < 55 else m + 0.08, 0.13, 0.9, float(np.clip(5 * 2 ** (-(m - 52) / 24), 1.0, 6)), 2800, 3e-5,
                         seed + 1, 3.0, pick_noise=0.05)
        d = int(0.012 * SR)
        x = a + 0.6 * np.concatenate([np.zeros(d), b[:len(b) - d]])
        from .stdlib import GUITAR_BODY
        return eq(x, SR, GUITAR_BODY)
    if kind == "jazz":                                        # an archtop's neck pickup: round and dark
        x = string_pluck(m, 0.2, 1.2, float(np.clip(6 * 2 ** (-(m - 40) / 24), 1.5, 7)), 1400, 2e-5, seed, 3.0, pickup=0.25, pick_noise=0.03,
                         pick_band=(800, 3000))
        return eq(x, SR, lambda f: highpass(f, 70) * peak(f, 220, 3, 1.5) * lowpass(f, 3200, 2))
    if kind == "muted":                                       # palm-muted: a short thud with a little pitch
        x = string_pluck(m, 0.12, 1.1, 0.18, 900, 3e-5, seed, 0.8, pickup=0.1, pick_noise=0.1, pick_band=(1000, 4000))
        return eq(x, SR, lambda f: highpass(f, 80) * peak(f, 300, 4, 1.2) * lowpass(f, 3500, 2))
    if kind == "funk":                                        # a single coil, bright and quick
        x = string_pluck(m, 0.09, 0.8, float(np.clip(1.8 * 2 ** (-(m - 40) / 24), 0.5, 2)), 3500, 3e-5, seed, 1.8, pickup=0.07,
                         pick_noise=0.1)
        return eq(x, SR, lambda f: highpass(f, 120, 2) * peak(f, 2500, 5, 1.3) * lowpass(f, 8000, 2))
    if kind in ("overdrive", "fuzz"):
        x = string_pluck(m, 0.1, 0.8, 40.0, 3000, 3e-5, seed, 3.0, pickup=0.1, pick_noise=0.04)
        t = _t(3.0)
        x = norm(x * (1 + 0.006 * np.sin(2 * np.pi * 5.5 * t) * np.clip(t - 0.5, 0, 1)), 1.0)
        if kind == "fuzz":
            y = np.sign(x) * (1 - np.exp(-np.abs(x) * 30))
            return eq(y, SR, lambda f: highpass(f, 100) * peak(f, 900, 3, 1) * lowpass(f, 5000, 2))
        y = saturate(eq(x, SR, lambda f: highpass(f, 150, 1) * peak(f, 800, 6, 1)), 14.0)
        from .stdlib import CAB
        return eq(y, SR, lambda f: CAB(f) * peak(f, 1800, 3, 1.5))
    if kind == "banjo":                                       # a drum head for a soundboard: bright, nasal, short
        x = string_pluck(m, 0.08, 0.7, float(np.clip(1.6 * 2 ** (-(m - 50) / 24), 0.5, 2)), 5000, 3e-5, seed, 1.8, pick_noise=0.15)
        return eq(x, SR, lambda f: highpass(f, 180) * peak(f, 700, 6, 2) * peak(f, 2500, 5, 2) * lowpass(f, 8000, 2))
    if kind == "mandolin":                                    # double courses, a small bright body
        a = string_pluck(m, 0.1, 0.8, float(np.clip(2.2 * 2 ** (-(m - 55) / 24), 0.6, 3)), 4000, 3e-5, seed, 2.0, pick_noise=0.12)
        b = string_pluck(m + 0.07, 0.1, 0.8, float(np.clip(2.2 * 2 ** (-(m - 55) / 24), 0.6, 3)), 4000, 3e-5, seed + 5, 2.0, pick_noise=0.0)
        d = int(0.006 * SR)
        return eq(a + np.concatenate([np.zeros(d), b[:len(b) - d]]), SR, lambda f: highpass(f, 200) * peak(f, 450, 5, 2) * peak(f, 3000, 3, 1.5))
    if kind == "ukulele":
        x = string_pluck(m, 0.22, 1.2, float(np.clip(2.5 * 2 ** (-(m - 60) / 24), 0.8, 3)), 1600, 1e-5, seed, 2.0, pick_noise=0.03,
                         pick_band=(800, 3000))
        return eq(x, SR, lambda f: highpass(f, 180) * peak(f, 320, 5, 2) * peak(f, 900, 2, 2))
    if kind == "steel-pedal":                                 # a lap / pedal steel: a slide into the note, long sustain
        x = string_pluck(m, 0.12, 0.9, 12.0, 2600, 3e-5, seed, 3.0, pickup=0.12, pick_noise=0.02)
        t = _t(3.0)
        x = x * (1 + 0.004 * np.sin(2 * np.pi * 5.0 * t) * np.clip(t - 0.3, 0, 1))
        return eq(x, SR, lambda f: highpass(f, 90) * peak(f, 2000, 3, 1.5) * lowpass(f, 7000, 2))
    raise KeyError(kind)


def world_pluck(kind, m, seed=1):
    f0 = hz(m)
    if kind == "sitar":                                       # the jawari bridge's buzz; sympathetic strings ringing along
        x = string_pluck(m, 0.07, 0.6, float(np.clip(4 * 2 ** (-(m - 50) / 24), 1.5, 5)), 5000, 4e-5, seed, 3.5, pick_noise=0.1,
                         pick_band=(2000, 8000))
        t = _t(3.5)
        y = x * (1 + 0.6 * np.sin(2 * np.pi * f0 * t) ** 8)                # (the string grazing the bridge: a buzz)
        y = eq(y, SR, lambda f: highpass(f, 120) * peak(f, 2500, 6, 1.5) * peak(f, 700, 3, 2))
        drone = modal([hz(m - 12) * r for r in (1, 2, 3, 4)], [0.2, 0.15, 0.1, 0.08], [3, 2.5, 2, 1.5], 3.5, attack=0.3)
        return y + 0.3 * drone * np.max(np.abs(y))
    if kind == "koto":                                        # silk strings plucked with picks, a slight bend down
        x = string_pluck(m, 0.15, 0.9, float(np.clip(3 * 2 ** (-(m - 55) / 24), 1.0, 4)), 2500, 2e-5, seed, 2.5, pick_noise=0.1,
                         pick_band=(1500, 6000))
        return eq(x, SR, lambda f: highpass(f, 100) * peak(f, 600, 4, 2) * peak(f, 2200, 3, 1.5))
    if kind == "shamisen":                                    # a skin-covered body: a snap, a buzz (sawari), short
        x = string_pluck(m, 0.06, 0.6, float(np.clip(1.2 * 2 ** (-(m - 55) / 24), 0.4, 1.5)), 4000, 3e-5, seed, 1.5, pick_noise=0.35,
                         pick_band=(1000, 5000))
        return eq(x, SR, lambda f: highpass(f, 200) * peak(f, 1000, 8, 2) * peak(f, 3000, 4, 2))
    if kind == "oud":                                         # fretless, double courses, a deep round body
        a = string_pluck(m, 0.18, 1.1, float(np.clip(2.5 * 2 ** (-(m - 48) / 24), 0.8, 3)), 1800, 2e-5, seed, 2.5, pick_noise=0.1,
                         pick_band=(800, 3000))
        b = string_pluck(m + 0.06, 0.18, 1.1, float(np.clip(2.5 * 2 ** (-(m - 48) / 24), 0.8, 3)), 1800, 2e-5, seed + 4, 2.5)
        return eq(a + 0.7 * b, SR, lambda f: highpass(f, 70) * peak(f, 150, 5, 2) * peak(f, 1100, 3, 2) * lowpass(f, 5000, 2))
    if kind == "balalaika":
        x = string_pluck(m, 0.1, 0.8, float(np.clip(1.8 * 2 ** (-(m - 55) / 24), 0.6, 2)), 3500, 3e-5, seed, 2.0, pick_noise=0.1)
        return eq(x, SR, lambda f: highpass(f, 180) * peak(f, 500, 5, 2) * peak(f, 2800, 3, 1.5))
    if kind == "bouzouki":
        a = string_pluck(m, 0.1, 0.8, float(np.clip(3 * 2 ** (-(m - 50) / 24), 1.0, 4)), 4000, 3e-5, seed, 2.5, pick_noise=0.1)
        b = string_pluck(m + 12.05, 0.1, 0.8, float(np.clip(2 * 2 ** (-(m - 62) / 24), 0.6, 3)), 4000, 3e-5, seed + 2, 2.5)
        return eq(a + 0.45 * b, SR, lambda f: highpass(f, 120) * peak(f, 400, 4, 2) * peak(f, 2500, 3, 1.5))
    if kind == "harp":                                        # plucked in the middle: round, long
        x = string_pluck(m, 0.4, 1.4, float(np.clip(6 * 2 ** (-(m - 48) / 24), 1.2, 8)), 1500, 1e-5, seed, 4.0 if m < 60 else 2.8,
                         pick_noise=0.02, pick_band=(500, 2000))
        return eq(x, SR, lambda f: highpass(f, 50) * peak(f, 200, 3, 1.5) * lowpass(f, 6000, 1))
    if kind == "dulcimer":                                    # hammered: several strings a course, metallic, ringing
        x = 0.0
        for k, dc in enumerate((0.0, 0.6, -0.5)):
            x = x + string_pluck(m + dc / 100, 0.1, 0.7, float(np.clip(4 * 2 ** (-(m - 55) / 24), 1.2, 5)), 4000, 4e-5, seed + k, 3.0,
                                 pick_noise=0.08 if k == 0 else 0.0, pick_band=(2000, 8000))
        return eq(x, SR, lambda f: highpass(f, 150) * peak(f, 800, 3, 1.5) * peak(f, 3500, 4, 1.5))
    if kind == "zither":
        x = string_pluck(m, 0.12, 0.9, float(np.clip(5 * 2 ** (-(m - 55) / 24), 1.5, 6)), 3200, 3e-5, seed, 3.0, pick_noise=0.08)
        return convolve(eq(x, SR, lambda f: highpass(f, 120) * peak(f, 1200, 3, 1.5)), soundboard_ir("upright", 0.3))
    raise KeyError(kind)


# ---- bass -----------------------------------------------------------------------------------------------------------------

def bass2(kind, m, seed=1):
    f0 = hz(m)
    if kind == "fretless":                                    # no frets: a softer attack and a singing "mwah"
        x = string_pluck(m, 0.28, 1.3, float(np.clip(6 * 2 ** (-(m - 28) / 24), 2.5, 7)), 800, 1e-5, seed, 3.0, pickup=0.18,
                         pick_noise=0.02, pick_band=(80, 400))
        t = _t(3.0)
        y = eq(x, SR, lambda f: highpass(f, 35) * peak(f, 700, 4, 1.5) * lowpass(f, 3500, 1))
        return y * ramp(t, 0.012)
    if kind == "slap":                                        # the thumb on the low strings: a bright snap
        x = string_pluck(m, 0.05, 0.6, float(np.clip(3 * 2 ** (-(m - 28) / 24), 1.2, 3.5)), 3000, 3e-5, seed, 2.4, pickup=0.12,
                         pick_noise=0.3, pick_band=(1000, 6000))
        return eq(x, SR, lambda f: highpass(f, 35) * peak(f, 80, 3, 1.5) * peak(f, 500, -4, 1) * peak(f, 2500, 5, 1.2))
    if kind == "acid":                                        # a 303: a saw through a resonant filter snapping shut
        return analog(f0, 1.6, "saw", fc=(3500, 300, 0.12), res=3.0, order=4, att=0.002, dec=0.4, sus=0.5)
    if kind == "reese":                                       # two saws slightly apart, slowly phasing, dark
        return analog(f0, 2.4, "saw", voices=2, spread=14, fc=(900, 900, 1), order=2, att=0.01, sub=0.5), hz(m)
    if kind == "808":                                         # the 808's long boom, tuned: a sine falling into the note
        t = _t(2.2)
        f = f0 * (1 + 1.0 * np.exp(-t / 0.03))
        x = np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(t, 1.9) * ramp(t, 0.002)
        x += 0.15 * np.sin(4 * np.pi * np.cumsum(f) / SR) * env_exp(t, 0.4)
        return saturate(x, 2.0)
    if kind == "moog":                                        # a saw and a square through a ladder filter, punchy
        return analog(f0, 2.0, "saw", fc=(2500, 450, 0.09), res=0.8, order=4, att=0.003, dec=0.5, sus=0.75, sub=0.6), hz(m)
    if kind == "fmbass":                                      # the FM bass: a bright thump, then round
        return fm(f0, 2.0, 1.0, (4.0, 1.0, 0.08), (0.002, 2.5, 0.2))
    if kind == "pluckbass":
        return analog(f0, 1.2, "square", fc=(2500, 200, 0.07), res=0.6, order=3, att=0.002, dec=0.3, sus=0.0)
    if kind == "growl":                                       # a sustained, talking bass: formants that move
        def lv(k, tc, fr):
            n = k + 1
            f1 = 400 + 300 * np.sin(2 * np.pi * 2.0 * tc)
            F = 1 + 4 / (1 + ((fr[:, None] - f1[None, :]) / 120.0) ** 2)
            return (1.0 / n)[:, None] * F * lowpass(fr, 2500, 2)[:, None] * np.clip(tc / 0.01, 0, 1)[None, :]
        return saturate(additive(f0, 2.0, lv), 2.5), None
    raise KeyError(kind)


# ---- bowed, blown, sung --------------------------------------------------------------------------------------------------

def bowed(kind, m, seed=1):
    """Bowed strings: the bow's sawtooth-like motion (partials 1/n), the body's resonances, vibrato."""
    from .stdlib import CELLO_BODY, VIOLIN_BODY
    f0 = hz(m)
    dur = 3.0
    rng = _rng(seed + m)
    voices, att, vd, vr, body = {
        "viola": (1, 0.12, 12.0, 5.4, lambda f: peak(f, 230, 6, 3) * peak(f, 400, 3, 3) * peak(f, 2400, 4, 2) * lowpass(f, 6500, 2)),
        "contrabass": (1, 0.15, 8.0, 5.0, lambda f: highpass(f, 35) * peak(f, 70, 5, 2) * peak(f, 150, 4, 2) * lowpass(f, 3000, 2)),
        "chamber": (4, 0.16, 9.0, 5.5, VIOLIN_BODY),
        "tremolo": (6, 0.06, 4.0, 5.5, VIOLIN_BODY),
        "erhu": (1, 0.1, 22.0, 5.8, lambda f: highpass(f, 250) * peak(f, 800, 7, 2) * peak(f, 2500, 5, 2) * lowpass(f, 7000, 2)),
    }[kind]

    def lv(k, tc, fr):
        n = k + 1
        a = (1.0 / n)[:, None] * lowpass(fr, 7000, 2)[:, None] * (1 - np.exp(-tc / att))[None, :]
        if kind == "tremolo":                                 # the bow moving back and forth quickly
            a = a * (0.55 + 0.45 * np.abs(np.sin(2 * np.pi * 6.5 * tc)))[None, :]
        return a
    x = np.zeros(int(dur * SR))
    for v in range(voices):
        x += additive(f0, dur, lv, vib_depth=vd * rng.uniform(0.7, 1.2), vib_rate=vr * rng.uniform(0.9, 1.1),
                      vib_delay=0.0 if voices > 1 else 0.25, vib_phase=rng.uniform(0, 2 * np.pi),
                      detune=rng.uniform(-6, 6) if voices > 1 else 0.0, phases=rng.uniform(0, 2 * np.pi, 80),
                      pitch_env=(lambda t: -60 * np.exp(-t / 0.06)) if kind == "erhu" else None)
    x = eq(x / voices ** 0.5, SR, body)
    bow = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 2000, 7000)) * (1 - np.exp(-_t(dur) / att))
    return x + 0.02 * bow * np.max(np.abs(x))


def staccato_strings(m, seed=1):
    """Short bow strokes of a section: a quick swell and a quick fall."""
    f0 = hz(m)
    rng = _rng(seed + m)
    from .stdlib import VIOLIN_BODY

    def lv(k, tc, fr):
        n = k + 1
        e = np.clip(tc / 0.02, 0, 1) * np.exp(-np.maximum(tc - 0.06, 0) / 0.09)
        return (1.0 / n)[:, None] * lowpass(fr, 7000, 2)[:, None] * e[None, :]
    x = 0.0
    for v in range(6):
        d = int(rng.uniform(0, 0.012) * SR)
        y = additive(f0, 0.8, lv, detune=rng.uniform(-7, 7), phases=rng.uniform(0, 6.28, 80))
        x = x + np.concatenate([np.zeros(d), y[:len(y) - d]])
    return eq(x, SR, VIOLIN_BODY)


def brass2(kind, m, seed=1):
    f0 = hz(m)
    dur = 2.6
    rng = _rng(seed + m)
    form, lpf, bright, vib = {"muted": ((1500, 400, 12), 6000, 0.5, 4), "tuba": ((250, 200, 6), 1800, 1.1, 3),
                              "flugel": ((700, 500, 5), 4000, 0.9, 5), "trumpet": ((1300, 900, 7), 8000, 0.55, 6)}[kind]

    def lv(k, tc, fr):
        n = k + 1
        opening = 1 - 0.6 * np.exp(-tc / 0.06)
        slope = np.exp(-(n[:, None] - 1) * bright / opening[None, :])
        a = slope * formants(fr, [form])[:, None] * lowpass(fr, lpf, 2)[:, None] * (1 - np.exp(-tc / 0.035))[None, :]
        if kind == "muted":
            a = a * (highpass(fr, 700, 2))[:, None]
        return a
    x = additive(f0, dur, lv, vib_depth=vib, vib_rate=5.0, vib_delay=0.35, vib_phase=rng.uniform(0, 6.28),
                 pitch_env=lambda t: -30 * np.exp(-t / 0.04))
    x += 0.01 * eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 800, 4000)) * np.max(np.abs(x))
    return x


def section(fn, m, players, spread=0.08, slop=0.015, seed=1):
    rng = _rng(seed + m)
    x = 0.0
    for v in range(players):
        y = fn(m + rng.uniform(-spread, spread), seed + 11 * v)
        d = int(rng.uniform(0, slop) * SR)
        x = x + np.concatenate([np.zeros(d), y[:len(y) - d]])
    return x


def reed2(kind, m, seed=1):
    """Reeds and flutes: saxophones (a conical bore: every harmonic), bassoon, the flutes'
    breathy tones, a harmonica's free reeds."""
    f0 = hz(m)
    dur = 2.6
    rng = _rng(seed + m)
    spec = {
        "tenor": (None, [(700, 600, 7), (1800, 1200, 5)], 5000, 0.8, 14),
        "bari": (None, [(450, 400, 7), (1400, 1000, 5)], 3500, 0.75, 10),
        "soprano": (None, [(1300, 900, 6), (3000, 1500, 4)], 7000, 0.95, 12),
        "bassoon": (None, [(500, 300, 9), (1150, 500, 5)], 4000, 0.9, 5),
        "harmonica": (None, [(1400, 900, 8), (2800, 1200, 4)], 6500, 0.7, 18),
        "english-horn": (None, [(950, 400, 9), (2500, 900, 5)], 6000, 0.7, 7),
    }
    if kind in spec:
        _, frm, lp, slope, vib = spec[kind]

        def lv(k, tc, fr):
            n = k + 1
            a = n ** -slope
            if kind == "bassoon":
                a = np.where(n == 1, 0.4, a)
            return a[:, None] * formants(fr, frm)[:, None] * lowpass(fr, lp, 2)[:, None] * (1 - np.exp(-tc / 0.03))[None, :]
        x = additive(f0, dur, lv, vib_depth=vib, vib_rate=5.3, vib_delay=0.35, vib_phase=rng.uniform(0, 6.28))
        if kind == "harmonica":                               # two reeds: a slow beating, a bend into the note
            x = x + 0.5 * additive(f0, dur, lv, detune=6, pitch_env=lambda t: -40 * np.exp(-t / 0.05))
        br = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, 1500, 6000)) * (0.03 if kind != "bassoon" else 0.01)
        return x + br * np.max(np.abs(x))
    # flutes: nearly pure tones and breath
    amps, breath, vib, chiff = {"piccolo": ([1, 0.25, 0.08, 0.03], 0.05, 8, 0.1), "pan": ([1, 0.1, 0.2, 0.02], 0.16, 4, 0.35),
                                "recorder": ([1, 0.3, 0.15, 0.05, 0.03], 0.05, 3, 0.2), "ocarina": ([1, 0.06, 0.03], 0.06, 5, 0.15),
                                "shakuhachi": ([1, 0.3, 0.1, 0.05], 0.22, 10, 0.3)}[kind]
    amps = np.array(amps, dtype=float)

    def lv(k, tc, fr):
        return amps[k][:, None] * (1 - np.exp(-tc / 0.05))[None, :]
    x = additive(f0, dur, lv, ratios=np.arange(1, len(amps) + 1), vib_depth=vib, vib_rate=5.0, vib_delay=0.3, vib_phase=rng.uniform(0, 6.28),
                 pitch_env=(lambda t: -50 * np.exp(-t / 0.08)) if kind == "shakuhachi" else None)
    t = _t(dur)
    b = eq(noise(dur, SR, seed + m), SR, lambda f: bandpass(f, f0 * 0.8, 5 * f0 + 2000, 1)) * (breath + chiff * np.exp(-t / 0.06))
    return x + b * np.max(np.abs(x))


def synth2(kind, m, seed=1):
    f0 = hz(m)
    if kind == "acid-lead":
        return analog(f0, 2.0, "saw", fc=(5000, 900, 0.15), res=2.5, order=4, att=0.003, vib=6, sub=0.3), hz(m)
    if kind == "sync":                                        # hard sync: a bright formant-like peak that sweeps
        def lv(k, tc, fr):
            n = k + 1
            fs = f0 * (2.5 + 3.0 * np.exp(-tc / 0.25))
            F = 1 + 3 / (1 + ((fr[:, None] - fs[None, :]) / (0.5 * f0)) ** 2)
            return (1.0 / n)[:, None] * F * lowpass(fr, 8000, 2)[:, None] * np.clip(tc / 0.004, 0, 1)[None, :]
        return additive(f0, 2.4, lv, vib_depth=6, vib_delay=0.5), None
    if kind == "pwm":
        return analog(f0, 2.4, "pulse", pw=0.3, voices=3, spread=10, fc=(6000, 4000, 0.3), att=0.01, vib=4), None
    if kind == "sine":
        return analog(f0, 2.4, "sine", att=0.01, vib=10, vib_delay=0.3) + 0.05 * analog(2 * f0, 2.4, "sine", att=0.01), hz(m)
    if kind == "string-machine":                              # a divide-down string ensemble: saws through an ensemble chorus
        return analog(f0, 2.6, "saw", voices=4, spread=16, fc=(3500, 3500, 1), order=2, att=0.25, vib=6, vib_rate=6.0), None
    if kind == "poly":                                        # an 80s polysynth: saw + sub, the filter opening a little
        return analog(f0, 2.4, "saw", voices=2, spread=8, fc=(900, 2200, 0.4), res=0.5, order=3, att=0.01, sub=0.4), None
    if kind == "dark-pad":
        return analog(f0, 3.0, "saw", voices=4, spread=12, fc=(700, 700, 1), order=3, att=0.6), None
    if kind == "choir-pad":                                   # a pad sung: vowel formants over detuned saws
        def lv(k, tc, fr):
            n = k + 1
            from .stdlib import VOWELS
            return (n ** -1.0)[:, None] * formants(fr, VOWELS["a"])[:, None] * lowpass(fr, 5000, 2)[:, None] * (1 - np.exp(-tc / 0.4))[None, :]
        rng = _rng(seed + m)
        x = sum(additive(f0, 3.0, lv, detune=d, phases=rng.uniform(0, 6.28, 80), vib_depth=6, vib_rate=4.5 + v) for v, d in enumerate((-8, 0, 8)))
        return x, None
    if kind == "air-pad":                                     # breathy: filtered noise and soft sines
        x = analog(f0, 3.0, "triangle", voices=2, spread=6, att=0.7)
        t = _t(3.0)
        air = eq(noise(3.0, SR, seed + m), SR, lambda f: 1 + 6 / (1 + ((f - 2 * f0) / (0.1 * f0 + 30)) ** 2) + 4 / (1 + ((f - 4 * f0) / (0.1 * f0 + 30)) ** 2)) \
            * np.clip(t / 0.7, 0, 1)
        return x + 0.08 * air * np.max(np.abs(x)) / (np.max(np.abs(air)) + 1e-9) * 4, None
    if kind == "fm-bell":
        return fm(f0, 3.5, 3.5, (3.0, 0.4, 0.8), (0.001, float(np.clip(4 * 2 ** (-(m - 60) / 24), 1.2, 6)), 0.0))
    if kind == "arp-pluck":
        return analog(f0, 1.0, "saw", voices=2, spread=12, fc=(7000, 500, 0.06), res=0.5, order=3, att=0.001, dec=0.25, sus=0.0)
    if kind == "hoover":                                      # detuned pulses diving into the note
        return analog(f0, 2.4, "pulse", pw=0.25, voices=5, spread=30, fc=(5000, 3000, 0.3), att=0.005,
                      pitch_env=lambda t: -300 * np.exp(-t / 0.08), sub=0.4), None
    if kind == "house-stab":
        return analog(f0, 0.9, "saw", voices=3, spread=10, fc=(6000, 1200, 0.1), res=0.4, order=3, att=0.001, dec=0.18, sus=0.0)
    if kind == "brass-synth":
        return analog(f0, 2.4, "saw", voices=3, spread=9, fc=(300, 3500, 0.08), order=3, att=0.03, vib=4), None
    if kind == "trance-pluck":
        return analog(f0, 1.2, "saw", voices=5, spread=18, fc=(9000, 800, 0.09), order=3, att=0.001, dec=0.35, sus=0.0)
    raise KeyError(kind)


def voice2(kind, m, seed=1):
    from .stdlib import VOWELS, voice
    f0 = hz(m)
    rng = _rng(seed + m)
    if kind == "female-ooh":
        return voice("u", m, voices=4, seed=seed + 2), None
    if kind == "male-choir":
        return voice("a", m, voices=6, seed=seed + 5), None
    if kind == "scat":                                        # a sung "doo": a quick vowel, the note falling away
        spec = [(fc, bw, db) for fc, bw, db in VOWELS["u"]]

        def lv(k, tc, fr):
            n = k + 1
            e = np.clip(tc / 0.02, 0, 1) * np.exp(-np.maximum(tc - 0.08, 0) / 0.25)
            return (n ** -1.1)[:, None] * formants(fr, spec)[:, None] * lowpass(fr, 5000, 2)[:, None] * e[None, :]
        return additive(f0, 1.2, lv, pitch_env=lambda t: -40 * np.exp(-t / 0.03), vib_depth=10, vib_delay=0.1, phases=rng.uniform(0, 6.28, 80))
    if kind == "breathy":
        def lv(k, tc, fr):
            n = k + 1
            return (n ** -1.4)[:, None] * formants(fr, VOWELS["a"])[:, None] * lowpass(fr, 4000, 2)[:, None] * (1 - np.exp(-tc / 0.3))[None, :]
        x = additive(f0, 3.0, lv, vib_depth=12, vib_delay=0.3)
        br = eq(noise(3.0, SR, seed + m), SR, lambda f: formants(f, VOWELS["a"]) * bandpass(f, 300, 9000)) * 0.12
        return x + br * np.max(np.abs(x)), None
    raise KeyError(kind)


def bagpipe(m, seed=1):
    """A chanter (a loud, reedy double reed) over its drones an octave and two below."""
    f0 = hz(m)

    def lv(k, tc, fr):
        n = k + 1
        return (n ** -0.5)[:, None] * formants(fr, [(1200, 600, 8), (3000, 1000, 5)])[:, None] * lowpass(fr, 7000, 2)[:, None] \
            * (1 - np.exp(-tc / 0.02))[None, :]
    x = additive(f0, 2.6, lv)
    return x, None


def didgeridoo(m, seed=1):
    """A long tube and buzzing lips: a low drone with moving formants (the mouth)."""
    f0 = hz(m)

    def lv(k, tc, fr):
        n = k + 1
        f1 = 1000 + 500 * np.sin(2 * np.pi * 0.7 * tc)
        F = 1 + 5 / (1 + ((fr[:, None] - f1[None, :]) / 200.0) ** 2) + 3 / (1 + ((fr[:, None] - 2.2 * f1[None, :]) / 300.0) ** 2)
        a = (n ** -0.9) * np.where(n == 1, 4.0, 1.0)                  # (the drone: a strong fundamental)
        return a[:, None] * F * lowpass(fr, 5000, 2)[:, None] * np.clip(tc / 0.05, 0, 1)[None, :]
    return saturate(additive(f0, 3.0, lv), 1.5), None


# ---- drum kits ---------------------------------------------------------------------------------------------------------

def _base(name, seed):
    from .stdlib import kit_piece
    return kit_piece("acoustic", name, seed)


def kit_piece2(kit, name, seed=1):
    """One drum of one of the extra kits -> samples (44.1 kHz)."""
    t = lambda d: _t(d)
    if kit == "brushes":                                      # jazz: brushes on the snare, a small kick, a dark ride
        if name == "Kick":
            return kick_drum(90, 55, 0.03, 0.3, click=0.08, drive=1.1)
        if name == "Brush Tap":
            return snare_drum(200, 0.1, 0.7, 0.09, (1500, 7000), 0.35, stick=0.1, seed=seed)
        if name == "Brush Swish":
            tt = t(0.7)
            e = np.clip(tt / 0.18, 0, 1) * np.exp(-np.maximum(tt - 0.18, 0) / 0.15)
            return eq(noise(0.7, SR, seed), SR, lambda f: bandpass(f, 1200, 6000)) * e * 0.6
        if name == "Brush Slap":
            return snare_drum(190, 0.12, 0.9, 0.16, (1200, 8000), 0.45, stick=0.2, seed=seed + 1)
        if name.endswith("Tom"):
            fe = {"Low Tom": 100, "Mid Tom": 140, "High Tom": 190}[name]
            return membrane(fe, 0.8, 0.45, stick=0.05, seed=seed)
        if name == "Ride":
            return cymbal(3.0, seed, 3.0, 300, 7000, n=70) * 0.7
        if name == "Ride Bell":
            return cymbal(2.5, seed, 2.2, 400, 8000, n=30, bell=([560, 1350, 2500], [1.0, 0.7, 0.4], [2.0, 1.5, 1.0]))
        if name == "Closed Hat":
            return metallic(0.2, seed, 0.05, band=(5000, 11000), mul=1.6) * 0.6
        if name == "Pedal Hat":
            return metallic(0.15, seed, 0.04, band=(4500, 10000), mul=1.6) * 0.5
        if name == "Crash":
            return cymbal(3.0, seed, 2.0, 300, 8000)
    if kit == "room":                                         # a rock kit in a big room
        base = {"Kick": lambda: kick_drum(100, 48, 0.04, 0.4, click=0.35, drive=1.6),
                "Snare": lambda: snare_drum(180, 0.2, 1.0, 0.3, (1200, 9000), 0.6, seed=seed),
                "Side Stick": lambda: _base("Side Stick", seed), "Clap": lambda: clap(seed),
                "Closed Hat": lambda: _base("Closed Hat", seed), "Pedal Hat": lambda: _base("Pedal Hat", seed),
                "Open Hat": lambda: _base("Open Hat", seed), "Crash": lambda: cymbal(3.0, seed, 2.6, 350, 10000),
                "Ride": lambda: _base("Ride", seed), "Ride Bell": lambda: _base("Ride Bell", seed),
                "China": lambda: cymbal(2.5, seed + 3, 1.6, 800, 12000, n=80) * 1.2}
        if name in base:
            return room(base[name](), 0.7 if name in ("Kick", "Snare", "Clap") else 0.5, 0.35)
        if name.endswith("Tom"):
            fe = {"Floor Tom": 75, "Low Tom": 100, "Mid Tom": 130, "High Tom": 165}[name]
            return room(membrane(fe, 1.2, 0.8, glide=0.35, glide_tau=0.06, stick=0.25, seed=seed), 0.7, 0.35)
    if kit == "lofi":                                         # a dusty sampler: 8 bits, 11 kHz
        src = {"Kick": lambda: kick_drum(110, 50, 0.04, 0.35, click=0.2, drive=1.8), "Snare": lambda: snare_drum(200, 0.15, 0.8, 0.2, seed=seed),
               "Rim": lambda: _base("Side Stick", seed), "Clap": lambda: clap(seed), "Closed Hat": lambda: _base("Closed Hat", seed),
               "Open Hat": lambda: _base("Open Hat", seed) * 0.7, "Shaker": lambda: shaker(0.2, seed),
               "Crash": lambda: cymbal(2.0, seed, 1.4, 400, 9000), "Vinyl Tick": lambda: burst(0.02, SR, seed, 0.001, band=(2000, 6000)) * 0.5}
        if name in src:
            return lofi(src[name](), bits=8 if name != "Kick" else 10)
        if name.endswith("Tom"):
            return lofi(membrane({"Low Tom": 95, "High Tom": 150}[name], 0.7, 0.4, glide=0.3, seed=seed))
    if kit == "trap":                                         # an 808 that booms for seconds, tight hats, a snappy snare
        if name == "808 Kick":
            tt = t(1.8)
            f = 45 * (1 + 1.8 * np.exp(-tt / 0.025))
            return saturate(np.sin(2 * np.pi * np.cumsum(f) / SR) * env_exp(tt, 1.6) * ramp(tt, 0.001), 2.2)
        if name == "Kick":
            return kick_drum(160, 52, 0.02, 0.3, click=0.4, drive=2.2)
        if name == "Snare":
            return add(snare_drum(230, 0.1, 1.0, 0.12, (1800, 11000), 0.35, stick=0.8, seed=seed), 0.6 * clap(seed + 3, tail=0.05))
        if name == "Clap":
            return clap(seed, spread=(0, 0.006, 0.013, 0.02), tail=0.06, band=(1000, 4000))
        if name == "Rim":
            return modal([1800, 2600], [1, 0.4], [0.025, 0.015], 0.08)
        if name == "Closed Hat":
            return metallic(0.1, seed, 0.025, band=(8000, 15000), mul=2.0)
        if name == "Open Hat":
            return metallic(0.6, seed, 0.22, band=(7500, 15000), mul=2.0)
        if name == "Perc":
            return glide_sine(900, 700, 0.02, 0.2, 0.08) * 0.8
        if name == "Crash":
            return cymbal(2.5, seed, 1.8, 600, 12000, n=50)
    if kit == "funk":                                         # tight and dry: for ghost notes
        if name == "Kick":
            return kick_drum(95, 52, 0.025, 0.22, click=0.3, drive=1.4, dur=0.4)
        if name == "Snare":
            return snare_drum(210, 0.12, 0.9, 0.14, (1800, 10000), 0.35, stick=0.9, seed=seed)
        if name == "Ghost Snare":
            return snare_drum(210, 0.08, 0.6, 0.08, (2000, 9000), 0.25, stick=0.3, seed=seed + 2) * 0.4
        if name == "Side Stick":
            return _base("Side Stick", seed)
        if name == "Closed Hat":
            return metallic(0.15, seed, 0.035, band=(7000, 14000), mul=1.9)
        if name == "Pedal Hat":
            return metallic(0.12, seed, 0.03, band=(6000, 12000), mul=1.9) * 0.6
        if name == "Open Hat":
            return metallic(0.5, seed, 0.18, band=(6500, 14000), mul=1.9)
        if name.endswith("Tom"):
            return membrane({"Low Tom": 110, "High Tom": 170}[name], 0.5, 0.3, glide=0.15, stick=0.2, seed=seed)
        if name == "Crash":
            return cymbal(2.2, seed, 1.5, 450, 11000)
        if name == "Ride":
            return cymbal(2.5, seed, 2.2, 600, 9000, n=50, bell=([650, 1500], [0.5, 0.3], [1.2, 0.8])) * 0.7
        if name == "Cowbell":
            return _base("Cowbell", seed)
    if kit == "cr78":                                         # an early rhythm box: soft, round, a little toy-like
        if name == "Kick":
            return modal([62, 110], [1, 0.2], [0.25, 0.08], 0.4, attack=0.002)
        if name == "Snare":
            return 0.6 * modal([330, 560], [1, 0.4], [0.06, 0.04], 0.25) + 0.5 * eq(noise(0.25, SR, seed), SR, lambda f: highpass(f, 3000)) * env_exp(t(0.25), 0.09)
        if name == "Rim":
            return modal([1900], [1], [0.02], 0.06)
        if name == "Closed Hat":
            return metallic(0.12, seed, 0.03, band=(8000, 14000), mul=2.3) * 0.7
        if name == "Open Hat":
            return metallic(0.4, seed, 0.15, band=(7000, 14000), mul=2.3) * 0.7
        if name == "Guiro":
            x = np.zeros(int(0.3 * SR))
            for k in range(10):
                b = burst(0.015, SR, seed + k, 0.003, band=(2500, 6000))
                i = int(k * 0.022 * SR)
                x[i:i + len(b)] += b[:len(x) - i]
            return x * 0.6
        if name == "Bongo":
            return membrane(400, 0.3, 0.12, stick=0.1, seed=seed)
        if name == "Conga":
            return membrane(250, 0.4, 0.2, stick=0.08, seed=seed)
        if name == "Tambourine":
            return _base("Tambourine", seed) * 0.7
        if name == "Cowbell":
            return modal([800, 1180], [1, 0.6], [0.12, 0.1], 0.3)
        if name == "Cymbal":
            return metallic(1.2, seed, 0.6, band=(5000, 13000), mul=1.4)
    if kit == "linn":                                         # the first sampling drum machine: punchy, a little gated
        if name == "Kick":
            return kick_drum(130, 58, 0.025, 0.25, click=0.4, drive=1.6, dur=0.45)
        if name == "Snare":
            x = room(snare_drum(200, 0.14, 0.9, 0.18, (1500, 9000), 0.4, seed=seed), 0.3, 0.35)[:int(0.3 * SR)]
            x[-int(0.03 * SR):] *= np.linspace(1, 0, int(0.03 * SR))
            return x
        if name == "Clap":
            return clap(seed, tail=0.1)
        if name == "Rim":
            return _base("Side Stick", seed)
        if name in ("Closed Hat", "Open Hat", "Crash", "Ride", "Tambourine", "Cowbell"):
            return _base(name, seed) * (0.8 if "Hat" in name else 1.0)
        if name == "Cabasa":
            return shaker(0.15, seed, (4000, 12000), 0.005, 0.04)
        if name.endswith("Tom"):
            return membrane({"Low Tom": 90, "Mid Tom": 125, "High Tom": 170}[name], 0.7, 0.45, glide=0.4, glide_tau=0.05, stick=0.2, seed=seed)
        if name == "Conga":
            return membrane(260, 0.5, 0.25, stick=0.1, seed=seed)
    if kit == "techno":
        if name == "Kick":
            return saturate(glide_sine(180, 48, 0.02, 0.7, 0.55) + 0.05 * noise(0.7, SR, seed) * env_exp(t(0.7), 0.01), 3.5)
        if name == "Rumble":                                  # a kick smeared into a low rumble
            x = saturate(glide_sine(120, 45, 0.03, 1.2, 1.0), 3.0)
            return room(x, 0.6, 0.6)[:int(1.4 * SR)]
        if name == "Clap":
            return room(clap(seed, tail=0.12), 0.5, 0.4)
        if name == "Rim":
            return modal([1700, 2450], [1, 0.4], [0.035, 0.02], 0.1)
        if name == "Closed Hat":
            return metallic(0.12, seed, 0.03, band=(8000, 15000))
        if name == "Open Hat":
            return metallic(0.5, seed, 0.2, band=(7000, 15000))
        if name == "Ride":
            return cymbal(2.0, seed, 1.6, 2500, 11000, n=40) * 0.7
        if name == "Perc":
            return fm(600, 0.3, 1.41, (3.0, 0.0, 0.04), (0.0005, 0.15, 0.0))
    if kit == "breakbeat":                                    # a sampled break: roomy, gritty (12 bits)
        src = {"Kick": lambda: kick_drum(105, 52, 0.035, 0.3, click=0.35, drive=1.8),
               "Snare": lambda: room(snare_drum(215, 0.15, 1.1, 0.22, (1500, 10000), 0.5, seed=seed), 0.4, 0.4),
               "Ghost Snare": lambda: snare_drum(215, 0.1, 0.7, 0.1, (2000, 9000), 0.3, stick=0.3, seed=seed) * 0.4,
               "Closed Hat": lambda: _base("Closed Hat", seed), "Open Hat": lambda: _base("Open Hat", seed),
               "Ride": lambda: _base("Ride", seed), "Crash": lambda: _base("Crash", seed)}
        if name in src:
            return lofi(src[name](), bits=12, rate=22050, cutoff=9000, drive=1.3, hiss=0.001)
    if kit == "707":
        if name == "Kick":
            return kick_drum(115, 55, 0.03, 0.28, click=0.3, drive=1.4, dur=0.45)
        if name == "Snare":
            return snare_drum(210, 0.12, 0.8, 0.15, (1500, 10000), 0.35, stick=0.4, seed=seed)
        if name == "Rim":
            return modal([1700, 2400], [1, 0.3], [0.03, 0.02], 0.1)
        if name == "Clap":
            return clap(seed, tail=0.07)
        if name in ("Closed Hat", "Open Hat"):
            return metallic(0.15 if name == "Closed Hat" else 0.6, seed, 0.04 if name == "Closed Hat" else 0.25, band=(7000, 14000), mul=2.1)
        if name == "Cowbell":
            return modal([560, 830], [1, 0.8], [0.15, 0.12], 0.35)
        if name == "Tambourine":
            return _base("Tambourine", seed)
        if name.endswith("Tom"):
            return membrane({"Low Tom": 110, "Mid Tom": 150, "High Tom": 200}[name], 0.6, 0.35, glide=0.25, stick=0.1, seed=seed)
        if name == "Crash":
            return cymbal(2.0, seed, 1.5, 3000, 12000, n=40)
    if kit == "electro":                                      # the hexagonal pads: toms that dive
        if name == "Kick":
            return kick_drum(200, 50, 0.03, 0.4, click=0.2, drive=2.0)
        if name == "Snare":
            return 0.8 * glide_sine(450, 200, 0.03, 0.4, 0.15) + 0.7 * eq(noise(0.4, SR, seed), SR, lambda f: bandpass(f, 1500, 8000)) * env_exp(t(0.4), 0.15)
        if name.endswith("Tom"):
            fe = {"Low Tom": 90, "Mid Tom": 130, "High Tom": 180}[name]
            return glide_sine(fe * 2.5, fe, 0.12, 1.0, 0.7) + 0.2 * eq(noise(1.0, SR, seed), SR, lambda f: lowpass(f, 2000)) * env_exp(t(1.0), 0.08)
        if name in ("Closed Hat", "Open Hat"):
            return metallic(0.12 if name == "Closed Hat" else 0.6, seed, 0.03 if name == "Closed Hat" else 0.25, band=(7000, 14000))
        if name == "Clap":
            return clap(seed)
        if name == "Crash":
            return cymbal(2.0, seed, 1.5, 2500, 11000, n=40)
    if kit == "reggae":                                       # a tight, high snare (timbale-like), a rim click, a round kick
        if name == "Kick":
            return kick_drum(85, 50, 0.035, 0.4, click=0.15, drive=1.2)
        if name == "Snare":
            return snare_drum(320, 0.15, 0.5, 0.1, (2500, 9000), 0.35, stick=0.7, seed=seed)
        if name == "Rim":
            return _base("Side Stick", seed)
        if name in ("Closed Hat", "Open Hat", "Crash", "Ride"):
            return _base(name, seed)
        if name.endswith("Tom"):
            return membrane({"Low Tom": 130, "High Tom": 210}[name], 0.5, 0.3, glide=0.1, stick=0.3, seed=seed)
    if kit == "latin":                                        # congas, bongos, timbales, bells, scrapers, shakers
        P = {"Conga Open": lambda: membrane(215, 0.8, 0.35, ratios=(1.0, 1.5, 2.0, 2.5), amps=(1, 0.4, 0.25, 0.1), stick=0.1, stick_band=(500, 3000), seed=seed),
             "Conga Mute": lambda: membrane(230, 0.3, 0.07, stick=0.3, stick_band=(600, 3000), seed=seed),
             "Conga Slap": lambda: membrane(250, 0.4, 0.08, stick=0.9, stick_band=(1500, 6000), seed=seed),
             "Tumba": lambda: membrane(165, 0.9, 0.4, ratios=(1.0, 1.5, 2.0), amps=(1, 0.4, 0.2), stick=0.1, stick_band=(400, 2500), seed=seed),
             "Bongo High": lambda: membrane(420, 0.4, 0.15, stick=0.3, stick_band=(1500, 6000), seed=seed),
             "Bongo Low": lambda: membrane(310, 0.5, 0.2, stick=0.25, stick_band=(1200, 5000), seed=seed),
             "Timbale High": lambda: add(membrane(560, 0.7, 0.3, ratios=(1.0, 1.48, 1.98, 2.44), stick=0.6, seed=seed), 0.2 * metallic(0.3, seed, 0.1, band=(3000, 8000), mul=1.0)),
             "Timbale Low": lambda: membrane(400, 0.8, 0.35, ratios=(1.0, 1.48, 1.98, 2.44), stick=0.5, seed=seed),
             "Cowbell": lambda: _base("Cowbell", seed), "Agogo High": lambda: modal([910, 2350, 3800], [1, 0.4, 0.2], [0.6, 0.3, 0.2], 0.8),
             "Agogo Low": lambda: modal([680, 1760, 2850], [1, 0.4, 0.2], [0.6, 0.3, 0.2], 0.8),
             "Guiro": lambda: kit_piece2("cr78", "Guiro", seed), "Claves": lambda: modal([2500, 6800], [1, 0.2], [0.08, 0.03], 0.2),
             "Shaker": lambda: shaker(0.2, seed), "Maracas": lambda: shaker(0.12, seed + 2, (4000, 13000), 0.004, 0.03),
             "Cabasa": lambda: shaker(0.16, seed + 4, (3000, 11000), 0.008, 0.05), "Whistle": lambda: analog(2200, 0.35, "sine", att=0.01) * np.exp(-_t(0.35) / 0.3)}
        if name in P:
            return P[name]()
    if kit == "hand":                                         # djembe, cajon, frame drum, shakers, snaps
        P = {"Djembe Bass": lambda: membrane(75, 0.7, 0.4, ratios=(1.0, 1.6), amps=(1, 0.3), stick=0.05, stick_band=(200, 1000), seed=seed),
             "Djembe Tone": lambda: membrane(260, 0.5, 0.22, stick=0.2, stick_band=(800, 3000), seed=seed),
             "Djembe Slap": lambda: membrane(330, 0.35, 0.09, stick=1.0, stick_band=(1500, 7000), seed=seed),
             "Cajon Bass": lambda: membrane(85, 0.5, 0.25, ratios=(1.0, 2.3), amps=(1, 0.2), stick=0.1, stick_band=(300, 1500), seed=seed),
             "Cajon Slap": lambda: add(membrane(420, 0.35, 0.05, stick=0.8, stick_band=(1000, 6000), seed=seed), 0.4 * shaker(0.2, seed, (2000, 7000), 0.001, 0.05)),
             "Frame Drum": lambda: membrane(110, 0.8, 0.35, stick=0.2, stick_band=(500, 2500), seed=seed),
             "Tambourine": lambda: _base("Tambourine", seed), "Shaker": lambda: shaker(0.18, seed),
             "Finger Snap": lambda: add(burst(0.08, SR, seed, 0.008, band=(1500, 5000)), 0.3 * modal([2000], [1], [0.03], 0.08)),
             "Hand Clap": lambda: clap(seed, tail=0.05), "Egg Shaker": lambda: shaker(0.12, seed + 5, (5000, 14000), 0.01, 0.03),
             "Tabla Na": lambda: membrane(520, 0.6, 0.4, ratios=(1.0, 2.0, 3.0, 4.0), amps=(1, 0.5, 0.3, 0.2), stick=0.2, seed=seed),
             "Tabla Ge": lambda: membrane(95, 0.8, 0.5, glide=0.4, glide_tau=0.15, stick=0.05, stick_band=(200, 800), seed=seed)}
        if name in P:
            return P[name]()
    if kit == "orchestral":                                   # timpani, bass drum, cymbals, triangle, gong, wood
        if name.startswith("Timpani"):
            fe = {"Timpani F": 87.3, "Timpani A": 110.0, "Timpani C": 130.8, "Timpani D": 146.8}[name]
            return room(membrane(fe, 2.5, 2.2, ratios=(1.0, 1.5, 1.98, 2.44, 2.94), amps=(1, 0.7, 0.45, 0.3, 0.2), stick=0.1,
                                 stick_band=(300, 2000), seed=seed), 0.9, 0.3)
        if name == "Bass Drum":
            return room(membrane(48, 2.0, 1.6, ratios=(1.0, 1.6, 2.2), amps=(1, 0.4, 0.2), stick=0.05, stick_band=(100, 600), seed=seed), 1.0, 0.35)
        if name == "Concert Snare":
            return room(snare_drum(220, 0.15, 1.0, 0.2, (1500, 10000), 0.5, seed=seed), 0.8, 0.3)
        if name == "Cymbals":
            return room(cymbal(3.5, seed, 3.0, 300, 11000, n=90), 0.9, 0.25)
        if name == "Triangle":
            return modal([1650, 4600, 7700, 9800], [1, 0.6, 0.3, 0.2], [3.0, 2.0, 1.2, 0.8], 3.5, attack=0.0005)
        if name == "Tam-tam":
            x = cymbal(5.0, seed, 4.5, 60, 3000, n=120)
            tt = t(5.0)
            return x * np.clip(tt / 0.3, 0.2, 1)
        if name == "Woodblock":
            return modal([1100, 2900], [1, 0.3], [0.06, 0.03], 0.15)
        if name == "Castanets":
            return add(modal([2200, 3800], [1, 0.5], [0.02, 0.015], 0.06), burst(0.03, SR, seed, 0.003, band=(2000, 7000)) * 0.3)
        if name == "Glock Hit":
            return modal([2093, 5776], [1, 0.4], [2.0, 0.8], 2.2)
    if kit == "stadium":                                      # arena rock: everything big, a long room
        base = {"Kick": lambda: kick_drum(90, 45, 0.045, 0.5, click=0.4, drive=1.7),
                "Snare": lambda: snare_drum(175, 0.25, 1.1, 0.35, (1200, 9000), 0.6, seed=seed),
                "Closed Hat": lambda: _base("Closed Hat", seed), "Open Hat": lambda: _base("Open Hat", seed),
                "Crash": lambda: cymbal(3.5, seed, 3.2, 300, 10000, n=80), "Ride": lambda: _base("Ride", seed)}
        if name in base:
            return room(base[name](), 1.4, 0.45)
        if name.endswith("Tom"):
            fe = {"Floor Tom": 70, "Low Tom": 95, "High Tom": 130}[name]
            return room(membrane(fe, 1.4, 1.0, glide=0.4, glide_tau=0.07, stick=0.3, seed=seed), 1.4, 0.45)
    if kit == "sp-hiphop":                                    # an old 12-bit sampler: dusty, punchy, a little swing
        src = {"Kick": lambda: kick_drum(85, 48, 0.05, 0.45, click=0.3, drive=2.2), "Snare": lambda: snare_drum(195, 0.2, 0.9, 0.22, (900, 7000), 0.4, seed=seed),
               "Rim": lambda: _base("Side Stick", seed), "Closed Hat": lambda: _base("Closed Hat", seed) * 0.8,
               "Open Hat": lambda: _base("Open Hat", seed) * 0.6, "Shaker": lambda: shaker(0.18, seed), "Clap": lambda: clap(seed, tail=0.12)}
        if name in src:
            return lofi(src[name](), bits=12, rate=26040, cutoff=11000, drive=1.6, hiss=0.0015)
    if kit == "jungle":                                       # a break sped up and tuned high, for jungle and drum and bass
        src = {"Kick": lambda: kick_drum(120, 60, 0.03, 0.25, click=0.45, drive=1.8),
               "Snare": lambda: room(snare_drum(260, 0.12, 1.1, 0.16, (1800, 12000), 0.35, stick=0.9, seed=seed), 0.3, 0.3),
               "Ghost Snare": lambda: snare_drum(260, 0.08, 0.7, 0.08, (2000, 10000), 0.25, stick=0.3, seed=seed) * 0.4,
               "Closed Hat": lambda: metallic(0.1, seed, 0.03, band=(8000, 15000), mul=2.0),
               "Ride": lambda: cymbal(1.6, seed, 1.2, 2500, 11000, n=40) * 0.7, "Crash": lambda: cymbal(2.0, seed, 1.5, 1500, 12000)}
        if name in src:
            return lofi(src[name](), bits=14, rate=32000, cutoff=13000, drive=1.4, hiss=0.0005)
    if kit == "garage":                                       # a trashy kit in a small room, mics pushed
        src = {"Kick": lambda: kick_drum(95, 52, 0.04, 0.35, click=0.5, drive=2.5), "Snare": lambda: snare_drum(190, 0.2, 1.2, 0.3, (1000, 9000), 0.5, seed=seed),
               "Closed Hat": lambda: _base("Closed Hat", seed), "Open Hat": lambda: _base("Open Hat", seed) * 1.2,
               "Crash": lambda: cymbal(2.5, seed, 2.0, 400, 9000, n=90) * 1.3, "Floor Tom": lambda: membrane(80, 1.0, 0.7, glide=0.3, stick=0.4, seed=seed)}
        if name in src:
            return saturate(room(src[name](), 0.5, 0.5), 2.2)
    if kit == "marching":                                     # a drumline: tight snare, big bass drums, tenors, cymbals
        if name == "Marching Snare":
            return snare_drum(330, 0.12, 1.2, 0.12, (2500, 12000), 0.3, stick=1.2, seed=seed)
        if name == "Rimshot":
            return add(snare_drum(330, 0.1, 1.0, 0.1, (2500, 12000), 0.3, stick=1.5, seed=seed), modal([900, 1900], [0.5, 0.3], [0.05, 0.03], 0.2))
        if name.startswith("Bass Drum"):
            fe = {"Bass Drum 1": 55, "Bass Drum 2": 75, "Bass Drum 3": 100}[name]
            return room(membrane(fe, 1.0, 0.6, ratios=(1.0, 1.6), amps=(1, 0.3), stick=0.2, stick_band=(200, 1500), seed=seed), 0.8, 0.3)
        if name.startswith("Tenor"):
            fe = {"Tenor 1": 300, "Tenor 2": 240, "Tenor 3": 190, "Tenor 4": 150}[name]
            return membrane(fe, 0.6, 0.35, glide=0.1, stick=0.8, seed=seed)
        if name == "Cymbals":
            return room(cymbal(2.5, seed, 2.0, 300, 11000, n=90), 0.8, 0.25)
    if kit == "industrial":                                   # metal struck, distortion, noise
        if name == "Kick":
            return saturate(glide_sine(160, 42, 0.03, 0.6, 0.45), 5.0)
        if name == "Metal Snare":
            return add(modal([420, 1130, 1890, 2710, 3900], [1, 0.8, 0.6, 0.5, 0.3], [0.25, 0.2, 0.15, 0.1, 0.08], 0.5),
                       eq(noise(0.4, SR, seed), SR, lambda f: bandpass(f, 1500, 9000)) * env_exp(t(0.4), 0.12) * 0.8)
        if name == "Clank":
            return modal([730, 1560, 2410, 3350, 5200], [1, 0.7, 0.5, 0.4, 0.2], [0.4, 0.3, 0.2, 0.15, 0.1], 0.6)
        if name == "Noise Hat":
            return eq(noise(0.12, SR, seed), SR, lambda f: highpass(f, 6000)) * env_exp(t(0.12), 0.03)
        if name == "Hiss":
            return eq(noise(0.6, SR, seed), SR, lambda f: highpass(f, 4000)) * env_exp(t(0.6), 0.2)
        if name == "Slam":
            return saturate(room(add(kick_drum(70, 40, 0.05, 0.6, click=0.6), clap(seed)), 0.6, 0.4), 3.0)
    if kit == "afro":                                         # a kit with a talking drum, shekere and bell
        if name == "Kick":
            return kick_drum(90, 55, 0.03, 0.3, click=0.25, drive=1.3)
        if name == "Snare":
            return snare_drum(240, 0.14, 0.8, 0.14, (1500, 9000), 0.35, stick=0.8, seed=seed)
        if name == "Talking Drum":
            return membrane(220, 0.6, 0.35, glide=-0.25, glide_tau=0.15, stick=0.3, seed=seed)
        if name == "Shekere":
            return shaker(0.25, seed, (2500, 11000), 0.01, 0.08)
        if name == "Bell":
            return modal([1150, 2790, 4100], [1, 0.4, 0.2], [0.5, 0.3, 0.2], 0.6)
        if name in ("Closed Hat", "Open Hat"):
            return _base(name, seed)
        if name == "Conga":
            return membrane(230, 0.6, 0.28, ratios=(1.0, 1.5, 2.0), amps=(1, 0.4, 0.2), stick=0.2, stick_band=(500, 3000), seed=seed)
    raise KeyError("%s: %s" % (kit, name))


KITS2 = {
    "stadium": {35: "Kick", 36: "Kick", 38: "Snare", 40: "Snare", 41: "Floor Tom", 42: "Closed Hat", 43: "Floor Tom", 44: "Closed Hat",
                45: "Low Tom", 46: "Open Hat", 47: "Low Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 51: "Ride", 57: "Crash"},
    "sp-hiphop": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 42: "Closed Hat", 44: "Closed Hat", 46: "Open Hat",
                  70: "Shaker", 82: "Shaker"},
    "jungle": {35: "Kick", 36: "Kick", 37: "Ghost Snare", 38: "Snare", 40: "Snare", 42: "Closed Hat", 44: "Closed Hat", 46: "Closed Hat",
               49: "Crash", 51: "Ride"},
    "garage": {35: "Kick", 36: "Kick", 38: "Snare", 40: "Snare", 41: "Floor Tom", 42: "Closed Hat", 43: "Floor Tom", 44: "Closed Hat",
               46: "Open Hat", 49: "Crash", 57: "Crash"},
    "marching": {35: "Bass Drum 1", 36: "Bass Drum 2", 37: "Rimshot", 38: "Marching Snare", 40: "Rimshot", 41: "Bass Drum 3",
                 43: "Tenor 4", 45: "Tenor 3", 47: "Tenor 2", 48: "Tenor 1", 49: "Cymbals", 57: "Cymbals", 42: "Rimshot"},
    "industrial": {35: "Slam", 36: "Kick", 37: "Clank", 38: "Metal Snare", 39: "Slam", 40: "Metal Snare", 42: "Noise Hat", 44: "Noise Hat",
                   46: "Hiss", 49: "Hiss", 56: "Clank"},
    "afro": {35: "Kick", 36: "Kick", 37: "Bell", 38: "Snare", 40: "Snare", 42: "Closed Hat", 44: "Closed Hat", 46: "Open Hat", 47: "Talking Drum",
             48: "Talking Drum", 56: "Bell", 63: "Conga", 69: "Shekere", 70: "Shekere"},
    "brushes": {35: "Kick", 36: "Kick", 37: "Brush Tap", 38: "Brush Slap", 40: "Brush Swish", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom",
                44: "Pedal Hat", 45: "Mid Tom", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 51: "Ride", 53: "Ride Bell"},
    "room": {35: "Kick", 36: "Kick", 37: "Side Stick", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Floor Tom", 42: "Closed Hat", 43: "Floor Tom",
             44: "Pedal Hat", 45: "Low Tom", 46: "Open Hat", 47: "Mid Tom", 48: "Mid Tom", 49: "Crash", 50: "High Tom", 51: "Ride", 52: "China",
             53: "Ride Bell", 57: "Crash"},
    "lofi": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom", 45: "High Tom",
             46: "Open Hat", 48: "High Tom", 49: "Crash", 70: "Shaker", 82: "Shaker", 81: "Vinyl Tick"},
    "trap": {35: "808 Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 42: "Closed Hat", 44: "Closed Hat", 46: "Open Hat",
             49: "Crash", 56: "Perc", 60: "Perc"},
    "funk": {35: "Kick", 36: "Kick", 37: "Side Stick", 38: "Snare", 40: "Ghost Snare", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom",
             44: "Pedal Hat", 45: "High Tom", 46: "Open Hat", 48: "High Tom", 49: "Crash", 51: "Ride", 56: "Cowbell"},
    "cr78": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 40: "Snare", 42: "Closed Hat", 46: "Open Hat", 49: "Cymbal", 51: "Cymbal", 54: "Tambourine",
             56: "Cowbell", 60: "Bongo", 61: "Bongo", 63: "Conga", 64: "Conga", 73: "Guiro", 74: "Guiro"},
    "linn": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom", 45: "Mid Tom",
             46: "Open Hat", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 51: "Ride", 54: "Tambourine", 56: "Cowbell", 63: "Conga",
             69: "Cabasa"},
    "techno": {35: "Rumble", 36: "Kick", 37: "Rim", 38: "Clap", 39: "Clap", 40: "Clap", 42: "Closed Hat", 44: "Closed Hat", 46: "Open Hat",
               51: "Ride", 56: "Perc", 60: "Perc"},
    "breakbeat": {35: "Kick", 36: "Kick", 37: "Ghost Snare", 38: "Snare", 40: "Snare", 42: "Closed Hat", 44: "Closed Hat", 46: "Open Hat",
                  49: "Crash", 51: "Ride"},
    "707": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom", 45: "Mid Tom",
            46: "Open Hat", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom", 54: "Tambourine", 56: "Cowbell"},
    "electro": {35: "Kick", 36: "Kick", 38: "Snare", 39: "Clap", 40: "Snare", 41: "Low Tom", 42: "Closed Hat", 43: "Low Tom", 45: "Mid Tom",
                46: "Open Hat", 47: "Mid Tom", 48: "High Tom", 49: "Crash", 50: "High Tom"},
    "reggae": {35: "Kick", 36: "Kick", 37: "Rim", 38: "Snare", 40: "Snare", 42: "Closed Hat", 45: "Low Tom", 46: "Open Hat", 48: "High Tom",
               49: "Crash", 51: "Ride"},
    "latin": {56: "Cowbell", 60: "Bongo High", 61: "Bongo Low", 62: "Conga Mute", 63: "Conga Open", 64: "Tumba", 65: "Timbale High",
              66: "Timbale Low", 67: "Agogo High", 68: "Agogo Low", 69: "Cabasa", 70: "Maracas", 71: "Whistle", 73: "Guiro", 75: "Claves",
              82: "Shaker", 58: "Conga Slap"},
    "hand": {36: "Djembe Bass", 38: "Djembe Tone", 40: "Djembe Slap", 41: "Cajon Bass", 43: "Cajon Slap", 45: "Frame Drum", 54: "Tambourine",
             39: "Hand Clap", 37: "Finger Snap", 70: "Shaker", 82: "Egg Shaker", 60: "Tabla Na", 61: "Tabla Ge"},
    "orchestral": {36: "Bass Drum", 38: "Concert Snare", 41: "Timpani F", 43: "Timpani A", 45: "Timpani C", 47: "Timpani D", 49: "Cymbals",
                   52: "Tam-tam", 81: "Triangle", 76: "Woodblock", 77: "Woodblock", 85: "Castanets", 84: "Glock Hit"},
}
HAT_GROUP2 = {"Closed Hat", "Pedal Hat", "Open Hat"}


# ---- the catalogue (merged into stdlib.CATALOGUE) --------------------------------------------------------------------

def _d(fn):
    return lambda m: (fn(m), None)


def _s(fn, loop_f0=False):
    """A sustained model returning samples, or (samples, loop f0)."""
    def r(m):
        y = fn(m)
        if isinstance(y, tuple):
            return y
        return y, (hz(m) if loop_f0 else None)
    return r


def _v(fn):
    """A model with velocity layers: fn(m, vel)."""
    r = lambda m, vel=0.8: (fn(m, vel), None)
    r.layers = True
    return r


PIANO_TEXT = ("Modelled the way a piano sounds: a felt hammer (soft notes darker, not only quieter: two velocity layers), "
              "one to three stiff strings a note, a little apart, two decays, and everything through a soundboard.")

EXTRA = {
    # keyboards
    "upright-piano": ("Keyboards", "Upright Piano", "Keys", (21, 108), 5, "decay", _v(lambda m, v: piano2(m, v, "upright")),
                      dict(release=0.3, reverb=0.15), ["acoustic", "home"], "A home upright: shorter strings, a smaller soundboard, closer and boxier. " + PIANO_TEXT),
    "honky-tonk": ("Keyboards", "Honky-Tonk Piano", "Keys", (28, 103), 6, "decay", _v(lambda m, v: piano2(m, v, "honky")),
                   dict(release=0.3, reverb=0.12), ["saloon", "ragtime"], "An old upright whose unison strings drifted apart: the saloon's chorus."),
    "felt-piano": ("Keyboards", "Felt Piano", "Keys", (28, 103), 5, "decay", _v(lambda m, v: piano2(m, v, "felt")),
                   dict(release=0.4, reverb=0.3), ["soft", "intimate", "lo-fi"], "A strip of felt between hammers and strings: hushed and warm, the mechanics close."),
    "electric-grand": ("Keyboards", "Electric Grand", "Keys", (28, 96), 6, "decay", _v(lambda m, v: piano2(m, v, "electric")),
                       dict(release=0.25, chorus=0.3, reverb=0.12), ["80s", "stage"], "Short piano strings and a pickup instead of a soundboard: bright, glassy, 80s."),
    "toy-piano": ("Keyboards", "Toy Piano", "Keys", (53, 96), 6, "decay", _d(toy_piano), dict(release=0.3, reverb=0.2), ["toy", "music box"],
                  "Little hammers on metal rods: bright, a little out of this world."),
    "suitcase-ep": ("Keyboards", "Suitcase EP", "Keys", (28, 96), 5, "decay", _v(lambda m, v: epiano2(m, "rhodes", v)),
                    dict(release=0.3, chorus=0.2, reverb=0.15), ["electric", "soul", "tremolo"], "A tine piano in its suitcase: warm, a bark when played hard, the amp's tremolo."),
    "wurli": ("Keyboards", "Reed EP", "Keys", (33, 93), 6, "decay", _v(lambda m, v: epiano2(m, "wurli", v)),
              dict(release=0.25, reverb=0.12), ["electric", "soul", "pop"], "Struck steel reeds: reedy, a growl when hit hard."),
    "fm-epiano": ("Keyboards", "FM Electric Piano", "Keys", (28, 100), 6, "decay", _v(lambda m, v: epiano2(m, "fm", v)),
                  dict(release=0.35, chorus=0.3, reverb=0.2), ["80s", "FM", "ballad"], "Frequency modulation's electric piano: a clean tine and a glassy bell on top."),
    "clavinet": ("Keyboards", "Clavinet", "Keys", (36, 89), 6, "decay", _d(clavinet), dict(release=0.08, reverb=0.05), ["funk"],
                 "Strings hit by rubber tips, heard through pickups: the funk keyboard."),
    "gospel-organ": ("Keyboards", "Gospel Organ", "Keys", (36, 96), 6, "sustain", lambda m: tonewheel(m, [8, 8, 8, 8, 0, 0, 0, 0, 8], perc=(3, 0.4), drive=0.2),
                     dict(release=0.08, chorus=0.6, reverb=0.2), ["tonewheel", "drawbars 888800008"], "Drawbars out at both ends, third-harmonic percussion: church on Sunday."),
    "full-organ": ("Keyboards", "Full Drawbar Organ", "Keys", (36, 96), 6, "sustain", lambda m: tonewheel(m, [8, 8, 8, 8, 8, 8, 8, 8, 8], drive=0.4),
                   dict(release=0.06, chorus=0.6, reverb=0.15), ["tonewheel", "drawbars 888888888", "rock"], "Every drawbar out and the amp pushed: a wall of organ."),
    "combo-organ": ("Keyboards", "Combo Organ", "Keys", (36, 96), 6, "sustain", lambda m: reed_organ(m, "combo"),
                    dict(release=0.05, reverb=0.12), ["60s", "garage"], "A transistor organ: bright, buzzy, with vibrato -- the 60s."),
    "harmonium": ("Keyboards", "Harmonium", "Keys", (41, 89), 6, "sustain", lambda m: reed_organ(m, "harmonium"),
                  dict(release=0.2, reverb=0.2), ["reed organ", "folk"], "Free reeds fed by bellows: a reed organ."),
    "pipe-flutes": ("Keyboards", "Pipe Organ Flutes", "Keys", (36, 96), 6, "sustain", lambda m: reed_organ(m, "flute"),
                    dict(release=0.5, reverb=0.6), ["pipe organ"], "The organ's flute stops, 8' and 4': soft, breathy, with a chiff."),
    "melodica": ("Keyboards", "Melodica", "Lead", (53, 89), 6, "sustain", lambda m: reed_organ(m, "melodica"), dict(release=0.1, reverb=0.15),
                 ["reed", "dub"], "A keyboard you blow into: a free reed, a little breath."),
    "ballad-piano": ("Keyboards", "Ballad Piano", "Keys", (21, 108), 5, "decay", "grand-piano", dict(release=0.5, cutoff=6000, reverb=0.45),
                     ["acoustic", "soft"], "The grand, softer and further away, in a hall."),
    "stage-piano": ("Keyboards", "Stage Piano", "Keys", (21, 108), 6, "decay", "bright-piano", dict(release=0.25, chorus=0.25, reverb=0.1),
                    ["pop", "live"], "The bright piano with a touch of chorus: cuts through a band."),
    "lofi-keys": ("Keyboards", "Lo-Fi Keys", "Keys", (28, 96), 5, "decay", "suitcase-ep", dict(release=0.3, cutoff=2500, drive=0.25, chorus=0.4, reverb=0.25),
                  ["lo-fi", "chill"], "The suitcase EP, dark, warm and wobbly: lo-fi hip hop."),
    # mallets
    "xylophone": ("Mallets", "Xylophone", "Keys", (65, 108), 6, "decay", _d(lambda m: bars_struck(m, "xylophone")), dict(release=0.2, reverb=0.2),
                  ["wooden", "orchestral"], "Rosewood bars tuned to the third harmonic, hard mallets: dry and bright."),
    "tubular-bells": ("Mallets", "Tubular Bells", "Keys", (60, 77), 4, "decay", _d(lambda m: bars_struck(m, "tubular")), dict(release=1.5, reverb=0.35),
                      ["orchestral", "chimes"], "Brass tubes struck at the top: church bells in the orchestra."),
    "kalimba": ("Mallets", "Kalimba", "Keys", (55, 96), 6, "decay", _d(lambda m: bars_struck(m, "kalimba")), dict(release=0.4, reverb=0.2),
                ["african", "thumb piano"], "Metal tines plucked by thumbs over a small box."),
    "music-box": ("Mallets", "Music Box", "Keys", (60, 103), 6, "decay", _d(lambda m: bars_struck(m, "musicbox")), dict(release=0.8, reverb=0.3),
                  ["toy", "lullaby"], "A steel comb plucked by pins on a turning drum."),
    "handpan": ("Mallets", "Handpan", "Keys", (50, 79), 5, "decay", _d(lambda m: bars_struck(m, "handpan")), dict(release=1.0, reverb=0.35),
                ["ambient", "steel"], "A steel shell played with the hands: each note tuned with its octave and fifth."),
    "crotales": ("Mallets", "Crotales", "Keys", (72, 108), 6, "decay", _d(lambda m: bars_struck(m, "crotales")), dict(release=1.2, reverb=0.35),
                 ["orchestral", "bells"], "Small tuned cymbals: a high, pure ring."),
    "dreamy-vibes": ("Mallets", "Dreamy Vibes", "Keys", (53, 89), 6, "decay", "vibraphone", dict(release=1.2, reverb=0.6, chorus=0.2),
                     ["ambient", "jazz"], "The vibraphone with the pedal down, in a big room."),
    # guitars
    "twelve-string": ("Guitars", "12-String Acoustic", "Pluck", (40, 84), 5, "decay", _d(lambda m: guitar2("12string", m)), dict(release=0.25, reverb=0.18),
                      ["acoustic", "folk"], "Paired strings, the low ones an octave up: a shimmering strum."),
    "jazz-guitar": ("Guitars", "Jazz Guitar", "Pluck", (40, 84), 5, "decay", _d(lambda m: guitar2("jazz", m)), dict(release=0.2, reverb=0.18),
                    ["jazz", "archtop"], "A hollow archtop on its neck pickup, tone rolled back: round and warm."),
    "muted-guitar": ("Guitars", "Muted Electric", "Pluck", (40, 84), 5, "decay", _d(lambda m: guitar2("muted", m)), dict(release=0.05, reverb=0.08),
                     ["palm mute", "rock"], "The palm resting on the strings: a short, percussive chug."),
    "funk-guitar": ("Guitars", "Funk Guitar", "Pluck", (40, 86), 5, "decay", _d(lambda m: guitar2("funk", m)), dict(release=0.06, reverb=0.08),
                    ["funk", "single coil"], "A single-coil pickup, bright and quick: for sixteenth-note scratches."),
    "overdrive-lead": ("Guitars", "Overdrive Lead", "Lead", (40, 88), 5, "sustain", _s(lambda m: guitar2("overdrive", m)),
                       dict(release=0.2, reverb=0.2), ["rock", "solo", "overdrive"], "A singing lead: the amp saturated, sustain for days, a little vibrato."),
    "fuzz-guitar": ("Guitars", "Fuzz Guitar", "Lead", (40, 86), 5, "sustain", _s(lambda m: guitar2("fuzz", m)), dict(release=0.15, reverb=0.1),
                    ["60s", "stoner", "fuzz"], "A fuzz pedal: the signal clipped to a square, woolly and wild."),
    "banjo": ("Guitars", "Banjo", "Pluck", (48, 84), 6, "decay", _d(lambda m: guitar2("banjo", m)), dict(release=0.1, reverb=0.1),
              ["bluegrass", "folk"], "Strings over a drum head: bright, nasal, short."),
    "mandolin": ("Guitars", "Mandolin", "Pluck", (55, 91), 6, "decay", _d(lambda m: guitar2("mandolin", m)), dict(release=0.12, reverb=0.15),
                 ["folk", "bluegrass"], "Paired steel strings on a small body: bright and sparkling."),
    "ukulele": ("Guitars", "Ukulele", "Pluck", (60, 88), 6, "decay", _d(lambda m: guitar2("ukulele", m)), dict(release=0.15, reverb=0.12),
                ["hawaiian", "pop"], "Four nylon strings on a little body: sunny."),
    "pedal-steel": ("Guitars", "Pedal Steel", "Lead", (40, 86), 5, "sustain", _s(lambda m: guitar2("steel-pedal", m)), dict(release=0.4, reverb=0.25, attack=0.06),
                    ["country", "slide"], "A steel bar sliding over the strings: long, singing notes."),
    "surf-guitar": ("Guitars", "Surf Guitar", "Pluck", (40, 86), 5, "decay", "clean-guitar", dict(release=0.3, reverb=0.65),
                    ["surf", "60s"], "The clean electric drenched in spring reverb."),
    "ambient-guitar": ("Guitars", "Ambient Guitar", "Pad", (40, 86), 5, "decay", "clean-guitar", dict(attack=0.25, release=1.2, chorus=0.5, reverb=0.7),
                       ["ambient", "post-rock"], "The clean electric swelled in with a volume pedal, chorus and a big reverb."),
    # bass
    "fretless-bass": ("Bass", "Fretless Bass", "Bass", (28, 67), 5, "decay", _d(lambda m: bass2("fretless", m)), dict(release=0.15, reverb=0.08),
                      ["jazz", "fusion"], "No frets: a softer attack and a singing \u201cmwah\u201d."),
    "slap-bass": ("Bass", "Slap Bass", "Bass", (28, 67), 5, "decay", _d(lambda m: bass2("slap", m)), dict(release=0.1),
                  ["funk", "slap"], "The thumb slapping the low strings: a bright snap, scooped mids."),
    "acid-bass": ("Bass", "Acid Bass", "Bass", (24, 60), 6, "decay", _d(lambda m: bass2("acid", m)), dict(release=0.08, drive=0.2),
                  ["acid", "303", "techno"], "A little silver box's saw through a squelchy resonant filter."),
    "reese-bass": ("Bass", "Reese Bass", "Bass", (24, 60), 6, "sustain", _s(lambda m: bass2("reese", m)), dict(release=0.12),
                   ["drum and bass", "dark"], "Two saws slowly drifting against each other: the dark, moving bass of drum and bass."),
    "808-bass": ("Bass", "808 Bass", "Bass", (24, 60), 6, "decay", _d(lambda m: bass2("808", m)), dict(release=0.2),
                 ["808", "trap", "hip hop"], "The 808 kick's boom tuned to notes: long, deep, a little distorted."),
    "moog-bass": ("Bass", "Analog Bass", "Bass", (24, 64), 6, "sustain", _s(lambda m: bass2("moog", m)), dict(release=0.08),
                  ["analogue", "funk", "synthwave"], "A saw and a sub through a four-pole ladder filter: fat and punchy."),
    "fm-bass": ("Bass", "FM Bass", "Bass", (24, 64), 6, "decay", _d(lambda m: bass2("fmbass", m)), dict(release=0.1),
                ["80s", "FM"], "Frequency modulation's slap of a bass: bright thump, round tail."),
    "pluck-bass": ("Bass", "Pluck Synth Bass", "Bass", (24, 64), 6, "decay", _d(lambda m: bass2("pluckbass", m)), dict(release=0.06),
                   ["house", "electronic"], "A short square-wave pluck: for bouncing bass lines."),
    "growl-bass": ("Bass", "Growl Bass", "Bass", (24, 60), 6, "sustain", _s(lambda m: bass2("growl", m)), dict(release=0.1),
                   ["dubstep", "bass music"], "A talking, growling bass: moving formants, hard saturation."),
    "dub-bass": ("Bass", "Dub Bass", "Bass", (28, 67), 5, "decay", "finger-bass", dict(release=0.2, cutoff=650),
                 ["reggae", "dub"], "The finger bass with the tone all the way down: felt in the chest."),
    # strings
    "viola": ("Strings", "Viola", "Lead", (48, 88), 5, "sustain", _s(lambda m: bowed("viola", m)), dict(release=0.35, reverb=0.3),
              ["orchestral", "solo"], "Between violin and cello: a darker, veiled voice."),
    "contrabass": ("Strings", "Contrabass (Arco)", "Bass", (28, 60), 5, "sustain", _s(lambda m: bowed("contrabass", m)), dict(release=0.4, reverb=0.3),
                   ["orchestral"], "The double bass bowed: the floor of the orchestra."),
    "chamber-strings": ("Strings", "Chamber Strings", "Pad", (36, 96), 5, "sustain", _s(lambda m: bowed("chamber", m)), dict(release=0.5, reverb=0.3),
                        ["orchestral", "quartet"], "A small section: four players, more intimate than the full ensemble."),
    "tremolo-strings": ("Strings", "Tremolo Strings", "Pad", (36, 96), 5, "sustain", _s(lambda m: bowed("tremolo", m)), dict(release=0.4, reverb=0.35),
                        ["orchestral", "tension"], "The bows moving back and forth very fast: shimmering suspense."),
    "staccato-strings": ("Strings", "Staccato Strings", "Pluck", (36, 96), 5, "decay", _d(staccato_strings), dict(release=0.15, reverb=0.3),
                         ["orchestral", "ostinato"], "Short strokes of the bow: for driving ostinatos."),
    "harp": ("Strings", "Concert Harp", "Pluck", (24, 103), 5, "decay", _d(lambda m: world_pluck("harp", m)), dict(release=0.8, reverb=0.35),
             ["orchestral", "glissando"], "Gut strings plucked in the middle: round, long, shimmering."),
    "cinematic-strings": ("Strings", "Cinematic Strings", "Pad", (36, 96), 5, "sustain", "string-ensemble", dict(attack=0.35, release=1.5, reverb=0.7),
                          ["film", "epic"], "The string ensemble, swelling, in a very large hall."),
    "dark-cello": ("Strings", "Dark Cello", "Lead", (36, 76), 5, "sustain", "solo-cello", dict(release=0.5, cutoff=2200, reverb=0.35),
                   ["film", "solo"], "The solo cello, muted and close."),
    # brass
    "muted-trumpet": ("Brass", "Muted Trumpet", "Lead", (52, 84), 5, "sustain", _s(lambda m: brass2("muted", m)), dict(release=0.12, reverb=0.2),
                      ["jazz", "harmon mute"], "A trumpet through a harmon mute: thin, buzzy, intimate."),
    "tuba": ("Brass", "Tuba", "Bass", (28, 60), 5, "sustain", _s(lambda m: brass2("tuba", m)), dict(release=0.2, reverb=0.25),
             ["orchestral", "brass band"], "The lowest brass: a big round tone."),
    "flugelhorn": ("Brass", "Flugelhorn", "Lead", (52, 82), 5, "sustain", _s(lambda m: brass2("flugel", m)), dict(release=0.2, reverb=0.25),
                   ["jazz", "mellow"], "A trumpet's mellow cousin: a wide, conical bore."),
    "trumpet-section": ("Brass", "Trumpet Section", "Lead", (55, 86), 5, "sustain", _s(lambda m: section(lambda mm, sd: brass2("trumpet", mm, sd), m, 3)),
                        dict(release=0.15, reverb=0.22), ["big band", "latin"], "Three trumpets together, a little loose."),
    "synth-brass": ("Brass", "Synth Brass", "Lead", (36, 91), 6, "sustain", _s(lambda m: synth2("brass-synth", m)), dict(release=0.2, reverb=0.2),
                    ["80s", "analogue"], "Saws with a filter that opens like lips buzzing: 80s brass."),
    "soft-horns": ("Brass", "Soft Horns", "Pad", (41, 77), 5, "sustain", "french-horn", dict(attack=0.15, release=0.6, reverb=0.5),
                   ["orchestral", "film"], "French horns swelling in, far away."),
    # woodwinds
    "tenor-sax": ("Woodwinds", "Tenor Sax", "Lead", (44, 76), 5, "sustain", _s(lambda m: reed2("tenor", m)), dict(release=0.12, reverb=0.2),
                  ["jazz", "soul"], "Bigger and breathier than the alto: the jazz and R&B sax."),
    "baritone-sax": ("Woodwinds", "Baritone Sax", "Bass", (36, 68), 5, "sustain", _s(lambda m: reed2("bari", m)), dict(release=0.12, reverb=0.18),
                     ["jazz", "funk"], "The big sax: honking low notes."),
    "soprano-sax": ("Woodwinds", "Soprano Sax", "Lead", (56, 88), 5, "sustain", _s(lambda m: reed2("soprano", m)), dict(release=0.12, reverb=0.25),
                    ["jazz", "smooth"], "The straight sax: sweet, nasal, high."),
    "bassoon": ("Woodwinds", "Bassoon", "Bass", (34, 72), 5, "sustain", _s(lambda m: reed2("bassoon", m)), dict(release=0.12, reverb=0.25),
                ["orchestral"], "A long double reed folded in two: reedy and dry."),
    "english-horn": ("Woodwinds", "English Horn", "Lead", (52, 84), 5, "sustain", _s(lambda m: reed2("english-horn", m)), dict(release=0.15, reverb=0.3),
                     ["orchestral", "pastoral"], "An alto oboe: darker, melancholy."),
    "piccolo": ("Woodwinds", "Piccolo", "Lead", (74, 108), 6, "sustain", _s(lambda m: reed2("piccolo", m)), dict(release=0.1, reverb=0.25),
                ["orchestral", "march"], "A flute an octave up: piercing and bright."),
    "pan-flute": ("Woodwinds", "Pan Flute", "Lead", (60, 96), 6, "sustain", _s(lambda m: reed2("pan", m)), dict(release=0.2, reverb=0.3),
                  ["andean", "breathy"], "Tubes blown across: a lot of breath, a chiff at the start."),
    "recorder": ("Woodwinds", "Recorder", "Lead", (60, 96), 6, "sustain", _s(lambda m: reed2("recorder", m)), dict(release=0.1, reverb=0.2),
                 ["baroque", "school"], "A duct flute: pure, a little hollow."),
    "harmonica": ("Woodwinds", "Harmonica", "Lead", (55, 91), 6, "sustain", _s(lambda m: reed2("harmonica", m)), dict(release=0.1, reverb=0.12),
                  ["blues", "folk"], "Free reeds in the hands: bent into the note, a little beating."),
    "ocarina": ("Woodwinds", "Ocarina", "Lead", (60, 96), 6, "sustain", _s(lambda m: reed2("ocarina", m)), dict(release=0.1, reverb=0.25),
                ["game", "folk"], "A vessel flute: a nearly pure, round tone."),
    "shakuhachi": ("Woodwinds", "Shakuhachi", "Lead", (55, 86), 6, "sustain", _s(lambda m: reed2("shakuhachi", m)), dict(release=0.25, reverb=0.35),
                   ["japanese", "breathy"], "A bamboo flute: breath, a scoop into the note."),
    "breathy-flute": ("Woodwinds", "Breathy Flute", "Lead", (60, 96), 5, "sustain", "flute", dict(attack=0.05, release=0.3, reverb=0.4, cutoff=7000),
                      ["ambient", "soft"], "The flute, softer and airier, further away."),
    # synths
    "acid-lead": ("Synths", "Acid Lead", "Lead", (36, 96), 6, "sustain", _s(lambda m: synth2("acid-lead", m)), dict(release=0.1, reverb=0.15, drive=0.2),
                  ["acid", "techno"], "A resonant filter sweeping down a saw: squelchy lead."),
    "sync-lead": ("Synths", "Sync Lead", "Lead", (36, 96), 6, "sustain", _s(lambda m: synth2("sync", m)), dict(release=0.1, reverb=0.15),
                  ["80s", "analogue"], "Hard-synced oscillators: a tearing, vocal sweep."),
    "pwm-lead": ("Synths", "PWM Strings", "Pad", (36, 96), 6, "sustain", _s(lambda m: synth2("pwm", m)), dict(release=0.4, chorus=0.3, reverb=0.3),
                 ["analogue", "pad"], "Pulse waves of moving width: lush and hollow."),
    "sine-lead": ("Synths", "Sine Lead", "Lead", (36, 96), 6, "sustain", _s(lambda m: synth2("sine", m)), dict(release=0.12, reverb=0.2),
                  ["pure", "whistle"], "A nearly pure tone with vibrato: a whistle."),
    "string-machine": ("Synths", "String Machine", "Pad", (36, 96), 6, "sustain", _s(lambda m: synth2("string-machine", m)),
                       dict(release=0.8, chorus=0.6, reverb=0.35), ["70s", "ensemble"], "A divide-down string synth through an ensemble chorus: 70s strings."),
    "poly-synth": ("Synths", "Poly Synth", "Keys", (36, 96), 6, "sustain", _s(lambda m: synth2("poly", m)), dict(release=0.35, chorus=0.35, reverb=0.2),
                   ["80s", "analogue", "synthwave"], "An 80s polysynth: saws and a sub, the filter opening."),
    "dark-pad": ("Synths", "Dark Pad", "Pad", (36, 96), 6, "sustain", _s(lambda m: synth2("dark-pad", m)), dict(attack=0.5, release=2.0, reverb=0.5),
                 ["ambient", "cinematic"], "Detuned saws behind a closed filter: a dark bed."),
    "choir-pad": ("Synths", "Choir Pad", "Pad", (36, 96), 6, "sustain", _s(lambda m: synth2("choir-pad", m)), dict(release=1.5, chorus=0.3, reverb=0.55),
                  ["ambient", "vocal"], "A pad that sings \u201caah\u201d."),
    "air-pad": ("Synths", "Air Pad", "Pad", (36, 96), 6, "sustain", _s(lambda m: synth2("air-pad", m)), dict(release=2.0, reverb=0.6),
                ["ambient", "breathy"], "Soft triangles and tuned breath."),
    "fm-bell": ("Synths", "FM Bell", "Keys", (48, 103), 6, "decay", _d(lambda m: synth2("fm-bell", m)), dict(release=1.0, reverb=0.35),
                ["FM", "bell"], "An inharmonic FM ratio: a glassy bell."),
    "arp-pluck": ("Synths", "Arp Pluck", "Pluck", (36, 96), 6, "decay", _d(lambda m: synth2("arp-pluck", m)), dict(release=0.15, reverb=0.2),
                  ["arpeggio", "electronic"], "A snappy, short saw: made for arpeggiators."),
    "hoover": ("Synths", "Hoover", "Lead", (36, 84), 6, "sustain", _s(lambda m: synth2("hoover", m)), dict(release=0.2, reverb=0.2),
               ["rave", "90s"], "Detuned pulses diving into the note: the rave stab."),
    "house-stab": ("Synths", "House Stab", "Keys", (36, 91), 6, "decay", _d(lambda m: synth2("house-stab", m)), dict(release=0.1, reverb=0.2),
                   ["house", "90s"], "A short, bright chord stab."),
    "trance-pluck": ("Synths", "Trance Pluck", "Pluck", (36, 96), 6, "decay", _d(lambda m: synth2("trance-pluck", m)), dict(release=0.3, reverb=0.35),
                     ["trance", "edm"], "Five saws through a filter snapping shut."),
    "supersaw-pad": ("Synths", "Supersaw Pad", "Pad", (36, 96), 6, "sustain", "supersaw", dict(attack=0.4, release=1.5, reverb=0.5),
                     ["trance", "pad"], "The supersaw, slowly swelling."),
    "big-lead": ("Synths", "Big Lead", "Lead", (36, 96), 6, "sustain", "saw-lead", dict(drive=0.45, chorus=0.3, reverb=0.25),
                 ["edm", "analogue"], "The saw lead, overdriven and wide."),
    "soft-pad": ("Synths", "Soft Pad", "Pad", (36, 96), 6, "sustain", "warm-pad", dict(attack=0.8, release=2.5, cutoff=1500, reverb=0.55),
                 ["ambient", "soft"], "The warm pad, darker and slower."),
    "eighties-poly": ("Synths", "80s Brass Poly", "Keys", (36, 96), 6, "sustain", "poly-synth", dict(chorus=0.6, reverb=0.35, attack=0.02),
                      ["80s", "synthwave"], "The poly synth through a wide chorus."),
    # voices
    "female-ooh": ("Voices", "Female Ooh", "Voice", (57, 84), 5, "sustain", _s(lambda m: voice2("female-ooh", m)), dict(release=0.5, reverb=0.4),
                   ["choir", "vocal"], "Four voices on \u201cooh\u201d, up high."),
    "male-choir": ("Voices", "Male Choir", "Voice", (40, 67), 5, "sustain", _s(lambda m: voice2("male-choir", m)), dict(release=0.6, reverb=0.45),
                   ["choir", "vocal"], "Six low voices on \u201caah\u201d."),
    "scat-voice": ("Voices", "Scat Doo", "Voice", (48, 79), 5, "decay", _d(lambda m: voice2("scat", m)), dict(release=0.15, reverb=0.2),
                   ["jazz", "vocal"], "A short sung \u201cdoo\u201d: for vocal riffs."),
    "breathy-vox": ("Voices", "Breathy Vox", "Voice", (48, 79), 5, "sustain", _s(lambda m: voice2("breathy", m)), dict(release=0.6, reverb=0.45),
                    ["pop", "airy"], "A soft, breathy voice."),
    "cathedral-choir": ("Voices", "Cathedral Choir", "Voice", (48, 84), 5, "sustain", "choir-aah", dict(attack=0.3, release=1.5, reverb=0.85),
                        ["choir", "sacred"], "The choir in a cathedral."),
    # world
    "sitar": ("World", "Sitar", "Pluck", (48, 84), 5, "decay", _d(lambda m: world_pluck("sitar", m)), dict(release=0.4, reverb=0.2),
              ["indian", "raga"], "A buzzing bridge and sympathetic strings: India's long-necked lute."),
    "koto": ("World", "Koto", "Pluck", (48, 91), 5, "decay", _d(lambda m: world_pluck("koto", m)), dict(release=0.3, reverb=0.25),
             ["japanese"], "Thirteen silk strings plucked with picks: Japan's zither."),
    "shamisen": ("World", "Shamisen", "Pluck", (48, 84), 5, "decay", _d(lambda m: world_pluck("shamisen", m)), dict(release=0.1, reverb=0.15),
                 ["japanese"], "A skin-covered lute struck with a big plectrum: a snap and a buzz."),
    "oud": ("World", "Oud", "Pluck", (36, 76), 5, "decay", _d(lambda m: world_pluck("oud", m)), dict(release=0.2, reverb=0.2),
            ["arabic", "maqam"], "A fretless lute with a deep, round body."),
    "balalaika": ("World", "Balalaika", "Pluck", (52, 84), 6, "decay", _d(lambda m: world_pluck("balalaika", m)), dict(release=0.1, reverb=0.15),
                  ["russian", "folk"], "A triangular body: bright, often strummed fast."),
    "bouzouki": ("World", "Bouzouki", "Pluck", (48, 84), 6, "decay", _d(lambda m: world_pluck("bouzouki", m)), dict(release=0.2, reverb=0.2),
                 ["greek", "irish"], "Paired metal strings, octaves in the bass: ringing and bright."),
    "dulcimer": ("World", "Hammered Dulcimer", "Keys", (48, 88), 6, "decay", _d(lambda m: world_pluck("dulcimer", m)), dict(release=0.6, reverb=0.25),
                 ["folk", "santur"], "Courses of metal strings struck with little hammers."),
    "zither": ("World", "Zither", "Pluck", (48, 88), 6, "decay", _d(lambda m: world_pluck("zither", m)), dict(release=0.5, reverb=0.25),
               ["alpine", "folk"], "Many strings over a soundbox, plucked: a bright ring."),
    "steel-drum": ("World", "Steel Drum", "Keys", (55, 91), 6, "decay", _d(steel_drum), dict(release=0.5, reverb=0.25),
                   ["caribbean", "calypso"], "A tuned oil drum: each note with its octave and twelfth."),
    "erhu": ("World", "Erhu", "Lead", (55, 91), 5, "sustain", _s(lambda m: bowed("erhu", m)), dict(release=0.3, reverb=0.3),
             ["chinese"], "A two-string fiddle with a snakeskin body: nasal, singing, sliding."),
    "bagpipe": ("World", "Bagpipe", "Lead", (55, 81), 5, "sustain", _s(lambda m: bagpipe(m)), dict(release=0.05, reverb=0.3),
                ["scottish", "celtic"], "A chanter's loud double reed."),
    "didgeridoo": ("World", "Didgeridoo", "Bass", (31, 48), 4, "sustain", _s(lambda m: didgeridoo(m)), dict(release=0.3, reverb=0.2),
                   ["australian", "drone"], "A long tube and buzzing lips: a drone with a moving mouth."),
    # drum kits
    "jazz-brushes": ("Drums", "Jazz Brushes", "Kick", None, None, "kit", "brushes", dict(reverb=0.15), ["kit", "jazz", "brushes"],
                     "Brushes on the snare (tap, slap, swish on E2), a small kick, a dark ride."),
    "rock-room": ("Drums", "Rock Room Kit", "Kick", None, None, "kit", "room", dict(reverb=0.05), ["kit", "rock", "room"],
                  "A big rock kit recorded in a live room: the room in every hit."),
    "lofi-kit": ("Drums", "Lo-Fi Kit", "Kick", None, None, "kit", "lofi", dict(reverb=0.05), ["kit", "lo-fi", "hip hop"],
                 "Drums through an old 8-bit sampler: dusty, crunchy."),
    "trap-kit": ("Drums", "Trap Kit", "Kick", None, None, "kit", "trap", dict(reverb=0.05), ["kit", "trap", "808"],
                 "An 808 that booms for seconds (B1), a punchy kick (C2), snappy snare and tight hats for rolls."),
    "funk-kit": ("Drums", "Funk Kit", "Kick", None, None, "kit", "funk", dict(reverb=0.06), ["kit", "funk", "dry"],
                 "Tight and dry, with a ghost-note snare on E2."),
    "vintage-rhythm": ("Drums", "Vintage Rhythm Box", "Kick", None, None, "kit", "cr78", dict(reverb=0.1), ["kit", "vintage", "70s"],
                       "An early rhythm machine: round kick, soft snare, bongos, guiro, tambourine."),
    "linn-kit": ("Drums", "Linn Kit", "Kick", None, None, "kit", "linn", dict(reverb=0.08), ["kit", "80s", "pop"],
                 "The first sampling drum machine's sound: punchy, gated, 80s pop."),
    "techno-kit": ("Drums", "Techno Kit", "Kick", None, None, "kit", "techno", dict(reverb=0.05), ["kit", "techno", "industrial"],
                   "A distorted kick, a rumble (B1), roomy claps, tight hats."),
    "breakbeat-kit": ("Drums", "Breakbeat Kit", "Kick", None, None, "kit", "breakbeat", dict(reverb=0.05), ["kit", "breakbeat", "jungle"],
                      "A sampled funk break: roomy, gritty -- chop it up."),
    "707-kit": ("Drums", "Drum Machine 707", "Kick", None, None, "kit", "707", dict(reverb=0.06), ["kit", "80s", "house"],
                "A mid-80s digital drum machine: tight kick, crisp snare, cowbell and tambourine."),
    "electro-kit": ("Drums", "Electro Kit", "Kick", None, None, "kit", "electro", dict(reverb=0.1), ["kit", "80s", "electro"],
                    "Electronic pads: toms that dive, a zappy snare."),
    "reggae-kit": ("Drums", "Reggae Kit", "Kick", None, None, "kit", "reggae", dict(reverb=0.12), ["kit", "reggae", "one drop"],
                   "A high, tight snare and a rim click: for the one drop."),
    "stadium-kit": ("Drums", "Stadium Kit", "Kick", None, None, "kit", "stadium", dict(reverb=0.1), ["kit", "rock", "arena"],
                    "Arena rock: a big kick and snare in a huge room, boomy toms, a long crash."),
    "sp-hiphop-kit": ("Drums", "Dusty Sampler Kit", "Kick", None, None, "kit", "sp-hiphop", dict(reverb=0.04), ["kit", "hip hop", "boom bap"],
                      "Drums through an old 12-bit sampler: punchy and dusty, for boom bap."),
    "jungle-kit": ("Drums", "Jungle Kit", "Kick", None, None, "kit", "jungle", dict(reverb=0.05), ["kit", "jungle", "drum and bass"],
                   "A break sped up and tuned high: a cracking snare, ghost notes, a ride."),
    "garage-kit": ("Drums", "Garage Kit", "Kick", None, None, "kit", "garage", dict(reverb=0.03), ["kit", "punk", "garage"],
                   "A trashy kit in a small room, the mics pushed: punk and garage rock."),
    "marching-kit": ("Drums", "Marching Drumline", "Snare", None, None, "kit", "marching", dict(reverb=0.15), ["kit", "marching", "drumline"],
                     "Marching snare and rimshots (D2), three bass drums, four tenors, crash cymbals."),
    "industrial-kit": ("Drums", "Industrial Kit", "Kick", None, None, "kit", "industrial", dict(reverb=0.08), ["kit", "industrial", "metal"],
                       "Distorted kicks, metal struck for snares, clanks, noise for hats."),
    "afro-kit": ("Drums", "Afro Kit", "Kick", None, None, "kit", "afro", dict(reverb=0.08), ["kit", "afrobeat", "world"],
                 "A kit with a talking drum, a bell, a shekere and a conga."),
    "latin-percussion": ("Percussion", "Latin Percussion", "Percussion", None, None, "kit", "latin", dict(reverb=0.1), ["kit", "latin", "salsa"],
                         "Congas (open, mute, slap), bongos, timbales, cowbell, agogo, guiro, claves, shakers -- on the General MIDI percussion keys."),
    "hand-percussion": ("Percussion", "Hand Percussion", "Percussion", None, None, "kit", "hand", dict(reverb=0.1), ["kit", "acoustic", "world"],
                        "Djembe, cajon, frame drum, tabla, tambourine, shakers, snaps and claps."),
    "orchestral-percussion": ("Percussion", "Orchestral Percussion", "Percussion", None, None, "kit", "orchestral", dict(reverb=0.2),
                              ["kit", "orchestral", "film"], "Timpani (F, A, C, D), concert bass drum and snare, cymbals, tam-tam, triangle, woodblock, castanets."),
}


from . import stdlib as _stdlib  # noqa: E402

_stdlib._merge_extra(__import__("sys").modules[__name__])
