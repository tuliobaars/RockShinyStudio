"""Audio in and out (rockshiny_studio/audio_io.py): MP3 / M4A / Ogg / FLAC decoded by FFmpeg,
WAV without it, the part of a file, encoding, errors."""
import os
import shutil
import unittest

import numpy as np

from helpers import ROOT, fixture, tmpdir
from rockshiny_studio.audio_io import AudioError, audio_info, decode_bytes, encode, encode_mp3, is_audio, load_audio, peaks_of

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


class AudioIO(unittest.TestCase):
    def test_wav_without_ffmpeg(self):
        p, _ = fixture("organ-A3")
        x, sr = load_audio(p)
        self.assertEqual((x.ndim, sr), (2, 44100))
        m, _ = load_audio(p, mono=True, start=0.5, end=1.0)
        self.assertEqual((m.ndim, len(m)), (1, 22050))
        i = audio_info(p)
        self.assertAlmostEqual(i["duration"], len(x) / sr, places=3)

    def test_names_and_errors(self):
        self.assertTrue(is_audio("Song.M4A") and is_audio("a.mp3") and not is_audio("a.json"))
        with self.assertRaises(AudioError):
            load_audio(os.path.join(tmpdir(), "missing.mp3"))
        self.assertEqual(len(peaks_of(np.sin(np.arange(10000)), 100)), 100)

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_compressed_formats(self):
        p, _ = fixture("organ-A3")
        x, sr = load_audio(p, mono=True)
        for fmt in ("mp3", "m4a", "ogg", "flac"):
            out = os.path.join(tmpdir(), "organ." + fmt)
            encode(x, sr, fmt, bitrate=128, path=out)
            info = audio_info(out)
            is_opus = fmt == "ogg" and info.get("codec") == "opus"
            y, sr2 = load_audio(out, mono=True, sr=sr if is_opus else None)
            self.assertEqual(sr2, sr, fmt)
            self.assertLess(abs(len(y) - len(x)) / sr, 0.06, fmt)              # (MP3 / AAC pad a frame or so)
            n = min(len(x), len(y))
            c = float(np.dot(x[:n], y[:n]) / (np.linalg.norm(x[:n]) * np.linalg.norm(y[:n])))
            self.assertGreater(c, 0.95, fmt)                                    # the same sound, in place
            self.assertEqual(info["channels"], 1, fmt)
        bad = os.path.join(tmpdir(), "bad.mp3")
        with open(bad, "wb") as f:
            f.write(b"not audio at all" * 10)
        with self.assertRaises(AudioError):
            load_audio(bad)

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_mp3_bytes_and_rates(self):
        t = np.arange(44100) / 44100
        x = (0.5 * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
        data = encode_mp3(x, 44100, vbr=8, rate=24000)
        y, sr = decode_bytes(data, ".mp3", mono=True)
        self.assertEqual(sr, 24000)
        X = np.abs(np.fft.rfft(y))
        self.assertAlmostEqual(float(np.fft.rfftfreq(len(y), 1 / sr)[np.argmax(X)]), 330, delta=2)

    @unittest.skipUnless(HAS_FFMPEG and os.path.exists(os.path.join(ROOT, "studio", "songs", "city-bgm.mp3")), "needs studio/songs/")
    def test_the_songs(self):
        i = audio_info(os.path.join(ROOT, "studio", "songs", "city-bgm.mp3"))
        self.assertEqual((i["codec"], i["channels"]), ("mp3", 2))
        x, sr = load_audio(os.path.join(ROOT, "studio", "songs", "city-bgm.mp3"), start=30, end=31)
        self.assertEqual(x.shape, (sr, 2))


if __name__ == "__main__":
    unittest.main()
