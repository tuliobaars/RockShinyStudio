"""
wav.py -- RIFF WAVE files in and out, with numpy only (no scipy, no soundfile).

Reads what audio tools write: integer PCM (8-bit unsigned, 16 / 24 / 32-bit
signed), IEEE float (32 / 64-bit), WAVE_FORMAT_EXTENSIBLE around either, and
RF64 (files over 4 GB). Samples come back as float32 in [-1, 1], shape
(frames, channels). A part of a long file (a region of a song) is read
without loading the rest; `peaks()` draws a whole file in blocks.

  info = wav_info("song.wav")                  # header only
  x, info = read_wav("song.wav", start=12.5, end=14.0)
  write_wav("out.wav", x, 44100, bits=24)      # the formats read_wav() reads

Compressed WAVs (mu-law, A-law, ADPCM, MP3-in-WAV) are refused with a message
saying how to convert them.
"""
import os
import struct

import numpy as np

PCM, FLOAT, EXTENSIBLE = 0x0001, 0x0003, 0xFFFE
_NAMES = {0x0002: "Microsoft ADPCM", 0x0006: "A-law", 0x0007: "mu-law", 0x0011: "IMA ADPCM", 0x0055: "MP3"}


class WavError(ValueError):
    """A file that is not a WAV this module can read (the message says why)."""


def _chunks(f, size):
    """Yield (id, offset of the chunk's data, declared size) for every chunk after the RIFF header."""
    pos = 12
    while pos + 8 <= size:
        f.seek(pos)
        head = f.read(8)
        if len(head) < 8:
            return
        cid, n = head[:4], struct.unpack("<I", head[4:])[0]
        yield cid, pos + 8, n
        pos += 8 + n + (n & 1)                       # chunks are word-aligned


def wav_info(path):
    """The header of a WAV file: a dict with sampleRate, channels, bits, encoding
    ("pcm" | "float"), frames, duration (s), blockAlign, dataOffset, truncated."""
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        head = f.read(12)
        if len(head) < 12 or head[8:12] != b"WAVE" or head[:4] not in (b"RIFF", b"RF64"):
            if head[:4] == b"RIFX":
                raise WavError(f"{os.path.basename(path)} is a big-endian (RIFX) WAV; convert it: ffmpeg -i in.wav -c:a pcm_s16le out.wav")
            raise WavError(f"{os.path.basename(path)} is not a WAV file (no RIFF/WAVE header)")
        rf64 = head[:4] == b"RF64"
        fmt = data = None
        ds64_data = None
        for cid, off, n in _chunks(f, size):
            if cid == b"ds64" and rf64:
                f.seek(off)
                b = f.read(min(n, 28))
                if len(b) >= 16:
                    ds64_data = struct.unpack("<Q", b[8:16])[0]
            elif cid == b"fmt ":
                f.seek(off)
                fmt = f.read(min(n, 40))
            elif cid == b"data":
                data = (off, n)
                break                                 # the sample data is the last chunk we need
    if fmt is None or len(fmt) < 16:
        raise WavError(f"{os.path.basename(path)} has no format chunk")
    if data is None:
        raise WavError(f"{os.path.basename(path)} has no sample data")
    tag, channels, rate, _byte_rate, block, bits = struct.unpack("<HHIIHH", fmt[:16])
    if tag == EXTENSIBLE:
        if len(fmt) < 40:
            raise WavError(f"{os.path.basename(path)}: truncated WAVE_FORMAT_EXTENSIBLE header")
        tag = struct.unpack("<H", fmt[24:26])[0]     # the sub-format GUID starts with the real tag
    if tag not in (PCM, FLOAT):
        what = _NAMES.get(tag, f"format 0x{tag:04x}")
        raise WavError(f"{os.path.basename(path)} is compressed ({what}); convert it to PCM first: "
                       "ffmpeg -i in.wav -c:a pcm_s16le out.wav")
    if tag == PCM and bits not in (8, 16, 24, 32):
        raise WavError(f"{os.path.basename(path)}: {bits}-bit PCM is not supported (8, 16, 24 or 32)")
    if tag == FLOAT and bits not in (32, 64):
        raise WavError(f"{os.path.basename(path)}: {bits}-bit float is not supported (32 or 64)")
    if channels < 1 or rate < 1:
        raise WavError(f"{os.path.basename(path)}: invalid header ({channels} channels, {rate} Hz)")
    if block != channels * bits // 8:
        block = channels * bits // 8                 # some writers get blockAlign wrong; the layout is fixed
    off, n = data
    if rf64 and n == 0xFFFFFFFF and ds64_data is not None:
        n = ds64_data
    avail = size - off
    # a size of 0 or 0xFFFFFFFF (a recorder that never finished the header) means "to the end of the file"
    truncated = n > avail and n != 0xFFFFFFFF
    if n == 0 or n > avail:
        n = avail
    frames = n // block
    return {"sampleRate": int(rate), "channels": int(channels), "bits": int(bits),
            "encoding": "float" if tag == FLOAT else "pcm", "frames": int(frames),
            "duration": frames / float(rate), "blockAlign": int(block), "dataOffset": int(off),
            "truncated": bool(truncated)}


def _decode(raw, info):
    """Raw little-endian sample bytes -> float32 array (frames, channels)."""
    bits, ch = info["bits"], info["channels"]
    if info["encoding"] == "float":
        x = np.frombuffer(raw, dtype="<f4" if bits == 32 else "<f8").astype(np.float32)
    elif bits == 8:
        x = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif bits == 16:
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif bits == 24:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3).astype(np.int32)
        v = b[:, 0] | (b[:, 1] << 8) | (b[:, 2] << 16)
        v = np.where(v >= 1 << 23, v - (1 << 24), v)
        x = v.astype(np.float32) / float(1 << 23)
    else:
        x = (np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0).astype(np.float32)
    return x.reshape(-1, ch)


def read_wav(path, start=None, end=None):
    """Samples of a WAV file (or of the part from `start` to `end` seconds) as
    float32 in [-1, 1], shape (frames, channels); returns (samples, info).
    `info` is wav_info() plus `start` (s) of the first frame returned."""
    info = wav_info(path)
    sr, total = info["sampleRate"], info["frames"]
    i0 = 0 if start is None else int(round(max(0.0, float(start)) * sr))
    i1 = total if end is None else int(round(max(0.0, float(end)) * sr))
    i0, i1 = min(i0, total), min(max(i1, i0), total)
    with open(path, "rb") as f:
        f.seek(info["dataOffset"] + i0 * info["blockAlign"])
        raw = f.read((i1 - i0) * info["blockAlign"])
    raw = raw[: len(raw) // info["blockAlign"] * info["blockAlign"]]
    x = _decode(raw, info)
    return x, dict(info, start=i0 / float(sr))


def peaks(path, columns=1200, block_frames=1 << 20):
    """Min / max of the mono mix in `columns` equal slices of the whole file
    (the waveform overview), read in blocks so long songs never sit in memory
    whole. Returns (mins, maxs) float32 arrays; fewer columns for tiny files."""
    info = wav_info(path)
    total = info["frames"]
    columns = max(1, min(int(columns), total)) if total else 0
    mins = np.zeros(columns, np.float32)
    maxs = np.zeros(columns, np.float32)
    if not columns:
        return mins, maxs
    edges = (np.arange(columns + 1, dtype=np.int64) * total) // columns
    mins[:] = np.inf
    maxs[:] = -np.inf
    with open(path, "rb") as f:
        pos = 0
        while pos < total:
            n = min(block_frames, total - pos)
            f.seek(info["dataOffset"] + pos * info["blockAlign"])
            x = _decode(f.read(n * info["blockAlign"]), info).mean(axis=1)
            n = len(x)
            if not n:
                break
            # the columns this block touches, as contiguous slices of it (edges are strictly increasing)
            c0 = int(np.searchsorted(edges, pos, side="right") - 1)
            c1 = int(np.searchsorted(edges, pos + n - 1, side="right") - 1)
            starts = np.maximum(edges[c0:c1 + 1], pos) - pos
            np.minimum(mins[c0:c1 + 1], np.minimum.reduceat(x, starts), out=mins[c0:c1 + 1])
            np.maximum(maxs[c0:c1 + 1], np.maximum.reduceat(x, starts), out=maxs[c0:c1 + 1])
            pos += n
    empty = ~np.isfinite(mins)
    mins[empty] = 0
    maxs[empty] = 0
    return mins, maxs


def write_wav(path, x, sr, bits=16, encoding="pcm", extensible=False):
    """Write samples (frames,) or (frames, channels), float in [-1, 1], as a WAV:
    integer PCM (bits 8 / 16 / 24 / 32) or IEEE float (encoding="float", bits 32 / 64);
    `extensible` writes a WAVE_FORMAT_EXTENSIBLE header (as many DAWs do)."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim == 1:
        x = x[:, None]
    frames, ch = x.shape
    if encoding == "float":
        if bits not in (32, 64):
            raise ValueError("float WAVs are 32 or 64-bit")
        raw = x.astype("<f4" if bits == 32 else "<f8").tobytes()
        tag = FLOAT
    else:
        if bits not in (8, 16, 24, 32):
            raise ValueError("PCM WAVs are 8, 16, 24 or 32-bit")
        y = np.clip(x, -1.0, 1.0)
        if bits == 8:
            raw = np.clip(np.round(y * 128.0 + 128.0), 0, 255).astype(np.uint8).tobytes()
        elif bits == 16:
            raw = np.clip(np.round(y * 32768.0), -32768, 32767).astype("<i2").tobytes()
        elif bits == 24:
            v = np.clip(np.round(y * 8388608.0), -8388608, 8388607).astype(np.int32).reshape(-1)
            v = np.where(v < 0, v + (1 << 24), v).astype(np.uint32)
            b = np.stack([v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF], axis=1).astype(np.uint8)
            raw = b.tobytes()
        else:
            raw = np.clip(np.round(y * 2147483648.0), -2147483648, 2147483647).astype("<i4").tobytes()
        tag = PCM
    block = ch * bits // 8
    if extensible:
        guid_tail = b"\x00\x00\x00\x00\x10\x00\x80\x00\x00\xaa\x00\x38\x9b\x71"
        fmt = struct.pack("<HHIIHHHHI", EXTENSIBLE, ch, sr, sr * block, block, bits, 22, bits,
                          (1 << ch) - 1 if ch <= 18 else 0) + struct.pack("<H", tag) + guid_tail
    else:
        fmt = struct.pack("<HHIIHH", tag, ch, sr, sr * block, block, bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt
    if tag == FLOAT:                                  # non-PCM formats carry a 'fact' chunk (frame count)
        body += b"fact" + struct.pack("<II", 4, frames)
    body += b"data" + struct.pack("<I", len(raw)) + raw + (b"\x00" if len(raw) & 1 else b"")
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"RIFF" + struct.pack("<I", len(body)) + body)
    return path
