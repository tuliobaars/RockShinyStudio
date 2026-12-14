/* ---------------------------------------------------------------------------
 * studio-core.js -- RockShiny Studio: the data side.
 *
 *   RSStudio.CONTROLS       the Smart Controls (same table as rockshiny_studio/sampler.py)
 *   RSStudio.FAMILIES       the library's families (GarageBand's browser) and their colours
 *   RSStudio.loadScript()   JSONP: presets' samples, songs' analyses (works from disk, file://)
 *   RSStudio.samplesOf(p)   a preset's samples (base64 MP3 / WAV data URLs), loaded once
 *   RSStudio.store          the user's libraries (IndexedDB; localStorage if there is none)
 *   RSStudio.pack*          library packs (.rspack.json): export, import
 *   RSStudio.pitchOf()      the pitch of a recorded note (YIN), for presets made in the browser
 *   RSStudio.wavDataUrl()   samples -> a WAV data URL (presets made in the browser)
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  S.VERSION = "0.5.0";
  S.PRESET_FORMAT = "rockshiny-preset/2";
  S.PACK_FORMAT = "rockshiny-presetpack/1";

  // key: [label, group, min, max, scale, unit, default] -- rockshiny_studio/sampler.py CONTROLS
  S.CONTROLS = {
    attack: ["Attack", "Envelope", 0.0, 4.0, "pow", "s", 0.0],
    decay: ["Decay", "Envelope", 0.05, 20.0, "log", "s", 1.0],
    sustain: ["Sustain", "Envelope", 0.0, 1.0, "lin", "%", 1.0],
    release: ["Release", "Envelope", 0.01, 8.0, "log", "s", 0.3],
    cutoff: ["Tone", "Tone", 80.0, 20000.0, "log", "Hz", 20000.0],
    resonance: ["Resonance", "Tone", 0.0, 18.0, "lin", "dB", 0.0],
    drive: ["Drive", "Tone", 0.0, 1.0, "lin", "%", 0.0],
    chorus: ["Chorus", "Space", 0.0, 1.0, "lin", "%", 0.0],
    reverb: ["Reverb", "Space", 0.0, 1.0, "lin", "%", 0.15],
    vibrato: ["Vibrato", "Pitch", 0.0, 60.0, "lin", "cents", 0.0],
    rate: ["Rate", "Pitch", 0.5, 10.0, "log", "Hz", 5.5],
    octave: ["Octave", "Pitch", -3, 3, "int", "", 0],
    tune: ["Tune", "Pitch", -100.0, 100.0, "lin", "cents", 0.0],
    volume: ["Volume", "Output", -24.0, 12.0, "lin", "dB", 0.0],
    velocity: ["Velocity", "Output", 0.0, 1.0, "lin", "%", 0.6],
  };
  S.CONTROL_HELP = {
    attack: "How long the sound takes to fade in. 0: the recording's own attack.",
    decay: "How fast the level falls towards Sustain after the attack.",
    sustain: "The level held while the key is down (100 %: the recording's own envelope).",
    release: "How long the sound takes to die away after you let go of the key.",
    cutoff: "A low-pass filter: turn it down for a darker, softer sound.",
    resonance: "Emphasis at the Tone frequency: a synth-like peak.",
    drive: "Overdrive: warmth and grit, up to distortion.",
    chorus: "Doubled, slightly detuned copies: width and shimmer.",
    reverb: "The room: from dry to a large hall.",
    vibrato: "Pitch wobble depth (cents).",
    rate: "Vibrato speed.",
    octave: "Play it octaves up or down.",
    tune: "Fine tuning in cents.",
    volume: "The instrument's level.",
    velocity: "How much softer the sound gets when you play softly.",
  };
  S.defaultControls = function (over) {
    const c = {};
    for (const [k, v] of Object.entries(S.CONTROLS)) c[k] = v[6];
    return Object.assign(c, over || {});
  };

  // ---- the families (the library browser), colours from the home page's palette -------------------
  S.FAMILIES = {
    "Keyboards": ["#2bb3a3", '<path d="M3 5h18v14H3zm2 2v10h2.5v-4H7V7zm4.5 0v6H9v4h3V7zm3.5 0v6h-.5v4h3v-4H16V7z"/>'],
    "Mallets": ["#7fd1e8", '<path d="M4 15h16v3H4zm2-4h12v3H6zM14.5 3.5l2 2-5.4 5.4-2-2z"/>'],
    "Guitars": ["#ff7a45", '<path d="M19.6 2.4l2 2-3.2 3.2.7.7-1.4 1.4-.7-.7-2.6 2.6a4 4 0 0 1-1 4.5 5 5 0 0 1-3.6 1.4 3 3 0 0 1-2.7 2.4A3.3 3.3 0 0 1 2.6 16a3 3 0 0 1 2.4-2.7 5 5 0 0 1 1.4-3.6 4 4 0 0 1 4.5-1l2.6-2.6-.7-.7 1.4-1.4.7.7zM8 14a1.5 1.5 0 1 0 2.1 2.1A1.5 1.5 0 0 0 8 14z"/>'],
    "Bass": ["#6c7cff", '<path d="M7 4a5 5 0 0 1 5 5v7.2A3.5 3.5 0 1 1 10 13V9a3 3 0 0 0-6 0H2a5 5 0 0 1 5-5zm9 3h2v2h-2zm0 4h2v2h-2z"/>'],
    "Strings": ["#c9a227", '<path d="M12 2c1.7 0 3 1.3 3 3v3.2a4 4 0 0 1 2 3.5 4 4 0 0 1-1.3 3A3.5 3.5 0 0 1 12 22a3.5 3.5 0 0 1-3.7-7.3A4 4 0 0 1 7 11.7a4 4 0 0 1 2-3.5V5c0-1.7 1.3-3 3-3zm-.6 9v7h1.2v-7z"/>'],
    "Brass": ["#f5a524", '<path d="M2 9h3l2 1h7V8h2v2h2l4-4v12l-4-4h-2v2h-2v-2H7l-2 1H2z"/>'],
    "Woodwinds": ["#9bc45a", '<path d="M17.3 2.3l4.4 4.4-1.4 1.4-.7-.7L7.5 19.5a2.5 2.5 0 0 1-3.5 0 2.5 2.5 0 0 1 0-3.5L16.1 3.9l-.2-.2zM11 12a1 1 0 1 0 0 2 1 1 0 0 0 0-2zm2.5-2.5a1 1 0 1 0 0 2 1 1 0 0 0 0-2z"/>'],
    "Synths": ["#46c878", '<path d="M3 12h3l2-6 3 12 3-9 2 3h5v2h-6l-1-1.5-3 9-3-12-1 3.5H3z"/>'],
    "Voices": ["#e0566b", '<path d="M12 14a3 3 0 0 0 3-3V5a3 3 0 0 0-6 0v6a3 3 0 0 0 3 3zm5-3a5 5 0 0 1-10 0H5a7 7 0 0 0 6 6.9V21h2v-3.1A7 7 0 0 0 19 11z"/>'],
    "World": ["#d98b4a", '<path d="M12 2a10 10 0 1 1 0 20 10 10 0 0 1 0-20zm6.9 9A7 7 0 0 0 15 5.7c.6 1.5 1 3.3 1.1 5.3zM12 4.2c-.8 1-1.6 3.3-1.8 6.8h3.6c-.2-3.5-1-5.8-1.8-6.8zM9 5.7A7 7 0 0 0 5.1 11H8c.1-2 .5-3.8 1-5.3zM5.1 13A7 7 0 0 0 9 18.3c-.6-1.5-1-3.3-1.1-5.3zm5.1 0c.2 3.5 1 5.8 1.8 6.8.8-1 1.6-3.3 1.8-6.8zm4.8 5.3a7 7 0 0 0 3.9-5.3H16c-.1 2-.5 3.8-1 5.3z"/>'],
    "Drums": ["#8aa0c8", '<path d="M4 8c0-1.7 3.6-3 8-3s8 1.3 8 3v8c0 1.7-3.6 3-8 3s-8-1.3-8-3zm2 1.6V16c.9.7 3.2 1.4 6 1.4s5.1-.7 6-1.4V9.6C16.5 10.5 14.4 11 12 11s-4.5-.5-6-1.4z"/>'],
    "Percussion": ["#b0c75a", '<path d="M7 3c2.2 0 4 3.6 4 8s-1.8 8-4 8-4-3.6-4-8 1.8-8 4-8zm0 2c-1 0-2 2.7-2 6s1 6 2 6 2-2.7 2-6-1-6-2-6zm10-1c2.2 0 4 3.1 4 7s-1.8 7-4 7-4-3.1-4-7 1.8-7 4-7zm0 2c-1 0-2 2.2-2 5s1 5 2 5 2-2.2 2-5-1-5-2-5zM6 20h2v2H6zm10-1h2v3h-2z"/>'],
    "From songs": ["#c266d6", '<path d="M9 3v10.6A4 4 0 1 0 11 17V8h6V3z"/>'],
    "My library": ["#ffd27a", '<path d="M4 4h6l2 2h8v14H4zm8 5l-1.2 2.6-2.8.3 2.1 1.9-.6 2.8 2.5-1.4 2.5 1.4-.6-2.8 2.1-1.9-2.8-.3z"/>'],
  };
  S.CATEGORY_COLORS = { Bass: "#6c7cff", Keys: "#2bb3a3", Chords: "#2bb3a3", Lead: "#f5a524", Pad: "#c266d6", Pluck: "#ff7a45",
                        Voice: "#e0566b", Kick: "#9bc45a", Snare: "#8aa0c8", Hat: "#ffd27a", Percussion: "#7fd1e8", FX: "#46c878" };
  S.icon = (family) => `<svg viewBox="0 0 24 24" aria-hidden="true">${(S.FAMILIES[family] || S.FAMILIES.Synths)[1]}</svg>`;
  S.familyColor = (family) => (S.FAMILIES[family] || S.FAMILIES.Synths)[0];

  // ---- small helpers ------------------------------------------------------------------------------
  const NOTE = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
  S.noteName = (m) => { const r = Math.round(m); return NOTE[((r % 12) + 12) % 12] + (Math.floor(r / 12) - 1); };
  S.midiToHz = (m) => 440 * Math.pow(2, (m - 69) / 12);
  S.hzToMidi = (f) => 69 + 12 * Math.log2(f / 440);
  S.clamp = (x, a, b) => (x < a ? a : x > b ? b : x);
  S.fmtTime = (t) => { t = Math.max(0, t || 0); const m = Math.floor(t / 60), s = t - 60 * m; return `${m}:${s < 10 ? "0" : ""}${s.toFixed(1)}`; };
  S.fmtSec = (v) => (v < 1 ? `${Math.round(v * 1000)} ms` : `${(+v).toFixed(v < 10 ? 2 : 1)} s`);
  S.copy = (x) => JSON.parse(JSON.stringify(x));
  S.slug = (s) => String(s || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "preset";
  S.h = function (tag, cls, parent, text) {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    if (parent) parent.appendChild(e);
    return e;
  };
  S.esc = (s) => String(s == null ? "" : s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  // ---- JSONP: scripts next to the page (file:// cannot fetch() them) ---------------------------------
  const scripts = new Map();
  S.base = "";                                      // where studio/ is (the page sets it; Shiny: a mounted path)
  S.url = (rel) => (/^(https?:|data:|blob:|\/)/.test(rel) ? rel : S.base + rel);
  S.loadScript = function (src) {
    const url = S.url(src);
    if (scripts.has(url)) return scripts.get(url);
    const p = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = url; s.async = true;
      s.onload = () => resolve(url);
      s.onerror = () => { scripts.delete(url); reject(new Error("could not load " + src)); };
      document.head.appendChild(s);
    });
    scripts.set(url, p);
    return p;
  };
  // registries filled by the scripts: RSStudioSamples.push([id, [dataUrl...]]), RSStudioAnalyses.push(payload)
  function registry(name, keyOf) {
    const got = new Map(), waiting = new Map();
    const arr = root[name] || [];
    const add = (item) => {
      const k = keyOf(item);
      got.set(k, item);
      const w = waiting.get(k);
      if (w) { w.forEach((f) => f(item)); waiting.delete(k); }
    };
    arr.forEach(add);
    root[name] = { push: (...items) => items.forEach(add) };
    return {
      get: (k) => got.get(k),
      wait: (k, ms) => new Promise((resolve, reject) => {
        if (got.has(k)) return resolve(got.get(k));
        const list = waiting.get(k) || [];
        list.push(resolve);
        waiting.set(k, list);
        if (ms) setTimeout(() => reject(new Error("timed out waiting for " + k)), ms);
      }),
      put: add,
    };
  }
  const SAMPLES = registry("RSStudioSamples", (x) => x[0]);
  const ANALYSES = registry("RSStudioAnalyses", (x) => (x.song || {}).id);
  const STEMS = registry("RSStudioStems", (x) => x[0] + "/" + x[1]);            // [key, lane, dataUrl]
  const SONGDATA = registry("RSStudioSongData", (x) => x[0]);                    // [song id, dataUrl]
  const RIFFS = registry("RSStudioRiffSets", (x) => x.id);                       // riff sets (riffs of a song)
  S.registries = { samples: SAMPLES, analyses: ANALYSES, stems: STEMS, songs: SONGDATA, riffs: RIFFS };

  /** A preset's samples: [dataUrl, ...] (inline for user presets; else its script, loaded once). */
  S.samplesOf = async function (p) {
    const sp = p.sampler || {};
    if (Array.isArray(sp.data)) return sp.data;
    const id = sp.samplesId || (sp.samples || "").replace(/^.*\//, "").replace(/\.js$/, "");
    if (SAMPLES.get(id)) return SAMPLES.get(id)[1];
    if (!sp.samples) throw new Error(`${p.name}: no samples`);
    await S.loadScript(sp.samples);
    return (await SAMPLES.wait(id, 15000))[1];
  };
  S.analysisOf = async function (song) {
    if (ANALYSES.get(song.id)) return ANALYSES.get(song.id);
    if (song.analysisData) return song.analysisData;
    if (!song.analysis) return null;
    await S.loadScript(song.analysis);
    return ANALYSES.wait(song.id, 15000);
  };
  /** A lane's stem (analysis.stems: MP3 in a script next to analysis.js): its bytes. */
  S.stemBytes = async function (song, analysis, lane) {
    const key = ((analysis || {}).stems || {}).key || (analysis.song || {}).id;
    const k = key + "/" + lane.id;
    if (!STEMS.get(k)) {
      const dir = (song.analysis || "").replace(/[^/]*$/, "");
      await S.loadScript(/^(https?:|blob:|data:|\/)/.test(lane.audio) ? lane.audio : dir + lane.audio);
    }
    return S.dataUrlBytes((await STEMS.wait(k, 30000))[2]);
  };
  /** A song's audio as bytes: a file you opened, the library's script (studio/songs/<id>/song.js), or its URL. */
  S.songBytes = async function (song) {
    if (song.file instanceof Blob) return new Uint8Array(await song.file.arrayBuffer());
    if (song.script) {
      if (!SONGDATA.get(song.id)) await S.loadScript(song.script);
      return S.dataUrlBytes((await SONGDATA.wait(song.id, 30000))[1]);
    }
    const r = await fetch(song.url || S.url(song.file));
    if (!r.ok) throw new Error(r.statusText || "could not read the song");
    return new Uint8Array(await r.arrayBuffer());
  };
  S.dataUrlBytes = function (u) {
    const b64 = u.slice(u.indexOf(",") + 1), bin = atob(b64), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  };

  // ---- the built-in library (presets/catalog.js: window.RSStudioCatalog) ---------------------------
  S.builtIn = function () {
    const c = root.RSStudioCatalog || {};
    return (c.presets || []).map((p) => Object.assign(p, { _builtIn: true }));
  };
  S.songs = function () { return ((root.RSStudioSongs || {}).songs || []).slice(); };

  // ---- the user's libraries: IndexedDB ({id, name, created, presets: [...]}) -----------------------
  const DB = "rockshiny-studio", STORE_NAME = "libraries", LS = "rs-studio-libraries";
  function idb() {
    return new Promise((resolve, reject) => {
      if (!root.indexedDB) return reject(new Error("no IndexedDB"));
      let req;
      try { req = root.indexedDB.open(DB, 1); } catch (e) { return reject(e); }
      req.onupgradeneeded = () => req.result.createObjectStore(STORE_NAME, { keyPath: "id" });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error || new Error("IndexedDB refused"));
    });
  }
  async function tx(mode, fn) {
    const db = await idb();
    return new Promise((resolve, reject) => {
      const t = db.transaction(STORE_NAME, mode), st = t.objectStore(STORE_NAME);
      const r = fn(st);
      t.oncomplete = () => resolve(r && r.result !== undefined ? r.result : r);
      t.onerror = () => reject(t.error);
    });
  }
  S.store = {
    async list() {
      try { const all = await tx("readonly", (st) => st.getAll()); return (all || []).sort((a, b) => (a.created || "").localeCompare(b.created || "")); }
      catch (e) { try { return JSON.parse(localStorage.getItem(LS) || "[]"); } catch (e2) { return []; } }
    },
    async save(lib) {
      lib.modified = new Date().toISOString();
      try { await tx("readwrite", (st) => st.put(lib)); }
      catch (e) {
        const all = (await this.list()).filter((l) => l.id !== lib.id).concat([lib]);
        localStorage.setItem(LS, JSON.stringify(all));           // (may throw when full: the caller says so)
      }
      return lib;
    },
    async remove(id) {
      try { await tx("readwrite", (st) => st.delete(id)); }
      catch (e) { localStorage.setItem(LS, JSON.stringify((await this.list()).filter((l) => l.id !== id))); }
    },
    newLibrary(name) {
      return { id: "lib-" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6), name: name || "My library",
               created: new Date().toISOString(), presets: [] };
    },
  };

  // ---- packs: a library with its samples inside, as one JSON file --------------------------------
  /** A preset with its samples inline (what a pack or a user library keeps). */
  S.selfContained = async function (p) {
    const q = S.copy(p);
    delete q._builtIn; delete q._lib;
    q.sampler = q.sampler || {};
    q.sampler.data = await S.samplesOf(p);
    delete q.sampler.samples;
    return q;
  };
  S.makePack = async function (name, presets, meta) {
    const out = [];
    for (const p of presets) out.push(await S.selfContained(p));
    return Object.assign({ format: S.PACK_FORMAT, name: name || "RockShiny presets", created: new Date().toISOString(),
                           generator: "RockShiny Studio " + S.VERSION, presets: out }, meta || {});
  };
  /** A pack (parsed JSON) -> a user library; presets checked, ids kept unique inside it. */
  S.readPack = function (j) {
    if (!j || j.format !== S.PACK_FORMAT || !Array.isArray(j.presets)) {
      if (j && j.format === S.PRESET_FORMAT) j = { format: S.PACK_FORMAT, name: j.name, presets: [j] };
      else throw new Error("Not a RockShiny preset pack (rockshiny-presetpack/1) or preset.");
    }
    const lib = S.store.newLibrary(j.name || "Imported presets");
    const seen = new Set();
    for (const p of j.presets) {
      if (!p || p.format !== S.PRESET_FORMAT || !p.sampler || !Array.isArray(p.sampler.data)) continue;
      let id = p.id || S.slug(p.name), k = 2;
      while (seen.has(id)) id = `${p.id}-${k++}`;
      seen.add(id);
      p.id = id;
      p.controls = S.defaultControls(p.controls);
      lib.presets.push(p);
    }
    if (!lib.presets.length) throw new Error("The pack has no presets with samples.");
    return lib;
  };
  S.download = function (name, text, type) {
    const blob = new Blob([text], { type: type || "application/json" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 1000);
  };

  // ---- presets made in the browser: a recorded note -> a sampler zone ---------------------------
  /** The pitch (Hz) of a note (YIN on its steadiest 100 ms), or null. */
  S.pitchOf = function (x, sr, fmin, fmax) {
    fmin = fmin || 30; fmax = fmax || 2000;
    const W = Math.floor(0.05 * sr), n = x.length;
    if (n < 3 * W) return null;
    let best = null;
    for (const at of [0.3, 0.45, 0.6]) {
      const s = Math.floor(at * (n - 2 * W));
      const tmax = Math.min(W, Math.floor(sr / fmin)), tmin = Math.max(2, Math.floor(sr / fmax));
      const d = new Float64Array(tmax + 1);
      for (let tau = 1; tau <= tmax; tau++) {
        let acc = 0;
        for (let i = 0; i < W; i++) { const v = x[s + i] - x[s + i + tau]; acc += v * v; }
        d[tau] = acc;
      }
      let run = 0, tau0 = -1;
      const cm = new Float64Array(tmax + 1);
      cm[0] = 1;
      for (let tau = 1; tau <= tmax; tau++) { run += d[tau]; cm[tau] = run > 0 ? d[tau] * tau / run : 1; }
      for (let tau = tmin; tau <= tmax; tau++) {
        if (cm[tau] < 0.15) { while (tau + 1 <= tmax && cm[tau + 1] < cm[tau]) tau++; tau0 = tau; break; }
      }
      if (tau0 < 0) continue;
      const a = cm[tau0 - 1] || cm[tau0], b = cm[tau0], c = cm[tau0 + 1] || cm[tau0];
      const shift = (a - c) / (2 * (a - 2 * b + c) || 1);
      const f = sr / (tau0 + (Math.abs(shift) < 1 ? shift : 0));
      if (!best || cm[tau0] < best[1]) best = [f, cm[tau0]];
    }
    return best ? best[0] : null;
  };
  /** 16-bit mono WAV data URL of samples (Float32Array). */
  S.wavDataUrl = function (x, sr) {
    const n = x.length, buf = new ArrayBuffer(44 + 2 * n), v = new DataView(buf);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); v.setUint32(4, 36 + 2 * n, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, sr, true); v.setUint32(28, 2 * sr, true);
    v.setUint16(32, 2, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, 2 * n, true);
    for (let i = 0; i < n; i++) v.setInt16(44 + 2 * i, Math.max(-32768, Math.min(32767, Math.round(x[i] * 32767))), true);
    const bytes = new Uint8Array(buf);
    let bin = "";
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return "data:audio/wav;base64," + btoa(bin);
  };
  /** A one-zone sampler preset from a selection of a recording (made in the browser). */
  S.presetFromSelection = function (x, sr, opts) {
    opts = opts || {};
    // trim: from just before the onset to where it falls 60 dB under its peak; peak 0.9
    let pk = 0;
    for (let i = 0; i < x.length; i++) pk = Math.max(pk, Math.abs(x[i]));
    if (pk <= 0) throw new Error("The selection is silent.");
    const thr = pk * 0.01, floor = pk * 0.001;
    let a = 0; while (a < x.length && Math.abs(x[a]) < thr) a++;
    let b = x.length - 1; while (b > a && Math.abs(x[b]) < floor) b--;
    a = Math.max(0, a - Math.floor(0.004 * sr));
    const maxLen = Math.floor((opts.maxLen || 8) * sr);
    b = Math.min(b + 1, a + maxLen);
    const y = new Float32Array(b - a);
    for (let i = 0; i < y.length; i++) y[i] = 0.9 * x[a + i] / pk;
    const nf = Math.min(y.length, Math.floor(0.02 * sr));
    for (let i = 0; i < nf; i++) y[y.length - 1 - i] *= Math.sin((i / nf) * Math.PI / 2);
    const f = S.pitchOf(y, sr);
    const m = f ? S.hzToMidi(f) : 60, root = Math.round(m);
    const name = opts.name || (f ? `${opts.source || "Sample"} ${S.noteName(m)}` : `${opts.source || "Sample"} hit`);
    return {
      format: S.PRESET_FORMAT, id: S.slug(name) + "-" + Date.now().toString(36), name, family: "My library",
      category: f ? (f < 140 ? "Bass" : "Keys") : "Percussion", version: name, tags: ["made in the browser"],
      description: `Made from ${(y.length / sr).toFixed(2)} s of ${opts.source || "a recording"}${f ? ` (${S.noteName(m)}, ${f.toFixed(1)} Hz)` : " (no pitch: plays as recorded)"}.`,
      source: { upload: opts.source || null, start: opts.start, end: opts.end, method: "a selection, made into a preset in the browser" },
      quality: null, engine: "sampler",
      sampler: { zones: [{ root, lo: 0, hi: 127, tune: f ? Math.round(100 * (m - root) * 10) / 10 : 0, gain: 0, loop: null,
                           sample: 0, len: y.length / sr }], kit: null, oneShot: !f, data: [S.wavDataUrl(y, sr)], count: 1, rate: sr },
      controls: S.defaultControls({ release: 0.3 }),
    };
  };
})(window);
