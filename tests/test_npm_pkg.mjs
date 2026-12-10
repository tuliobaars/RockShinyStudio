import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";
import { createRequire } from "node:module";
import { execFileSync } from "node:child_process";

const ROOT = path.resolve(import.meta.dirname, "..");
const DIST = path.join(ROOT, "dist-npm");
const MANIFEST = JSON.parse(
  fs.readFileSync(path.join(ROOT, "npm", "open-songs.json"), "utf8")
);
const EXPECTED_SONGS = MANIFEST.songs;
const EXCLUDED_SONGS = [
  "get-back",
  "hold-the-line",
  "big-bad-john",
  "blame-game",
  "cosby-sweater",
  "come-on-chair-model",
  "deixe-me-ir-liva-remix",
  "cest-beau-la-bourgeoisie-radio",
  "cest-beau-la-bourgeoisie-extended",
];

function evalWindowScript(filePath) {
  const code = fs.readFileSync(filePath, "utf8");
  const sandbox = { window: {} };
  vm.runInNewContext(code, sandbox, { filename: filePath });
  return JSON.parse(JSON.stringify(sandbox.window));
}

test("dist-npm package.json and .npmrc conform to GitHub Packages rules", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(DIST, "package.json"), "utf8"));
  assert.equal(pkg.name, "@tuliobaars/rockshiny-studio");
  assert.equal(pkg.name, pkg.name.toLowerCase());
  assert.match(pkg.version, /^\d+\.\d+\.\d+/);
  assert.equal(pkg.publishConfig?.registry, "https://npm.pkg.github.com");
  assert.equal(pkg.repository?.url, "git+https://github.com/tuliobaars/RockShinyStudio.git");
  assert.equal(pkg.bin?.["rockshiny-studio"], "bin/rockshiny-studio.js");

  const npmrc = fs.readFileSync(path.join(DIST, ".npmrc"), "utf8").trim();
  assert.equal(npmrc, "@tuliobaars:registry=https://npm.pkg.github.com");
});

test("rebuilt studio/songs/catalog.js includes only the 10 open songs and all assets exist", () => {
  const win = evalWindowScript(path.join(DIST, "studio", "songs", "catalog.js"));
  const songs = win.RSStudioSongs?.songs;
  assert.ok(Array.isArray(songs), "RSStudioSongs.songs should be an array");

  const ids = songs.map((s) => s.id);
  assert.deepEqual(ids, EXPECTED_SONGS);

  for (const excluded of EXCLUDED_SONGS) {
    assert.ok(!ids.includes(excluded), `Excluded song ${excluded} should not be in catalog`);
    assert.ok(
      !fs.existsSync(path.join(DIST, "studio", "songs", excluded)),
      `Excluded song directory ${excluded} should not exist in dist-npm`
    );
  }

  for (const song of songs) {
    assert.ok(song.script, `${song.id} missing script`);
    assert.ok(song.analysis, `${song.id} missing analysis`);
    assert.ok(fs.existsSync(path.join(DIST, song.script)), `Missing ${song.script}`);
    assert.ok(fs.existsSync(path.join(DIST, song.analysis)), `Missing ${song.analysis}`);

    const dirEntries = fs.readdirSync(path.join(DIST, "studio", "songs", song.id));
    assert.ok(
      !dirEntries.some((f) => f.toLowerCase().endsWith(".mp3")),
      `Raw mp3 should not be packaged in studio/songs/${song.id}`
    );
  }
});

test("rebuilt studio/presets/catalog.js has valid samples and excludes dropped songs' presets", () => {
  const win = evalWindowScript(path.join(DIST, "studio", "presets", "catalog.js"));
  const presets = win.RSStudioCatalog?.presets;
  assert.ok(Array.isArray(presets) && presets.length > 170, "Expected >= 170 presets");

  const expectedTitles = new Set(
    evalWindowScript(path.join(DIST, "studio", "songs", "catalog.js")).RSStudioSongs.songs.map(
      (s) => s.title
    )
  );

  for (const preset of presets) {
    if (preset.family === "From songs") {
      const songTitle = preset.source?.song;
      assert.ok(
        expectedTitles.has(songTitle),
        `From-songs preset ${preset.id} belongs to excluded song "${songTitle}"`
      );
    }
    const sampleRel = preset.sampler?.samples;
    if (sampleRel) {
      assert.ok(
        fs.existsSync(path.join(DIST, sampleRel)),
        `Missing sample file ${sampleRel} for preset ${preset.id}`
      );
    }
  }
});

test("rebuilt studio/riffs/catalog.js includes standard riffs and only open-song riffs", () => {
  const win = evalWindowScript(path.join(DIST, "studio", "riffs", "catalog.js"));
  const riffs = win.RSStudioRiffs?.riffs;
  assert.ok(Array.isArray(riffs) && riffs.length >= 156, "Expected >= 156 riffs");

  const expectedTitles = new Set(
    evalWindowScript(path.join(DIST, "studio", "songs", "catalog.js")).RSStudioSongs.songs.map(
      (s) => s.title
    )
  );

  for (const riff of riffs) {
    if (riff.source?.song) {
      assert.ok(
        expectedTitles.has(riff.source.song),
        `Riff ${riff.id} belongs to excluded song "${riff.source.song}"`
      );
    }
  }
});

test("Node helper API and static HTTP server serve Studio cleanly", async () => {
  const require = createRequire(import.meta.url);
  const studio = require(path.join(DIST, "index.js"));

  const pkg = JSON.parse(fs.readFileSync(path.join(DIST, "package.json"), "utf8"));
  assert.equal(studio.version, pkg.version);
  assert.ok(fs.existsSync(studio.indexHtml));
  assert.ok(fs.existsSync(studio.instDir));
  assert.ok(fs.existsSync(studio.studioDir));

  const running = await studio.startServer({ host: "127.0.0.1", port: 0 });
  try {
    const home = await fetch(running.url);
    assert.equal(home.status, 200);
    const html = await home.text();
    assert.match(html, /RockShiny Studio/);

    const statusRes = await fetch(`${running.url}api/status`);
    assert.equal(statusRes.status, 200);
    const statusJson = await statusRes.json();
    assert.equal(statusJson.ok, true);
    assert.equal(statusJson.ffmpeg, false);
    assert.equal(statusJson.mode, "static-npm");

    const coreRes = await fetch(`${running.url}inst/studio/studio-core.js?v=0.5.2`);
    assert.equal(coreRes.status, 200);
    assert.match(coreRes.headers.get("content-type") || "", /javascript/);

    const catalogRes = await fetch(`${running.url}studio/songs/catalog.js?v=0.5.2`);
    assert.equal(catalogRes.status, 200);

    // Block sensitive/internal files & traversal
    const pkgRes = await fetch(`${running.url}package.json`);
    assert.equal(pkgRes.status, 404);

    const traversalRes = await fetch(`${running.url}studio/%2e%2e/%2e%2e/package.json`);
    assert.equal(traversalRes.status, 404);
  } finally {
    await running.close();
  }
});

test("CLI supports --version and --help", () => {
  const pkg = JSON.parse(fs.readFileSync(path.join(DIST, "package.json"), "utf8"));
  const binPath = path.join(DIST, "bin", "rockshiny-studio.js");
  const ver = execFileSync(process.execPath, [binPath, "--version"], { encoding: "utf8" }).trim();
  assert.equal(ver, pkg.version);

  const help = execFileSync(process.execPath, [binPath, "--help"], { encoding: "utf8" });
  assert.match(help, /--port/);
  assert.match(help, /--open/);
});
