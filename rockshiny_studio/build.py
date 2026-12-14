"""
build.py -- RockShiny Studio's library, built: the standard instruments (stdlib.py, modelled
and rendered note by note) and every song of studio/songs/ taken apart (decompose.py), into

  studio/presets/<family>/<id>.json      each preset (zones, controls, what it is made of)
  studio/presets/samples/<id>.js         its samples (MP3, base64: a page opened from disk loads them)
  studio/presets/catalog.js, index.json  the library the page reads
  studio/songs/<id>/song.js              the song itself (its MP3 in a script: a page opened from disk can decode it)
  studio/songs/<id>/analysis.js          a song's components (lanes, notes) + <lane>.js (each lane's stem, MP3)
  studio/songs/catalog.js                the songs the page lists (from studio/songs/songs.json)

  python3 -m rockshiny_studio build                  # everything (a few minutes)
  python3 -m rockshiny_studio build --only stdlib    # the standard instruments
  python3 -m rockshiny_studio build --only songs     # the songs (their stems, presets and riffs)
  python3 -m rockshiny_studio build --only riffs     # the riff catalogue (studio/riffs/catalog.js)
  python3 -m rockshiny_studio build --only songs --song edyn --engine demucs   # one song, with Demucs
  python3 -m rockshiny_studio build --songs ~/music --out mylib --pack mylib.rspack.json   # your own library

Work runs in parallel processes (--jobs). A song that is not there keeps what was made from it.
"""
import json
import os
import shutil
import time
from concurrent.futures import ProcessPoolExecutor

from .audio_io import audio_info, is_audio
from .sampler import encode_preset_samples, load_preset, preset_json, read_samples_script, slug, write_preset_files

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
STUDIO = os.path.join(ROOT, "studio")
LIBRARY_FORMAT = "rockshiny-library/2"
PACK_FORMAT = "rockshiny-presetpack/1"
SAMPLE_VBR = {"Keyboards": 3, "Drums": 3, "Percussion": 3}      # (LAME -V; the others 4; sustained sounds, looped, 6)


def song_info(songs_dir):
    """songs.json's songs (those whose file is there -- or whose song.js is -- get `path`), and any
    other audio file as an untitled song."""
    meta = os.path.join(songs_dir, "songs.json")
    listed = []
    if os.path.exists(meta):
        with open(meta, encoding="utf-8") as f:
            listed = json.load(f)["songs"]
    info, names = [], {s["file"] for s in listed}
    for s in listed:
        p = os.path.join(songs_dir, s["file"])
        if not os.path.exists(p) and os.path.exists(os.path.join(songs_dir, s["id"], "song.js")):
            p = os.path.join(songs_dir, s["id"], "song.js")                  # (the song as shipped: its script)
        info.append(dict(s, path=p if os.path.exists(p) else None))
    if os.path.isdir(songs_dir):
        for f in sorted(os.listdir(songs_dir)):
            if is_audio(f) and f not in names:
                title = os.path.splitext(f)[0].replace("-", " ").replace("_", " ").strip().title()
                info.append({"file": f, "title": title, "artist": "", "genre": "", "id": slug(title), "path": os.path.join(songs_dir, f)})
    return info


def _build_std(args):
    pid, out = args
    from .stdlib import CATALOGUE, build_preset
    t = time.time()
    p = build_preset(pid)
    if p["sampler"].get("same_as"):
        return pid, None, time.time() - t
    spec = CATALOGUE[pid]
    write_preset_files(p, out, vbr=6 if spec[5] == "sustain" else SAMPLE_VBR.get(spec[0], 4))
    return pid, p["id"], time.time() - t


def build_stdlib(out, jobs=2, ids=None, log=print):
    from .stdlib import CATALOGUE
    ids = ids or list(CATALOGUE)
    todo = [(pid, out) for pid in ids]
    t0 = time.time()
    if jobs > 1:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for pid, _, dt in ex.map(_build_std, todo):
                log("  %-22s %.1f s" % (pid, dt))
    else:
        for a in todo:
            pid, _, dt = _build_std(a)
            log("  %-22s %.1f s" % (pid, dt))
    # presets sharing another's samples (Slow Strings = String Ensemble's, other controls)
    for pid in ids:
        spec = CATALOGUE[pid]
        if isinstance(spec[6], str) and spec[5] != "kit":
            from .stdlib import build_preset
            p = build_preset(pid)
            src = load_preset(os.path.join(out, slug(CATALOGUE[spec[6]][0]), spec[6] + ".json"))
            p["sampler"] = dict(src["sampler"], same_as=spec[6])
            jp = os.path.join(out, slug(p["family"]), pid + ".json")
            os.makedirs(os.path.dirname(jp), exist_ok=True)
            with open(jp, "w", encoding="utf-8") as f:
                f.write(preset_json(p) + "\n")
    log("standard instruments: %d in %.0f s" % (len(ids), time.time() - t0))


SONG_DATA_FORMAT = "rockshiny-song/1"


def write_song_script(song_id, path, out):
    """The song's audio as a script (RSStudioSongData.push([id, dataUrl])): the page plays and
    decodes it from disk too. An MP3 is kept as it is; anything else becomes a 192 kbit/s MP3."""
    import base64
    if path.endswith(".js"):
        return out if os.path.abspath(path) == os.path.abspath(out) else shutil.copyfile(path, out)
    if path.lower().endswith(".mp3"):
        with open(path, "rb") as f:
            data = f.read()
    else:
        from .audio_io import encode_mp3, load_audio
        x, sr = load_audio(path)
        data = encode_mp3(x, sr, bitrate=192)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio song: %s (%s) */\n(window.RSStudioSongData = window.RSStudioSongData || []).push([%s,\"data:audio/mpeg;base64,%s\"]);\n"
                % (song_id, SONG_DATA_FORMAT, json.dumps(song_id), base64.b64encode(data).decode("ascii")))
    return out


def read_song_script(path):
    """The MP3 bytes of a song script."""
    import base64
    with open(path, encoding="utf-8") as f:
        txt = f.read()
    i = txt.index(".push([") + 7
    return base64.b64decode(json.loads("[" + txt[i:txt.rindex("]")] + "]")[1].split(",", 1)[1])


def song_audio_path(song, tmpdir):
    """A path FFmpeg can read for a song: its file, or its script's MP3 written to tmpdir."""
    p = song["path"]
    if not p.endswith(".js"):
        return p
    q = os.path.join(tmpdir, song["id"] + ".mp3")
    with open(q, "wb") as f:
        f.write(read_song_script(p))
    return q


def _build_song(args):
    song, songs_out, presets_out, engine = args
    import tempfile
    from .decompose import decompose
    t = time.time()
    tmp = tempfile.mkdtemp(prefix="rs-build-")
    try:
        path = song_audio_path(song, tmp)
        a = decompose(path, song={k: song.get(k) for k in ("id", "title", "artist", "genre", "file", "license", "source")}, engine=engine)
        outdir = os.path.join(songs_out, song["id"])
        fam = os.path.join(presets_out, "from-songs")                # presets an earlier analysis made of this song
        if os.path.isdir(fam):
            new = {l.preset["id"] for l in a.lanes if l.preset}
            for f in os.listdir(fam):
                pid = f[:-5]
                if f.endswith(".json") and pid.startswith(slug(song["title"]) + "-") and pid not in new:
                    os.remove(os.path.join(fam, f))
                    sp = os.path.join(presets_out, "samples", pid + ".js")
                    if os.path.exists(sp):
                        os.remove(sp)
        pay = a.write(outdir, presets_dir=presets_out)
        write_song_script(song["id"], song["path"], os.path.join(outdir, "song.js"))
        from .riffs import song_riffs
        song_riffs(pay, outdir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return song["id"], [l["name"] for l in pay["lanes"]], time.time() - t, pay.get("engine")


def build_songs(songs_dir, songs_out, presets_out, jobs=2, log=print, engine="auto", only_ids=None):
    songs = song_info(songs_dir)
    todo = [(s, songs_out, presets_out, engine) for s in songs if s.get("path") and (not only_ids or s["id"] in only_ids)]
    log("%d song(s) to take apart" % len(todo))
    if jobs > 1 and len(todo) > 1:
        with ProcessPoolExecutor(max_workers=jobs) as ex:
            for sid, lanes, dt, eng in ex.map(_build_song, todo):
                log("  %s: %s (%s, %.0f s)" % (sid, ", ".join(lanes), eng, dt))
    else:
        for a in todo:
            sid, lanes, dt, eng = _build_song(a)
            log("  %s: %s (%s, %.0f s)" % (sid, ", ".join(lanes), eng, dt))
    write_song_catalog(songs, songs_dir, songs_out)
    return songs


def write_song_catalog(songs, songs_dir, songs_out, rel_base="studio/songs/"):
    out = []
    for s in songs:
        e = {k: s.get(k) for k in ("id", "title", "artist", "genre", "license", "source", "credit")}
        e = {k: v for k, v in e.items() if v is not None}
        p = s.get("path")
        script = os.path.join(songs_out, s["id"], "song.js")
        an = os.path.join(songs_out, s["id"], "analysis.js")
        if os.path.exists(script):
            e["script"] = rel_base + s["id"] + "/song.js"                # (the page reads the song from here)
        elif p:
            e["file"] = rel_base + s["file"]
        if os.path.exists(os.path.join(songs_out, s["id"], "analysis.json")):
            with open(os.path.join(songs_out, s["id"], "analysis.json"), encoding="utf-8") as f:
                e["duration"] = json.load(f).get("duration")
        elif p and not p.endswith(".js"):
            try:
                e["duration"] = round(audio_info(p)["duration"], 3)
            except Exception:                                      # noqa: BLE001
                pass
        if os.path.exists(an):
            e["analysis"] = rel_base + s["id"] + "/analysis.js"
        if os.path.exists(os.path.join(songs_out, s["id"], "riffs.js")):
            e["riffs"] = rel_base + s["id"] + "/riffs.js"
        if p or os.path.exists(an):
            out.append(e)
    with open(os.path.join(songs_out, "catalog.js"), "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio: the songs (python3 -m rockshiny_studio build) */\nwindow.RSStudioSongs = "
                + json.dumps({"format": "rockshiny-songs/3", "songs": out}, ensure_ascii=False, indent=1) + ";\n")
    return out


def _lean(p):
    """A preset for the catalogue: the measured timbre without its spectrum (the page shows
    the envelope and the first harmonics)."""
    q = dict(p)
    t = q.get("timbre")
    if t:
        h = t.get("harmonics") or {}
        q["timbre"] = {k: t.get(k) for k in ("pitch", "adsr", "features")}
        q["timbre"]["harmonics"] = {"amp": (h.get("amp") or [])[:24]}
    return q


def write_catalog(presets_dir, name="RockShiny Studio", rel_base="studio/presets/"):
    """studio/presets/catalog.js and index.json from the preset files there."""
    presets = []
    for fam in sorted(os.listdir(presets_dir)):
        d = os.path.join(presets_dir, fam)
        if fam == "samples" or not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if f.endswith(".json"):
                p = load_preset(os.path.join(d, f))
                if p.get("sampler", {}).get("samples"):
                    p["sampler"]["samples"] = rel_base + p["sampler"]["samples"]
                    p["sampler"]["samplesId"] = os.path.splitext(os.path.basename(p["sampler"]["samples"]))[0]
                presets.append(_lean(p))
    from .stdlib import FAMILIES
    order = {f: i for i, f in enumerate(FAMILIES + ["From songs", "My library"])}
    from .stdlib import CATALOGUE
    std_order = {k: i for i, k in enumerate(CATALOGUE)}
    presets.sort(key=lambda p: (order.get(p["family"], 99), std_order.get(p["id"], 999), (p.get("source") or {}).get("song") or "", p["name"]))
    with open(os.path.join(presets_dir, "catalog.js"), "w", encoding="utf-8") as f:
        f.write("/* RockShiny Studio: the preset library (python3 -m rockshiny_studio build) */\nwindow.RSStudioCatalog = {\"format\":\"%s\",\"name\":%s,\"presets\":[\n"
                % (LIBRARY_FORMAT, json.dumps(name)))
        f.write(",\n".join(preset_json(p).replace("</", "<\\/") for p in presets))
        f.write("\n]};\n")
    index = [{"id": p["id"], "name": p["name"], "family": p["family"], "category": p["category"], "tags": p.get("tags"),
              "song": (p.get("source") or {}).get("song"), "zones": len(p["sampler"].get("zones") or []),
              "kit": bool(p["sampler"].get("kit"))} for p in presets]
    with open(os.path.join(presets_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"format": LIBRARY_FORMAT, "name": name, "presets": index}, f, indent=1, ensure_ascii=False)
        f.write("\n")
    return presets


def make_pack(presets_dir, out, name=None, ids=None, families=None):
    """A preset pack (rockshiny-presetpack/1): presets with their samples inside, one JSON file
    the page imports (Library > Import)."""
    presets = []
    for fam in sorted(os.listdir(presets_dir)):
        d = os.path.join(presets_dir, fam)
        if fam == "samples" or not os.path.isdir(d):
            continue
        for f in sorted(os.listdir(d)):
            if not f.endswith(".json"):
                continue
            p = load_preset(os.path.join(d, f))
            if ids and p["id"] not in ids:
                continue
            if families and p["family"] not in families:
                continue
            rel = p["sampler"].get("samples")
            if rel:
                _pid, b64 = read_samples_script(os.path.join(presets_dir, rel))
                p["sampler"]["data"] = ["data:audio/mpeg;base64," + s for s in b64]
                del p["sampler"]["samples"]
            presets.append(p)
    pack = {"format": PACK_FORMAT, "name": name or os.path.basename(os.path.abspath(presets_dir)), "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "generator": "rockshiny_studio", "presets": presets}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(pack, f, ensure_ascii=False, separators=(",", ":"))
    return pack


def import_pack(pack_path, presets_dir):
    """Presets of a pack into a library folder (their samples as scripts); returns their ids."""
    import base64
    with open(pack_path, encoding="utf-8") as f:
        pack = json.load(f)
    if pack.get("format") != PACK_FORMAT:
        raise ValueError("%s: not a RockShiny preset pack" % pack_path)
    ids = []
    for p in pack["presets"]:
        data = p["sampler"].pop("data", None) or []
        b64, mimes = [], set()
        for u in data:
            head, body = u.split(",", 1)
            mimes.add(head)
            b64.append(body)
        if not b64:
            continue
        p["id"] = slug(p.get("id") or p["name"])
        if any("wav" in m for m in mimes):                # (samples made in a browser: WAV) -> MP3
            from .audio_io import decode_bytes, encode_mp3
            conv = []
            for u, s in zip(data, b64):
                y, sr = decode_bytes(base64.b64decode(s), ".wav" if "wav" in u[:30] else ".mp3", mono=True)
                conv.append(base64.b64encode(encode_mp3(y, sr, bitrate=96)).decode())
            b64 = conv
        write_preset_files(p, presets_dir, b64=b64)
        ids.append(p["id"])
    write_catalog(presets_dir)
    return ids


def build(songs_dir=None, out=None, songs_out=None, jobs=2, only=None, log=print, pack=None, name=None, engine="auto", song_ids=None):
    songs_dir = songs_dir or os.path.join(STUDIO, "songs")
    out = out or os.path.join(STUDIO, "presets")
    songs_out = songs_out or (os.path.join(STUDIO, "songs") if songs_dir == os.path.join(STUDIO, "songs") else os.path.join(out, "songs"))
    os.makedirs(out, exist_ok=True)
    if only in (None, "stdlib"):
        build_stdlib(out, jobs=jobs, log=log)
    if only in (None, "songs"):
        build_songs(songs_dir, songs_out, out, jobs=jobs, log=log, engine=engine, only_ids=song_ids)
    if only in (None, "songs", "riffs") and out == os.path.join(STUDIO, "presets"):
        from .riffs import write_riff_catalog
        riffs = write_riff_catalog(STUDIO, songs_out)
        log("%d riffs -> %s" % (len(riffs), os.path.join(STUDIO, "riffs", "catalog.js")))
    presets = write_catalog(out, name=name or "RockShiny Studio")
    log("%d presets -> %s" % (len(presets), out))
    if pack:
        make_pack(out, pack, name=name)
        log("pack -> %s (%.1f MB)" % (pack, os.path.getsize(pack) / 1e6))
    return presets
