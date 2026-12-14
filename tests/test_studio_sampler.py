"""Sampler presets (rockshiny_studio/sampler.py): samples trimmed and looped, zones, MP3
samples, the reference sampler (what the page plays), kits, packs."""
import base64
import json
import math
import os
import shutil
import unittest

import numpy as np

from helpers import tmpdir
from rockshiny_studio import sampler as SM
from rockshiny_studio.timbre import extract_timbre

HAS_FFMPEG = bool(shutil.which("ffmpeg"))
SR = 44100


def tone(f0, dur=2.0, attack=0.01, decay=None, amps=(1, 0.5, 0.3, 0.2), sr=SR):
    t = np.arange(int(dur * sr)) / sr
    x = sum(a * np.sin(2 * np.pi * (k + 1) * f0 * t) for k, a in enumerate(amps))
    env = np.clip(t / attack, 0, 1) * (np.exp(-t / decay) if decay else 1.0)
    return 0.5 * x * env


def pitch(y, sr=SR):
    return extract_timbre(np.asarray(y, dtype=np.float32), sr=sr, name="x")["pitch"]["midi"]


class Samples(unittest.TestCase):
    def test_trim(self):
        x = np.concatenate([np.zeros(SR // 2), tone(220, 1.0), np.zeros(SR)])
        y = SM.trim(x, SR)
        self.assertAlmostEqual(float(np.max(np.abs(y))), 0.9, places=3)
        self.assertLess(len(y), 1.1 * SR)                                   # the silences cut off
        self.assertGreater(len(y), 0.95 * SR)
        self.assertLess(abs(y[0]), 1e-3)                                     # no click at the cut
        self.assertLess(abs(y[-1]), 1e-3)

    def test_loop_is_seamless(self):
        x = tone(220.0, 2.0)
        pts, y = SM.find_loop(x, SR, 220.0)
        s, e = pts
        self.assertGreater(s, 0.5 * SR)
        self.assertGreater(e - s, 0.2 * SR)
        # the loop's length is whole periods: jumping from e back to s continues the wave
        per = SR / 220.0
        self.assertLess(abs((e - s) / per - round((e - s) / per)), 0.02)
        jump = np.concatenate([y[e - 200:e], y[s:s + 200]])
        self.assertLess(float(np.max(np.abs(np.diff(jump)))), 1.5 * float(np.max(np.abs(np.diff(y[s:s + 400])))))
        self.assertLess(abs(y[e] - y[s]), 1e-9)                      # a player interpolating past the end reads the start

    def test_zone_from_note_and_spread(self):
        z = SM.zone_from_note(tone(440 * 2 ** (0.25 / 12)), SR, 69.25, loop=True)
        self.assertEqual((z["root"], z["tune"]), (69, 25.0))
        self.assertTrue(z["loop"])
        zs = SM.spread_zones([dict(root=r) for r in (60, 48, 72)], lo=30, hi=90)
        self.assertEqual([(z["root"], z["lo"], z["hi"]) for z in zs], [(48, 30, 54), (60, 55, 66), (72, 67, 90)])
        self.assertEqual(SM.pick_zone(zs, 56)["root"], 60)
        self.assertEqual(SM.pick_zone(zs, 100)["root"], 72)

    def test_controls(self):
        c = SM.default_controls(attack=9, octave=1.6)
        self.assertEqual((c["attack"], c["octave"]), (4.0, 2))              # clipped; integers rounded
        with self.assertRaises(KeyError):
            SM.default_controls(nonsense=1)
        g = SM.adsr_gain(np.array([0.0, 0.5, 1.0, 1.5, 2.0]), dict(c, attack=0.0, decay=1.0, sustain=0.5, release=0.69), gate=1.0)
        self.assertAlmostEqual(g[0], 1.0)
        self.assertAlmostEqual(g[2], 0.5 + 0.5 * math.exp(-5), places=4)
        self.assertAlmostEqual(g[4] / g[2], 1e-6 ** (1.0 / 0.69), delta=1e-4)  # (-60 dB per release time)

    def test_samples_script_round_trip(self):
        path = os.path.join(tmpdir(), "s.js")
        with open(path, "w") as f:
            f.write(SM.samples_script("my-id", ["QUJD", "REVG"]))
        self.assertEqual(SM.read_samples_script(path), ("my-id", ["QUJD", "REVG"]))


@unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg (MP3 samples)")
class Sampler(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        zs = [SM.zone_from_note(tone(440 * 2 ** ((m - 69) / 12)), SR, m, loop=True) for m in (48, 60, 72)]
        cls.p = SM.sampler_preset("Test Tone", "Lead", SM.spread_zones(zs), family="Synths", controls=dict(release=0.2, reverb=0.0))
        cls.out = os.path.join(tmpdir(), "lib")
        SM.write_preset_files(cls.p, cls.out)
        cls.b64 = SM.preset_sample_data(cls.p, cls.out)
        cls.samples = SM.decode_samples(cls.b64)

    def test_files(self):
        p = SM.load_preset(os.path.join(self.out, "synths", "test-tone.json"))
        self.assertEqual((p["format"], p["engine"], p["sampler"]["count"]), ("rockshiny-preset/2", "sampler", 3))
        self.assertEqual(p["sampler"]["samples"], "samples/test-tone.js")
        self.assertEqual([z["sample"] for z in p["sampler"]["zones"]], [0, 1, 2])
        self.assertTrue(all(z["loop"] and z["len"] > z["loop"][1] for z in p["sampler"]["zones"]))
        self.assertTrue(base64.b64decode(self.b64[0])[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3"))

    def test_mp3_keeps_the_attack_in_place(self):
        y, sr = self.samples[1]
        on = int(np.argmax(np.abs(y) > 0.05))
        self.assertLess(on / sr, 0.012)                                       # the encoder's delay is trimmed

    def test_render_pitch_loop_release(self):
        for m in (55, 60, 67):
            y, sr = SM.render_sampler(self.p, midi=m, gate=1.5, samples=self.samples)
            self.assertLess(abs(pitch(y[: int(1.2 * sr)], sr) - m), 0.1, m)
        y, sr = SM.render_sampler(self.p, midi=60, gate=3.0, samples=self.samples)   # longer than the sample: looped
        seg = lambda a, b: float(np.sqrt(np.mean(y[int(a * sr):int(b * sr)] ** 2)))
        self.assertGreater(seg(2.5, 2.9), 0.6 * seg(0.5, 0.9))
        self.assertLess(seg(3.15, 3.25), 0.25 * seg(2.5, 2.9))                # released: -60 dB in 0.2 s
        p2 = dict(self.p, controls=dict(self.p["controls"], octave=1, tune=50))
        y, sr = SM.render_sampler(p2, midi=60, gate=1.0, samples=self.samples)
        self.assertLess(abs(pitch(y, sr) - 72.5), 0.1)

    def test_kit(self):
        kick = SM.trim(tone(60, 0.4, 0.001, 0.1), SR)
        kit = {"36": dict(name="Kick", audio=kick, sr=SR, gain=0.0), "35": dict(name="Kick", same_as="36", gain=0.0),
               "42": dict(name="Hat", audio=SM.trim(np.random.default_rng(1).normal(0, 0.3, SR // 5), SR), sr=SR, gain=-6.0, group="hat")}
        p = SM.sampler_preset("Test Kit", "Kick", [], family="Drums", kit=kit)
        b64 = SM.encode_preset_samples(p)
        self.assertEqual(len(b64), 2)                                          # the shared kick: once
        self.assertEqual((p["sampler"]["kit"]["35"]["sample"], p["sampler"]["kit"]["36"]["sample"]), (0, 0))
        self.assertTrue(p["sampler"]["oneShot"])
        s = SM.decode_samples(b64)
        y, _ = SM.render_sampler(p, midi=42, samples=s)
        y0, _ = SM.render_sampler(p, midi=36, samples=s)
        self.assertGreater(len(y0), 0.3 * SR)
        self.assertEqual(len(SM.render_sampler(p, midi=50, samples=s)[0]), 1)   # no drum on that key: silence

    def test_preset_json_is_clean(self):
        txt = SM.preset_json(dict(self.p, quality=float("nan")))
        self.assertNotIn("NaN", txt)
        self.assertNotIn("audio", json.loads(txt)["sampler"]["zones"][0])


if __name__ == "__main__":
    unittest.main()
