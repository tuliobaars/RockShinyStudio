"""Instruments collected from stems (rockshiny_studio/collect.py): a monophonic line's notes (YIN),
a preset made of a stem's own notes cut as recorded (the sample *is* the note), and a drum kit
from a drum stem (each drum found where its band rises, its sample the average of its hits
that sound alone: a drum machine's sample comes back)."""
import math
import unittest

import numpy as np

import helpers  # noqa: F401
from rockshiny_studio import collect as C

SR = 44100


def hz(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def bass_line(notes, seconds):
    """A plucked bass: (midi, start, length) -> samples (decaying harmonics)."""
    y = np.zeros(int(seconds * SR))
    for m, s, d in notes:
        n = int(d * SR)
        t = np.arange(n) / SR
        tone = sum(np.sin(2 * np.pi * h * hz(m) * t) / h for h in range(1, 8)) * np.exp(-t / 0.6)
        tone[:int(0.003 * SR)] *= np.linspace(0, 1, int(0.003 * SR))
        tone[-int(0.01 * SR):] *= np.linspace(1, 0, int(0.01 * SR))
        a = int(s * SR)
        y[a:a + n] += 0.3 * tone[:len(y) - a]
    return y.astype(np.float32)


LINE = [(40, 0.2, 0.45), (43, 0.7, 0.45), (45, 1.2, 0.9), (36, 2.2, 0.45), (40, 2.7, 0.45), (47, 3.2, 0.9), (33, 4.2, 0.7)]


class MonoNotes(unittest.TestCase):
    def test_a_bass_line(self):
        y = bass_line(LINE, 5.2)
        notes = C.mono_notes(y, SR, fmin=30, fmax=500)
        got = [(round(n["midi"]), n["start"]) for n in notes if n["end"] - n["start"] > 0.15]
        self.assertEqual([m for m, _ in got], [m for m, _, _ in LINE])
        for (m, s), (_m, s0, _d) in zip(got, LINE):
            self.assertLess(abs(s - s0), 0.03)
        for n in notes:
            self.assertLess(n["stability"], 10)                                   # steady pitch: cents

    def test_repeated_note_is_split(self):
        y = bass_line([(40, 0.2, 0.5), (40, 0.7, 0.5), (40, 1.2, 0.5)], 2.0)
        notes = [n for n in C.mono_notes(y, SR, fmin=30, fmax=500) if n["end"] - n["start"] > 0.15]
        self.assertEqual(len(notes), 3)


class StemPreset(unittest.TestCase):
    def test_notes_as_recorded(self):
        class Lane:
            id, name, category = "bass", "Bass", "Bass"
        y = bass_line(LINE, 5.2)
        notes = C.mono_notes(y, SR, fmin=30, fmax=500)
        p, _t = C.stem_preset(dict(title="Test", id="test"), Lane(), y, SR, notes, category="Bass")
        zs = p["sampler"]["zones"]
        self.assertGreaterEqual(len(zs), 3)
        self.assertEqual(p["family"], "From songs")
        for z in zs:                                                              # each zone: the note itself
            m = z["root"] + z["tune"] / 100
            src = [x for x in LINE if abs(x[0] - m) < 0.3]
            self.assertTrue(src, m)
            a = int((src[0][1] - 0.02) * SR)
            ref = y[a:a + len(z["audio"]) + int(0.04 * SR)]
            cc = np.correlate(ref, z["audio"], "valid")                               # (the zone starts just before the note)
            k = int(np.argmax(cc))
            seg = ref[k:k + len(z["audio"])]
            c = float(cc[k] / (np.linalg.norm(seg) * np.linalg.norm(z["audio"]) + 1e-12))
            self.assertGreater(c, 0.95, m)
            self.assertLess(abs((a + k) / SR - src[0][1]), 0.015, m)
        lo = [z["lo"] for z in sorted(zs, key=lambda z: z["root"])]
        self.assertEqual(lo[0], 0)


def drum_machine(bpm=120, bars=4):
    """A drum machine: one kick, one snare, one hat sample, every time (and a drone of bleed)."""
    rng = np.random.default_rng(5)
    t = np.arange(int(0.4 * SR)) / SR
    kick = np.sin(2 * np.pi * (50 + 120 * np.exp(-t / 0.02)) * t) * np.exp(-t / 0.12)
    wires = np.convolve(rng.standard_normal(len(t)), np.ones(5) / 5, mode="same")        # (noise, mostly under 8 kHz)
    snare = (wires * 1.2 + 0.8 * np.sin(2 * np.pi * 190 * t)) * np.exp(-t / 0.07)
    hat = rng.standard_normal(int(0.08 * SR)) * np.exp(-np.arange(int(0.08 * SR)) / (0.012 * SR))
    hat = np.diff(np.concatenate([[0], np.diff(np.concatenate([[0], hat]))]))
    spb = 60 / bpm
    y = np.zeros(int(bars * 4 * spb * SR) + SR)
    times = dict(Kick=[], Snare=[], Hat=[])

    def put(s, at, k):
        a = int(at * SR)
        y[a:a + len(s)] += s[:len(y) - a]
        times[k].append(at)
    for b in range(bars):
        for q in range(8):
            at = 0.1 + (b * 4 + q / 2) * spb
            if q % 2 == 1:
                put(0.25 * hat, at, "Hat")
            if q in (0, 4):
                put(0.8 * kick, at, "Kick")
            if q in (2, 6):
                put(0.5 * snare, at, "Snare")
    y += 0.01 * np.sin(2 * np.pi * 110 * np.arange(len(y)) / SR)
    return y.astype(np.float32), times, dict(Kick=kick, Snare=snare, Hat=hat)


class Kit(unittest.TestCase):
    def test_a_drum_machine_comes_back(self):
        y, times, samples = drum_machine()
        p, groups, info, parts = C.stem_kit(dict(title="Machine", id="machine"), y, SR)
        self.assertLess(20 * np.log10(np.linalg.norm(sum(parts.values())[:, 0] - y) / np.linalg.norm(y)), -100)   # a partition
        kit = p["sampler"]["kit"]
        names = {v["name"] for v in kit.values()}
        self.assertTrue({"Kick", "Snare"} <= names, names)
        self.assertTrue(names & {"Closed Hat", "Open Hat"}, names)
        for name, want in (("Kick", "Kick"), ("Snare", "Snare")):
            got = np.array(groups[name])
            hits = np.array(times[want])
            found = sum(np.min(np.abs(got - h)) < 0.02 for h in hits)
            self.assertGreaterEqual(found, 0.8 * len(hits), name)
            self.assertLessEqual(len(got), 1.3 * len(hits), name)                  # (no hat taken for it)
        k = [v for v in kit.values() if v["name"] == "Kick" and "audio" in v][0]["audio"]
        ref = samples["Kick"][:len(k)]
        k = k[:len(ref)]
        lag = int(np.argmax(np.correlate(k[:2000], ref[:2000], "full"))) - 1999
        ref = np.roll(ref, lag)
        c = float(np.dot(k, ref) / (np.linalg.norm(k) * np.linalg.norm(ref)))
        self.assertGreater(c, 0.9)                                                 # the kick's own sample

    def test_average_hits(self):
        y, times, samples = drum_machine()
        avg, used = C.average_hits(y, SR, times["Kick"], 0.3)
        self.assertGreaterEqual(len(used), len(times["Kick"]) - 1)
        ref = samples["Kick"][:len(avg)]
        lag = int(np.argmax(np.correlate(avg[:2000], ref[:2000], "full"))) - 1999
        c = float(np.dot(avg, np.roll(ref, lag)) / (np.linalg.norm(avg) * np.linalg.norm(ref)))
        self.assertGreater(c, 0.95)
        self.assertTrue(math.isfinite(c))


if __name__ == "__main__":
    unittest.main()
