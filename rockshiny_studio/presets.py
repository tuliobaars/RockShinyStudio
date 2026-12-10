"""
presets.py -- the measured-timbre model's presets ("rockshiny-preset/1"): a measured timbre
plus the controls the additive synth (synth.py) plays it with, named and filed by category.
The Studio page plays sampler presets (sampler.py, "rockshiny-preset/2": the recorded
notes themselves); this model re-synthesises a sound from its measurement (harmonics,
envelope, noise) -- how the measurement is checked, and a compact description of a timbre.

  p = preset_from_timbre(extract_timbre("cello.wav"), name="Cello", category="Strings")
  p["controls"]["attack"] = 0.2                      # what the knobs change
  write_library([p, ...], "presets")                 # presets/<category>/<id>.json + presets/catalog.js

A preset ("rockshiny-preset/1"):

  {format, id, name, category, tags, source {song, artist, file, start, end, method},
   quality (0..1: how cleanly the sound was isolated), controls {...}, timbre {...}}

`timbre` is the measurement (timbre.py's payload) and never changes; `controls`
start from it (default_controls()) and are what the page's knobs edit -- and
what the synth plays (synth.py). Their meaning and ranges are CONTROLS below.
"""
import json
import math
import os
import re
import unicodedata

from .timbre import to_json

FORMAT = "rockshiny-preset/1"

# key: (label, group, min, max, scale, unit)
CONTROLS = {
    "attack": ("Attack", "Envelope", 0.001, 4.0, "log", "s"),
    "decay": ("Decay", "Envelope", 0.005, 20.0, "log", "s"),
    "sustain": ("Sustain", "Envelope", 0.0, 1.0, "lin", "%"),
    "release": ("Release", "Envelope", 0.005, 10.0, "log", "s"),
    "brightness": ("Brightness", "Tone", -24.0, 24.0, "lin", "dB/oct"),
    "hollow": ("Hollow", "Tone", -24.0, 24.0, "lin", "dB"),
    "partials": ("Partials", "Tone", 1, 64, "int", ""),
    "inharmonicity": ("Stiffness", "Tone", 0.0, 3e-3, "lin", "B"),
    "noise": ("Noise", "Texture", -60.0, 12.0, "lin", "dB"),
    "noiseDecay": ("Noise decay", "Texture", 0.0, 2.0, "lin", "s"),
    "vibrato": ("Vibrato", "Texture", 0.0, 100.0, "lin", "cents"),
    "rate": ("Rate", "Texture", 0.5, 12.0, "log", "Hz"),
    "sweep": ("Pitch drop", "Texture", 0.0, 36.0, "lin", "st"),
    "sweepTime": ("Drop time", "Texture", 0.003, 0.5, "log", "s"),
    "unison": ("Unison", "Voice", 1, 5, "int", ""),
    "detune": ("Detune", "Voice", 0.0, 50.0, "lin", "cents"),
    "octave": ("Octave", "Voice", -3, 3, "int", ""),
    "volume": ("Volume", "Voice", -24.0, 6.0, "lin", "dB"),
}


def _clip(key, v):
    lo, hi = CONTROLS[key][2], CONTROLS[key][3]
    return min(max(v, lo), hi)


def default_controls(timbre):
    """The controls that play a timbre as it was measured."""
    a = timbre["adsr"]
    p = timbre.get("pitch") or None
    nz = timbre.get("noise") or {}
    n_partials = len((timbre.get("harmonics") or {}).get("amp") or [])
    amp = (timbre.get("harmonics") or {}).get("amp") or []
    last = max([i + 1 for i, x in enumerate(amp) if x > 0] or [1])
    sw = timbre.get("sweep")
    c = {
        "attack": _clip("attack", max(float(a["attack"]), 0.002)),
        "decay": _clip("decay", float(a["decay"]) if float(a["decay"]) > 0 else 0.005),
        "sustain": _clip("sustain", float(a["sustain"])),
        "release": _clip("release", float(a["release"] if a.get("release") is not None else 0.1)),
        "brightness": 0.0, "hollow": 0.0,
        "partials": int(max(1, min(64, last))) if p else 1,
        "partialDb": [0.0] * n_partials,
        "inharmonicity": _clip("inharmonicity", float(p.get("inharmonicity") or 0.0)) if p else 0.0,
        "noise": _clip("noise", float(nz.get("level", -90.0))) if p else 0.0,
        "noiseDecay": _clip("noiseDecay", float(nz.get("decay") or 0.0)),
        "vibrato": 0.0, "rate": 5.5,
        "sweep": _clip("sweep", 12 * math.log2(sw["from"] / sw["to"])) if sw else 0.0,
        "sweepTime": _clip("sweepTime", float(sw["time"])) if sw else 0.03,
        "unison": 1, "detune": 8.0, "octave": 0, "volume": 0.0,
        "formants": True,
        "root": round(float(p["midi"]), 2) if p else 60.0,
        "gate": round(float(a.get("gate", 1.0)), 4),
    }
    if sw:                                    # a kick: the tone is the glide's end pitch
        c["root"] = round(69 + 12 * math.log2(sw["to"] / 440.0), 2) if not p else c["root"]
    return c


def slug(text):
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^A-Za-z0-9]+", "-", s).strip("-").lower() or "preset"


def preset_from_timbre(timbre, name, category, tags=(), source=None, quality=None, pid=None, noise_cap=None):
    """A preset of a measured timbre, its controls at their measured values. `noise_cap`
    (dB): the noise control starts at most there -- a note isolated from a mix measures
    the mix's leakage as its noise (the measurement itself is kept in the timbre)."""
    t = dict(timbre)
    if t.get("sweep") and not t.get("pitch"):             # a glide without a steady pitch: its end
        f = t["sweep"]["to"]
        m = 69 + 12 * math.log2(f / 440.0)
        t["pitch"] = {"f0": f, "midi": m, "note": _note(m), "cents": 100 * (m - round(m)), "confidence": 0.0,
                      "inharmonicity": 0.0}
        t["harmonics"] = {"n": [1], "freq": [f], "amp": [1.0], "db": [0.0]}
    controls = default_controls(t)
    if noise_cap is not None and t.get("pitch") and not t.get("sweep"):
        controls["noise"] = min(controls["noise"], noise_cap, controls["noise"] - 12.0)
    return {
        "format": FORMAT,
        "id": pid or slug(name),
        "name": name,
        "category": category,
        "tags": list(tags),
        "source": source or {},
        "quality": None if quality is None else round(float(quality), 3),
        "controls": controls,
        "timbre": t,
    }


def _note(m):
    names = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    r = int(round(m))
    return f"{names[r % 12]}{r // 12 - 1}"


def preset_json(preset, pretty=False):
    """A preset as JSON text (the timbre's numbers rounded as timbre.to_json() does)."""
    t = json.loads(to_json(preset["timbre"]))
    d = dict(preset, timbre=t)
    d["controls"] = {k: (round(v, 6) if isinstance(v, float) else v) for k, v in preset["controls"].items()}
    return json.dumps(d, indent=1 if pretty else None, separators=None if pretty else (",", ":"), ensure_ascii=False)


def write_library(presets, outdir, songs=None):
    """presets/<category>/<id>.json for each preset, presets/index.json (the list), and
    presets/catalog.js -- every preset as a script, which a page opened from disk can
    load (it cannot fetch() files next to it). Files of presets no longer made are removed."""
    os.makedirs(outdir, exist_ok=True)
    seen, written = set(), []
    for p in presets:
        pid = p["id"]
        k = 2
        while pid in seen:
            pid = f"{p['id']}-{k}"
            k += 1
        p["id"] = pid
        seen.add(pid)
        sub = os.path.join(outdir, slug(p["category"]))
        os.makedirs(sub, exist_ok=True)
        path = os.path.join(sub, pid + ".json")
        with open(path, "w", encoding="utf-8") as f:
            f.write(preset_json(p, pretty=False) + "\n")
        written.append(os.path.relpath(path, outdir))
    for d, _dirs, files in os.walk(outdir):                 # presets not made any more
        for f in files:
            rel = os.path.relpath(os.path.join(d, f), outdir)
            if f.endswith(".json") and os.sep in rel and rel not in written:
                os.remove(os.path.join(d, f))
    index = [{"id": p["id"], "name": p["name"], "category": p["category"], "file": w, "tags": p["tags"],
              "song": (p.get("source") or {}).get("song")} for p, w in zip(presets, written)]
    with open(os.path.join(outdir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"format": "rockshiny-presets/1", "presets": index, "songs": songs or []}, f, indent=1, ensure_ascii=False)
        f.write("\n")
    with open(os.path.join(outdir, "catalog.js"), "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio presets (made by python3 -m rockshiny_studio build): loaded by index.html. */\n")
        f.write("window.RS_PRESETS = [\n" + ",\n".join(preset_json(p).replace("</", "<\\/") for p in presets) + "\n];\n")
        f.write("window.RS_SONGS = " + json.dumps(songs or [], ensure_ascii=False) + ";\n")
    return written
