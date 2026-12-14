"""
decompose.py -- a song taken apart into its components: one lane per instrument (bass,
chords, keys, lead, pad -- or with Demucs vocals, guitar, piano --, kick, snare, hi-hat,
percussion, and "other": the rest), each with its notes (or hits), its own audio -- a stem,
to solo or mute under the song -- and a sampler preset made of its own notes, so it plays
like the original. The stems add up to the song: mute the original, play every lane, and
you hear the original.

  a = decompose("studio/songs/edyn.mp3")              # an Analysis (engine "auto": Demucs if it can run)
  for lane in a.lanes: print(lane.name, lane.category, len(lane.notes))
  a.write("studio/songs/edyn", presets_dir="studio/presets")   # analysis.js, <lane>.js (its audio), the presets

How (stems.py, instruments.py and separate.py have the signal tools):
 1. notes: up to three pitches per frame of the mix's harmonic part (HPSS), linked into
    notes; partials of louder notes dropped. Drums: onsets of the kick, snare and hi-hat bands;
 2. stems: with Demucs, its six (drums, bass, vocals, guitar, piano, other; the drums shared
    into kick, snare, hat and percussion); with the numpy engine, the notes go to lanes by
    register and length (bass under E3; above it the long notes -- chords, pads -- apart from
    the short ones -- keys, leads) and each lane takes its notes' partials out of the mix;
    either way "other" keeps whatever is left, so the stems add up to the mix;
 3. each lane's preset: its cleanest notes spread over its range (a multi-sample; a
    sustained sound gets a loop), categorised from the measured timbre of its best note;
    the drums together become the song's drum kit;
 4. the stems are written as MP3 (base64 in a script each, which a page opened from disk can
    load): every lane but "other" first, then "other" as the mix less what the others decode
    to -- so the MP3s, decoded, still add up to the song (to the last one's coding noise).
"""
import base64
import json
import math
import os

import numpy as np

from . import instruments as INS
from . import stems as STEMS
from .audio_io import decode_bytes, encode_stem, load_audio, peaks_of
from .sampler import (FORMAT as PRESET_FORMAT, default_controls, find_loop, sampler_preset, slug, spread_zones, trim,
                      write_preset_files, note_name)
from .timbre import TimbreError, extract_timbre

ANALYSIS_FORMAT = "rockshiny-analysis/2"
STEMS_FORMAT = "rockshiny-stems/1"
LANE_COLORS = {"Bass": "#6c7cff", "Chords": "#2bb3a3", "Keys": "#2bb3a3", "Lead": "#f5a524", "Pad": "#c266d6", "Pluck": "#ff7a45",
               "Strings": "#c9a227", "Synth": "#46c878", "Voice": "#e0566b", "Kick": "#9bc45a", "Snare": "#8aa0c8", "Hat": "#ffd27a",
               "Percussion": "#7fd1e8", "FX": "#46c878", "Other": "#a3a8b8"}
GM_DRUM = {"Kick": 36, "Snare": 38, "Hat": 42}
# Demucs' stems as lanes: stem -> (lane id, name, category, voices for the notes)
DEMUCS_LANES = {"vocals": ("vocals", "Vocals", "Voice", 1), "bass": ("bass", "Bass", "Bass", 1), "guitar": ("guitar", "Guitar", "Pluck", 3),
                "piano": ("piano", "Piano", "Keys", 3), "other": ("other", "Other", "Other", 3)}
STEM_VBR = 8                      # MP3 quality of a lane (LAME -V: 0 best .. 9 smallest; drums one less)
# MPEG-1 Layer III (>=32 kHz) ensures LAME's encoder-delay header is trimmed to the exact sample in FFmpeg and browsers
STEM_RATE = {"Bass": 32000, "Kick": 32000, "Snare": 32000, "Hat": 32000, "Percussion": 32000}


class Lane:
    def __init__(self, lid, name, kind, category, notes, audio=None, color=None):
        self.id, self.name, self.kind, self.category, self.notes = lid, name, kind, category, notes
        self.audio = audio                     # the lane's stem: float32 (frames, channels), the song's length, or None
        self.color = color or LANE_COLORS.get(category, "#a3a8b8")
        self.preset = None                     # the lane's sampler preset (with its audio until written)
        self.timbre = None
        self.quality = None

    def __repr__(self):
        return "<Lane %s %s (%s) %d %s>" % (self.id, self.name, self.category, len(self.notes), self.kind)


class Analysis:
    def __init__(self, song, sr, duration, peaks, lanes, engine="dsp", mix=None, tempo=None):
        self.song, self.sr, self.duration, self.peaks, self.lanes = song, sr, duration, peaks, lanes
        self.tempo = tempo                     # {bpm, beat0, downbeat, confidence} (riffs.tempo_of())
        self.engine = engine
        self.mix = mix                         # the song's samples (frames, channels): "other" is written as the rest of it

    def payload(self, audio_dir=""):
        lanes = []
        key = self.song.get("stems_key") or self.song.get("id")
        for ln in self.lanes:
            cols = dict(t=[round(n["start"], 3) for n in ln.notes], d=[round(n["end"] - n["start"], 3) for n in ln.notes],
                        m=[round(n.get("midi", 0.0), 2) for n in ln.notes], v=[round(n.get("vel", 0.8), 2) for n in ln.notes])
            lanes.append(dict(id=ln.id, name=ln.name, kind=ln.kind, category=ln.category, color=ln.color, notes=cols,
                              range=[int(math.floor(min(cols["m"]))), int(math.ceil(max(cols["m"])))] if ln.kind == "notes" and cols["m"] else None,
                              audio=(audio_dir + ln.id + ".js") if ln.audio is not None and not getattr(ln, "residual", False) else None,
                              residual=bool(getattr(ln, "residual", False)) or None, stem=getattr(ln, "stem_info", None),
                              peaks=getattr(ln, "peaks", None), level=getattr(ln, "level", None),
                              preset=ln.preset["id"] if ln.preset else None, quality=ln.quality,
                              origin=getattr(ln, "origin", None), profile=getattr(ln, "profile", None),
                              timbre=_timbre_summary(ln.timbre)))
        return dict(format=ANALYSIS_FORMAT, song=self.song, duration=round(self.duration, 3), sampleRate=self.sr,
                    peaks=self.peaks, lanes=lanes, engine=self.engine, tempo=self.tempo,
                    stems=dict(format=STEMS_FORMAT, key=key, codec="mp3", residual="other"))

    def write(self, outdir, presets_dir=None, audio_prefix="", log=None, vbr=STEM_VBR):
        """<outdir>/analysis.js (+ .json) and <outdir>/<lane>.js for every lane but "other" (its
        stem: MP3 in a script); the lanes' presets under presets_dir (sampler.write_preset_files()).
        "other" is not written: it is the rest of the song -- the song less the other lanes as
        they decode --, which the page works out itself, so the lanes add up to the song exactly
        whatever the MP3s lost. Returns the payload."""
        os.makedirs(outdir, exist_ok=True)
        key = self.song.get("stems_key") or self.song.get("id")
        written = set()
        total = None
        ref = float(np.sqrt(np.mean(self.mix ** 2)) + 1e-12) if self.mix is not None else None
        for ln in self.lanes:
            ln.residual = ln.id == "other"
            if ln.audio is None or ln.residual:
                continue
            if log:
                log("    stem: %s" % ln.name)
            y = _as2d(ln.audio)
            # MPEG-1 Layer III (32 kHz) keeps files compact while preserving exact sample-accurate delay trimming
            rate = min(self.sr, STEM_RATE.get(ln.category, 32000))
            mono = y.shape[1] == 1 or _side_db(y) < -24
            data = encode_stem(y, self.sr, vbr=vbr + 1 if ln.category in ("Snare", "Hat", "Percussion") else vbr, rate=rate, mono=mono)
            dec, _ = decode_bytes(data, ".mp3", sr=self.sr)
            dec = _fit(dec, len(y), y.shape[1])
            total = dec if total is None else total + dec
            self._describe(ln, dec, ref)
            ln.stem_info = dict(channels=1 if mono else y.shape[1], rate=rate, bytes=len(data))
            write_stem_script(os.path.join(outdir, ln.id + ".js"), key, ln.id, data)
        for ln in self.lanes:
            if ln.residual and self.mix is not None:
                self._describe(ln, self.mix - (total if total is not None else 0), ref)
        for ln in self.lanes:
            if ln.preset is not None and presets_dir and ln.preset["id"] not in written:
                write_preset_files(ln.preset, presets_dir)
                written.add(ln.preset["id"])
        pay = self.payload(audio_prefix)
        write_analysis(pay, outdir)
        keep = {ln["audio"] for ln in pay["lanes"] if ln["audio"]} | {"analysis.js", "song.js"}
        for f in os.listdir(outdir):                              # lanes of an earlier analysis
            if (f.endswith(".js") or f.endswith(".mp3")) and f not in keep and not f.startswith("song."):
                os.remove(os.path.join(outdir, f))
        return pay

    @staticmethod
    def _describe(ln, y, ref):
        y = _as2d(y)
        ln.peaks = peaks_of(y.mean(axis=1), 400)
        lvl = float(np.sqrt(np.mean(y.astype(np.float64) ** 2)) + 1e-12)
        ln.level = round(20 * math.log10(lvl / (ref or lvl)), 1)


def _as2d(y):
    y = np.asarray(y, dtype=np.float32)
    return y[:, None] if y.ndim == 1 else y


def _side_db(y):
    """The level of a stereo stem's side (L - R) re its mid (dB): very low -> as good as mono."""
    if y.shape[1] < 2:
        return -120.0
    mid, side = (y[:, 0] + y[:, 1]) / 2, (y[:, 0] - y[:, 1]) / 2
    return 20 * math.log10((np.sqrt(np.mean(side.astype(np.float64) ** 2)) + 1e-12) / (np.sqrt(np.mean(mid.astype(np.float64) ** 2)) + 1e-12))


def _fit(y, n, ch):
    y = np.asarray(y, dtype=np.float32)
    if y.ndim == 1:
        y = y[:, None]
    if y.shape[1] != ch:
        y = np.repeat(y[:, :1], ch, axis=1) if y.shape[1] == 1 else y[:, :ch]
    return y[:n] if len(y) >= n else np.pad(y, ((0, n - len(y)), (0, 0)))


def write_stem_script(path, key, lane_id, data, mime="audio/mpeg"):
    """A stem as a script a page opened from disk can load: RSStudioStems.push([key, lane, dataUrl])."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio stem: %s / %s (%s) */\n(window.RSStudioStems = window.RSStudioStems || []).push([%s,%s,\"data:%s;base64,%s\"]);\n"
                % (key, lane_id, STEMS_FORMAT, json.dumps(key), json.dumps(lane_id), mime, base64.b64encode(data).decode("ascii")))


def read_stem_script(path):
    """(key, lane id, MP3 bytes) of a stem script."""
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    i = txt.index(".push([") + 7
    key, lane, url = json.loads("[" + txt[i:txt.rindex("]")] + "]")
    return key, lane, base64.b64decode(url.split(",", 1)[1])


def write_analysis(pay, outdir):
    txt = json.dumps(pay, separators=(",", ":"), ensure_ascii=False)
    with open(os.path.join(outdir, "analysis.json"), "w", encoding="utf-8") as f:
        f.write(txt + "\n")
    with open(os.path.join(outdir, "analysis.js"), "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio: a song taken apart (%s) */\n(window.RSStudioAnalyses = window.RSStudioAnalyses || []).push(%s);\n"
                % (ANALYSIS_FORMAT, txt.replace("</", "<\\/")))


def _timbre_summary(t):
    if not t:
        return None
    p = t.get("pitch") or {}
    a = t.get("adsr") or {}
    f = t.get("features") or {}
    h = t.get("harmonics") or {}
    return dict(note=p.get("note"), f0=p.get("f0"), attack=a.get("attack"), decay=a.get("decay"), sustain=a.get("sustain"),
                release=a.get("release"), sustained=a.get("sustained"), brightness=f.get("brightness"),
                harmonics=[round(x, 4) if x is not None else None for x in (h.get("amp") or [])[:16]])


# ---- notes into lanes -----------------------------------------------------------------------------------------

def _concurrent(notes, nt, share=0.3):
    d = nt["end"] - nt["start"]
    return [m for m in notes if m is not nt and min(m["end"], nt["end"]) - max(m["start"], nt["start"]) > share * d]


def clean_notes(notes):
    """Notes that are not a partial of a louder note sounding with them (k f0, k = 2..6, +-30 cents)."""
    out = []
    for nt in notes:
        during = _concurrent(notes, nt)
        if any(m["energy"] > nt["energy"] and any(abs(1200 * math.log2(nt["f0"] / (k * m["f0"]))) < 30 for k in range(2, 7))
               for m in during):
            continue
        out.append(nt)
    return out


LANE_PLAN = [("bass", "Bass"), ("mid-long", "Chords"), ("mid-short", "Keys"), ("high-long", "Pad"), ("high-short", "Lead")]


def group_notes(notes, long_s=0.9):
    """Notes into lanes by register (bass under E3 -- MIDI 52; high from C5 -- 72) and, above the
    bass, by length (long notes: chords and pads; short ones: keys, plucks, leads)."""
    g = {k: [] for k, _ in LANE_PLAN}
    for nt in notes:
        d = nt["end"] - nt["start"]
        if nt["midi"] < 52:
            g["bass"].append(nt)
        elif nt["midi"] < 72:
            g["mid-long" if d >= long_s else "mid-short"].append(nt)
        else:
            g["high-long" if d >= long_s else "high-short"].append(nt)
    return g


def _place(buf, y, at, sr, fade=0.01):
    a = int(round(at * sr))
    if a >= len(buf) or len(y) == 0:
        return
    y = np.asarray(y, dtype=np.float32).copy()
    nf = min(len(y) // 2, int(fade * sr))
    if nf > 1:
        r = np.linspace(0, 1, nf, dtype=np.float32)
        y[:nf] *= r
        y[-nf:] *= r[::-1]
    b = min(len(buf), a + len(y))
    if a < 0:
        y, a = y[-a:], 0
    buf[a:b] += y[:b - a]


def isolate_lane(mix, lane_notes, all_notes, log=None, best=40):
    """The best notes of a lane (those playing alone first, then the cleanest) isolated out of
    the mix, each on its own: [(note, y, t0, f, B)] -- the candidates of the lane's preset."""
    got = []
    starts = sorted(n["start"] for n in lane_notes)
    for nt in lane_notes:
        nt["alone"] = nt["share"] >= 0.85 and not _concurrent(all_notes, nt, 0.05)
    for nt in sorted(lane_notes, key=lambda n: (not n["alone"], -INS.note_score(n)))[:best]:
        nxt = [s for s in starts if nt["start"] + 0.05 < s < nt["end"] + 0.5]
        others = [m for m in _concurrent(all_notes, nt, 0.1) if abs(m["midi"] - nt["midi"]) > 0.5]
        try:
            y, t0, f, B = INS.isolate_note(mix, nt, pre=0.03, post=0.25, until=min(nxt) if nxt else None, others=others)
        except Exception:                                          # noqa: BLE001 -- a note at the very edge
            continue
        nt["B"] = B
        got.append((nt, y, t0, f, B))
    return got


# ---- presets of lanes -------------------------------------------------------------------------------------------

def lane_preset(song, lane, isolated, sr, max_zones=5, spacing=5.0, mix=None):
    """A lane's sampler preset: its cleanest notes, spread over its range (one every `spacing`
    semitones or more), each trimmed into a zone; sustained lanes get loops. A note that
    plays alone (nothing else pitched with it) is taken as recorded -- the harmonic part of
    the mix, with its attack and body -- rather than as its partials only. Returns (preset,
    timbre of the best note) or (None, None)."""
    cand = sorted(isolated, key=lambda g: (not g[0].get("alone"), -INS.note_score(g[0])))
    picked = []
    for nt, y, t0, f, B in cand:
        if nt.get("parent") and nt["f0"] >= 130:
            continue                                              # a partial of a lower note
        if nt["end"] - nt["start"] < 0.12:
            continue
        if any(abs(nt["midi"] - p[0]["midi"]) < spacing for p in picked):
            continue
        picked.append((nt, y, t0, f, B))
        if len(picked) >= max_zones:
            break
    if not picked:
        return None, None
    best = picked[0]
    timbre = None
    try:
        timbre = extract_timbre(best[1], sr=sr, fmin=best[3] / 1.25, fmax=best[3] * 1.25, name=lane.name)
        timbre = INS._drop_stray_partials(timbre)
    except (TimbreError, ValueError):
        timbre = None
    durs = [nt["end"] - nt["start"] for nt, *_ in picked]
    sustained = bool(timbre and timbre["adsr"].get("sustained") and np.median(durs) > 0.6)
    zones = []
    for nt, y, t0, f, B in picked:
        if nt.get("alone") and mix is not None:                  # as recorded (no drum hits: the harmonic part)
            a = int(round(t0 * sr))
            y = mix.harmonic[a:a + len(y)].astype(np.float32)
        m = 69 + 12 * math.log2(f / 440.0)
        # the note from its start (t0 is `pre` before the onset) to the end of its isolation
        z = dict(root=int(round(m)), lo=0, hi=127, tune=round(100 * (m - round(m)), 1), gain=0.0, loop=None, sr=sr)
        yy = trim(y, sr, floor_db=-50, pre=0.01, max_len=6.0)
        if len(yy) < int(0.05 * sr):
            continue
        if sustained and len(yy) > int(0.5 * sr):
            pts, y2 = find_loop(yy, sr, f, t_min=0.35 * len(yy) / sr, t_max=0.85 * len(yy) / sr)
            if pts:
                yy = y2[: pts[1] + int(0.05 * sr)]
                z["loop"] = [round(pts[0] / sr, 5), round(pts[1] / sr, 5)]
        z["audio"] = yy.astype(np.float32)
        zones.append(z)
    if not zones:
        return None, None
    zones = spread_zones(zones)
    if timbre:
        cat = INS.categorise(timbre)
        if lane.category in ("Chords", "Keys") and cat in ("Lead", "Voice"):
            cat = "Keys" if not sustained else "Pad"
    else:
        cat = {"Chords": "Keys", "Keys": "Keys"}.get(lane.category, lane.category)
    q = float(np.mean([INS.note_score(p[0]) for p in picked[:3]]))
    rel = 0.25 if not sustained else 0.2
    if timbre and timbre["adsr"].get("release_measured"):
        rel = float(np.clip(timbre["adsr"]["release"], 0.05, 3.0))
    name = "%s %s" % (song["title"], lane.name)
    src = dict(song=song["title"], artist=song.get("artist"), genre=song.get("genre"), file=song.get("file"),
               start=round(picked[0][2], 3), end=round(picked[0][2] + len(picked[0][1]) / sr, 3),
               method="%d notes of the %s lane, isolated from the mix" % (len(zones), lane.name.lower()), lane=lane.id)
    p = sampler_preset(name, cat if cat not in ("Chords",) else "Keys", zones, family="From songs", tags=[t for t in (song.get("genre"), "from a song") if t],
                       source=src, quality=round(min(1.0, q / 1.2), 3), pid=slug(song["title"] + "-" + lane.id),
                       controls=dict(release=rel, reverb=0.1), timbre=timbre,
                       description="The %s of \u201c%s\u201d: %d of its own notes, taken out of the recording (%s to %s)."
                                   % (lane.name.lower(), song["title"], len(zones), note_name(min(z["root"] for z in zones)),
                                      note_name(max(z["root"] for z in zones))))
    return p, timbre


def kit_preset(song, drums):
    """The song's drum kit: its kick, snare and hi-hat as one-shots on the General MIDI keys."""
    kit = {}
    for kind, (samples, sr, info) in drums.items():
        key = GM_DRUM[kind]
        kit[str(key)] = dict(name=kind if kind != "Hat" else "Hi-hat", audio=trim(samples, sr, floor_db=-55, pre=0.002), sr=sr, gain=0.0,
                             group="hat" if kind == "Hat" else None)
        if kind == "Kick":
            kit["35"] = dict(kit[str(key)], same_as=str(key))
            kit["35"].pop("audio", None), kit["35"].pop("sr", None)
        if kind == "Hat":
            kit["44"] = dict(kit[str(key)], same_as=str(key))
            kit["44"].pop("audio", None), kit["44"].pop("sr", None)
    if not kit:
        return None
    q = float(np.mean([info["consistency"] for _s, _r, info in drums.values()]))
    name = "%s Kit" % song["title"]
    return sampler_preset(name, "Kick", [], family="From songs", tags=[t for t in (song.get("genre"), "from a song", "kit") if t],
                          source=dict(song=song["title"], artist=song.get("artist"), genre=song.get("genre"), file=song.get("file"),
                                      method="the song's drum hits, each drum's hits averaged: %s"
                                             % ", ".join("%s %d" % (k, i["hits"]) for k, (_s, _r, i) in drums.items())),
                          quality=round(min(1.0, q), 3), pid=slug(song["title"] + "-kit"), controls=dict(reverb=0.05), kit=kit,
                          description="The drums of \u201c%s\u201d (%s), played on the General MIDI keys: C2 kick, D2 snare, F#2 hi-hat."
                                      % (song["title"], ", ".join(k.lower() for k in drums)))


# ---- the whole song --------------------------------------------------------------------------------------------------

def _notes_of(mix, voices=3, floor=-36):
    notes = [n for n in INS.find_notes(mix, voices=voices) if n["level"] > floor]
    notes = clean_notes(notes)
    top = max([n["energy"] for n in notes] or [1.0])
    for n in notes:
        n["vel"] = float(np.clip(math.sqrt(n["energy"] / top) ** 0.5, 0.1, 1.0))
    return notes


def _drums_of(mix, log):
    """The drums that repeat and sound the same every time: ({kind: onsets}, {kind: (sample, sr, info)})."""
    onsets, found = {}, {}
    for kind, ons in INS.find_drums(mix).items():
        if len(ons) < 6:
            continue
        got = INS.drum_sample(mix, ons, kind)
        if got is None or got["consistency"] < 0.5:
            continue
        onsets[kind] = sorted(ons, key=lambda o: o["t"])
        found[kind] = (got["samples"], mix.sr, dict(consistency=got["consistency"], hits=got["hits"]))
    return onsets, found


def _note_lane_preset(song, ln, mix, all_notes):
    iso = isolate_lane(mix, ln.notes, all_notes)
    ln.preset, ln.timbre = lane_preset(song, ln, iso, mix.sr, mix=mix)
    if ln.preset:
        if ln.category not in ("Voice", "Other") or ln.preset["category"] == "Voice":
            ln.category = ln.preset["category"]
        ln.quality = ln.preset["quality"]
        ln.color = LANE_COLORS.get(ln.category, ln.color)


def _other_spectral_profile(y, sr, extracted=None):
    """Describe what remains in the residual "other" lane: frequency bands, tonal vs texture ratio,
    stereo width, and a plain-language summary."""
    y2 = _as2d(y)
    mono = y2.mean(axis=1)
    if len(mono) < 256 or float(np.max(np.abs(mono))) < 1e-6:
        return dict(lowPct=0, midPct=0, highPct=0, tonalPct=0, stereoWidth=0,
                    extracted=list(extracted or []), summary="Near-silent residual (almost everything is in the instrument lanes).")
    step = max(1, len(mono) // 240000)
    seg = mono[::step]
    n_fft = min(4096, 1 << (len(seg) - 1).bit_length())
    S = np.abs(STEMS.SEP.stft(seg, n_fft, max(256, n_fft // 4)))
    P = S ** 2
    f = np.arange(S.shape[1]) * (sr / step) / n_fft
    tot = float(P.sum()) + 1e-12
    low = float(P[:, f < 250].sum()) / tot
    mid = float(P[:, (f >= 250) & (f < 2500)].sum()) / tot
    high = float(P[:, f >= 2500].sum()) / tot
    H, _P = STEMS.SEP.hpss_masks(S)
    tonal = float((P * H).sum()) / tot
    width = 0.0
    if y2.shape[1] >= 2:
        mid_s = (y2[:, 0] + y2[:, 1]) * 0.5
        side_s = (y2[:, 0] - y2[:, 1]) * 0.5
        width = min(1.0, float(np.sqrt(np.mean(side_s ** 2)) / (np.sqrt(np.mean(mid_s ** 2)) + 1e-12)))
    if tonal < 0.35:
        summary = "Mostly unpitched texture, ambience, reverb tails, or FX."
    elif high > 0.45:
        summary = "Bright high-frequency shimmer, air, and upper harmonics."
    elif low > 0.45:
        summary = "Warm low-mid body, sub ambience, and background sustain."
    elif width > 0.45:
        summary = "Wide stereo ambience, pad wash, and reverb tails."
    else:
        summary = "Mid-range background harmony, texture, and subtle accompaniment."
    return dict(lowPct=round(100 * low), midPct=round(100 * mid), highPct=round(100 * high),
                tonalPct=round(100 * tonal), stereoWidth=round(100 * width),
                extracted=list(extracted or []), summary=summary)


def _name_other_sublane(key, notes, timbre, used_names):
    """Give an extracted sub-lane of Demucs' "other" stem a clear musical name & category."""
    med_midi = float(np.median([n["midi"] for n in notes])) if notes else 60.0
    med_dur = float(np.median([n["end"] - n["start"] for n in notes])) if notes else 0.4
    atk = (timbre or {}).get("adsr", {}).get("attack") if timbre else None
    sust = (timbre or {}).get("adsr", {}).get("sustained") if timbre else (med_dur >= 0.65)
    bright = (timbre or {}).get("features", {}).get("brightness") if timbre else None

    if key == "other-pad":
        if atk is not None and atk >= 0.07 and med_midi >= 55:
            cand = [("Strings", "Strings"), ("Pad", "Pad"), ("Synth Pad", "Pad")]
        else:
            cand = [("Pad", "Pad"), ("Strings", "Strings"), ("Chords", "Chords")]
    elif key == "other-lead":
        if sust and bright is not None and bright < 2.2:
            cand = [("Synth Lead", "Lead"), ("Strings Lead", "Strings"), ("Lead", "Lead")]
        elif not sust and med_dur < 0.35:
            cand = [("Synth Pluck", "Pluck"), ("Synth Lead", "Lead"), ("Lead", "Lead")]
        else:
            cand = [("Synth Lead", "Lead"), ("Lead", "Lead"), ("Synth", "Synth")]
    elif key == "other-keys":
        if not sust:
            cand = [("Synth Pluck", "Pluck"), ("Synth Keys", "Keys"), ("Keys", "Keys")]
        else:
            cand = [("Synth Keys", "Keys"), ("Organ / Keys", "Keys"), ("Synth", "Synth")]
    else:
        if sust and med_dur >= 0.7:
            cand = [("Strings / Pad", "Pad"), ("Synth Pad", "Pad"), ("Synth", "Synth")]
        elif med_midi >= 64:
            cand = [("Synth Lead", "Lead"), ("Lead", "Lead"), ("Synth", "Synth")]
        else:
            cand = [("Synth", "Synth"), ("Synth Keys", "Keys"), ("Keys", "Keys")]

    for nm, cat in cand:
        if nm not in used_names:
            used_names.add(nm)
            return nm, cat
    base_nm, base_cat = cand[0]
    used_names.add(base_nm)
    return base_nm, base_cat


def _split_other_lanes(song, y_other, sr, full_mix, min_notes=6, log=None, used_names=None):
    """Sub-separate Demucs' "other" stem into distinct pitched instruments (Strings/Pad, Synth Lead,
    Synth Keys/Pluck) with playable presets, while keeping the unclaimed residual as "other" so
    everything still adds up to the recording exactly."""
    from . import collect as COL
    log = log or (lambda *a: None)
    used_names = set(used_names or ())
    y_other = _as2d(y_other)
    ref = float(np.sqrt(np.mean(full_mix ** 2)) + 1e-12)
    other_lvl = 20 * math.log10(float(np.sqrt(np.mean(y_other ** 2))) / ref + 1e-12)
    if other_lvl < -38:
        res = Lane("other", "Other", "audio", "Other", [])
        res.audio = y_other.astype(np.float32)
        res.profile = _other_spectral_profile(res.audio, sr, extracted=[])
        return [res]

    log("  analysing other stem for synths, strings & pads")
    other_mix = INS.Mix(y_other.mean(axis=1), sr)
    notes = _notes_of(other_mix, voices=3, floor=-34)

    groups = {"other-pad": [], "other-lead": [], "other-keys": []}
    for nt in notes:
        d = nt["end"] - nt["start"]
        if d >= 0.70 and nt["midi"] >= 48:
            groups["other-pad"].append(nt)
        elif nt["midi"] >= 60:
            groups["other-lead"].append(nt)
        else:
            groups["other-keys"].append(nt)
    active = {k: v for k, v in groups.items() if len(v) >= min_notes and sum(n["end"] - n["start"] for n in v) >= 1.5}
    if not active and len(notes) >= min_notes and sum(n["end"] - n["start"] for n in notes) >= 1.5:
        active = {"other-synth": notes}

    if not active:
        res = Lane("other", "Other", "audio", "Other", [])
        res.audio = y_other.astype(np.float32)
        res.profile = _other_spectral_profile(res.audio, sr, extracted=[])
        return [res]

    log("  sub-separating other into %d instrument lane(s)" % len(active))
    parts = STEMS.split_other(y_other, sr, active)
    residual = parts.pop("other").astype(np.float32)
    sub_lanes = []
    extracted_names = []

    for key, grp in active.items():
        sub_y = parts[key]
        sub_lvl = 20 * math.log10(float(np.sqrt(np.mean(sub_y ** 2))) / ref + 1e-12)
        if sub_lvl < -36:
            residual = (residual + sub_y).astype(np.float32)
            continue
        sorted_notes = sorted(grp, key=lambda n: n["start"])
        provisional_cat = {"other-pad": "Pad", "other-lead": "Lead", "other-keys": "Keys"}.get(key, "Synth")
        ln = Lane(key, provisional_cat, "notes", provisional_cat, sorted_notes)
        ln.audio = sub_y
        ln.origin = "other"
        sub_mix = INS.Mix(sub_y.mean(axis=1), sr)
        log("  the %s preset (from other)" % key)
        ln.preset, ln.timbre = COL.stem_preset(song, ln, sub_y, sr, sorted_notes, mix=full_mix,
                                               category=provisional_cat, stem_mix=sub_mix,
                                               loops=(key in ("other-pad", "other-synth")))
        nm, cat = _name_other_sublane(key, sorted_notes, ln.timbre, used_names)
        ln.name, ln.category = nm, cat
        ln.color = LANE_COLORS.get(cat, LANE_COLORS["Synth"])
        if ln.preset:
            ln.preset["name"] = "%s %s" % (song["title"], nm)
            ln.preset["category"] = cat if cat not in ("Strings", "Synth") else ("Pad" if cat == "Strings" else "Lead")
            ln.preset["source"]["method"] = "%d notes sub-separated from the other stem (%s)" % (len(ln.preset["sampler"]["zones"]), nm.lower())
            ln.quality = ln.preset["quality"]
        sub_lanes.append(ln)
        extracted_names.append(nm)

    res = Lane("other", "Other", "audio", "Other", [])
    res.audio = residual
    res.profile = _other_spectral_profile(residual, sr, extracted=extracted_names)
    sub_lanes.append(res)
    return sub_lanes


def decompose(path, song=None, log=None, min_notes=6, lane_audio=True, engine="auto", demucs_repo=None, demucs_model=None,
              demucs_quality=None):
    """Take a song (any audio file) apart: an Analysis with its lanes (their stems, notes, presets).
    engine: "demucs", "dsp" (numpy only) or "auto" (Demucs when PyTorch and its model are there);
    demucs_quality: "best" (htdemucs_ft + htdemucs_6s) or "fast" (htdemucs_6s), else stems.demucs_quality()."""
    log = log or (lambda *a: None)
    song = dict(song or {})
    song.setdefault("title", os.path.splitext(os.path.basename(path))[0].replace("-", " ").replace("_", " ").title())
    song.setdefault("id", slug(song["title"]))
    song.setdefault("file", os.path.basename(path))
    log("  decoding %s" % os.path.basename(path))
    x, sr = load_audio(path)                                       # (frames, channels)
    if x.shape[1] > 2:
        x = x[:, :2]
    mono = x.mean(axis=1)
    duration = len(x) / float(sr)
    if engine == "auto" and os.environ.get("ROCKSHINY_STUDIO_ENGINE") in ("dsp", "demucs"):
        engine = os.environ["ROCKSHINY_STUDIO_ENGINE"]                # (forced: tests, a machine without the time)
    if engine == "auto":
        ok, why = STEMS.demucs_available(demucs_repo)
        engine = "demucs" if ok else "dsp"
        if not ok:
            log("  (Demucs: %s -- the numpy engine)" % why)
    lanes = []
    engine_info = engine
    if engine == "demucs":
        try:
            stems, quality = STEMS.cached_demucs(path, x, sr, log=log, repo=demucs_repo, quality=demucs_quality)
            engine_info = "demucs-" + quality
        except Exception as e:                                     # noqa: BLE001
            if os.environ.get("ROCKSHINY_DEMUCS_STRICT"):
                raise
            log("  (Demucs could not run: %s -- the numpy engine)" % e)
            engine = "dsp"
    if engine == "demucs":
        from . import collect as COL
        kit_found = {}
        ref = float(np.sqrt(np.mean(x ** 2)) + 1e-12)
        used_names = set()
        for stem in ("vocals", "bass", "guitar", "piano"):
            if stem not in stems:
                continue
            y = stems[stem]
            lid, name, cat, voices = DEMUCS_LANES.get(stem, (stem, stem.title(), "Other", 3))
            lvl = 20 * math.log10(float(np.sqrt(np.mean(y ** 2))) / ref + 1e-12)
            if lvl < -32:                                          # (nearly silent: left in "other")
                stems["other"] = stems["other"] + y
                continue
            log("  finding notes: %s" % name.lower())
            stem_mix = None
            if stem in ("bass", "vocals"):                         # monophonic: the pitch frame by frame
                notes = COL.mono_notes(y, sr, fmin=30.0 if stem == "bass" else 70.0, fmax=500.0 if stem == "bass" else 1100.0)
            else:
                stem_mix = INS.Mix(y.mean(axis=1), sr)
                notes = _notes_of(stem_mix, voices=voices)
            has = len(notes) >= min_notes
            ln = Lane(lid, name, "notes" if has else "audio", cat, sorted(notes, key=lambda n: n["start"]) if has else [])
            ln.audio = y
            if has:
                log("  the %s's preset: its own notes" % name.lower())
                ln.preset, ln.timbre = COL.stem_preset(song, ln, y, sr, ln.notes, mix=x, category=_stem_category(stem, ln), stem_mix=stem_mix,
                                                       loops=stem not in ("piano", "guitar"))
                if ln.preset:
                    ln.quality = ln.preset["quality"]
            used_names.add(name)
            lanes.append(ln)
        if "other" in stems:
            lanes.extend(_split_other_lanes(song, stems["other"], sr, x, min_notes=min_notes, log=log, used_names=used_names))
        if "drums" in stems:
            log("  the drums: the stem factorised into its drums")
            kit, groups, info, parts = COL.stem_kit(song, stems["drums"], sr)
            keys = {v["name"]: int(k) for k, v in ((kit or {}).get("sampler", {}).get("kit") or {}).items() if "same_as" not in v}
            for part, lid, lname, cat, names in (("Kick", "kick", "Kick", "Kick", ("Kick",)), ("Snare", "snare", "Snare", "Snare", ("Snare",)),
                                                 ("Hat", "hat", "Hi-hat", "Hat", ("Closed Hat", "Open Hat", "Crash"))):
                if part not in parts:
                    continue
                hits = [dict(start=t, end=t + 0.1, midi=keys.get(g, GM_DRUM.get(cat, 42)), vel=0.8) for g in names for t in groups.get(g, [])]
                if not hits:
                    parts["rest"] = parts["rest"] + parts[part]                 # (no hits found: its sound stays in percussion)
                    continue
                ln = Lane(lid, lname, "hits", cat, sorted(hits, key=lambda h: h["start"]))
                ln.audio = parts[part]
                ln.preset = kit
                ln.quality = kit["quality"] if kit else None
                lanes.append(ln)
            if float(np.sqrt(np.mean(parts["rest"] ** 2))) > 1e-3 * ref:          # (the rest of the drums, if any)
                ln = Lane("percussion", "Percussion", "audio", "Percussion", [])
                ln.audio = parts["rest"]
                lanes.append(ln)
            else:
                for ln in lanes:
                    if ln.id == "other":
                        ln.audio = (ln.audio + parts["rest"]).astype(np.float32)
        lanes.sort(key=lambda l: l.id == "other")                  # ("other" last)
        kit_found = {}                                             # (the kit is made: stem_kit())
    else:
        mix = INS.Mix(mono, sr, log)
        log("  finding notes")
        notes = _notes_of(mix)
        names = dict(LANE_PLAN)
        for key, group in group_notes(notes).items():
            if len(group) < min_notes or sum(n["end"] - n["start"] for n in group) < 2.0:
                continue
            lanes.append(Lane(key, names[key], "notes", names[key], sorted(group, key=lambda n: n["start"])))
        log("  %d notes in %d lanes" % (len(notes), len(lanes)))
        for ln in lanes:
            log("  isolating the %s (%d notes)" % (ln.name.lower(), len(ln.notes)))
            _note_lane_preset(song, ln, mix, notes)
            if ln.name in ("Keys", "Chords") and ln.category in ("Pad", "Pluck") and not any(l.name == ln.category for l in lanes):
                ln.name = ln.category
        log("  finding the drums")
        onsets, kit_found = _drums_of(mix, log)
        for kind in ("Kick", "Snare", "Hat"):
            if kind in onsets:
                ln = Lane(kind.lower(), {"Hat": "Hi-hat"}.get(kind, kind), "hits", kind,
                          [dict(start=o["t"], end=o["t"] + 0.1, midi=GM_DRUM[kind], vel=0.8) for o in onsets[kind]])
                ln.quality = round(min(1.0, kit_found[kind][2]["consistency"]), 3)
                lanes.append(ln)
        del mix
        if lane_audio:
            log("  separating the stems")
            st = STEMS.separate_dsp(x, sr, lanes={ln.id: ln.notes for ln in lanes if ln.kind == "notes"}, drums=onsets, log=log)
            for ln in lanes:
                ln.audio = st.get(ln.id if ln.kind == "notes" else ln.category)
            if "percussion" in st:
                ln = Lane("percussion", "Percussion", "audio", "Percussion", [])
                ln.audio = st["percussion"]
                lanes.append(ln)
            ln = Lane("other", "Other", "audio", "Other", [])
            ln.audio = st["other"]
            ln.profile = _other_spectral_profile(st["other"], sr, extracted=[])
            lanes.append(ln)
    kit = kit_preset(song, kit_found) if kit_found else None
    for ln in lanes:
        if ln.kind == "hits" and kit:
            ln.preset = kit
        if not lane_audio:
            ln.audio = None
    song = dict(song, duration=round(duration, 3))
    log("  finding the beat")
    from .riffs import tempo_of
    tempo = tempo_of(mono, sr)
    an = Analysis(song, sr, duration, peaks_of(mono, 1600), lanes, engine=engine_info if engine == "demucs" else engine,
                  mix=x if lane_audio else None, tempo=tempo)
    return an


def _stem_category(stem, lane):
    return {"bass": "Bass", "vocals": "Voice", "guitar": "Pluck", "piano": "Keys"}.get(stem, "Keys")
