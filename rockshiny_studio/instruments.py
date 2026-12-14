"""
instruments.py -- the instruments of a song: notes and drum hits found in a
mix, isolated, measured (timbre.py) and named -- the raw material of presets.

  found = extract_instruments("songs/edyn.wav")          # [Instrument, ...], best first
  for i in found: print(i.category, i.name, i.start, i.timbre["pitch"])

The pipeline (separate.py has the signal tools):

 1. harmonic / percussive separation of the mix (HPSS);
 2. notes: up to three pitches per frame on the harmonic part (iterative
    estimation and cancellation), linked into notes: the same pitch (+-50
    cents) frame after frame, split where the note is played again;
 3. each note is scored by its *dominance* -- the share of the mix's energy its
    partials hold (a note playing alone scores near 1, a note in a full chorus
    0.1) -- and its length and level; the best of each register are isolated
    (the partials of its pitch, refined with the inharmonicity of the note, kept
    by a comb mask) and measured by extract_timbre();
 4. drum hits: onsets of the percussive part, sorted into kick / snare / hat
    by where their energy is, the hit of each kind that stands most on its own
    measured as is (and, for a kick, the glide of its pitch);
 5. near duplicates are dropped (the same sound, another note), and each
    instrument gets a category (Bass, Lead, Pad, Pluck, Keys, Kick, Snare,
    Hat, FX) from its pitch, envelope and spectrum.

Everything is deterministic, numpy only (scipy makes the HPSS faster).
"""
import math
import os

import numpy as np

from . import separate as SEP
from .timbre import TimbreError, extract_timbre, note_name
from .wav import read_wav

CATEGORIES = ["Bass", "Keys", "Lead", "Pad", "Pluck", "Voice", "Kick", "Snare", "Hat", "Percussion", "FX", "Synthetic"]


class Instrument:
    """One sound found in a song: where (start, end s), its measured timbre, its category,
    a score (higher: cleaner), and how it was found (kind: "note" | "hit")."""

    def __init__(self, kind, start, end, timbre, category, score, info=None):
        self.kind, self.start, self.end, self.timbre = kind, start, end, timbre
        self.category, self.score, self.info = category, score, info or {}
        self.name = ""

    def __repr__(self):
        p = self.timbre.get("pitch") or {}
        return (f"<Instrument {self.category} {self.name!r} {self.kind} {self.start:.2f}-{self.end:.2f}s "
                f"{p.get('note', '-')} score {self.score:.2f}>")


# ---- the mix ---------------------------------------------------------------------------------------

class Mix:
    """A song's mono mix, its harmonic and percussive parts (computed once)."""

    def __init__(self, x, sr, log=None):
        self.sr, self.x = sr, np.asarray(x, dtype=np.float32)
        log = log or (lambda *a: None)
        self.n_fft, self.hop = 4096, 1024
        log("  separating the harmonic and percussive parts")
        X = SEP.stft(self.x, self.n_fft, self.hop)
        H, P = SEP.hpss_masks(np.abs(X))
        self.harmonic = SEP.istft(X * H, self.n_fft, self.hop, len(self.x)).astype(np.float32)
        self.percussive = SEP.istft(X * P, self.n_fft, self.hop, len(self.x)).astype(np.float32)
        del X, H, P

    @classmethod
    def load(cls, path, log=None):
        x, info = read_wav(path)
        return cls(x.mean(axis=1), info["sampleRate"], log)


# ---- notes ------------------------------------------------------------------------------------------

def _midi(f):
    return 69 + 12 * np.log2(np.maximum(f, 1e-9) / 440.0)


def find_notes(mix, voices=3, min_len=0.14, min_share=0.12):
    """Notes in the harmonic part: [{start, end, f0, midi, share (mean dominance), level
    (dB re the loudest note), frames}], from the multi-pitch tracks."""
    n_fft, hop, sr = 8192, 1024, mix.sr
    Y = SEP.stft(mix.harmonic, n_fft, hop)
    M = np.abs(Y)
    f0, sal, comb = SEP.pitch_tracks(M, sr, n_fft, voices=voices)
    # dominance: the share of the energy in the note's own band (from just under its pitch up)
    # that its partials hold -- a lead over a loud bass can still stand out
    share = np.stack([comb[:, v] / (SEP.band_energy(M, sr, n_fft, 0.8 * f0[:, v]) + 1e-20) for v in range(voices)], axis=1)
    del Y, M
    n = f0.shape[0]
    mid = _midi(f0)
    active, done = [], []
    for i in range(n):
        dets = [(mid[i, v], share[i, v], f0[i, v]) for v in range(voices) if share[i, v] >= min_share]
        used = set()
        for note in active:                                     # continue the notes still sounding
            best = None
            for j, (m, s, f) in enumerate(dets):
                if j not in used and abs(m - note["m"]) < 0.5 and (best is None or s > dets[best][1]):
                    best = j
            if best is not None:
                used.add(best)
                m, s, f = dets[best]
                note["frames"].append(i); note["share"].append(s); note["f"].append(f)
                note["e"].append(float(comb[i, [k for k in range(voices) if f0[i, k] == f][0]]))
                note["m"] = 0.8 * note["m"] + 0.2 * m
                note["gap"] = 0
            else:
                note["gap"] += 1
        for j, (m, s, f) in enumerate(dets):                    # new notes
            if j not in used:
                active.append({"m": m, "frames": [i], "share": [s], "f": [f], "e": [float(comb[i, [k for k in range(voices) if f0[i, k] == f][0]])], "gap": 0})
        still = []
        for note in active:
            (done if note["gap"] > 2 else still).append(note)
        active = still
    done += active
    notes = []
    for nt in done:
        for part in _split_reattacks(nt):
            fr = np.array(part["frames"])
            if (fr[-1] - fr[0] + 1) * hop / sr < min_len:
                continue
            fs = np.array(part["f"])
            f = float(np.median(fs))
            notes.append({"start": fr[0] * hop / sr, "end": (fr[-1] + 1) * hop / sr, "f0": f, "midi": float(_midi(f)),
                          "share": float(np.mean(part["share"])), "energy": float(np.mean(part["e"])),
                          "stability": float(np.std(1200 * np.log2(fs / f))), "frames": (int(fr[0]), int(fr[-1]))})
    if notes:
        top = max(nt["energy"] for nt in notes)
        for nt in notes:
            nt["level"] = 10 * math.log10(max(nt["energy"], 1e-30) / top)
    return sorted(notes, key=lambda d: d["start"])


def _split_reattacks(note, dip_db=6.0):
    """A note played again on the same pitch: split where its energy dips by dip_db
    between two louder moments."""
    e = 10 * np.log10(np.maximum(np.array(note["e"]), 1e-30))
    cuts = []
    run_max, i_min = e[0], None
    for i in range(1, len(e)):
        if i_min is None or e[i] < e[i_min]:
            if e[i] < run_max - dip_db:
                i_min = i
        if i_min is not None and e[i] > e[i_min] + dip_db:
            cuts.append(i_min)
            run_max, i_min = e[i], None
        run_max = max(run_max, e[i]) if i_min is None else run_max
    parts, a = [], 0
    for c in cuts + [len(e)]:
        parts.append({k: note[k][a:c] for k in ("frames", "share", "f", "e")})
        a = c
    return [p for p in parts if p["frames"]]


def note_score(note):
    """Cleaner first: dominance, then length (up to 1.5 s), then level."""
    return note["share"] * math.sqrt(min(note["end"] - note["start"], 1.5)) * (1 + max(note["level"], -40) / 80.0) \
        * (1.0 if note["stability"] < 25 else 0.6)


def _parent_note(Y, bin_hz, f0):
    """Is f0 a partial of a lower note g = f0 / k (k = 2, 3)? Grouping by common fate: a
    partial rises and falls with its note's fundamental. So f0 is taken for one when g is a
    peak of the spectrum (6 dB over its surroundings, +-1 semitone) at least 70 % as strong
    as f0, and their levels frame by frame correlate by 0.8 or more. A note over a bass line
    does not move with the bass. Y: the note's frames x bins (magnitudes); the surroundings
    are at least 6 bins either side (a short window's peak is wider than a semitone)."""
    spec = Y.mean(axis=0)

    def track(fr):
        k = fr / bin_hz
        a, b = max(1, int(k * 2 ** (-0.25 / 12))), min(Y.shape[1] - 1, int(math.ceil(k * 2 ** (0.25 / 12))) + 1)
        if b <= a:
            return None, 0.0
        span = max(6.0, k * (2 ** (1 / 12) - 1))                  # (at least 6 bins: more than the peak's own lobe)
        lo, hi = max(1, int(k - span)), min(Y.shape[1], int(k + span) + 1)
        return Y[:, a:b].max(axis=1), float(np.median(spec[lo:hi]))
    ef, _ = track(f0)
    if ef is None or len(ef) < 4 or ef.mean() <= 0:
        return False
    for k in (2, 3):
        eg, med = track(f0 / k)
        if eg is None or eg.mean() < 0.7 * ef.mean() or eg.mean() < 2.0 * med:
            continue
        if np.std(ef) > 0 and np.std(eg) > 0 and float(np.corrcoef(ef, eg)[0, 1]) >= 0.8:
            return True
    return False


def isolate_note(mix, note, pre=0.08, post=0.35, until=None, others=()):
    """The partials of a note, out of the harmonic part: (samples, offset s of sample 0,
    f0, B). `others`: notes sounding at the same time -- where one of their partials
    falls on one of this note's (above its fundamental), the comb leaves that bin out:
    the partial cannot be told apart, so it is better missing than someone else's."""
    sr = mix.sr
    f0 = note["f0"]
    # a window long enough that a partial spacing (f0) spans 14 bins or more: the comb keeps each
    # partial's whole main lobe (3 bins either side) and nothing of a neighbour a few Hz away
    n_fft = int(min(16384, max(2048, 2 ** math.ceil(math.log2(14 * sr / f0)))))
    hop = n_fft // 4
    t0 = max(0.0, note["start"] - pre)
    t1 = note["end"] + post if until is None else min(note["end"] + post, max(until, note["end"]))
    a, b = int(t0 * sr), min(len(mix.harmonic), int(t1 * sr))
    seg = mix.harmonic[max(0, a - n_fft):b + n_fft]
    off = max(0, a - n_fft)
    Y = SEP.stft(seg, n_fft, hop)
    # f0 (and B) refined on the note's own spectrum, then its comb
    k0 = int((note["start"] - off / sr) * sr / hop)
    k1 = max(k0 + 1, int((note["end"] - off / sr) * sr / hop))
    spec = np.abs(Y[k0:k1]).mean(axis=0)
    f, B = SEP.refine_f0(spec, sr / n_fft, f0)
    note["parent"] = _parent_note(np.abs(Y[max(0, k0 - 2):k1 + 2]), sr / n_fft, f)
    m = SEP.comb_mask(Y.shape[1], sr / n_fft, f, B, width_cents=30.0 if f0 >= 150 else 45.0)
    keep_f = int(round(1.5 * f * n_fft / sr))                       # (its own fundamental is always its own)
    for o in others:                                                # (their strong partials only: h <= 10)
        om = SEP.comb_mask(Y.shape[1], sr / n_fft, o["f0"], 0.0, width_cents=20.0, fmax=10.5 * o["f0"])
        om[:keep_f] = 0.0
        m = m * (1.0 - np.minimum(1.0, 1.5 * om))
    y = SEP.istft(Y * m[None, :], n_fft, hop, len(seg))
    s = a - off
    return y[s:s + (b - a)].astype(np.float32), t0, f, B


# ---- drum hits --------------------------------------------------------------------------------------

# where each drum is heard: (source, low Hz, high Hz) of its onsets, the strongest share of them
# kept, the band kept in its sample, and its longest sample (s)
DRUMS = {"Kick": ("mix", 30, 150, 0.35, (0, 6000), 0.4), "Snare": ("percussive", 1000, 5000, 0.5, (150, 20000), 0.3),
         "Hat": ("percussive", 6000, 16000, 0.6, (3000, 20000), 0.2)}


def band_onsets(x, sr, lo, hi, n_fft=2048, hop=256, keep=0.6):
    """Onsets in one frequency band: peaks of the spectral flux (log magnitude) over an
    adaptive threshold, the `keep` strongest share of them -> [{t, strength}]."""
    X = np.abs(SEP.stft(x, n_fft, hop))
    f = np.fft.rfftfreq(n_fft, 1 / sr)
    band = (f >= lo) & (f < hi)
    L = np.log1p(1000 * X[:, band])
    flux = np.concatenate([[0.0], np.maximum(L[1:] - L[:-1], 0).sum(axis=1)])
    w = int(0.4 * sr / hop)
    win = np.lib.stride_tricks.sliding_window_view(np.pad(flux, w, mode="edge"), 2 * w + 1)[:len(flux)]
    thr = np.median(win, axis=1) + 1.0 * np.std(win, axis=1)
    peaks = [i for i in range(1, len(flux) - 1) if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] > flux[i + 1]]
    ons, last = [], -1e9
    for i in peaks:                                              # at most one per 60 ms
        if (i - last) * hop / sr >= 0.06:
            ons.append({"t": i * hop / sr, "strength": float(flux[i])})
            last = i
    if not ons:
        return []
    cut = np.quantile([o["strength"] for o in ons], 1 - keep)
    ons = [o for o in ons if o["strength"] >= cut]
    # the flux of a long window peaks early (as the hit enters the window's rising edge): each onset
    # is moved to where the band's energy (1 ms resolution) first rises past 10 % of the hit's peak,
    # looked for from a quarter window before to three quarters after
    F = np.fft.rfft(np.asarray(x, dtype=np.float64))
    fq = np.fft.rfftfreq(len(x), 1 / sr)
    y = np.fft.irfft(F * ((fq >= lo) & (fq < hi)), n=len(x))
    w = max(1, int(0.001 * sr))
    e = np.convolve(y * y, np.ones(w) / w, mode="same")
    span = n_fft / float(sr)
    for o in ons:
        a, b = max(0, int((o["t"] - 0.25 * span) * sr)), min(len(e), int((o["t"] + 0.75 * span) * sr))
        if b - a < 2 * w:
            continue
        pk = a + int(np.argmax(e[a:b]))
        below = np.nonzero(e[a:pk + 1] < 0.1 * e[pk])[0]
        o["t"] = (a + (int(below[-1]) + 1 if len(below) else 0)) / sr
    return ons


def find_drums(mix):
    """Onsets of each drum (Kick, Snare, Hat): {kind: [{t, strength}]}. A kick is an onset
    in the low band *with a click*: an onset of the percussive part above 1 kHz at the
    same moment (+-20 ms) -- bass notes start in the low band too, without one."""
    out = {}
    for kind, (src, lo, hi, keep, _band, _len) in DRUMS.items():
        x = mix.x if src == "mix" else mix.percussive
        out[kind] = band_onsets(x, mix.sr, lo, hi, keep=keep)
    clicks = np.array([o["t"] for o in band_onsets(mix.percussive, mix.sr, 1000, 10000, keep=1.0)])
    if len(clicks):
        out["Kick"] = [o for o in out["Kick"] if np.min(np.abs(clicks - o["t"])) < 0.02]
    return out


def _filtered(x, sr, band):
    F = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    lo, hi = band
    g = np.ones_like(f)
    if lo > 0:
        g *= 1 / np.sqrt(1 + (lo / np.maximum(f, 1e-9)) ** 8)       # 4th-order-like slopes
    if hi < sr / 2:
        g *= 1 / np.sqrt(1 + (f / hi) ** 8)
    return np.fft.irfft(F * g, n=len(x))


def drum_sample(mix, onsets, kind, pre=0.02, max_hits=64):
    """One drum of the song as a clean sample: its hits aligned on the sample by
    cross-correlation and averaged -- a drum machine plays the same sample every time,
    so the drum adds up while the rest of the mix, not locked to it, cancels out.
    Each hit is filtered to the drum's band first; a kick keeps its full band for the
    click only (its first 25 ms) and its low end after, which leaves out the hats
    played in step with it. The sample stops before the drum's usual next hit.
    Returns {samples, hits, consistency (split-half reliability of the average: 1 = the
    same sound every time, 0 = nothing in common), length} or None."""
    sr = mix.sr
    if len(onsets) < 4:
        return None
    _src, _lo, _hi, _keep, band, length = DRUMS[kind]
    strong_t = np.sort([o["t"] for o in sorted(onsets, key=lambda o: -o["strength"])[:max(4, len(onsets) // 2)]])
    gaps = np.diff(strong_t)
    if len(gaps):                                               # played faster than its length: stop before the next hit
        length = max(0.06, min(length, float(np.percentile(gaps, 20)) - 0.01))
    strong = sorted(onsets, key=lambda o: -o["strength"])[:max_hits]
    n, p, slack = int(length * sr), int(pre * sr), int(0.012 * sr)
    X = mix.x.astype(np.float64)
    segs = []
    for o in strong:
        a = int(o["t"] * sr) - p - slack
        if a >= 0 and a + n + 2 * slack <= len(X):
            x = X[a:a + n + 2 * slack]
            if kind == "Kick":                                  # the click in full, then the low end only
                t = (np.arange(len(x)) - slack - p) / sr
                w = np.clip((0.045 - t) / 0.02, 0, 1)
                segs.append(_filtered(x, sr, band) * w + _filtered(x, sr, (0, 1200)) * (1 - w))
            else:
                segs.append(_filtered(x, sr, band))
    if len(segs) < 4:
        return None
    S = np.array(segs)
    ref = np.median(S, axis=0)                                  # a first, robust reference
    for _ in range(2):                                          # align, average, align again
        R = np.conj(np.fft.rfft(ref))
        aligned = []
        for k in range(len(S)):
            cc = np.fft.irfft(np.fft.rfft(S[k]) * R, n=S.shape[1])
            lags = np.concatenate([cc[-slack:], cc[:slack + 1]])
            lag = int(np.argmax(lags)) - slack
            aligned.append(S[k, slack + lag:slack + lag + n])
        A = np.array(aligned)
        ref = np.concatenate([np.zeros(slack), A.mean(axis=0), np.zeros(slack)])
    y = A.mean(axis=0)
    # how reproducible the average is: the averages of the odd and of the even hits,
    # correlated (split-half reliability, Spearman-Brown corrected for all the hits)
    h1, h2 = A[0::2].mean(axis=0), A[1::2].mean(axis=0)
    r = float(np.dot(h1, h2) / (np.linalg.norm(h1) * np.linalg.norm(h2) + 1e-20))
    reliability = 2 * r / (1 + r) if r > -1 else 0.0
    fade = int(0.005 * sr)                                      # a short fade at the end
    y[-fade:] *= np.linspace(1, 0, fade)
    return {"samples": y.astype(np.float32), "hits": len(A), "consistency": max(0.0, reliability), "length": length}


def kick_timbre(t, y, sr):
    """A kick as the synth plays it: a body (a nearly pure tone gliding down to its
    pitch) and a click (the noise above 600 Hz, short). The measured timbre is
    rewritten accordingly: pitch = the end of the glide, partials of the body
    measured at that pitch, the click's level re the body and its own decay."""
    g = kick_glide(y, sr)
    on = int(np.argmax(np.abs(y) > 0.3 * np.abs(y).max()))
    body = y[on + int(max(0.04, 4 * g["time"] if g else 0.06) * sr):]     # after the glide
    f_end = g["to"] if g else ((t.get("pitch") or {}).get("f0") or 55.0)
    amps = [1.0]
    if len(body) > int(0.05 * sr):
        X = np.abs(np.fft.rfft(body * np.hanning(len(body))))
        hz = sr / float(len(body))
        pk = lambda f: float(X[max(1, int(f / hz) - 2):int(f / hz) + 3].max()) if f / hz + 3 < len(X) else 0.0   # noqa: E731
        p1 = pk(f_end) or 1.0
        amps = [1.0] + [min(1.0, pk(h * f_end) / p1) for h in (2, 3, 4)]
        amps = [a if a > 0.03 else 0.0 for a in amps]
    m = 69 + 12 * math.log2(f_end / 440.0)
    t = dict(t)
    t["pitch"] = {"f0": f_end, "midi": m, "note": note_name(m), "cents": 100 * (m - round(m)), "confidence": 1.0, "inharmonicity": 0.0}
    t["harmonics"] = {"n": list(range(1, len(amps) + 1)), "freq": [h * f_end for h in range(1, len(amps) + 1)],
                      "amp": [a / max(amps) for a in amps], "db": [20 * math.log10(max(a / max(amps), 1e-6)) for a in amps]}
    if g:
        t["sweep"] = g
    # the click: power above 600 Hz in the first 30 ms re the body's power (below 300 Hz) overall
    F = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / sr)
    low = np.fft.irfft(F * (f < 300), n=len(y))
    high = np.fft.irfft(F * (f > 600), n=len(y))
    w = slice(on, on + int(0.03 * sr))
    lvl = 10 * math.log10(max(float(np.mean(high[w] ** 2)), 1e-20) / max(float(np.mean(low[on:] ** 2)), 1e-20))
    env = np.sqrt(np.convolve(high[on:] ** 2, np.ones(int(0.003 * sr)) / int(0.003 * sr), mode="same"))
    below = np.nonzero(env < env.max() * 1e-2)[0]
    click = float(below[below > int(0.002 * sr)][0] / sr) if len(below[below > int(0.002 * sr)]) else 0.05   # 40 dB down
    t["noise"] = dict(t["noise"], level=float(np.clip(lvl, -40, 6)), decay=float(np.clip(click * 1.5, 0.005, 0.3)))
    # its attack, on a 2 ms envelope (the general envelope's window -- a period of the glide's
    # end -- is far longer than a kick's attack): the 10 %-90 % rise, extrapolated (timbre.py)
    w2 = max(1, int(0.002 * sr))
    e2 = np.sqrt(np.convolve(np.asarray(y, dtype=np.float64) ** 2, np.ones(w2) / w2, mode="same"))
    ip = int(np.argmax(e2))
    i10 = int(np.argmax(e2[:ip + 1] >= 0.1 * e2[ip]))
    i90 = int(np.argmax(e2[:ip + 1] >= 0.9 * e2[ip]))
    A = max(0.0005, (i90 - i10) / 0.8 / sr)
    adsr = dict(t["adsr"])
    shift = adsr["attack"] - A                                   # the decay starts at the peak, where it did
    adsr.update(attack=A, onset=adsr["onset"] + max(0.0, shift), gate=max(A, adsr["gate"] - max(0.0, shift)))
    t["adsr"] = adsr
    a = np.array(t["harmonics"]["amp"])
    hs = np.arange(1, len(a) + 1)
    cen = float(np.sum(hs * f_end * a) / np.sum(a))
    t["features"] = dict(t.get("features") or {}, centroid=cen, brightness=cen / f_end, oddEven=None, hnr=None,
                         partials=int((a > 0).sum()))
    return t


def kick_glide(x, sr, span=0.15):
    """The pitch glide of a kick, f(t) = f1 + (f0 - f1) exp(-t / tau), by a matched fit:
    its body (below 300 Hz) over the first `span` s is compared, least squares, with a
    decaying sine gliding that way, for a grid of (f0, f1, tau) refined twice; the
    sine's amplitude and phase are solved exactly for each. Other sounds under the
    kick only add to the residual. -> {from: f0, to: f1, time: tau} or None."""
    x = np.asarray(x, dtype=np.float64)
    F = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    y = np.fft.irfft(F / np.sqrt(1 + (f / 300.0) ** 8), n=len(x))
    on = int(np.argmax(np.abs(y) > 0.3 * np.abs(y).max()))
    on = max(0, on - int(0.002 * sr))
    seg = y[on:on + int(span * sr)]
    if len(seg) < int(0.05 * sr):
        return None
    # decimate for speed (the body is under 300 Hz)
    q = max(1, int(sr // 2000))
    seg = seg[::q]
    fs = sr / q
    t = np.arange(len(seg)) / fs
    env = np.sqrt(np.convolve(seg ** 2, np.ones(int(0.01 * fs)) / int(0.01 * fs), mode="same")) + 1e-12
    d = -1.0 / np.polyfit(t, np.log(env), 1)[0] if len(t) > 4 else 0.1      # the body's decay (s)
    d = min(max(d, 0.02), 2.0)
    w = np.exp(-t / d)
    E = float(seg @ seg)

    def fit(f0s, f1s, taus):
        best = None
        for tau in taus:
            g = np.exp(-t / tau)
            cg = np.cumsum(g) / fs
            for f1 in f1s:
                for f0 in f0s:
                    if f0 <= f1 * 1.02:
                        continue
                    th = 2 * np.pi * (f1 * t + (f0 - f1) * cg)
                    s1, c1 = w * np.sin(th), w * np.cos(th)
                    G = np.array([[s1 @ s1, s1 @ c1], [s1 @ c1, c1 @ c1]])
                    rhs = np.array([s1 @ seg, c1 @ seg])
                    try:
                        ab = np.linalg.solve(G, rhs)
                    except np.linalg.LinAlgError:
                        continue
                    r = E - float(ab @ rhs)                  # residual energy
                    if best is None or r < best[0]:
                        best = (r, f0, f1, tau)
        return best

    best = fit(np.geomspace(50, 400, 22), np.geomspace(25, 160, 22), np.geomspace(0.004, 0.2, 14))
    if best is None:
        return None
    for _ in range(2):                                       # refine around the best
        _r, f0, f1, tau = best
        best = fit(np.geomspace(f0 / 1.12, f0 * 1.12, 9), np.geomspace(f1 / 1.08, f1 * 1.08, 9),
                   np.geomspace(tau / 1.3, tau * 1.3, 7)) or best
    r, f0, f1, tau = best
    if r > 0.8 * E or not (20 < f1 < 250) or f0 <= f1 * 1.05:   # (nothing like a glide explains it)
        return None
    return {"from": float(f0), "to": float(f1), "time": float(tau)}


# ---- categories --------------------------------------------------------------------------------------

def categorise(timbre, kind="note", drum=None):
    """Bass / Keys / Lead / Pad / Pluck / Voice for notes; Kick / Snare / Hat / Percussion / FX for hits."""
    a = timbre["adsr"]
    if kind == "hit":
        if a["decay"] > 1.5 and a["sustained"]:
            return "FX"
        return drum or "Percussion"
    p = timbre.get("pitch") or {}
    f = timbre.get("features") or {}
    f0 = p.get("f0") or 0
    if f0 and f0 < 140:
        return "Bass"
    if (p.get("inharmonicity") or 0) >= 1e-4:                  # stretched partials (measured reliably): a struck string
        return "Keys"
    if a["attack"] >= 0.3:                                     # a slow swell, whatever comes next
        return "Pad"
    if not a["sustained"] or a["sustain"] < 0.12:
        return "Keys" if (p.get("inharmonicity") or 0) > 2e-5 or a["decay"] > 1.2 else "Pluck"
    if (p.get("spread") or 0) >= 12 and (f.get("hnr") or 80) < 25:     # a wavering pitch (vibrato, a singer's drift)
        return "Voice"
    if a["attack"] >= 0.08:
        return "Pad"
    return "Lead"


def _drop_stray_partials(t):
    """In a mix, another sound's partial can land on one of a note's (closer than any
    analysis can tell apart): an upper partial (h >= 4) 20 dB above both neighbours and
    louder than half the strongest is taken for that, and left out (levels renormalised)."""
    h = t.get("harmonics") or {}
    a = np.array(h.get("amp") or [], dtype=np.float64)
    if len(a) < 5:
        return t
    bad = [i for i in range(3, len(a) - 1)
           if a[i] > 0.5 * a.max() and a[i] > 10 * max(a[i - 1], a[i + 1], 1e-9)]
    if not bad:
        return t
    a[bad] = 0.0
    a = a / a.max()
    t = dict(t, harmonics=dict(h, amp=list(a), db=[None if x <= 0 else 20 * math.log10(x) for x in a]))
    t["warnings"] = list(t.get("warnings") or []) + [f"Partial(s) {', '.join(str(i + 1) for i in bad)} left out: another sound's, it seems."]
    return t


def _vector(t):
    """A timbre's fingerprint, for telling near duplicates apart."""
    amp = np.zeros(10)
    a = np.array((t.get("harmonics") or {}).get("amp") or [])[:10]
    amp[:len(a)] = a
    db = np.maximum(20 * np.log10(np.maximum(amp, 1e-6)), -50) / 10.0
    d = t["adsr"]
    f = t.get("features") or {}
    return np.concatenate([db, [math.log(max(d["attack"], 1e-3)), math.log(max(d["decay"], 1e-3)), 3 * d["sustain"],
                                math.log(max(f.get("brightness") or 1, 0.5)) * 2]])


# ---- the whole song ------------------------------------------------------------------------------------

PER_CATEGORY = {"Bass": 2, "Lead": 2, "Pad": 2, "Pluck": 2, "Keys": 2, "Voice": 1,
                "Kick": 1, "Snare": 1, "Hat": 1, "Percussion": 1, "FX": 1}


def extract_instruments(path, max_notes=40, per_category=None, log=None, mix=None):
    """The distinct instruments of a song (a WAV file), best first."""
    log = log or (lambda *a: None)
    per_category = dict(PER_CATEGORY, **(per_category or {}))
    mix = mix or Mix.load(path, log)
    sr = mix.sr
    out = []
    # -- notes
    log("  finding notes")
    notes = [n for n in find_notes(mix) if n["level"] > -30]
    notes.sort(key=note_score, reverse=True)
    # the cleanest of each register: the bass would win every ranking on its own
    regs = [[n for n in notes if n["f0"] < 130], [n for n in notes if 130 <= n["f0"] < 500], [n for n in notes if n["f0"] >= 500]]
    per = max(4, max_notes // 3)
    chosen = sorted([n for r in regs for n in r[:per]], key=note_score, reverse=True)
    log(f"  {len(notes)} notes; measuring the {len(chosen)} cleanest (per register)")
    def overlap(a, b):
        return max(0.0, min(a["end"], b["end"]) - max(a["start"], b["start"]))

    for nt in chosen:
        during = [m for m in notes if m is not nt and overlap(m, nt) > 0.3 * (nt["end"] - nt["start"])]
        # a partial of a louder note sounding with it (k f0 for k = 2..6, within 30 cents): not a note
        if any(m["energy"] > nt["energy"] and any(abs(1200 * math.log2(nt["f0"] / (k * m["f0"]))) < 30 for k in range(2, 7))
               for m in during):
            continue
        # the next note of the same register (a line played legato): the isolation stops there
        nxt = [m["start"] for m in notes if nt["start"] + 0.05 < m["start"] < nt["end"] + 0.4 and abs(m["midi"] - nt["midi"]) < 12]
        y, t0, f, B = isolate_note(mix, nt, until=min(nxt) if nxt else None,
                                   others=[m for m in during if abs(m["midi"] - nt["midi"]) > 0.5])
        if nt["f0"] >= 130 and nt["parent"]:                     # a partial of a lower note (a bass has nothing under it)
            continue
        try:
            t = extract_timbre(y, sr=sr, fmin=f / 1.25, fmax=f * 1.25, name="note")
        except (TimbreError, ValueError):
            continue
        p = t.get("pitch")
        if not p or abs(1200 * math.log2(p["f0"] / f)) > 60 or p["confidence"] < 0.6 or t["features"].get("partials", 0) < 1:
            continue
        t = _drop_stray_partials(t)
        if note_score(nt) < 0.36:                              # (quality under 30 %: it hardly stood out of the mix)
            continue
        out.append(Instrument("note", t0, t0 + len(y) / sr, t, categorise(t), note_score(nt),
                              {"f0": f, "share": nt["share"], "level": nt["level"], "B": B}))
    # -- drums
    log("  finding the drums")
    drums = find_drums(mix)
    for kind, ons in drums.items():
        got = drum_sample(mix, ons, kind)
        if got is None or got["consistency"] < 0.6:              # not one repeated sample: nothing clean to keep
            continue
        y = got["samples"]
        try:
            t = extract_timbre(y, sr=sr, fmin=30, fmax=300 if kind == "Kick" else 1000, name="hit")
        except (TimbreError, ValueError):
            continue
        if kind == "Kick":
            t = kick_timbre(t, y, sr)
        elif t.get("pitch"):
            if t["pitch"]["confidence"] >= 0.9 and (t["features"].get("hnr") or 0) > 10:
                continue                                       # tonal: a note locked to the beat, not a drum
            t["pitch"] = None                                  # (a snare's or a hat's "pitch" is noise)
            t["harmonics"] = {"n": [], "freq": [], "amp": [], "db": []}
            t["noise"] = dict(t["noise"], level=0.0)
        t0 = max(0.0, min(ons, key=lambda o: -o["strength"])["t"] - 0.02)
        out.append(Instrument("hit", t0, t0 + len(y) / sr, t, categorise(t, "hit", kind), got["consistency"] * 1.2,
                              {"kind": kind, "hits": len(ons), "averaged": got["hits"], "consistency": got["consistency"]}))
    # -- distinct ones, best first, a few per category
    out.sort(key=lambda i: -i.score)
    keep, count = [], {}
    for ins in out:
        c = ins.category
        if count.get(c, 0) >= per_category.get(c, 1):
            continue
        v = _vector(ins.timbre)
        m = (ins.timbre.get("pitch") or {}).get("midi") or 0
        if any(k.category == c and np.linalg.norm(_vector(k.timbre) - v) < (5.0 if abs(((k.timbre.get("pitch") or {}).get("midi") or 0) - m) < 2 else 3.0)
               for k in keep):
            continue
        keep.append(ins)
        count[c] = count.get(c, 0) + 1
    for ins in keep:
        p = ins.timbre.get("pitch")
        ins.name = f"{ins.category} {p['note']}" if p and ins.kind == "note" else ins.category
    return keep
