# RockShiny Studio — Technical Reference

Complete reference for the separation engine, the 178-instrument library, CLI commands, Web MIDI CC mapping, file formats, Shiny integration, and project layout. For an interactive browser guide, open [docs/index.html](index.html).

---

## Separation Engine

External dependency: **FFmpeg** (for MP3 / M4A / FLAC / Ogg decoding). Python packages: numpy, Shiny, and SciPy (optional, faster). `./run.sh check` verifies Python, numpy, and FFmpeg.

Songs are taken apart by RockShiny Studio's built-in numpy engine — no model and no download. It builds soft time-frequency masks that sum to one in every STFT bin:

1. **Drums (4096-pt STFT):** harmonic/percussive separation (HPSS). Kick takes the low band, snare the mid, hi-hat the top, each gated around its own detected hits; the rest of the percussive part becomes *percussion*.
2. **Note lanes (8192-pt STFT):** each transcribed note lane (bass, chords, keys, pad, lead…) claims the partials of its notes via a harmonic comb; lanes claiming the same bin share it.
3. **Other:** everything unclaimed (voices, noise…) becomes *other*.

Because each stage is a partition and the inverse STFT is linear, the stems add up to the mix to float precision.

Stems are cached by the input file's MD5 so re-opening a song never re-runs the separation.

**Bundled songs:** six Pixabay tracks (edyn, hyper-techno-2, happy-epic, city-bgm, miradar, haunting-echoes). Four (edyn, hyper-techno-2, happy-epic, city-bgm) ship pre-split for offline use; miradar and haunting-echoes ship as audio and are taken apart when run with the local server (`./run.sh`).

---

## Decomposition Pipeline & Gold Test

`rockshiny_studio/stems.py`, `decompose.py`, and `collect.py`:

1. **Stems (numpy DSP):** Complementary masks partition the mix; whatever no lane claims goes into *other*, so stems sum back to the original.
2. **Drum splitting:** Detects rising energy per drum band (catching simultaneous kick + hi-hat), builds a median hit spectrum per drum, applies Wiener masks for kick, snare, hi-hat, cymbals, and sends the remainder to *percussion*.
3. **Note transcription:** Bass and vocals use monophonic YIN frame-by-frame pitch tracking with re-attack splitting; guitar, piano, and other use polyphonic tracking (up to 3 simultaneous pitches per frame, pruning harmonics of louder fundamentals).
4. **Preset harvesting (`collect.py`):** Selects each lane's cleanest isolated notes (steady, long, loud, dominant in the mix), slices attack/body/decay directly from the stem, loops sustained notes seamlessly, and extracts chord partials where needed. Drum kits align and average solo hits per drum (cancelling bleed) and split closed vs. open hi-hat by decay time.
5. **Beat & riffs:** Estimates tempo and downbeat and extracts each lane's most repeated bar as a playable riff.

**The −140 dB gold test:** Lanes are delivered as MP3-in-JS (`studio/songs/<id>/<lane>.js`) so `index.html` works directly from disk. *Other* is synthesized live in Web Audio as `original − sum(other_lanes)` started on the exact same audio-clock sample — nulling against the original at **−140 dB** regardless of MP3 loss.

---

## CLI Reference

```bash
# Rebuild bundled studio/ assets (stdlib, songs, or riffs)
python3 -m rockshiny_studio build [--only stdlib|songs|riffs] [--song ID] [--engine dsp|auto]

# Separate a song into WAV stems
python3 -m rockshiny_studio stems SONG.mp3 -o stems/ [--engine dsp|auto]

# Decompose a song into components + harvested presets
python3 -m rockshiny_studio decompose SONG.mp3 -o parts --presets mylib

# Export separated lanes directly to Standard MIDI File (.mid)
python3 -m rockshiny_studio midi SONG.mp3 -o song.mid [--lane bass] [--engine dsp|auto]

# Build a custom library + shareable .rspack.json from a folder of songs
python3 -m rockshiny_studio build --songs ~/music --out mylib --pack mylib.rspack.json

# Manage user libraries
python3 -m rockshiny_studio library list|new|export|import ...

# Turn a single audio slice into a playable preset & audition it
python3 -m rockshiny_studio preset SONG.mp3 --start 12.3 --end 13.1 -o p.json
python3 -m rockshiny_studio render p.json -o note.wav --midi 64
```

---

## The 178-Instrument Modelled Library

178 physically/additively modelled multi-sample instruments across 12 families (`stdlib.py`, `stdlib_extra.py`), alongside 23 presets harvested directly from the bundled songs:

| Family | Versions |
|---|---|
| **Keyboards** | Grand, Bright, Upright, Ballad, Stage, Honky-Tonk, Felt Piano, Electric Grand, Toy Piano; Electric Piano, Suitcase EP, Reed EP, FM Electric Piano, Lo-Fi Keys, Clavinet, Harpsichord; Jazz, Rock, Gospel, Full Drawbar, Combo, Church Organ, Pipe Organ Flutes, Harmonium, Accordion, Melodica |
| **Mallets** | Vibraphone, Dreamy Vibes, Marimba, Xylophone, Glockenspiel, Celesta, Tubular Bells, Crotales, Kalimba, Music Box, Handpan |
| **Guitars** | Steel-String, 12-String, Nylon-String, Clean Electric, Surf, Ambient, Jazz, Muted, Funk, Crunch, Distortion, Overdrive Lead, Fuzz, Pedal Steel, Banjo, Mandolin, Ukulele |
| **Bass** | Finger, Pick, Fretless, Slap, Upright, Dub, Synth, Sub, Analog, Acid, Reese, 808, FM, Pluck Synth, Growl |
| **Strings** | String Ensemble, Slow, Cinematic, Chamber, Tremolo, Staccato and Pizzicato Strings, Solo Violin, Viola, Solo Cello, Dark Cello, Contrabass, Concert Harp |
| **Brass** | Trumpet, Muted Trumpet, Flugelhorn, Trombone, French Horn, Soft Horns, Tuba, Brass Section, Trumpet Section, Synth Brass |
| **Woodwinds** | Flute, Breathy Flute, Piccolo, Clarinet, Oboe, English Horn, Bassoon, Soprano / Alto / Tenor / Baritone Sax, Harmonica, Pan Flute, Recorder, Ocarina, Shakuhachi |
| **Synths** | Saw, Square, Sync, Acid, Sine, Big Lead, Supersaw, Hoover, Warm, Soft, Dark, Glass, Air, Choir and Supersaw Pad, PWM Strings, String Machine, Poly Synth, 80s Brass Poly, Pluck, Arp Pluck, Trance Pluck, House Stab, FM Bell, Chiptune |
| **Voices** | Choir Aah, Choir Ooh, Cathedral Choir, Male Choir, Female Ooh, Solo Voice, Breathy Vox, Scat Doo |
| **World** | Sitar, Koto, Shamisen, Oud, Bouzouki, Balalaika, Hammered Dulcimer, Zither, Steel Drum, Erhu, Bagpipe, Didgeridoo |
| **Drums** | Acoustic, Rock Room, Stadium, Garage, Funk, Jazz Brushes, Reggae, Afro, Breakbeat, Jungle, Lo-Fi, Dusty Sampler, Trap, Techno, Industrial, Electro, Linn, Vintage Rhythm Box, Electronic (808), Drum Machine 707, Dance (909), Marching Drumline |
| **Percussion** | Latin, Hand and Orchestral Percussion |

**Piano modelling:** Verified against recorded pianos (partial levels, decays, attack-to-1 s): felt hammer brightness scaled by velocity (two velocity layers), 1–3 slightly detuned stiff strings per note for natural partial beating, dual prompt/aftersound decay (~20 s at middle C), hammer knock & key-bed thump, and a stereo wooden soundboard. Other strings/mallets use modal synthesis; bowed/blown/sung/organ/synth voices use additive; EPs use FM; drums model membranes, snare wires, and cymbal clusters.

---

## Web MIDI & Smart Controls

`inst/studio/studio-midi.js` connects via the Web MIDI API (Chrome, Edge, Opera; Firefox prompts):

- Plays the active instrument with velocity (or records onto the armed track in **Create**).
- Supports **sustain pedal** (CC 64), **pitch bend**, and Smart Control CCs:
  - `CC 1` vibrato · `CC 7` volume · `CC 74` tone · `CC 71` resonance
  - `CC 73 / 72` attack / release · `CC 91` reverb · `CC 93` chorus · `CC 94` drive
- `RSStudio.midi.virtual` exposes an in-page virtual MIDI keyboard feeding the exact same byte parser (used by browser tests).

---

## File Formats

| Schema | Description |
|---|---|
| `rockshiny-preset/2` | Multi-sample zones (`{root, lo, hi, tune, loop, sample, vlo, vhi}`) or drum `kit`, Smart Controls, provenance, measured timbre. Audio lives in `studio/presets/samples/<id>.js`. |
| `rockshiny-riff/1` | `{bpm, bars, swing, key, preset, notes: [[beat, length, midi, velocity]]}` — 156 standard riffs (`riff_library.py`) + song riffs in `studio/riffs/catalog.js`. |
| `rockshiny-analysis/2` | Per-song note/hit lanes, tempo, downbeat, and metadata (`studio/songs/<id>/song.js`). |
| `rockshiny-stems/1` | Stem manifest and MP3-in-JS lane references. |
| `rockshiny-project/1` | Saved Create timeline project (stored in IndexedDB / localStorage). |
| `.rspack.json` | Exportable/importable user library pack (presets, custom Smart Controls, sliced notes). |

---

## Shiny Module Integration

Embed RockShiny Studio as a page inside any Python Shiny app:

```python
from rockshiny_studio.shiny import (
    studio_sidebar_ui,
    studio_stage_ui,
    studio_server,
    studio_static_assets,
)

ui.nav_panel(
    "Studio",
    ui.layout_sidebar(ui.sidebar(studio_sidebar_ui("studio")), studio_stage_ui("studio")),
)

# Inside server:
studio = studio_server("studio")  # await studio["pause"]() when switching away
App(app_ui, server, static_assets=studio_static_assets())
```

All required frontend assets live in `inst/studio/` (`studio-shiny.js` / `studio-shiny.css` wrap the Shiny frame) and `studio/`.

---

## Project Layout & Tests

| Path | Role |
|---|---|
| `index.html`, `server.py`, `app.py` | Offline HTML entry, local Python server, Shiny app |
| `rockshiny_studio/` | Python core: `stems`, `decompose`, `collect`, `instruments`, `separate`, `sampler`, `stdlib` + `stdlib_extra`, `riffs` + `riff_library`, `timbre`, `midi_export`, `build`, `jobs`, `server`, `cli`, `shiny/` |
| `inst/studio/` | Browser studio: `studio-core`, `-sampler`, `-song`, `-midi`, `-create`, `-ui`, `-shiny` |
| `studio/` | Bundled library: `presets/`, `songs/` (six Pixabay songs, four pre-split), `riffs/` |
| `tests/` | `test_studio_*.py`; Chromium browser checks: `frontend/check_studio.py`, `frontend/check_shiny.py` |

```bash
python3 -m unittest discover -s tests      # Python unit tests
python3 tests/frontend/check_studio.py     # Chromium check: offline disk + local server
python3 tests/frontend/check_shiny.py      # Chromium check: Shiny module
```
