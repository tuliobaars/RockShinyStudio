"""
cli.py -- RockShiny Studio's command line (from the project's folder):

  python3 -m rockshiny_studio build [--jobs 3] [--only stdlib|songs|riffs]  # the library: studio/presets, songs, riffs
  python3 -m rockshiny_studio build --only songs --song edyn --engine demucs [--demucs-repo DIR]   # one song, with Demucs
  python3 -m rockshiny_studio build --songs ~/music --out mylib --pack mylib.rspack.json
  python3 -m rockshiny_studio decompose SONG.mp3 [-o DIR] [--presets DIR] [--engine demucs|dsp|auto]   # a song's components
  python3 -m rockshiny_studio stems SONG.mp3 -o DIR [--engine demucs|dsp]  # a song's stems as WAV files (they add up to it)
  python3 -m rockshiny_studio riffs [--out studio]                        # the riff catalogue (studio/riffs/catalog.js)
  python3 -m rockshiny_studio preset SONG.mp3 --start S --end E [-o p.json] [--name N]   # one note -> a sampler preset
  python3 -m rockshiny_studio library list [DIR]                          # the presets of a library folder
  python3 -m rockshiny_studio library new DIR [--name N]                  # an empty library folder
  python3 -m rockshiny_studio library export OUT.rspack.json [--family F ...] [--id ID ...] [--from DIR]
  python3 -m rockshiny_studio library import PACK.rspack.json [--to DIR]  # a pack into a library folder
  python3 -m rockshiny_studio render PRESET.json -o note.wav [--midi 64] [--gate 1.0]
  python3 -m rockshiny_studio analyze NOTE.wav [--start S --end E] [-o out.json]   # a sound's timbre (harmonics, ADSR)
  python3 -m rockshiny_studio                                              # the Studio in your browser (= serve)
  python3 -m rockshiny_studio serve [--port 8765] [--no-browser]          # index.html + taking songs apart (= python3 server.py)
  python3 -m rockshiny_studio app [--port 8000]                           # the Studio as a Shiny app (= shiny run app.py)
  python3 -m rockshiny_studio fixtures OUTDIR [NAME...]                   # the synthetic test sounds
  python3 -m rockshiny_studio check                                       # "ok <version> numpy <version> ffmpeg yes|no"

Songs can be MP3, M4A / AAC, Ogg, Opus, FLAC or WAV (FFmpeg decodes all but WAV).
Errors go to stderr, with exit status 2 (a file that cannot be analysed) or 1.
"""
import argparse
import json
import os
import sys


def _log(*m):
    print(*m, file=sys.stderr)


def main(argv=None):
    from . import VERSION
    ap = argparse.ArgumentParser(prog="rockshiny_studio", description="RockShiny Studio: songs taken apart into instruments you can play.")
    sub = ap.add_subparsers(dest="cmd")

    b = sub.add_parser("build", help="the library: standard instruments + the songs taken apart")
    b.add_argument("--songs", help="the songs' folder (default: studio/songs/)")
    b.add_argument("--out", "-o", help="the presets' folder (default: studio/presets/)")
    b.add_argument("--only", choices=["stdlib", "songs", "riffs"], help="build only the standard instruments, the songs or the riffs")
    b.add_argument("--song", action="append", help="only this song (its id; again for more)")
    b.add_argument("--engine", choices=["auto", "demucs", "dsp"], default="auto",
                   help="how songs are split into stems: Demucs (PyTorch and its model needed), the numpy engine, or auto")
    b.add_argument("--demucs-repo", help="a folder with Demucs' model files (else Demucs downloads them once)")
    b.add_argument("--jobs", type=int, default=2, help="processes at once (default 2)")
    b.add_argument("--pack", help="also write the whole library as one preset pack (.rspack.json)")
    b.add_argument("--name", help="the library's name")

    d = sub.add_parser("decompose", help="a song's components: lanes, isolated audio, presets")
    d.add_argument("song")
    d.add_argument("-o", "--output", help="folder for analysis.js and the lanes (default: <song>-components/)")
    d.add_argument("--presets", help="write the lanes' presets into this library folder")
    d.add_argument("--title")
    d.add_argument("--no-audio", action="store_true", help="without the lanes' isolated audio")
    d.add_argument("--engine", choices=["auto", "demucs", "dsp"], default="auto")
    d.add_argument("--demucs-repo")

    st = sub.add_parser("stems", help="a song's stems as WAV files: they add up to the song")
    st.add_argument("song")
    st.add_argument("-o", "--output", required=True)
    st.add_argument("--engine", choices=["auto", "demucs", "dsp"], default="auto")
    st.add_argument("--demucs-repo")

    md = sub.add_parser("midi", help="extract a song's separated instruments as a Standard MIDI File (.mid)")
    md.add_argument("song", help="audio file (MP3, WAV, M4A, FLAC, Ogg) or existing analysis.json")
    md.add_argument("-o", "--output", help="output .mid file (default: <song>.mid)")
    md.add_argument("--lane", action="append", help="only include this lane id (repeat for multiple)")
    md.add_argument("--bpm", type=float, help="override detected tempo (BPM)")
    md.add_argument("--engine", choices=["auto", "demucs", "dsp"], default="auto")
    md.add_argument("--demucs-repo")

    rf = sub.add_parser("riffs", help="write the riff catalogue (the standard riffs and the songs')")
    rf.add_argument("--out", help="the studio folder (default: studio/)")

    pr = sub.add_parser("preset", help="one note of a recording -> a sampler preset (JSON with its samples)")
    pr.add_argument("song")
    pr.add_argument("--start", type=float, required=True)
    pr.add_argument("--end", type=float, required=True)
    pr.add_argument("--name")
    pr.add_argument("--loop", action="store_true", help="a sustained sound: loop its steady part")
    pr.add_argument("-o", "--output", help="write here (default: stdout)")

    lib = sub.add_parser("library", help="preset libraries: list, new, export (a pack), import")
    ls = lib.add_subparsers(dest="lcmd", required=True)
    l1 = ls.add_parser("list")
    l1.add_argument("dir", nargs="?")
    l2 = ls.add_parser("new")
    l2.add_argument("dir")
    l2.add_argument("--name")
    l3 = ls.add_parser("export")
    l3.add_argument("out")
    l3.add_argument("--from", dest="src")
    l3.add_argument("--family", action="append")
    l3.add_argument("--id", action="append")
    l3.add_argument("--name")
    l4 = ls.add_parser("import")
    l4.add_argument("pack")
    l4.add_argument("--to")

    r = sub.add_parser("render", help="play a preset at a note -> WAV (the reference sampler)")
    r.add_argument("preset")
    r.add_argument("-o", "--output", required=True)
    r.add_argument("--midi", type=float, default=60)
    r.add_argument("--gate", type=float, default=1.0)

    a = sub.add_parser("analyze", help="measure a sound's timbre (pitch, harmonics, ADSR) -> JSON")
    a.add_argument("wav")
    a.add_argument("--start", type=float)
    a.add_argument("--end", type=float)
    a.add_argument("--name")
    a.add_argument("-o", "--output")
    a.add_argument("--pretty", action="store_true")

    s = sub.add_parser("serve", help="the Studio in the browser, taking your songs apart")
    s.add_argument("--port", type=int, default=8765)
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--verbose", action="store_true")
    s.add_argument("--no-browser", action="store_true", help="do not open the page in the browser")

    sh = sub.add_parser("app", help="the Studio as a Shiny app (needs: pip install shiny)")
    sh.add_argument("--port", type=int, default=8000)
    sh.add_argument("--host", default="127.0.0.1")

    f = sub.add_parser("fixtures", help="write the synthetic test sounds (NAME.wav + NAME.truth.json)")
    f.add_argument("outdir")
    f.add_argument("names", nargs="*")

    sub.add_parser("check", help="print 'ok <version>'")

    args = ap.parse_args(argv)
    if args.cmd is None:                              # python3 -m rockshiny_studio: the Studio, in the browser
        args = ap.parse_args(["serve"])
    from .audio_io import AudioError, ffmpeg
    from .timbre import TimbreError
    from .wav import WavError
    from .build import STUDIO
    try:
        if args.cmd == "check":
            import numpy
            from .stems import demucs_available, demucs_quality
            dm_ok, _ = demucs_available()
            dm_str = demucs_quality() if dm_ok else "no"
            print(f"ok {VERSION} numpy {numpy.__version__} ffmpeg {'yes' if ffmpeg() else 'no'} demucs {dm_str}")
        elif args.cmd == "build":
            from .build import build
            if args.demucs_repo:
                os.environ["ROCKSHINY_DEMUCS_REPO"] = os.path.abspath(args.demucs_repo)
            build(args.songs, args.out, jobs=args.jobs, only=args.only, pack=args.pack, name=args.name, log=_log, engine=args.engine,
                  song_ids=args.song)
        elif args.cmd == "decompose":
            from .decompose import decompose
            out = args.output or os.path.splitext(args.song)[0] + "-components"
            song = {"title": args.title} if args.title else None
            an = decompose(args.song, song=song, log=_log, lane_audio=not args.no_audio, engine=args.engine, demucs_repo=args.demucs_repo)
            pay = an.write(out, presets_dir=args.presets)
            for ln in pay["lanes"]:
                print(f"{ln['name']:10s} {ln['category']:8s} {len(ln['notes']['t']):4d} {'hits' if ln['kind'] == 'hits' else 'notes'}"
                      f"  preset {ln['preset'] or '-'}")
        elif args.cmd == "stems":
            from .audio_io import load_audio
            from .decompose import decompose
            from .wav import write_wav
            an = decompose(args.song, log=_log, engine=args.engine, demucs_repo=args.demucs_repo)
            os.makedirs(args.output, exist_ok=True)
            for ln in an.lanes:
                if ln.audio is not None:
                    p = os.path.join(args.output, ln.id + ".wav")
                    write_wav(p, ln.audio, an.sr, bits=32, encoding="float")
                    print(p)
            from .stems import exactness
            _log("engine %s; the stems add up to the song within %.0f dB" % (an.engine, exactness(an.mix, [l.audio for l in an.lanes if l.audio is not None])))
        elif args.cmd == "midi":
            from .midi_export import analysis_to_midi, read_midi
            if args.song.lower().endswith(".json"):
                with open(args.song, encoding="utf-8") as fh:
                    pay = json.load(fh)
            else:
                from .decompose import decompose
                an = decompose(args.song, log=_log, lane_audio=False, engine=args.engine, demucs_repo=args.demucs_repo)
                pay = an.payload()
            out = args.output or os.path.splitext(args.song)[0] + ".mid"
            data = analysis_to_midi(pay, lane_ids=args.lane, bpm=args.bpm)
            os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
            with open(out, "wb") as fh:
                fh.write(data)
            info = read_midi(data)
            total_notes = sum(len(tr["notes"]) for tr in info["tracks"])
            print(f"{out} ({len(info['tracks'])} tracks, {total_notes} notes, {info['bpm']:.1f} BPM)")
        elif args.cmd == "riffs":
            from .riffs import write_riff_catalog
            riffs = write_riff_catalog(args.out or STUDIO)
            print("%d riffs -> %s" % (len(riffs), os.path.join(args.out or STUDIO, "riffs", "catalog.js")))
        elif args.cmd == "preset":
            from .audio_io import load_audio
            from .sampler import encode_preset_samples, preset_json, sampler_preset, zone_from_note
            from .timbre import extract_timbre
            x, sr = load_audio(args.song, mono=True, start=args.start, end=args.end)
            t = extract_timbre(x, sr=sr, name=args.name or os.path.basename(args.song))
            p0 = t.get("pitch")
            z = zone_from_note(x, sr, p0["midi"] if p0 else 60, loop=args.loop, f0=p0["f0"] if p0 else None)
            z["lo"], z["hi"] = 0, 127
            name = args.name or "%s %s" % (os.path.splitext(os.path.basename(args.song))[0], p0["note"] if p0 else "hit")
            p = sampler_preset(name, "Keys" if p0 else "Percussion", [z], family="My library", tags=["made from a recording"],
                               source={"upload": os.path.basename(args.song), "start": args.start, "end": args.end,
                                       "method": "one note of a recording"}, timbre=t, one_shot=not p0)
            b64 = encode_preset_samples(p, bitrate=128)
            p["sampler"]["data"] = ["data:audio/mpeg;base64," + s for s in b64]
            text = preset_json(p)
            if args.output:
                with open(args.output, "w", encoding="utf-8") as fh:
                    fh.write(text)
            else:
                sys.stdout.write(text + "\n")
        elif args.cmd == "library":
            from .build import import_pack, make_pack, write_catalog
            from .sampler import load_preset
            default = os.path.join(STUDIO, "presets")
            if args.lcmd == "list":
                d = args.dir or default
                for fam in sorted(os.listdir(d)):
                    if os.path.isdir(os.path.join(d, fam)) and fam != "samples":
                        for fn in sorted(os.listdir(os.path.join(d, fam))):
                            if fn.endswith(".json"):
                                p = load_preset(os.path.join(d, fam, fn))
                                sp = p.get("sampler") or {}
                                what = "kit" if sp.get("kit") else "%d zones" % len(sp.get("zones") or [])
                                print(f"{p['family']:11s} {p['id']:32s} {p['name']}  ({what})")
            elif args.lcmd == "new":
                os.makedirs(os.path.join(args.dir, "samples"), exist_ok=True)
                write_catalog(args.dir, name=args.name or os.path.basename(os.path.abspath(args.dir)))
                print(f"an empty library: {args.dir} (add presets: library import, or build --out {args.dir})")
            elif args.lcmd == "export":
                pack = make_pack(args.src or default, args.out, name=args.name, ids=args.id, families=args.family)
                print(f"{len(pack['presets'])} presets -> {args.out} ({os.path.getsize(args.out) / 1e6:.1f} MB)")
            elif args.lcmd == "import":
                ids = import_pack(args.pack, args.to or default)
                print(f"{len(ids)} presets imported: {', '.join(ids)}")
        elif args.cmd == "render":
            from .sampler import decode_samples, load_preset, preset_sample_data, render_sampler
            from .wav import write_wav
            p = load_preset(args.preset)
            sp = p["sampler"]
            if "data" in sp:
                b64 = [u.split(",", 1)[1] for u in sp["data"]]
            else:
                here = os.path.dirname(os.path.abspath(args.preset))
                b64 = preset_sample_data(p, os.path.dirname(here))
            y, sr = render_sampler(p, midi=args.midi, gate=args.gate, samples=decode_samples(b64))
            peak = float(abs(y).max()) or 1.0
            write_wav(args.output, y / max(peak, 1.0), sr)
        elif args.cmd == "analyze":
            from .audio_io import load_audio
            from .timbre import extract_timbre, to_json
            x, sr = load_audio(args.wav, mono=True, start=args.start, end=args.end)
            t = extract_timbre(x, sr=sr, name=args.name or os.path.basename(args.wav))
            text = to_json(t, pretty=args.pretty)
            if args.output:
                with open(args.output, "w", encoding="utf-8") as fh:
                    fh.write(text)
            else:
                sys.stdout.write(text + "\n")
        elif args.cmd == "serve":
            from .server import serve
            serve(args.port, args.host, verbose=args.verbose, browser=not args.no_browser)
        elif args.cmd == "app":
            from shiny import run_app
            from .shiny import make_app
            run_app(make_app(), host=args.host, port=args.port, launch_browser=True)
        elif args.cmd == "fixtures":
            from .fixtures import make_all
            for _name, (path, _t) in make_all(args.outdir, args.names or None).items():
                print(path)
    except (TimbreError, WavError, AudioError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError) as err:
        print(f"Error: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
