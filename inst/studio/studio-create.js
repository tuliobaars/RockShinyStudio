/* ---------------------------------------------------------------------------
 * studio-create.js -- RockShiny Studio, step 4: Create. Riffs, and songs made of them.
 *
 *   RSStudio.riffs()                   the riffs: the library's (studio/riffs/catalog.js -- grooves, bass
 *                                      lines, guitar parts, comping, arpeggios ... and the riffs of the
 *                                      songs taken apart) and yours (kept in the browser)
 *   new RSStudio.Sequencer(engine)     plays tracks of clips on the audio clock (a look-ahead scheduler)
 *   RSStudio.Project                   a song in the making: tempo, tracks (an instrument each), clips
 *                                      (a pattern of notes, repeated over the clip's length)
 *   RSStudio.CreatePage                the page: the riff browser, the arrangement, the piano roll,
 *                                      the transport (play, loop, record, metronome), export
 *   RSStudio.renderProject(project)    the project rendered offline -> an AudioBuffer (WAV export, tests)
 *   RSStudio.midiFile(project)         the project as a Standard MIDI File (bytes)
 *
 * A riff ("rockshiny-riff/1"): {id, name, category, style, bpm, bars, beats, swing, key, preset,
 * notes: [[beat, length, midi, velocity]]} -- beats are quarter notes from the riff's start.
 * A project ("rockshiny-project/1"): {name, bpm, beats, swing, transpose, loop: [bar, bar] | null,
 * tracks: [{id, name, preset, volume (dB), mute, solo, clips: [{id, start (bar), length (bars),
 * transpose, riff, pattern: {bars, notes}}]}]}.
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const h = (...a) => S.h(...a), clamp = (...a) => S.clamp(...a);
  const OAC = root.OfflineAudioContext || root.webkitOfflineAudioContext;
  S.RIFF_FORMAT = "rockshiny-riff/1";
  S.PROJECT_FORMAT = "rockshiny-project/1";
  const RIFF_KEY = "rs-studio-riffs", PROJECT_KEY = "rs-studio-project";
  S.RIFF_CATEGORIES = ["Drums", "Bass", "Guitar", "Keys", "Synth", "Strings", "Brass", "Woodwinds", "Lead", "World"];
  const CAT_COLOR = { Drums: "#8aa0c8", Bass: "#6c7cff", Guitar: "#ff7a45", Keys: "#2bb3a3", Synth: "#46c878", Strings: "#c9a227",
                      Brass: "#f5a524", Woodwinds: "#9bc45a", Lead: "#e0566b", World: "#c266d6" };
  S.riffColor = (cat) => CAT_COLOR[cat] || "#a3a8b8";

  // ---- riffs -----------------------------------------------------------------------------------------
  S.riffStore = {
    list() { try { return JSON.parse(localStorage.getItem(RIFF_KEY) || "[]"); } catch (e) { return []; } },
    save(r) {
      const all = this.list().filter((x) => x.id !== r.id);
      all.push(r);
      localStorage.setItem(RIFF_KEY, JSON.stringify(all));
      return r;
    },
    remove(id) { localStorage.setItem(RIFF_KEY, JSON.stringify(this.list().filter((x) => x.id !== id))); },
  };
  const extra = [];                                 // riffs of songs taken apart in this session (the server, the Shiny app)
  S.addRiffs = function (list) {
    for (const r of list || []) if (r && r.id && !extra.some((x) => x.id === r.id)) extra.push(r);
    if (S.app && S.app.create) S.app.create.renderRiffs();
  };
  S.riffs = function () {
    const lib = ((root.RSStudioRiffs || {}).riffs || []).map((r) => Object.assign(r, { _builtIn: true }));
    return lib.concat(extra, S.riffStore.list().map((r) => Object.assign(r, { _mine: true })));
  };
  /** Which riff categories suit a preset (the Instruments page shows those). */
  S.riffCategoriesFor = function (p) {
    if (!p) return [];
    if ((p.sampler || {}).kit) return ["Drums"];
    const fam = { Keyboards: ["Keys"], Mallets: ["Keys", "Synth"], Guitars: ["Guitar", "Lead"], Bass: ["Bass"], Strings: ["Strings"],
                  Brass: ["Brass", "Lead"], Woodwinds: ["Woodwinds", "Lead"], Synths: ["Synth", "Lead"], Voices: ["Lead", "Strings"],
                  World: ["World", "Lead"] }[p.family];
    if (fam) return fam;
    return { Bass: ["Bass"], Keys: ["Keys"], Pad: ["Synth", "Strings"], Lead: ["Lead", "Synth"], Pluck: ["Guitar", "Synth"], Voice: ["Lead"] }[p.category] || ["Keys", "Synth"];
  };
  /** Swing: the off-beat eighths moved to `swing` of the beat (0.5: straight; 0.66: triplet feel). */
  S.swingBeat = function (beat, swing) {
    if (!swing || swing <= 0.5) return beat;
    const b = Math.floor(beat), f = beat - b;
    return b + (f < 0.5 ? f * 2 * swing : swing + (f - 0.5) * 2 * (1 - swing));
  };
  const isKit = (p) => !!(p && p.sampler && p.sampler.kit);

  // ---- the project ---------------------------------------------------------------------------------------
  let uid = 0;
  const newId = (p) => `${p}-${Date.now().toString(36)}${(uid++).toString(36)}`;
  S.Project = {
    create(name) {
      return { format: S.PROJECT_FORMAT, name: name || "My song", bpm: 110, beats: 4, swing: 0, transpose: 0, loop: null, tracks: [], created: new Date().toISOString() };
    },
    /** A riff as a clip (its notes as the clip's pattern). */
    clipOf(riff, startBar, lengthBars) {
      const bars = riff.bars || 1;
      return { id: newId("clip"), start: startBar || 0, length: lengthBars || Math.max(bars, 4 * Math.ceil(bars / 4)), transpose: 0, riff: riff.id || null,
               name: riff.name, swing: riff.swing || 0, pattern: { bars, notes: S.copy(riff.notes || []) } };
    },
    addTrack(pr, preset, name) {
      const t = { id: newId("trk"), name: name || (preset ? preset.name : "Track"), preset: preset ? preset.id : null, volume: 0, mute: false, solo: false, clips: [] };
      pr.tracks.push(t);
      return t;
    },
    /** The end of the last clip (bars). */
    length(pr) { let e = 0; for (const t of pr.tracks) for (const c of t.clips) e = Math.max(e, c.start + c.length); return e; },
    check(pr) {
      if (!pr || pr.format !== S.PROJECT_FORMAT || !Array.isArray(pr.tracks)) throw new Error("Not a RockShiny project (rockshiny-project/1).");
      pr.bpm = clamp(+pr.bpm || 110, 30, 300); pr.beats = pr.beats || 4;
      for (const t of pr.tracks) { t.id = t.id || newId("trk"); t.clips = (t.clips || []).filter((c) => c.pattern && Array.isArray(c.pattern.notes)); }
      return pr;
    },
  };

  /** Every note a project plays between two song beats: [{track, beat (song), len (beats), midi, vel}]. */
  S.projectNotes = function (pr, fromBeat, toBeat, tracks) {
    const out = [], B = pr.beats || 4;
    const soloing = pr.tracks.some((t) => t.solo);
    for (const t of tracks || pr.tracks) {
      if (t.mute || (soloing && !t.solo)) continue;
      for (const c of t.clips) {
        const c0 = c.start * B, c1 = (c.start + c.length) * B, P = Math.max(0.25, (c.pattern.bars || 1) * B);
        if (c1 <= fromBeat || c0 >= toBeat) continue;
        const k0 = Math.max(0, Math.floor((fromBeat - c0) / P) - 1), k1 = Math.ceil((Math.min(toBeat, c1) - c0) / P);
        const drums = !!t._kit;
        for (let k = k0; k <= k1; k++) {
          const base = c0 + k * P;
          for (const n of c.pattern.notes) {
            const b = base + S.swingBeat(n[0], c.swing || pr.swing || 0);
            if (b < fromBeat || b >= toBeat || b >= c1 || b < c0) continue;
            const m = drums ? n[2] : n[2] + (c.transpose || 0) + (pr.transpose || 0);
            out.push({ track: t, beat: b, len: Math.max(0.05, Math.min(n[1], c1 - b)), midi: clamp(m, 0, 127), vel: n[3] == null ? 0.8 : n[3] });
          }
        }
      }
    }
    return out.sort((a, b) => a.beat - b.beat);
  };

  // ---- the sequencer: tracks on the audio clock ------------------------------------------------------------
  class Sequencer {
    constructor(engine) {
      this.engine = engine; this.project = null; this.playing = false;
      this.instruments = new Map();              // track id -> Instrument
      this.anchors = []; this.schedBeat = 0; this.schedTime = 0;
      this.metronome = false; this.listeners = new Set();
      this._timer = null; this.ahead = 0.2;
    }
    on(f) { this.listeners.add(f); return () => this.listeners.delete(f); }
    _emit(ev, arg) { for (const f of this.listeners) try { f(ev, arg); } catch (e) { console.error(e); } }
    get bps() { return (this.project ? this.project.bpm : 120) / 60; }
    /** The loop (beats), or null: the song plays to its end and stops (a song without clips, or while
     *  recording, plays on). */
    loopBeats() {
      const pr = this.project, B = (pr && pr.beats) || 4;
      if (pr && pr.loop && pr.loop[1] > pr.loop[0]) return [pr.loop[0] * B, pr.loop[1] * B];
      return null;
    }
    endBeat() {
      const pr = this.project, len = pr ? S.Project.length(pr) * ((pr && pr.beats) || 4) : 0;
      return len > 0 && !this.keepGoing ? len : Infinity;
    }
    /** The song position (beats) now. */
    position() {
      if (!this.playing || !this.engine.ctx) return this.startBeat || 0;
      const now = this.engine.ctx.currentTime;
      let a = this.anchors[0];
      for (const x of this.anchors) if (x.t <= now) a = x;
      return a ? a.beat + Math.max(0, now - a.t) * this.bps : 0;
    }
    async load(tr) {
      const pr = this.project, want = tr.preset;
      const have = this.instruments.get(tr.id);
      if (have && have.preset.id === want) return have;
      if (have) { have.dispose(); this.instruments.delete(tr.id); }
      const p = this.presetOf ? this.presetOf(want) : null;
      if (!p) return null;
      const ins = await this.engine.instrument(Object.assign({}, p, { controls: S.defaultControls(p.controls) }));
      if (this.project !== pr || tr.preset !== want) { ins.dispose(); return null; }
      ins.setControls({ volume: (S.defaultControls(p.controls).volume || 0) + (tr.volume || 0) });
      tr._kit = isKit(p);
      this.instruments.set(tr.id, ins);
      return ins;
    }
    async loadAll() { if (this.project) await Promise.all(this.project.tracks.map((t) => this.load(t).catch(() => null))); }
    setTrackVolume(tr) {
      const ins = this.instruments.get(tr.id), p = this.presetOf && this.presetOf(tr.preset);
      if (ins && p) ins.setControls({ volume: (S.defaultControls(p.controls).volume || 0) + (tr.volume || 0) });
    }
    drop(trackId) { const ins = this.instruments.get(trackId); if (ins) { ins.dispose(); this.instruments.delete(trackId); } }
    async play(fromBeat) {
      const ctx = this.engine.ensure();
      await this.loadAll();
      this.stop(true);
      const lp = this.loopBeats();
      let b = fromBeat != null ? fromBeat : this.startBeat || 0;
      if (lp && (b < lp[0] || b >= lp[1])) b = lp[0];
      if (!lp && b >= this.endBeat()) b = 0;
      this.startBeat = b;
      this.schedBeat = b; this.schedTime = ctx.currentTime + 0.05;
      this.anchors = [{ t: this.schedTime, beat: b }];
      this.playing = true;
      this._tick();
      this._timer = setInterval(() => this._tick(), 25);
      this._emit("play");
    }
    stop(quiet) {
      if (this._timer) clearInterval(this._timer);
      this._timer = null;
      if (this.playing) this.startBeat = this.position();
      this.playing = false;
      for (const ins of this.instruments.values()) ins.allOff(true);
      if (!quiet) this._emit("stop");
    }
    seek(beat) { const was = this.playing; this.startBeat = Math.max(0, beat); if (was) this.play(this.startBeat); else this._emit("seek"); }
    _tick() {
      const ctx = this.engine.ctx;
      if (!ctx || !this.playing || !this.project) return;
      const horizon = ctx.currentTime + this.ahead, bps = this.bps, lp = this.loopBeats(), last = this.endBeat();
      if (!lp && this.position() >= last) { this.startBeat = 0; this.stop(); return; }       // the end of the song
      let guard = 0;
      while (this.schedTime < horizon && guard++ < 16) {
        let end = this.schedBeat + (horizon - this.schedTime) * bps;
        if (lp && end > lp[1]) end = lp[1];
        if (!lp && end > last) end = last;
        if (end <= this.schedBeat) break;
        this._schedule(this.schedBeat, end, this.schedTime, bps);
        this.schedTime += (end - this.schedBeat) / bps;
        this.schedBeat = end;
        if (lp && this.schedBeat >= lp[1] - 1e-9) {
          this.schedBeat = lp[0];
          this.anchors.push({ t: this.schedTime, beat: lp[0] });
          if (this.anchors.length > 8) this.anchors.shift();
        }
      }
    }
    _schedule(a, b, t0, bps) {
      const pr = this.project;
      for (const n of S.projectNotes(pr, a, b)) {
        const ins = this.instruments.get(n.track.id);
        if (!ins) continue;
        const when = t0 + (n.beat - a) / bps;
        ins.noteOn(n.midi, n.vel, when);
        if (!n.track._kit) ins.noteOff(n.midi, when + n.len / bps);
      }
      if (this.metronome) {
        for (let k = Math.ceil(a - 1e-9); k < b; k++) this._click(t0 + (k - a) / bps, k % (pr.beats || 4) === 0);
      }
    }
    _click(when, accent) {
      const ctx = this.engine.ctx, o = ctx.createOscillator(), g = ctx.createGain();
      o.frequency.value = accent ? 1760 : 1320;
      g.gain.setValueAtTime(0.0001, when); g.gain.exponentialRampToValueAtTime(accent ? 0.35 : 0.2, when + 0.002);
      g.gain.exponentialRampToValueAtTime(0.0001, when + 0.05);
      o.connect(g); g.connect(this.engine.master); o.start(when); o.stop(when + 0.06);
    }
  }
  S.Sequencer = Sequencer;

  /** A project rendered offline (every track, from bar 0 to its end + a tail): an AudioBuffer (stereo). */
  S.renderProject = async function (pr, presetOf, opts) {
    opts = opts || {};
    const sr = opts.sampleRate || 44100, B = pr.beats || 4, bps = pr.bpm / 60;
    const bars = opts.bars || Math.max(1, S.Project.length(pr));
    const seconds = bars * B / bps + (opts.tail == null ? 2 : opts.tail);
    const ctx = new OAC(2, Math.ceil(seconds * sr), sr);
    const bus = ctx.createGain(); bus.connect(ctx.destination);
    for (const t of pr.tracks) {
      const p = presetOf(t.preset);
      if (!p) continue;
      const q = Object.assign({}, p, { controls: S.defaultControls(p.controls) });
      q.controls.volume = (q.controls.volume || 0) + (t.volume || 0);
      const buffers = await S.decodeSamples(ctx, q);
      const ins = new S.Instrument(ctx, q, buffers, bus);
      t._kit = isKit(p);
      for (const n of S.projectNotes(pr, 0, bars * B, [t])) {
        const when = n.beat / bps;
        ins.noteOn(n.midi, n.vel, when);
        if (!t._kit) ins.noteOff(n.midi, when + n.len / bps);
      }
    }
    return ctx.startRendering();
  };
  /** An AudioBuffer -> a 16-bit WAV (bytes). */
  S.wavBytes = function (buf) {
    const ch = buf.numberOfChannels, n = buf.length, sr = buf.sampleRate;
    const out = new ArrayBuffer(44 + 2 * n * ch), v = new DataView(out);
    const w = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
    w(0, "RIFF"); v.setUint32(4, 36 + 2 * n * ch, true); w(8, "WAVE"); w(12, "fmt "); v.setUint32(16, 16, true);
    v.setUint16(20, 1, true); v.setUint16(22, ch, true); v.setUint32(24, sr, true); v.setUint32(28, 2 * sr * ch, true);
    v.setUint16(32, 2 * ch, true); v.setUint16(34, 16, true); w(36, "data"); v.setUint32(40, 2 * n * ch, true);
    const data = []; for (let c = 0; c < ch; c++) data.push(buf.getChannelData(c));
    let peak = 0; for (const d of data) for (let i = 0; i < n; i++) peak = Math.max(peak, Math.abs(d[i]));
    const g = peak > 0.99 ? 0.99 / peak : 1;
    let o = 44;
    for (let i = 0; i < n; i++) for (let c = 0; c < ch; c++) { v.setInt16(o, Math.round(clamp(data[c][i] * g, -1, 1) * 32767), true); o += 2; }
    return new Uint8Array(out);
  };

  // ---- MIDI files ------------------------------------------------------------------------------------------
  const GM_PROGRAM = { Keyboards: 0, Mallets: 11, Guitars: 25, Bass: 33, Strings: 48, Brass: 61, Woodwinds: 65, Synths: 81, Voices: 52, World: 104 };
  /** A project as a Standard MIDI File (format 1: a tempo track and one per track; drums on channel 10). */
  S.midiFile = function (pr, presetOf) {
    const PPQ = 480, B = pr.beats || 4;
    const vlq = (n) => { const b = [n & 127]; while ((n >>= 7)) b.unshift((n & 127) | 128); return b; };
    const str = (s) => Array.from(new TextEncoder().encode(s));
    const chunk = (id, bytes) => str(id).concat([(bytes.length >>> 24) & 255, (bytes.length >>> 16) & 255, (bytes.length >>> 8) & 255, bytes.length & 255], bytes);
    const tracks = [];
    const us = Math.round(60000000 / pr.bpm);
    const name = str(pr.name || "RockShiny");
    tracks.push([0, 0xff, 0x03].concat(vlq(name.length), name, [0, 0xff, 0x51, 3, (us >> 16) & 255, (us >> 8) & 255, us & 255],
                                     [0, 0xff, 0x58, 4, B, 2, 24, 8], [0, 0xff, 0x2f, 0]));
    let next = 0;
    const bars = Math.max(1, S.Project.length(pr));
    for (const t of pr.tracks) {
      const p = presetOf ? presetOf(t.preset) : null;
      const kit = isKit(p) || !!t._kit;
      t._kit = kit;
      let ch = 9;
      if (!kit) { if (next % 16 === 9) next++; ch = next % 16; next++; }
      const ev = [];
      for (const n of S.projectNotes(pr, 0, bars * B, [t])) {
        const on = Math.round(n.beat * PPQ), off = Math.round((n.beat + (kit ? 0.25 : n.len)) * PPQ);
        ev.push([on, 1, [0x90 | ch, n.midi, clamp(Math.round(n.vel * 127), 1, 127)]]);
        ev.push([off, 0, [0x80 | ch, n.midi, 0]]);
      }
      ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      const tn = str(t.name || "Track");
      let bytes = [0, 0xff, 0x03].concat(vlq(tn.length), tn);
      if (!kit) bytes = bytes.concat([0, 0xc0 | ch, GM_PROGRAM[(p || {}).family] || 0]);
      let last = 0;
      for (const [tick, , msg] of ev) { bytes = bytes.concat(vlq(tick - last), msg); last = tick; }
      bytes = bytes.concat([0, 0xff, 0x2f, 0]);
      tracks.push(bytes);
    }
    let out = chunk("MThd", [0, 1, 0, tracks.length, PPQ >> 8, PPQ & 255]);
    for (const t of tracks) out = out.concat(chunk("MTrk", t));
    return new Uint8Array(out);
  };

  const GM_DRUM_LANE = { kick: 36, snare: 38, hat: 42, percussion: 56, Kick: 36, Snare: 38, Hat: 42, Percussion: 56 };
  /** Pick a fitting library preset for a General MIDI program / drum channel. */
  function presetForGm(program, drums, presets) {
    const all = presets || [];
    const byId = (id) => all.find((p) => p.id === id);
    if (drums) return byId("acoustic-kit") || all.find((p) => isKit(p)) || all[0] || null;
    const prog = program || 0;
    const pick = prog <= 7 ? "grand-piano" : prog <= 15 ? "vibraphone" : prog <= 23 ? "jazz-organ"
      : prog <= 31 ? "clean-guitar" : prog <= 39 ? "finger-bass" : prog <= 51 ? "string-ensemble"
      : prog <= 55 ? "choir-aah" : prog <= 63 ? "trumpet" : prog <= 79 ? "flute"
      : prog <= 87 ? "saw-lead" : prog <= 95 ? "warm-pad" : "sitar";
    return byId(pick) || all.find((p) => !isKit(p)) || all[0] || null;
  }

  /** A separated song analysis -> a Create project (rockshiny-project/1) with one track per lane (drums merged). */
  S.analysisToProject = function (analysis, song, presetOf, laneIds) {
    const bpm = clamp(Math.round((analysis.tempo && analysis.tempo.bpm) || 120), 30, 300);
    const bps = bpm / 60, B = 4;
    const pr = S.Project.create((song && song.title) || (analysis.song && analysis.song.title) || "Separated song");
    pr.bpm = bpm;
    const wanted = laneIds ? new Set(laneIds) : null;
    const drumNotes = [];
    let drumPreset = null;
    for (const ln of analysis.lanes || []) {
      if (wanted && !wanted.has(ln.id)) continue;
      const n = ln.notes || {}, ts = n.t || [], ds = n.d || [], ms = n.m || [], vs = n.v || [];
      if (!ts.length) continue;
      const isDrum = ln.kind === "hits" || ["kick", "snare", "hat", "percussion"].includes(ln.id);
      if (isDrum) {
        if (!drumPreset && ln.preset) drumPreset = (presetOf && presetOf(ln.preset)) || null;
        const fallback = GM_DRUM_LANE[ln.id] || GM_DRUM_LANE[ln.category] || 38;
        for (let i = 0; i < ts.length; i++) {
          const b = Math.max(0, +(ts[i] * bps).toFixed(4));
          const m = clamp(Math.round(ms[i] || fallback), 0, 127);
          const v = +(vs[i] == null ? 0.8 : vs[i]).toFixed(2);
          drumNotes.push([b, 0.25, m, v]);
        }
        continue;
      }
      const p = (ln.preset && presetOf && presetOf(ln.preset)) || presetForGm(GM_PROGRAM[ln.category] || 0, false, S.app ? S.app.allPresets() : []);
      const tr = S.Project.addTrack(pr, p, ln.name);
      const notes = [];
      let maxB = 4;
      for (let i = 0; i < ts.length; i++) {
        const b = Math.max(0, +(ts[i] * bps).toFixed(4));
        const len = Math.max(0.06, +((ds[i] || 0.25) * bps).toFixed(4));
        const m = clamp(Math.round(ms[i] || 60), 0, 127);
        const v = +(vs[i] == null ? 0.8 : vs[i]).toFixed(2);
        notes.push([b, len, m, v]);
        if (b + len > maxB) maxB = b + len;
      }
      const bars = Math.max(1, Math.ceil(maxB / B));
      tr.clips.push({ id: newId("clip"), start: 0, length: bars, transpose: 0, riff: null, name: ln.name, swing: 0, pattern: { bars, notes } });
    }
    if (drumNotes.length) {
      drumNotes.sort((a, b) => a[0] - b[0]);
      const p = drumPreset || presetForGm(0, true, S.app ? S.app.allPresets() : []);
      const tr = S.Project.addTrack(pr, p, "Drums");
      tr._kit = true;
      const maxB = drumNotes.reduce((acc, x) => Math.max(acc, x[0] + x[1]), 4);
      const bars = Math.max(1, Math.ceil(maxB / B));
      tr.clips.push({ id: newId("clip"), start: 0, length: bars, transpose: 0, riff: null, name: "Drums", swing: 0, pattern: { bars, notes: drumNotes } });
    }
    return pr;
  };

  /** Separated song analysis -> Standard MIDI File bytes. */
  S.analysisToMidi = function (analysis, song, presetOf, laneIds) {
    const pr = S.analysisToProject(analysis, song, presetOf, laneIds);
    return S.midiFile(pr, presetOf);
  };

  /** Parsed Standard MIDI File (RSStudio.readMidiFile) -> Create project. */
  S.projectFromMidi = function (parsed, name, presets) {
    const pr = S.Project.create(name || "Imported MIDI");
    pr.bpm = clamp(Math.round(parsed.bpm || 120), 30, 300);
    const B = pr.beats || 4;
    for (const mt of parsed.tracks || []) {
      const p = presetForGm(mt.program, mt.drums, presets);
      const tr = S.Project.addTrack(pr, p, mt.name);
      tr._kit = !!mt.drums;
      const notes = (mt.notes || []).map(([m, beat, len, vel]) => [+beat.toFixed(4), +Math.max(0.05, len).toFixed(4), clamp(Math.round(m), 0, 127), +(vel == null ? 0.8 : vel).toFixed(2)]);
      const maxB = notes.reduce((acc, x) => Math.max(acc, x[0] + x[1]), 4);
      const bars = Math.max(1, Math.ceil(maxB / B));
      tr.clips.push({ id: newId("clip"), start: 0, length: bars, transpose: 0, riff: null, name: mt.name || "MIDI", swing: 0, pattern: { bars, notes } });
    }
    return pr;
  };

  // ---- the page ---------------------------------------------------------------------------------------------
  const GRID = { "1/4": 1, "1/8": 0.5, "1/16": 0.25, "1/8T": 1 / 3, "1/32": 0.125 };
  class CreatePage {
    constructor(app, sec) {
      this.app = app; this.root = sec;
      this.seq = new Sequencer(app.engine);
      this.seq.presetOf = (id) => app._presetById(id);
      this.preview = new Sequencer(app.engine);
      this.preview.presetOf = (id) => app._presetById(id);
      this.project = this._restore();
      this.seq.project = this.project;
      this.sel = { track: null, clip: null, notes: new Set() };
      this.grid = "1/16"; this.cat = "Drums"; this.query = ""; this.quantize = true; this.recording = false;
      this.held = new Map(); this.undo = [];
      this.build(sec);
      this.seq.on((ev) => this._onSeq(ev));
      this.preview.on((ev) => { if (ev === "stop") this._previewId = null; this._previewChanged(); });
      this.renderAll();
      const loop = () => { if (this.seq.playing || this._dirtyDraw) { this._dirtyDraw = false; this.drawArrangement(); this.drawRoll(); this._posText(); } requestAnimationFrame(loop); };
      requestAnimationFrame(loop);
    }
    // ---- persistence
    _restore() {
      try { const pr = JSON.parse(localStorage.getItem(PROJECT_KEY) || "null"); if (pr) return S.Project.check(pr); } catch (e) { /* a broken save */ }
      return S.Project.create();
    }
    save() {
      try { localStorage.setItem(PROJECT_KEY, JSON.stringify(this.project, (k, v) => (k.startsWith("_") ? undefined : v))); } catch (e) { /* full */ }
    }
    changed(redraw) { this.save(); if (redraw !== false) this.renderAll(); if (this.app.tab === "create") this.app.updateLcd(); }
    remember() { this.undo.push(JSON.stringify(this.project, (k, v) => (k.startsWith("_") ? undefined : v))); if (this.undo.length > 50) this.undo.shift(); }
    doUndo() {
      const s = this.undo.pop();
      if (!s) { this.app.toast("Nothing to undo.", "info", 1500); return; }
      this.setProject(JSON.parse(s), true);
    }
    setProject(pr, keepInstruments) {
      this.seq.stop();
      if (!keepInstruments) for (const id of [...this.seq.instruments.keys()]) this.seq.drop(id);
      const was = this.sel || {};
      this.project = S.Project.check(pr);
      this.seq.project = this.project;
      const t = this.project.tracks.find((x) => x.id === was.track);                   // (undo: the same selection)
      this.sel = t ? { track: t.id, clip: t.clips.some((c) => c.id === was.clip) ? was.clip : null, notes: new Set() }
        : { track: this.project.tracks[0] ? this.project.tracks[0].id : null, clip: null, notes: new Set() };
      for (const [id] of this.seq.instruments) if (!this.project.tracks.some((x) => x.id === id)) this.seq.drop(id);
      this.changed();
    }
    track(id) { return this.project.tracks.find((t) => t.id === (id || this.sel.track)) || null; }
    clip() { const t = this.track(); return t && t.clips.find((c) => c.id === this.sel.clip) || null; }

    // ---- building
    build(sec) {
      const app = this.app;
      // the riff browser
      const [bp] = app.panel(sec, "rsc-browser", "Riffs", "riffs");
      const sb = h("input", "rss-search", bp);
      sb.type = "search"; sb.placeholder = "Search riffs\u2026"; sb.setAttribute("aria-label", "Search the riffs");
      sb.addEventListener("input", () => { this.query = sb.value; this.renderRiffs(); });
      this.catsEl = h("div", "rsc-cats", bp);
      this.riffList = h("div", "rsc-riffs", bp);
      this.riffList.setAttribute("role", "listbox");
      const ba = h("div", "rss-lib-actions", bp);
      app.btn(ba, "New track", "plus", () => this.addEmptyTrack(), "An empty track: pick its instrument, draw its notes");
      // the arrangement
      const mid = h("div", "rsc-main", sec);
      const [ap, ah] = app.panel(mid, "rsc-arrange", "Arrangement", "arrange");
      const tr = h("div", "rss-transport rsc-transport", ap);
      this.playBtn = app.btn(tr, "", "play", () => this.toggle(), "Play / stop (Space)", "rss-play");
      this.recBtn = app.btn(tr, "", "rec", () => this.toggleRecord(), "Record into the selected track (your MIDI keyboard or the computer's)", "rss-round rsc-rec");
      this.loopBtn = app.btn(tr, "Loop", "loop", () => this.toggleLoop(), "Loop the selected clip's bars (or the whole song); off: the song plays to its end", "rss-toggle");
      this.metroBtn = app.btn(tr, "", "metro", () => { this.seq.metronome = !this.seq.metronome; this.metroBtn.classList.toggle("is-on", this.seq.metronome); },
                              "Metronome", "rss-round");
      this.posEl = h("span", "rss-time rsc-pos", tr, "1.1");
      const bpmL = h("label", "rsc-field", tr, "BPM ");
      this.bpmIn = h("input", null, bpmL); this.bpmIn.type = "number"; this.bpmIn.min = 30; this.bpmIn.max = 300; this.bpmIn.step = 1;
      this.bpmIn.addEventListener("change", () => { this.remember(); this.project.bpm = clamp(+this.bpmIn.value || 110, 30, 300); this.bpmIn.value = this.project.bpm; if (this.seq.playing) this.seq.play(this.seq.position()); this.changed(false); });
      const keyL = h("label", "rsc-field", tr, "Key ");
      this.keyIn = h("select", null, keyL);
      for (let k = -6; k <= 6; k++) { const o = h("option", null, this.keyIn, k === 0 ? "as written" : (k > 0 ? "+" : "") + k); o.value = k; }
      this.keyIn.title = "Transpose every pitched track (semitones)";
      this.keyIn.addEventListener("change", () => { this.remember(); this.project.transpose = +this.keyIn.value; this.changed(); });
      const swL = h("label", "rsc-field", tr, "Swing ");
      this.swingIn = h("input", null, swL); this.swingIn.type = "range"; this.swingIn.min = 0.5; this.swingIn.max = 0.75; this.swingIn.step = 0.01;
      this.swingIn.title = "Swing: off-beat eighths later (50 %: straight, 66 %: a triplet feel)";
      this.swingIn.addEventListener("input", () => { this.project.swing = +this.swingIn.value <= 0.505 ? 0 : +this.swingIn.value; this.changed(false); });
      const sp = h("span", "rsc-grow", tr);
      sp.textContent = "";
      this.midiBtn = app.btn(tr, "MIDI", "midi", () => this.enableMidi(), "Play and record with a MIDI keyboard (Web MIDI)", "rss-small");
      const ex = h("div", "rsc-menu", tr);
      this.exportBtn = app.btn(ex, "Export", "save", () => ex.classList.toggle("is-open"), "Export the song", "rss-small");
      const menu = h("div", "rsc-menu-list", ex);
      [["WAV audio", () => this.exportWav()], ["MIDI file", () => this.exportMidi()], ["Project (.json)", () => this.exportProject()],
       ["Import MIDI (.mid)\u2026", () => this.openMidi()], ["Open a project\u2026", () => this.openProject()], ["New project", () => this.newProject()]].forEach(([label, fn]) => {
        const b = h("button", null, menu, label); b.type = "button";
        b.addEventListener("click", () => { ex.classList.remove("is-open"); fn(); });
      });
      document.addEventListener("pointerdown", (e) => { if (!ex.contains(e.target)) ex.classList.remove("is-open"); }, true);
      this.projName = h("input", "rsc-name", ah);
      this.projName.setAttribute("aria-label", "The song's name");
      this.projName.addEventListener("change", () => { this.project.name = this.projName.value.trim() || "My song"; this.changed(false); });
      const arr = (this.arrEl = h("div", "rsc-arr", ap));
      this.rulerRow = h("div", "rsc-row rsc-ruler-row", arr);
      h("div", "rsc-strip", this.rulerRow, "");
      this.ruler = h("canvas", "rsc-ruler", this.rulerRow);
      this.rowsEl = h("div", "rsc-rows", arr);
      this.emptyEl = h("div", "rss-empty", ap, "");
      this.ruler.addEventListener("pointerdown", (e) => { const b = this._barAt(e, this.ruler); this.seq.seek(b * this.project.beats); this._dirtyDraw = true; });
      // the editor
      const [ep, eh] = app.panel(mid, "rsc-editor", "Notes", "roll");
      const et = h("div", "rss-transport rsc-edit-tools", ep);
      this.clipName = h("b", "rsc-clip-name", et, "");
      const gL = h("label", "rsc-field", et, "Grid ");
      const gs = h("select", null, gL);
      Object.keys(GRID).forEach((k) => { const o = h("option", null, gs, k); o.value = k; if (k === this.grid) o.selected = true; });
      gs.addEventListener("change", () => { this.grid = gs.value; this.drawRoll(); });
      const lenL = h("label", "rsc-field", et, "Pattern ");
      this.patIn = h("select", null, lenL);
      [1, 2, 4, 8].forEach((k) => { const o = h("option", null, this.patIn, `${k} bar${k > 1 ? "s" : ""}`); o.value = k; });
      this.patIn.addEventListener("change", () => { const c = this.clip(); if (!c) return; this.remember(); c.pattern.bars = +this.patIn.value; c.pattern.notes = c.pattern.notes.filter((n) => n[0] < c.pattern.bars * this.project.beats); this.changed(); });
      app.btn(et, "", "down", () => this.transposeSel(-1), "Selected notes (or all) a semitone down", "rss-round");
      app.btn(et, "", "up", () => this.transposeSel(1), "Selected notes (or all) a semitone up", "rss-round");
      this.quantBtn = app.btn(et, "Quantize", "grid", () => this.quantizeClip(), "Snap the notes to the grid (recording snaps as it goes)", "rss-small");
      app.btn(et, "Save as riff", "star", () => this.saveRiff(), "Keep this pattern in your riffs", "rss-small");
      app.btn(et, "", "trash", () => this.deleteSel(), "Delete the selected notes (or the clip) (Delete)", "rss-round rss-danger");
      const vL = h("label", "rsc-field", et, "Velocity ");
      this.velIn = h("input", null, vL); this.velIn.type = "range"; this.velIn.min = 0.05; this.velIn.max = 1; this.velIn.step = 0.01; this.velIn.value = 0.8;
      this.velIn.addEventListener("input", () => { const c = this.clip(); if (!c) return; for (const i of this.sel.notes) if (c.pattern.notes[i]) c.pattern.notes[i][3] = +this.velIn.value; this.changed(false); this.drawRoll(); });
      const rw = h("div", "rsc-roll-wrap", ep);
      this.roll = h("canvas", "rsc-roll", rw);
      this.roll.tabIndex = 0;
      this.rollEmpty = h("div", "rss-empty rsc-roll-empty", rw, "Pick a clip (or add a riff) to see its notes.");
      this._rollEvents();
      this._arrEvents();
    }
    renderAll() {
      const pr = this.project;
      this.bpmIn.value = pr.bpm; this.keyIn.value = pr.transpose || 0; this.swingIn.value = pr.swing || 0.5; this.projName.value = pr.name || "";
      this.loopBtn.classList.toggle("is-on", !!pr.loop);
      this.renderRiffs();
      this.renderTracks();
      this.drawArrangement(); this.drawRoll(); this._posText();
    }

    // ---- the riff browser
    renderRiffs() {
      const cats = S.RIFF_CATEGORIES.concat(["From songs", "My riffs"]);
      const all = S.riffs();
      this.catsEl.innerHTML = "";
      for (const c of cats) {
        const n = all.filter((r) => this._inCat(r, c)).length;
        if (!n && c === "My riffs" && this.cat !== c) continue;
        const b = h("button", "rsc-cat" + (this.cat === c ? " is-on" : ""), this.catsEl);
        b.type = "button"; b.dataset.cat = c;
        b.style.setProperty("--fc", S.riffColor(c) || "#c266d6");
        b.innerHTML = `<span>${S.esc(c)}</span><i>${n}</i>`;
        b.addEventListener("click", () => { this.cat = c; this.renderRiffs(); });
      }
      const words = this.query.toLowerCase().split(/\s+/).filter(Boolean);
      const list = words.length ? all.filter((r) => words.every((w) => [r.name, r.category, r.style, (r.tags || []).join(" "), (r.source || {}).song].join(" ").toLowerCase().includes(w)))
        : all.filter((r) => this._inCat(r, this.cat));
      this.riffList.innerHTML = "";
      for (const r of list) {
        const row = h("div", "rsc-riff" + (this._previewId === r.id ? " is-playing" : ""), this.riffList);
        row.dataset.id = r.id; row.setAttribute("role", "option");
        row.style.setProperty("--fc", S.riffColor(r.category));
        const play = h("button", "rsc-riff-play", row);
        play.type = "button"; play.title = "Listen (loops)"; play.dataset.act = "preview";
        play.innerHTML = `<svg viewBox="0 0 24 24">${this._previewId === r.id ? S.ICONS.stop : S.ICONS.play}</svg>`;
        play.addEventListener("click", (e) => { e.stopPropagation(); this.previewRiff(r); });
        const meta = h("div", "rsc-riff-meta", row);
        h("b", null, meta, r.name);
        const p = this.app._presetById(r.preset);
        h("span", null, meta, [r.style, `${r.bars} bar${r.bars > 1 ? "s" : ""}`, `${Math.round(r.bpm)} bpm`, p ? p.name : null].filter(Boolean).join(" \u00b7 "));
        const add = h("button", "rsc-riff-add", row, "+");
        add.type = "button"; add.title = "Add to the song (a new track, or the selected track if it suits)"; add.dataset.act = "add";
        add.addEventListener("click", (e) => { e.stopPropagation(); this.addRiff(r); });
        row.addEventListener("dblclick", () => this.addRiff(r));
        if (r._mine) {
          const x = h("button", "rss-x", row, "\u00d7"); x.type = "button"; x.title = "Delete this riff";
          x.addEventListener("click", (e) => { e.stopPropagation(); if (root.confirm(`Delete the riff \u201c${r.name}\u201d?`)) { S.riffStore.remove(r.id); this.renderRiffs(); } });
        }
      }
      if (!list.length) h("div", "rss-empty", this.riffList, this.cat === "My riffs" ? "Your riffs: \u201cSave as riff\u201d under the notes keeps one." : "Nothing here.");
    }
    _inCat(r, c) {
      if (c === "My riffs") return !!r._mine;
      if (c === "From songs") return !!(r.source && r.source.song) && !r._mine;
      return r.category === c && !(r.source && r.source.song) && !r._mine;
    }
    _previewChanged() { this.renderRiffs(); if (this.app.renderInstRiffs) this.app.renderInstRiffs(); }
    /** Listen to a riff (looped, on its instrument -- or presetId's --, at its tempo); again: stop. */
    async previewRiff(r, presetId) {
      if (this._previewId === r.id && this.preview.playing) { this.preview.stop(); this._previewId = null; this._previewChanged(); return; }
      this.app.engine.ensure();
      this.preview.stop();
      for (const id of [...this.preview.instruments.keys()]) this.preview.drop(id);
      const pr = S.Project.create("preview");
      pr.bpm = r.bpm || 110;
      const p = this.app._presetById(presetId || r.preset) || this.app._presetById(r.category === "Drums" ? "acoustic-kit" : "grand-piano");
      const t = S.Project.addTrack(pr, p);
      const c = S.Project.clipOf(r, 0, r.bars || 1);
      c.transpose = r._transpose || 0;
      t.clips.push(c);
      pr.loop = [0, r.bars || 1];                                 // (a riff listened to: over and over)
      this.preview.project = pr;
      this._previewId = r.id;
      if (this.seq.playing) this.seq.stop();
      if (this.app.player.playing) this.app.player.pause();
      await this.preview.play(0);
      this._previewChanged();
      return this.preview;
    }
    stopPreview() { if (this.preview.playing) this.preview.stop(); this._previewId = null; }
    get previewing() { return this.preview.playing ? this._previewId : null; }
    addRiff(r, opts) {
      opts = opts || {};
      this.stopPreview();
      this.remember();
      const pr = this.project;
      if (!pr.tracks.some((t) => t.clips.length)) pr.bpm = Math.round(r.bpm || pr.bpm);
      let t = this.track();
      const p = this.app._presetById(opts.preset || r.preset) || this.app._presetById(r.category === "Drums" ? "acoustic-kit" : "grand-piano");
      const fits = t && !opts.newTrack && (isKit(this.app._presetById(t.preset)) === (r.category === "Drums"));
      if (!fits) t = S.Project.addTrack(pr, p, r.category === "Drums" ? (p ? p.name : "Drums") : `${r.category}: ${p ? p.name : ""}`);
      const start = t.clips.reduce((e, c) => Math.max(e, c.start + c.length), 0);
      const c = S.Project.clipOf(r, start);
      c.transpose = opts.transpose || 0;
      t.clips.push(c);
      this.sel = { track: t.id, clip: c.id, notes: new Set() };
      this.seq.load(t);
      this.changed();
      this.app.toast(`\u201c${r.name}\u201d on ${t.name}, bar ${start + 1}.`, "ok", 2200);
      return c;
    }
    addEmptyTrack() {
      this.remember();
      const p = this.app.current || this.app._presetById("grand-piano");
      const t = S.Project.addTrack(this.project, p);
      const c = { id: newId("clip"), start: 0, length: 4, transpose: 0, riff: null, name: "Clip", swing: 0, pattern: { bars: 1, notes: [] } };
      t.clips.push(c);
      this.sel = { track: t.id, clip: c.id, notes: new Set() };
      this.seq.load(t);
      this.changed();
    }

    // ---- tracks (the strips on the left of the arrangement)
    renderTracks() {
      const pr = this.project;
      this.rowsEl.innerHTML = "";
      this.trackCanvases = new Map();
      this.emptyEl.textContent = pr.tracks.length ? "" : "An empty song: add a riff from the left (+), or a new track. Then play, loop, edit its notes, record your own.";
      this.emptyEl.style.display = pr.tracks.length ? "none" : "";
      for (const t of pr.tracks) {
        const p = this.app._presetById(t.preset);
        const row = h("div", "rsc-row" + (t.id === this.sel.track ? " is-sel" : ""), this.rowsEl);
        row.dataset.track = t.id;
        const strip = h("div", "rsc-strip", row);
        strip.style.setProperty("--lc", p ? S.familyColor(p.family) : "#a3a8b8");
        const nm = h("input", "rsc-track-name", strip);
        nm.value = t.name; nm.setAttribute("aria-label", "Track name");
        nm.addEventListener("change", () => { t.name = nm.value.trim() || t.name; this.changed(false); });
        nm.addEventListener("keydown", (e) => e.stopPropagation());
        const ins = h("select", "rsc-track-ins", strip);
        ins.setAttribute("aria-label", "Instrument");
        this._presetOptions(ins, t.preset, isKit(p));
        ins.addEventListener("change", () => { this.remember(); t.preset = ins.value; const q = this.app._presetById(t.preset); if (q && /^(Track|Drums|[A-Za-z]+: )/.test(t.name)) t.name = q.name; this.seq.load(t); this.changed(); });
        const btns = h("div", "rss-lane-btns", strip);
        const mute = h("button", "rss-ms" + (t.mute ? " is-on" : ""), btns, "M"); mute.type = "button"; mute.dataset.act = "mute"; mute.title = "Mute";
        const solo = h("button", "rss-ms" + (t.solo ? " is-on" : ""), btns, "S"); solo.type = "button"; solo.dataset.act = "solo"; solo.title = "Solo";
        const del = h("button", "rss-ms", btns, "\u00d7"); del.type = "button"; del.title = "Delete the track";
        mute.addEventListener("click", () => { t.mute = !t.mute; this.changed(); });
        solo.addEventListener("click", () => { t.solo = !t.solo; this.changed(); });
        del.addEventListener("click", () => { if (!root.confirm(`Delete the track \u201c${t.name}\u201d?`)) return; this.remember(); this.project.tracks = this.project.tracks.filter((x) => x !== t); this.seq.drop(t.id); if (this.sel.track === t.id) this.sel = { track: null, clip: null, notes: new Set() }; this.changed(); });
        const vol = h("input", "rss-lane-vol", strip);
        vol.type = "range"; vol.min = -24; vol.max = 6; vol.step = 0.5; vol.value = t.volume || 0; vol.title = "Volume";
        vol.addEventListener("input", () => { t.volume = +vol.value; this.seq.setTrackVolume(t); this.save(); });
        strip.addEventListener("pointerdown", (e) => { if (e.target === strip) this.select(t.id, null); });
        const cv = h("canvas", "rsc-lane", row);
        cv.dataset.track = t.id;
        this.trackCanvases.set(t.id, cv);
      }
    }
    _presetOptions(sel, cur, kit) {
      const fams = {};
      for (const q of this.app.allPresets()) { if (isKit(q) !== !!kit) continue; (fams[q.family] = fams[q.family] || []).push(q); }
      for (const [f, qs] of Object.entries(fams)) {
        const g = h("optgroup", null, sel); g.label = f === "My library" ? "My libraries" : f;
        for (const q of qs) { const o = h("option", null, g, q.name); o.value = q.id; if (q.id === cur) o.selected = true; }
      }
    }
    select(trackId, clipId) {
      this.sel = { track: trackId, clip: clipId, notes: new Set() };
      for (const r of this.rowsEl.children) r.classList.toggle("is-sel", r.dataset.track === trackId);
      const c = this.clip();
      if (c) this.patIn.value = c.pattern.bars;
      this.drawArrangement(); this.drawRoll();
    }

    // ---- the arrangement (a canvas per track, a ruler)
    barsShown() { return Math.max(8, S.Project.length(this.project) + 4); }
    _barAt(e, cv) { const r = cv.getBoundingClientRect(); return clamp((e.clientX - r.left) / r.width, 0, 1) * this.barsShown(); }
    drawArrangement() {
      const pr = this.project, bars = this.barsShown(), B = pr.beats || 4;
      const pos = this.seq.playing ? this.seq.position() / B : (this.seq.startBeat || 0) / B;
      const fit = (cv) => {
        const dpr = Math.min(2, root.devicePixelRatio || 1), r = cv.getBoundingClientRect();
        const w = Math.max(10, Math.round(r.width * dpr)), hh = Math.max(10, Math.round(r.height * dpr));
        if (cv.width !== w || cv.height !== hh) { cv.width = w; cv.height = hh; }
        return [cv.getContext("2d"), w, hh, dpr];
      };
      if (this.ruler.offsetParent) {
        const [ctx, w, hh, dpr] = fit(this.ruler);
        ctx.clearRect(0, 0, w, hh);
        ctx.font = `${10 * dpr}px Inter, sans-serif`;
        const lp = this._loopBars();
        if (lp) { ctx.fillStyle = "rgba(245,165,36,.18)"; ctx.fillRect(lp[0] / bars * w, 0, (lp[1] - lp[0]) / bars * w, hh); }
        for (let b = 0; b <= bars; b++) {
          const x = b / bars * w;
          ctx.fillStyle = "rgba(232,234,241,.4)"; ctx.fillRect(x, hh - 6 * dpr, dpr, 6 * dpr);
          if (b < bars && (bars < 40 || b % 2 === 0)) ctx.fillText(String(b + 1), x + 3 * dpr, hh - 8 * dpr);
        }
        ctx.fillStyle = "#f5a524"; ctx.fillRect(pos / bars * w - dpr, 0, 2 * dpr, hh);
      }
      for (const t of pr.tracks) {
        const cv = this.trackCanvases && this.trackCanvases.get(t.id);
        if (!cv || !cv.offsetParent) continue;
        const [ctx, w, hh, dpr] = fit(cv);
        ctx.clearRect(0, 0, w, hh);
        ctx.fillStyle = t.id === this.sel.track ? "rgba(255,255,255,.05)" : "rgba(255,255,255,.025)"; ctx.fillRect(0, 0, w, hh);
        for (let b = 0; b <= bars; b++) { ctx.fillStyle = b % 4 === 0 ? "rgba(255,255,255,.09)" : "rgba(255,255,255,.04)"; ctx.fillRect(b / bars * w, 0, dpr, hh); }
        const p = this.app._presetById(t.preset), col = p ? S.familyColor(p.family) : "#a3a8b8";
        for (const c of t.clips) {
          const x0 = c.start / bars * w, x1 = (c.start + c.length) / bars * w, on = c.id === this.sel.clip;
          ctx.globalAlpha = t.mute ? 0.35 : 1;
          ctx.fillStyle = col; ctx.globalAlpha *= on ? 0.5 : 0.3;
          roundRect(ctx, x0 + dpr, 3 * dpr, x1 - x0 - 2 * dpr, hh - 6 * dpr, 6 * dpr); ctx.fill();
          ctx.globalAlpha = t.mute ? 0.35 : 1;
          ctx.strokeStyle = on ? "#ffc46b" : col; ctx.lineWidth = on ? 2 * dpr : dpr;
          roundRect(ctx, x0 + dpr, 3 * dpr, x1 - x0 - 2 * dpr, hh - 6 * dpr, 6 * dpr); ctx.stroke();
          // the pattern's repeats and its notes, small
          const P = (c.pattern.bars || 1), ns = c.pattern.notes;
          let lo = 127, hi = 0; for (const n of ns) { lo = Math.min(lo, n[2]); hi = Math.max(hi, n[2]); }
          const span = Math.max(1, hi - lo + 1), top = 14 * dpr, ih = hh - top - 6 * dpr;
          ctx.fillStyle = "rgba(255,255,255,.85)";
          for (let k = 0; k * P < c.length; k++) {
            const bx = (c.start + k * P) / bars * w;
            if (k) { ctx.fillStyle = "rgba(255,255,255,.25)"; ctx.fillRect(bx, 4 * dpr, dpr, hh - 8 * dpr); ctx.fillStyle = "rgba(255,255,255,.85)"; }
            for (const n of ns) {
              const nb = n[0] / B / P;
              if (k * P + n[0] / B >= c.length) continue;
              const nx = bx + nb * P / bars * w, nw = Math.max(dpr, n[1] / B / bars * w);
              const ny = top + (1 - (n[2] - lo + 0.5) / span) * ih;
              ctx.fillRect(nx, ny - dpr, Math.min(nw, x1 - nx), Math.max(dpr * 1.5, ih / span * 0.7));
            }
          }
          ctx.fillStyle = "#fff"; ctx.font = `600 ${10 * dpr}px Inter, sans-serif`;
          ctx.save(); ctx.beginPath(); ctx.rect(x0, 0, x1 - x0 - 4 * dpr, hh); ctx.clip();
          ctx.fillText(c.name || "Clip", x0 + 6 * dpr, 12 * dpr); ctx.restore();
        }
        ctx.globalAlpha = 1;
        ctx.fillStyle = "#fff"; ctx.fillRect(pos / bars * w - dpr / 2, 0, 1.5 * dpr, hh);
      }
    }
    _arrEvents() {
      let drag = null;
      this.rowsEl.addEventListener("pointerdown", (e) => {
        const cv = e.target.closest && e.target.closest(".rsc-lane");
        if (!cv) return;
        const t = this.track(cv.dataset.track);
        const bar = this._barAt(e, cv);
        const hit = t.clips.find((c) => bar >= c.start && bar < c.start + c.length);
        this.app.engine.ensure();
        if (!hit) { this.select(t.id, null); if (e.detail === 2) this.newClipAt(t, Math.floor(bar)); return; }
        this.select(t.id, hit.id);
        cv.setPointerCapture(e.pointerId);
        const edge = (hit.start + hit.length - bar) * cv.getBoundingClientRect().width / this.barsShown() < 10;
        drag = { t, c: hit, bar0: bar, start0: hit.start, len0: hit.length, edge, moved: false };
        this.remember();
      });
      this.rowsEl.addEventListener("pointermove", (e) => {
        const cv = e.target.closest && e.target.closest(".rsc-lane");
        if (!drag) {
          if (cv) { const t = this.track(cv.dataset.track), bar = this._barAt(e, cv); const c = t && t.clips.find((x) => bar >= x.start && bar < x.start + x.length);
            cv.style.cursor = c && (c.start + c.length - bar) * cv.getBoundingClientRect().width / this.barsShown() < 10 ? "ew-resize" : c ? "grab" : "default"; }
          return;
        }
        const cvs = this.trackCanvases.get(drag.t.id), bar = this._barAt(e, cvs), d = Math.round(bar - drag.bar0);
        if (drag.edge) drag.c.length = Math.max(1, drag.len0 + d);
        else drag.c.start = Math.max(0, drag.start0 + d);
        drag.moved = drag.moved || d !== 0;
        this.drawArrangement();
      });
      const up = () => { if (drag) { if (!drag.moved) this.undo.pop(); else this.changed(false); drag = null; this.drawArrangement(); } };
      this.rowsEl.addEventListener("pointerup", up); this.rowsEl.addEventListener("pointercancel", up);
    }
    newClipAt(t, bar) {
      this.remember();
      const c = { id: newId("clip"), start: bar, length: 1, transpose: 0, riff: null, name: "Clip", swing: 0, pattern: { bars: 1, notes: [] } };
      t.clips.push(c);
      this.sel = { track: t.id, clip: c.id, notes: new Set() };
      this.changed();
    }
    _loopBars() {
      const pr = this.project;
      if (!pr.loop) return null;
      return pr.loop;
    }
    toggleLoop() {
      const pr = this.project, c = this.clip();
      if (pr.loop) pr.loop = null;
      else pr.loop = c ? [c.start, c.start + c.length] : [0, Math.max(1, S.Project.length(pr))];
      this.changed(false);
      this.loopBtn.classList.toggle("is-on", !!pr.loop);
      this.drawArrangement();
    }

    // ---- the piano roll (or drum grid) of the selected clip
    rollRows() {
      const t = this.track(), c = this.clip(), p = t && this.app._presetById(t.preset);
      if (!c) return null;
      if (isKit(p)) {
        const keys = Object.keys(p.sampler.kit).map(Number).sort((a, b) => a - b);
        const seen = new Map();
        for (const k of keys) if (!seen.has(p.sampler.kit[k].name)) seen.set(p.sampler.kit[k].name, k);
        const rows = [...seen.entries()].map(([name, k]) => ({ midi: k, label: name }));
        for (const n of c.pattern.notes) if (!rows.some((r) => r.midi === n[2])) rows.push({ midi: n[2], label: (p.sampler.kit[n[2]] || {}).name || S.noteName(n[2]) });
        return { drums: true, rows: rows.sort((a, b) => b.midi - a.midi) };
      }
      let lo = 127, hi = 0;
      for (const n of c.pattern.notes) { lo = Math.min(lo, n[2]); hi = Math.max(hi, n[2]); }
      if (lo > hi) { lo = 55; hi = 72; }
      lo = Math.max(0, Math.min(lo - 3, hi - 20)); hi = Math.min(127, Math.max(hi + 3, lo + 20));
      const rows = [];
      for (let m = hi; m >= lo; m--) rows.push({ midi: m, label: S.noteName(m), black: [1, 3, 6, 8, 10].includes(m % 12) });
      return { drums: false, rows };
    }
    _rollGeom() {
      const cv = this.roll, c = this.clip(), rr = this.rollRows();
      if (!c || !rr) return null;
      const dpr = Math.min(2, root.devicePixelRatio || 1), r = cv.getBoundingClientRect();
      const w = Math.max(10, Math.round(r.width * dpr)), hh = Math.max(10, Math.round(r.height * dpr));
      const labelW = 64 * dpr, beats = c.pattern.bars * (this.project.beats || 4);
      const rowH = Math.max(6 * dpr, Math.min(22 * dpr, hh / rr.rows.length));
      return { dpr, w, hh, labelW, beats, rowH, rows: rr.rows, drums: rr.drums, c, r,
               xOf: (b) => labelW + (b / beats) * (w - labelW), bOf: (x) => ((x - labelW) / (w - labelW)) * beats,
               yOf: (i) => i * rowH, iOf: (y) => Math.floor(y / rowH) };
    }
    drawRoll() {
      const cv = this.roll, c = this.clip();
      this.rollEmpty.style.display = c ? "none" : "";
      if (c && String(this.patIn.value) !== String(c.pattern.bars)) {
        if (![...this.patIn.options].some((o) => o.value === String(c.pattern.bars))) { const o = h("option", null, this.patIn, `${c.pattern.bars} bars`); o.value = c.pattern.bars; }
        this.patIn.value = c.pattern.bars;
      }
      this.clipName.textContent = c ? `${c.name || "Clip"} \u00b7 ${(this.track() || {}).name || ""}` : "";
      if (!cv.offsetParent) return;
      const g = this._rollGeom();
      const dpr = Math.min(2, root.devicePixelRatio || 1), r = cv.getBoundingClientRect();
      const W = Math.max(10, Math.round(r.width * dpr)), H = Math.max(10, Math.round(r.height * dpr));
      if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
      const ctx = cv.getContext("2d");
      ctx.clearRect(0, 0, W, H);
      if (!g) return;
      const { w, labelW, beats, rowH, rows } = g, B = this.project.beats || 4, step = GRID[this.grid];
      ctx.font = `${Math.min(11, rowH / dpr * 0.7) * dpr}px Inter, sans-serif`;
      rows.forEach((row, i) => {
        const y = g.yOf(i);
        ctx.fillStyle = row.black ? "rgba(0,0,0,.28)" : i % 2 ? "rgba(255,255,255,.02)" : "rgba(255,255,255,.035)";
        ctx.fillRect(labelW, y, w - labelW, rowH);
        ctx.fillStyle = row.black ? "#1a1f2e" : "#262c3c"; ctx.fillRect(0, y, labelW - 2 * dpr, rowH - dpr);
        ctx.fillStyle = row.midi % 12 === 0 || g.drums ? "rgba(232,234,241,.8)" : "rgba(232,234,241,.4)";
        if (rowH > 8 * dpr) ctx.fillText(row.label, 6 * dpr, y + rowH * 0.72);
      });
      for (let b = 0; b <= beats + 1e-9; b += step) {
        const x = g.xOf(b), isBar = Math.abs(b / B - Math.round(b / B)) < 1e-6, isBeat = Math.abs(b - Math.round(b)) < 1e-6;
        ctx.fillStyle = isBar ? "rgba(255,255,255,.22)" : isBeat ? "rgba(255,255,255,.1)" : "rgba(255,255,255,.04)";
        ctx.fillRect(x, 0, dpr, rows.length * rowH);
      }
      const t = this.track(), p = t && this.app._presetById(t.preset), col = p ? S.familyColor(p.family) : "#f5a524";
      c.pattern.notes.forEach((n, k) => {
        const i = rows.findIndex((r) => r.midi === n[2]);
        if (i < 0) return;
        const x0 = g.xOf(n[0]), x1 = g.xOf(n[0] + (g.drums ? Math.min(n[1], 0.25) : n[1])), y = g.yOf(i);
        ctx.globalAlpha = 0.45 + 0.55 * (n[3] == null ? 0.8 : n[3]);
        ctx.fillStyle = this.sel.notes.has(k) ? "#ffc46b" : col;
        roundRect(ctx, x0 + dpr, y + dpr, Math.max(3 * dpr, x1 - x0 - 2 * dpr), rowH - 2 * dpr, 3 * dpr); ctx.fill();
        ctx.globalAlpha = 1;
      });
      // the playhead, when the clip is playing
      if (this.seq.playing) {
        const pos = this.seq.position(), c0 = c.start * B, P = c.pattern.bars * B;
        if (pos >= c0 && pos < (c.start + c.length) * B) {
          const x = g.xOf((pos - c0) % P);
          ctx.fillStyle = "#fff"; ctx.fillRect(x - dpr / 2, 0, 1.5 * dpr, rows.length * rowH);
        }
      }
    }
    _rollEvents() {
      const cv = this.roll;
      let drag = null;
      const at = (e) => {
        const g = this._rollGeom();
        if (!g) return null;
        const x = (e.clientX - g.r.left) * g.dpr, y = (e.clientY - g.r.top) * g.dpr;
        return { g, x, y, beat: g.bOf(x), row: g.rows[g.iOf(y)] };
      };
      const hitNote = (p) => {
        const ns = p.g.c.pattern.notes;
        for (let k = ns.length - 1; k >= 0; k--) {
          const n = ns[k], len = p.g.drums ? Math.min(n[1], 0.25) : n[1];
          if (p.row && n[2] === p.row.midi && p.beat >= n[0] && p.beat < n[0] + Math.max(len, 0.12)) return k;
        }
        return -1;
      };
      cv.addEventListener("pointerdown", (e) => {
        const p = at(e);
        if (!p || !p.row || p.x < p.g.labelW) { if (p && p.row && p.x < p.g.labelW) this.audition(p.row.midi); return; }
        cv.focus();
        this.app.engine.ensure();
        const step = GRID[this.grid], c = p.g.c;
        let k = hitNote(p);
        this.remember();
        if (k < 0) {                                           // a new note on the grid
          const b = Math.floor(p.beat / step + 1e-6) * step;
          if (b >= p.g.beats) { this.undo.pop(); return; }
          c.pattern.notes.push([+b.toFixed(4), p.g.drums ? 0.25 : step, p.row.midi, +this.velIn.value]);
          k = c.pattern.notes.length - 1;
          this.sel.notes = new Set([k]);
          this.audition(p.row.midi, +this.velIn.value);
          drag = { k, mode: "len", beat0: b, moved: true };
        } else {
          if (e.altKey || e.button === 2) { c.pattern.notes.splice(k, 1); this.sel.notes = new Set(); this.changed(false); this.drawRoll(); this.drawArrangement(); return; }
          const n = c.pattern.notes[k];
          if (!e.shiftKey && !this.sel.notes.has(k)) this.sel.notes = new Set();
          this.sel.notes.add(k);
          this.velIn.value = n[3] == null ? 0.8 : n[3];
          const edge = !p.g.drums && p.g.xOf(n[0] + n[1]) - p.x < 8 * p.g.dpr;
          drag = { k, mode: edge ? "len" : "move", beat0: p.beat, n0: n.slice(), moved: false };
          this.audition(n[2], n[3]);
        }
        cv.setPointerCapture(e.pointerId);
        this.drawRoll();
      });
      cv.addEventListener("pointermove", (e) => {
        const p = at(e);
        if (!p) return;
        if (!drag) { const k = p.row ? hitNote(p) : -1, n = k >= 0 ? p.g.c.pattern.notes[k] : null;
          cv.style.cursor = n && !p.g.drums && p.g.xOf(n[0] + n[1]) - p.x < 8 * p.g.dpr ? "ew-resize" : n ? "move" : p.x < p.g.labelW ? "pointer" : "crosshair"; return; }
        const step = GRID[this.grid], c = p.g.c, n = c.pattern.notes[drag.k];
        if (!n) return;
        if (drag.mode === "len") {
          const end = Math.max(n[0] + step, Math.ceil(p.beat / step - 1e-6) * step);
          n[1] = +Math.min(end - n[0], p.g.beats - n[0]).toFixed(4);
        } else {
          const db = Math.round((p.beat - drag.beat0) / step) * step;
          n[0] = +clamp(drag.n0[0] + db, 0, p.g.beats - step).toFixed(4);
          if (p.row && p.row.midi !== n[2]) { n[2] = p.row.midi; this.audition(n[2], n[3]); }
          drag.moved = drag.moved || db !== 0 || n[2] !== drag.n0[2];
        }
        this.drawRoll();
      });
      const up = () => { if (drag) { if (!drag.moved && drag.mode !== "len") this.undo.pop(); this.changed(false); drag = null; this.drawRoll(); this.drawArrangement(); } };
      cv.addEventListener("pointerup", up); cv.addEventListener("pointercancel", up);
      cv.addEventListener("contextmenu", (e) => e.preventDefault());
      cv.addEventListener("dblclick", (e) => {
        const p = at(e);
        if (!p || !p.row) return;
        const k = hitNote(p);
        if (k >= 0) { this.remember(); p.g.c.pattern.notes.splice(k, 1); this.sel.notes = new Set(); this.changed(false); this.drawRoll(); this.drawArrangement(); }
      });
    }
    /** A note on the selected track's instrument (clicking the roll, its keys). */
    async audition(m, vel) {
      const t = this.track();
      if (!t) return;
      const ins = await this.seq.load(t);
      if (!ins) return;
      ins.noteOn(m, vel || 0.8);
      ins.noteOff(m, this.app.engine.ctx.currentTime + 0.3);
    }
    transposeSel(d) {
      const c = this.clip();
      if (!c) return;
      const t = this.track(), kit = isKit(this.app._presetById(t.preset));
      if (kit) return;
      this.remember();
      const idx = this.sel.notes.size ? [...this.sel.notes] : c.pattern.notes.map((_, i) => i);
      for (const i of idx) c.pattern.notes[i][2] = clamp(c.pattern.notes[i][2] + d, 0, 127);
      this.changed(false); this.drawRoll(); this.drawArrangement();
    }
    quantizeClip() {
      const c = this.clip();
      if (!c) return;
      this.remember();
      const step = GRID[this.grid];
      for (const n of c.pattern.notes) { n[0] = +(Math.round(n[0] / step) * step).toFixed(4); n[1] = +Math.max(step, Math.round(n[1] / step) * step).toFixed(4); }
      c.pattern.notes = c.pattern.notes.filter((n) => n[0] < c.pattern.bars * this.project.beats);
      this.changed(false); this.drawRoll(); this.drawArrangement();
      this.app.toast(`Notes on the ${this.grid} grid.`, "info", 1500);
    }
    deleteSel() {
      const t = this.track(), c = this.clip();
      if (!c) return;
      this.remember();
      if (this.sel.notes.size) {
        c.pattern.notes = c.pattern.notes.filter((_, i) => !this.sel.notes.has(i));
        this.sel.notes = new Set();
      } else {
        t.clips = t.clips.filter((x) => x !== c);
        this.sel.clip = null;
      }
      this.changed();
    }
    saveRiff() {
      const c = this.clip(), t = this.track();
      if (!c || !c.pattern.notes.length) { this.app.toast("The clip has no notes to keep.", "info"); return; }
      const name = root.prompt("Name of the riff:", c.name && c.name !== "Clip" ? c.name + " (mine)" : "My riff");
      if (!name) return;
      const p = this.app._presetById(t.preset);
      const kit = isKit(p);
      const r = { format: S.RIFF_FORMAT, id: "my-" + S.slug(name) + "-" + Date.now().toString(36), name: name.trim().slice(0, 80),
                  category: kit ? "Drums" : (S.riffCategoriesFor(p)[0] || "Keys"), style: "mine", tags: ["mine"], bpm: this.project.bpm,
                  bars: c.pattern.bars, beats: this.project.beats, swing: c.swing || 0, key: null, preset: t.preset, notes: S.copy(c.pattern.notes),
                  source: null, description: `Made in RockShiny Studio (${this.project.name}).` };
      if (!kit) r.notes.forEach((n) => { n[2] += c.transpose || 0; });
      S.riffStore.save(r);
      this.cat = "My riffs";
      this.renderRiffs();
      this.app.toast(`\u201c${r.name}\u201d is in your riffs.`, "ok");
    }

    // ---- transport, recording, MIDI
    toggle() {
      if (this.seq.playing) { this.seq.stop(); return; }
      this.stopPreview();
      if (this.app.player.playing) this.app.player.pause();
      this.seq.play(this.seq.startBeat || 0);
    }
    _onSeq(ev) {
      this.playBtn.innerHTML = `<svg viewBox="0 0 24 24">${this.seq.playing ? S.ICONS.stop : S.ICONS.play}</svg>`;
      this.playBtn.classList.toggle("is-on", this.seq.playing);
      if (ev === "stop" && this.recording) this.toggleRecord(false);
      this._dirtyDraw = true;
    }
    _posText() {
      const B = this.project.beats || 4, b = this.seq.playing ? this.seq.position() : this.seq.startBeat || 0;
      this.posEl.textContent = `${Math.floor(b / B) + 1}.${Math.floor(b % B) + 1}`;
    }
    toggleRecord(on) {
      this.recording = on == null ? !this.recording : on;
      this.recBtn.classList.toggle("is-on", this.recording);
      this.seq.keepGoing = this.recording;
      if (this.recording) {
        if (!this.track()) { this.addEmptyTrack(); }
        this.app.engine.ensure();
        if (!this.seq.playing) this.seq.play(this.seq.startBeat || 0);
        this.app.toast(`Recording into \u201c${this.track().name}\u201d: play your MIDI keyboard, or A W S E D\u2026 on the computer's.`, "info", 3500);
      }
    }
    async enableMidi() {
      const ok = await S.midi.enable();
      const names = S.midi.inputs().filter((i) => i.id !== "virtual").map((i) => i.name);
      this.midiBtn.classList.toggle("is-on", ok);
      this.app.toast(ok ? (names.length ? `MIDI: ${names.join(", ")}.` : "MIDI on: no device connected yet (plug one in).") : S.midi.error, ok ? "ok" : "error", 5000);
    }
    /** A note played live (MIDI or the computer's keyboard) on the selected track; recorded if armed. */
    async liveNote(m, vel, on) {
      const t = this.track();
      if (!t) return false;
      const ins = await this.seq.load(t);
      if (!ins) return false;
      if (on) { ins.noteOn(m, vel); this.held.set(m, { beat: this.seq.position(), vel }); }
      else {
        const kit = isKit(this.app._presetById(t.preset));
        if (!kit) ins.noteOff(m);
        const st = this.held.get(m);
        this.held.delete(m);
        if (st && this.recording && this.seq.playing) this.recordNote(t, m, st.vel, st.beat, this.seq.position());
      }
      return true;
    }
    recordNote(t, m, vel, b0, b1) {
      const B = this.project.beats || 4, step = GRID[this.grid];
      if (b1 < b0) b1 = b0 + step;                            // (the loop wrapped while the key was down)
      let c = t.clips.find((x) => b0 >= x.start * B && b0 < (x.start + x.length) * B);
      if (!c) {
        const bar = Math.floor(b0 / B);
        c = { id: newId("clip"), start: bar, length: this.project.loop ? Math.max(1, this.project.loop[1] - bar) : 4, transpose: 0, riff: null,
              name: "Recorded", swing: 0, pattern: { bars: this.project.loop ? Math.min(8, Math.max(1, this.project.loop[1] - this.project.loop[0])) : 4, notes: [] } };
        t.clips.push(c);
      }
      const P = c.pattern.bars * B;
      let rb = (b0 - c.start * B) % P, len = Math.max(0.05, b1 - b0);
      if (this.quantize) { rb = Math.round(rb / step) * step % P; len = Math.max(step, Math.round(len / step) * step); }
      const kit = isKit(this.app._presetById(t.preset));
      c.pattern.notes.push([+rb.toFixed(4), +(kit ? 0.25 : len).toFixed(4), kit ? m : m - (c.transpose || 0) - (this.project.transpose || 0), +vel.toFixed(2)]);
      this.sel.track = t.id; this.sel.clip = c.id;
      this.save();
      this._dirtyDraw = true;
    }
    // ---- files
    exportProject() {
      S.download(S.slug(this.project.name) + ".rsproject.json", JSON.stringify(this.project, (k, v) => (k.startsWith("_") ? undefined : v), 1));
      this.app.toast("Project downloaded.", "ok");
    }
    openMidi() {
      const inp = h("input", null, this.root); inp.type = "file"; inp.accept = ".mid,.midi,audio/midi"; inp.hidden = true;
      inp.addEventListener("change", async () => { const f = inp.files[0]; inp.remove(); if (f) await this.importMidiFile(f); });
      inp.click();
    }
    async importMidiFile(f) {
      try {
        const parsed = S.readMidiFile(new Uint8Array(await f.arrayBuffer()));
        if (!parsed.tracks.length) throw new Error("No notes found in MIDI file.");
        const title = f.name.replace(/\.(mid|midi)$/i, "").replace(/[-_]+/g, " ").trim() || "Imported MIDI";
        this.remember();
        this.setProject(S.projectFromMidi(parsed, title, this.app.allPresets()));
        this.app.toast(`\u201c${title}\u201d: ${this.project.tracks.length} MIDI track(s) loaded (${this.project.bpm} BPM).`, "ok", 5000);
      } catch (e) { this.app.toast(`${f.name}: ${e.message}`, "error", 7000); }
    }
    openProject() {
      const inp = h("input", null, this.root); inp.type = "file"; inp.accept = ".json,application/json"; inp.hidden = true;
      inp.addEventListener("change", async () => { const f = inp.files[0]; inp.remove(); if (f) await this.importProjectFile(f); });
      inp.click();
    }
    async importProjectFile(f) {
      try {
        const j = JSON.parse(await f.text());
        if (j.format === S.RIFF_FORMAT) { S.riffStore.save(Object.assign(j, { id: j.id || "my-" + S.slug(j.name) })); this.cat = "My riffs"; this.renderRiffs(); this.app.toast(`Riff \u201c${j.name}\u201d added.`, "ok"); return; }
        this.remember();
        this.setProject(j);
        this.app.toast(`\u201c${this.project.name}\u201d: ${this.project.tracks.length} track(s).`, "ok");
      } catch (e) { this.app.toast(`${f.name}: ${e.message}`, "error", 7000); }
    }
    newProject() {
      if (this.project.tracks.length && !root.confirm("Start a new song? (The current one is replaced; export it first to keep it.)")) return;
      this.remember();
      this.setProject(S.Project.create());
    }
    async exportWav() {
      if (!S.Project.length(this.project)) { this.app.toast("Nothing to export yet.", "info"); return; }
      this.app.toast("Rendering\u2026", "info", 20000);
      try {
        const buf = await S.renderProject(this.project, (id) => this.app._presetById(id));
        const bytes = S.wavBytes(buf);
        const a = document.createElement("a");
        a.href = URL.createObjectURL(new Blob([bytes], { type: "audio/wav" }));
        a.download = S.slug(this.project.name) + ".wav";
        document.body.appendChild(a); a.click();
        setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
        this.app.toast(`${this.project.name}.wav: ${buf.duration.toFixed(1)} s.`, "ok");
      } catch (e) { this.app.toast(`Could not render: ${e.message}`, "error", 7000); }
    }
    exportMidi() {
      if (!S.Project.length(this.project)) { this.app.toast("Nothing to export yet.", "info"); return; }
      const bytes = S.midiFile(this.project, (id) => this.app._presetById(id));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([bytes], { type: "audio/midi" }));
      a.download = S.slug(this.project.name) + ".mid";
      document.body.appendChild(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
      this.app.toast("MIDI file downloaded.", "ok");
    }
    /** Keys on the computer's keyboard while this page is shown (the app passes them on). */
    key(e) {
      if (e.code === "Space") { e.preventDefault(); this.toggle(); return true; }
      if ((e.code === "Delete" || e.code === "Backspace") && document.activeElement === this.roll) { e.preventDefault(); this.deleteSel(); return true; }
      if (e.code === "KeyR" && e.shiftKey) { this.toggleRecord(); return true; }
      if ((e.ctrlKey || e.metaKey) && e.code === "KeyZ") { e.preventDefault(); this.doUndo(); return true; }
      return false;
    }
  }
  S.CreatePage = CreatePage;

  function roundRect(ctx, x, y, w, hh, r) {
    r = Math.min(r, w / 2, hh / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + hh, r); ctx.arcTo(x + w, y + hh, x, y + hh, r);
    ctx.arcTo(x, y + hh, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
})(window);
