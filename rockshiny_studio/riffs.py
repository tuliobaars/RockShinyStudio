"""
riffs.py -- riffs and licks: short patterns that repeat (a drum groove, a bass line, a
guitar riff, a piano comp, an arpeggio), to play as they are -- looped, in any key, at any
tempo -- or to edit, and to build songs with (the Studio's Create page).

A riff ("rockshiny-riff/1"):

  {id, name, category ("Drums", "Bass", "Guitar", "Keys", "Synth", "Strings", "Brass", "Lead"),
   style, tags, bpm, bars, beats (per bar), swing (0..1), key (its tonic: MIDI note), scale,
   preset (the instrument it is meant for: a preset id), notes: [[beat, length, midi, velocity]...],
   source {song, artist, lane, start, end} (riffs taken out of songs)}

beat and length are in beats (quarter notes) from the riff's start; drums use the General
MIDI keys (36 kick, 38 snare, 42 closed hat ...).

  t = tempo_of(x, sr)                          # {bpm, beat0, downbeat, confidence}: the song's beat
  riffs = song_riffs(analysis_payload)         # the most repeated bar (or two) of each lane
  write_riff_catalog("studio")                 # studio/riffs/catalog.js: the standard riffs + the songs'

The standard library (standard_riffs()) is written note by note below: grooves, bass lines,
guitar parts, keyboard comping, arpeggios, string and brass parts, leads -- each in a style
and meant for an instrument of the library.
"""
import json
import math
import os

import numpy as np

RIFF_FORMAT = "rockshiny-riff/1"
GM = dict(kick=36, kick2=35, rim=37, snare=38, clap=39, snare2=40, tom_lf=41, hat=42, tom_hf=43, pedal=44, tom_l=45, open=46,
          tom_lm=47, tom_hm=48, crash=49, tom_h=50, ride=51, china=52, bell=53, tamb=54, splash=55, cowbell=56, crash2=57,
          ride2=59, bongo_h=60, bongo_l=61, conga_mute=62, conga_h=63, conga_l=64, timbale_h=65, timbale_l=66, agogo_h=67,
          agogo_l=68, cabasa=69, maracas=70, whistle=71, guiro=73, claves=75, wood_h=76, wood_l=77, shaker=82, triangle=81)


# ---- the beat of a song -----------------------------------------------------------------------------

def onset_envelope(x, sr, hop=512, n_fft=2048, lo=0, hi=None):
    """Spectral flux (log magnitudes, half-wave rectified) of x, per hop: (envelope, frame rate)."""
    from . import separate as SEP
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    M = np.abs(SEP.stft(x, n_fft, hop))
    f = np.arange(M.shape[1]) * sr / n_fft
    band = (f >= lo) & (f < (hi or sr / 2))
    L = np.log1p(100 * M[:, band])
    flux = np.concatenate([[0.0], np.maximum(L[1:] - L[:-1], 0).sum(axis=1)])
    flux -= np.convolve(flux, np.ones(16) / 16, mode="same")                     # (the local mean out)
    return np.maximum(flux, 0), sr / float(hop)


def tempo_of(x, sr, bpm_range=(70, 180), prior=118.0):
    """The song's beat: {bpm, beat0 (s, a beat), downbeat (s, the first beat of a bar),
    confidence}. Autocorrelation of the onset envelope over 70-180 BPM, weighted towards
    ~118 BPM (so a half or double tempo does not win on a tie) and summed over the lag's
    multiples (a beat repeats at 2, 3, 4 beats); the phase where beats fall on onsets; the
    downbeat where the low band (kicks) is strongest among the four beats of a bar."""
    env, fr = onset_envelope(x, sr)
    low, _ = onset_envelope(x, sr, lo=0, hi=200)
    n = len(env)
    if n < fr * 4:
        return dict(bpm=120.0, beat0=0.0, downbeat=0.0, confidence=0.0)
    e = env - env.mean()
    ac = np.fft.irfft(np.abs(np.fft.rfft(e, 2 * n)) ** 2)[:n]
    ac /= ac[0] + 1e-12
    best, score_best = None, -1e9
    for bpm in np.arange(bpm_range[0], bpm_range[1] + 0.01, 0.25):
        lag = 60.0 * fr / bpm
        sc = 0.0
        for k, w in ((1, 1.0), (2, 0.5), (4, 0.35), (3, 0.2)):
            L = lag * k
            i = int(L)
            if i + 1 < n:
                sc += w * (ac[i] * (1 - (L - i)) + ac[i + 1] * (L - i))
        sc *= math.exp(-0.5 * (math.log2(bpm / prior) / 0.9) ** 2)
        if sc > score_best:
            best, score_best = bpm, sc
    bpm = float(best)
    # refine: the phase and the tempo together, on the envelope's peaks
    period = 60.0 * fr / bpm
    phases = np.arange(0, period, 0.5)
    grid_n = int((n - period) / period)
    def fit(per):
        sc = []
        for ph in np.arange(0, per, 0.5):
            idx = (ph + per * np.arange(grid_n)).astype(int)
            idx = idx[idx < n]
            sc.append(env[idx].sum() + 0.5 * env[np.clip(idx + 1, 0, n - 1)].sum())
        return float(np.max(sc)), float(np.arange(0, per, 0.5)[int(np.argmax(sc))])
    cands = [(fit(60.0 * fr / b), b) for b in np.arange(bpm - 1.0, bpm + 1.01, 0.05)]
    (sc, ph), bpm = max(cands, key=lambda c: c[0][0])
    period = 60.0 * fr / bpm
    beat0 = ph / fr
    # downbeat: which of the 4 beats carries most of the low band
    idx = (ph + period * np.arange(grid_n)).astype(int)
    idx = idx[idx < len(low)]
    strength = [low[idx[k::4]].mean() if len(idx[k::4]) else 0 for k in range(4)]
    k = int(np.argmax(strength))
    down = beat0 + k * 60.0 / bpm
    conf = float(np.clip((sorted(strength)[-1] - np.mean(strength)) / (np.mean(strength) + 1e-9), 0, 1)) if len(idx) else 0.0
    on = env[idx].mean() / (env.mean() + 1e-9) if len(idx) else 0
    return dict(bpm=round(float(bpm), 2), beat0=round(float(beat0), 4), downbeat=round(float(down % (4 * 60.0 / bpm)), 4),
                confidence=round(float(np.clip((on - 1) / 2, 0, 1)), 3), downbeat_confidence=round(float(conf), 3))


# ---- riffs out of a song ----------------------------------------------------------------------------------

def _bars(t, tempo):
    """Position of times t (s) in bars and 16ths of the song's grid: (bar, step)."""
    spb = 60.0 / tempo["bpm"]
    pos = (np.asarray(t) - tempo["downbeat"]) / spb * 4                            # 16ths from the first downbeat
    q = np.round(pos).astype(int)
    return q // 16, q % 16, pos - q


def lane_riff(lane, tempo, bars_per=(1, 2), min_notes=3, drums=False):
    """The pattern a lane repeats most: its notes on a 16th grid, bar by bar (or two bars by two);
    the bar most like all the others (the medoid, by the overlap of their notes), and the notes
    that at least half of the bars like it play -- detection misses a note here, adds one there,
    the pattern stays. Returns (notes [[beat, len, midi, vel]], bars, how many bars play it,
    first bar) or None."""
    n = lane["notes"]
    T, D, M, V = (np.asarray(n.get(k) or [], dtype=float) for k in ("t", "d", "m", "v"))
    if len(T) < min_notes * 2:
        return None
    bar, step, err = _bars(T, tempo)
    spb = 60.0 / tempo["bpm"]
    best = None
    for per in bars_per:
        groups = {}
        for i in range(len(T)):
            if bar[i] < 0 or abs(err[i]) > 0.3:
                continue
            groups.setdefault(int(bar[i] // per), []).append(i)
        keys = [b for b, idx in groups.items() if len(idx) >= min_notes]
        if len(keys) < 3:
            continue
        sets = {b: {(int((bar[i] - b * per) * 16 + step[i]), int(round(M[i]))) for i in groups[b]} for b in keys}
        def J(a, c):
            u = len(sets[a] | sets[c])
            return len(sets[a] & sets[c]) / u if u else 0.0
        sim = {b: sum(J(b, c) for c in keys if c != b) for b in keys}
        med = max(keys, key=lambda b: (sim[b], -b))
        cluster = [b for b in keys if J(med, b) >= 0.4]
        if len(cluster) < (4 if drums else 3):
            continue
        count = {}
        for b in cluster:
            for e in sets[b]:
                count[e] = count.get(e, 0) + 1
        cons = {e for e, c in count.items() if c >= 0.5 * len(cluster)}
        if len(cons) < min_notes:
            continue
        quality = np.mean([J(med, b) for b in cluster])
        score = len(cluster) * per * quality / (1.0 if per == 1 else 1.35)        # (one bar, when it does as well)
        if best is None or score > best[0]:
            best = (score, per, cons, cluster, groups)
    if best is None:
        return None
    _score, per, cons, cluster, groups = best
    lens, vels = {}, {}
    for b in cluster:
        for i in groups[b]:
            e = (int((bar[i] - b * per) * 16 + step[i]), int(round(M[i])))
            if e in cons:
                lens.setdefault(e, []).append(D[i] / spb)
                vels.setdefault(e, []).append(V[i] if len(V) else 0.8)
    notes = []
    for st, m in sorted(cons):
        ln = 0.25 if drums else max(0.25, round(float(np.median(lens[(st, m)])) * 4) / 4.0)
        notes.append([st / 4.0, min(ln, per * 4 - st / 4.0), m, round(float(np.median(vels[(st, m)])), 2)])
    return notes, per, len(cluster), int(min(cluster) * per)


def song_riffs(pay, outdir=None):
    """The riffs of a song taken apart (an analysis payload with its tempo): one per lane of notes
    (the most repeated bar or two) and one for its drums (kick, snare and hat together).
    Written to <outdir>/riffs.json when outdir is given. Returns {song, tempo, riffs}."""
    tempo = pay.get("tempo")
    song = pay.get("song") or {}
    out = dict(format="rockshiny-riffset/1", song=song.get("id"), title=song.get("title"), tempo=tempo, riffs=[])
    if not tempo or not tempo.get("bpm"):
        return out
    spb = 60.0 / tempo["bpm"]
    base = dict(bpm=round(tempo["bpm"], 1), beats=4, swing=0.0)
    src = dict(song=song.get("title"), artist=song.get("artist"), genre=song.get("genre"))
    drum_lanes = [l for l in pay["lanes"] if l["kind"] == "hits"]
    if drum_lanes:
        merged = dict(notes=dict(t=[], d=[], m=[], v=[]))
        for l in drum_lanes:
            for k in ("t", "d", "m", "v"):
                merged["notes"][k] += l["notes"][k]
        order = np.argsort(merged["notes"]["t"])
        merged["notes"] = {k: [merged["notes"][k][i] for i in order] for k in ("t", "d", "m", "v")}
        got = lane_riff(merged, tempo, drums=True, min_notes=4)
        if got:
            notes, per, reps, b0 = got
            out["riffs"].append(dict(base, format=RIFF_FORMAT, id="%s-drums" % song.get("id"), name="%s Groove" % song.get("title"),
                                     category="Drums", style=song.get("genre") or "", tags=["from a song", "groove"], bars=per,
                                     key=None, scale=None, preset=next((l["preset"] for l in drum_lanes if l.get("preset")), None),
                                     notes=notes, source=dict(src, lane="drums", start=round(tempo["downbeat"] + b0 * 4 * spb, 3),
                                                              repeats=reps)))
    for l in pay["lanes"]:
        if l["kind"] != "notes":
            continue
        got = lane_riff(l, tempo)
        if not got:
            continue
        notes, per, reps, b0 = got
        if len(notes) < 2:
            continue
        cat = {"Bass": "Bass", "Keys": "Keys", "Chords": "Keys", "Pad": "Synth", "Lead": "Lead", "Pluck": "Guitar", "Voice": "Lead"}.get(l["category"], "Synth")
        root = min(n[2] for n in notes)
        out["riffs"].append(dict(base, format=RIFF_FORMAT, id="%s-%s" % (song.get("id"), l["id"]), name="%s %s" % (song.get("title"), l["name"]),
                                 category=cat, style=song.get("genre") or "", tags=["from a song"], bars=per, key=int(root), scale=None,
                                 preset=l.get("preset"), notes=notes,
                                 source=dict(src, lane=l["id"], start=round(tempo["downbeat"] + b0 * 4 * spb, 3), repeats=reps)))
    if outdir:
        with open(os.path.join(outdir, "riffs.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
            f.write("\n")
    return out


# ---- the catalogue the page reads -----------------------------------------------------------------------------

def write_riff_catalog(studio_dir, songs_dir=None):
    """studio/riffs/catalog.js (window.RSStudioRiffs): the standard riffs, any imported extra riffs, and those of the songs."""
    songs_dir = songs_dir or os.path.join(studio_dir, "songs")
    riffs = standard_riffs()
    seen = {r["id"] for r in riffs}
    extra_p = os.path.join(studio_dir, "riffs", "extra.json")
    if os.path.exists(extra_p):
        with open(extra_p, encoding="utf-8") as f:
            for r in json.load(f).get("riffs") or []:
                if r.get("id") and r["id"] not in seen:
                    riffs.append(r)
                    seen.add(r["id"])
    if os.path.isdir(songs_dir):
        for d in sorted(os.listdir(songs_dir)):
            p = os.path.join(songs_dir, d, "riffs.json")
            if os.path.exists(p):
                with open(p, encoding="utf-8") as f:
                    for r in json.load(f).get("riffs") or []:
                        if r.get("id") and r["id"] not in seen:
                            riffs.append(r)
                            seen.add(r["id"])
    out = os.path.join(studio_dir, "riffs")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "catalog.js"), "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio: riffs and licks (python3 -m rockshiny_studio build) */\nwindow.RSStudioRiffs = {\"format\":\"rockshiny-riffs/1\",\"riffs\":[\n")
        f.write(",\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in riffs))
        f.write("\n]};\n")
    return riffs


def standard_riffs():
    from .riff_library import LIBRARY
    return [dict(r) for r in LIBRARY()]
