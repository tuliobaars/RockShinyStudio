"""
jobs.py -- songs taken apart in the background, for the server (server.py) and the
Shiny module (rockshiny_studio/shiny): one at a time (memory), results kept in a
cache folder keyed by the file's md5 (a song uploaded again is not analysed again).

  jobs = Jobs(cache_dir, url_prefix="/studio-cache/")
  jid = jobs.submit("/tmp/upload.mp3", "My Song.mp3", song_id="local-abc")
  jobs.status(jid)   # {state: queued | running | done | error, log: [...], progress, result | error}

A result: {song: {id, title, duration, url}, analysis: "<prefix><key>/analysis.js",
presets: [preset, ...], riffs: [riff, ...], engine} -- the presets' samples at
"<prefix><key>/presets/samples/<id>.js", the lanes' stems at "<prefix><key>/<lane>.js".
Songs are taken apart by Demucs when it can run here (stems.py), else by the numpy engine.
"""
import json
import os
import shutil
import threading
import time
import traceback
import uuid

from .sampler import load_preset, slug
from .timbre import file_md5

STEPS = ["decoding", "Demucs", "sharing", "separating", "finding notes", "the drums", "finding the beat", "stem"]


class Jobs:
    def __init__(self, cache_dir, url_prefix="/studio-cache/", engine="auto", quality=None):
        # songs opened in the page: Demucs' fast quality unless ROCKSHINY_DEMUCS_QUALITY says otherwise
        self.cache_dir, self.prefix, self.engine = cache_dir, url_prefix, engine
        self.quality = quality or os.environ.get("ROCKSHINY_DEMUCS_QUALITY") or "fast"
        os.makedirs(cache_dir, exist_ok=True)
        self.jobs, self.lock, self.run_lock = {}, threading.Lock(), threading.Lock()

    def submit(self, path, name, song_id=None, keep_file=False):
        """Take a song apart in a thread; returns the job's id. The file is moved into the cache."""
        jid = uuid.uuid4().hex[:12]
        job = dict(id=jid, state="queued", log=["waiting for the analysis before it"], progress=0.0, name=name, song_id=song_id,
                   started=time.time())
        with self.lock:
            self.jobs[jid] = job
        threading.Thread(target=self._run, args=(job, path, keep_file), name="rockshiny-studio-job", daemon=True).start()
        return jid

    def status(self, jid):
        with self.lock:
            j = self.jobs.get(jid)
            return dict(j) if j else None

    def _say(self, job, msg):
        msg = msg.strip()
        job["log"].append(msg)
        for i, k in enumerate(STEPS):
            if msg.startswith(k):
                job["progress"] = max(job["progress"], (i + 1) / (len(STEPS) + 1))

    def _run(self, job, path, keep_file):
        with self.run_lock:
            job["state"] = "running"
            try:
                job["result"] = self.decompose(path, job["name"], job.get("song_id"), lambda *m: self._say(job, " ".join(str(x) for x in m)))
                job["state"], job["progress"] = "done", 1.0
                job["log"].append("done")
            except Exception as e:                                   # noqa: BLE001 -- reported to the page
                traceback.print_exc()
                job["state"], job["error"] = "error", str(e) or type(e).__name__
            finally:
                if not keep_file and os.path.exists(path):
                    try:
                        os.remove(path)
                    except OSError:
                        pass

    def decompose(self, path, name, song_id=None, log=None):
        """Take a song apart (or find it in the cache): the result the page reads."""
        from .decompose import ANALYSIS_FORMAT, decompose, write_analysis
        from .riffs import song_riffs
        key = file_md5(path)
        title = os.path.splitext(os.path.basename(name))[0].replace("_", " ").replace("-", " ").strip() or "Song"
        sid = song_id or "song-" + key[:10]
        outdir = os.path.join(self.cache_dir, key)
        presets_dir = os.path.join(outdir, "presets")
        done = os.path.join(outdir, "analysis.json")
        ext = os.path.splitext(name)[1].lower() or ".audio"
        if os.path.exists(done):
            with open(done, encoding="utf-8") as f:
                if json.load(f).get("format") != ANALYSIS_FORMAT:          # taken apart by an older version: again
                    shutil.rmtree(outdir, ignore_errors=True)
        if os.path.exists(done):
            if log:
                log("taken apart before: from the cache")
            with open(done, encoding="utf-8") as f:
                pay = json.load(f)
            pay["song"] = dict(pay["song"], id=sid, title=title)
            write_analysis(pay, outdir)                               # (the page waits for this song id)
        else:
            tmp = outdir + ".partial"
            shutil.rmtree(tmp, ignore_errors=True)
            an = decompose(path, song=dict(id=sid, title=title, file=os.path.basename(name), stems_key=key), log=log, engine=self.engine,
                           demucs_quality=self.quality)
            for ln in an.lanes:                                       # preset ids of uploads: unique to the file
                if ln.preset and not ln.preset["id"].endswith(key[:6]):
                    ln.preset["id"] = "%s-%s" % (ln.preset["id"], key[:6])
            if log:
                log("lane audio")
            pay0 = an.write(tmp, presets_dir=os.path.join(tmp, "presets"))
            song_riffs(pay0, tmp)
            shutil.copyfile(path, os.path.join(tmp, "song" + ext))             # (the page plays it from here)
            shutil.rmtree(outdir, ignore_errors=True)
            os.replace(tmp, outdir)
            with open(done, encoding="utf-8") as f:
                pay = json.load(f)
        return self.result(key, pay)

    def result(self, key, pay):
        base = "%s%s/" % (self.prefix, key)
        audio = [f for f in os.listdir(os.path.join(self.cache_dir, key)) if f.startswith("song.")]
        presets = []
        pdir = os.path.join(self.cache_dir, key, "presets")
        for d, _dirs, files in os.walk(pdir):
            if os.path.basename(d) == "samples":
                continue
            for f in sorted(files):
                if f.endswith(".json"):
                    p = load_preset(os.path.join(d, f))
                    rel = p["sampler"].get("samples")
                    if rel:
                        p["sampler"]["samples"] = base + "presets/" + rel
                        p["sampler"]["samplesId"] = os.path.splitext(os.path.basename(rel))[0]
                    presets.append(p)
        song = dict(pay["song"], lanes=len(pay["lanes"]), analysis=base + "analysis.js")
        if audio:
            song["url"] = base + audio[0]
        riffs = []
        rp = os.path.join(self.cache_dir, key, "riffs.json")
        if os.path.exists(rp):
            with open(rp, encoding="utf-8") as f:
                riffs = json.load(f).get("riffs") or []
        return dict(song=song, analysis=base + "analysis.js", presets=presets, riffs=riffs, key=key, engine=pay.get("engine"))
