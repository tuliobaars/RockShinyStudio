"""The measured-timbre model (rockshiny_studio/synth.py): the ADSR envelope, harmonic
amplitudes at other pitches (formants), and additive rendering -- how a measurement is
played back to check it (the Studio page plays sampler presets: test_studio_sampler.py)."""
import math
import unittest

import numpy as np

import helpers  # noqa: F401  (the package on the path)
from rockshiny_studio.synth import (DEFAULT_RELEASE, LN1000, adsr_level, harmonic_amps, note_length,
                                    spectral_envelope, tone)

ADSR = dict(attack=0.02, decay=0.3, sustain=0.6, release=0.4)


class Envelope(unittest.TestCase):
    def level(self, t, gate=1.0, **kw):
        a = dict(ADSR, **kw)
        return float(adsr_level(t, a["attack"], a["decay"], a["sustain"], a["release"], gate))

    def test_phases(self):
        self.assertEqual(self.level(-0.1), 0.0)                                  # before the note
        self.assertAlmostEqual(self.level(0.01), 0.5)                            # linear attack
        self.assertAlmostEqual(self.level(0.02), 1.0)                            # the peak
        # decay: within 60 dB of the sustain level after `decay` s
        self.assertAlmostEqual(self.level(0.02 + 0.3), 0.6 + 0.4 / 1000)
        self.assertAlmostEqual(self.level(0.02 + 0.3 / LN1000), 0.6 + 0.4 / math.e)   # one time constant
        self.assertAlmostEqual(self.level(0.9), 0.6, places=6)                   # sustained
        # release: 60 dB down after `release` s, from the level at the gate
        self.assertAlmostEqual(self.level(1.0 + 0.4), 0.6 / 1000, places=6)
        self.assertAlmostEqual(self.level(1.0 + 0.2), 0.6 / math.sqrt(1000), places=6)

    def test_gate_during_the_attack(self):
        self.assertAlmostEqual(self.level(0.005, gate=0.005), 0.25)              # released from a quarter of the peak
        self.assertAlmostEqual(self.level(0.005 + 0.4, gate=0.005), 0.25 / 1000, places=6)

    def test_no_sustain_dies_away_while_held(self):
        self.assertAlmostEqual(self.level(0.02 + 2.0, gate=10, sustain=0, decay=2.0), 1 / 1000)

    def test_degenerate_times(self):
        self.assertEqual(self.level(0.0, attack=0), 1.0)                         # no attack: at the peak at once
        self.assertAlmostEqual(self.level(0.03, decay=0), 0.6)                   # no decay: at the sustain level
        self.assertEqual(self.level(1.001, release=0), 0.0)                      # no release: silent at the gate

    def test_vectorised(self):
        t = np.linspace(-0.1, 2, 50)
        v = adsr_level(t, **ADSR, gate=1.0)
        self.assertEqual(v.shape, t.shape)
        np.testing.assert_allclose(v, [self.level(x) for x in t])

    def test_note_length(self):
        self.assertAlmostEqual(note_length(ADSR, 1.0), 1.4)
        self.assertAlmostEqual(note_length(dict(ADSR, sustain=0, decay=2.0), 10.0), 2.02)   # the decay ends it
        self.assertAlmostEqual(note_length(dict(ADSR, release=None), 1.0), 1.0 + DEFAULT_RELEASE)


class Harmonics(unittest.TestCase):
    T = {"pitch": {"f0": 200.0, "inharmonicity": 0.0},
         "harmonics": {"n": list(range(1, 9)), "freq": [200.0 * h for h in range(1, 9)],
                       "amp": [1.0, 0.5, 0.0, 0.8, 0.25, 0.2, 0.1, 0.05]}}

    def test_same_pitch_is_identity(self):
        for formants in (True, False):
            np.testing.assert_allclose(harmonic_amps(self.T, 200.0, formants=formants), self.T["harmonics"]["amp"])

    def test_without_formants_partials_keep_their_levels(self):
        np.testing.assert_allclose(harmonic_amps(self.T, 523.0, formants=False), self.T["harmonics"]["amp"])

    def test_with_formants_the_envelope_stays_put(self):
        up = harmonic_amps(self.T, 400.0)                 # an octave up: partial h sits where 2h was
        env = spectral_envelope(self.T["harmonics"], [400.0 * h for h in range(1, 9)])
        for h in (1, 2):                                  # (partial 3 is absent at the source: stays absent)
            self.assertAlmostEqual(up[h - 1], env[h - 1] * self.T["harmonics"]["amp"][h - 1] /
                                   float(spectral_envelope(self.T["harmonics"], [200.0 * h])[0]))
        self.assertEqual(up[2], 0.0)                      # absent partials stay absent
        self.assertAlmostEqual(float(spectral_envelope(self.T["harmonics"], [800.0])[0]), 0.8)   # through the partials
        self.assertAlmostEqual(float(spectral_envelope(self.T["harmonics"], [50.0])[0]), 1.0)    # flat below

    def test_roll_off_above_the_partials(self):
        e = spectral_envelope(self.T["harmonics"], [1600.0, 3200.0, 6400.0])
        self.assertTrue(e[0] > e[1] > e[2] > 0)
        slope = 20 * math.log10(e[2] / e[1])              # dB per octave, bounded
        self.assertGreaterEqual(slope, -48.0 - 1e-9)
        self.assertLessEqual(slope, 0.0)

    def test_partials_above_the_limit_are_silent(self):
        a = harmonic_amps(self.T, 3000.0, formants=False, max_freq=10000.0)
        self.assertEqual(list(a[3:]), [0.0] * 5)          # 4 x 3000 Hz and up
        self.assertGreater(a[0], 0)


class Rendering(unittest.TestCase):
    def test_rms_does_not_depend_on_the_partials(self):
        adsr = dict(attack=0.0, decay=0.0, sustain=1.0, release=0.0)
        for amps in ([1.0], [1.0, 0.5, 0.3], [0.2] * 10):
            x = tone(44100, 1.0, 220.0, amps, adsr, gate=2.0, gain=0.5)
            self.assertAlmostEqual(float(np.sqrt(np.mean(x[4410:-4410] ** 2))), 0.5 / math.sqrt(2), places=3)

    def test_partials_at_their_frequencies(self):
        adsr = dict(attack=0.0, decay=0.0, sustain=1.0, release=0.0)
        B = 4e-4
        x = tone(44100, 2.0, 100.0, [1.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 1.0], adsr, gate=3.0, inharmonicity=B)
        X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        f = np.fft.rfftfreq(len(x), 1 / 44100)
        hi = f > 500
        self.assertAlmostEqual(float(f[hi][np.argmax(X[hi])]), 10 * 100 * math.sqrt(1 + B * 100), delta=0.6)

    def test_seeded_and_noise_level(self):
        adsr = dict(attack=0.01, decay=0.1, sustain=0.5, release=0.1)
        a = tone(8000, 0.5, 300.0, [1, 0.5], adsr, 0.3, seed=3)
        np.testing.assert_array_equal(a, tone(8000, 0.5, 300.0, [1, 0.5], adsr, 0.3, seed=3))
        self.assertFalse(np.array_equal(a, tone(8000, 0.5, 300.0, [1, 0.5], adsr, 0.3, seed=4)))
        n = tone(8000, 2.0, 300.0, [1.0], dict(adsr, sustain=0.0, decay=0.001), 0.0, noise=-20, seed=1)
        self.assertAlmostEqual(20 * math.log10(np.sqrt(np.mean(n[8000:] ** 2)) / (0.5 / math.sqrt(2))), -20, delta=0.3)


if __name__ == "__main__":
    unittest.main()
