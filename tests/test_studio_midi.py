"""MIDI export and import (rockshiny_studio/midi_export.py): separated song lanes -> Standard MIDI
File (format 1, GM programs, drums on channel 10), single-lane export, round-trip parsing, CLI."""
import json
import os
import subprocess
import sys
import unittest

from helpers import ROOT, tmpdir
from rockshiny_studio.midi_export import analysis_to_midi, read_midi


class MidiExport(unittest.TestCase):
    def _sample_payload(self):
        return {
            "song": {"id": "demo", "title": "Demo Song"},
            "tempo": {"bpm": 128.0},
            "lanes": [
                {"id": "bass", "name": "Bass", "kind": "notes", "category": "Bass",
                 "notes": {"t": [0.0, 0.5, 1.0], "d": [0.4, 0.4, 0.4], "m": [36, 43, 41], "v": [0.9, 0.85, 0.8]}},
                {"id": "piano", "name": "Piano", "kind": "notes", "category": "Keys",
                 "notes": {"t": [0.0, 0.0, 1.0], "d": [0.8, 0.8, 0.8], "m": [60, 64, 67], "v": [0.7, 0.7, 0.75]}},
                {"id": "kick", "name": "Kick", "kind": "hits", "category": "Kick",
                 "notes": {"t": [0.0, 0.5, 1.0], "d": [0.1, 0.1, 0.1], "m": [36, 36, 36], "v": [0.95, 0.9, 0.95]}},
                {"id": "snare", "name": "Snare", "kind": "hits", "category": "Snare",
                 "notes": {"t": [0.5, 1.5], "d": [0.1, 0.1], "m": [38, 38], "v": [0.85, 0.85]}},
            ],
        }

    def test_round_trip_all_lanes(self):
        data = analysis_to_midi(self._sample_payload())
        self.assertTrue(data.startswith(b"MThd"))
        parsed = read_midi(data)
        self.assertAlmostEqual(parsed["bpm"], 128.0, delta=0.1)
        self.assertEqual(len(parsed["tracks"]), 3)  # Bass, Piano, merged Drums
        names = [t["name"] for t in parsed["tracks"]]
        self.assertEqual(names, ["Bass", "Piano", "Drums"])
        bass, piano, drums = parsed["tracks"]
        self.assertEqual(bass["program"], 33)
        self.assertEqual([n[0] for n in bass["notes"]], [36, 43, 41])
        self.assertEqual(piano["program"], 0)
        self.assertEqual(len(piano["notes"]), 3)
        self.assertTrue(drums["drums"])
        self.assertEqual(drums["channel"], 10)
        self.assertEqual(len(drums["notes"]), 5)

    def test_single_lane_filter(self):
        data = analysis_to_midi(self._sample_payload(), lane_ids=["bass"])
        parsed = read_midi(data)
        self.assertEqual(len(parsed["tracks"]), 1)
        self.assertEqual(parsed["tracks"][0]["name"], "Bass")

    def test_real_demucs_song_analysis_to_midi(self):
        ap = os.path.join(ROOT, "studio", "songs", "edyn", "analysis.json")
        if not os.path.exists(ap):
            self.skipTest("built song analysis not present")
        with open(ap, encoding="utf-8") as f:
            pay = json.load(f)
        out = os.path.join(tmpdir(), "edyn.mid")
        r = subprocess.run([sys.executable, "-m", "rockshiny_studio", "midi", ap, "-o", out],
                           cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.exists(out))
        with open(out, "rb") as fh:
            parsed = read_midi(fh.read())
        self.assertGreaterEqual(len(parsed["tracks"]), 2)
        self.assertTrue(any(t["drums"] for t in parsed["tracks"]))
        self.assertGreater(sum(len(t["notes"]) for t in parsed["tracks"]), 50)


if __name__ == "__main__":
    unittest.main()
