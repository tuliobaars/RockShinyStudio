"""
server.py -- the Studio's local server (standard library only, plus numpy and FFmpeg for
the analysis): it serves index.html, the library and the songs, and takes the songs you
open apart.

  python3 server.py                      # http://127.0.0.1:8765/  (the project's folder)
  python3 -m rockshiny_studio serve --port 9000

index.html works without it (opened from disk: the library's songs come taken apart,
presets play, a selection becomes a preset in the browser); the server adds:

  GET  /api/status                         {"ok", "version", "numpy", "ffmpeg"}
  POST /api/decompose?name=&id=            body: an audio file (MP3, M4A, WAV, FLAC, Ogg ...)
                                           -> {"job": id}
  GET  /api/jobs/<id>                      {"state": queued | running | done | error, "log", "progress",
                                            "result": {song, analysis (a script URL), presets}}
  GET  /studio-cache/<md5>/...             the results: analysis.js, <lane>.mp3, presets/samples/<id>.js

Results are kept (in the user's cache folder) by the file's md5: a song opened again is
not analysed again. The server answers quietly: it logs only failures (5xx), or
everything with --verbose.
"""
import json
import os
import sys
import tempfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

from . import VERSION
from .jobs import Jobs

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
MAX_UPLOAD = 400 * 1024 * 1024


def default_cache():
    from .paths import cache_dir
    return os.path.join(cache_dir(), "songs")


class Handler(SimpleHTTPRequestHandler):
    """Static files from the project's folder, the cache under /studio-cache/, and /api/."""

    server_version = f"RockShinyStudio/{VERSION}"

    def log_message(self, fmt, *args):                       # quiet: failures only (or everything with --verbose)
        code = str(args[1]) if len(args) > 1 else ""
        if getattr(self.server, "verbose", False) or code.startswith("5"):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def log_error(self, fmt, *args):                         # (4xx are answered to the page; not logged)
        if getattr(self.server, "verbose", False):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        if not self.path.startswith("/api/"):
            self.send_header("Cache-Control", "no-store, must-revalidate")
            self.send_header("Accept-Ranges", "bytes")
        super().end_headers()

    def translate_path(self, path):
        p = unquote(urlparse(path).path)
        if p.startswith("/studio-cache/"):
            rel = os.path.normpath(p[len("/studio-cache/"):]).lstrip(os.sep)
            if rel.startswith(".."):
                return os.path.join(self.server.jobs.cache_dir, "__nothing__")
            return os.path.join(self.server.jobs.cache_dir, rel)
        return super().translate_path(path)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/api/status":
            import numpy
            from .audio_io import ffmpeg
            from .stems import demucs_available, demucs_quality
            dm_ok, dm_why = demucs_available()
            return self._json({
                "ok": True,
                "version": VERSION,
                "numpy": numpy.__version__,
                "ffmpeg": bool(ffmpeg()),
                "demucs": dm_ok,
                "demucs_quality": demucs_quality() if dm_ok else None,
                "demucs_reason": "" if dm_ok else dm_why,
            })
        if u.path.startswith("/api/jobs/"):
            st = self.server.jobs.status(u.path.rsplit("/", 1)[1])
            if st is None:
                return self._json({"error": "no such job"}, 404)
            return self._json({k: v for k, v in st.items() if k in ("state", "log", "progress", "result", "error")})
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):
            return self._ranged(rng)
        return super().do_GET()

    def _ranged(self, rng):
        """A byte range of a file (206): browsers need it to seek in a song they stream."""
        path = self.translate_path(self.path)
        if not os.path.isfile(path):
            return super().do_GET()
        size = os.path.getsize(path)
        try:
            a, b = rng[6:].split(",")[0].split("-")
            start = int(a) if a else max(0, size - int(b))
            end = min(size - 1, int(b)) if (a and b) else size - 1
        except ValueError:
            start, end = 0, size - 1
        if start >= size or start > end:
            self.send_response(416)
            self.send_header("Content-Range", "bytes */%d" % size)
            self.end_headers()
            return None
        self.send_response(206)
        self.send_header("Content-Type", self.guess_type(path))
        self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        self.send_header("Content-Length", str(end - start + 1))
        self.send_header("Accept-Ranges", "bytes")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(left, 1 << 16))
                if not chunk:
                    break
                try:
                    self.wfile.write(chunk)
                except (BrokenPipeError, ConnectionResetError):
                    break
                left -= len(chunk)
        return None

    def do_POST(self):
        u = urlparse(self.path)
        if u.path != "/api/decompose":
            return self._json({"error": "no such route"}, 404)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_UPLOAD:
            return self._json({"error": "send an audio file (up to 400 MB) as the request body"}, 400)
        name = os.path.basename(q.get("name") or "song.mp3")
        fd, path = tempfile.mkstemp(suffix=os.path.splitext(name)[1] or ".audio", prefix="rs-upload-")
        with os.fdopen(fd, "wb") as f:
            left = n
            while left > 0:
                chunk = self.rfile.read(min(left, 1 << 20))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        from .audio_io import AudioError, audio_info
        try:
            info = audio_info(path)
            if not info.get("duration"):
                raise AudioError("no audio in it")
        except (AudioError, ValueError) as e:
            os.remove(path)
            return self._json({"error": "%s: %s" % (name, e)}, 422)
        return self._json({"job": self.server.jobs.submit(path, name, song_id=q.get("id"))})


def make_server(port=8765, host="127.0.0.1", root=ROOT, verbose=False, cache_dir=None):
    srv = ThreadingHTTPServer((host, port), partial(Handler, directory=root))
    srv.verbose = verbose
    srv.jobs = Jobs(cache_dir or default_cache(), "/studio-cache/")
    return srv


def serve(port=8765, host="127.0.0.1", root=ROOT, verbose=False, cache_dir=None, browser=False):
    try:
        srv = make_server(port, host, root, verbose, cache_dir)
    except OSError:                                           # (the port is taken: another one)
        srv = make_server(0, host, root, verbose, cache_dir)
    url = f"http://{host}:{srv.server_address[1]}/"
    print(f"RockShiny Studio: {url}  (Ctrl+C to stop)", flush=True)
    if browser:
        import threading
        import webbrowser
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
