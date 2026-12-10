# studio/songs/ — the songs RockShiny Studio takes apart

Six copyright-free songs, supplied as free to use, listed in [`songs.json`](songs.json).
Their original file names follow Pixabay's pattern (uploader, title, id), so titles and
artists are read from them — check the source pages before relying on a license:

| Song | Title | Artist | Genre | Original file |
|---|---|---|---|---|
| `edyn` | Edyn | Audio Club | Club / EDM | `audio-club-edyn-audio-club-edyn-343275` |
| `hyper-techno-2` | Hyper Techno 2 | AudioClubz | Techno | `audioclubz-audio-club-hyper-techno-2-319836` |
| `happy-epic` | Happy Epic | AudioDollar | Epic pop | `audiodollar-happy-epic-362840` |
| `city-bgm` | City BGM | kimurasukuru | City pop / BGM | `kimurasukuru-city-bgm-336601` |
| `miradar` | Miradar | miradar | Downtempo | `miradar--294311` |
| `haunting-echoes` | Haunting Echoes | u_u22nqmtaem | Dark cinematic | `u_u22nqmtaem-audio-1-haunting-echoes-311784` |

(Genres of the first four by ear; of the last two from their tempo and colour.)

Each song's folder (`edyn/`, …) holds the song and what the Studio found in it:

* `song.js` — the song itself (its 192 kbit/s MP3, base64, in a script: a page opened from
  disk can play and decode it);
* `analysis.js` / `analysis.json` — its components (separated by Demucs: htdemucs_ft and
  htdemucs_6s): one lane per instrument, with its notes or drum hits, its stem's waveform and
  level, its preset; the song's tempo and downbeat;
* `<lane>.js` — each lane's stem (MP3 in a script). The last lane, `other`, has no file: it
  is the rest of the song, which the page plays as the song less the other lanes — so all
  the lanes together are the song, exactly;
* `riffs.json` — the riffs found in it (the pattern each lane repeats most), also in
  `../riffs/catalog.js`.

The presets made of each lane's notes are in `../presets/from-songs/`. `catalog.js` lists
the songs for the page.

## Adding songs

Drop an MP3, M4A / AAC, Ogg, FLAC or WAV file here and add it to `songs.json` (a file it
does not list becomes a song named after the file), then

    python3 -m rockshiny_studio build --only songs [--song ID] [--engine demucs]

(with Demucs on a CPU, some ten minutes a song at the best quality; its stems are cached, so
a song rebuilt does not run the models again). The audio files here
are the build's input and are not in the repository (`.gitignore`): a song already built is
rebuilt from its `song.js`. Or open any song in the Studio with `python3 server.py` running
(or in RockShiny's Shiny app): it is taken apart there, without touching this folder.
