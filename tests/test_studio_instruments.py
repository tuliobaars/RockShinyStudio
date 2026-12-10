"""A mix taken apart (rockshiny_studio/instruments.py), against a synthetic song
whose every instrument is known (fixtures.make_song: a bass line, a lead with a
solo intro, a drum machine), and on the real songs of studio/songs/ (MP3) when they are there.

What the extraction promises on the synthetic song:
  bass    found, its partials within 1.5 dB of the truth (the first six)
  lead    found in its solo, odd partials only (the even ones absent), within 2.5 dB
  kick    its pitch glide: start within 10 %, end within 8 %, time constant within 30 %
  snare, hat   found; the hat's energy above 5 kHz
  no phantom notes (a partial of a louder note taken for a note)
"""
import math
import os
import shutil
import tempfile
import unittest

import numpy as np

from helpers import ROOT, tmpdir
from rockshiny_studio import extract_timbre, read_wav, write_wav
from rockshiny_studio import instruments as INS
from rockshiny_studio.fixtures import SONG_TRUTH, _drum_kick, make_song

SONGS = os.path.join(ROOT, "studio", "songs")
_found = None


def found():
    global _found
    if _found is None:
        path, _truth = make_song(tmpdir())
        _found = INS.extract_instruments(path)
    return _found


def db(a, b):
    return 20 * math.log10(max(a, 1e-9) / max(b, 1e-9))


class SyntheticSong(unittest.TestCase):
    def by(self, cat):
        return [i for i in found() if i.category == cat]

    def test_the_bass(self):
        basses = self.by("Bass")
        self.assertTrue(basses)
        b = basses[0]
        truth = SONG_TRUTH["bass"]
        self.assertTrue(any(abs(1200 * math.log2(b.timbre["pitch"]["f0"] / f)) < 15 for f in truth["notes"]))
        errs = [db(g, w) for g, w in zip(b.timbre["harmonics"]["amp"][:6], truth["amps"][:6])]
        self.assertLess(max(map(abs, errs)), 1.5, [round(e, 2) for e in errs])
        self.assertEqual(b.kind, "note")

    def test_the_lead_from_its_solo(self):
        leads = [i for i in found() if i.category in ("Lead", "Pad", "Keys", "Pluck")]
        self.assertTrue(leads)
        ld = leads[0]
        self.assertLess(ld.start, 2.0)                        # the solo intro: the cleanest
        amp = ld.timbre["harmonics"]["amp"]
        truth = SONG_TRUTH["lead"]["amps"]
        for h in range(1, 10):
            if truth[h - 1] == 0:
                self.assertLess(amp[h - 1], 0.02, f"partial {h} should be absent")
            else:
                self.assertLess(abs(db(amp[h - 1], truth[h - 1])), 2.5, f"partial {h}")
        self.assertGreater(ld.timbre["features"]["oddEven"], 20)

    def test_the_drums(self):
        kicks, snares, hats = self.by("Kick"), self.by("Snare"), self.by("Hat")
        self.assertEqual((len(kicks), len(snares), len(hats)), (1, 1, 1))
        g, T = kicks[0].timbre["sweep"], SONG_TRUTH["kick"]
        self.assertLess(abs(g["from"] / T["from"] - 1), 0.10, g)
        self.assertLess(abs(g["to"] / T["to"] - 1), 0.08, g)
        self.assertLess(abs(g["time"] / T["time"] - 1), 0.30, g)
        self.assertAlmostEqual(kicks[0].timbre["pitch"]["f0"], g["to"])
        self.assertGreater(kicks[0].info["consistency"], 0.9)
        self.assertLess(kicks[0].timbre["adsr"]["attack"], 0.006)      # a kick starts at once
        self.assertGreater(hats[0].timbre["features"]["centroid"], 5000)
        self.assertIsNone(hats[0].timbre["pitch"])
        self.assertIsNone(snares[0].timbre["pitch"])
        self.assertEqual(hats[0].timbre["noise"]["level"], 0.0)        # a drum is all noise layer

    def test_no_phantoms(self):
        real = [f for f in SONG_TRUTH["bass"]["notes"] + SONG_TRUTH["lead"]["notes"]]
        for i in found():
            p = i.timbre.get("pitch")
            if i.kind == "note":
                self.assertTrue(any(abs(1200 * math.log2(p["f0"] / f)) < 30 for f in real), f"{i} is no note of the song")

    def test_names_scores_order(self):
        f = found()
        self.assertEqual([i.score for i in f], sorted([i.score for i in f], reverse=True))
        for i in f:
            self.assertTrue(i.name.startswith(i.category))
            self.assertIn(i.category, INS.CATEGORIES)


class Pieces(unittest.TestCase):
    def test_kick_glide_alone(self):
        x = np.concatenate([np.zeros(441), _drum_kick(44100, np.random.default_rng(0))])
        g = INS.kick_glide(x, 44100)
        T = SONG_TRUTH["kick"]
        self.assertLess(abs(g["from"] / T["from"] - 1), 0.05)
        self.assertLess(abs(g["to"] / T["to"] - 1), 0.05)
        self.assertLess(abs(g["time"] / T["time"] - 1), 0.2)
        self.assertIsNone(INS.kick_glide(np.random.default_rng(1).normal(0, 0.1, 20000), 44100))   # noise: no glide

    def test_categories(self):
        t = lambda **k: {"adsr": dict({"attack": 0.01, "decay": 0.3, "sustain": 0.7, "release": 0.2, "sustained": True}, **k.get("a", {})),   # noqa: E731
                         "pitch": dict({"f0": 440.0, "inharmonicity": 0.0, "spread": 0.0}, **k.get("p", {})), "features": k.get("f", {"hnr": 40})}
        self.assertEqual(INS.categorise(t(p={"f0": 60.0})), "Bass")
        self.assertEqual(INS.categorise(t(a={"attack": 0.5})), "Pad")
        self.assertEqual(INS.categorise(t(a={"sustain": 0.0, "sustained": False, "decay": 0.4})), "Pluck")
        self.assertEqual(INS.categorise(t(a={"sustain": 0.0, "sustained": False, "decay": 3.0})), "Keys")
        self.assertEqual(INS.categorise(t(p={"spread": 20.0}, f={"hnr": 15})), "Voice")
        self.assertEqual(INS.categorise(t(p={"inharmonicity": 8e-4})), "Keys")          # a stiff string, even sustained
        self.assertEqual(INS.categorise(t()), "Lead")
        self.assertEqual(INS.categorise(t(), "hit", "Hat"), "Hat")

    def test_stray_partial_left_out(self):
        t = {"harmonics": {"n": list(range(1, 9)), "amp": [0.5, 0.3, 0.2, 0.1, 0.05, 0.02, 1.0, 0.01], "db": []}, "warnings": []}
        out = INS._drop_stray_partials(t)
        self.assertEqual(out["harmonics"]["amp"][6], 0.0)
        self.assertEqual(max(out["harmonics"]["amp"]), 1.0)
        self.assertTrue(out["warnings"])
        clean = {"harmonics": {"amp": [1.0, 0.5, 0.3, 0.2, 0.1]}}
        self.assertIs(INS._drop_stray_partials(clean), clean)

    def test_band_onsets(self):
        sr = 22050
        x = np.zeros(sr * 4)
        for k in range(8):
            i = int((0.25 + k * 0.5) * sr)
            x[i:i + 400] += np.random.default_rng(k).normal(0, 0.5, 400) * np.exp(-np.arange(400) / 80)
        ons = INS.band_onsets(x, sr, 1000, 8000, keep=1.0)
        got = [o["t"] for o in ons]
        self.assertEqual(len(got), 8)
        for k, t in enumerate(got):
            self.assertLess(abs(t - (0.25 + k * 0.5)), 0.02)


@unittest.skipUnless(os.path.exists(os.path.join(SONGS, "happy-epic.mp3")) and shutil.which("ffmpeg"), "needs studio/songs/ and FFmpeg")
class RealSongs(unittest.TestCase):
    """The songs of studio/songs/ (MP3, decoded by FFmpeg): a part of one, taken apart."""

    def excerpt(self, name, a, b):
        from rockshiny_studio.audio_io import load_audio
        x, sr = load_audio(os.path.join(SONGS, name), start=a, end=b)
        p = os.path.join(tmpdir(), f"{name}-{a}-{b}.wav")
        write_wav(p, x, sr)
        return p

    def test_happy_epic_intro_lead(self):
        # 0-8 s: a synth alone, holding C5 (523 Hz)
        found = INS.extract_instruments(self.excerpt("happy-epic.mp3", 0.0, 8.0))
        notes = [i for i in found if i.kind == "note"]
        self.assertTrue(notes)
        self.assertLess(abs(1200 * math.log2(notes[0].timbre["pitch"]["f0"] / 523.25)), 50)
        self.assertGreater(notes[0].info["share"], 0.9)                   # it plays alone

    def test_edyn_drums(self):
        found = INS.extract_instruments(self.excerpt("edyn.mp3", 20.0, 50.0))
        kinds = {i.category for i in found if i.kind == "hit"}
        self.assertIn("Kick", kinds)
        kick = [i for i in found if i.category == "Kick"][0]
        self.assertIn("sweep", kick.timbre)
        self.assertLess(kick.timbre["sweep"]["to"], kick.timbre["sweep"]["from"])
        self.assertTrue(any(i.category == "Bass" for i in found))


if __name__ == "__main__":
    unittest.main()
