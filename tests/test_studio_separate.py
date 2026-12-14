"""Pulling one sound out of a mix (rockshiny_studio/separate.py): STFT round trip,
harmonic / percussive separation, multi-pitch tracking, comb isolation."""
import math
import unittest

import numpy as np

import helpers  # noqa: F401  (the package on the path)
from rockshiny_studio import extract_timbre, tone
from rockshiny_studio import separate as SEP

SR = 44100
ADSR = dict(attack=0.01, decay=0.2, sustain=0.8, release=0.2)


def note(f0, amps, dur=2.0, seed=1):
    return tone(SR, dur, f0, amps, ADSR, dur - 0.3, onset=0.05, seed=seed, gain=0.5)


class Stft(unittest.TestCase):
    def test_perfect_reconstruction(self):
        x = np.random.default_rng(0).normal(0, 0.3, SR)
        for n_fft, hop in ((4096, 1024), (8192, 1024), (2048, 512), (1024, 256)):
            with self.subTest(n_fft=n_fft):
                y = SEP.istft(SEP.stft(x, n_fft, hop), n_fft, hop, len(x))
                self.assertLess(float(np.max(np.abs(y - x))), 1e-5)

    def test_median_filter_matches_numpy(self):
        M = np.random.default_rng(1).random((60, 40)).astype(np.float32)
        saved = SEP._scipy_median
        try:
            SEP._scipy_median = None                         # the numpy fallback
            a0, a1 = SEP.median_filter(M, 7, 0), SEP.median_filter(M, 5, 1)
        finally:
            SEP._scipy_median = saved
        P = np.pad(M, ((3, 3), (0, 0)), mode="symmetric")     # (scipy's "reflect": the edge repeated)
        want = np.median(np.lib.stride_tricks.sliding_window_view(P, 7, axis=0), axis=-1)
        np.testing.assert_allclose(a0, want, atol=1e-6)
        if saved is not None:                                 # scipy agrees
            np.testing.assert_allclose(SEP.median_filter(M, 7, 0), want, atol=1e-6)
            np.testing.assert_allclose(SEP.median_filter(M, 5, 1), a1, atol=1e-6)


class Hpss(unittest.TestCase):
    def test_a_tone_and_clicks_part_ways(self):
        t = note(220.0, [1, 0.5, 0.3])
        clicks = np.zeros_like(t)
        rng = np.random.default_rng(2)
        for k in range(1, 8):                                # short broadband hits
            i = int(k * 0.25 * SR)
            clicks[i:i + 200] += rng.normal(0, 0.5, 200) * np.exp(-np.arange(200) / 40)
        X = SEP.stft(t + clicks, 4096, 1024)
        H, P = SEP.hpss_masks(np.abs(X))
        np.testing.assert_allclose(H + P, 1.0, atol=1e-6)        # every bin split in full
        yh = SEP.istft(X * H, 4096, 1024, len(t))
        yp = SEP.istft(X * P, 4096, 1024, len(t))
        corr = lambda a, b: float(a @ b / (np.linalg.norm(a) * np.linalg.norm(b)))   # noqa: E731
        self.assertGreater(corr(yh, t), 0.95)                # the tone went to the harmonic part
        self.assertGreater(corr(yp, clicks), 0.6)            # the clicks to the percussive part
        self.assertLess(corr(yp, t), 0.3)


class Pitch(unittest.TestCase):
    def test_two_notes_at_once(self):
        # (not an octave or a twelfth apart: a partial of one would be the other's fundamental)
        x = note(110.0, [1, 0.6, 0.4, 0.3, 0.2], seed=3) + note(370.0, [1, 0, 0.4, 0, 0.2], seed=4)
        n_fft = 8192
        M = np.abs(SEP.stft(x, n_fft, 1024))
        f0, sal, comb = SEP.pitch_tracks(M, SR, n_fft, voices=3)
        mid = slice(10, M.shape[0] - 20)                      # the notes are on
        found = lambda f: np.mean(np.any(np.abs(1200 * np.log2(f0[mid] / f)) < 30, axis=1))   # noqa: E731
        self.assertGreater(found(110.0), 0.95)
        self.assertGreater(found(370.0), 0.95)
        band = SEP.band_energy(M, SR, n_fft, 0.8 * 110.0)
        self.assertEqual(band.shape, (M.shape[0],))

    def test_refine_f0_and_stiffness(self):
        B = 2e-4
        x = tone(SR, 1.0, 100.0, [1 / h for h in range(1, 21)], dict(attack=0.0, decay=0.0, sustain=1.0, release=0.0), 2.0,
                 inharmonicity=B)
        spec = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        f, b = SEP.refine_f0(spec, SR / len(x), 100.4)
        self.assertAlmostEqual(f, 100.0, delta=0.05)
        self.assertAlmostEqual(b / B, 1.0, delta=0.1)


class Comb(unittest.TestCase):
    def test_one_note_out_of_two(self):
        amps = [1.0, 0.5, 0.33, 0.25, 0.2, 0.17]
        a, b = note(196.0, amps, seed=5), note(311.1, [1, 0.8, 0.6, 0.4], seed=6)
        X = SEP.stft(a + b, 4096, 1024)
        y = SEP.comb_isolate(X, SR, 4096, 1024, 196.0)
        t = extract_timbre(y, sr=SR)
        self.assertLess(abs(1200 * math.log2(t["pitch"]["f0"] / 196.0)), 2)
        for h, want in enumerate(amps, 1):
            self.assertLess(abs(20 * math.log10(t["harmonics"]["amp"][h - 1] / want)), 1.0, f"partial {h}")
        # the other note is gone: its fundamental is 40 dB down
        F = np.abs(np.fft.rfft(y * np.hanning(len(y))))
        fq = np.fft.rfftfreq(len(y), 1 / SR)
        at = lambda f: F[np.argmin(np.abs(fq - f))]           # noqa: E731
        self.assertLess(20 * math.log10(at(311.1) / at(196.0)), -40)


if __name__ == "__main__":
    unittest.main()
