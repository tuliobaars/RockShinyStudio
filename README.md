# RockShiny Studio

**Take a song apart into sample-exact stems, harvest its real instruments and drums as playable multi-sample presets, and build new tracks in a zero-friction browser DAW — standalone, offline from disk, or embedded in RockShiny.**

* **[Interactive Guide (docs/index.html)](docs/index.html)** — full walkthrough of stem separation, MIDI export, and workflows.
* **[Technical Reference (docs/REFERENCE.md)](docs/REFERENCE.md)** — all 178 instruments, CLI reference, Web MIDI CCs, formats, and Shiny API.
* **In-App Tutorial** — click **Tutorial** in the top bar for the 12-step guided tour.

## Why RockShiny Studio?

- **Stems that sum back to the exact song (−140 dB):** a built-in numpy engine splits a song into bass, chords / keys / pads / leads, 5 drum lanes (kick, snare, hi-hat, cymbals, percussion), and a residual *other* — mute the original and play every lane, and it nulls against the original. No model download, no GPU.
- **Play any song's actual instruments:** Isolated notes and averaged drum hits are sliced straight from the stems into multi-sample presets you can play on a keyboard or MIDI controller.
- **178 modelled instruments + 156 riffs:** Velocity-layered stereo soundboard pianos, guitars, brass, synths, and drum kits ready out of the box alongside your own `.rspack.json` libraries.
- **One-command MIDI extraction & multi-track creation:** Export separated lanes as Standard MIDI (`.mid`), jam with Web MIDI, or arrange loops and export WAV/MIDI directly from the browser.

## Quick Start

```bash
./setup.sh                               # creates .venv (Python 3.12, numpy, Shiny, SciPy)
./run.sh                                 # launches the Studio at http://127.0.0.1:8765
./run.sh check                           # verifies Python, numpy, and FFmpeg
./run.sh midi SONG.mp3 -o out.mid        # separates a song and exports Standard MIDI (.mid)
```

- **Zero-install offline mode:** Open `index.html` directly from disk — the six bundled songs play, four of them come pre-split, every preset plays, and Create works immediately (taking *your* songs apart needs `./run.sh`).
- **Shiny app / module:** Run `./run.sh app` (`.venv/bin/shiny run app.py`) or embed `rockshiny_studio.shiny` inside RockShiny.
- **Requirements:** Python 3.9+ with numpy, and FFmpeg for reading MP3 / M4A / FLAC / Ogg. See [docs/REFERENCE.md](docs/REFERENCE.md).

---

## 1 · Take Songs Apart (Gold Test)

Open one of the six bundled tracks or drop in your own **MP3, M4A/AAC, WAV, FLAC, or Ogg**. YIN and polyphonic trackers transcribe the notes and drum hits; harmonic/percussive separation and onset-band masks split the drums into kick, snare, hi-hat, cymbals, and percussion; harmonic-comb masks give each note lane the partials of its own notes; everything unclaimed stays in *other*. Notes and hits export as Standard MIDI.

In **Components**, mute the original and play **All components**: Web Audio plays *other* as the exact sample-aligned difference (`original − sum(lanes)`), passing a **−140 dB** null test against the original recording.

| | |
|---|---|
| ![Song tab](docs/studio-song.jpg)<br>**1 · Song**: listen, loop any section, slice a single note into a preset, or click *Take it apart*. | ![Components tab](docs/studio-components.jpg)<br>**2 · Components**: solo/mute stem lanes with transcribed notes — audition any lane with its own preset or any library sound. |

---

## 2 · Playable Presets & 178-Instrument Library

Every decomposed song yields presets cut directly from its stems (attack, body, seamless sustain loop, and bleed-cancelled averaged drum hits). Alongside them sit **178 modelled multi-sample instruments across 12 families** — including stereo soundboard pianos with dual velocity layers and beating strings — shaped in real time with **Smart Controls** and **Web MIDI** (velocity, sustain pedal, pitch bend, and CC knobs).

| | |
|---|---|
| ![Instruments library](docs/studio-instruments.jpg)<br>**3 · Instruments**: 178 modelled sounds across 12 families, Smart Controls, keyboard/drum pads, and Web MIDI. | ![Presets from songs](docs/studio-from-songs.jpg)<br>**Harvested From Songs**: play back instruments and drum kits extracted directly from the recordings. |

---

## How It Works

Python separates stems, transcribes notes, and slices multi-samples once (cached by MD5); the browser runs sample-exact stem mixing, synthesis, MIDI recording, and export locally via Web Audio.

![How RockShiny Studio works](docs/images/architecture.svg)

---

## 3 · Riffs, Loops & Multi-Track Creation

Browse **156 standard riffs** (drum grooves, bass lines, comping, arpeggios, leads) plus riffs extracted from every decomposed song — audition in any key on any instrument, then drop them into **Create**:

- Multi-track timeline, **piano roll**, and **drum grid** with loop, metronome, undo, and live **Web MIDI recording**.
- Save custom presets, riffs, and libraries in the browser (IndexedDB), share libraries as `.rspack.json` packs, and export finished tracks to **WAV** or **Standard MIDI (`.mid`)**.

| | |
|---|---|
| ![Riffs and loops](docs/studio-loops.jpg)<br>**Riffs & Loops**: 156 standard riffs + song loops, transposed and previewed live on any preset. | ![Create multi-track timeline](docs/studio-create.jpg)<br>**4 · Create**: arrange tracks, edit notes in the piano roll or drum grid, record MIDI, and export WAV or `.mid`. |

---

## CLI, Shiny Module & Tests

```bash
python3 -m rockshiny_studio stems SONG.mp3 -o stems/                     # export WAV stems
python3 -m rockshiny_studio decompose SONG.mp3 -o parts --presets mylib  # components + presets
python3 -m rockshiny_studio midi SONG.mp3 -o song.mid [--lane bass]      # export Standard MIDI
python3 -m unittest discover -s tests                                    # Python unit tests
node --test tests/test_dj_demos.mjs                                      # DJ mode tests
python3 tests/frontend/check_studio.py                                   # Chromium check (disk + server)
```

For the complete CLI, all 12 instrument families, Web MIDI CC table, file schemas, and `rockshiny_studio.shiny` integration snippet, see **[docs/REFERENCE.md](docs/REFERENCE.md)**.

## Credits & License

Code: MIT — see [LICENSE](LICENSE). © tuliobaars (creator, sole author, and maintainer).

Bundled songs: the six tracks in `studio/songs/` are from [Pixabay](https://pixabay.com/music/) under the [Pixabay Content License](https://pixabay.com/service/license-summary/); each one's uploader and Pixabay ID are listed in [studio/songs/README.md](studio/songs/README.md). They are not covered by the MIT License.
