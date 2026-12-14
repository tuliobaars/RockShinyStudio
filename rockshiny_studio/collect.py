"""
collect.py -- instruments collected from a song's stems (Demucs): presets made of the song's own
notes and drum hits, taken as they were recorded -- not rebuilt from partials -- so a preset
sounds like the instrument in the song.

  notes = mono_notes(bass_stem, sr)                   # a monophonic stem (bass, voice): its notes
  p, t = stem_preset(song, lane, stem, sr, notes)     # its cleanest notes over its range -> a sampler preset
  kit, hits = stem_kit(song, drums_stem, sr)          # the drum stem's hits, sorted into drums -> a kit

How:
 * notes of a monophonic stem: the pitch frame by frame (YIN: the cumulative mean normalised
   difference, on FFTs), voiced where the stem is loud enough and periodic, linked into notes,
   split where the pitch moves or the sound starts again (an onset);
 * a note is a good sample when it stands alone (no note of its stem overlaps it), holds its
   pitch, lasts, is loud, and its instrument dominates the song at that moment (the stem's share
   of the mix: less of the other instruments bleeds into it); the best ones, spread over the
   range, become the zones, cut from the stem from just before the onset to where the note dies
   away or the next one starts (a sustained sound gets a seamless loop);
 * drums: every onset of the drum stem, described by where its energy is (six bands) in its first
   60 ms and how long it rings; the hits are grouped (k-means) into the song's drums, each group
   named by its sound (kick: low and short; snare: mid and noisy; hats: high and short, or long:
   open; cymbals: high and long; toms: low-mid, tonal) and played by its most typical hit that
   stands on its own -- the real hit, not an average.
"""
import math

import numpy as np

from . import separate as SEP
from .sampler import find_loop, note_name, sampler_preset, slug, spread_zones, trim
from .timbre import TimbreError, extract_timbre

GM_KEYS = {"Kick": 36, "Snare": 38, "Clap": 39, "Closed Hat": 42, "Open Hat": 46, "Crash": 49, "Ride": 51, "Low Tom": 45,
           "High Tom": 48, "Percussion": 56, "Rim": 37}


def _mono(y):
    y = np.asarray(y, dtype=np.float32)
    return y.mean(axis=1) if y.ndim > 1 else y


def _resample_to(y, sr, to):
    if sr == to:
        return y
    n = int(round(len(y) * to / sr))
    X = np.fft.rfft(y)
    m = n // 2 + 1
    X = X[:m] if len(X) >= m else np.pad(X, (0, m - len(X)))
    return np.fft.irfft(X, n).astype(np.float32) * (n / len(y))


# ---- pitch, frame by frame -----------------------------------------------------------------------------

def yin_track(y, sr, fmin=35.0, fmax=1000.0, hop_s=0.01, thresh=0.15, rate=16000):
    """The pitch of a monophonic signal frame by frame (YIN): (times s, f0 Hz or 0, aperiodicity 0..1,
    level dB re the loudest frame)."""
    x = _resample_to(_mono(y), sr, rate)
    sr2 = rate
    tau_max, tau_min = int(sr2 / fmin) + 2, max(2, int(sr2 / fmax))
    W = int(1.2 * sr2 / fmin)
    hop = int(hop_s * sr2)
    L = W + tau_max
    x = np.concatenate([np.zeros(W // 2, np.float32), x, np.zeros(L, np.float32)])
    n_frames = max(0, (len(x) - L) // hop)
    N = 1 << int(math.ceil(math.log2(L + W)))
    f0 = np.zeros(n_frames)
    ap = np.ones(n_frames)
    lev = np.zeros(n_frames)
    taus = np.arange(tau_max + 1)
    for a in range(0, n_frames, 512):
        b = min(n_frames, a + 512)
        idx = (np.arange(a, b) * hop)[:, None] + np.arange(L)[None, :]
        seg = x[idx].astype(np.float64)
        head = seg[:, :W]
        c = np.fft.irfft(np.conj(np.fft.rfft(head, N, axis=1)) * np.fft.rfft(seg, N, axis=1), N, axis=1)[:, :tau_max + 1]
        sq = np.concatenate([np.zeros((b - a, 1)), np.cumsum(seg ** 2, axis=1)], axis=1)
        e0 = sq[:, W][:, None]
        et = sq[:, taus + W] - sq[:, taus]
        d = np.maximum(e0 + et - 2 * c, 0)
        cum = np.cumsum(d[:, 1:], axis=1)
        cm = np.ones_like(d)
        cm[:, 1:] = d[:, 1:] * taus[1:][None, :] / np.maximum(cum, 1e-12)
        lev[a:b] = 10 * np.log10(e0[:, 0] / W + 1e-12)
        for i in range(b - a):
            row = cm[i]
            below = np.nonzero(row[tau_min:tau_max] < thresh)[0]
            if len(below):
                t = tau_min + below[0]
                while t + 1 < tau_max and row[t + 1] < row[t]:
                    t += 1
            else:
                t = tau_min + int(np.argmin(row[tau_min:tau_max]))
            p, q, r = row[t - 1], row[t], row[min(t + 1, tau_max)]
            den = p - 2 * q + r
            sh = 0.5 * (p - r) / den if abs(den) > 1e-12 else 0.0
            tt = t + (sh if abs(sh) < 1 else 0)
            f0[a + i] = sr2 / tt
            ap[a + i] = q
    lev -= lev.max() if len(lev) else 0
    times = np.arange(n_frames) * hop / sr2
    return times, np.where(ap < 0.35, f0, 0.0), ap, lev


def onsets(y, sr, hop=256, n_fft=1024, min_gap=0.08):
    """Times (s) where a sound starts: peaks of the spectral flux standing a quarter of the loud flux
    above its local median (the small flickers of a held sound are not onsets)."""
    X = np.abs(SEP.stft(_mono(y), n_fft, hop))
    L = np.log1p(1e3 * X)
    flux = np.concatenate([[0.0], np.maximum(L[1:] - L[:-1], 0).sum(axis=1)])
    if not len(flux) or flux.max() <= 0:
        return np.array([])
    w = max(3, int(0.25 * sr / hop))
    win = np.lib.stride_tricks.sliding_window_view(np.pad(flux, w, mode="edge"), 2 * w + 1)[:len(flux)]
    thr = np.median(win, axis=1) + 0.25 * float(np.percentile(flux, 95))
    pk = [i for i in range(1, len(flux) - 1) if flux[i] > thr[i] and flux[i] >= flux[i - 1] and flux[i] > flux[i + 1]]
    out, last = [], -1e9
    for i in pk:
        t = i * hop / sr
        if t - last >= min_gap:
            out.append(t)
            last = t
    return np.array(out)


def refine_onset(x, sr, t, back=0.08, ahead=0.03):
    """Where a sound that is there at t really starts: looking from `back` s before to `ahead` after,
    the last moment (2 ms resolution) its level is under a tenth of its peak there, before the peak."""
    a, b = max(0, int((t - back) * sr)), min(len(x), int((t + ahead) * sr))
    w = max(1, int(0.002 * sr))
    seg = x[a:b] ** 2
    if len(seg) < 4 * w:
        return t
    e = np.convolve(seg, np.ones(w) / w, mode="same")
    pk = int(np.argmax(e))
    below = np.nonzero(e[:pk + 1] < 0.1 * e[pk])[0]
    return (a + (int(below[-1]) + 1 if len(below) else 0)) / sr


def mono_notes(y, sr, fmin=35.0, fmax=1000.0, min_len=0.08, floor_db=-40.0):
    """Notes of a monophonic stem: [{start, end, f0, midi, level (dB re the stem's loudest), stability
    (cents, the pitch's spread), vel}]: voiced frames linked while the pitch holds (+-60 cents of the
    note's median so far), split where it is played again (its level jumps back up)."""
    times, f0, ap, lev = yin_track(y, sr, fmin, fmax)
    hop = times[1] - times[0] if len(times) > 1 else 0.01
    voiced = (f0 > 0) & (lev > floor_db)
    m = np.where(voiced, 69 + 12 * np.log2(np.maximum(f0, 1e-6) / 440.0), np.nan)
    notes, cur = [], None
    # a note played again: the level rising 6 dB or more over its lowest of the last 60 ms
    low = np.array([lev[max(0, j - 6):j].min() if j else lev[0] for j in range(len(lev))])
    on_frames = set(np.nonzero((lev - low >= 6.0) & (lev > floor_db + 10))[0].tolist())

    def close(c):
        if c and (c["j1"] - c["j0"] + 1) * hop >= min_len:
            mm = np.array(c["m"])
            med = float(np.median(mm))
            notes.append(dict(start=times[c["j0"]], end=times[c["j1"]] + hop, midi=med, f0=440.0 * 2 ** ((med - 69) / 12),
                              stability=float(np.std(mm - med) * 100), level=float(np.max(lev[c["j0"]:c["j1"] + 1]))))
    for j in range(len(times)):
        if not voiced[j]:
            close(cur)
            cur = None
            continue
        onset = j in on_frames
        if cur is not None and (abs(m[j] - np.median(cur["m"][-8:])) > 0.6 or (onset and j - cur["j0"] > 4)):
            close(cur)
            cur = None
        if cur is None:
            cur = dict(j0=j, j1=j, m=[m[j]])
        else:
            cur["j1"] = j
            cur["m"].append(m[j])
    close(cur)
    x = _mono(y)
    for n in notes:                                   # (the pitch needs a window: the note started a little before)
        n["start"] = refine_onset(x, sr, n["start"])
    top = max([n["level"] for n in notes] or [0.0])
    for n in notes:
        n["vel"] = float(np.clip(10 ** ((n["level"] - top) / 40.0), 0.1, 1.0))
    return notes


# ---- zones from a stem ---------------------------------------------------------------------------------

def _purity(stem, mix, sr, a, b):
    """How much of the song is this stem between a and b (s): its energy over the mix's (0..1)."""
    i, j = int(a * sr), int(b * sr)
    s = float(np.mean(_mono(stem[i:j]) ** 2)) + 1e-12
    m = float(np.mean(_mono(mix[i:j]) ** 2)) + 1e-12
    return float(np.clip(s / m, 0, 1))


def take_score(nt, notes, stem, mix, sr):
    """How good a note is as a sample (higher: better): alone in its stem, steady, long enough,
    loud, its instrument dominating the song then."""
    d = nt["end"] - nt["start"]
    overlap = sum(max(0.0, min(o["end"], nt["end"]) - max(o["start"], nt["start"])) for o in notes if o is not nt)
    alone = 1.0 if overlap < 0.05 * d else 0.25
    steady = 1.0 / (1.0 + max(0.0, nt.get("stability", 10.0) - 8.0) / 20.0)
    length = min(d, 1.2) / 1.2
    loud = 1.0 + max(nt.get("level", -30.0), -30.0) / 30.0
    pure = _purity(stem, mix, sr, nt["start"], nt["end"]) if mix is not None else 1.0
    return alone * steady * (0.3 + length) * (0.2 + loud) * (0.3 + pure)


def cut_note(stem, sr, nt, notes, max_len=4.0, tail=0.35, onset_times=None):
    """A note cut from the stem as recorded: from 8 ms before its onset to the next note's onset -- or
    the next sound that starts in the stem (onset_times), whichever comes first -- or its end plus a
    tail, as it dies away; mono."""
    y = _mono(stem)
    a = max(0, int((nt["start"] - 0.008) * sr))
    nexts = [o["start"] for o in notes if o["start"] > nt["start"] + 0.02]
    if onset_times is not None and len(onset_times):
        nexts += [float(t) for t in onset_times[(onset_times > nt["start"] + 0.06) & (onset_times < nt["start"] + max_len)][:1]]
    nxt = min(nexts or [nt["end"] + tail])
    end = min(nxt - 0.004, nt["end"] + tail, nt["start"] + max_len)
    b = min(len(y), int(end * sr))
    return y[a:b].copy()


def _overlapping(nt, notes, share=0.05):
    d = nt["end"] - nt["start"]
    return [o for o in notes if o is not nt and min(o["end"], nt["end"]) - max(o["start"], nt["start"]) > share * d]


def harmonicity(y, sr, f0, fmax=4000.0, cents=35.0):
    """How much of a sound (its steady part) is the harmonics of f0: the share of its spectrum's energy
    (60 Hz - fmax) within `cents` of h f0 (stretched a little, as stiff strings are). 1: one note alone."""
    y = np.asarray(y, dtype=np.float64)
    a, b = int(0.03 * sr), min(len(y), int(0.6 * sr))
    seg = y[a:b] if b - a > int(0.05 * sr) else y
    if len(seg) < 256 or f0 <= 0:
        return 0.0
    N = 1 << int(math.ceil(math.log2(max(len(seg), 8192))))
    S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), N)) ** 2
    f = np.fft.rfftfreq(N, 1 / sr)
    band = (f > 60) & (f < fmax)
    on = np.zeros_like(f, dtype=bool)
    for h in range(1, int(fmax / f0) + 1):
        fh = h * f0 * math.sqrt(1 + 2e-4 * h * h)
        on |= np.abs(1200 * np.log2(np.maximum(f, 1e-3) / fh)) < cents
    tot = S[band].sum() + 1e-20
    return float(S[band & on].sum() / tot)


def take(stem, sr, nt, notes, stem_mix=None, onset_times=None):
    """A note's sample: cut from the stem as recorded when it sounds alone there (harmonicity(): its
    spectrum is its own harmonics); else (a chord of a piano, a guitar) its partials only, out of the
    stem's sustained part (a comb: instruments.py)."""
    raw = cut_note(stem, sr, nt, notes, onset_times=onset_times)
    if stem_mix is None or harmonicity(raw, sr, nt["f0"]) >= 0.8:
        return raw
    others = _overlapping(nt, notes)
    from .instruments import isolate_note
    nxt = [o["start"] for o in notes if nt["start"] + 0.05 < o["start"] < nt["end"] + 0.5]
    try:
        y, _t0, _f, _B = isolate_note(stem_mix, nt, pre=0.008, post=0.3, until=min(nxt) if nxt else None, others=others)
        return y
    except Exception:                                                             # noqa: BLE001
        return raw


def stem_preset(song, lane, stem, sr, notes, mix=None, max_zones=8, spacing=3.0, category=None, family="From songs", stem_mix=None,
                loops=True):
    """A lane's preset from its stem: its best notes (take_score(): those alone first), one every
    `spacing` semitones or more, cut as recorded (take()), trimmed; sustained ones looped. Returns
    (preset, timbre of the best note) or (None, None). loops=False: notes play out (a piano, a guitar:
    they die away), never held by a loop."""
    ons = onsets(stem, sr) if stem_mix is not None else None            # (a polyphonic stem: cut at the next sound)
    cand = [n for n in notes if n["end"] - n["start"] >= 0.2 and n.get("f0", 0) > 0]
    if len({round(n["midi"] / spacing) for n in cand}) < 3:                  # (few long notes: shorter ones too)
        cand = [n for n in notes if n["end"] - n["start"] >= 0.08 and n.get("f0", 0) > 0]
    if not cand:
        return None, None
    for n in cand:
        n["take"] = take_score(n, notes, stem, mix, sr)
    cand.sort(key=lambda n: -n["take"])
    for n in cand[:80]:                                   # (alone in its stem, in sound: a single note's harmonics)
        n["harm"] = harmonicity(cut_note(stem, sr, n, notes, onset_times=ons), sr, n["f0"])
        n["take"] *= 0.2 + n["harm"]
    cand = sorted(cand[:80], key=lambda n: -n["take"])
    picked = []
    for n in cand:
        if any(abs(n["midi"] - p["midi"]) < spacing for p in picked):
            continue
        if picked and n["take"] < 0.15 * picked[0]["take"]:
            break
        picked.append(n)
        if len(picked) >= max_zones:
            break
    if not picked:
        return None, None
    timbre = None
    best = take(stem, sr, picked[0], notes, stem_mix, ons)
    try:
        timbre = extract_timbre(best, sr=sr, fmin=picked[0]["f0"] / 1.25, fmax=picked[0]["f0"] * 1.25, name=lane.name)
    except (TimbreError, ValueError):
        timbre = None
    sustained = bool(loops and timbre and timbre["adsr"].get("sustained") and np.median([p["end"] - p["start"] for p in picked]) > 0.5)
    zones = []
    for n in picked:
        y = take(stem, sr, n, notes, stem_mix, ons)
        yy = trim(y, sr, floor_db=-50, pre=0.006, max_len=4.0)
        if len(yy) < int(0.08 * sr):
            continue
        z = dict(root=int(round(n["midi"])), lo=0, hi=127, tune=round(100 * (n["midi"] - round(n["midi"])), 1), gain=0.0, loop=None, sr=sr)
        if sustained and len(yy) > int(0.45 * sr):
            pts, y2 = find_loop(yy, sr, n["f0"], t_min=0.3 * len(yy) / sr, t_max=0.85 * len(yy) / sr)
            if pts:
                yy = y2[: pts[1] + int(0.05 * sr)]
                z["loop"] = [round(pts[0] / sr, 5), round(pts[1] / sr, 5)]
        z["audio"] = yy.astype(np.float32)
        zones.append(z)
    if not zones:
        return None, None
    zones = spread_zones(zones)
    cat = category or lane.category
    q = float(np.mean([p["take"] for p in picked[:3]]))
    rel = 0.25 if not sustained else 0.3
    src = dict(song=song["title"], artist=song.get("artist"), genre=song.get("genre"), file=song.get("file"),
               start=round(picked[0]["start"], 3), end=round(picked[0]["end"], 3), lane=lane.id,
               method="%d notes of the %s stem (Demucs), cut as they were recorded" % (len(zones), lane.name.lower()))
    p = sampler_preset("%s %s" % (song["title"], lane.name), cat, zones, family=family, tags=[t for t in (song.get("genre"), "from a song") if t],
                       source=src, quality=round(min(1.0, q), 3), pid=slug(song["title"] + "-" + lane.id),
                       controls=dict(release=rel, reverb=0.05), timbre=timbre,
                       description="The %s of \u201c%s\u201d: %d of its own notes, as recorded (%s to %s), taken from its stem."
                                   % (lane.name.lower(), song["title"], len(zones), note_name(min(z["root"] for z in zones)),
                                      note_name(max(z["root"] for z in zones))))
    return p, timbre


# ---- drums -----------------------------------------------------------------------------------------------------

DRUM_BANDS = {"Kick": (30, 140), "Snare": (180, 3500), "Hat": (7000, 16000)}


def _otsu(v):
    """The threshold that best splits values into two groups (Otsu)."""
    v = np.sort(np.asarray(v, dtype=float))
    if len(v) < 4 or v[-1] - v[0] < 1e-9:
        return v[0] - 1 if len(v) else 0.0
    best, thr = -1.0, v[0]
    for i in range(1, len(v)):
        a, b = v[:i], v[i:]
        w = len(a) * len(b) * (a.mean() - b.mean()) ** 2
        if w > best:
            best, thr = w, 0.5 * (v[i - 1] + v[i])
    return thr


def drum_hits(y, sr):
    """Every hit of a drum stem and what sounds in it: [{t, E: {Kick, Snare, Hat: log energy in its
    band over the hit's first 50 ms}, has: {kind: bool}, gap: s to the next hit, decay: s to fall 20 dB}].
    Onsets are found in each drum's band and merged (within 25 ms); a drum is in a hit when its band's
    energy is on the loud side of that band's two groups (Otsu) -- hits are often a kick and a hat
    together."""
    from .instruments import band_onsets
    ts = []
    for kind, (lo, hi) in DRUM_BANDS.items():
        ts += [o["t"] for o in band_onsets(y, sr, lo, hi, keep=0.85)]
    ts.sort()
    merged = []
    for t in ts:
        if not merged or t - merged[-1] > 0.025:
            merged.append(t)
    if not merged:
        return []
    N = 4096
    f = np.fft.rfftfreq(N, 1 / sr)
    hits = []
    for i, t in enumerate(merged):
        a = int(max(0.0, t - 0.002) * sr)
        seg = y[a:a + int(0.05 * sr)]
        if len(seg) < int(0.02 * sr):
            continue
        S = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), N)) ** 2
        E = {k: float(np.log10(S[(f >= lo) & (f < hi)].sum() + 1e-12)) for k, (lo, hi) in DRUM_BANDS.items()}
        pre = y[max(0, a - int(0.05 * sr)):max(0, a - int(0.002 * sr))]             # (what rang before it: a tail)
        if len(pre) >= int(0.02 * sr):
            P = np.abs(np.fft.rfft(pre * np.hanning(len(pre)), N)) ** 2 * (len(seg) / len(pre))
            rise = {k: E[k] - float(np.log10(P[(f >= lo) & (f < hi)].sum() + 1e-12)) for k, (lo, hi) in DRUM_BANDS.items()}
            clean = 10 * (np.log10(S.sum() + 1e-12) - np.log10(P.sum() + 1e-12))
        else:
            rise = {k: 9.0 for k in DRUM_BANDS}
            clean = 40.0
        gap = (merged[i + 1] - t) if i + 1 < len(merged) else 2.0
        w = max(1, int(0.005 * sr))
        env = y[a:a + int(min(gap, 2.5) * sr)] ** 2
        env = np.convolve(env, np.ones(w) / w, mode="same")[::w] if len(env) > w else env
        pk = int(np.argmax(env)) if len(env) else 0
        below = np.nonzero(env[pk:] < 0.01 * (env[pk] if len(env) else 1))[0]
        decay = (below[0] * w / sr) if len(below) else min(gap, 2.5)
        hits.append(dict(t=t, E=E, rise=rise, clean=float(clean), gap=gap, decay=decay))
    for k in DRUM_BANDS:
        e = [h["E"][k] for h in hits]
        thr = max(_otsu(e), float(np.percentile(e, 95)) - (1.2 if k != "Snare" else 0.8))   # (and near the loudest)
        for h in hits:                                                  # loud in its band, and new (not a tail)
            ok = h["E"][k] > thr and h["rise"][k] > 0.6
            if k == "Kick":                                             # (a kick: its low end no quieter than its middle)
                ok = ok and h["E"]["Kick"] > h["E"]["Snare"] - 0.3
            h.setdefault("has", {})[k] = ok
    return hits


def _band(x, sr, lo, hi):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / sr)
    g = np.ones_like(f)
    if lo > 0:
        g /= np.sqrt(1 + (lo / np.maximum(f, 1e-3)) ** 8)
    if hi < sr / 2:
        g /= np.sqrt(1 + (f / hi) ** 8)
    return np.fft.irfft(X * g, len(x))


def average_hits(y, sr, times, length, band=(0, 20000), slack=0.006):
    """A drum's sample from its hits: each cut (`length` s) and kept to the drum's band, aligned on the
    most typical one (cross-correlation, +-6 ms) and averaged over those alike (correlation >= 0.6):
    the drum adds up, what else sounded with it (bleed, other drums' tails) does not. (A drum machine
    plays one sample every time: the average is that sample.) Returns (samples, times used)."""
    n, s = int(length * sr), int(slack * sr)
    segs, ts = [], []
    for t in times:
        a = int(t * sr) - int(0.003 * sr) - s
        if a < 0 or a + n + 2 * s > len(y):
            continue
        segs.append(_band(y[a:a + n + 2 * s].astype(np.float64), sr, *band))
        ts.append(t)
    if not segs:
        return None, []
    S = np.array(segs)
    core = S[:, s:s + n]
    nrm = np.linalg.norm(core, axis=1) + 1e-12
    C = (core @ core.T) / np.outer(nrm, nrm)
    ref_i = int(np.argmax(C.sum(axis=1)))                          # the most typical hit
    ref = core[ref_i]
    R = np.conj(np.fft.rfft(ref, S.shape[1]))
    out, used = [], []
    for k in range(len(S)):
        cc = np.fft.irfft(np.fft.rfft(S[k]) * R, S.shape[1])
        lag = int(np.argmax(cc[:2 * s + 1])) - s                        # (cc[s]: the hit where it was cut)
        seg = S[k, s + lag:s + lag + n]
        if len(seg) == n and float(np.dot(seg, ref) / (np.linalg.norm(seg) * np.linalg.norm(ref) + 1e-12)) >= 0.6:
            out.append(seg / (np.linalg.norm(seg) + 1e-12) * np.linalg.norm(ref))
            used.append(ts[k])
    if not out:
        return ref.astype(np.float32), [ts[ref_i]]
    avg = np.mean(out, axis=0)
    fade = min(len(avg) // 4, int(0.01 * sr))
    if fade > 1:
        avg[-fade:] *= np.linspace(1, 0, fade)
    return avg.astype(np.float32), used


def drum_nmf(y, sr, k=8, iters=120, n_fft=2048, hop=512, seed=0):
    """The drum stem's magnitude spectrogram as a few spectra (W, bins x k) switched on and off over
    time (H, k x frames): non-negative matrix factorisation (KL divergence), seeded with a low, a mid
    and a high spectrum (kick, snare, hats) and random ones. Returns (W, H, STFT, bin freqs)."""
    X = SEP.stft(_mono(y), n_fft, hop)
    V = (np.abs(X).T + 1e-9).astype(np.float64)                              # bins x frames
    f = np.arange(V.shape[0]) * sr / n_fft
    rng = np.random.default_rng(seed)
    lf = np.log2(np.maximum(f, 20.0))
    guide = [np.exp(-0.5 * ((lf - math.log2(c)) / w) ** 2) for c, w in ((60, 0.8), (250, 1.3), (2000, 1.5), (9000, 1.0))]
    W = np.stack(guide + [rng.random(V.shape[0]) for _ in range(k - len(guide))], axis=1) + 1e-3
    W /= W.sum(axis=0, keepdims=True)
    H = rng.random((k, V.shape[1])) * V.sum(axis=0).mean() / k + 1e-9
    for _ in range(iters):
        R = V / (W @ H + 1e-12)
        H *= (W.T @ R) / (W.sum(axis=0)[:, None] + 1e-12)
        R = V / (W @ H + 1e-12)
        W *= (R @ H.T) / (H.sum(axis=1)[None, :] + 1e-12)
        s = W.sum(axis=0, keepdims=True) + 1e-12
        W /= s
        H *= s.T
    return W, H, X, f


def drum_class(w, f):
    """What drum a spectrum is: Kick (mostly under 150 Hz), Hat (mostly over 5 kHz), Snare (the middle,
    200 Hz - 5 kHz, broad), else Percussion."""
    e = w ** 2
    tot = e.sum() + 1e-12
    low, high, mid = e[f < 150].sum() / tot, e[f > 5000].sum() / tot, e[(f >= 180) & (f <= 5000)].sum() / tot
    if low > 0.45:
        return "Kick"
    if high > 0.5:
        return "Hat"
    if mid > 0.45:
        return "Snare"
    return "Percussion"


def class_hits(a, sr, hop, min_gap=0.07):
    """Onsets in an activation: where it jumps up (over 30 % of its loud level above its recent low) and is loud."""
    if not len(a) or a.max() <= 0:
        return []
    loud = float(np.percentile(a, 99))
    out, last = [], -1e9
    for i in range(2, len(a) - 1):
        lo = a[max(0, i - 4):i].min()
        if a[i] >= a[i - 1] and a[i] >= a[i + 1] and a[i] - lo > 0.35 * loud and a[i] > 0.3 * loud:
            t = i * hop / sr
            if t - last >= min_gap:
                out.append(t)
                last = t
    return out


def stem_kit(song, drums, sr, min_hits=4):
    """The song's drum kit from its drum stem: (preset or None, {drum: [onset times]}, {drum: info}, {lane: audio}).
    The stem is factorised (drum_nmf()); its spectra are named (drum_class()) and each drum's part of
    the stem taken out of it (Wiener masks: every bin shared among the drums by their share of it --
    the rest, what no named drum takes, is "percussion"); each drum's hits are where its part jumps
    up, and its sample the average of its hits (average_hits(), on its part: aligned, the bleed
    cancelled). The hi-hat's hits split into closed and open by how long they ring."""
    y = _mono(drums)
    n_fft, hop = 2048, 512
    W, H, X, f = drum_nmf(y, sr, n_fft=n_fft, hop=hop)
    classes = [drum_class(W[:, j], f) for j in range(W.shape[1])]
    power = {c: 0 for c in set(classes)}
    for j, c in enumerate(classes):
        power[c] = power[c] + np.outer(W[:, j], H[j]) ** 2
    tot = sum(power.values()) + 1e-12
    D = _as2(drums)
    parts, acts = {}, {}
    for c, P in power.items():
        if c == "Percussion":
            continue
        M = (P / tot).T.astype(np.float32)                                      # frames x bins
        parts[c] = np.stack([SEP.istft(SEP.stft(D[:, ch], n_fft, hop) * M, n_fft, hop, len(D)) for ch in range(D.shape[1])],
                            axis=1).astype(np.float32)
        acts[c] = sum(H[j] * np.sqrt((W[:, j] ** 2).sum()) for j in range(len(classes)) if classes[j] == c)
    parts["rest"] = (D - sum(parts.values())).astype(np.float32) if parts else D.astype(np.float32)
    kit, times, info = {}, {}, {}
    groups = {}
    for c in ("Kick", "Snare", "Hat"):
        if c not in acts:
            continue
        ts = [refine_onset(_mono(parts[c]), sr, t) for t in class_hits(acts[c], sr, hop)]
        if len(ts) < min_hits:
            continue
        if c != "Hat":
            groups[c] = ts
            continue
        part = _mono(parts[c])
        dec = []
        for i, t in enumerate(ts):
            nxt = ts[i + 1] if i + 1 < len(ts) else t + 2.0
            seg = part[int(t * sr):int(min(nxt, t + 2.0) * sr)] ** 2
            w = max(1, int(0.005 * sr))
            env = np.convolve(seg, np.ones(w) / w, mode="same")[::w] if len(seg) > w else seg
            pk = int(np.argmax(env)) if len(env) else 0
            below = np.nonzero(env[pk:] < 0.01 * (env[pk] if len(env) else 1))[0]
            dec.append((below[0] * w / sr) if len(below) else min(nxt - t, 2.0))
        dec = np.array(dec)
        for name, sel in (("Closed Hat", dec <= 0.2), ("Open Hat", (dec > 0.2) & (dec <= 0.9)), ("Crash", dec > 0.9)):
            if sel.sum() >= (min_hits if name == "Closed Hat" else 2):
                groups[name] = [t for t, s_ in zip(ts, sel) if s_]
        if not groups.get("Closed Hat") and not groups.get("Open Hat"):
            groups["Closed Hat"] = ts
    for name, ts in groups.items():
        c = "Hat" if name in ("Closed Hat", "Open Hat", "Crash") else name
        length = {"Kick": 0.4, "Snare": 0.35, "Closed Hat": 0.15, "Open Hat": 0.6, "Crash": 2.0}[name]
        sample, used = average_hits(_mono(parts[c]), sr, ts[:64], length)
        if sample is None or len(sample) < int(0.03 * sr):
            continue
        key = {"Kick": 36, "Snare": 38, "Closed Hat": 42, "Open Hat": 46, "Crash": 49}[name]
        kit[str(key)] = dict(name=name, audio=trim(sample, sr, floor_db=-50, pre=0.002), sr=sr, gain=0.0,
                             group="hat" if "Hat" in name else None)
        times[name] = ts
        info[name] = dict(hits=len(ts), averaged=len(used))
    if not kit:
        return None, {}, {}, parts
    for alias, of in (("35", "36"), ("40", "38"), ("44", "42")):
        if of in kit and alias not in kit:
            kit[alias] = dict(kit[of], same_as=of)
            kit[alias].pop("audio", None), kit[alias].pop("sr", None)
    names = {v["name"]: k for k, v in kit.items() if "same_as" not in v}
    q = float(np.clip(np.mean([min(1.0, i["averaged"] / 8.0) for i in info.values()]), 0.1, 1.0))
    p = sampler_preset("%s Kit" % song["title"], "Kick", [], family="From songs",
                       tags=[t for t in (song.get("genre"), "from a song", "kit") if t],
                       source=dict(song=song["title"], artist=song.get("artist"), genre=song.get("genre"), file=song.get("file"),
                                   method="the drum stem (Demucs) factorised into its drums; each drum's hits aligned and averaged"),
                       quality=round(q, 3), pid=slug(song["title"] + "-kit"), controls=dict(reverb=0.03), kit=kit,
                       description="The drums of \u201c%s\u201d, as recorded: %s." % (song["title"], ", ".join(
                           "%s (%s)" % (n, note_name(int(k))) for n, k in sorted(names.items(), key=lambda kv: int(kv[1])))))
    return p, times, info, parts


def _as2(y):
    y = np.asarray(y, dtype=np.float32)
    return y[:, None] if y.ndim == 1 else y
