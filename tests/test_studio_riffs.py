"""Riffs and licks (rockshiny_studio/riffs.py, riff_library.py): the grid notation, the
standard library (every riff playable: its instrument in the library, its notes in its bars,
a drum riff's notes on pieces its kit has), the beat of a song, and the riffs found in a song
(the pattern a lane repeats most, even when detection misses or adds a note here and there)."""
import json
import os
import unittest

import numpy as np

from helpers import tmpdir
from rockshiny_studio import riffs as R
from rockshiny_studio.riff_library import LIBRARY, arp, chord, drums, grid, midi, prog

SR = 44100


class Notation(unittest.TestCase):
    def test_notes(self):
        self.assertEqual(midi("C4"), 60)
        self.assertEqual(midi("F#2"), 42)
        self.assertEqual(midi("Bb1"), 34)
        n = grid("E2 - - . ^G2 . C3+E3 _A2")
        self.assertEqual(n, [[0.0, 0.75, 40, 0.8], [1.0, 0.25, 43, 1.0], [1.5, 0.25, 48, 0.8], [1.5, 0.25, 52, 0.8], [1.75, 0.25, 45, 0.5]])
        self.assertEqual(grid("A1 - A2 -", steps_per_beat=2), [[0.0, 1.0, 33, 0.8], [1.0, 1.0, 45, 0.8]])

    def test_drums(self):
        d = drums({"kick": "x...X...", "snare": "....g..."})
        self.assertEqual(d, [[0.0, 0.25, 36, 0.8], [1.0, 0.25, 36, 1.0], [1.0, 0.25, 38, 0.35]])

    def test_chords(self):
        self.assertEqual(chord("Am", 4), [69, 72, 76])
        self.assertEqual(chord("G7", 3), [55, 59, 62, 65])
        self.assertEqual(chord("Cmaj7", 4, inversion=1), [64, 67, 71, 72])
        self.assertEqual(chord("G/B", 4), [59, 67, 71, 74])
        p = prog(["C", "F"], "x-.x")
        self.assertEqual(len(p), 12)
        self.assertEqual(p[0], [0.0, 0.5, 60, 0.8])
        a = arp(["C"], [0, 1, 2, 3])
        self.assertEqual([n[2] for n in a], [60, 64, 67, 72])


class Library(unittest.TestCase):
    def test_every_riff_plays(self):
        from rockshiny_studio.stdlib import CATALOGUE, KITS
        from rockshiny_studio.stdlib_extra import KITS2
        lib = LIBRARY()
        self.assertGreaterEqual(len(lib), 80)
        cats = {r["category"] for r in lib}
        self.assertTrue({"Drums", "Bass", "Guitar", "Keys", "Synth", "Strings", "Brass", "Woodwinds", "Lead", "World"} <= cats, cats)
        self.assertGreaterEqual(sum(r["category"] == "Drums" for r in lib), 20)
        ids = set()
        for r in lib:
            self.assertNotIn(r["id"], ids)
            ids.add(r["id"])
            self.assertEqual(r["format"], R.RIFF_FORMAT)
            self.assertIn(r["preset"], CATALOGUE, r["id"])
            self.assertTrue(r["notes"], r["id"])
            self.assertTrue(40 <= r["bpm"] <= 200, r["id"])
            for b, ln, m, v in r["notes"]:
                self.assertTrue(0 <= b < r["bars"] * r["beats"] and ln > 0 and b + ln <= r["bars"] * r["beats"] + 1e-6, (r["id"], b, ln))
                self.assertTrue(0 <= m <= 127 and 0 < v <= 1, r["id"])
            spec = CATALOGUE[r["preset"]]
            if spec[5] == "kit":
                keys = (KITS.get(spec[6]) or KITS2[spec[6]])
                missing = {n[2] for n in r["notes"]} - set(keys)
                self.assertFalse(missing, (r["id"], missing))                   # drums on pieces its kit has
            else:
                lo, hi = spec[3]
                ms = [n[2] for n in r["notes"]]
                self.assertTrue(lo - 12 <= min(ms) and max(ms) <= hi + 12, (r["id"], min(ms), max(ms), spec[3]))   # in the instrument's range


def click_track(bpm, seconds, downbeat_at=0.0, accents=True):
    x = np.zeros(int(seconds * SR))
    spb = 60.0 / bpm
    k = 0
    t = downbeat_at
    rng = np.random.default_rng(1)
    while t < seconds - 0.1:
        i = int(t * SR)
        n = int(0.08 * SR)
        tt = np.arange(n) / SR
        if k % 4 == 0 and accents:                                     # a kick on the one
            x[i:i + n] += 0.8 * np.sin(2 * np.pi * 60 * tt) * np.exp(-tt / 0.05)
        x[i:i + n] += 0.3 * rng.standard_normal(n) * np.exp(-tt / 0.01)
        t += spb
        k += 1
    return x


class Beat(unittest.TestCase):
    def test_tempo_and_downbeat(self):
        for bpm, down in ((128.0, 0.3), (96.0, 0.1)):
            got = R.tempo_of(click_track(bpm, 20.0, down), SR)
            self.assertAlmostEqual(got["bpm"], bpm, delta=0.6)
            spb = 60.0 / got["bpm"]
            d = (got["downbeat"] - down) / (4 * spb)
            self.assertLess(abs(d - round(d)) * 4 * spb, 0.03, got)


class SongRiffs(unittest.TestCase):
    def pattern_lane(self, tempo, bars=12, miss=0.1, extra=0.1):
        rng = np.random.default_rng(7)
        spb = 60.0 / tempo["bpm"]
        pat = [(0, 36), (6, 36), (8, 43), (12, 41), (14, 43)]              # 16ths in a bar, midi
        t, m = [], []
        for b in range(bars):
            for st, mm in pat:
                if rng.random() < miss:
                    continue
                t.append(tempo["downbeat"] + (b * 16 + st) * spb / 4 + rng.normal(0, 0.005))
                m.append(mm)
            if rng.random() < extra:
                t.append(tempo["downbeat"] + (b * 16 + 10) * spb / 4)
                m.append(48)
        o = np.argsort(t)
        return dict(id="bass", name="Bass", kind="notes", category="Bass", preset="x-bass",
                    notes=dict(t=[t[i] for i in o], d=[spb / 2] * len(t), m=[float(m[i]) for i in o], v=[0.8] * len(t))), pat

    def test_most_repeated_bar(self):
        tempo = dict(bpm=100.0, downbeat=0.42, beat0=0.42)
        lane, pat = self.pattern_lane(tempo)
        notes, bars, reps, _ = R.lane_riff(lane, tempo)
        self.assertEqual(bars, 1)
        self.assertGreaterEqual(reps, 6)
        self.assertEqual(sorted((int(n[0] * 4), n[2]) for n in notes), sorted(pat))
        pay = dict(song=dict(id="s", title="S", genre="Funk"), tempo=tempo, lanes=[lane])
        got = R.song_riffs(pay, tmpdir())
        self.assertEqual(len(got["riffs"]), 1)
        r = got["riffs"][0]
        self.assertEqual((r["category"], r["preset"], r["bpm"], r["bars"]), ("Bass", "x-bass", 100.0, 1))
        self.assertEqual(r["source"]["song"], "S")
        with open(os.path.join(tmpdir(), "riffs.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["riffs"][0]["id"], "s-bass")

    def test_catalogue(self):
        d = os.path.join(tmpdir(), "riffcat")
        os.makedirs(os.path.join(d, "songs", "s"), exist_ok=True)
        with open(os.path.join(d, "songs", "s", "riffs.json"), "w", encoding="utf-8") as f:
            json.dump(dict(riffs=[dict(id="s-bass", name="S Bass", notes=[[0, 1, 36, 0.8]])]), f)
        riffs = R.write_riff_catalog(d)
        with open(os.path.join(d, "riffs", "catalog.js"), encoding="utf-8") as f:
            txt = f.read()
        j = json.loads(txt[txt.index("{"):txt.rindex("}") + 1])
        self.assertEqual(len(j["riffs"]), len(riffs))
        self.assertEqual(j["riffs"][-1]["id"], "s-bass")


if __name__ == "__main__":
    unittest.main()
