# @tuliobaars/rockshiny-studio

**RockShiny Studio** packaged for npm via GitHub Packages — a zero-friction browser DAW with **178 modelled instruments**, harvested song presets, **156+ riffs**, Web MIDI support, multi-track arrangement, and **4 pre-split multi-stem songs** (Pixabay-licensed) ready to play out of the box.

## Installing from GitHub Packages

1. Add the scope mapping to your project's `.npmrc`:

   ```ini
   @tuliobaars:registry=https://npm.pkg.github.com
   ```

2. Authenticate to GitHub Packages with a personal access token (classic) that has `read:packages` scope (either in `~/.npmrc` as `//npm.pkg.github.com/:_authToken=TOKEN` or via `npm login --scope=@tuliobaars --auth-type=legacy --registry=https://npm.pkg.github.com`).

3. Install the package:

   ```bash
   npm install @tuliobaars/rockshiny-studio
   ```

## Quick Start

### Launch from the command line

```bash
npx rockshiny-studio --open
```

Options:
- `--port <number>` / `-p` — Port to listen on (default: `8765`)
- `--host <address>` / `-H` — Host interface to bind (default: `127.0.0.1`)
- `--open` / `-o` — Open the Studio in your default browser

### Embed or serve programmatically in Node.js

```js
const studio = require("@tuliobaars/rockshiny-studio");

console.log(studio.indexHtml); // path to standalone index.html
console.log(studio.instDir);   // path to inst/studio JS/CSS assets
console.log(studio.studioDir); // path to studio/ presets, riffs, and songs

const running = await studio.startServer({ port: 8765 });
console.log("Studio listening at", running.url);
// await running.close();
```

## What's Included

- **Browser DAW (`index.html`, `inst/studio/`)** — Web Audio sampler, stem mixer, Smart Controls, piano roll, drum grid, Web MIDI recording, and WAV/MIDI export.
- **178 modelled multi-sample instruments** across 12 families + presets harvested from the bundled songs (`studio/presets/`).
- **156+ standard and song-extracted riffs** (`studio/riffs/`).
- **4 pre-split songs** (`studio/songs/`): `city-bgm`, `edyn`, `happy-epic`, and `hyper-techno-2` — from Pixabay, under the [Pixabay Content License](https://pixabay.com/service/license-summary/) (not covered by the MIT License).

> To decompose your *own* audio files into stems, install and run the Python backend from [tuliobaars/RockShinyStudio](https://github.com/tuliobaars/RockShinyStudio).

## License

Code: MIT — see [LICENSE](LICENSE). Bundled songs: Pixabay Content License.
