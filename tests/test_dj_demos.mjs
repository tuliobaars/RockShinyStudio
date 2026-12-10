import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import vm from "node:vm";

const ROOT = path.resolve(import.meta.dirname, "..");
const FEATURED = [
  "cest-beau-la-bourgeoisie-radio",
  "cest-beau-la-bourgeoisie-extended",
  "come-on-chair-model",
  "deixe-me-ir-liva-remix",
  "hold-the-line",
  "get-back",
  "black",
];
const WITH_LYRICS = new Set([
  "cest-beau-la-bourgeoisie-radio",
  "come-on-chair-model",
  "deixe-me-ir-liva-remix",
  "hold-the-line",
]);

function loadStudioScripts() {
  const sandbox = {
    window: {},
    globalThis: {},
    Audio: class {
      addEventListener() {}
      removeAttribute() {}
      pause() {}
    },
    requestAnimationFrame: () => 0,
    cancelAnimationFrame: () => {},
  };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  for (const rel of ["inst/studio/studio-core.js", "inst/studio/studio-song.js", "inst/studio/studio-dj-demos.js"]) {
    const fp = path.join(ROOT, rel);
    vm.runInNewContext(fs.readFileSync(fp, "utf8"), sandbox, { filename: fp });
  }
  return sandbox.RSStudio;
}

test("at least 20 distinct DJ styles/approaches are defined with unique IDs", () => {
  const S = loadStudioScripts();
  assert.ok(Array.isArray(S.DJ_STYLES), "DJ_STYLES should be an array");
  assert.ok(S.DJ_STYLES.length >= 20, `Expected >= 20 DJ styles, got ${S.DJ_STYLES.length}`);
  const ids = new Set(S.DJ_STYLES.map((s) => s.id));
  assert.equal(ids.size, S.DJ_STYLES.length, "All DJ style IDs must be unique");
});

test("djKeysFor assigns dedicated O to Other and unique collision-free keys to all 10-12 lanes", () => {
  const S = loadStudioScripts();
  const reservedGlobalCodes = new Set([
    "Digit0", "KeyX", "KeyA", "KeyD", "KeyN",
    "BracketLeft", "BracketRight", "Backslash",
    "Minus", "Equal", "Backspace", "KeyL",
    "Comma", "Period", "Slash",
    "KeyQ", "KeyW", "KeyE", "KeyR",
    "KeyZ", "KeyF",
  ]);

  for (const sid of FEATURED) {
    const an = JSON.parse(fs.readFileSync(path.join(ROOT, "studio", "songs", sid, "analysis.json"), "utf8"));
    const km = S.djKeysFor(an.lanes);
    assert.equal(km.byLaneId.size, an.lanes.length, `${sid}: every lane must receive a key`);

    const otherEntry = km.byLaneId.get("other");
    assert.ok(otherEntry, `${sid}: must have an 'other' lane entry`);
    assert.equal(otherEntry.key, "O", `${sid}: 'other' lane must always be assigned 'O'`);
    assert.equal(otherEntry.code, "KeyO");
    assert.equal(otherEntry.dedicatedOther, true);

    for (const [lid, entry] of km.byLaneId) {
      assert.ok(
        !reservedGlobalCodes.has(entry.code),
        `${sid}: lane ${lid} key ${entry.code} collides with global DJ control`
      );
    }
  }
});

test("all 24 DJ styles generate valid, sorted, hydrated cues across all 4 featured songs", () => {
  const S = loadStudioScripts();
  for (const sid of FEATURED) {
    const an = JSON.parse(fs.readFileSync(path.join(ROOT, "studio", "songs", sid, "analysis.json"), "utf8"));
    const song = { id: sid, title: sid, artist: "Test" };
    for (const st of S.DJ_STYLES) {
      const demo = S.djDemoFor(song, an, st.id);
      assert.ok(demo, `${sid}/${st.id}: demo should exist`);
      assert.ok(demo.cues.length >= 4, `${sid}/${st.id}: expected >= 4 cues, got ${demo.cues.length}`);
      if (WITH_LYRICS.has(sid)) {
        assert.ok(demo.lyrics.length > 10, `${sid}/${st.id}: featured song should have synced lyrics`);
      }
      for (let i = 0; i < demo.cues.length; i++) {
        const c = demo.cues[i];
        assert.ok(c.t >= 0 && c.t < an.duration, `${sid}/${st.id}: cue ${i} time out of range`);
        assert.ok(c.key && c.key !== "?", `${sid}/${st.id}: cue ${i} missing resolved key (${c.kind}/${c.lane})`);
        assert.ok(c.badge && c.text, `${sid}/${st.id}: cue ${i} missing badge or text`);
        if (i > 0) assert.ok(c.t >= demo.cues[i - 1].t, `${sid}/${st.id}: cues must be sorted by time`);
      }
    }
  }
});

test("SongPlayer pitch and Key Lock math preserves pitch when Key Lock is enabled", () => {
  const S = loadStudioScripts();
  const p = new S.SongPlayer(null);

  // Default: 1.0x tempo, 0 st pitch, keyLock off -> ratio 1.0 (bypassed)
  assert.equal(p._effectivePitchShift(1.0, 0, false), 1.0);

  // Key Lock ON at 1.12x tempo, 0 st pitch -> net pitch = rate * shift = 1.0
  const shiftFast = p._effectivePitchShift(1.12, 0, true);
  assert.ok(Math.abs(1.12 * shiftFast - 1.0) < 1e-9);

  // Key Lock ON at 0.85x tempo, +2 st pitch -> net pitch = 2^(2/12)
  const shiftSlowUp = p._effectivePitchShift(0.85, 2, true);
  assert.ok(Math.abs(0.85 * shiftSlowUp - Math.pow(2, 2 / 12)) < 1e-9);

  // Key Lock OFF at 1.15x tempo, 0 st pitch -> shifter bypassed (ratio = 1.0, vinyl speed-up)
  assert.equal(p._effectivePitchShift(1.15, 0, false), 1.0);

  // Independent pitch shift via setPitch clamps to [-12, 12]
  p.setPitch(15);
  assert.equal(p.pitchSemitones, 12);
  p.setPitch(-18);
  assert.equal(p.pitchSemitones, -12);
  p.setKeyLock(true);
  assert.equal(p.keyLock, true);
});
