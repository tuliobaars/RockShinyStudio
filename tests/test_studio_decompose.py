"""A song taken apart (rockshiny_studio/decompose.py), on the synthetic song of known
parts (fixtures.make_song: a bass line, a lead, a drum machine): lanes, their stems (the
numpy engine: test_studio_stems.py has the gold test, the stems adding up to the song), their
presets, the song's beat; and on the real songs of studio/songs/ when they are there."""
import json
import math
import os
import shutil
import unittest

import numpy as np

from helpers import ROOT, tmpdir
from rockshiny_studio.decompose import ANALYSIS_FORMAT, decompose, group_notes
from rockshiny_studio.fixtures import SONG_TRUTH, make_song

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


def band_energy(x, sr, lo, hi):
    X = np.abs(np.fft.rfft(x)) ** 2
    f = np.fft.rfftfreq(len(x), 1 / sr)
    return float(X[(f >= lo) & (f < hi)].sum())


class Grouping(unittest.TestCase):
    def test_register_and_length(self):
        n = lambda m, d: dict(midi=m, start=0.0, end=d)                      # noqa: E731
        g = group_notes([n(40, 0.5), n(60, 0.3), n(60, 2.0), n(76, 0.2), n(80, 1.5)])
        self.assertEqual({k: [x["midi"] for x in v] for k, v in g.items() if v},
                         {"bass": [40], "mid-short": [60], "mid-long": [60], "high-short": [76], "high-long": [80]})


class Synthetic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path, _ = make_song(os.path.join(tmpdir(), "decomp"))
        cls.a = decompose(cls.path, song=dict(title="Synth Song", id="synth"), engine="dsp")
        cls.zones = {l.id: [dict(z, audio=z["audio"].copy()) for z in l.preset["sampler"]["zones"]]
                     for l in cls.a.lanes if l.preset and l.kind == "notes"}        # (before write() encodes them)

    def lane(self, cat):
        got = [l for l in self.a.lanes if l.category == cat]
        self.assertTrue(got, [(l.name, l.category) for l in self.a.lanes])
        return got[0]

    def test_lanes(self):
        cats = {l.category for l in self.a.lanes}
        self.assertTrue({"Bass", "Kick"} <= cats, cats)
        bass = self.lane("Bass")
        want = [69 + 12 * math.log2(f / 440) for f in SONG_TRUTH["bass"]["notes"]]
        found = {round(n["midi"]) for n in bass.notes}
        self.assertTrue({round(m) for m in want} <= found | {round(m) + 12 for m in want}, (found, want))
        kick = self.lane("Kick")
        beat = 60.0 / SONG_TRUTH["tempo"]
        t = np.array([n["start"] for n in kick.notes])
        self.assertGreater(len(t), 20)
        self.assertLess(float(np.median(np.abs((t - 4.0) / beat - np.round((t - 4.0) / beat)))) * beat, 0.02)   # on the beat

    def test_lane_audio_is_isolated(self):
        bass, kick = self.lane("Bass"), self.lane("Kick")
        sr = self.a.sr
        self.assertEqual(bass.audio.shape, self.a.mix.shape)                       # a stem: the song's length and channels
        y = bass.audio.mean(axis=1)
        a, b = int(0.5 * sr), int(3.5 * sr)                                     # 0-4 s: only the lead plays
        self.assertLess(float(np.sqrt(np.mean(y[a:b] ** 2))), 0.05 * float(np.sqrt(np.mean(y[int(5 * sr):] ** 2))) + 1e-6)
        seg = y[int(5 * sr):int(11 * sr)]
        self.assertGreater(band_energy(seg, sr, 30, 300), 10 * band_energy(seg, sr, 3000, 16000))   # low only: no hats, no lead
        ids = [l.id for l in self.a.lanes]
        self.assertEqual(ids[-1], "other")                                     # the rest of the song, last

    def test_tempo(self):
        self.assertAlmostEqual(self.a.tempo["bpm"], SONG_TRUTH["tempo"], delta=1.0)

    def test_presets(self):
        bass = self.lane("Bass")
        p = bass.preset
        self.assertEqual((p["family"], p["category"]), ("From songs", "Bass"))
        self.assertTrue(p["id"].startswith("synth-song-"))
        zs = p["sampler"]["zones"]
        self.assertTrue(1 <= len(zs) <= 5)
        self.assertTrue(all(z["audio"].dtype == np.float32 and len(z["audio"]) > 0.1 * self.a.sr for z in zs))
        kit = self.lane("Kick").preset
        self.assertEqual(kit["sampler"]["kit"]["36"]["name"], "Kick")
        self.assertTrue(kit["sampler"]["oneShot"])

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_preset_sounds_like_the_original(self):
        """A lane's preset plays its own recorded note: at the zone's root it is the isolated note
        (after MP3), spectrum for spectrum; a few semitones away, the same harmonic profile."""
        from rockshiny_studio import sampler as SM
        from rockshiny_studio.audio_io import encode_mp3
        from rockshiny_studio.timbre import extract_timbre
        bass = self.lane("Bass")
        z = dict(self.zones[bass.id][0])
        y0, sr = z.pop("audio"), self.a.sr
        p = SM.sampler_preset("t", "Bass", [dict(z, sample=0, lo=0, hi=127)], controls=dict(reverb=0.0))
        samples = SM.decode_samples([__import__("base64").b64encode(encode_mp3(y0, sr, bitrate=128)).decode()])
        y1, _ = SM.render_sampler(p, midi=z["root"], gate=min(0.8, len(y0) / sr), samples=samples, sr=sr, tail=0.0)

        def bands(y):
            n = min(len(y), int(0.6 * sr))
            X = np.abs(np.fft.rfft(y[:n] * np.hanning(n)))
            f = np.fft.rfftfreq(n, 1 / sr)
            edges = 40 * 2 ** (np.arange(0, 26) / 3)
            return np.array([10 * np.log10(np.sum(X[(f >= a) & (f < b)] ** 2) + 1e-12) for a, b in zip(edges[:-1], edges[1:])])
        b0, b1 = bands(y0), bands(y1)
        top = b0 > b0.max() - 40
        self.assertLess(float(np.mean(np.abs(b0[top] - b1[top]))), 3.0, (b0.round(1), b1.round(1)))
        t0 = extract_timbre(y0.astype(np.float32), sr=sr, name="orig")
        up, _ = SM.render_sampler(p, midi=z["root"] + 3, gate=0.8, samples=samples, sr=sr, tail=0.0)
        t1 = extract_timbre(up.astype(np.float32), sr=sr, name="up")
        self.assertLess(abs(t1["pitch"]["midi"] - (t0["pitch"]["midi"] + 3)), 0.15)
        a0, a1 = np.array(t0["harmonics"]["amp"][:6]), np.array(t1["harmonics"]["amp"][:6])
        self.assertLess(float(np.max(np.abs(20 * np.log10(np.maximum(a0, 1e-3)) - 20 * np.log10(np.maximum(a1, 1e-3))))), 6.0)

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_write(self):
        out = os.path.join(tmpdir(), "decomp-out")
        pay = self.a.write(os.path.join(out, "synth"), presets_dir=os.path.join(out, "presets"))
        self.assertEqual(pay["format"], ANALYSIS_FORMAT)
        self.assertEqual(len(pay["peaks"]), 1600)
        self.assertEqual(pay["stems"]["residual"], "other")
        for ln in pay["lanes"]:
            if ln["residual"]:
                self.assertIsNone(ln["audio"])
            else:
                self.assertTrue(ln["audio"].endswith(".js") and os.path.exists(os.path.join(out, "synth", ln["audio"])), ln["id"])
            self.assertEqual(len(ln["peaks"]), 400)
            self.assertEqual(len(ln["notes"]["t"]), len(ln["notes"]["m"]))
            if ln["preset"]:
                fam = os.path.join(out, "presets", "from-songs", ln["preset"] + ".json")
                self.assertTrue(os.path.exists(fam), fam)
        with open(os.path.join(out, "synth", "analysis.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertTrue(js.rstrip().endswith(");"))
        self.assertIn('"id":"synth"', js)
        kits = [ln["preset"] for ln in pay["lanes"] if ln["kind"] == "hits"]
        self.assertEqual(len(set(kits)), 1)                                       # one kit for the drums


@unittest.skipUnless(HAS_FFMPEG and os.path.exists(os.path.join(ROOT, "studio", "songs", "city-bgm", "analysis.json")),
                     "needs the built songs (python3 -m rockshiny_studio build)")
class BuiltSongs(unittest.TestCase):
    def test_analyses(self):
        d = os.path.join(ROOT, "studio", "songs")
        for sid in ("edyn", "hyper-techno-2", "happy-epic", "city-bgm"):
            p = os.path.join(d, sid, "analysis.json")
            if not os.path.exists(p):
                continue
            with open(p, encoding="utf-8") as f:
                a = json.load(f)
            cats = {l["category"] for l in a["lanes"]}
            self.assertIn("Bass", cats, sid)
            self.assertTrue(cats & {"Kick", "Snare", "Hat"}, sid)
            self.assertTrue(os.path.exists(os.path.join(d, sid, "song.js")), sid)
            self.assertEqual(a["format"], ANALYSIS_FORMAT)
            for ln in a["lanes"]:
                if not ln.get("residual"):
                    self.assertTrue(os.path.exists(os.path.join(d, sid, ln["audio"])), (sid, ln["id"]))


if __name__ == "__main__":
    unittest.main()
