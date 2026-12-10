"""WAV reading and writing (rockshiny_studio/wav.py): every format
read_wav() claims, odd files, regions, and the waveform overview."""
import os
import struct
import unittest

import numpy as np

from helpers import tmpdir
from rockshiny_studio.wav import WavError, peaks, read_wav, wav_info, write_wav

RNG = np.random.default_rng(1)
SIGNAL = np.clip(RNG.normal(0, 0.3, (2000, 2)), -0.99, 0.99)


def path(name):
    return os.path.join(tmpdir(), name)


def riff(chunks, kind=b"RIFF"):
    """A RIFF/WAVE file from (id, bytes) chunks (padded to even sizes)."""
    body = b"WAVE"
    for cid, data in chunks:
        body += cid + struct.pack("<I", len(data)) + data + (b"\x00" if len(data) & 1 else b"")
    return kind + struct.pack("<I", len(body)) + body


def fmt_chunk(tag=1, ch=1, sr=8000, bits=16):
    return struct.pack("<HHIIHH", tag, ch, sr, sr * ch * bits // 8, ch * bits // 8, bits)


class Formats(unittest.TestCase):
    CASES = [  # (bits, encoding, extensible, tolerance)
        (8, "pcm", False, 1 / 127.0), (16, "pcm", False, 1 / 32767.0), (24, "pcm", False, 2.0 ** -22),
        (32, "pcm", False, 2.0 ** -30), (32, "float", False, 1e-7), (64, "float", False, 0.0),
        (16, "pcm", True, 1 / 32767.0), (24, "pcm", True, 2.0 ** -22), (32, "float", True, 1e-7)]

    def test_round_trip_every_format(self):
        for bits, enc, ext, tol in self.CASES:
            with self.subTest(bits=bits, encoding=enc, extensible=ext):
                p = path(f"rt-{bits}-{enc}-{ext}.wav")
                write_wav(p, SIGNAL, 22050, bits=bits, encoding=enc, extensible=ext)
                x, info = read_wav(p)
                self.assertEqual(x.shape, SIGNAL.shape)
                self.assertEqual(x.dtype, np.float32)
                self.assertLessEqual(float(np.max(np.abs(x - SIGNAL))), tol + 1e-7)
                self.assertEqual((info["sampleRate"], info["channels"], info["bits"], info["encoding"], info["frames"]),
                                 (22050, 2, bits, enc, 2000))
                self.assertAlmostEqual(info["duration"], 2000 / 22050)
                self.assertFalse(info["truncated"])

    def test_mono_and_full_scale(self):
        p = path("mono.wav")
        write_wav(p, np.array([0.0, 1.0, -1.0, 0.5]), 8000, bits=16)
        x, _ = read_wav(p)
        self.assertEqual(x.shape, (4, 1))
        np.testing.assert_allclose(x[:, 0], [0, 32767 / 32768, -1, 0.5], atol=1e-6)

    def test_region(self):
        p = path("region.wav")
        write_wav(p, SIGNAL, 1000, bits=24)
        full, _ = read_wav(p)
        part, info = read_wav(p, start=0.25, end=0.5)
        np.testing.assert_array_equal(part, full[250:500])
        self.assertAlmostEqual(info["start"], 0.25)
        self.assertEqual(len(read_wav(p, start=1.9, end=99)[0]), 100)      # clamped at the end
        self.assertEqual(len(read_wav(p, start=0.5, end=0.2)[0]), 0)       # end before start: nothing
        self.assertEqual(len(read_wav(p, start=5)[0]), 0)


class OddFiles(unittest.TestCase):
    def write(self, name, data):
        p = path(name)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def test_chunks_before_the_data_odd_sizes(self):
        pcm = struct.pack("<4h", 1000, -1000, 2000, -2000)
        p = self.write("chunks.wav", riff([(b"LIST", b"INFOabc"), (b"fmt ", fmt_chunk()), (b"junk", b"x"), (b"data", pcm),
                                            (b"id3 ", b"trailing")]))
        x, info = read_wav(p)
        np.testing.assert_allclose(x[:, 0], np.array([1000, -1000, 2000, -2000]) / 32768.0)
        self.assertEqual(info["frames"], 4)

    def test_streaming_header_sizes(self):
        pcm = struct.pack("<3h", 1, 2, 3)
        for size in (0, 0xFFFFFFFF):                    # a recorder that never wrote the data size
            with self.subTest(size=size):
                data = riff([(b"fmt ", fmt_chunk())]) + b"data" + struct.pack("<I", size) + pcm
                info = wav_info(self.write(f"stream-{size}.wav", data))
                self.assertEqual(info["frames"], 3)
                self.assertFalse(info["truncated"])

    def test_truncated_data(self):
        data = riff([(b"fmt ", fmt_chunk())]) + b"data" + struct.pack("<I", 1000) + struct.pack("<5h", 1, 2, 3, 4, 5)
        x, info = read_wav(self.write("trunc.wav", data))
        self.assertEqual(len(x), 5)
        self.assertTrue(info["truncated"])

    def test_wrong_block_align_is_tolerated(self):
        f = bytearray(fmt_chunk(ch=2))
        f[12:14] = struct.pack("<H", 3)                 # blockAlign 3 (should be 4)
        x, _ = read_wav(self.write("align.wav", riff([(b"fmt ", bytes(f)), (b"data", struct.pack("<4h", 1, 2, 3, 4))])))
        self.assertEqual(x.shape, (2, 2))

    def test_rf64(self):
        pcm = struct.pack("<4h", 10, 20, 30, 40)
        ds64 = struct.pack("<QQQI", 0, len(pcm), 4, 0)
        data = b"RF64" + struct.pack("<I", 0xFFFFFFFF) + b"WAVE" + b"ds64" + struct.pack("<I", len(ds64)) + ds64 + \
            b"fmt " + struct.pack("<I", 16) + fmt_chunk() + b"data" + struct.pack("<I", 0xFFFFFFFF) + pcm
        x, info = read_wav(self.write("rf64.wav", data))
        self.assertEqual(info["frames"], 4)
        np.testing.assert_allclose(x[:, 0], np.array([10, 20, 30, 40]) / 32768.0)

    def test_refused_with_a_reason(self):
        cases = {
            "text.wav": (b"hello, this is not audio at all", "not a WAV"),
            "rifx.wav": (b"RIFX" + b"\x00" * 8, "big-endian"),
            "mulaw.wav": (riff([(b"fmt ", fmt_chunk(tag=7, bits=8)), (b"data", b"\x00" * 4)]), "mu-law"),
            "adpcm.wav": (riff([(b"fmt ", fmt_chunk(tag=2, bits=4)), (b"data", b"\x00" * 4)]), "ADPCM"),
            "nofmt.wav": (riff([(b"data", b"\x00" * 4)]), "no format chunk"),
            "nodata.wav": (riff([(b"fmt ", fmt_chunk())]), "no sample data"),
            "12bit.wav": (riff([(b"fmt ", fmt_chunk(bits=12)), (b"data", b"\x00" * 4)]), "12-bit"),
        }
        for name, (data, why) in cases.items():
            with self.subTest(name):
                with self.assertRaises(WavError) as cm:
                    read_wav(self.write(name, data))
                self.assertIn(why, str(cm.exception))
                self.assertIn(name, str(cm.exception))   # the message names the file

    def test_write_rejects_impossible_formats(self):
        with self.assertRaises(ValueError):
            write_wav(path("x.wav"), SIGNAL, 8000, bits=12)
        with self.assertRaises(ValueError):
            write_wav(path("x.wav"), SIGNAL, 8000, bits=16, encoding="float")


class Peaks(unittest.TestCase):
    def test_matches_a_direct_computation_whatever_the_blocks(self):
        p = path("peaks.wav")
        x = np.sin(np.linspace(0, 40, 10007))[:, None] * np.array([[1.0, 0.5]]) * np.linspace(0, 1, 10007)[:, None]
        write_wav(p, x, 8000, bits=32, encoding="float")
        mono = x.astype(np.float32).mean(axis=1)
        edges = (np.arange(101) * len(mono)) // 100
        want_min = np.array([mono[a:b].min() for a, b in zip(edges[:-1], edges[1:])])
        want_max = np.array([mono[a:b].max() for a, b in zip(edges[:-1], edges[1:])])
        for block in (1 << 20, 997, 100):
            with self.subTest(block=block):
                mn, mx = peaks(p, 100, block_frames=block)
                np.testing.assert_allclose(mn, want_min, atol=1e-6)
                np.testing.assert_allclose(mx, want_max, atol=1e-6)

    def test_tiny_file_has_fewer_columns(self):
        p = path("tiny.wav")
        write_wav(p, np.array([0.1, -0.2, 0.3]), 8000)
        mn, mx = peaks(p, 1200)
        self.assertEqual(len(mn), 3)


if __name__ == "__main__":
    unittest.main()
