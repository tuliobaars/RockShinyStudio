"""The local server (python3 server.py): the page, the library and the songs as static
files, /api/status, and songs taken apart (/api/decompose, /api/jobs/<id>, /studio-cache/)."""
import json
import os
import shutil
import threading
import time
import unittest
import urllib.error
import urllib.request

from helpers import ROOT, tmpdir
from rockshiny_studio.fixtures import make_song
from rockshiny_studio.server import make_server

HAS_FFMPEG = bool(shutil.which("ffmpeg"))


class Server(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cache = os.path.join(tmpdir(), "server-cache")
        cls.srv = make_server(port=0, root=ROOT, cache_dir=cls.cache)
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.th = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.th.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.url + path, timeout=30) as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.headers.get("Content-Type"), e.read()

    def post(self, path, body, timeout=60):
        req = urllib.request.Request(self.url + path, data=body, method="POST", headers={"Content-Type": "application/octet-stream"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            with e:
                return e.code, json.loads(e.read())

    def test_static(self):
        st, ct, body = self.get("/")
        self.assertEqual(st, 200)
        self.assertIn(b"RockShiny Studio", body)
        st, ct, body = self.get("/inst/studio/studio-sampler.js")
        self.assertEqual(st, 200)
        self.assertIn("javascript", ct)
        self.assertEqual(self.get("/studio/presets/catalog.js")[0], 200)
        self.assertEqual(self.get("/nowhere.js")[0], 404)
        self.assertEqual(self.get("/studio-cache/../server.py")[0], 404)          # nothing outside the cache

    def test_ranges(self):
        """Byte ranges (a browser seeking in a song it streams)."""
        req = urllib.request.Request(self.url + "/studio/songs/city-bgm.mp3", headers={"Range": "bytes=100-199"})
        if not os.path.exists(os.path.join(ROOT, "studio", "songs", "city-bgm.mp3")):
            self.skipTest("no studio/songs/")
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read()
            self.assertEqual((r.status, len(body), r.headers["Content-Range"].split("/")[0]), (206, 100, "bytes 100-199"))
        with open(os.path.join(ROOT, "studio", "songs", "city-bgm.mp3"), "rb") as f:
            f.seek(100)
            self.assertEqual(body, f.read(100))

    def test_status(self):
        st, ct, body = self.get("/api/status")
        d = json.loads(body)
        self.assertEqual((st, d["ok"], d["ffmpeg"]), (200, True, HAS_FFMPEG))

    def test_errors(self):
        st, d = self.post("/api/decompose?name=x.mp3", b"this is no audio file")
        self.assertEqual(st, 422)
        st, d = self.post("/api/nowhere", b"x")
        self.assertEqual(st, 404)
        st, d = self.post("/api/decompose", b"")
        self.assertEqual(st, 400)
        self.assertEqual(self.get("/api/jobs/nope")[0], 404)

    @unittest.skipUnless(HAS_FFMPEG, "needs FFmpeg")
    def test_decompose_a_song(self):
        song, _ = make_song(tmpdir())
        with open(song, "rb") as f:
            data = f.read()
        st, d = self.post("/api/decompose?name=My%20Song.wav&id=local-1", data)
        self.assertEqual(st, 200, d)
        deadline = time.time() + 300
        while time.time() < deadline:
            st, _ct, body = self.get("/api/jobs/" + d["job"])
            j = json.loads(body)
            if j["state"] in ("done", "error"):
                break
            time.sleep(0.5)
        self.assertEqual(j["state"], "done", j.get("error"))
        res = j["result"]
        self.assertEqual((res["song"]["id"], res["song"]["title"]), ("local-1", "My Song"))
        st, ct, js = self.get(res["analysis"])
        self.assertEqual(st, 200)
        self.assertIn(b"RSStudioAnalyses", js)
        self.assertEqual(self.get(res["song"]["url"])[0], 200)                    # the song itself, to play
        cats = {p["category"] for p in res["presets"]}
        self.assertIn("Kick", cats)
        p = res["presets"][0]
        self.assertTrue(p["sampler"]["samples"].startswith("/studio-cache/"))
        self.assertEqual(self.get(p["sampler"]["samples"])[0], 200)
        st, d2 = self.post("/api/decompose?name=again.wav&id=local-2", data)   # the same file again: from the cache
        for _ in range(100):
            j2 = json.loads(self.get("/api/jobs/" + d2["job"])[2])
            if j2["state"] == "done":
                break
            time.sleep(0.2)
        self.assertEqual(j2["result"]["key"], res["key"])
        self.assertIn("from the cache", " ".join(j2["log"]))
        self.assertEqual(j2["result"]["song"]["id"], "local-2")


if __name__ == "__main__":
    unittest.main()
