# RockShiny Studio

Songs taken apart into their instruments — stems that add up to the song, made by
**Demucs** — and instruments you can play: presets made of each song's own notes and drum
hits, a library of modelled instruments, riffs and licks, and a place to make songs of them.
A module of RockShiny (a page of its Shiny app) that also runs on its own.

[![RockShiny Studio: a song taken apart into its components](docs/studio-components.jpg)](docs/studio-components.jpg)

* **[Full Interactive Documentation (docs/index.html)](docs/index.html)** — standalone HTML guide covering Demucs v4 separation, the improved "Other" sub-separation engine, MIDI export/import, CLI, Python/Shiny API, and formats.
* **In-App Tutorial Page** — click **Tutorial** in the top bar for the interactive walkthrough and 12-step guided tour.

## Quick start

```bash
./setup.sh                               # creates .venv (Python 3.12, numpy, torch + Demucs v4, shiny, scipy)
./run.sh                                 # launches the Studio in your browser (http://127.0.0.1:8765)
./run.sh check                           # verifies numpy, FFmpeg, and Demucs v4 (best / fast)
./run.sh midi SONG.mp3 -o out.mid        # separates with Demucs v4 and exports Standard MIDI File (.mid)
```

* **From disk:** open `index.html` — the library's songs come taken apart, every preset plays,
  Create works; taking *your* songs apart needs Python (`./run.sh`).
* **As a Shiny app:** `./run.sh app` (or `.venv/bin/shiny run app.py`).
* **In RockShiny:** `rockshiny_studio.shiny` is the module (below).

Outside Python: **FFmpeg** (songs as MP3 / M4A / FLAC / Ogg). Demucs' weights go in
`models/demucs/` (not in the repository): `htdemucs_ft` (`f7e0c4bc-ba3fe64a.th`,
`d12395a8-e57c48e6.th`, `92cfc3b6-ef3bcb9c.th`, `04573f0d-f3cf25b2.th`) and `htdemucs_6s`
(`5c90dfd2-34c22ccb.th`) — or anywhere `ROCKSHINY_DEMUCS_REPO` points. Without them (or
without PyTorch) songs are taken apart by a numpy engine instead.

## The Studio

Four steps, one tab each:

| 1 · Song | 2 · Components | 3 · Instruments | 4 · Create |
|---|---|---|---|
| [![Song](docs/studio-song.jpg)](docs/studio-song.jpg) | [![Components](docs/studio-components.jpg)](docs/studio-components.jpg) | [![Instruments](docs/studio-instruments.jpg)](docs/studio-instruments.jpg) | [![Create](docs/studio-create.jpg)](docs/studio-create.jpg) |
| Pick a song — its square plays it (▶) and pauses it (❚❚) — or open your own (**MP3, M4A / AAC, WAV, FLAC, Ogg**) and listen: the waveform, seek, select and loop. *Take it apart*; or make a selected note a preset. | One **lane per instrument**: vocals, bass, guitar, piano, other; kick, snare, hi-hat, cymbals, percussion — each a **stem**, with its notes (or hits). **S** solos a lane, **M** mutes it; **All components** mutes the original and plays every lane: *it is the song*. **♪** plays a lane with its preset — or any instrument of the library. | The **preset library**: families and their versions, the instruments taken out of songs, **your libraries**; **Smart Controls**; a **keyboard** (mouse, computer keys or a **MIDI keyboard**) or drum pads; **riffs for the sound shown**, played with it. | **Riffs into songs**: tracks and clips on a timeline, a **piano roll** (a drum grid for kits), loop, metronome, **record** from a MIDI keyboard, undo, save a pattern as your own riff; **export WAV, MIDI** or the project. |

A **Tutorial** walks through it (shown on the first visit), and every panel has a **?**.

## Songs taken apart

`rockshiny_studio/stems.py` and `decompose.py`:

1. **Stems (Demucs).** Quality *best* (both models here): **htdemucs_ft** — four models, each
   fine-tuned for one source — gives drums, bass, vocals and other; **htdemucs_6s** then shares
   ft's *other* into guitar, piano and other (Wiener masks from its own guitar / piano / other
   stems). Quality *fast*: htdemucs_6s alone. What the models leave out (the song less the sum of
   the stems) goes into *other*: **the stems add up to the song exactly**. Stems are cached by
   the file's md5 (a song taken apart again does not run the models again). A CPU takes a few
   minutes a song (*best*), about its length (*fast*); `ROCKSHINY_DEMUCS_QUALITY=fast` for uploads
   in a hurry.
2. **The drums** are shared into kick, snare, hi-hat, cymbals and percussion: every hit of the
   drum stem, where its energy *rises* in each drum's band (a kick and a hat together are both
   found); each drum's spectrum (the median over its hits) switched on at its hits and dying
   away as it does; Wiener masks share every bin among them, the rest is *percussion*.
3. **Notes:** bass and vocals are monophonic — their pitch frame by frame (YIN), linked into
   notes, split where a note is played again; guitar, piano and other are polyphonic (up to three
   pitches a frame, partials of louder notes dropped).
4. **Presets made of the song — as it was recorded** (`collect.py`): each lane's best notes
   (alone in their stem, steady, long, loud, their instrument dominating the song then),
   spread over its range, **cut from the stem as recorded** — attack, body and decay — and a
   sustained one looped seamlessly; a note in a chord (a piano's) is its partials out of its stem.
   **The drum kit:** each drum's hits that sound alone, aligned and averaged (a drum machine plays
   one sample every time: the average *is* that sample, the bleed cancels), the hi-hat split into
   closed and open by how long they ring.
5. **The beat and the riffs:** the song's tempo and downbeat; each lane's most repeated bar.

**The gold test** — in *Components*, mute the original and play every lane: it is the song.
The lanes are MP3 (a script each, `studio/songs/<id>/<lane>.js`, so a page opened from disk
decodes them); *other* is not a file: the page plays it as the original less every other
lane (the original through a gain, every stem also through one shared gain of −1, all of them
`AudioBuffer`s started on the same sample of the audio clock) — so the lanes add up to the
original exactly, whatever the MP3s lost. The browser check renders it: every lane, the
original muted, against the original: **−140 dB**.

```bash
python3 -m rockshiny_studio build --only songs [--song ID] [--engine demucs|dsp|auto]   # studio/songs
python3 -m rockshiny_studio stems SONG.mp3 -o stems/ [--engine demucs]                   # a song's stems as WAV
python3 -m rockshiny_studio decompose SONG.mp3 -o parts --presets mylib                  # its components + presets
python3 -m rockshiny_studio midi SONG.mp3 -o song.mid [--lane bass] [--engine demucs]    # separated lanes as MIDI (.mid)
```

Without Demucs, the numpy engine shares the mix's spectrum out by masks that add up to one
(drums by band and hit, notes by combs over their harmonics, the rest *other*): the gold test
holds too, the separation is rougher.

## The instrument library

178 modelled instruments in 12 families, each with its versions (rendered note by note into
multi-samples, as a sampled library is recorded), and the instruments taken out of the songs:

| Family | Versions |
|---|---|
| Keyboards | Grand, Bright, Upright, Ballad, Stage, Honky-Tonk, Felt Piano, Electric Grand, Toy Piano; Electric Piano, Suitcase EP, Reed EP, FM Electric Piano, Lo-Fi Keys, Clavinet, Harpsichord; Jazz, Rock, Gospel, Full Drawbar, Combo, Church Organ, Pipe Organ Flutes, Harmonium, Accordion, Melodica |
| Mallets | Vibraphone, Dreamy Vibes, Marimba, Xylophone, Glockenspiel, Celesta, Tubular Bells, Crotales, Kalimba, Music Box, Handpan |
| Guitars | Steel-String, 12-String, Nylon-String, Clean Electric, Surf, Ambient, Jazz, Muted, Funk, Crunch, Distortion, Overdrive Lead, Fuzz, Pedal Steel, Banjo, Mandolin, Ukulele |
| Bass | Finger, Pick, Fretless, Slap, Upright, Dub, Synth, Sub, Analog, Acid, Reese, 808, FM, Pluck Synth, Growl |
| Strings | String Ensemble, Slow, Cinematic, Chamber, Tremolo, Staccato and Pizzicato Strings, Solo Violin, Viola, Solo Cello, Dark Cello, Contrabass, Concert Harp |
| Brass | Trumpet, Muted Trumpet, Flugelhorn, Trombone, French Horn, Soft Horns, Tuba, Brass Section, Trumpet Section, Synth Brass |
| Woodwinds | Flute, Breathy Flute, Piccolo, Clarinet, Oboe, English Horn, Bassoon, Soprano / Alto / Tenor / Baritone Sax, Harmonica, Pan Flute, Recorder, Ocarina, Shakuhachi |
| Synths | Saw, Square, Sync, Acid, Sine, Big Lead, Supersaw, Hoover, Warm, Soft, Dark, Glass, Air, Choir and Supersaw Pad, PWM Strings, String Machine, Poly Synth, 80s Brass Poly, Pluck, Arp Pluck, Trance Pluck, House Stab, FM Bell, Chiptune |
| Voices | Choir Aah, Choir Ooh, Cathedral Choir, Male Choir, Female Ooh, Solo Voice, Breathy Vox, Scat Doo |
| World | Sitar, Koto, Shamisen, Oud, Bouzouki, Balalaika, Hammered Dulcimer, Zither, Steel Drum, Erhu, Bagpipe, Didgeridoo |
| Drums | Acoustic, Rock Room, Stadium, Garage, Funk, Jazz Brushes, Reggae, Afro, Breakbeat, Jungle, Lo-Fi, Dusty Sampler, Trap, Techno, Industrial, Electro, Linn, Vintage Rhythm Box, Electronic (808), Drum Machine 707, Dance (909), Marching Drumline |
| Percussion | Latin, Hand and Orchestral Percussion |

**The pianos** are modelled the way a piano sounds, and checked against recorded pianos (partial
levels and decays, attack to one second): a felt hammer whose brightness follows how hard the
key is struck (two **velocity layers**: soft notes darker, not only quieter); one to three stiff
strings a note a little apart (their partials beat); two decays per partial (the prompt sound
and the long aftersound — some twenty seconds at middle C), higher partials dying sooner; the
hammer's knock and the key bed's thump; and a **soundboard** heard from two places (**stereo**,
the bass a little to the left) — a dense set of wooden resonances. Other strings and mallets are
modal, bowed / blown / sung sounds, organs and synths additive, electric pianos FM, drums
membranes, wires and cymbal clusters.

## Riffs

`studio/riffs/catalog.js`: **156 standard riffs** (`riff_library.py`, written note by note on
a grid — drum grooves of many styles, bass lines, guitar parts, keyboard comping, arpeggios,
strings, brass, woodwinds, leads, world instruments) and **the riffs of every song** taken
apart (15 from the 19 songs). A riff (`rockshiny-riff/1`: `{bpm, bars, swing, key, preset, notes: [[beat, length,
midi, velocity]]}`) plays as it is — looped, in any key, on its instrument or any other — or
goes into Create to be edited.

## MIDI keyboards

`inst/studio/studio-midi.js`: the Web MIDI API (Chrome, Edge, Opera; Firefox asks) — notes with
their velocity play the instrument shown (on Create: the selected track, recorded when armed),
the **sustain pedal**, **pitch bend**, and knobs on the Smart Controls (CC 1 vibrato, 7 volume,
74 tone, 71 resonance, 73 / 72 attack / release, 91 reverb, 93 chorus, 94 drive).
`RSStudio.midi.virtual` is a MIDI keyboard in the page: its bytes go through the same parser
as a device's (the browser checks play with it).

## Your libraries

Presets, riffs and the song you are making stay in the browser (IndexedDB, localStorage):
**New library**, **★ Save** a preset (with your Smart Controls), presets made from a
selection, **Export** a library as a pack (`.rspack.json`) and **Import** one.

```bash
python3 -m rockshiny_studio build --songs ~/music --out mylib --pack mylib.rspack.json   # your songs -> a library + a pack
python3 -m rockshiny_studio library list|new|export|import ...
python3 -m rockshiny_studio preset SONG.mp3 --start 12.3 --end 13.1 -o p.json              # one note -> a preset
python3 -m rockshiny_studio render p.json -o note.wav --midi 64
python3 -m rockshiny_studio build [--only stdlib|songs|riffs]                            # rebuild studio/
```

Formats: a preset is `rockshiny-preset/2` (zones `{root, lo, hi, tune, loop, sample, vlo, vhi}`
or a drum `kit`; the Smart Controls; where it comes from; its measured timbre); its samples are
MP3 in a script (`studio/presets/samples/<id>.js`); a song's components are
`rockshiny-analysis/2`, its stems `rockshiny-stems/1`, the song itself
`studio/songs/<id>/song.js`; a song in the making `rockshiny-project/1`.

## In RockShiny (the Shiny module)

```python
from rockshiny_studio.shiny import studio_sidebar_ui, studio_stage_ui, studio_server, studio_static_assets

ui.nav_panel("Studio", ui.layout_sidebar(ui.sidebar(studio_sidebar_ui("studio")), studio_stage_ui("studio")))
studio = studio_server("studio")          # in the server; await studio["pause"]() when another page is shown
App(app_ui, server, static_assets=studio_static_assets())
```

Everything the page needs is the Studio's own: `inst/studio/` (the scripts and styles, with
`studio-shiny.js` / `studio-shiny.css` for the Shiny frame) and `studio/` (the library).

## Project layout

| | |
|---|---|
| `index.html`, `server.py`, `app.py` | the Studio from disk, with its Python server, as a Shiny app |
| `rockshiny_studio/` | the Python side: `stems` (Demucs / numpy), `decompose`, `collect`, `instruments`, `separate`, `sampler`, `stdlib` + `stdlib_extra`, `riffs` + `riff_library`, `timbre`, `build`, `jobs`, `server`, `cli`, `shiny/` |
| `inst/studio/` | the browser side: `studio-core`, `-sampler`, `-song`, `-midi`, `-create`, `-ui`, `-shiny` |
| `studio/` | the library: `presets/`, `songs/` (19 songs, each its `song.js`, analysis, stems, riffs), `riffs/` |
| `vendor/demucs/` | Demucs v4 (MIT) |
| `models/demucs/` | Demucs' weights (yours: not in the repository) |
| `tests/` | `test_studio_*.py`; `frontend/check_studio.py`, `frontend/check_shiny.py` (Chromium) |
| `tools/` | `studio_screenshots.py` |

## Tests

```bash
python3 -m unittest discover -s tests          # the Python side (Demucs on a short song when its weights are here)
python3 tests/frontend/check_studio.py         # the Studio in Chromium: from disk and with its server
python3 tests/frontend/check_shiny.py          # the Studio as a Shiny app
```

## Credits and license

MIT — see [LICENSE](LICENSE). The songs in `studio/songs/` were supplied as copyright-free and
free to use (see [studio/songs/README.md](studio/songs/README.md)). `vendor/demucs/` is Demucs by
Meta Platforms, Inc. (MIT, its [LICENSE](vendor/demucs/LICENSE)); its weights are not part of
this repository.
