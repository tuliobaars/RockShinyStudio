"""Timbre extraction (rockshiny_studio/timbre.py) against synthetic
WAV fixtures whose timbre is known exactly (fixtures.py): pitch, harmonics (FFT),
ADSR envelope, warnings and errors, regions of a longer file, the JSON payload,
and extract -> render -> extract.

Tolerances (what the analysis promises; the measured errors are far smaller on
most fixtures -- see the numbers in each assertion's message):
  pitch        0.5 cent on steady notes; 10 cents with vibrato + drift (voice)
  partials     0.5 dB on clean notes (all partials present), 1 dB with vibrato
               and -30 dB noise (voice, first 12); partials absent from the sound
               (clarinet's even ones, the pluck's multiples of 5) read as absent
  attack       15 %, or 2 ms, or half a period (an attack shorter than one cycle
               is not well defined)
  decay        8 % (no decay when the sustain is ~1); sustain 0.03; release 12 %
  gate, onset  15 ms / 6 ms
"""
import json
import math
import os
import unittest

import numpy as np

from helpers import cents, db, fixture, timbre, tmpdir
from rockshiny_studio import FORMAT, TimbreError, extract_timbre, file_md5, render, to_json, write_wav
from rockshiny_studio.fixtures import FIXTURES

PITCHED = ["organ-A3", "clarinet-D3", "pluck-A2", "bass-E1", "voice-C4", "pad-C4", "chip-A6"]
CLEAN = ["organ-A3", "clarinet-D3", "pluck-A2", "bass-E1", "pad-C4"]       # no noise, no vibrato, 16 bits or better


class Pitch(unittest.TestCase):
    def test_f0_and_note(self):
        for name in PITCHED:
            with self.subTest(name):
                t, truth = timbre(name), fixture(name)[1]
                p = t["pitch"]
                err = cents(p["f0"], truth["f0"])
                self.assertLess(abs(err), 10.0 if name == "voice-C4" else 0.5, f"{err:+.3f} cents")
                self.assertEqual(round(p["midi"]), round(truth["midi"]))
                self.assertAlmostEqual(p["cents"], 100 * (p["midi"] - round(p["midi"])))
                self.assertGreater(p["confidence"], 0.9)
        self.assertEqual(timbre("organ-A3")["pitch"]["note"], "A3")
        self.assertEqual(timbre("bass-E1")["pitch"]["note"], "E1")
        self.assertEqual(timbre("chip-A6")["pitch"]["note"], "A6")

    def test_inharmonicity(self):
        B = timbre("pluck-A2")["pitch"]["inharmonicity"]
        self.assertAlmostEqual(B / FIXTURES["pluck-A2"]["B"], 1.0, delta=0.05, msg=f"B = {B:.3e}")
        for name in ["organ-A3", "clarinet-D3", "bass-E1", "pad-C4", "voice-C4"]:
            self.assertEqual(timbre(name)["pitch"]["inharmonicity"], 0.0, name)

    def test_pitch_range_is_honoured(self):
        t = extract_timbre(fixture("organ-A3")[0], fmin=30, fmax=150)           # 220 Hz is out of range
        self.assertTrue(t["pitch"] is None or abs(cents(t["pitch"]["f0"], 110.0)) < 50)   # nothing, or the sub-octave
        with self.assertRaises(ValueError):
            extract_timbre(fixture("organ-A3")[0], fmin=500, fmax=400)


class Harmonics(unittest.TestCase):
    def compare(self, name, upto, tol):
        t, truth = timbre(name), fixture(name)[1]
        got = t["harmonics"]["amp"]
        want = truth["amps"]
        errs = []
        for h in range(1, min(upto, len(want)) + 1):
            w, g = want[h - 1], got[h - 1]
            if w == 0:
                continue
            self.assertGreater(g, 0, f"{name}: partial {h} missing")
            errs.append(db(g) - db(w))
        worst = max(abs(e) for e in errs)
        self.assertLess(worst, tol, f"{name}: worst partial {worst:.2f} dB off ({[round(e, 2) for e in errs]})")

    def test_levels_of_clean_notes(self):
        for name in CLEAN:
            with self.subTest(name):
                self.compare(name, 40, 0.5)

    def test_levels_with_vibrato_and_noise(self):
        self.compare("voice-C4", 12, 1.0)

    def test_levels_in_8_bits(self):
        self.compare("chip-A6", 6, 0.5)
        amp = timbre("chip-A6")["harmonics"]["amp"]
        for h in (2, 4, 6):                       # quantisation distortion only: far below the partials
            self.assertLess(amp[h - 1], 10 ** (-30 / 20), f"partial {h}")

    def test_absent_partials_are_absent(self):
        for name in ["clarinet-D3", "pluck-A2"]:
            with self.subTest(name):
                t, truth = timbre(name), fixture(name)[1]
                absent = [h for h, a in enumerate(truth["amps"], 1) if a == 0]
                self.assertTrue(absent)
                for h in absent:
                    self.assertEqual(t["harmonics"]["amp"][h - 1], 0.0, f"partial {h}")
                    self.assertIsNone(t["harmonics"]["db"][h - 1])

    def test_absent_partials_in_noise(self):
        """Noise fills every bin: a partial is only present well above it (here: odd ones only)."""
        from rockshiny_studio import tone
        amps = [(1.0 / h if h % 2 else 0.0) for h in range(1, 12)]
        x = tone(44100, 1.5, 196.0, amps, dict(attack=0.03, decay=0.1, sustain=0.9, release=0.2), 1.1,
                 onset=0.1, noise=-40, seed=5)
        t = extract_timbre(x, sr=44100)
        got = t["harmonics"]["amp"]
        for h in range(1, 12):
            if h % 2:
                self.assertLess(abs(db(got[h - 1]) - db(amps[h - 1])), 1.0, f"partial {h}")
            else:
                self.assertEqual(got[h - 1], 0.0, f"partial {h} should be absent, is {db(got[h - 1]):.1f} dB")

    def test_partial_frequencies(self):
        t = timbre("pluck-A2")
        f0, B = t["pitch"]["f0"], FIXTURES["pluck-A2"]["B"]
        for n, f, a in zip(t["harmonics"]["n"], t["harmonics"]["freq"], t["harmonics"]["amp"]):
            if a > 0:                              # stiff string: sharp upstairs, as measured
                self.assertLess(abs(cents(f, n * 110.0 * math.sqrt(1 + B * n * n))), 1.0, f"partial {n}")
        self.assertAlmostEqual(f0, 110.0, delta=0.01)

    def test_columns_and_limits(self):
        t = extract_timbre(fixture("organ-A3")[0], max_harmonics=8)
        h = t["harmonics"]
        self.assertEqual(h["n"], list(range(1, 9)))
        self.assertTrue(len(h["freq"]) == len(h["amp"]) == len(h["db"]) == 8)
        self.assertEqual(max(h["amp"]), 1.0)      # re the strongest
        bass = timbre("bass-E1")                  # 22.05 kHz: no partial above Nyquist
        self.assertLess(max(bass["harmonics"]["freq"]), 11025)


class Envelope(unittest.TestCase):
    def check(self, name, t=None, onset_shift=0.0):
        t = t or timbre(name)
        truth = fixture(name)[1]
        a, w = t["adsr"], truth["adsr"]
        period = 1.0 / truth["f0"]
        msg = f"{name}: " + ", ".join(f"{k} {a[k]:.4f}/{w[k]:.4f}" for k in ("attack", "decay", "sustain", "release"))
        self.assertLess(abs(a["attack"] - w["attack"]), max(0.15 * w["attack"], 0.002, 0.5 * period), msg)
        self.assertLess(abs(a["onset"] - (truth["onset"] + onset_shift)), 0.006, msg)
        self.assertEqual(a["sustained"], truth["sustained"], msg)
        if w["sustain"] >= 0.97:
            self.assertEqual(a["decay"], 0.0, msg)
        else:
            self.assertLess(abs(a["decay"] / w["decay"] - 1), 0.08, msg)
        self.assertLess(abs(a["sustain"] - w["sustain"]), 0.03, msg)
        if truth["sustained"]:
            self.assertTrue(a["releaseMeasured"], msg)
            self.assertLess(abs(a["release"] / w["release"] - 1), 0.12, msg)
            self.assertLess(abs(a["gate"] - truth["gate"]), 0.015, msg)
        return a

    def test_every_pitched_fixture(self):
        for name in PITCHED:
            with self.subTest(name):
                self.check(name)

    def test_plucked_has_no_sustain_and_no_measurable_release(self):
        a = self.check("pluck-A2")
        self.assertFalse(a["releaseMeasured"])
        self.assertTrue(a["complete"])             # it died away inside the file
        self.assertAlmostEqual(a["gate"], a["attack"] + a["decay"])

    def test_unpitched_sound_still_has_an_envelope(self):
        t = timbre("noise-burst")
        a, w = t["adsr"], fixture("noise-burst")[1]["adsr"]
        self.assertIsNone(t["pitch"])
        self.assertEqual(t["harmonics"]["n"], [])
        self.assertTrue(any("No pitch" in x for x in t["warnings"]))
        self.assertLess(abs(a["attack"] - w["attack"]), 0.004)
        self.assertLess(abs(a["sustain"] - w["sustain"]), 0.06)          # (noise: the envelope itself fluctuates)
        self.assertLess(abs(a["decay"] / w["decay"] - 1), 0.15)
        self.assertLess(abs(a["release"] / w["release"] - 1), 0.15)
        self.assertGreater(t["features"]["centroid"], 3000)             # white noise: bright

    def test_cut_sound_is_flagged(self):
        path, truth = fixture("organ-A3")
        t = extract_timbre(path, start=0.6, end=1.0)                     # in the middle of the sustain
        self.assertTrue(t["adsr"]["cutStart"])
        self.assertFalse(t["adsr"]["complete"])
        self.assertFalse(t["adsr"]["releaseMeasured"])
        self.assertTrue(any("attack may be cut" in w for w in t["warnings"]))
        self.assertTrue(any("release is estimated" in w for w in t["warnings"]))
        self.assertLess(abs(cents(t["pitch"]["f0"], 220.0)), 0.5)       # the partials are fine
        self.assertLess(abs(db(t["harmonics"]["amp"][1]) - db(0.5)), 0.5)


class Regions(unittest.TestCase):
    def test_each_note_of_a_longer_file(self):
        path, truth = fixture("song-3-notes")
        for note in truth["notes"]:
            with self.subTest(note["name"]):
                t = extract_timbre(path, start=note["start"], end=note["end"])
                self.assertEqual(t["region"], {"start": note["start"], "end": note["end"], "whole": False})
                self.assertLess(abs(cents(t["pitch"]["f0"], note["f0"])), 10.0)
                self.assertLess(abs(t["adsr"]["onset"] - (note["start"] + note["onset"])), 0.006)   # in the file's time
                self.assertEqual(t["adsr"]["sustained"], note["sustained"])
                self.assertFalse([w for w in t["warnings"] if "notes" in w])
                w0, w1 = t["analysis"]["window"]
                self.assertTrue(note["start"] <= w0 < w1 <= note["end"])
                env = t["envelope"]
                self.assertGreaterEqual(env["t0"], note["start"])
                self.assertLessEqual(env["t0"] + env["dt"] * (len(env["a"]) - 1), note["end"] + 1e-9)

    def test_several_notes_are_flagged(self):
        t = extract_timbre(fixture("song-3-notes")[0])
        w = [x for x in t["warnings"] if "holds 3 notes" in x]
        self.assertEqual(len(w), 1, t["warnings"])
        self.assertTrue(t["region"]["whole"])

    def test_long_files_are_analysed_over_a_part(self):
        p = os.path.join(tmpdir(), "long.wav")
        x = np.zeros(8000 * 30)
        x[8000:16000] = 0.3 * np.sin(2 * np.pi * 200 * np.arange(8000) / 8000)
        write_wav(p, x, 8000)
        t = extract_timbre(p, max_seconds=20)
        self.assertEqual((t["region"]["start"], t["region"]["end"]), (0.0, 20.0))
        self.assertTrue(any("30 s long" in w for w in t["warnings"]))
        self.assertAlmostEqual(t["source"]["duration"], 30.0)
        self.assertAlmostEqual(len(t["wave"]["min"]) * t["wave"]["dt"], 30.0)     # the overview: the whole file
        t = extract_timbre(p, start=0.5, end=2.5)                                  # a region: no warning
        self.assertFalse(any("long" in w for w in t["warnings"]))


class Errors(unittest.TestCase):
    def test_silence(self):
        with self.assertRaisesRegex(TimbreError, "no sound"):
            extract_timbre(fixture("silence")[0])

    def test_too_short(self):
        with self.assertRaisesRegex(TimbreError, "too short"):
            extract_timbre(fixture("organ-A3")[0], start=1.0, end=1.01)

    def test_clipping_is_flagged(self):
        p = os.path.join(tmpdir(), "clipped.wav")
        x, sr = np.clip(3.0 * np.sin(2 * np.pi * 330 * np.arange(22050) / 22050), -1, 1), 22050
        write_wav(p, x, sr)
        t = extract_timbre(p)
        self.assertTrue(any("clips" in w for w in t["warnings"]))
        self.assertGreater(t["harmonics"]["amp"][2], 0.1)              # a clipped sine has odd partials

    def test_samples_need_a_rate(self):
        with self.assertRaises(ValueError):
            extract_timbre(np.zeros(100))


class Payload(unittest.TestCase):
    def test_json(self):
        t = timbre("clarinet-D3")
        text = to_json(t)
        d = json.loads(text, parse_constant=lambda c: self.fail(f"{c} in the JSON"))
        self.assertEqual(d["format"], FORMAT)
        self.assertEqual(d["key"], file_md5(fixture("clarinet-D3")[0]))
        self.assertEqual(d["name"], "clarinet-D3.wav")
        self.assertEqual(d["source"], {"file": "clarinet-D3.wav", "sampleRate": 48000, "channels": 2, "bits": 24,
                                       "encoding": "pcm", "duration": 2.2, "frames": 105600})
        for k in ("pitch", "harmonics", "adsr", "envelope", "spectrum", "features", "wave", "analysis", "warnings"):
            self.assertIn(k, d)
        self.assertEqual(len(d["spectrum"]["f"]), len(d["spectrum"]["db"]))
        self.assertEqual(len(d["wave"]["min"]), len(d["wave"]["max"]))
        self.assertTrue(all(x == round(x, 1) for x in d["spectrum"]["db"]))
        self.assertTrue(all(0 <= x <= 1.0001 for x in d["envelope"]["a"]))
        self.assertLess(len(text), 60000)                               # a few tens of kB
        self.assertEqual(text, to_json(extract_timbre(fixture("clarinet-D3")[0])))   # deterministic
        pretty = json.loads(to_json(t, pretty=True, audio={"src": "x.wav"}))
        self.assertEqual(pretty["audio"], {"src": "x.wav"})

    def test_features(self):
        f = timbre("clarinet-D3")["features"]
        self.assertEqual(f["oddEven"], 60.0)                           # no even partials at all
        self.assertGreater(f["hnr"], 40)
        self.assertLess(timbre("voice-C4")["features"]["hnr"], timbre("organ-A3")["features"]["hnr"])   # noise: lower
        # brightness: the centroid in partials; a 1/h spectrum of 12 partials balances near 3.9 f0
        amps = np.array([1 / h for h in range(1, 13)])
        want = float(np.sum(np.arange(1, 13) * amps) / np.sum(amps))
        self.assertAlmostEqual(timbre("organ-A3")["features"]["brightness"], want, delta=0.02)
        self.assertEqual(timbre("organ-A3")["features"]["partials"], 12)

    def test_samples_in_memory(self):
        path, _ = fixture("organ-A3")
        from rockshiny_studio import read_wav
        x, info = read_wav(path)
        a = extract_timbre(x, sr=info["sampleRate"], name="organ")
        b = timbre("organ-A3")
        self.assertEqual(a["name"], "organ")
        self.assertAlmostEqual(a["pitch"]["f0"], b["pitch"]["f0"], places=6)
        np.testing.assert_allclose(a["harmonics"]["amp"], b["harmonics"]["amp"], atol=1e-9)


class RoundTrip(unittest.TestCase):
    """extract -> render (the reference synth) -> extract gives the timbre back."""

    def test_same_note(self):
        for name in ["organ-A3", "clarinet-D3", "pluck-A2", "voice-C4"]:
            with self.subTest(name):
                t1 = timbre(name)
                sr = t1["source"]["sampleRate"]
                x = render(t1, sr=sr, onset=0.2)
                t2 = extract_timbre(x, sr=sr)
                self.assertLess(abs(cents(t2["pitch"]["f0"], t1["pitch"]["f0"])), 0.5)
                for a1, a2 in zip(t1["harmonics"]["amp"], t2["harmonics"]["amp"]):
                    if a1 > 1e-3:
                        self.assertLess(abs(db(a2) - db(a1)), 0.5)
                for k, tol in (("attack", 0.003), ("sustain", 0.03)):
                    self.assertLess(abs(t2["adsr"][k] - t1["adsr"][k]), tol, k)
                if t1["adsr"]["decay"] > 0:
                    self.assertLess(abs(t2["adsr"]["decay"] / t1["adsr"]["decay"] - 1), 0.08)
                self.assertAlmostEqual(t2["pitch"]["inharmonicity"], t1["pitch"]["inharmonicity"], delta=1e-5)

    def test_other_notes(self):
        t1 = timbre("organ-A3")
        for midi, formants in ((64, False), (52, False), (64, True)):
            with self.subTest(midi=midi, formants=formants):
                x = render(t1, midi=midi, formants=formants, sr=44100)
                t2 = extract_timbre(x, sr=44100)
                self.assertLess(abs(t2["pitch"]["midi"] - midi), 0.01)
                a1, a2 = np.array(t1["harmonics"]["amp"][:12]), np.array(t2["harmonics"]["amp"][:12])
                if not formants:                                  # the same partial pattern, transposed
                    np.testing.assert_allclose(20 * np.log10(a2), 20 * np.log10(a1), atol=0.5)
                else:                                             # the envelope stays put: a higher note is duller
                    self.assertLess(t2["features"]["brightness"], t1["features"]["brightness"])


if __name__ == "__main__":
    unittest.main()
