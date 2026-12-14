# studio/songs/ — the songs RockShiny Studio takes apart

Six songs from [Pixabay Music](https://pixabay.com/music/), used under the
[Pixabay Content License](https://pixabay.com/service/license-summary/) (free to use, no
attribution required; not covered by this repository's MIT License). They are listed in
[`songs.json`](songs.json). The original file name of each is its Pixabay download name
(uploader, title, Pixabay ID):

| Song | Title | Artist | Genre | Original file |
|---|---|---|---|---|
| `edyn` | Edyn | Audio Club | Club / EDM | `audio-club-edyn-audio-club-edyn-343275` |
| `hyper-techno-2` | Hyper Techno 2 | AudioClubz | Techno | `audioclubz-audio-club-hyper-techno-2-319836` |
| `happy-epic` | Happy Epic | AudioDollar | Epic pop | `audiodollar-happy-epic-362840` |
| `city-bgm` | City BGM | kimurasukuru | City pop / BGM | `kimurasukuru-city-bgm-336601` |
| `miradar` | Miradar | miradar | Downtempo | `miradar--294311` |
| `haunting-echoes` | Haunting Echoes | u_u22nqmtaem | Dark cinematic | `u_u22nqmtaem-audio-1-haunting-echoes-311784` |

(Genres of the first four by ear; of the last two from their tempo and colour.)

`edyn`, `hyper-techno-2`, `happy-epic` and `city-bgm` ship pre-split; `miradar` and
`haunting-echoes` ship as MP3 and are taken apart when the Studio runs with its server
(`./run.sh`). Each pre-split song's folder (`edyn/`, …) holds the song and what the Studio
found in it:

* `song.js` — the song itself (its 192 kbit/s MP3, base64, in a script: a page opened from
  disk can play and decode it);
* `analysis.js` / `analysis.json` — its components: one lane per instrument, with its notes or drum hits, its stem's waveform and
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

    python3 -m rockshiny_studio build --only songs [--song ID]

(stems are cached by the file's MD5, so a song rebuilt is not separated again). Only add
audio you have the right to redistribute. Or open any song in the Studio with `python3 server.py` running
(or in RockShiny's Shiny app): it is taken apart there, without touching this folder.
