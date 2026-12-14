"""Presets (rockshiny_studio/presets.py) and what the synth does with their controls
(synth.py render_preset): every control checked by measuring what comes out."""
import json
import math
import os
import re
import tempfile
import unittest

import numpy as np

from helpers import cents, db, fixture, timbre
from rockshiny_studio import extract_timbre
from rockshiny_studio.presets import CONTROLS, FORMAT, default_controls, preset_from_timbre, preset_json, write_library
from rockshiny_studio.synth import partial_levels, render_preset, shaped_noise

SR = 44100


def preset(name="organ-A3", **controls):
    p = preset_from_timbre(timbre(name), name, "Keys")
    p["controls"].update(controls)
    return p


def measure(p, **kw):
    return extract_timbre(render_preset(p, sr=SR, **kw), sr=SR)


class Defaults(unittest.TestCase):
    def test_controls_start_at_the_measurement(self):
        t = timbre("organ-A3")
        c = default_controls(t)
        a = t["adsr"]
        self.assertAlmostEqual(c["attack"], a["attack"])
        self.assertAlmostEqual(c["decay"], a["decay"])
        self.assertAlmostEqual(c["sustain"], a["sustain"])
        self.assertAlmostEqual(c["release"], a["release"])
        self.assertEqual(c["partials"], 12)                        # the last partial present
        self.assertEqual(c["partialDb"], [0.0] * 40)
        self.assertAlmostEqual(c["root"], round(t["pitch"]["midi"], 2))
        self.assertAlmostEqual(c["gate"], round(a["gate"], 4))
        self.assertEqual((c["brightness"], c["hollow"], c["vibrato"], c["unison"], c["octave"], c["volume"]), (0.0, 0.0, 0.0, 1, 0, 0.0))
        self.assertAlmostEqual(c["noise"], t["noise"]["level"], places=5)
        self.assertEqual(c["sweep"], 0.0)
        self.assertTrue(c["formants"])
        for k, v in c.items():                                    # every knob within its range
            if k in CONTROLS:
                self.assertTrue(CONTROLS[k][2] <= v <= CONTROLS[k][3], (k, v))

    def test_a_drum(self):
        c = default_controls(timbre("noise-burst"))
        self.assertEqual((c["noise"], c["partials"], c["root"]), (0.0, 1, 60.0))

    def test_a_kick_with_a_glide(self):
        t = dict(timbre("organ-A3"), pitch=None, harmonics={"n": [], "freq": [], "amp": [], "db": []},
                 sweep={"from": 120.0, "to": 45.0, "time": 0.03})
        p = preset_from_timbre(t, "Kick", "Kick")
        self.assertAlmostEqual(p["timbre"]["pitch"]["f0"], 45.0)
        self.assertAlmostEqual(p["controls"]["sweep"], 12 * math.log2(120 / 45.0))
        self.assertAlmostEqual(p["controls"]["sweepTime"], 0.03)

    def test_noise_cap_for_notes_out_of_a_mix(self):
        t = dict(timbre("voice-C4"))
        p = preset_from_timbre(t, "Voice", "Voice", noise_cap=-30.0)
        self.assertLessEqual(p["controls"]["noise"], min(-30.0, t["noise"]["level"] - 12))
        self.assertAlmostEqual(p["timbre"]["noise"]["level"], t["noise"]["level"])   # the measurement is kept


class Files(unittest.TestCase):
    def test_json_and_library(self):
        ps = [preset_from_timbre(timbre(n), f"My {n}", cat, tags=["t"], quality=0.5,
                                 source={"song": "S", "file": "songs/s.wav", "start": 1.0, "end": 2.0})
              for n, cat in (("organ-A3", "Keys"), ("pluck-A2", "Pluck"), ("noise-burst", "Snare"))]
        ps.append(preset_from_timbre(timbre("pad-C4"), "My organ-A3", "Keys"))          # same id: made unique
        d = json.loads(preset_json(ps[0]))
        self.assertEqual(d["format"], FORMAT)
        self.assertEqual(d["timbre"]["format"], "rockshiny-timbre/1")
        out = tempfile.mkdtemp()
        os.makedirs(os.path.join(out, "old"))
        with open(os.path.join(out, "old", "gone.json"), "w") as f:                    # from an earlier build
            f.write("{}")
        files = write_library(ps, out, songs=[{"title": "S"}])
        self.assertEqual(sorted(files), ["keys/my-organ-a3-2.json", "keys/my-organ-a3.json", "pluck/my-pluck-a2.json",
                                         "snare/my-noise-burst.json"])
        self.assertFalse(os.path.exists(os.path.join(out, "old", "gone.json")))
        with open(os.path.join(out, "index.json")) as f:
            idx = json.load(f)
        self.assertEqual([e["id"] for e in idx["presets"]], ["my-organ-a3", "my-pluck-a2", "my-noise-burst", "my-organ-a3-2"])
        with open(os.path.join(out, "catalog.js")) as f:
            js = f.read()
        m = re.search(r"window\.RS_PRESETS = (\[.*?\]);\n", js, re.S)
        cat = json.loads(m.group(1))
        self.assertEqual(len(cat), 4)
        self.assertEqual(cat[1]["timbre"]["pitch"]["note"], "A2")
        self.assertIn('window.RS_SONGS = [{"title": "S"}];', js)
        self.assertNotIn("</script", js)


class Controls(unittest.TestCase):
    """render_preset() with one control changed -> the measured result changes as it should."""

    def test_as_measured(self):
        for n in ("organ-A3", "clarinet-D3", "pluck-A2"):
            with self.subTest(n):
                p = preset_from_timbre(timbre(n), n, "Keys")
                t1, t2 = p["timbre"], measure(p)
                self.assertLess(abs(cents(t2["pitch"]["f0"], t1["pitch"]["f0"])), 0.5)
                for a1, a2 in zip(t1["harmonics"]["amp"], t2["harmonics"]["amp"]):
                    if a1 > 1e-2:
                        self.assertLess(abs(db(a2) - db(a1)), 0.5)

    def test_envelope(self):
        t = measure(preset(attack=0.2, decay=0.6, sustain=0.3, release=0.5, gate=1.5))
        a = t["adsr"]
        self.assertLess(abs(a["attack"] / 0.2 - 1), 0.1)
        self.assertLess(abs(a["decay"] / 0.6 - 1), 0.1)
        self.assertLess(abs(a["sustain"] - 0.3), 0.03)
        self.assertLess(abs(a["release"] / 0.5 - 1), 0.12)

    def test_brightness_hollow_partials_edits(self):
        base = partial_levels(timbre("organ-A3"), 220.0, default_controls(timbre("organ-A3")))
        c = default_controls(timbre("organ-A3"))
        b = partial_levels(timbre("organ-A3"), 220.0, dict(c, brightness=6.0))
        self.assertAlmostEqual(db(b[3]) - db(base[3]), 12.0, places=6)            # partial 4 = 2 octaves: +12 dB
        hl = partial_levels(timbre("organ-A3"), 220.0, dict(c, hollow=20.0))
        self.assertAlmostEqual(db(hl[1]) - db(base[1]), -20.0, places=6)
        self.assertAlmostEqual(hl[2], base[2])
        pt = partial_levels(timbre("organ-A3"), 220.0, dict(c, partials=3))
        self.assertEqual(int((pt > 0).sum()), 3)
        ed = partial_levels(timbre("organ-A3"), 220.0, dict(c, partialDb=[0, 0, 6.0]))
        self.assertAlmostEqual(db(ed[2]) - db(base[2]), 6.0, places=6)
        # and as heard
        t = measure(preset(hollow=40.0))
        self.assertGreater(t["features"]["oddEven"], 30)
        t = measure(preset(brightness=-12.0))
        self.assertLess(t["features"]["brightness"], timbre("organ-A3")["features"]["brightness"] - 1)

    def test_pitch_controls(self):
        t = measure(preset(octave=1))
        self.assertLess(abs(cents(t["pitch"]["f0"], 440.0)), 1)
        x = render_preset(preset(vibrato=40.0, rate=5.0, gate=1.5), sr=SR)
        self.assertGreater(extract_timbre(x, sr=SR)["pitch"]["spread"], 15)
        t = measure(preset(unison=3, detune=15.0))
        self.assertLess(abs(cents(t["pitch"]["f0"], 220.0)), 3)                     # centred
        # a pitch drop: 12 semitones at the note-on, back within a few time constants
        x = render_preset(preset(sweep=12.0, sweepTime=0.05, attack=0.002), sr=SR, onset=0.1)
        early = extract_timbre(x[int(0.1 * SR):int(0.16 * SR)], sr=SR, fmin=100, fmax=1000)
        self.assertGreater(early["pitch"]["f0"], 250)
        late = extract_timbre(x[int(0.6 * SR):int(1.0 * SR)], sr=SR, fmin=100, fmax=1000)
        self.assertLess(abs(cents(late["pitch"]["f0"], 220.0)), 5)

    def test_volume_and_noise(self):
        a = render_preset(preset(), sr=SR)
        b = render_preset(preset(volume=-6.0), sr=SR)
        self.assertAlmostEqual(db(np.sqrt(np.mean(b ** 2))) - db(np.sqrt(np.mean(a ** 2))), -6.0, places=3)
        t = measure(preset(noise=-10.0))
        self.assertLess(t["features"]["hnr"], 20)
        self.assertLess(abs(t["noise"]["level"] - (-10.0)), 4.0)

    def test_noise_decay(self):
        p = preset(noise=0.0, noiseDecay=0.05, partials=1)
        x = render_preset(p, sr=SR, onset=0.1)
        hp = np.fft.irfft(np.fft.rfft(x) * (np.fft.rfftfreq(len(x), 1 / SR) > 2000), n=len(x))
        e = lambda a, b: float(np.mean(hp[int(a * SR):int(b * SR)] ** 2))    # noqa: E731
        self.assertLess(db(math.sqrt(e(0.4, 0.5))) - db(math.sqrt(e(0.13, 0.15))), -30)   # the noise is gone, the tone is not

    def test_drums_are_transposed(self):
        p = preset_from_timbre(timbre("noise-burst"), "Burst", "Snare")
        lo = extract_timbre(render_preset(p, midi=48, sr=SR), sr=SR)
        hi = extract_timbre(render_preset(p, midi=60, sr=SR), sr=SR)
        self.assertGreater(hi["features"]["centroid"] / lo["features"]["centroid"], 1.5)   # an octave up: brighter

    def test_shaped_noise(self):
        t = timbre("noise-burst")
        x = shaped_noise(t["noise"]["f"], t["noise"]["db"], SR * 2, SR, seed=3)
        self.assertAlmostEqual(float(np.sqrt(np.mean(x * x))), 1.0, places=6)
        from rockshiny_studio.timbre import noise_bands
        X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        got, _ = noise_bands(X * X, SR / len(x), SR)
        want = np.array(t["noise"]["db"])
        ok = (want > -60) & (np.array(t["noise"]["f"]) > 60) & (np.array(t["noise"]["f"]) < 16000)
        self.assertLess(float(np.max(np.abs(got[ok] - want[ok]))), 2.5)     # (narrow low bands of a random signal jitter +-1 dB)


if __name__ == "__main__":
    unittest.main()
