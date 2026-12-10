"""Stems that add up to the song (rockshiny_studio/stems.py): the numpy engine partitions the
mix exactly, drums share out by band and hit, claims of two lanes are shared by loudness; the
Demucs engine's plumbing (with a small, untrained model when PyTorch is here: its stems plus
what it leaves out are the mix); and the gold test -- a song taken apart, written as the page
reads it, its lanes decoded and added to the rest ("other": the song less the lanes) is the
song, and the MP3s hardly leave anything of a lane in the rest."""
import math
import os
import shutil
import unittest

import numpy as np

from helpers import tmpdir
from rockshiny_studio import stems as ST

HAS_FFMPEG = bool(shutil.which("ffmpeg"))
try:
    import torch  # noqa: F401
    HAS_TORCH = True
except Exception:                                                           # noqa: BLE001
    HAS_TORCH = False

SR = 48000


def song(seconds=6.0):
    t = np.arange(int(SR * seconds)) / SR
    bass = 0.3 * np.sin(2 * np.pi * 55 * t) * (t % 1 < 0.8)
    lead = 0.2 * sum(np.sin(2 * np.pi * 440 * h * t) / h for h in range(1, 6)) * ((t % 2) > 1)
    kick = np.zeros_like(t)
    for o in np.arange(0, seconds, 0.5):
        i, n = int(o * SR), int(0.2 * SR)
        tt = np.arange(min(n, len(t) - i)) / SR
        kick[i:i + len(tt)] += 0.6 * np.sin(2 * np.pi * (50 + 100 * np.exp(-tt / 0.03)) * tt) * np.exp(-tt / 0.08)
    hat = np.zeros_like(t)
    rng = np.random.default_rng(3)
    for o in np.arange(0.25, seconds, 0.5):
        i, n = int(o * SR), int(0.05 * SR)
        hat[i:i + n] += 0.1 * rng.standard_normal(n) * np.exp(-np.arange(n) / (0.01 * SR))
    hat = np.convolve(hat, [1, -1], mode="same")
    lanes = {"bass": [dict(start=s, end=s + 0.8, f0=55.0, midi=33.0) for s in range(int(seconds))],
             "lead": [dict(start=s + 1.0, end=s + 2.0, f0=440.0, midi=69.0) for s in range(0, int(seconds), 2)]}
    drums = {"Kick": [dict(t=o) for o in np.arange(0, seconds, 0.5)], "Hat": [dict(t=o) for o in np.arange(0.25, seconds, 0.5)]}
    parts = dict(bass=bass, lead=lead, kick=kick, hat=hat)
    return parts, lanes, drums


def lowpass(x, sr, fc):
    X = np.fft.rfft(np.asarray(x, dtype=np.float64))
    X[np.fft.rfftfreq(len(x), 1 / sr) > fc] = 0
    return np.fft.irfft(X, len(x))


def share(src, lanes, drums):
    """Where a source ends up: its energy in each stem (of the source alone)."""
    x = np.stack([src, src], axis=1).astype(np.float32)
    st = ST.separate(x, SR, engine="dsp", lanes=lanes, drums=drums)
    tot = float(np.sum(x.astype(np.float64) ** 2))
    return {k: float(np.sum(v.astype(np.float64) ** 2)) / tot for k, v in st.stems.items()}, st


class Partition(unittest.TestCase):
    def test_dsp_stems_add_up_to_the_mix(self):
        parts, lanes, drums = song()
        x = np.stack([sum(parts.values()), 0.7 * parts["bass"] + parts["lead"] + parts["kick"] + 0.5 * parts["hat"]], axis=1).astype(np.float32)
        st = ST.separate(x, SR, engine="dsp", lanes=lanes, drums=drums)
        self.assertEqual(st.engine, "dsp")
        self.assertEqual(set(st.stems), {"Kick", "Hat", "percussion", "bass", "lead", "other"})
        for v in st.stems.values():
            self.assertEqual(v.shape, x.shape)
        self.assertLess(ST.exactness(x, st.stems.values()), -100)                 # to float precision

    def test_each_source_mostly_in_its_stem(self):
        parts, lanes, drums = song()
        got, _ = share(parts["bass"], lanes, drums)
        self.assertGreater(got["bass"], 0.9, got)
        got, _ = share(parts["lead"], lanes, drums)
        self.assertGreater(got["lead"], 0.7, got)                                # (its partials are the bass's 8th, 16th ... too)
        self.assertLess(got["bass"], 0.05, got)
        got, _ = share(parts["kick"], lanes, drums)
        self.assertGreater(got["Kick"], got["lead"] + got["other"], got)
        got, _ = share(parts["hat"], lanes, drums)
        self.assertGreater(got["Hat"], 0.5, got)

    def test_split_drums_partitions_a_drum_stem(self):
        parts, _, drums = song()
        x = np.stack([parts["kick"] + parts["hat"]] * 2, axis=1).astype(np.float32)
        out = ST.split_drums(x, SR, drums)
        self.assertEqual(set(out), {"Kick", "Hat", "rest"})
        self.assertLess(ST.exactness(x, out.values()), -100)
        k = float(np.sum(out["Kick"][:, 0] ** 2)) / float(np.sum(parts["kick"] ** 2))
        self.assertGreater(k, 0.5)

    def test_comb_claims(self):
        times = np.arange(0, 2, 0.05)
        C, P = ST.comb_weights(2049, SR / 4096, [dict(start=0.5, end=1.0, f0=200.0, midi=55.0)], times, strength=True)
        k = int(round(400 / (SR / 4096)))
        self.assertAlmostEqual(float(C[np.searchsorted(times, 0.7), k]), 1.0, places=3)   # its 2nd harmonic, while it sounds
        self.assertEqual(float(C[np.searchsorted(times, 0.2), k]), 0.0)                    # not before
        self.assertLess(float(C[np.searchsorted(times, 1.5), k]), 0.05)                    # dying away after
        self.assertLess(float(C[np.searchsorted(times, 0.7), int(round(300 / (SR / 4096)))]), 0.01)   # not between harmonics
        self.assertGreater(float(P[np.searchsorted(times, 0.7), int(round(200 / (SR / 4096)))]),
                           float(P[np.searchsorted(times, 0.7), k]))               # louder claim on the fundamental

    def test_auto_falls_back_without_demucs(self):
        parts, lanes, drums = song(3.0)
        x = np.stack([parts["bass"], parts["bass"]], axis=1).astype(np.float32)
        old = os.environ.get("ROCKSHINY_DEMUCS_REPO")
        os.environ["ROCKSHINY_DEMUCS_REPO"] = os.path.join(tmpdir(), "no-such-model-folder")
        try:
            ok, why = ST.demucs_available()
            self.assertFalse(ok)
            self.assertTrue(why)
            st = ST.separate(x, SR, engine="auto", lanes=lanes, drums=drums)
            self.assertEqual(st.engine, "dsp")
        finally:
            if old is None:
                del os.environ["ROCKSHINY_DEMUCS_REPO"]
            else:
                os.environ["ROCKSHINY_DEMUCS_REPO"] = old


@unittest.skipUnless(HAS_TORCH, "needs PyTorch")
class DemucsPlumbing(unittest.TestCase):
    def test_auto_never_waits_on_a_download(self):
        """With PyTorch but without the model's weights on the machine, "auto" is not Demucs (it
        would download them): it says why and takes the numpy engine."""
        saved = {k: os.environ.get(k) for k in ("TORCH_HOME", "HF_HOME", "ROCKSHINY_DEMUCS_REPO")}
        os.environ["TORCH_HOME"] = os.path.join(tmpdir(), "torch-home")
        os.environ["HF_HOME"] = os.path.join(tmpdir(), "hf-home")
        os.environ["ROCKSHINY_DEMUCS_REPO"] = os.path.join(tmpdir(), "empty-models")      # (no weights there)
        os.makedirs(os.environ["ROCKSHINY_DEMUCS_REPO"], exist_ok=True)
        try:
            ok, why = ST.demucs_available()
            self.assertFalse(ok)
            self.assertIn("weights", why)
            self.assertTrue(ST.demucs_available(download=True)[0])
            self.assertIsNone(ST.demucs_weights())
            fake = os.path.join(os.environ["TORCH_HOME"], "hub", "checkpoints")
            os.makedirs(fake, exist_ok=True)
            open(os.path.join(fake, "5c90dfd2-34c22ccb.th"), "w").close()          # (as Demucs downloads them)
            self.assertEqual(ST.demucs_weights(), fake)
        finally:
            for k, v in saved.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    def test_stems_plus_leftovers_are_the_mix(self):
        """An untrained HTDemucs (the pretrained weights are a download): its six stems, resampled
        back, with what it leaves out added to "other", are the mix."""
        import sys
        from fractions import Fraction
        ST._demucs_modules()
        from demucs.htdemucs import HTDemucs
        torch.manual_seed(0)
        m = HTDemucs(sources=list(ST.DEMUCS_SOURCES), channels=8, segment=Fraction(4, 1))
        m.eval()
        parts, _, _ = song(5.0)
        x = np.stack([parts["bass"] + parts["lead"], parts["bass"] + 0.5 * parts["lead"]], axis=1).astype(np.float32)
        stems = ST.separate_demucs(x, SR, model_obj=m)
        self.assertEqual(set(stems), set(ST.DEMUCS_SOURCES))
        for v in stems.values():
            self.assertEqual(v.shape, x.shape)
        self.assertLess(ST.exactness(x, stems.values()), -100)
        self.assertIn("demucs", sys.modules)


@unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
class GoldTest(unittest.TestCase):
    """A song taken apart and written as the page reads it: muting the original and playing every
    lane is the song."""

    @classmethod
    def setUpClass(cls):
        from rockshiny_studio.decompose import decompose
        from rockshiny_studio.fixtures import make_song
        cls.path, _ = make_song(os.path.join(tmpdir(), "gold"))
        cls.a = decompose(cls.path, song=dict(title="Gold", id="gold"), engine="dsp")
        cls.float_stems = {l.id: l.audio.copy() for l in cls.a.lanes if l.audio is not None}
        cls.out = os.path.join(tmpdir(), "gold-out")
        cls.pay = cls.a.write(os.path.join(cls.out, "gold"), presets_dir=os.path.join(cls.out, "presets"))

    def test_float_stems_are_exact(self):
        self.assertLess(ST.exactness(self.a.mix, self.float_stems.values()), -100)

    def test_lanes_decoded_add_up_to_the_song(self):
        from rockshiny_studio.audio_io import decode_bytes, load_audio
        from rockshiny_studio.decompose import read_stem_script
        x, sr = load_audio(self.path)
        d = os.path.join(self.out, "gold")
        total = np.zeros_like(x, dtype=np.float64)
        for ln in self.pay["lanes"]:
            if ln["residual"]:
                self.assertIsNone(ln["audio"])                              # "other": worked out by the page
                continue
            key, lane, data = read_stem_script(os.path.join(d, ln["audio"]))
            self.assertEqual((key, lane), (self.pay["stems"]["key"], ln["id"]))
            y, _ = decode_bytes(data, ".mp3", sr=sr)
            y = y[:len(x)] if len(y) >= len(x) else np.pad(y, ((0, len(x) - len(y)), (0, 0)))
            if y.shape[1] != x.shape[1]:
                y = np.repeat(y[:, :1], x.shape[1], axis=1)
            ref = self.float_stems[ln["id"]]
            if float(np.sqrt(np.mean(ref ** 2))) > 1e-4:                     # in place (no delay) and close to the stem
                c = [float(np.sum(y[:, 0] * np.roll(ref[:, 0], k))) for k in (-2, -1, 0, 1, 2)]
                self.assertEqual(int(np.argmax(c)) - 2, 0, ln["id"])
                top = min(7000.0, 0.4 * ln["stem"]["rate"])                      # (a lane keeps what its rate holds: the
                a, b = lowpass(ref[:, 0], sr, top), lowpass(y[:, 0], sr, top)     # rest stays in "other")
                snr = 10 * math.log10(np.sum(a ** 2) / max(np.sum((b - a) ** 2), 1e-20))
                noisy = ln["category"] in ("Snare", "Hat", "Percussion")          # (a perceptual codec keeps noise's colour, not its waveform)
                self.assertGreater(snr, 3.0 if noisy else 6.0, (ln["id"], top))
            total += y
        other = x - total                                                      # what the page plays as "other"
        self.assertLess(ST.exactness(x, [total, other]), -100)               # all the lanes: the song, exactly
        float_other = self.float_stems["other"]
        lvl = lambda v: 10 * math.log10(float(np.mean(np.asarray(v, np.float64) ** 2)) + 1e-20)   # noqa: E731
        self.assertLess(lvl(other) - lvl(float_other), 8.0)                  # the MP3s left little of the lanes in it
        self.assertEqual(self.pay["stems"]["residual"], "other")
        got = [l for l in self.pay["lanes"] if l["id"] == "other"][0]
        self.assertAlmostEqual(got["level"], round(lvl(other) - lvl(x), 1), delta=0.6)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(HAS_TORCH and HAS_FFMPEG, "needs PyTorch and FFmpeg")
class DemucsDecompose(unittest.TestCase):
    def test_a_song_taken_apart_with_demucs(self):
        """decompose(engine="demucs") end to end, with an untrained model standing in for the
        pretrained one: a lane per stem (the drums shared into kick / snare / hat / percussion),
        "other" last, the stems adding up to the song; written as the page reads it."""
        from fractions import Fraction
        from rockshiny_studio import decompose as D
        from rockshiny_studio.fixtures import make_song
        ST._demucs_modules()
        from demucs.htdemucs import HTDemucs
        torch.manual_seed(1)
        m = HTDemucs(sources=list(ST.DEMUCS_SOURCES), channels=8, segment=Fraction(4, 1))
        m.eval()
        path, _ = make_song(os.path.join(tmpdir(), "demucs-song"))
        saved = ST.load_demucs
        ST.load_demucs = lambda model=None, repo=None: m
        try:
            a = D.decompose(path, song=dict(title="Demucs Song", id="dm"), engine="demucs")
        finally:
            ST.load_demucs = saved
        self.assertTrue(a.engine.startswith("demucs"), a.engine)
        ids = [l.id for l in a.lanes]
        self.assertEqual(ids[-1], "other")
        self.assertTrue(set(ids) <= {"vocals", "bass", "guitar", "piano", "other", "kick", "snare", "hat", "percussion",
                                     "other-pad", "other-lead", "other-keys", "other-synth"}, ids)
        self.assertLess(ST.exactness(a.mix, [l.audio for l in a.lanes]), -100)
        pay = a.write(os.path.join(tmpdir(), "dm-out"), presets_dir=os.path.join(tmpdir(), "dm-presets"))
        self.assertTrue(pay["engine"].startswith("demucs"))
        self.assertEqual([l["id"] for l in pay["lanes"]][-1], "other")

    def test_other_stem_sub_separation(self):
        """Pitched instruments inside Demucs' "other" stem (e.g. strings/pad + synth lead) are
        pulled out into their own playable, preset-backed lanes while preserving exact sum == mix."""
        from rockshiny_studio import decompose as D
        sr = 44100
        dur = 10.0
        t = np.arange(int(sr * dur), dtype=np.float32) / sr
        # Sustained pad notes (1.4s each) in mid register + short bright lead notes (0.3s each) in upper register + light noise ambience
        pad = np.zeros_like(t)
        for k, f0 in enumerate([220.0, 261.63, 293.66, 261.63, 220.0, 246.94]):
            a, b = int((0.2 + k * 1.55) * sr), int((1.5 + k * 1.55) * sr)
            if b > len(t):
                break
            tt = np.arange(b - a, dtype=np.float32) / sr
            env = np.minimum(1.0, tt / 0.12) * np.minimum(1.0, (tt[-1] - tt) / 0.1)
            pad[a:b] += 0.25 * env * (np.sin(2 * np.pi * f0 * tt) + 0.4 * np.sin(4 * np.pi * f0 * tt) + 0.2 * np.sin(6 * np.pi * f0 * tt))
        lead = np.zeros_like(t)
        for k, f0 in enumerate([587.33, 659.25, 783.99, 659.25, 880.0, 783.99, 659.25, 587.33]):
            a, b = int((0.5 + k * 1.1) * sr), int((0.85 + k * 1.1) * sr)
            if b > len(t):
                break
            tt = np.arange(b - a, dtype=np.float32) / sr
            env = np.minimum(1.0, tt / 0.015) * np.exp(-tt / 0.25)
            lead[a:b] += 0.3 * env * sum(np.sin(2 * np.pi * f0 * h * tt) / h for h in range(1, 5))
        rng = np.random.default_rng(7)
        amb = 0.015 * rng.standard_normal(len(t)).astype(np.float32)
        y_other = np.stack([pad + lead + amb, pad + 0.8 * lead - amb], axis=1).astype(np.float32)
        lanes = D._split_other_lanes({"title": "PadLead", "id": "padlead"}, y_other, sr, y_other, min_notes=4)
        self.assertEqual(lanes[-1].id, "other")
        self.assertGreaterEqual(len(lanes), 2)
        extracted = [l for l in lanes if l.id != "other"]
        self.assertTrue(all(l.origin == "other" for l in extracted))
        self.assertTrue(any(l.preset is not None for l in extracted))
        self.assertLess(ST.exactness(y_other, [l.audio for l in lanes]), -100)
        prof = lanes[-1].profile
        self.assertIsNotNone(prof)
        self.assertEqual(prof["extracted"], [l.name for l in extracted])
        self.assertEqual(prof["lowPct"] + prof["midPct"] + prof["highPct"], 100)


@unittest.skipUnless(HAS_TORCH and HAS_FFMPEG and ST.demucs_weights("htdemucs_6s"), "needs PyTorch, FFmpeg and Demucs' weights (models/demucs/)")
class RealDemucs(unittest.TestCase):
    def test_the_real_model(self):
        """The pretrained htdemucs_6s on a short song (fast quality): six stems adding up to the song;
        the bass stem holds the bass line, not the lead; the stems are cached (a second run reads them)."""
        from rockshiny_studio.audio_io import load_audio
        from rockshiny_studio.wav import write_wav
        parts, _, _ = song(8.0)
        x = np.stack([parts["bass"] + parts["lead"] + parts["kick"], parts["bass"] + parts["lead"] + parts["kick"]], axis=1).astype(np.float32)
        path = os.path.join(tmpdir(), "real-demucs.wav")
        write_wav(path, x, SR, bits=32, encoding="float")
        y, sr = load_audio(path)
        stems, q = ST.cached_demucs(path, y, sr, quality="fast")
        self.assertEqual(q, "fast")
        self.assertEqual(set(stems), set(ST.DEMUCS_SOURCES))
        self.assertLess(ST.exactness(y, stems.values()), -100)
        def corr(a, b):
            return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-12))
        self.assertGreater(corr(stems["bass"][:, 0], parts["bass"]), 0.8)
        self.assertLess(abs(corr(stems["bass"][:, 0], parts["lead"])), 0.2)
        self.assertGreater(corr(stems["drums"][:, 0], parts["kick"]), 0.5)
        again, _ = ST.cached_demucs(path, y, sr, quality="fast", log=lambda m: self.assertIn("cache", m))
        self.assertTrue(np.array_equal(again["bass"], stems["bass"]))
