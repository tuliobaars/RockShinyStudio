"""The command line (python3 -m rockshiny_studio ...): outputs, exit statuses."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import ROOT, fixture, tmpdir
from rockshiny_studio import file_md5
from rockshiny_studio.audio_io import load_audio
from rockshiny_studio.fixtures import make_song
from rockshiny_studio.timbre import extract_timbre

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def run(*args):
    return subprocess.run([sys.executable, "-m", "rockshiny_studio", *map(str, args)], capture_output=True, text=True, cwd=ROOT)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


class Command(unittest.TestCase):
    def test_check(self):
        r = run("check")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(r.stdout, r"^ok \d+\.\d+\.\d+ numpy \S+ ffmpeg (yes|no)")

    def test_analyze(self):
        path, _ = fixture("organ-A3")
        r = run("analyze", path)
        self.assertEqual(r.returncode, 0, r.stderr)
        d = json.loads(r.stdout)
        self.assertEqual(d["format"], "rockshiny-timbre/1")
        self.assertEqual(d["pitch"]["note"], "A3")
        out = os.path.join(tmpdir(), "organ.json")
        r = run("analyze", path, "--start", 0.1, "--end", 2.0, "--name", "My organ", "-o", out, "--pretty")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(read_json(out)["name"], "My organ")

    def test_errors(self):
        bad = os.path.join(tmpdir(), "bad.wav")
        with open(bad, "w") as f:
            f.write("not a wav")
        r = run("analyze", bad)
        self.assertEqual(r.returncode, 2)
        r = run("analyze", fixture("silence")[0])
        self.assertEqual((r.returncode, "no sound" in r.stderr), (2, True))
        r = run("analyze", os.path.join(tmpdir(), "missing.wav"))
        self.assertEqual(r.returncode, 2)
        self.assertIn("no such file", r.stderr)

    def test_fixtures(self):
        d = os.path.join(tmpdir(), "cli-fx")
        r = run("fixtures", d, "organ-A3", "noise-burst")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(sorted(os.listdir(d)), ["noise-burst.truth.json", "noise-burst.wav", "organ-A3.truth.json", "organ-A3.wav"])

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_preset_and_render(self):
        d = tempfile.mkdtemp(dir=tmpdir())
        js = os.path.join(d, "organ.json")
        r = run("preset", fixture("organ-A3")[0], "--start", 0, "--end", 2.2, "--loop", "--name", "My Organ", "-o", js)
        self.assertEqual(r.returncode, 0, r.stderr)
        p = read_json(js)
        self.assertEqual((p["format"], p["name"], p["engine"]), ("rockshiny-preset/2", "My Organ", "sampler"))
        z = p["sampler"]["zones"][0]
        self.assertEqual(z["root"], 57)                                     # A3
        self.assertTrue(z["loop"])
        self.assertTrue(p["sampler"]["data"][0].startswith("data:audio/mpeg;base64,"))
        wav = os.path.join(d, "e4.wav")
        r = run("render", js, "-o", wav, "--midi", 64, "--gate", 1.5)
        self.assertEqual(r.returncode, 0, r.stderr)
        t = extract_timbre(wav)
        self.assertLess(abs(t["pitch"]["midi"] - 64), 0.1)                  # played a fifth higher, in tune
        self.assertGreater(len(load_audio(wav)[0]) / 44100, 1.5)            # held by its loop

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_decompose_build_and_library(self):
        d = tempfile.mkdtemp(dir=tmpdir())
        song, _ = make_song(d)
        out = os.path.join(d, "parts")
        r = run("decompose", song, "-o", out, "--presets", os.path.join(d, "lib"), "--title", "Synth Song")
        self.assertEqual(r.returncode, 0, r.stderr)
        names = {line.split()[0] for line in r.stdout.splitlines()}
        self.assertTrue({"Bass", "Kick"} <= names, r.stdout)
        self.assertTrue(os.path.exists(os.path.join(out, "analysis.js")))
        # a library from a songs folder (songs.json lists one that is not there), and a pack of it
        songs = os.path.join(d, "songs")
        os.makedirs(songs)
        shutil.copyfile(song, os.path.join(songs, "synthetic-song.wav"))
        with open(os.path.join(songs, "songs.json"), "w") as f:
            json.dump({"songs": [{"file": "synthetic-song.wav", "title": "Synth Song", "artist": "Test", "genre": "Test pop", "id": "synth"},
                                 {"file": "not-here.mp3", "title": "Elsewhere", "id": "elsewhere"}]}, f)
        lib = os.path.join(d, "mylib")
        pack = os.path.join(d, "mylib.rspack.json")
        r = run("build", "--only", "songs", "--songs", songs, "--out", lib, "--jobs", 1, "--pack", pack, "--name", "Mine")
        self.assertEqual(r.returncode, 0, r.stderr)
        idx = read_json(os.path.join(lib, "index.json"))
        self.assertEqual({e["song"] for e in idx["presets"]}, {"Synth Song"})
        self.assertTrue(any(e["kit"] for e in idx["presets"]))
        with open(os.path.join(lib, "songs", "catalog.js"), encoding="utf-8") as f:
            self.assertIn('"analysis": "studio/songs/synth/analysis.js"', f.read())
        pk = read_json(pack)
        self.assertEqual((pk["format"], pk["name"], len(pk["presets"])), ("rockshiny-presetpack/1", "Mine", len(idx["presets"])))
        self.assertTrue(all(p["sampler"]["data"] for p in pk["presets"]))
        # library commands: list, new, import, export
        r = run("library", "list", lib)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Synth Song Kit", r.stdout)
        other = os.path.join(d, "other")
        self.assertEqual(run("library", "new", other, "--name", "Other").returncode, 0)
        r = run("library", "import", pack, "--to", other)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(read_json(os.path.join(other, "index.json"))["presets"]), len(idx["presets"]))
        sub = os.path.join(d, "kits.rspack.json")
        r = run("library", "export", sub, "--from", other, "--id", pk["presets"][0]["id"])
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(read_json(sub)["presets"]), 1)


if __name__ == "__main__":
    unittest.main()
