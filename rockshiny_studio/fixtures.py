"""
fixtures.py -- synthetic WAV files whose timbre is known exactly: the test
fixtures of the timbre extraction (tests/) and the library's synthetic instruments.

  python3 -m rockshiny_studio fixtures OUTDIR           # every fixture: NAME.wav + NAME.truth.json
  from rockshiny_studio.fixtures import make, FIXTURES
  path, truth = make("pluck-A2", "/tmp/fx")

Each fixture is one note made by synth.tone() (the Studio's own envelope model,
so its ADSR is the truth), in a different WAV format, chosen to exercise one
thing the analysis must get right:

  organ-A3      sawtooth-like (1/h), clean ADSR                 16-bit mono, 44.1 kHz
  clarinet-D3   odd harmonics only (even ones absent)           24-bit stereo, extensible header, 48 kHz
  pluck-A2      plucked string: no sustain (decay = T60), partials  float32, 44.1 kHz
                missing at multiples of 5 (plucked at 1/5), inharmonic (B = 1.2e-4)
  bass-E1       41 Hz: the lowest pitch                         16-bit, 22.05 kHz
  voice-C4      a singer (RockShiny's test singer, sing_synth.js): 16-bit, 44.1 kHz
                vowel /a/ formants, 30-cent vibrato, jitter, noise at -30 dB
  pad-C4        slow attack, no decay (sustain 1), long release 32-bit PCM, 44.1 kHz
  chip-A6       1760 Hz square wave (odd harmonics to Nyquist)  8-bit unsigned, 22.05 kHz
  noise-burst   white noise with an envelope: no pitch          16-bit
  silence       nothing: refused                                16-bit
  song-3-notes  three notes in a row (a region picks one)       16-bit stereo

and a whole mix, make_song(): a bass line, a lead (a solo intro, then in the
band), and a drum machine (a kick with a pitch glide, a snare, hats) -- the
ground truth of the instrument extraction (instruments.py).

The truth: f0, midi, harmonic amplitudes (relative: strongest = 1), ADSR, gate,
onset (s in the file), inharmonicity.
"""
import json
import math
import os

import numpy as np

from .synth import tone
from .wav import write_wav

VOWEL_A = [(730, 90), (1090, 110), (2440, 170)]      # /a/ formants (Hz, bandwidth), as RockShiny's test singer


def _formant_gain(f, vowel):
    g = 0.02
    for F, B in vowel:
        g += 1.0 / (1.0 + ((f - F) / (B / 2.0)) ** 2)
    return g


def _voice_amps(f0, sr, n=30):
    """The singer's harmonic amplitudes (RockShiny's sing_synth.js T.voice), vowel /a/."""
    nh = min(n, int((sr / 2 - 200) // f0))
    return [_formant_gain(h * f0, VOWEL_A) / h ** 0.9 for h in range(1, nh + 1)]


def _pluck_amps(n=20, at=0.2):
    """An ideal string plucked at `at` of its length: |sin(pi h at)| / h^2."""
    a = [abs(math.sin(math.pi * h * at)) / h ** 2 for h in range(1, n + 1)]
    return [0.0 if x < 1e-12 else x for x in a]


def _midi(f):
    return 69 + 12 * math.log2(f / 440.0)


# name: (note parameters, file format)
FIXTURES = {
    "organ-A3": dict(f0=220.0, amps=[1.0 / h for h in range(1, 13)], adsr=(0.02, 0.3, 0.6, 0.4), gate=1.2,
                     onset=0.3, dur=2.2, sr=44100, fmt=dict(bits=16)),
    "clarinet-D3": dict(f0=146.832, amps=[(1.0 / h if h % 2 else 0.0) for h in range(1, 16)], adsr=(0.08, 0.15, 0.85, 0.25),
                        gate=1.5, onset=0.2, dur=2.2, sr=48000, channels=2, fmt=dict(bits=24, extensible=True)),
    "pluck-A2": dict(f0=110.0, amps=_pluck_amps(), adsr=(0.004, 2.0, 0.0, 0.1), gate=3.0, onset=0.1, dur=2.6,
                     sr=44100, B=1.2e-4, fmt=dict(bits=32, encoding="float")),
    "bass-E1": dict(f0=41.2034, amps=[1.0, 0.7, 0.45, 0.3, 0.2, 0.12, 0.08, 0.05], adsr=(0.015, 0.5, 0.4, 0.3),
                    gate=1.4, onset=0.15, dur=2.2, sr=22050, fmt=dict(bits=16)),
    "voice-C4": dict(f0=261.626, amps=None, adsr=(0.06, 0.2, 0.8, 0.25), gate=1.4, onset=0.25, dur=2.2, sr=44100,
                     vibrato=30.0, jitter=8.0, noise=-30.0, fmt=dict(bits=16)),
    "pad-C4": dict(f0=261.626, amps=[1.0, 0.6, 0.3, 0.2, 0.1, 0.05], adsr=(0.4, 0.0, 1.0, 1.2), gate=1.6, onset=0.1,
                   dur=3.2, sr=44100, fmt=dict(bits=32)),
    "chip-A6": dict(f0=1760.0, amps=[1.0, 0.0, 1 / 3, 0.0, 1 / 5, 0.0], adsr=(0.005, 0.05, 0.7, 0.08), gate=0.6, onset=0.05,
                    dur=0.9, sr=22050, fmt=dict(bits=8)),
}


def _adsr_dict(a):
    return {"attack": a[0], "decay": a[1], "sustain": a[2], "release": a[3]}


def _note(p, seed=7, gain=0.35):
    sr = p["sr"]
    amps = p["amps"] if p["amps"] is not None else _voice_amps(p["f0"], sr)
    x = tone(sr, p["dur"], p["f0"], amps, _adsr_dict(p["adsr"]), p["gate"], onset=p["onset"],
             inharmonicity=p.get("B", 0.0), vibrato=p.get("vibrato", 0.0), jitter=p.get("jitter", 0.0),
             noise=p.get("noise"), seed=seed, gain=gain)
    return x, amps


def truth_of(name):
    """What the analysis should find in fixture `name`."""
    if name == "noise-burst":
        return {"name": name, "pitched": False, "adsr": _adsr_dict((0.01, 0.4, 0.5, 0.3)), "gate": 0.9, "onset": 0.2}
    if name == "silence":
        return {"name": name, "pitched": False, "silent": True}
    if name == "song-3-notes":
        return {"name": name, "pitched": True, "notes": [dict(truth_of(n), start=s, end=e) for n, s, e in _SONG]}
    p = FIXTURES[name]
    amps = p["amps"] if p["amps"] is not None else _voice_amps(p["f0"], p["sr"])
    top = max(amps)
    return {"name": name, "pitched": True, "f0": p["f0"], "midi": _midi(p["f0"]),
            "amps": [a / top for a in amps], "adsr": _adsr_dict(p["adsr"]), "gate": p["gate"], "onset": p["onset"],
            "inharmonicity": p.get("B", 0.0), "sustained": p["adsr"][2] > 0, "sampleRate": p["sr"],
            "channels": p.get("channels", 1), "format": p["fmt"]}


# the song: (fixture, start, end) -- each note sits in its own region of the file
_SONG = [("organ-A3", 0.0, 2.2), ("pluck-A2", 2.4, 5.0), ("voice-C4", 5.2, 7.4)]


def signal(name, seed=7):
    """(samples, sample rate) of a fixture (mono, or (n, 2) for stereo ones)."""
    if name == "silence":
        return np.zeros(int(0.5 * 44100)), 44100
    if name == "noise-burst":
        from .synth import adsr_level
        sr = 44100
        rng = np.random.default_rng(seed)
        t = np.arange(int(1.6 * sr)) / sr
        env = adsr_level(t - 0.2, 0.01, 0.4, 0.5, 0.3, 0.9)
        return 0.15 * rng.normal(0, 1, len(t)) * env, sr
    if name == "song-3-notes":
        sr = 44100
        out = np.zeros((int(7.6 * sr), 2))
        for i, (n, s, _e) in enumerate(_SONG):
            p = dict(FIXTURES[n], sr=sr)
            x, _ = _note(p, seed=seed + i)
            if x.ndim == 1:
                x = np.stack([x, x * 0.9], axis=1)
            i0 = int(round(s * sr))
            out[i0:i0 + len(x)] += x[: len(out) - i0]
        return out, sr
    p = FIXTURES[name]
    x, _ = _note(p, seed=seed)
    if p.get("channels", 1) == 2:
        x = np.stack([x, 0.8 * x], axis=1)
    return x, p["sr"]


ALL = list(FIXTURES) + ["noise-burst", "silence", "song-3-notes"]


def make(name, outdir, seed=7):
    """Write fixture `name` as OUTDIR/NAME.wav (+ NAME.truth.json) -> (wav path, truth)."""
    os.makedirs(outdir, exist_ok=True)
    x, sr = signal(name, seed)
    fmt = FIXTURES[name]["fmt"] if name in FIXTURES else dict(bits=16)
    path = os.path.join(outdir, name + ".wav")
    write_wav(path, x, sr, **fmt)
    truth = truth_of(name)
    with open(os.path.join(outdir, name + ".truth.json"), "w") as f:
        json.dump(truth, f, indent=1)
    return path, truth


def make_all(outdir, names=None):
    """Every fixture (or `names`) -> {name: (path, truth)}."""
    return {n: make(n, outdir) for n in (names or ALL)}


# ---- a whole song, for the instrument extraction ----------------------------------------------------

SONG_TRUTH = {
    "tempo": 120.0,
    "bass": {"amps": [1.0, 0.7, 0.45, 0.3, 0.2, 0.12, 0.08, 0.05], "notes": [41.2034, 48.9994, 55.0, 61.7354],
             "adsr": (0.015, 0.5, 0.4, 0.3)},
    "lead": {"amps": [(1.0 / h if h % 2 else 0.0) for h in range(1, 14)], "notes": [293.665, 349.228, 440.0],
             "adsr": (0.04, 0.2, 0.8, 0.2)},
    "kick": {"from": 120.0, "to": 45.0, "time": 0.03},
    "hat": {"band": (6000.0, 16000.0)},
    "snare": {"tone": 190.0},
}


def _drum_kick(sr, rng):
    T = SONG_TRUTH["kick"]
    n = int(0.35 * sr)
    t = np.arange(n) / sr
    f = T["to"] + (T["from"] - T["to"]) * np.exp(-t / T["time"])
    body = np.sin(2 * np.pi * np.cumsum(f) / sr) * np.exp(-t / 0.09)
    click = rng.normal(0, 1, n) * np.exp(-t / 0.004) * 0.5
    return body + click


def _drum_noise(sr, rng, band, decay, n_s=0.2, tone=None):
    n = int(n_s * sr)
    t = np.arange(n) / sr
    x = rng.normal(0, 1, n)
    F = np.fft.rfft(x)
    f = np.fft.rfftfreq(n, 1 / sr)
    F[(f < band[0]) | (f > band[1])] = 0
    x = np.fft.irfft(F, n=n)
    x /= np.sqrt(np.mean(x * x))
    x *= np.exp(-t / decay)
    if tone:
        x += 1.2 * np.sin(2 * np.pi * tone * t) * np.exp(-t / 0.05)
    return x


def song_signal(sr=44100, seconds=20.0, seed=11):
    """The synthetic song (mono): 0-4 s the lead alone; from 4 s the bass line and the drums; 12-20 s the lead again."""
    rng = np.random.default_rng(seed)
    n = int(seconds * sr)
    out = np.zeros(n)
    beat = 60.0 / SONG_TRUTH["tempo"]

    def add(x, t0, gain):
        i = int(round(t0 * sr))
        if i < n:
            out[i:i + len(x)] += gain * x[:n - i]

    B, L = SONG_TRUTH["bass"], SONG_TRUTH["lead"]
    for k, t0 in enumerate(np.arange(4.0, seconds - 1.0, 2 * beat)):      # the bass: a note every two beats
        f0 = B["notes"][k % len(B["notes"])]
        add(tone(sr, 1.3, f0, B["amps"], {"attack": B["adsr"][0], "decay": B["adsr"][1], "sustain": B["adsr"][2],
                                          "release": B["adsr"][3]}, 0.85, seed=seed + k, gain=1.0), t0, 0.35)
    lead_times = [(0.2, 0), (1.7, 1), (12.2, 2), (14.2, 0), (16.2, 1)]       # the lead: the intro, then over the band
    for k, (t0, j) in enumerate(lead_times):
        add(tone(sr, 1.8, L["notes"][j], L["amps"], {"attack": L["adsr"][0], "decay": L["adsr"][1], "sustain": L["adsr"][2],
                                                     "release": L["adsr"][3]}, 1.3, seed=seed + 100 + k, gain=1.0), t0, 0.3)
    kick = _drum_kick(sr, np.random.default_rng(seed + 1))                     # the drum machine: the same samples every time
    hat = _drum_noise(sr, np.random.default_rng(seed + 2), SONG_TRUTH["hat"]["band"], 0.03, 0.12)
    snare = _drum_noise(sr, np.random.default_rng(seed + 3), (1000.0, 6000.0), 0.08, 0.25, SONG_TRUTH["snare"]["tone"])
    for k, t0 in enumerate(np.arange(4.0, seconds - 0.5, beat)):
        add(kick, t0, 0.55)
        add(hat, t0 + beat / 2, 0.06)
        if k % 2 == 1:
            add(snare, t0, 0.12)
    return out, sr


def make_song(outdir, seed=11):
    """Write the synthetic song as OUTDIR/synthetic-song.wav -> (path, SONG_TRUTH)."""
    x, sr = song_signal(seed=seed)
    path = os.path.join(outdir, "synthetic-song.wav")
    os.makedirs(outdir, exist_ok=True)
    write_wav(path, np.stack([x, x], axis=1) * 0.9, sr, bits=16)
    return path, SONG_TRUTH
