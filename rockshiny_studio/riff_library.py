"""
riff_library.py -- the standard riffs and licks of RockShiny Studio (riffs.py has the format):
drum grooves of many styles, bass lines, guitar parts, keyboard comping, arpeggios, string,
brass and woodwind parts, leads -- each meant for an instrument of the library.

Written on a grid, one token per step (a 16th note unless said otherwise):

  melodic   "E2 - - . G2 . A2 -"      a note (with its octave), "-" holds the note before one
                                       more step, "." is a rest; chords "C4+E4+G4"; "^C4" accented,
                                       "_C4" soft
  drums     {"kick": "x...x...", "snare": "....X..."}   X accent, x hit, o softer, g ghost
  chords    prog(["Am", "F", "C", "G"], "x.x.x.x.x.x.x.x.")   a rhythm per bar, one chord per bar
"""
import re

from .riffs import GM, RIFF_FORMAT

NOTE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
VEL = {"X": 1.0, "x": 0.8, "o": 0.55, "g": 0.35}


def midi(name):
    """"C4" -> 60, "F#2" -> 42, "Bb1" -> 34."""
    m = re.fullmatch(r"([A-G])([#b]?)(-?\d)", name)
    if not m:
        raise ValueError("not a note: %r" % name)
    return 12 * (int(m.group(3)) + 1) + NOTE[m.group(1)] + {"#": 1, "b": -1, "": 0}[m.group(2)]


def grid(pattern, steps_per_beat=4, vel=0.8):
    """Notes of a melodic grid (see the module's docstring): [[beat, length, midi, velocity]]."""
    toks = pattern.replace("|", " ").split()
    notes, cur = [], []
    step = 1.0 / steps_per_beat
    for i, tok in enumerate(toks):
        if tok == "-":
            for n in cur:
                n[1] += step
            continue
        if tok == ".":
            cur = []
            continue
        v = vel
        if tok[0] == "^":
            v, tok = 1.0, tok[1:]
        elif tok[0] == "_":
            v, tok = 0.5, tok[1:]
        cur = [[round(i * step, 4), step, midi(t), v] for t in tok.split("+")]
        notes += cur
    return [[n[0], round(n[1], 4), n[2], n[3]] for n in notes]


def drums(rows, steps_per_beat=4):
    """Notes of a drum grid {piece: "x..."} (pieces: riffs.GM names or MIDI keys)."""
    out = []
    step = 1.0 / steps_per_beat
    for piece, pat in rows.items():
        key = GM[piece] if isinstance(piece, str) else int(piece)
        for i, ch in enumerate(pat.replace("|", "").replace(" ", "")):
            if ch in VEL:
                out.append([round(i * step, 4), round(step, 4), key, VEL[ch]])
    return sorted(out)


QUALITY = {"": [0, 4, 7], "m": [0, 3, 7], "7": [0, 4, 7, 10], "maj7": [0, 4, 7, 11], "m7": [0, 3, 7, 10], "dim": [0, 3, 6],
           "sus4": [0, 5, 7], "sus2": [0, 2, 7], "add9": [0, 4, 7, 14], "m9": [0, 3, 7, 10, 14], "maj9": [0, 4, 7, 11, 14],
           "9": [0, 4, 7, 10, 14], "13": [0, 4, 10, 14, 21], "5": [0, 7, 12], "6": [0, 4, 7, 9], "m6": [0, 3, 7, 9],
           "m7b5": [0, 3, 6, 10], "aug": [0, 4, 8]}


def chord(sym, octave=4, inversion=0, drop_root=False):
    """A chord symbol ("Am", "Cmaj7", "G7", "F#m7b5", "D/F#" ...) -> MIDI notes, root in `octave`."""
    bass = None
    if "/" in sym:
        sym, b = sym.split("/")
        bass = midi(b + str(octave - 1))
    m = re.fullmatch(r"([A-G][#b]?)(.*)", sym)
    root = midi(m.group(1) + str(octave))
    ns = [root + i for i in QUALITY[m.group(2)]]
    if drop_root:
        ns = ns[1:]
    for _ in range(inversion):
        ns = ns[1:] + [ns[0] + 12]
    if bass is not None:
        ns = [bass] + ns
    return ns


def prog(chords, rhythm, octave=4, vel=0.8, inversions=None, steps_per_beat=4, bass=None):
    """Chords (one per bar) played on a rhythm ("x" a hit, "-" held, "." rest; the same every bar).
    bass: also the root an octave (or two) down, on the first hit of each bar."""
    notes = []
    step = 1.0 / steps_per_beat
    per_bar = len(rhythm.replace(" ", ""))
    r = rhythm.replace(" ", "")
    for b, sym in enumerate(chords):
        ns = chord(sym, octave, (inversions or [0] * len(chords))[b])
        hits = []
        i = 0
        while i < len(r):
            if r[i] in "xX^_o":
                j = i + 1
                while j < len(r) and r[j] == "-":
                    j += 1
                hits.append((i, j - i, {"X": 1.0, "^": 1.0, "o": 0.55, "_": 0.5}.get(r[i], vel)))
                i = j
            else:
                i += 1
        for st, ln, v in hits:
            for n in ns:
                notes.append([round((b * per_bar + st) * step, 4), round(ln * step, 4), n, v])
        if bass is not None and hits:
            notes.append([round((b * per_bar + hits[0][0]) * step, 4), round(per_bar * step, 4), chord(sym, octave)[0] - 12 * bass, vel])
    return sorted(notes)


def arp(chords, order, steps_per_beat=4, octave=4, length=1, vel=0.8, accent_every=None):
    """An arpeggio: each bar, the chord's notes in `order` (indices; 4+ wrap an octave up), one per step."""
    notes = []
    step = 1.0 / steps_per_beat
    for b, sym in enumerate(chords):
        ns = chord(sym, octave)
        for i, k in enumerate(order):
            if k is None:
                continue
            n = ns[k % len(ns)] + 12 * (k // len(ns))
            v = 1.0 if accent_every and i % accent_every == 0 else vel
            notes.append([round((b * len(order) + i) * step, 4), round(length * step, 4), n, v])
    return notes


def R(rid, name, category, style, bpm, notes, preset, bars=None, key=None, swing=0.0, tags=(), beats=4, text=""):
    if bars is None:
        end = max(n[0] + n[1] for n in notes)
        bars = max(1, int(-(-end // beats)))
    return dict(format=RIFF_FORMAT, id=rid, name=name, category=category, style=style, tags=list(tags), bpm=bpm, bars=bars, beats=beats,
                swing=swing, key=key, scale=None, preset=preset, notes=notes, description=text, source=None)


def LIBRARY():
    E = []
    # ---- drum grooves ----------------------------------------------------------------------------------------------
    E += [
        R("rock-beat", "Rock Beat", "Drums", "Rock", 110, drums({"kick": "x.......x.x.....", "snare": "....X.......X...", "hat": "x.x.x.x.x.x.x.x."}),
          "acoustic-kit", text="The backbeat: kick on 1 and 3 (and the and of 3), snare on 2 and 4, eighths on the hi-hat."),
        R("driving-rock", "Driving Rock", "Drums", "Rock", 132, drums({"kick": "x.x.....x.x.....", "snare": "....X.......X...", "hat": "X.x.X.x.X.x.X.x.",
                                                                          "crash": "x..............."}), "rock-room"),
        R("halftime-rock", "Half-Time Rock", "Drums", "Rock", 80, drums({"kick": "x.....x...x.....", "snare": "........X.......", "hat": "x.x.x.x.x.x.x.x."}),
          "rock-room", text="The snare only on 3: heavy and slow."),
        R("pop-beat", "Pop Beat", "Drums", "Pop", 100, drums({"kick": "x.....x.x.......", "snare": "....x.......x...", "hat": "xoxoxoxoxoxoxoxo"}),
          "acoustic-kit"),
        R("motown-beat", "Motown Snare", "Drums", "Soul", 120, drums({"kick": "x.....x.x.....x.", "snare": "x...x...x...x...", "tamb": "....x.......x...",
                                                                       "hat": "x.x.x.x.x.x.x.x."}), "acoustic-kit", text="The snare on every beat, tambourine on 2 and 4."),
        R("four-on-floor", "Four on the Floor", "Drums", "House", 124, drums({"kick": "x...x...x...x...", "clap": "....x.......x...", "open": "..x...x...x...x.",
                                                                               "hat": "x.x.x.x.x.x.x.x."}), "dance-kit", text="The kick on every beat, open hats on the off-beats: house."),
        R("techno-groove", "Techno Groove", "Drums", "Techno", 132, drums({"kick": "X...x...X...x...", "clap": "....x.......x...", "open": "..x...x...x...x.",
                                                                            "hat": "xxxxxxxxxxxxxxxx", "ride": "x.x.x.x.x.x.x.x."}), "techno-kit"),
        R("disco-beat", "Disco", "Drums", "Disco", 118, drums({"kick": "x...x...x...x...", "snare": "....x.......x...", "open": "..x...x...x...x.",
                                                                "hat": "x.x.x.x.x.x.x.x."}), "707-kit"),
        R("funk-ghost", "Funk with Ghost Notes", "Drums", "Funk", 100, drums({"kick": "x..x..x...x..x..", "snare": "....X..g.g..X..g",
                                                                               "hat": "xoxoxoxoxoxoxoxo"}), "funk-kit", text="Ghost notes on the snare between the backbeats."),
        R("boom-bap", "Boom Bap", "Drums", "Hip hop", 90, drums({"kick": "x......x.x......", "snare": "....X.......X...", "hat": "x.x.x.x.x.x.x.x."}),
          "lofi-kit", swing=0.55, text="Hip hop's classic: a swung hi-hat over a heavy kick and snare."),
        R("trap-beat", "Trap", "Drums", "Trap", 140,
          drums({"kick2": "x.....x...x.....", "snare": "........X......."}) + drums({"hat": "x...x...x...x...x...x...xxxxx.x."}, steps_per_beat=8),
          "trap-kit", text="Half-time snare on 3, an 808 kick, a hi-hat roll."),
        R("reggae-one-drop", "One Drop", "Drums", "Reggae", 76, drums({"kick": "........x.......", "rim": "........x.......", "hat": "x.x.x.x.x.x.x.x."}),
          "reggae-kit", swing=0.6, text="Nothing on the one: kick and rim together on 3."),
        R("bossa-nova", "Bossa Nova", "Drums", "Latin", 140, drums({"kick": "x..xx..xx..xx..x" * 2, "rim": "x..x..x...x..x..x..x..x...x..x..",
                                                                     "hat": "x.x.x.x.x.x.x.x." * 2}), "jazz-brushes", bars=2,
          text="The rim plays the bossa clave over a steady kick."),
        R("blues-shuffle", "Blues Shuffle", "Drums", "Blues", 96, drums({"kick": "x.....x.....", "snare": "...x.....x..", "hat": "x.xx.xx.xx.x"}, steps_per_beat=3),
          "acoustic-kit", text="Triplet feel: every beat long-short."),
        R("jazz-ride", "Jazz Swing", "Drums", "Jazz", 150, drums({"ride": "x..x.xx..x.x", "pedal": "...x.....x..", "kick": "g.....g....."}, steps_per_beat=3),
          "jazz-brushes", text="Ding, ding-a-ding on the ride, the hi-hat foot on 2 and 4."),
        R("brush-ballad", "Brush Ballad", "Drums", "Jazz", 70, drums({40: "x...x...x...x...", "kick": "x.......x.......", "snare": "....o.......o..."}),
          "jazz-brushes", text="A brush swishing on every beat."),
        R("metal-double", "Double Kick", "Drums", "Metal", 120, drums({"kick": "xxxxxxxxxxxxxxxx", "snare": "....X.......X...", "china": "x...x...x...x...",
                                                                        "crash": "x..............."}), "rock-room"),
        R("dnb-two-step", "Drum and Bass", "Drums", "Drum and bass", 174, drums({"kick": "x.........x.....", "snare": "....X.......X...", "hat": "x.xxx.x.x.xxx.x."}),
          "breakbeat-kit"),
        R("breakbeat", "Funky Break", "Drums", "Breakbeat", 100, drums({"kick": "x.x.......xx....", "snare": "....X..g.g..X..g", "hat": "x.x.x.x.x.x.x.x.",
                                                                         "open": "..............x."}), "breakbeat-kit", text="A sampled funk break's pattern, to chop."),
        R("afrobeat", "Afrobeat", "Drums", "Afrobeat", 110, drums({"kick": "x..x..x...x..x..", "snare": "..g.X..g..g.X..g", "hat": "xxxxxxxxxxxxxxxx",
                                                                    "cowbell": "x.x.xx.x.x.xx.x."}), "funk-kit"),
        R("electro-808", "808 Electro", "Drums", "Electro", 112, drums({"kick": "x......x..x.....", "clap": "....x.......x...", "hat": "xxxxxxxxxxxxxxxx",
                                                                         "cowbell": "..x.......x....."}), "electronic-kit"),
        R("lofi-chill", "Lo-Fi Chill", "Drums", "Lo-fi", 82, drums({"kick": "x.......xx......", "snare": "....x.......x...", "hat": "x.x.x.x.x.x.x.xo",
                                                                     "shaker": "..x...x...x...x."}), "lofi-kit", swing=0.62),
        R("eighties-pop", "80s Pop", "Drums", "Pop", 118, drums({"kick": "x.....x...x.....", "snare": "....X.......X...", "hat": "xxxxxxxxxxxxxxxx",
                                                                   "clap": "....x.......x..."}), "linn-kit"),
        R("rhythm-box", "Rhythm Box Rumba", "Drums", "Vintage", 112, drums({"kick": "x..x....x..x....", "rim": "...x..x....x..x.", "hat": "x.x.x.x.x.x.x.x.",
                                                                             61: "..x...x...x...x."}), "vintage-rhythm"),
        R("son-clave", "Son Clave and Tumbao", "Drums", "Latin", 100,
          drums({"claves": "x..x..x.....x.x.x..x..x.....x.x.", 58: "......x.......x.......x.......x.", 63: "..............xx..............xx",
                 62: "x...x...x...x...x...x...x...x...", "cowbell": "x.x.x.x.x.x.x.x.x.x.x.x.x.x.x.x."}),
          "latin-percussion", bars=2, text="The 3-2 son clave over a conga tumbao."),
        R("djembe-groove", "Djembe Groove", "Drums", "West African", 104, drums({36: "x.....x...x.....", 38: "..x.x...x...x.x.", 40: "....X.......X...",
                                                                                  82: "xxxxxxxxxxxxxxxx"}), "hand-percussion"),
        R("cajon-pop", "Cajon Pop", "Drums", "Acoustic", 96, drums({41: "x.....x.x.......", 43: "....X.......X...", 82: "x.x.x.x.x.x.x.x."}),
          "hand-percussion"),
    ]
    # ---- bass lines ----------------------------------------------------------------------------------------------------
    E += [
        R("rock-eighths", "Rock Eighths", "Bass", "Rock", 120, grid("E1 - E1 - E1 - E1 - E1 - E1 - E1 - E1 - | G1 - G1 - G1 - G1 - A1 - A1 - A1 - A1 -"),
          "pick-bass", key=midi("E1"), text="Straight eighths on the root."),
        R("root-fifth", "Root and Fifth", "Bass", "Country", 110, grid("C2 - - - G1 - - - C2 - - - G1 - - - | F1 - - - C2 - - - G1 - - - D2 - - -"),
          "finger-bass", key=midi("C2")),
        R("disco-octaves", "Disco Octaves", "Bass", "Disco", 118, grid("A1 . A2 . A1 . A2 . A1 . A2 . A1 . A2 . | G1 . G2 . G1 . G2 . F1 . F2 . E1 . E2 ."),
          "finger-bass", key=midi("A1"), text="Octave jumps on the eighths: the disco bass."),
        R("walking-bass", "Walking Bass (ii-V-I)", "Bass", "Jazz", 140,
          grid("D2 - - - F2 - - - A2 - - - C3 - - - | G1 - - - B1 - - - D2 - - - F2 - - - | C2 - - - E2 - - - G2 - - - A2 - - - | C2 - - - B1 - - - A1 - - - Ab1 - - -"),
          "upright-bass", key=midi("C2"), text="A note on every beat, walking through Dm7 - G7 - Cmaj7."),
        R("funk-sixteenths", "Funk Sixteenths", "Bass", "Funk", 100, grid("^E1 . . E2 . E1 . . G1 . A1 . E1 . D2 . | ^E1 . . E2 . E1 . G1 . . A1 . B1 . D2 ."),
          "slap-bass", key=midi("E1")),
        R("reggae-bass", "Reggae Bass", "Bass", "Reggae", 76, grid("A1 - - . . . . . C2 - D2 - E2 - - . | G1 - - . . . . . G1 - A1 - C2 - - ."),
          "dub-bass", key=midi("A1"), swing=0.6),
        R("synthwave-pulse", "Synthwave Pulse", "Bass", "Synthwave", 100,
          grid(" ".join(["A1"] * 8 + ["F1"] * 8 + ["C2"] * 8 + ["G1"] * 8), steps_per_beat=2), "moog-bass", key=midi("A1"),
          text="Driving eighths through Am - F - C - G."),
        R("house-offbeat", "House Off-Beat", "Bass", "House", 124, grid(". . A1 . . . A1 . . . A1 . . . A1 . | . . F1 . . . F1 . . . G1 . . . G1 ."),
          "pluck-bass", key=midi("A1")),
        R("acid-line", "Acid Line", "Bass", "Acid", 130, grid("C2 C2 C3 C2 . C2 Eb2 C2 C3 . G1 C2 . Bb1 C2 C3"), "acid-bass", key=midi("C2")),
        R("boogie-bass", "Boogie Shuffle", "Bass", "Blues", 96, grid("E1 . E1 G#1 . G#1 B1 . B1 C#2 . C#2 | A1 . A1 C#2 . C#2 E2 . E2 F#2 . F#2", steps_per_beat=3),
          "finger-bass", key=midi("E1"), text="The boogie-woogie walk, in triplets."),
        R("motown-bass", "Motown Melodic", "Bass", "Soul", 112, grid("C2 . . C2 E2 . G2 . A2 . G2 . E2 . D2 . | F1 . . F1 A1 . C2 . D2 . C2 . A1 . G1 ."),
          "finger-bass", key=midi("C2")),
        R("trap-808", "808 Slides", "Bass", "Trap", 140, grid("C1 - - - - - - - - - C1 - - - D#1 - | G0 - - - - - - - - - G0 - A#0 - C1 -"), "808-bass",
          key=midi("C1")),
        R("dubstep-growl", "Half-Time Growl", "Bass", "Dubstep", 140, grid("F1 - - - - - - - . . F1 - G#1 - - - | C1 - - - - - - - . . C1 - D#1 - C1 -"),
          "growl-bass", key=midi("F1")),
        R("tumbao-bass", "Tumbao", "Bass", "Latin", 100, grid(". . . . . . C2 - . . . . G1 - - - | . . . . . . F1 - . . . . C2 - - -"), "upright-bass",
          key=midi("C2"), text="Salsa's anticipated bass: on the and of 2 and on 4."),
        R("octave-house", "Octave Pump", "Bass", "EDM", 126, grid(". . F1 F2 . . F1 F2 . . F1 F2 . . F1 F2 | . . D#1 D#2 . . D#1 D#2 . . C1 C2 . . C1 C2"),
          "reese-bass", key=midi("F1")),
    ]
    # ---- guitars -------------------------------------------------------------------------------------------------------
    pc = lambda r, f: "%s+%s" % (r, f)
    E += [
        R("power-chords", "Power Chords", "Guitar", "Rock", 120,
          grid(" ".join([pc("E2", "B2"), "-"] * 4 + [pc("G2", "D3"), "-"] * 2 + [pc("A2", "E3"), "-"] * 2), steps_per_beat=2), "distortion-guitar",
          key=midi("E2")),
        R("palm-gallop", "Palm-Muted Gallop", "Guitar", "Metal", 140, grid("E2 . E2 E2 E2 . E2 E2 E2 . E2 E2 G2 . F#2 F#2"), "muted-guitar", key=midi("E2")),
        R("blues-riff", "Blues Shuffle Riff", "Guitar", "Blues", 96,
          grid(" ".join(["A2+E3 - A2+E3", "A2+F#3 - A2+F#3", "A2+E3 - A2+E3", "A2+F#3 - A2+F#3"]), steps_per_beat=3), "crunch-guitar", key=midi("A2"),
          text="The boogie shuffle on two strings: fifth and sixth, long-short."),
        R("funk-chank", "Funk Chank", "Guitar", "Funk", 100,
          grid("^E3+G#3+D4+F#4 . _E3+G#3+D4+F#4 _E3+G#3+D4+F#4 . E3+G#3+D4+F#4 . _E3+G#3+D4+F#4 ^E3+G#3+D4+F#4 . _E3+G#3+D4+F#4 . E3+G#3+D4+F#4 _E3+G#3+D4+F#4 . ."),
          "funk-guitar", key=midi("E3"), text="Sixteenth-note scratches on an E9."),
        R("reggae-skank", "Reggae Skank", "Guitar", "Reggae", 76, prog(["Am", "D", "Am", "E"], "....x.......x...", octave=4), "clean-guitar", key=midi("A3"),
          swing=0.6, text="Chords on the off-beat, upstrokes."),
        R("indie-arpeggio", "Indie Arpeggio", "Guitar", "Indie", 120, arp(["Cadd9", "G", "Em", "D"], [0, 2, 1, 3, 2, 1, 0, 2], steps_per_beat=2, octave=3, length=2),
          "clean-guitar", key=midi("C3")),
        R("boom-chick", "Boom-Chick", "Guitar", "Country", 110, grid("C3 . C4+E4+G4 . G2 . C4+E4+G4 . C3 . C4+E4+G4 . G2 . C4+E4+G4 ."), "steel-guitar",
          key=midi("C3"), text="Bass note, strum, bass note, strum."),
        R("pop-strum", "Pop Strum", "Guitar", "Pop", 100, prog(["G", "D", "Em", "C"], "x-x.-x-x.-x-x-x.", octave=3), "steel-guitar", key=midi("G3")),
        R("travis-picking", "Travis Picking", "Guitar", "Folk", 100, grid("C3 . E4 . G3 . C4 E4 C3 . E4 . G3 . C4 E4 | G2 . D4 . B2 . G3 D4 G2 . D4 . B2 . G3 D4"),
          "nylon-guitar", key=midi("C3"), text="The thumb alternating on the bass strings, fingers in between."),
        R("bossa-comp", "Bossa Comping", "Guitar", "Bossa nova", 130, prog(["Am7", "D7", "Gmaj7", "Cmaj7"], "x..x..x...x..x..", octave=3), "nylon-guitar",
          key=midi("A3")),
        R("rock-lick", "Pentatonic Lick", "Guitar", "Rock", 110, grid("A4 - C5 . D5 . E5 - - . D5 C5 A4 - G4 - | A4 - - - - - . . C5 - A4 - G4 - E4 -"),
          "overdrive-lead", key=midi("A4")),
        R("jazz-comp", "Jazz Comp", "Guitar", "Jazz", 140, prog(["Dm7", "G7", "Cmaj7", "Cmaj7"], "x-.....x-.......", octave=3), "jazz-guitar",
          key=midi("C3"), text="The Charleston rhythm through ii - V - I."),
        R("surf-picking", "Surf Picking", "Guitar", "Surf", 150, grid("E3 E3 E3 E3 G3 G3 G3 G3 A3 A3 A3 A3 B3 B3 B3 B3 | E4 E4 E4 E4 D4 D4 D4 D4 B3 B3 B3 B3 A3 A3 A3 A3"),
          "surf-guitar", key=midi("E3")),
    ]
    # ---- keyboards -----------------------------------------------------------------------------------------------------
    E += [
        R("pop-piano", "Pop Piano Chords", "Keys", "Pop", 100, prog(["C", "G", "Am", "F"], "x-x-x-x-x-x-x-x-", octave=4, inversions=[0, 1, 0, 1], bass=2),
          "grand-piano", key=midi("C4"), text="Quarter-note chords through I - V - vi - IV, roots in the left hand."),
        R("ballad-arpeggio", "Ballad Arpeggio", "Keys", "Ballad", 72, arp(["C", "G/B", "Am", "F"], [0, 1, 2, 4, 2, 1, 0, 1], steps_per_beat=2, octave=3, length=2),
          "ballad-piano", key=midi("C3")),
        R("jazz-ii-v-i", "Jazz ii-V-I Comp", "Keys", "Jazz", 132, prog(["Dm9", "G13", "Cmaj9", "Cmaj9"], "x--..x--........", octave=3), "suitcase-ep",
          key=midi("C3")),
        R("gospel-organ", "Gospel Organ", "Keys", "Gospel", 84, prog(["C", "F/C", "C", "G7"], "x-------x-----x-", octave=4), "gospel-organ", key=midi("C4")),
        R("house-piano", "House Piano Stabs", "Keys", "House", 124, prog(["Am7", "Am7", "Dm7", "G7"], "x..x..x...x..x..", octave=4), "stage-piano",
          key=midi("A4"), text="Syncopated stabs: the 90s house piano."),
        R("alberti-bass", "Alberti Bass", "Keys", "Classical", 96, arp(["C", "G7", "C", "F"], [0, 2, 1, 2, 0, 2, 1, 2, 0, 2, 1, 2, 0, 2, 1, 2], octave=3),
          "grand-piano", key=midi("C3"), text="Low, high, middle, high: the classical left hand."),
        R("boogie-woogie", "Boogie-Woogie Left Hand", "Keys", "Boogie", 120,
          grid("C2 E2 G2 A2 Bb2 A2 G2 E2 | F2 A2 C3 D3 Eb3 D3 C3 A2", steps_per_beat=2), "honky-tonk", key=midi("C2"), swing=0.6),
        R("organ-bubble", "Reggae Organ Bubble", "Keys", "Reggae", 76, prog(["Am", "D", "Am", "E"], "..xx..xx..xx..xx", octave=4, vel=0.6), "jazz-organ",
          key=midi("A4"), swing=0.6),
        R("neo-soul", "Neo-Soul Keys", "Keys", "Neo-soul", 84, prog(["Ebmaj9", "Dm7", "Cm9", "Fm9"], "x--.....x-.x----", octave=3), "suitcase-ep",
          key=midi("Eb3"), swing=0.55),
        R("clav-funk", "Clav Funk", "Keys", "Funk", 104, grid("E3 . G3 . A3 . E3 E3 . G3 . Bb3 A3 . G3 . | E3 . G3 . A3 . E3 E3 . D4 . C4 Bb3 . G3 ."),
          "clavinet", key=midi("E3")),
        R("epic-octaves", "Epic Octaves", "Keys", "Cinematic", 90, grid("A1+A2 - - - A1+A2 - - - F1+F2 - - - F1+F2 - - - | C2+C3 - - - C2+C3 - - - G1+G2 - - - G1+G2 - - -"),
          "grand-piano", key=midi("A2")),
        R("lofi-chords", "Lo-Fi Chords", "Keys", "Lo-fi", 82, prog(["Fmaj7", "Em7", "Dm7", "Cmaj7"], "x-----x.....x---", octave=3), "lofi-keys",
          key=midi("F3"), swing=0.6),
        R("baroque-figure", "Baroque Figure", "Keys", "Baroque", 100, grid("C4 E4 G4 C5 G4 E4 C4 E4 | B3 D4 G4 B4 G4 D4 B3 D4 | A3 C4 E4 A4 E4 C4 A3 C4 | F3 A3 C4 F4 C4 A3 G3 B3", steps_per_beat=4),
          "harpsichord", key=midi("C4")),
        R("ragtime-stride", "Stride", "Keys", "Ragtime", 100, grid("C2 . E3+G3+C4 . G1 . E3+G3+C4 . | F2 . F3+A3+C4 . C2 . F3+A3+C4 ."), "honky-tonk",
          key=midi("C2"), text="Bass note, chord, bass note, chord: the stride left hand."),
    ]
    # ---- synths and arpeggios ------------------------------------------------------------------------------------------
    E += [
        R("arp-up", "Arpeggio Up", "Synth", "Electronic", 120, arp(["Am", "Am", "F", "G"], [0, 1, 2, 3, 4, 5, 6, 7, 0, 1, 2, 3, 4, 5, 6, 7], octave=4),
          "arp-pluck", key=midi("A4")),
        R("trance-arp", "Trance Arpeggio", "Synth", "Trance", 138, arp(["Am", "F", "C", "G"], [0, 1, 2, 4, 2, 1, 0, 1, 2, 4, 5, 4, 2, 1, 0, 2], octave=4),
          "trance-pluck", key=midi("A4")),
        R("trance-gate", "Gated Chords", "Synth", "Trance", 138, prog(["Am", "F", "C", "G"], ".x.x.x.x.x.x.x.x", octave=4), "trance-pluck", key=midi("A4")),
        R("synthwave-arp", "Synthwave Arp", "Synth", "Synthwave", 100, arp(["Am", "F", "C", "G"], [0, 1, 2, 1, 3, 1, 2, 1], steps_per_beat=2, octave=4, length=1),
          "poly-synth", key=midi("A4")),
        R("supersaw-chords", "Supersaw Chords", "Synth", "EDM", 128, prog(["Am", "F", "C", "G"], "x-------------x-", octave=4), "supersaw", key=midi("A4")),
        R("pad-chords", "Pad Chords", "Synth", "Ambient", 80, prog(["Cmaj7", "Am7", "Fmaj7", "G"], "x---------------", octave=4), "warm-pad", key=midi("C4")),
        R("house-stab", "Chord Stabs", "Synth", "House", 124, prog(["Cm7", "Cm7", "Fm7", "Gm7"], "..x..x....x..x..", octave=4), "house-stab", key=midi("C4")),
        R("acid-riff", "Acid Riff", "Synth", "Acid", 130, grid("C4 . C5 . Eb4 C4 . G4 . C4 Bb4 . C4 . F4 G4"), "acid-lead", key=midi("C4")),
        R("chip-arp", "Chip Arpeggio", "Synth", "Chiptune", 150, arp(["C", "Am", "F", "G"], [0, 1, 2, 3] * 4, octave=5), "chiptune", key=midi("C5")),
        R("rave-hoover", "Rave Hoover", "Synth", "Rave", 140, grid("C3 - - - - - . . Eb3 - - . C3 - Bb2 -"), "hoover", key=midi("C3")),
        R("bell-arp", "Bell Arpeggio", "Synth", "Ambient", 90, arp(["Cmaj7", "Am7"], [0, 2, 1, 3, 2, 4, 3, 5], steps_per_beat=2, octave=5, length=2), "fm-bell",
          key=midi("C5")),
        R("string-machine-pads", "70s Strings", "Synth", "Disco", 110, prog(["Dm", "G", "C", "A"], "x-------x-------", octave=4), "string-machine",
          key=midi("D4")),
    ]
    # ---- strings, brass, woodwinds, leads, world -----------------------------------------------------------------------
    E += [
        R("string-pad", "String Pad", "Strings", "Orchestral", 70, prog(["C", "Am", "F", "G"], "x---------------", octave=4), "string-ensemble", key=midi("C4")),
        R("string-ostinato", "Staccato Ostinato", "Strings", "Cinematic", 120, grid("D3 D3 D4 D3 D3 D4 D3 D4 | Bb2 Bb2 Bb3 Bb2 Bb2 Bb3 Bb2 Bb3", steps_per_beat=4),
          "staccato-strings", key=midi("D3"), text="Driving sixteenths: the film score engine."),
        R("pizzicato-walk", "Pizzicato Walk", "Strings", "Orchestral", 110, grid("C4 . E4 . G4 . E4 . | F4 . A4 . G4 . B3 ."), "pizzicato-strings",
          key=midi("C4")),
        R("tremolo-suspense", "Tremolo Suspense", "Strings", "Cinematic", 80, prog(["Dm", "Bb/D"], "x---------------", octave=3), "tremolo-strings",
          key=midi("D3")),
        R("cello-line", "Cello Line", "Strings", "Orchestral", 72, grid("C3 - - - E3 - G3 - A3 - - - G3 - - - | F3 - - - E3 - D3 - C3 - - - - - - -"),
          "solo-cello", key=midi("C3")),
        R("harp-arpeggio", "Harp Arpeggio", "Strings", "Orchestral", 90, arp(["C", "F"], [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 9, 8, 7, 6, 5], octave=3),
          "harp", key=midi("C3")),
        R("brass-hits", "Funk Brass Hits", "Brass", "Funk", 104, grid(". . . . ^C4+E4+G4 . . . . . ^C4+E4+G4 - . . ^D4+F4+A4 - | . . . . ^C4+E4+G4 . . . . . . . ^Bb3+D4+F4 - - -"),
          "brass-section", key=midi("C4")),
        R("ska-upbeats", "Ska Upbeats", "Brass", "Ska", 150, prog(["C", "F", "G", "F"], "..x...x...x...x.", octave=4), "trumpet-section", key=midi("C4")),
        R("fanfare", "Fanfare", "Brass", "Orchestral", 110, grid("G4 . G4 G4 C5 - - - E5 - - . C5 . E5 . | G5 - - - - - - - E5 - C5 - G4 - - -"), "trumpet",
          key=midi("C5")),
        R("synth-brass-stabs", "80s Brass Stabs", "Brass", "80s", 118, prog(["Cm", "Ab", "Bb", "G"], "x-.x....x-......", octave=4), "synth-brass",
          key=midi("C4")),
        R("horn-swell", "Horn Swell", "Brass", "Cinematic", 70, prog(["F", "C/E", "Dm", "Bb"], "x---------------", octave=3), "soft-horns", key=midi("F3")),
        R("sax-riff", "Sax Riff", "Woodwinds", "Soul", 110, grid("C4 . Eb4 . F4 . F#4 G4 - - Bb4 - G4 . F4 Eb4 | C4 - - - - - . . . . . . . . . ."), "tenor-sax",
          key=midi("C4")),
        R("flute-melody", "Flute Melody", "Woodwinds", "Folk", 90, grid("D5 - E5 - F#5 - - - A5 - G5 - F#5 - E5 - | D5 - - - - - - - . . . . . . . ."), "flute",
          key=midi("D5")),
        R("harmonica-blues", "Blues Harp Lick", "Woodwinds", "Blues", 90, grid("G4 - Bb4 - - . C5 - Bb4 G4 - . F4 - G4 -", steps_per_beat=4), "harmonica",
          key=midi("G4")),
        R("pan-flute-tune", "Andean Tune", "Woodwinds", "Andean", 100, grid("A4 - C5 - D5 - E5 - - - D5 C5 A4 - - - | G4 - A4 - C5 - A4 - - - G4 E4 A4 - - -"),
          "pan-flute", key=midi("A4")),
        R("pentatonic-lead", "Pentatonic Hook", "Lead", "EDM", 128, grid("A4 - C5 - A4 . G4 - E4 - G4 - A4 - - - | C5 - D5 - E5 . D5 - C5 - A4 - - - - -"),
          "saw-lead", key=midi("A4")),
        R("synth-hook", "Synth Hook", "Lead", "Synthwave", 100, grid("E5 - - - D5 - - - C5 - - - B4 - A4 - | C5 - - - B4 - - - G4 - - - A4 - - -"),
          "square-lead", key=midi("A4")),
        R("choir-chords", "Choir Chords", "Lead", "Sacred", 70, prog(["Am", "F", "C", "E"], "x---------------", octave=4), "choir-aah", key=midi("A4")),
        R("sitar-phrase", "Sitar Phrase", "World", "Indian", 90, grid("C4 - Db4 - E4 - F4 - G4 - - - Ab4 G4 F4 E4 | Db4 - C4 - - - - - . . . . . . . ."), "sitar",
          key=midi("C4"), text="A phrase in Bhairav (C Db E F G Ab B)."),
        R("steel-calypso", "Calypso", "World", "Caribbean", 110, grid("C5 . E5 G5 . E5 C5 . D5 . F5 A5 . F5 D5 . | G4 . B4 D5 . B4 G4 . C5 . E5 G5 . . C5 ."),
          "steel-drum", key=midi("C5")),
        R("koto-pentatonic", "Koto Pattern", "World", "Japanese", 84, grid("E4 . F4 . A4 . B4 . C5 . B4 . A4 . F4 . | E4 - - - . . B3 . C4 . E4 - - - . ."), "koto",
          key=midi("E4"), text="The hirajoshi scale (E F A B C)."),
        R("ocarina-hook", "Ocarina Hook", "World", "Game", 110, grid("D5 - F5 - D6 - - - D5 - F5 - D6 - - - | E6 - - F6 E6 F6 E6 C6 A5 - - - - - - -"), "ocarina",
          key=midi("D5")),
        R("kalimba-pattern", "Kalimba Pattern", "World", "African", 100, arp(["C", "G", "Am", "F"], [0, 2, 1, 2, 0, 2, 1, 2], steps_per_beat=2, octave=5),
          "kalimba", key=midi("C5")),
    ]
    # ---- more grooves: the world's and today's ------------------------------------------------------------------
    E += [
        R("dembow", "Dembow", "Drums", "Reggaeton", 96, drums({"kick": "x...x...x...x...", "snare": "...x..x....x..x.", "hat": "x.x.x.x.x.x.x.x."}),
          "sp-hiphop-kit", text="Reggaeton's engine: the kick on the beat, the snare on the 3-3-2 off-beats."),
        R("uk-garage", "2-Step Garage", "Drums", "UK garage", 132, drums({"kick": "x.........x..x..", "snare": "....X.......X...", "hat": "..x.x.x...x.x.x.",
                                                                           "rim": "......x.......x."}), "707-kit", swing=0.6),
        R("drill", "Drill", "Drums", "Drill", 142, drums({"kick2": "x......x..x.....", "snare": "......X.......X.", "hat": "x..x..x.x..x..x."}),
          "trap-kit", text="Drill's sliding hats and a snare on the 4 and the and of 4's neighbour."),
        R("jersey-club", "Jersey Club", "Drums", "Club", 140, drums({"kick": "x..x..x.x...x.x.", "clap": "....x.......x...", "hat": "x.x.x.x.x.x.x.x."}),
          "dance-kit"),
        R("new-jack", "New Jack Swing", "Drums", "R&B", 104, drums({"kick": "x.....x..x..x...", "snare": "....X.......X...", "hat": "xxxxxxxxxxxxxxxx",
                                                                    "clap": "....x.......x..."}), "linn-kit", swing=0.6),
        R("samba", "Samba", "Drums", "Brazilian", 100, drums({"kick": "x..xx..xx..xx..x", "rim": "x.x..x.x.x..x.x.", 70: "xoxoxoxoxoxoxoxo"}),
          "afro-kit"),
        R("cumbia", "Cumbia", "Drums", "Latin", 94, drums({"kick": "x.......x.......", "snare": "....x.......x...", "hat": "x.xxx.xxx.xxx.xx"}),
          "reggae-kit"),
        R("second-line", "Second Line", "Drums", "New Orleans", 100, drums({"kick": "x..x..x...x..x..", "snare": "x.gxg.x.gxg.x.gx", "crash": "x..............."}),
          "funk-kit"),
        R("linear-funk", "Linear Funk", "Drums", "Funk", 96, drums({"kick": "x.....x...x.....", "snare": "....X..g.g..X...", "hat": ".x.x.x.x.x.x.x.x"}),
          "funk-kit", text="No two drums at once: kick, snare and hat take turns."),
        R("ballad-68", "6/8 Ballad", "Drums", "Ballad", 60, drums({"kick": "x.....x.....", "snare": "...X........", "hat": "xxxxxxxxxxxx"}, steps_per_beat=3),
          "acoustic-kit", beats=4, text="Two dotted beats a bar (written here in 12/8)."),
        R("punk-beat", "Punk", "Drums", "Punk", 180, drums({"kick": "x.x.x.x.x.x.x.x.", "snare": "..x...x...x...x.", "crash": "x..............."}),
          "garage-kit", text="Kick and snare every eighth, as fast as it goes."),
        R("surf-beat", "Surf Beat", "Drums", "Surf", 160, drums({"kick": "x.......x.......", "snare": "....x.xxx...x...", "open": "x.x.x.x.x.x.x.x."}),
          "garage-kit"),
        R("arena-rock", "Arena Rock", "Drums", "Rock", 120, drums({"kick": "x.......x.x.....", "snare": "....X.......X...", "crash": "x.......x.......",
                                                                     "tom_lf": ".............x.x"}), "stadium-kit"),
        R("jungle-break", "Jungle Break", "Drums", "Jungle", 170, drums({"kick": "x.x.......x.....", "snare": "....X..g.gX.X..g", "ride": "x.x.x.x.x.x.x.x."}),
          "jungle-kit"),
        R("marching-cadence", "Street Cadence", "Drums", "Marching", 112, drums({38: "X.xxX.x.X.xxX.xx", 36: "x.......x.......", 41: "....x.......x...",
                                                                                   49: "x..............."}), "marching-kit"),
        R("industrial-stomp", "Industrial Stomp", "Drums", "Industrial", 124, drums({36: "x...x...x...x...", 38: "....X.......X...", 42: "xxxxxxxxxxxxxxxx",
                                                                                       37: "..x...x...x...x."}), "industrial-kit"),
        R("afrobeats-groove", "Afrobeats", "Drums", "Afrobeats", 104, drums({36: "x.....x...x.....", 38: "....x.......x...", 37: "..x..x..x..x..x.",
                                                                               69: "xxxxxxxxxxxxxxxx"}), "afro-kit"),
        R("shuffle-blues-12", "Slow Blues (12/8)", "Drums", "Blues", 64, drums({"kick": "x.....x.....", "snare": "...x.....x..", "ride": "xxxxxxxxxxxx"}, steps_per_beat=3),
          "jazz-brushes"),
    ]
    E += [
        R("reggaeton-bass", "Reggaeton Bass", "Bass", "Reggaeton", 96, grid("A1 - - A1 . . A1 - C2 - - C2 . . C2 - | F1 - - F1 . . F1 - G1 - - G1 . . G1 -"),
          "808-bass", key=midi("A1")),
        R("garage-bass", "Garage Bass", "Bass", "UK garage", 132, grid("F1 . . F1 . . . F2 . . F1 . Ab1 . . . | Eb1 . . Eb1 . . . Eb2 . . Eb1 . Db1 . . ."),
          "reese-bass", key=midi("F1"), swing=0.6),
        R("drill-slides", "Drill 808", "Bass", "Drill", 142, grid("G0 - - - - - - F#1 - - G1 - - - F1 - | D#1 - - - - - - D1 - - C1 - - - A#0 -"),
          "808-bass", key=midi("G0")),
        R("rockabilly-walk", "Rockabilly Walk", "Bass", "Rockabilly", 170, grid("E1 G#1 B1 C#2 D2 C#2 B1 G#1 | A1 C#2 E2 F#2 G2 F#2 E2 C#2", steps_per_beat=2),
          "upright-bass", key=midi("E1")),
        R("funk-octave", "Funk Octaves", "Bass", "Funk", 108, grid("^E1 . E2 . . E1 E2 . ^G1 . G2 . A1 . A2 . | ^E1 . E2 . . E1 E2 . B1 . D2 . C#2 . B1 ."),
          "slap-bass", key=midi("E1")),
        R("pop-eighths", "Pop Eighths", "Bass", "Pop", 116, grid(" ".join(["C2"] * 8 + ["G1"] * 8 + ["A1"] * 8 + ["F1"] * 8), steps_per_beat=2),
          "finger-bass", key=midi("C2")),
        R("cumbia-bass", "Cumbia Bass", "Bass", "Cumbia", 94, grid("C2 - . . G1 - . . C2 - . . G1 - G1 . | F1 - . . C2 - . . G1 - . . D2 - G1 ."),
          "finger-bass", key=midi("C2")),
        R("motown-two", "Sixteenth Pickups", "Bass", "Soul", 100, grid("A1 - . A1 . . C2 D2 E2 - . E2 . . D2 C2 | D2 - . D2 . . F2 E2 D2 - . C2 . . B1 G#1"),
          "pick-bass", key=midi("A1")),
    ]
    E += [
        R("salsa-montuno", "Salsa Montuno", "Keys", "Salsa", 100,
          grid("C4+C5 . E4+E5 G4+G5 . C4+C5 . E4+E5 . G4+G5 . C4+C5 E4+E5 . G4+G5 . | B3+B4 . D4+D5 F4+F5 . B3+B4 . D4+D5 . F4+F5 . B3+B4 D4+D5 . F4+F5 ."),
          "bright-piano", key=midi("C4"), text="The piano's syncopated octave figure over I - V7."),
        R("gospel-run", "Gospel Run", "Keys", "Gospel", 76, grid("C5 A4 G4 E4 D4 C4 A3 G3 | C4+E4+G4+Bb4 - - - - - - - . . . . . . . ."), "grand-piano",
          key=midi("C4")),
        R("future-bass", "Future Bass Chords", "Synth", "Future bass", 150, prog(["Fmaj7", "Am7", "G", "Em7"], "x-.x-.x-x-.x-.x-", octave=4), "supersaw",
          key=midi("F4")),
        R("ukg-organ", "Garage Organ Stabs", "Keys", "UK garage", 132, prog(["Fm7", "Fm7", "Ebmaj7", "Db"], "..x..x....x.x...", octave=4), "house-stab",
          key=midi("F4"), swing=0.6),
        R("reggaeton-piano", "Reggaeton Keys", "Keys", "Reggaeton", 96, arp(["Am", "F", "C", "G"], [0, 1, 2, 1, 0, 1, 2, 1], steps_per_beat=2, octave=4),
          "electric-grand", key=midi("A4")),
        R("disco-strings", "Disco Strings", "Strings", "Disco", 118, grid("A5 - - . G5 - E5 - . . D5 - E5 - - - | . . . . . . . . C5 - D5 - E5 - G5 -"),
          "string-ensemble", key=midi("A5")),
        R("ska-guitar", "Ska Chops", "Guitar", "Ska", 150, prog(["C", "Am", "F", "G"], "..x...x...x...x.", octave=4), "funk-guitar", key=midi("C4")),
        R("disco-guitar", "Disco Sixteenths", "Guitar", "Disco", 118, prog(["Am7", "D7"], "x.xxx.xxx.xxx.xx", octave=4, vel=0.6), "funk-guitar",
          key=midi("A4")),
        R("latin-guitar", "Latin Guajeo", "Guitar", "Latin", 100, grid("C4 . E4 G4 . C5 . G4 . E4 . C4 E4 . G4 . | B3 . D4 F4 . B4 . F4 . D4 . B3 D4 . F4 ."),
          "nylon-guitar", key=midi("C4")),
        R("mambo-horns", "Mambo Horns", "Brass", "Mambo", 110, grid("^C5+E5 . . ^C5+E5 . . ^D5+F5 - . ^E5+G5 - - . . . . | ^D5+F5 . . ^D5+F5 . . ^E5+G5 - . ^F5+A5 - - . . . ."),
          "trumpet-section", key=midi("C5")),
        R("sitar-drone", "Sitar Drone", "World", "Indian", 70, grid("C3 - - - G3 - - - C4 - - - G3 - - -"), "sitar", key=midi("C3")),
        R("steel-pan-comp", "Steel Pan Strum", "World", "Caribbean", 110, prog(["C", "F", "G", "C"], "x.xx.x.xx.x.x.x.", octave=5), "steel-drum",
          key=midi("C5")),
        R("koto-tremolo", "Koto Tremolo", "World", "Japanese", 84, grid(" ".join(["E4"] * 16 + ["B3"] * 16)), "koto", key=midi("E4")),
        R("erhu-melody", "Erhu Melody", "World", "Chinese", 72, grid("A4 - - C5 D5 - - - E5 - D5 C5 A4 - - - | G4 - A4 - C5 - - - A4 - - - - - - -"), "erhu",
          key=midi("A4"), text="A pentatonic melody, sliding into its notes."),
        R("bagpipe-tune", "Highland Tune", "World", "Celtic", 96, grid("A4 - B4 C#5 - - B4 A4 - - F#4 - E4 - - - | A4 - - B4 C#5 - E5 - D5 - C#5 - B4 - - -"),
          "bagpipe", key=midi("A4")),
        R("didgeridoo-drone", "Didgeridoo Pulse", "World", "Australian", 90, grid("C2 - - C2 - - C2 - C2 - - C2 - - C2 -"), "didgeridoo", key=midi("C2")),
        R("oud-taqsim", "Oud Phrase", "World", "Arabic", 80, grid("D4 Eb4 F#4 - G4 - A4 - Bb4 A4 G4 F#4 Eb4 - D4 -"), "oud", key=midi("D4"),
          text="A phrase in Hijaz (D Eb F# G A Bb C)."),
        R("flute-trill", "Flute Flourish", "Woodwinds", "Classical", 90, grid("G5 A5 G5 A5 G5 A5 G5 - B5 - D6 - G6 - - -"), "flute", key=midi("G5")),
        R("clarinet-klezmer", "Klezmer Line", "Woodwinds", "Klezmer", 110, grid("D5 Eb5 F#5 G5 A5 - G5 F#5 Eb5 - D5 - - - . . | A4 - D5 - Eb5 - F#5 - Eb5 D5 C5 - D5 - - -"),
          "clarinet", key=midi("D5")),
        R("bari-sax-riff", "Baritone Sax Riff", "Woodwinds", "Soul", 104, grid("C3 - . C3 Eb3 . F3 . Gb3 G3 - . Bb3 - G3 -"), "baritone-sax", key=midi("C3")),
        R("choir-swell", "Choir Swell", "Lead", "Sacred", 60, prog(["Dm", "Bb", "F", "C"], "x---------------", octave=4), "cathedral-choir", key=midi("D4")),
        R("scat-lick", "Scat Lick", "Lead", "Jazz", 140, grid("C5 . Eb5 . E5 G5 . A5 . G5 E5 . C5 - - - | D5 . C5 . A4 . G4 . C5 - - - . . . ."), "scat-voice",
          key=midi("C5")),
        R("sync-lead-hook", "Sync Lead Hook", "Lead", "80s", 118, grid("E5 - E5 - D5 - C5 - D5 - - - G4 - - - | E5 - E5 - G5 - E5 - D5 - C5 - - - - -"), "sync-lead",
          key=midi("C5")),
        R("harp-gliss", "Harp Glissando", "Strings", "Orchestral", 80, arp(["Cmaj7"], list(range(0, 16)), steps_per_beat=8, octave=3), "harp", key=midi("C3")),
        R("tuba-oompah", "Oom-Pah", "Brass", "Polka", 120, grid("C2 - . . G1 - . . C2 - . . G1 - . . | F1 - . . C2 - . . G1 - . . D2 - . ."), "tuba", key=midi("C2")),
        R("glock-melody", "Glockenspiel Twinkle", "Lead", "Children", 100, grid("C6 - C6 - G6 - G6 - A6 - A6 - G6 - - - | F6 - F6 - E6 - E6 - D6 - D6 - C6 - - -"),
          "glockenspiel", key=midi("C6")),
    ]
    return E
