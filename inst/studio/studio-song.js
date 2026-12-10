/* ---------------------------------------------------------------------------
 * studio-song.js -- RockShiny Studio: a song and its components.
 *
 *   const player = new RSStudio.SongPlayer(engine);  // the original + its lanes, in step
 *   player.load(song, analysis)                  // song {id, title, script | file | url, ...}; analysis (decompose.py) or null
 *   player.play() / pause() / seek(t) / toggle()
 *   player.setLane(id, {mute, solo, volume})     // the mixer: the original is lane "original"
 *   await player.prepare()                       // the stems decoded: the mixer plays them, sample-accurate
 *   await player.renderMix(t0, seconds)          // what the mixer plays now, rendered offline (tests)
 *   RSStudio.drawWave(canvas, peaks, opts)       // the waveform, a selection, the playhead
 *   RSStudio.drawLane(canvas, lane, opts)        // a lane's notes (a piano roll), hits, or its waveform
 *
 * Two ways to play. At first the song streams from an <audio> element (it starts at once, from
 * disk too). Once its stems are decoded (prepare(): the Components page asks for them) every
 * sound is an AudioBuffer started at the same instant of the audio clock: the original, and
 * each lane's stem -- sample-accurate, so the lanes together are the song. The last lane,
 * "other", is not a file: it is the rest of the song, played as the original less every other
 * lane (the original through a gain, each stem also through one shared gain of -1), so all
 * the lanes add up to the original exactly, whatever the stems' MP3s lost.
 * A lane can also be played by its preset: its notes scheduled on the sampler, on the same clock.
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const OAC = root.OfflineAudioContext || root.webkitOfflineAudioContext;

  function decode(ctx, bytes) {
    return new Promise((resolve, reject) => {
      const pr = ctx.decodeAudioData(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength), resolve, reject);
      if (pr && pr.then) pr.then(resolve, reject);
    });
  }

  // ---- Real-time stereo Hann-windowed overlap-add pitch shifter (for Key Lock & Pitch control) ----
  const PITCH_WORKLET_CODE = `
    class RSPitchShifterProcessor extends AudioWorkletProcessor {
      static get parameterDescriptors() {
        return [{ name: "pitchRatio", defaultValue: 1.0, minValue: 0.4, maxValue: 2.5, automationRate: "k-rate" }];
      }
      constructor() {
        super();
        this.N = 8192;
        this.MASK = 8191;
        this.WIN = 2048;
        this.bufL = new Float32Array(this.N);
        this.bufR = new Float32Array(this.N);
        this.w = 0;
        this.ph = 0;
        this.curRatio = 1.0;
      }
      process(inputs, outputs, params) {
        const inp = inputs[0], out = outputs[0];
        if (!inp || !inp.length || !out || !out.length) return true;
        const inL = inp[0], inR = inp[1] || inp[0];
        const outL = out[0], outR = out[1];
        const target = params.pitchRatio[0];
        const N = this.N, MASK = this.MASK, WIN = this.WIN;
        const bufL = this.bufL, bufR = this.bufR;
        let w = this.w, ph = this.ph, r = this.curRatio;
        const bypass = Math.abs(target - 1.0) < 0.002 && Math.abs(r - 1.0) < 0.002;
        const len = inL.length;
        for (let i = 0; i < len; i++) {
          const xL = inL[i], xR = inR[i];
          bufL[w] = xL;
          bufR[w] = xR;
          if (bypass) {
            outL[i] = xL;
            if (outR) outR[i] = xR;
          } else {
            r += (target - r) * 0.0025;
            ph += (1.0 - r) / WIN;
            ph -= Math.floor(ph);
            const p0 = ph;
            const p1 = ph >= 0.5 ? ph - 0.5 : ph + 0.5;
            const d0 = p0 * WIN + 2.0;
            const d1 = p1 * WIN + 2.0;
            const idx0 = (w - d0 + N) % N;
            const i0 = idx0 | 0, f0 = idx0 - i0, i0n = (i0 + 1) & MASK;
            const idx1 = (w - d1 + N) % N;
            const i1 = idx1 | 0, f1 = idx1 - i1, i1n = (i1 + 1) & MASK;
            const w0 = 0.5 * (1.0 - Math.cos(6.283185307179586 * p0));
            const w1 = 1.0 - w0;
            const s0L = bufL[i0] + (bufL[i0n] - bufL[i0]) * f0;
            const s1L = bufL[i1] + (bufL[i1n] - bufL[i1]) * f1;
            outL[i] = s0L * w0 + s1L * w1;
            if (outR) {
              const s0R = bufR[i0] + (bufR[i0n] - bufR[i0]) * f0;
              const s1R = bufR[i1] + (bufR[i1n] - bufR[i1]) * f1;
              outR[i] = s0R * w0 + s1R * w1;
            }
          }
          w = (w + 1) & MASK;
        }
        this.w = w; this.ph = ph; this.curRatio = bypass ? 1.0 : r;
        return true;
      }
    }
    registerProcessor("rs-pitch-shifter", RSPitchShifterProcessor);
  `;

  function ensurePitchWorklet(ctx) {
    if (!ctx || !ctx.audioWorklet || typeof AudioWorkletNode === "undefined" || typeof Blob === "undefined") {
      return Promise.resolve(false);
    }
    if (ctx._rsPitchWorkletReady === true) return Promise.resolve(true);
    if (ctx._rsPitchWorkletPromise) return ctx._rsPitchWorkletPromise;
    try {
      const url = URL.createObjectURL(new Blob([PITCH_WORKLET_CODE], { type: "application/javascript" }));
      ctx._rsPitchWorkletPromise = ctx.audioWorklet.addModule(url).then(
        () => { ctx._rsPitchWorkletReady = true; URL.revokeObjectURL(url); return true; },
        () => { ctx._rsPitchWorkletReady = false; URL.revokeObjectURL(url); return false; }
      );
      return ctx._rsPitchWorkletPromise;
    } catch (e) {
      ctx._rsPitchWorkletReady = false;
      return Promise.resolve(false);
    }
  }

  function createPitchShifter(ctx, initialRatio) {
    const ratio = S.clamp(initialRatio || 1.0, 0.4, 2.5);
    if (ctx._rsPitchWorkletReady === true && typeof AudioWorkletNode !== "undefined") {
      try {
        const node = new AudioWorkletNode(ctx, "rs-pitch-shifter", {
          numberOfInputs: 1, numberOfOutputs: 1, outputChannelCount: [2],
          parameterData: { pitchRatio: ratio },
        });
        const param = node.parameters.get("pitchRatio");
        return {
          input: node, output: node,
          setRatio(v) { param.setValueAtTime(S.clamp(v || 1.0, 0.4, 2.5), ctx.currentTime); },
          dispose() { try { node.disconnect(); } catch (e) { /* */ } },
        };
      } catch (e) { /* fall through to ScriptProcessor fallback */ }
    }
    if (typeof ctx.createScriptProcessor === "function") {
      const N = 8192, MASK = 8191, WIN = 2048;
      const bufL = new Float32Array(N), bufR = new Float32Array(N);
      let w = 0, ph = 0, curRatio = ratio, target = ratio;
      const sp = ctx.createScriptProcessor(1024, 2, 2);
      sp.onaudioprocess = (ev) => {
        const inL = ev.inputBuffer.getChannelData(0);
        const inR = ev.inputBuffer.numberOfChannels > 1 ? ev.inputBuffer.getChannelData(1) : inL;
        const outL = ev.outputBuffer.getChannelData(0);
        const outR = ev.outputBuffer.getChannelData(1);
        const bypass = Math.abs(target - 1.0) < 0.002 && Math.abs(curRatio - 1.0) < 0.002;
        for (let i = 0; i < inL.length; i++) {
          const xL = inL[i], xR = inR[i];
          bufL[w] = xL; bufR[w] = xR;
          if (bypass) {
            outL[i] = xL; outR[i] = xR;
          } else {
            curRatio += (target - curRatio) * 0.0025;
            ph += (1.0 - curRatio) / WIN;
            ph -= Math.floor(ph);
            const p0 = ph, p1 = ph >= 0.5 ? ph - 0.5 : ph + 0.5;
            const d0 = p0 * WIN + 2.0, d1 = p1 * WIN + 2.0;
            const idx0 = (w - d0 + N) % N, i0 = idx0 | 0, f0 = idx0 - i0, i0n = (i0 + 1) & MASK;
            const idx1 = (w - d1 + N) % N, i1 = idx1 | 0, f1 = idx1 - i1, i1n = (i1 + 1) & MASK;
            const w0 = 0.5 * (1.0 - Math.cos(6.283185307179586 * p0)), w1 = 1.0 - w0;
            outL[i] = (bufL[i0] + (bufL[i0n] - bufL[i0]) * f0) * w0 + (bufL[i1] + (bufL[i1n] - bufL[i1]) * f1) * w1;
            outR[i] = (bufR[i0] + (bufR[i0n] - bufR[i0]) * f0) * w0 + (bufR[i1] + (bufR[i1n] - bufR[i1]) * f1) * w1;
          }
          w = (w + 1) & MASK;
        }
        if (bypass) curRatio = 1.0;
      };
      return {
        input: sp, output: sp,
        setRatio(v) { target = S.clamp(v || 1.0, 0.4, 2.5); },
        dispose() { sp.onaudioprocess = null; try { sp.disconnect(); } catch (e) { /* */ } },
      };
    }
    return null;
  }

  class SongPlayer {
    constructor(engine) {
      this.engine = engine || null;
      this.song = null; this.analysis = null;
      this.master = new Audio(); this.master.preload = "auto";        // (streaming: the <audio> element)
      this.lanes = new Map();                     // id -> {lane, mute, solo, volume, byPreset, hasAudio, residual}
      this.mix = { original: { mute: false, solo: false, volume: 1 } };
      this.listeners = new Set();
      this.loop = null;                           // [start, end] s
      this.rate = 1.0;                            // synced playback rate (0.5..1.5)
      this.pitchSemitones = 0;                    // independent pitch shift (-12..+12 semitones)
      this.keyLock = false;                       // true = preserve pitch when changing tempo
      this.filterVal = 0.0;                       // master DJ filter (-1 LP .. 0 flat .. +1 HP)
      this.cues = [null, null, null, null];       // 4 DJ hot cues (seconds)
      this.djLoopBars = 0;                        // active beat-synced loop bars (0 = off)
      this.mode = "stream";                       // "stream" | "mix" (Web Audio buffers)
      this.buf = null;                            // {original, lanes: Map} once prepared
      this.nodes = null;                          // the playing graph (mix mode)
      this.offset = 0; this.c0 = 0; this._playing = false;
      this.token = 0;
      this.master.addEventListener("ended", () => { if (this.mode === "stream") { this._emit("ended"); } });
      this.master.addEventListener("loadedmetadata", () => this._emit("loaded"));
      this.master.addEventListener("error", () => { if (this.master.getAttribute("src")) this._emit("error", "This browser could not play " + ((this.song || {}).title || "the song") + "."); });
      this._tick = this._tick.bind(this);
      this.raf = null;
    }
    on(f) { this.listeners.add(f); return () => this.listeners.delete(f); }
    _emit(ev, arg) { for (const f of this.listeners) try { f(ev, arg); } catch (e) { console.error(e); } }
    load(song, analysis) {
      this.pause();
      this.token++;
      this.lanes.clear();
      this.song = song; this.analysis = analysis || null;
      this.mix = { original: { mute: false, solo: false, volume: this.mix.original.volume } };
      this.loop = null; this.offset = 0; this.rate = 1.0; this.pitchSemitones = 0; this.keyLock = false; this.filterVal = 0.0;
      this.cues = [null, null, null, null]; this.djLoopBars = 0;
      this.master.playbackRate = 1.0;
      if ("preservesPitch" in this.master) this.master.preservesPitch = false;
      this.mode = "stream"; this.buf = null; this.preparing = null; this._lazy = null; this._wantPlay = false;
      for (const ln of (analysis || {}).lanes || []) {
        this.lanes.set(ln.id, { lane: ln, mute: true, solo: false, volume: 1, byPreset: false, hasAudio: !!(ln.audio || ln.residual), residual: !!ln.residual });
      }
      this._source(song);
      this._apply();
      this._emit("song", song);
    }
    /** The <audio> element's source: the song's URL, or its bytes (a script of the library, a file you opened). */
    _source(song) {
      const tok = this.token;
      if (song.url) { this.master.src = song.url; return; }
      if (song.file instanceof Blob) { this.master.src = song.blobUrl = song.blobUrl || URL.createObjectURL(song.file); return; }
      if (song.script) {                                     // (read when first played: the page opens at once)
        this.master.removeAttribute("src");
        if (song.blobUrl) { this.master.src = song.blobUrl; return; }
        this._lazy = () => {
          this._lazy = null;
          this._emit("loading", song);
          S.songBytes(song).then((b) => {
            if (tok !== this.token) return;
            song.blobUrl = song.blobUrl || URL.createObjectURL(new Blob([b], { type: "audio/mpeg" }));
            song._bytes = b;
            const t = this.offset;
            this.master.src = song.blobUrl;
            if (t) this.master.currentTime = t;
            if (this._wantPlay) { this._wantPlay = false; this.play(); }
          }, (e) => this._emit("error", `Could not read ${song.title}: ${e.message}`));
        };
        return;
      }
      if (song.file) this.master.src = S.url(song.file);
    }
    get hasStems() { return [...this.lanes.values()].some((l) => l.hasAudio); }
    get ready() { return this.mode === "mix"; }
    get duration() {
      if (this.buf) return this.buf.original.duration;
      return this.master.duration || (this.analysis && this.analysis.duration) || (this.song && this.song.duration) || 0;
    }
    get time() {
      if (this.mode !== "mix") return this.master.currentTime || this.offset || 0;
      if (!this._playing) return this.offset;
      let t = this.offset + (this.engine.ctx.currentTime - this.c0) * this.rate;
      const lp = this.nodes && this.nodes.loop;
      if (lp && t >= lp[1]) t = lp[0] + ((t - lp[0]) % (lp[1] - lp[0]));
      return t;
    }
    get playing() { return this.mode === "mix" ? this._playing : !this.master.paused; }

    /** Decode the original and every stem: from then on the mixer plays them, sample-accurate. */
    prepare(progress) {
      if (this.buf) return Promise.resolve(true);
      if (this.preparing) return this.preparing;
      const song = this.song, an = this.analysis, tok = this.token;
      if (!song || !an || !this.hasStems || !this.engine) return Promise.resolve(false);
      const ctx = this.engine.ensure();
      ensurePitchWorklet(ctx);
      const say = (i, n) => { this._emit("prepare", { done: i, total: n }); if (progress) progress(i, n); };
      this.preparing = (async () => {
        const withAudio = an.lanes.filter((l) => l.audio);
        let done = 0;
        say(done, withAudio.length + 1);
        const original = await decode(ctx, song._bytes || (song._bytes = await S.songBytes(song)));
        say(++done, withAudio.length + 1);
        const lanes = new Map();
        for (const ln of withAudio) {                       // (one at a time: memory; yield a frame so UI never freezes)
          if (tok !== this.token) return false;
          await new Promise((r) => setTimeout(r, 0));
          lanes.set(ln.id, await decode(ctx, await S.stemBytes(song, an, ln)));
          say(++done, withAudio.length + 1);
        }
        if (tok !== this.token) return false;
        this.buf = { original, lanes };
        const wasPlaying = this.playing, t = this.time;
        this.master.pause();
        this.mode = "mix";
        this.offset = t;
        try {
          if (wasPlaying) this._start(t);
          this._apply();
        } catch (err) {
          this.mode = "stream";
          this.buf = null;
          throw err;
        }
        this._emit("ready");
        return true;
      })().catch((e) => { this.preparing = null; this._emit("error", `Could not load the stems of ${song.title}: ${e.message}`); return false; });
      return this.preparing;
    }

    async play() {
      if (!this.song) return;
      if (this.loop && (this.time < this.loop[0] || this.time >= this.loop[1])) this.seek(this.loop[0]);
      if (this.mode === "mix") {
        this.engine.ensure();
        this._start(this.offset);
      } else {
        if (!this.master.getAttribute("src")) { this._wantPlay = true; if (this._lazy) this._lazy(); return; }
        try { await this.master.play(); } catch (e) { this._emit("error", "Press play again (the browser blocked the sound: " + e.message + ")"); return; }
      }
      if (!this.raf) this.raf = requestAnimationFrame(this._tick);
      this._emit("play");
    }
    pause() {
      this._wantPlay = false;
      if (this.mode === "mix") { if (this._playing) this.offset = this.time; this._stop(); }
      else this.master.pause();
      if (this.raf) { cancelAnimationFrame(this.raf); this.raf = null; }
      if (this.scheduler) this.scheduler.stop();
      this._emit("pause");
    }
    toggle() { if (this.playing) this.pause(); else this.play(); }
    seek(t) {
      t = S.clamp(t, 0, this.duration || 0);
      if (this.mode === "mix") {
        this.offset = t;
        if (this._playing) this._start(t);
      } else {
        this.offset = t;
        try { this.master.currentTime = t; } catch (e) { /* not loaded yet */ }
      }
      if (this.scheduler) this.scheduler.reset(t);
      this._emit("seek", t);
    }
    _soloing() { return this.mix.original.solo || [...this.lanes.values()].some((l) => l.solo); }
    _audible(l) { return this._soloing() ? l.solo : !l.mute; }
    /** The mixer: {mute, solo, volume} of a lane or of "original". */
    setLane(id, ch) {
      const l = id === "original" ? this.mix.original : this.lanes.get(id);
      if (!l) return;
      Object.assign(l, ch);
      this._apply();
      this._emit("mix", id);
    }
    /** Solo one channel (or none: null): hear just it. */
    soloOnly(id) {
      this.mix.original.solo = id === "original";
      for (const [k, l] of this.lanes) l.solo = k === id;
      this._apply();
      this._emit("mix", id);
    }
    /** The gains of the mix: {original, minus (the shared -1 of "other"), lanes: {id: gain}}. */
    gains() {
      const o = this.mix.original, out = { original: this._audible(o) ? o.volume : 0, minus: 0, lanes: {} };
      for (const [id, l] of this.lanes) {
        const g = this._audible(l) && !l.byPreset ? l.volume : 0;
        if (l.residual) { out.original += g; out.minus = -g; } else out.lanes[id] = g;
      }
      return out;
    }
    _apply() {
      const g = this.gains();
      const vol = this.engine ? this.engine.volume : 1;
      if (this.mode === "mix") {
        const n = this.nodes;
        if (n) {
          const t = n.ctx.currentTime, set = (node, v) => node.gain.setTargetAtTime(v, t, 0.008);
          set(n.original.gain, g.original); set(n.minus, g.minus);
          for (const [id, ln] of n.lanes) set(ln.gain, g.lanes[id] || 0);
        }
      } else {
        this.master.volume = S.clamp(g.original * vol, 0, 1);
      }
      if (this.scheduler) this.scheduler.setLanes([...this.lanes.values()].filter((l) => l.byPreset && this._audible(l)));
    }
    /** Effective pitch shifter ratio on the master bus (1.0 = bypassed). */
    _effectivePitchShift(rate, pitchSt, keyLock) {
      const r = rate != null ? rate : this.rate;
      const st = pitchSt != null ? pitchSt : this.pitchSemitones;
      const kl = keyLock != null ? keyLock : this.keyLock;
      const userRatio = Math.pow(2, st / 12);
      return kl ? userRatio / r : userRatio;
    }
    /** The graph of the mix in a context (live or offline): sources started at `when`, from t (s). */
    _graph(ctx, dest, t, when, gains, loop, opts) {
      opts = opts || {};
      const g = gains || this.gains();
      const rate = opts.rate != null ? opts.rate : this.rate;
      const fval = opts.filterVal != null ? opts.filterVal : this.filterVal;
      const shiftRatio = this._effectivePitchShift(rate, opts.pitchSemitones, opts.keyLock);
      let target = dest, djFilter = null, pitchNode = null;
      if (opts.live || Math.abs(fval) >= 0.02) {
        djFilter = ctx.createBiquadFilter();
        this._setFilterNode(djFilter, fval, ctx.currentTime, true);
        djFilter.connect(dest);
        target = djFilter;
      }
      if (opts.live) {
        pitchNode = createPitchShifter(ctx, shiftRatio);
        if (pitchNode) {
          pitchNode.output.connect(target);
          target = pitchNode.input;
        }
      }
      const mk = (buf, gain) => {
        const src = ctx.createBufferSource();
        src.buffer = buf;
        src.playbackRate.value = rate;
        if (loop) { src.loop = true; src.loopStart = loop[0]; src.loopEnd = loop[1]; }
        const gn = ctx.createGain(); gn.gain.value = gain;
        src.connect(gn); gn.connect(target);
        return { src, gain: gn };
      };
      const nodes = { ctx, loop, djFilter, pitchNode, original: mk(this.buf.original, g.original), lanes: new Map() };
      nodes.minus = ctx.createGain(); nodes.minus.gain.value = g.minus; nodes.minus.connect(target);
      for (const [id, buf] of this.buf.lanes) {
        const n = mk(buf, g.lanes[id] || 0);
        n.src.connect(nodes.minus);                         // (every stem, less: "other" is the rest)
        nodes.lanes.set(id, n);
      }
      const all = [nodes.original].concat([...nodes.lanes.values()]);
      for (const n of all) n.src.start(when, Math.max(0, t));
      nodes.all = all;
      return nodes;
    }
    _setFilterNode(node, val, now, immediate) {
      if (!node) return;
      const set = (p, v) => immediate ? p.setValueAtTime(v, now) : p.setTargetAtTime(v, now, 0.015);
      if (Math.abs(val) < 0.02) {
        node.type = "peaking";
        set(node.frequency, 1000);
        set(node.Q, 0.7);
        set(node.gain, 0);
      } else if (val < 0) {
        node.type = "lowpass";
        const fc = 120 * Math.pow(160, 1 + val);             // -1 -> 120 Hz, 0 -> 19200 Hz
        set(node.frequency, fc);
        set(node.Q, 1.0 + Math.abs(val) * 2.5);
      } else {
        node.type = "highpass";
        const fc = 55 * Math.pow(150, val);                  // 0 -> 55 Hz, +1 -> 8250 Hz
        set(node.frequency, fc);
        set(node.Q, 1.0 + Math.abs(val) * 2.5);
      }
    }
    _syncPitchNode() {
      if (this.nodes && this.nodes.pitchNode) {
        this.nodes.pitchNode.setRatio(this._effectivePitchShift());
      }
      if ("preservesPitch" in this.master) this.master.preservesPitch = !!this.keyLock;
    }
    /** Synced tempo / speed across every stem (0.5..1.5, 1.0 = original). */
    setRate(r) {
      r = S.clamp(+r || 1, 0.5, 1.5);
      if (this.mode === "mix" && this._playing && this.nodes) {
        const now = this.engine.ctx.currentTime;
        this.offset = this.time;
        this.c0 = now;
        this.rate = r;
        for (const x of this.nodes.all) { x.src.playbackRate.setValueAtTime(r, now); x.src.playbackRate.value = r; }
      } else {
        this.rate = r;
      }
      this.master.playbackRate = r;
      this._syncPitchNode();
      this._emit("dj", { rate: r, keyLock: this.keyLock, pitch: this.pitchSemitones });
    }
    /** Toggle Key Lock (keep pitch constant when changing tempo). */
    setKeyLock(on) {
      this.keyLock = !!on;
      this._syncPitchNode();
      this._emit("dj", { keyLock: this.keyLock, rate: this.rate, pitch: this.pitchSemitones });
    }
    /** Independent master pitch shift in semitones (-12..+12). */
    setPitch(semitones) {
      this.pitchSemitones = S.clamp(Math.round((+semitones || 0) * 2) / 2, -12, 12);
      this._syncPitchNode();
      this._emit("dj", { pitch: this.pitchSemitones, keyLock: this.keyLock, rate: this.rate });
    }
    /** Master DJ sweep filter: -1 (low-pass) .. 0 (flat) .. +1 (high-pass). */
    setFilter(val) {
      this.filterVal = S.clamp(+val || 0, -1, 1);
      if (this.nodes && this.nodes.djFilter) {
        this._setFilterNode(this.nodes.djFilter, this.filterVal, this.nodes.ctx.currentTime, false);
      }
      this._emit("dj", { filter: this.filterVal });
    }
    /** Beat-synced loop of `bars` bars (1, 2, 4, 8; 0 = off) using detected tempo. */
    setBeatLoop(bars) {
      bars = +bars || 0;
      if (!bars || !this.duration) {
        this.djLoopBars = 0;
        this.setLoop(null);
        this._emit("dj", { loopBars: 0 });
        return null;
      }
      const tempo = (this.analysis && this.analysis.tempo) || {};
      const bpm = S.clamp(tempo.bpm || 120, 40, 240);
      const downbeat = tempo.downbeat || 0;
      const barSec = (4 * 60) / bpm;
      const now = this.time;
      const k = Math.max(0, Math.floor((now - downbeat + 0.05) / barSec));
      const a = Math.max(0, Math.min(this.duration - 0.25, downbeat + k * barSec));
      const b = Math.min(this.duration, a + bars * barSec);
      this.djLoopBars = bars;
      this.setLoop([a, b]);
      this._emit("dj", { loopBars: bars, loop: [a, b] });
      return [a, b];
    }
    /** Trigger Hot Cue i (0..3): sets cue if empty, jumps to it if set. */
    triggerCue(i) {
      if (i < 0 || i >= this.cues.length) return null;
      if (this.cues[i] == null) {
        this.cues[i] = this.time;
      } else {
        this.seek(this.cues[i]);
        if (!this.playing) this.play();
      }
      this._emit("dj", { cues: this.cues.slice() });
      return this.cues[i];
    }
    clearCue(i) {
      if (i < 0 || i >= this.cues.length) return;
      this.cues[i] = null;
      this._emit("dj", { cues: this.cues.slice() });
    }
    /** Instantaneous VU level (0..1) of a lane at the current playhead (for live DJ meters). */
    laneLevel(id) {
      if (!this.playing) return 0;
      const l = id === "original" ? this.mix.original : this.lanes.get(id);
      if (!l || !this._audible(l)) return 0;
      const vol = l.volume || 0;
      if (vol <= 0) return 0;
      const dur = this.duration || 1;
      const peaks = id === "original" ? (this.analysis && this.analysis.peaks) : (l.lane && l.lane.peaks);
      if (peaks && peaks.length) {
        const idx = S.clamp(Math.floor((this.time / dur) * peaks.length), 0, peaks.length - 1);
        const p = peaks[idx] || [0, 0];
        return S.clamp(Math.max(Math.abs(p[0]), Math.abs(p[1])) * vol * 1.15, 0, 1);
      }
      return 0;
    }
    _start(t) {
      this._stop(true);
      const ctx = this.engine.ensure();
      ensurePitchWorklet(ctx);
      this.out = this.out || (typeof this.engine.songBus === "function" ? this.engine.songBus() : (this.engine.song || this.engine.master || ctx.destination));
      const when = ctx.currentTime + 0.03;
      this.nodes = this._graph(ctx, this.out, t, when, null, this.loop && this.loop[1] > this.loop[0] ? this.loop.slice() : null, { live: true });
      this.offset = t; this.c0 = when; this._playing = true;
      const n = this.nodes;
      n.original.src.onended = () => { if (this.nodes === n && !n.loop) { this._playing = false; this.offset = 0; this._stop(); this._emit("ended"); } };
    }
    _stop(restart) {
      const n = this.nodes;
      this.nodes = null;
      if (!restart) this._playing = false;
      if (!n) return;
      const t = n.ctx.currentTime;
      for (const x of n.all) {
        try { x.gain.gain.setTargetAtTime(0, t, 0.005); x.src.stop(t + 0.03); } catch (e) { /* */ }
        x.src.onended = null;
      }
      setTimeout(() => {
        for (const x of n.all) try { x.gain.disconnect(); } catch (e) { /* */ }
        try { n.minus.disconnect(); } catch (e) { /* */ }
        if (n.pitchNode) try { n.pitchNode.dispose(); } catch (e) { /* */ }
        if (n.djFilter) try { n.djFilter.disconnect(); } catch (e) { /* */ }
      }, 80);
    }
    /** What the mixer plays (as set now), from t0 for `seconds`, rendered offline: an AudioBuffer. */
    async renderMix(t0, seconds, gains, opts) {
      if (!this.buf) throw new Error("the stems are not loaded (prepare())");
      const sr = this.buf.original.sampleRate;
      const ctx = new OAC(this.buf.original.numberOfChannels, Math.ceil(seconds * sr), sr);
      this._graph(ctx, ctx.destination, t0, 0, gains || this.gains(), null, Object.assign({ rate: 1.0, filterVal: 0.0 }, opts || {}));
      return ctx.startRendering();
    }
    _tick() {
      this.raf = requestAnimationFrame(this._tick);
      const t = this.time;
      if (this.mode !== "mix" && this.loop && t >= this.loop[1]) { this.seek(this.loop[0]); return; }
      if (this.mode === "mix" && this._playing && this.nodes && !this.nodes.loop && this.loop && t >= this.loop[1]) { this.seek(this.loop[0]); return; }
      if (this.scheduler) this.scheduler.tick(t, this.playing);
      this._emit("time", t);
    }
    /** Loop [a, b] (or null); in the mix the sources loop themselves, sample-accurate. */
    setLoop(lp) {
      this.loop = lp ? lp.slice() : null;
      if (this.mode === "mix" && this._playing) this._start(this.time);
    }
  }
  S.SongPlayer = SongPlayer;

  /** Plays lanes' notes with their presets, following the song's clock (a look-ahead scheduler). */
  class LaneScheduler {
    constructor(engine, getInstrument) {
      this.engine = engine; this.getInstrument = getInstrument;
      this.lanes = []; this.next = new Map(); this.lastT = 0;
    }
    setLanes(ls) { this.lanes = ls; }
    reset(t) { this.next.clear(); this.lastT = t; for (const l of this.lanes) { const ins = this.getInstrument(l.lane); if (ins) ins.allOff(true); } }
    stop() { for (const l of this.lanes) { const ins = this.getInstrument(l.lane); if (ins) ins.allOff(); } this.next.clear(); }
    tick(t, playing) {
      if (!playing || !this.lanes.length) return;
      if (t < this.lastT - 0.05) this.reset(t);
      this.lastT = t;
      const ctx = this.engine.ctx;
      if (!ctx) return;
      const ahead = 0.25, now = ctx.currentTime;
      for (const l of this.lanes) {
        const ins = this.getInstrument(l.lane);
        if (!ins) continue;
        const n = l.lane.notes || {}, T = n.t || [];
        let i = this.next.has(l.lane.id) ? this.next.get(l.lane.id) : lowerBound(T, t - 0.01);
        while (i < T.length && T[i] < t + ahead) {
          const when = now + Math.max(0, T[i] - t), len = Math.max(0.06, (n.d || [])[i] || 0.2);
          const m = l.lane.kind === "hits" ? n.m[i] : Math.round(n.m[i]);
          ins.noteOn(m, (n.v || [])[i] || 0.8, when);
          if (l.lane.kind !== "hits") ins.noteOff(m, when + len);
          i++;
        }
        this.next.set(l.lane.id, i);
      }
    }
  }
  function lowerBound(a, x) { let lo = 0, hi = a.length; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m] < x) lo = m + 1; else hi = m; } return lo; }
  S.LaneScheduler = LaneScheduler;

  // ---- drawing ------------------------------------------------------------------------------------
  function fit(canvas) {
    const dpr = Math.min(2, root.devicePixelRatio || 1), r = canvas.getBoundingClientRect();
    const w = Math.max(10, Math.round(r.width * dpr)), h = Math.max(10, Math.round(r.height * dpr));
    if (canvas.width !== w || canvas.height !== h) { canvas.width = w; canvas.height = h; }
    return { ctx: canvas.getContext("2d"), w, h, dpr };
  }
  /** The waveform (peaks: [[lo, hi]]), a selection [a, b] (s), the playhead t (s). */
  S.drawWave = function (canvas, peaks, o) {
    const { ctx, w, h, dpr } = fit(canvas);
    ctx.clearRect(0, 0, w, h);
    const dur = o.duration || 1, mid = h / 2;
    ctx.fillStyle = "rgba(255,255,255,0.03)"; ctx.fillRect(0, 0, w, h);
    if (o.selection) {
      const a = (o.selection[0] / dur) * w, b = (o.selection[1] / dur) * w;
      ctx.fillStyle = "rgba(245,165,36,0.16)"; ctx.fillRect(a, 0, Math.max(1, b - a), h);
      ctx.fillStyle = "rgba(245,165,36,0.9)"; ctx.fillRect(a, 0, dpr, h); ctx.fillRect(b - dpr, 0, dpr, h);
    }
    if (peaks && peaks.length) {
      const played = o.time != null ? (o.time / dur) * w : -1;
      for (let x = 0; x < w; x++) {
        const p = peaks[Math.min(peaks.length - 1, Math.floor((x / w) * peaks.length))];
        const lo = p[0] * mid * 0.95, hi = p[1] * mid * 0.95;
        ctx.fillStyle = x < played ? "#f5a524" : "rgba(232,234,241,0.42)";
        ctx.fillRect(x, mid - hi, 1, Math.max(1, hi - lo));
      }
    } else {
      ctx.fillStyle = "rgba(232,234,241,0.3)"; ctx.font = `${12 * dpr}px Inter, sans-serif`; ctx.textAlign = "center";
      ctx.fillText(o.empty || "No waveform", w / 2, mid);
    }
    if (o.marks) for (const [t, col] of o.marks) { ctx.fillStyle = col; ctx.fillRect((t / dur) * w, 0, dpr, h); }
    if (o.time != null) { const x = (o.time / dur) * w; ctx.fillStyle = "#fff"; ctx.fillRect(x - dpr / 2, 0, dpr * 1.5, h); }
  };
  /** A lane: notes as bars over its pitch range (or hits as ticks), the playhead, a view window [t0, t1]. */
  S.drawLane = function (canvas, lane, o) {
    const { ctx, w, h, dpr } = fit(canvas);
    ctx.clearRect(0, 0, w, h);
    const t0 = o.t0 || 0, t1 = o.t1 || 1, span = t1 - t0, col = lane.color || "#a3a8b8";
    const X = (t) => ((t - t0) / span) * w;
    ctx.fillStyle = o.active ? "rgba(255,255,255,0.05)" : "rgba(255,255,255,0.025)"; ctx.fillRect(0, 0, w, h);
    const n = lane.notes || {}, T = n.t || [], D = n.d || [], M = n.m || [], V = n.v || [];
    if (lane.kind === "audio" || (!T.length && lane.peaks)) {           // no notes: its waveform
      const P = lane.peaks || [], dur = o.duration || t1, mid = h / 2;
      ctx.fillStyle = col;
      ctx.globalAlpha = o.muted ? 0.35 : 0.8;
      if (P.length) for (let x = 0; x < w; x++) {
        const t = t0 + (x / w) * span, p = P[Math.min(P.length - 1, Math.floor((t / dur) * P.length))] || [0, 0];
        const lo = Math.max(-1, p[0]) * mid * 0.95, hi = Math.min(1, p[1]) * mid * 0.95;
        ctx.fillRect(x, mid - hi, 1, Math.max(1, hi - lo));
      }
    } else if (lane.kind === "hits") {
      ctx.fillStyle = col;
      for (let i = 0; i < T.length; i++) {
        if (T[i] < t0 - 0.1 || T[i] > t1) continue;
        const x = X(T[i]), a = 0.35 + 0.65 * (V[i] || 0.8);
        ctx.globalAlpha = o.muted ? 0.4 : a;
        ctx.fillRect(x, h * 0.18, Math.max(dpr * 1.5, 2), h * 0.64);
      }
    } else if (T.length) {
      let lo = Infinity, hi = -Infinity;
      for (const m of M) { lo = Math.min(lo, m); hi = Math.max(hi, m); }
      lo = Math.floor(lo) - 1; hi = Math.ceil(hi) + 1;
      const rowH = Math.max(dpr, (h - 4 * dpr) / Math.max(1, hi - lo));
      ctx.fillStyle = col;
      for (let i = 0; i < T.length; i++) {
        if (T[i] + D[i] < t0 || T[i] > t1) continue;
        const x = X(T[i]), x2 = X(T[i] + D[i]), y = h - 2 * dpr - (M[i] - lo + 0.5) * rowH;
        ctx.globalAlpha = o.muted ? 0.4 : 0.55 + 0.45 * (V[i] || 0.8);
        ctx.fillRect(x, y - rowH * 0.45, Math.max(dpr * 1.5, x2 - x - dpr), Math.max(dpr * 1.5, rowH * 0.9));
      }
    }
    ctx.globalAlpha = 1;
    if (o.time != null && o.time >= t0 && o.time <= t1) { ctx.fillStyle = "#fff"; ctx.fillRect(X(o.time) - dpr / 2, 0, dpr * 1.5, h); }
  };
  S.drawRuler = function (canvas, o) {
    const { ctx, w, h, dpr } = fit(canvas);
    ctx.clearRect(0, 0, w, h);
    const t0 = o.t0 || 0, t1 = o.t1 || 1, span = t1 - t0;
    const step = [1, 2, 5, 10, 15, 30, 60].find((s) => (s / span) * w > 70 * dpr) || 60;
    ctx.fillStyle = "rgba(232,234,241,0.45)"; ctx.font = `${10 * dpr}px Inter, sans-serif`;
    for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) {
      const x = ((t - t0) / span) * w;
      ctx.fillRect(x, h - 6 * dpr, dpr, 6 * dpr);
      ctx.fillText(S.fmtTime(t).replace(/\.\d$/, ""), x + 3 * dpr, h - 8 * dpr);
    }
    if (o.time != null) { ctx.fillStyle = "#f5a524"; ctx.fillRect(((o.time - t0) / span) * w - dpr, 0, 2 * dpr, h); }
  };

  /** Peaks of a decoded AudioBuffer (a song opened in the browser). */
  S.peaksOf = function (buf, columns) {
    columns = columns || 1600;
    const ch = [];
    for (let c = 0; c < buf.numberOfChannels; c++) ch.push(buf.getChannelData(c));
    const n = buf.length, out = [];
    for (let k = 0; k < columns; k++) {
      const a = Math.floor((k / columns) * n), b = Math.max(a + 1, Math.floor(((k + 1) / columns) * n));
      let lo = 0, hi = 0;
      for (let i = a; i < b; i += 4) { let v = 0; for (const d of ch) v += d[i]; v /= ch.length; if (v < lo) lo = v; if (v > hi) hi = v; }
      out.push([lo, hi]);
    }
    return out;
  };
})(window);
