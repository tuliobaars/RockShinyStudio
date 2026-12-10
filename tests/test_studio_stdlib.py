"""The standard instruments (rockshiny_studio/stdlib.py, stdlib_extra.py): every family plays
in tune, the versions sound different, the presets hold their notes (zones over the range,
loops), the pianos have velocity layers (soft notes darker), every drum kit's pieces render."""
import math
import unittest

import numpy as np

import helpers  # noqa: F401  (the package on the path)
from rockshiny_studio import stdlib as L
from rockshiny_studio.timbre import extract_timbre


def mono(y):
    y = np.asarray(y)
    return y.mean(axis=1) if y.ndim > 1 else y


def pitch_of(y, m):
    """The pitch (MIDI) that best explains a note's first harmonics: the harmonic sum of its
    spectrum (0.2-1.2 s), searched within a semitone of m -- stiff strings' stretched upper
    partials do not pull it, as they can a general pitch tracker."""
    y = mono(y)
    a, b = int(0.2 * L.SR), int(1.2 * L.SR)
    seg = y[a:b] if len(y) > b else y[: int(0.8 * len(y))]
    N = 1 << 19
    X = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), N))
    best, best_s = None, -1.0
    for c in np.arange(-100, 100.5, 0.5):
        f = L.hz(m) * 2 ** (c / 1200)
        s = sum(X[int(round(k * f * N / L.SR))] / k ** 0.5 for k in range(1, 5))
        if s > best_s:
            best, best_s = m + c / 100, s
    return best


def measure(pid, m):
    y, _ = L.render_note(pid, m)
    return extract_timbre(L.norm(mono(y)).astype(np.float32), sr=L.SR, name=pid)


class Catalogue(unittest.TestCase):
    def test_families_and_entries(self):
        fams = {v[0] for v in L.CATALOGUE.values()}
        self.assertEqual(fams, set(L.FAMILIES))
        for pid, v in L.CATALOGUE.items():
            family, name, cat, rng, step, kind = v[:6]
            self.assertIn(kind, ("decay", "sustain", "kit"), pid)
            if kind != "kit":
                self.assertLess(rng[0], rng[1], pid)
                roots = L.zone_roots(rng[0], rng[1], step)
                self.assertTrue(all(rng[0] <= r <= rng[1] for r in roots), pid)
                self.assertLessEqual(max(np.diff(roots)) if len(roots) > 1 else 0, step, pid)
        for kit, keys in L.KITS.items():
            self.assertEqual(keys[36], "Kick", kit)
            self.assertEqual(keys[38], "Snare", kit)
            self.assertEqual(keys[42], "Closed Hat", kit)

    def test_in_tune(self):
        # one version of each family, in its range
        for pid, m in (("grand-piano", 60), ("electric-piano", 57), ("harpsichord", 64), ("church-organ", 60), ("marimba", 72),
                       ("steel-guitar", 52), ("finger-bass", 40), ("string-ensemble", 67), ("trumpet", 65), ("clarinet", 62),
                       ("saw-lead", 60), ("choir-aah", 60), ("upright-piano", 55), ("suitcase-ep", 60), ("clavinet", 55),
                       ("jazz-guitar", 50), ("slap-bass", 40), ("viola", 62), ("tenor-sax", 55), ("koto", 64), ("poly-synth", 60),
                       ("fm-bell", 72), ("harmonica", 67), ("kalimba", 72)):
            y, _ = L.render_note(pid, m)
            self.assertLess(abs(pitch_of(y, m) - m), 0.1, pid)

    def test_versions_differ(self):
        """Versions of a family are not the same sound: their brightness or envelopes differ."""
        def fp(pid, m):
            t = measure(pid, m)
            a = np.array((t["harmonics"]["amp"] + [0.0] * 12)[:12])
            return np.concatenate([20 * np.log10(np.maximum(a, 1e-3)) / 10, [math.log(t["adsr"]["decay"] + 1e-3), 3 * t["adsr"]["sustain"]]])
        for fam in (["grand-piano", "electric-piano", "harpsichord", "jazz-organ"], ["steel-guitar", "nylon-guitar", "clean-guitar"],
                    ["finger-bass", "upright-bass", "synth-bass"], ["trumpet", "french-horn"], ["flute", "clarinet", "oboe"]):
            fps = [fp(p, 60 if p not in ("finger-bass", "upright-bass", "synth-bass") else 43) for p in fam]
            for i in range(len(fam)):
                for j in range(i + 1, len(fam)):
                    self.assertGreater(float(np.linalg.norm(fps[i] - fps[j])), 1.0, (fam[i], fam[j]))

    def test_piano_is_a_struck_stiff_string(self):
        t = measure("grand-piano", 60)
        self.assertFalse(t["adsr"]["sustained"] and t["adsr"]["sustain"] > 0.5)     # it decays
        self.assertGreater(t["pitch"]["inharmonicity"] or 0, 0)                      # its partials stretched
        self.assertLess(t["adsr"]["attack"], 0.02)

    def test_drums(self):
        for kit in L.KITS:
            for piece in set(L.KITS[kit].values()):
                y = L.kit_piece(kit, piece)
                self.assertGreater(len(y), 0.05 * L.SR, (kit, piece))
                self.assertTrue(np.isfinite(y).all(), (kit, piece))
        kick = L.kit_piece("808", "Kick")
        X = np.abs(np.fft.rfft(kick))
        f = np.fft.rfftfreq(len(kick), 1 / L.SR)
        self.assertLess(f[np.argmax(X)], 80)                                         # a deep kick
        hat = L.kit_piece("acoustic", "Closed Hat")
        X = np.abs(np.fft.rfft(hat))
        f = np.fft.rfftfreq(len(hat), 1 / L.SR)
        self.assertGreater(float(np.sum(f * X) / np.sum(X)), 5000)                   # a bright hat

    def test_library_size(self):
        import collections
        fams = collections.Counter(v[0] for v in L.CATALOGUE.values())
        self.assertGreaterEqual(len(L.CATALOGUE), 160)
        self.assertGreaterEqual(fams["Drums"], 13)                                  # many kits
        self.assertGreaterEqual(fams["Keyboards"], 20)
        self.assertGreaterEqual(fams["World"], 10)
        names = [v[1] for v in L.CATALOGUE.values()]
        self.assertEqual(len(names), len(set(names)))                               # every version its own name
        for pid, v in L.CATALOGUE.items():
            if isinstance(v[6], str) and v[5] != "kit":
                self.assertIn(v[6], L.CATALOGUE, pid)                               # (a version of another's samples)
                self.assertNotIsInstance(L.CATALOGUE[v[6]][6], str, pid)

    def test_extra_kits(self):
        from rockshiny_studio.stdlib_extra import KITS2, kit_piece2
        for kit, keys in KITS2.items():
            for piece in set(keys.values()):
                y = kit_piece2(kit, piece)
                self.assertGreater(len(y), 0.015 * L.SR, (kit, piece))
                self.assertTrue(np.isfinite(y).all() and np.max(np.abs(y)) > 0, (kit, piece))
        for pid, v in L.CATALOGUE.items():
            if v[5] == "kit" and v[0] == "Drums":
                keys = L.KITS.get(v[6]) or KITS2[v[6]]
                self.assertIn(36, keys, pid)                                       # a kick on C2, a snare on D2
                self.assertIn(38, keys, pid)

    def test_piano_velocity_layers(self):
        """Soft notes are darker, not only quieter: the soft layer's spectrum leans lower."""
        def bright(y):                                  # the share of the note's energy (above 200 Hz) above 1.5 kHz
            y = mono(y)
            n = int(0.5 * L.SR)
            X = np.abs(np.fft.rfft(y[:n] * np.hanning(n))) ** 2
            f = np.fft.rfftfreq(n, 1 / L.SR)
            return float(X[f > 1500].sum() / X[f > 200].sum())
        for m in (48, 60):
            soft, _ = L.render_note("grand-piano", m, 0.45)
            hard, _ = L.render_note("grand-piano", m, 1.0)
            self.assertLess(bright(soft), 0.6 * bright(hard), m)
        p = L.build_preset("grand-piano")
        zs = p["sampler"]["zones"]
        layers = {(z["vlo"], z["vhi"]) for z in zs}
        self.assertEqual(layers, {(0.0, 0.62), (0.62, 1.0)})
        for lo, hi in layers:                                                      # each layer covers the keyboard
            zl = sorted((z for z in zs if (z["vlo"], z["vhi"]) == (lo, hi)), key=lambda z: z["root"])
            self.assertTrue(all(zl[i]["hi"] + 1 == zl[i + 1]["lo"] for i in range(len(zl) - 1)))
        from rockshiny_studio import sampler as SM
        self.assertEqual(SM.pick_zone(zs, 60, 0.3)["vhi"], 0.62)
        self.assertEqual(SM.pick_zone(zs, 60, 0.9)["vlo"], 0.62)

    def test_build_presets(self):
        p = L.build_preset("marimba")
        zs = p["sampler"]["zones"]
        self.assertEqual([z["root"] for z in zs], sorted(z["root"] for z in zs))
        self.assertTrue(all(zs[i]["hi"] + 1 == zs[i + 1]["lo"] for i in range(len(zs) - 1)))   # contiguous ranges
        self.assertTrue(all(z["loop"] is None for z in zs))                         # mallets ring out
        s = L.build_preset("sub-bass")
        self.assertTrue(all(z["loop"] for z in s["sampler"]["zones"]))               # sustained: looped
        k = L.build_preset("electronic-kit")
        self.assertTrue(k["sampler"]["oneShot"])
        self.assertEqual(k["sampler"]["kit"]["36"]["name"], "Kick")
        self.assertEqual(k["sampler"]["kit"]["36"]["same_as"], "35")                 # (one sample for both kick keys)
        self.assertEqual(L.build_preset("slow-strings")["sampler"]["same_as"], "string-ensemble")


if __name__ == "__main__":
    unittest.main()
