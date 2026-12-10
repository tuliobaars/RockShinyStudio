"""
audio_io.py -- any audio file in, compressed audio out.

Songs come as MP3, AAC / M4A, Ogg, Opus, FLAC or WAV: they are decoded to samples
(float32, frames x channels) by FFmpeg on the fly -- the analysis needs PCM, the
repository keeps the compressed files. WAV files are read directly (wav.py) and need
no FFmpeg. Samples go out as MP3 (the one compressed format every browser decodes,
open-source Chromium included, and whose encoder delay browsers trim: a sample's
attack stays where it was), for the sampler presets and the components of a song.

  x, sr = load_audio("studio/songs/edyn.mp3", mono=True)
  x, sr = load_audio("song.m4a", start=30.0, end=45.0)
  data = encode_mp3(x, sr, bitrate=96)          # bytes
  info = audio_info("song.mp3")                 # {duration, sampleRate, channels, codec}

FFmpeg is found on the PATH (or the FFMPEG environment variable).
"""
import json
import os
import shutil
import subprocess
import tempfile

import numpy as np

from .wav import WavError, read_wav, wav_info, write_wav

AUDIO_EXTENSIONS = (".wav", ".wave", ".mp3", ".m4a", ".aac", ".mp4", ".ogg", ".oga", ".opus", ".flac", ".webm", ".aif", ".aiff")
MIME = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".mp4": "audio/mp4", ".ogg": "audio/ogg",
        ".oga": "audio/ogg", ".opus": "audio/ogg", ".flac": "audio/flac", ".wav": "audio/wav", ".wave": "audio/wav",
        ".webm": "audio/webm", ".aif": "audio/aiff", ".aiff": "audio/aiff"}


class AudioError(ValueError):
    """An audio file that cannot be read (or FFmpeg missing for a compressed one)."""


def ffmpeg():
    p = os.environ.get("FFMPEG")
    if p and os.path.exists(p):
        return p
    return shutil.which("ffmpeg")


def ffprobe():
    f = ffmpeg()
    if f:
        p = os.path.join(os.path.dirname(f), "ffprobe")
        if os.path.exists(p):
            return p
    return shutil.which("ffprobe")


def is_audio(name):
    return os.path.splitext(name.lower())[1] in AUDIO_EXTENSIONS


def _is_wav(path):
    try:
        with open(path, "rb") as f:
            head = f.read(12)
        return head[:4] in (b"RIFF", b"RF64") and head[8:12] == b"WAVE"
    except OSError:
        return False


def audio_info(path):
    """Duration (s), sample rate, channels and codec of an audio file."""
    if _is_wav(path):
        try:
            i = wav_info(path)
            return dict(duration=i["frames"] / float(i["sampleRate"]), sampleRate=i["sampleRate"], channels=i["channels"],
                        codec="pcm" if i.get("encoding") != "float" else "float")
        except WavError:
            pass
    fp = ffprobe()
    if not fp:
        raise AudioError("FFmpeg (ffprobe) is needed to read %s: install it (https://ffmpeg.org) or convert the file to WAV."
                         % os.path.basename(path))
    r = subprocess.run([fp, "-v", "error", "-select_streams", "a:0", "-show_entries",
                        "stream=sample_rate,channels,codec_name:format=duration", "-of", "json", path],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise AudioError("%s: not an audio file FFmpeg can read (%s)" % (os.path.basename(path), r.stderr.strip()[-200:]))
    j = json.loads(r.stdout or "{}")
    st = (j.get("streams") or [{}])[0]
    if not st:
        raise AudioError("%s has no audio stream" % os.path.basename(path))
    return dict(duration=float((j.get("format") or {}).get("duration") or 0), sampleRate=int(st.get("sample_rate") or 0),
                channels=int(st.get("channels") or 0), codec=st.get("codec_name"))


def load_audio(path, mono=False, sr=None, start=None, end=None):
    """Samples of any audio file (or of the part from `start` to `end` s): (float32 array
    (frames, channels) -- or (frames,) with mono=True --, sample rate). WAV files are read
    directly; everything else (and resampling, sr=...) goes through FFmpeg."""
    if not os.path.exists(path):
        raise AudioError("%s: no such file" % path)
    if _is_wav(path) and sr is None:
        try:
            x, info = read_wav(path, start=start, end=end)
            rate = info["sampleRate"]
            return (x.mean(axis=1).astype(np.float32) if mono else x), rate
        except WavError:
            pass                                           # (a compressed WAV: FFmpeg decodes it)
    f = ffmpeg()
    if not f:
        raise AudioError("FFmpeg is needed to read %s (%s): install it (https://ffmpeg.org) or convert the file to WAV."
                         % (os.path.basename(path), os.path.splitext(path)[1] or "no extension"))
    info = audio_info(path)
    ch = 1 if mono else max(1, info["channels"])
    rate = int(sr or info["sampleRate"] or 44100)
    cmd = [f, "-hide_banner", "-loglevel", "error"]
    if start:
        cmd += ["-ss", "%.6f" % float(start)]
    cmd += ["-i", path]
    if end is not None:
        cmd += ["-t", "%.6f" % max(0.0, float(end) - float(start or 0))]
    cmd += ["-vn", "-f", "f32le", "-acodec", "pcm_f32le", "-ac", str(ch), "-ar", str(rate), "-"]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        raise AudioError("%s: FFmpeg could not decode it (%s)" % (os.path.basename(path), r.stderr.decode("utf-8", "replace").strip()[-300:]))
    x = np.frombuffer(r.stdout, dtype="<f4")
    x = x[: len(x) // ch * ch].reshape(-1, ch).astype(np.float32)
    return (x[:, 0].copy() if mono else x), rate


_ENCODERS_CACHE = {}


def _has_encoder(f, name):
    if f not in _ENCODERS_CACHE:
        r = subprocess.run([f, "-hide_banner", "-encoders"], capture_output=True, text=True)
        _ENCODERS_CACHE[f] = r.stdout or ""
    return f" {name} " in _ENCODERS_CACHE[f]


def encode(x, sr, fmt="mp3", bitrate=96, stereo=None, path=None, vbr=None, rate=None):
    """Samples (frames,) or (frames, channels) -> compressed bytes (fmt mp3 | ogg | m4a | flac |
    wav), or written to `path` (and the path returned). bitrate in kbit/s; vbr: an MP3 VBR
    quality (0 best .. 9 smallest) instead; rate: resample to this rate."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim == 1:
        x = x[:, None]
    if stereo is False and x.shape[1] > 1:
        x = x.mean(axis=1, keepdims=True)
    peak = float(np.max(np.abs(x))) if x.size else 0.0
    if peak > 1.0:
        x = x / peak                                       # (never clip)
    tmp = tempfile.mkdtemp(prefix="rs-encode-")
    try:
        src = os.path.join(tmp, "in.wav")
        write_wav(src, x, int(sr), bits=16 if fmt != "flac" else 24)
        if fmt == "wav":
            out = src
        else:
            f = ffmpeg()
            if not f:
                raise AudioError("FFmpeg is needed to encode %s" % fmt)
            out = os.path.join(tmp, "out." + fmt)
            ogg_codec = (["-c:a", "libvorbis", "-b:a", "%dk" % bitrate] if _has_encoder(f, "libvorbis")
                         else ["-c:a", "libopus", "-b:a", "%dk" % bitrate])
            codec = {"mp3": ["-c:a", "libmp3lame"] + (["-q:a", str(vbr)] if vbr is not None else ["-b:a", "%dk" % bitrate]),
                     "ogg": ogg_codec,
                     "m4a": ["-c:a", "aac", "-b:a", "%dk" % bitrate, "-movflags", "+faststart"],
                     "flac": ["-c:a", "flac"]}[fmt]
            r = subprocess.run([f, "-hide_banner", "-loglevel", "error", "-y", "-i", src] + (["-ar", str(int(rate))] if rate else []) + codec + [out],
                               capture_output=True, text=True)
            if r.returncode != 0:
                raise AudioError("FFmpeg could not encode %s: %s" % (fmt, r.stderr.strip()[-300:]))
        with open(out, "rb") as fh:
            data = fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if path:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "wb") as fh:
            fh.write(data)
        return path
    return data


def encode_mp3(x, sr, bitrate=96, path=None, vbr=None, rate=None):
    return encode(x, sr, "mp3", bitrate=bitrate, path=path, vbr=vbr, rate=rate)


def encode_stem(x, sr, vbr=5, rate=None, mono=False):
    """A stem -> MP3 bytes, as it is: samples as 32-bit float (no clipping, no normalising:
    stems add up to a song, and may go over full scale where they cancel in it), VBR quality
    `vbr`, resampled to `rate` (a bass needs no 48 kHz), mixed down to mono if asked; the
    encoder's delay and padding are in the LAME header, so decoders (FFmpeg, browsers) give
    back the stem's samples in place."""
    x = np.asarray(x, dtype=np.float32)
    f = ffmpeg()
    if not f:
        raise AudioError("FFmpeg is needed to encode MP3")
    tmp = tempfile.mkdtemp(prefix="rs-stem-")
    try:
        src, out = os.path.join(tmp, "in.wav"), os.path.join(tmp, "out.mp3")
        write_wav(src, x, int(sr), bits=32, encoding="float")
        opts = (["-ar", str(int(rate))] if rate and int(rate) != int(sr) else []) + (["-ac", "1"] if mono else [])
        r = subprocess.run([f, "-hide_banner", "-loglevel", "error", "-y", "-i", src] + opts + ["-c:a", "libmp3lame", "-q:a", str(int(vbr)), out],
                           capture_output=True, text=True)
        if r.returncode != 0:
            raise AudioError("FFmpeg could not encode MP3: %s" % r.stderr.strip()[-300:])
        with open(out, "rb") as fh:
            return fh.read()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def decode_bytes(data, suffix=".mp3", mono=False, sr=None):
    """Compressed bytes (e.g. a sample of a preset) -> (samples, sample rate) (resampled to sr if given)."""
    tmp = tempfile.mkdtemp(prefix="rs-bytes-")
    try:
        p = os.path.join(tmp, "in" + suffix)
        with open(p, "wb") as f:
            f.write(data)
        return load_audio(p, mono=mono, sr=sr)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def peaks_of(x, columns=1200):
    """Min / max per column of a signal (mono), for drawing its waveform: [[lo, hi], ...]."""
    x = np.asarray(x, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    n = len(x)
    if n == 0:
        return []
    cols = min(columns, n)
    edges = np.linspace(0, n, cols + 1).astype(int)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        seg = x[a:max(b, a + 1)]
        out.append([round(float(seg.min()), 3), round(float(seg.max()), 3)])
    return out
