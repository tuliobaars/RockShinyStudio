"""
midi_export.py -- Standard MIDI File (SMF type 1) export from separated song components,
and SMF reader for round-trip checks and importing MIDI into RockShiny Studio.

  data = analysis_to_midi(payload)                   # bytes (.mid) from Analysis.payload() or analysis.json
  data = analysis_to_midi(payload, lane_ids=["bass"])# a single lane as MIDI
  parsed = read_midi(data)                           # {bpm, format, tracks: [{name, channel, program, drums, notes}]}
"""
import struct

PPQ = 480

# Lane id / category -> General MIDI program number (0-127)
GM_BY_LANE = {
    "piano": 0,
    "keys": 4,
    "guitar": 25,
    "bass": 33,
    "vocals": 52,
    "lead": 80,
    "pad": 89,
    "chords": 4,
    "pluck": 25,
    "other-pad": 89,
    "other-lead": 80,
    "other-keys": 4,
    "other-synth": 81,
    "other": 81,
}
GM_BY_CATEGORY = {
    "Keys": 0,
    "Bass": 33,
    "Pluck": 25,
    "Voice": 52,
    "Lead": 80,
    "Pad": 89,
    "Strings": 48,
    "Synth": 81,
    "Chords": 4,
    "Other": 81,
}
GM_DRUM_NOTE = {
    "kick": 36,
    "snare": 38,
    "hat": 42,
    "percussion": 56,
    "Kick": 36,
    "Snare": 38,
    "Hat": 42,
    "Percussion": 56,
}


def _vlq(n):
    n = max(0, int(n))
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.reverse()
    return bytes(out)


def _chunk(tag, data):
    return tag.encode("ascii") + struct.pack(">I", len(data)) + data


def _meta(kind, payload):
    return bytes([0xFF, kind]) + _vlq(len(payload)) + payload


def _encode_track(name, channel, events, program=None):
    """events: list of (tick, order, raw_bytes). order=0 for note-off before note-on (1) at same tick."""
    buf = bytearray()
    if name:
        buf += b"\x00" + _meta(0x03, name.encode("utf-8"))
    if program is not None and channel != 9:
        buf += b"\x00" + bytes([0xC0 | (channel & 0x0F), int(program) & 0x7F])
    events.sort(key=lambda e: (e[0], e[1]))
    last = 0
    for tick, _order, raw in events:
        buf += _vlq(max(0, tick - last)) + raw
        last = tick
    buf += b"\x00" + _meta(0x2F, b"")
    return _chunk("MTrk", bytes(buf))


def analysis_to_midi(payload, lane_ids=None, bpm=None):
    """Convert an Analysis payload dict (rockshiny-analysis/2) into Standard MIDI File bytes."""
    tempo_info = payload.get("tempo") or {}
    bpm_val = float(bpm or tempo_info.get("bpm") or 120.0)
    bpm_val = max(30.0, min(300.0, bpm_val))
    bps = bpm_val / 60.0
    us_per_quarter = int(round(60_000_000 / bpm_val))
    song_info = payload.get("song") or {}
    song_title = song_info.get("title") or song_info.get("id") or "RockShiny Studio"

    # Tempo / metadata track
    t0 = bytearray()
    t0 += b"\x00" + _meta(0x03, song_title.encode("utf-8"))
    t0 += b"\x00" + _meta(0x51, struct.pack(">I", us_per_quarter)[1:])
    t0 += b"\x00" + _meta(0x58, bytes([4, 2, 24, 8]))
    t0 += b"\x00" + _meta(0x2F, b"")
    tracks = [_chunk("MTrk", bytes(t0))]

    wanted = set(lane_ids) if lane_ids else None
    lanes = payload.get("lanes") or []

    drum_events = []
    next_ch = 0

    for ln in lanes:
        lid = ln.get("id") or ""
        if wanted is not None and lid not in wanted:
            continue
        notes = ln.get("notes") or {}
        ts = notes.get("t") or []
        ds = notes.get("d") or []
        ms = notes.get("m") or []
        vs = notes.get("v") or []
        if not ts:
            continue

        is_drum = ln.get("kind") == "hits" or lid in ("kick", "snare", "hat", "percussion")
        if is_drum:
            default_note = GM_DRUM_NOTE.get(lid, GM_DRUM_NOTE.get(ln.get("category", ""), 38))
            for i in range(len(ts)):
                t_sec = max(0.0, float(ts[i]))
                m_val = int(round(ms[i])) if i < len(ms) and ms[i] else default_note
                m_val = max(0, min(127, m_val))
                v_val = max(1, min(127, int(round((float(vs[i]) if i < len(vs) else 0.8) * 127))))
                on = int(round(t_sec * bps * PPQ))
                off = on + max(1, int(round(0.15 * bps * PPQ)))
                drum_events.append((on, 1, bytes([0x99, m_val, v_val])))
                drum_events.append((off, 0, bytes([0x89, m_val, 0])))
            continue

        if next_ch % 16 == 9:
            next_ch += 1
        ch = next_ch % 16
        next_ch += 1
        prog = GM_BY_LANE.get(lid, GM_BY_CATEGORY.get(ln.get("category", ""), 0))
        ev = []
        for i in range(len(ts)):
            t_sec = max(0.0, float(ts[i]))
            d_sec = max(0.03, float(ds[i]) if i < len(ds) else 0.25)
            m_val = max(0, min(127, int(round(ms[i])))) if i < len(ms) else 60
            v_val = max(1, min(127, int(round((float(vs[i]) if i < len(vs) else 0.8) * 127))))
            on = int(round(t_sec * bps * PPQ))
            off = max(on + 1, int(round((t_sec + d_sec) * bps * PPQ)))
            ev.append((on, 1, bytes([0x90 | ch, m_val, v_val])))
            ev.append((off, 0, bytes([0x80 | ch, m_val, 0])))
        if ev:
            tracks.append(_encode_track(ln.get("name") or lid, ch, ev, program=prog))

    if drum_events:
        tracks.append(_encode_track("Drums", 9, drum_events, program=None))

    header = _chunk("MThd", struct.pack(">HHH", 1, len(tracks), PPQ))
    return header + b"".join(tracks)


def read_midi(data):
    """Parse a Standard MIDI File (bytes) -> {bpm, format, ppq, tracks: [{name, channel, program, drums, notes}]}."""
    b = bytes(data)
    if len(b) < 14 or b[:4] != b"MThd":
        raise ValueError("not a Standard MIDI File")
    hl = struct.unpack(">I", b[4:8])[0]
    fmt, ntr, div = struct.unpack(">HHH", b[8:14])
    p = 8 + hl
    ppq = 480 if (div & 0x8000) else max(1, div)
    bpm = None
    tracks = []

    def read_vlq(pos):
        val = 0
        while pos < len(b):
            c = b[pos]
            pos += 1
            val = (val << 7) | (c & 0x7F)
            if not (c & 0x80):
                break
        return val, pos

    for _ in range(ntr):
        if p + 8 > len(b) or b[p:p + 4] != b"MTrk":
            break
        tlen = struct.unpack(">I", b[p + 4:p + 8])[0]
        p += 8
        end = min(len(b), p + tlen)
        tick = 0
        running = 0
        name = None
        chan = None
        prog = None
        active = {}
        notes = []
        while p < end:
            dt, p = read_vlq(p)
            tick += dt
            if p >= end:
                break
            st = b[p]
            if st & 0x80:
                p += 1
            else:
                st = running
            if st == 0xFF:
                if p >= end:
                    break
                mtype = b[p]
                p += 1
                mlen, p = read_vlq(p)
                mdata = b[p:p + mlen]
                p += mlen
                if mtype == 0x51 and len(mdata) == 3 and bpm is None:
                    us = (mdata[0] << 16) | (mdata[1] << 8) | mdata[2]
                    if us > 0:
                        bpm = 60_000_000.0 / us
                elif mtype == 0x03 and name is None:
                    name = mdata.decode("utf-8", "replace")
                continue
            if st in (0xF0, 0xF7):
                slen, p = read_vlq(p)
                p += slen
                continue
            running = st
            kind = st & 0xF0
            ch = (st & 0x0F) + 1
            d1 = b[p] if p < end else 0
            p += 1
            if kind in (0xC0, 0xD0):
                d2 = 0
            else:
                d2 = b[p] if p < end else 0
                p += 1
            if kind == 0xC0 and prog is None:
                prog = d1
            elif kind == 0x90 and d2 > 0:
                active[(ch, d1)] = (tick, d2)
                if chan is None:
                    chan = ch
            elif kind == 0x80 or (kind == 0x90 and d2 == 0):
                prev = active.pop((ch, d1), None)
                if prev is not None:
                    notes.append([d1, prev[0] / ppq, max(1 / 64, (tick - prev[0]) / ppq), prev[1] / 127.0])
        p = end
        if notes:
            notes.sort(key=lambda x: x[1])
            tracks.append({
                "name": name or f"Track {len(tracks) + 1}",
                "channel": chan or 1,
                "drums": (chan == 10),
                "program": prog or 0,
                "notes": notes,
            })

    return {"bpm": round(bpm or 120.0, 2), "format": fmt, "ppq": ppq, "tracks": tracks}
