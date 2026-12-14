/* ---------------------------------------------------------------------------
 * studio-sampler.js -- RockShiny Studio's sound: a sampler on Web Audio.
 *
 *   const eng = new RSStudio.Engine();              // the audio context (made on the first gesture)
 *   const ins = await eng.instrument(preset);       // its samples decoded (once per preset)
 *   ins.noteOn(60, 0.8); ins.noteOff(60);           // play it
 *   ins.setControls({cutoff: 2000, reverb: 0.4});   // the Smart Controls, live
 *   await RSStudio.renderOffline(preset, [[60, 0, 1]], 2)   // notes -> AudioBuffer (tests)
 *
 * A note plays the zone whose key range (and velocity layer) holds it (else the nearest root), resampled by
 * 2^((note - root - tune/100) / 12); a zone with a loop repeats it while the key is held.
 * Per voice: source -> envelope (gain) -> low-pass (Tone, Resonance) -> the instrument's
 * bus -> drive -> chorus -> reverb (send) -> volume -> out. The envelope is the reference
 * sampler's (rockshiny_studio/sampler.py adsr_gain()): a fade-in over Attack, a fall to
 * Sustain with a time constant Decay / 5, a release of time constant Release / 6.9.
 * Drum kits play one-shots on their keys; hi-hats choke each other.
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const AC = root.AudioContext || root.webkitAudioContext;
  const OAC = root.OfflineAudioContext || root.webkitOfflineAudioContext;

  // decoded samples per preset (shared by every instrument of that preset, and the offline renders)
  const decoded = new Map(), KEEP = 16;                         // (the last 16 presets stay decoded)
  async function decodeAll(ctx, p) {
    const key = (p.sampler && (p.sampler.samplesId || p.sampler.samples)) || p.id;
    if (decoded.has(key) && decoded.get(key).rate === ctx.sampleRate) {
      const hit = decoded.get(key);
      decoded.delete(key); decoded.set(key, hit);              // most recently used last
      return hit.buffers;
    }
    const urls = await S.samplesOf(p);
    const buffers = await Promise.all(urls.map((u) => {
      const bytes = S.dataUrlBytes(u);
      return new Promise((resolve, reject) => {
        const pr = ctx.decodeAudioData(bytes.buffer.slice(0), resolve, reject);
        if (pr && pr.then) pr.then(resolve, reject);
      });
    }));
    decoded.set(key, { rate: ctx.sampleRate, buffers });
    while (decoded.size > KEEP) decoded.delete(decoded.keys().next().value);   // instruments still playing keep theirs
    return buffers;
  }
  S.decodeSamples = decodeAll;

  function impulse(ctx, seconds, decay) {                      // a room: noise with an exponential tail, stereo
    const n = Math.floor(seconds * ctx.sampleRate), b = ctx.createBuffer(2, n, ctx.sampleRate);
    let seed = 12345;
    const rnd = () => { seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x3fffffff - 1; };
    for (let c = 0; c < 2; c++) {
      const d = b.getChannelData(c);
      for (let i = 0; i < n; i++) d[i] = rnd() * Math.pow(1 - i / n, decay) * (i < 0.003 * ctx.sampleRate ? i / (0.003 * ctx.sampleRate) : 1);
    }
    return b;
  }
  function driveCurve(amount) {
    const n = 2048, c = new Float32Array(n), k = 1 + 30 * amount * amount;
    for (let i = 0; i < n; i++) { const x = (2 * i) / (n - 1) - 1; c[i] = Math.tanh(k * x) / Math.tanh(k); }
    return c;
  }

  /** One instrument: a preset's zones on a bus with its effects. */
  class Instrument {
    constructor(ctx, preset, buffers, out) {
      this.ctx = ctx; this.preset = preset; this.buffers = buffers;
      this.voices = new Map();                                 // midi -> [voice]
      this.c = S.defaultControls(preset.controls);
      this.bend = 0;                                           // pitch bend (cents), a MIDI controller's wheel
      this.pedal = false;                                      // the sustain pedal: notes let go of keep sounding
      const bus = (this.bus = ctx.createGain());
      this.shaper = ctx.createWaveShaper(); this.shaper.oversample = "2x";
      this.dry = ctx.createGain(); this.wet = ctx.createGain(); this.out = ctx.createGain();
      bus.connect(this.shaper);
      // chorus: two short modulated delays
      this.chorusIn = ctx.createGain(); this.chorusMix = ctx.createGain();
      this.shaper.connect(this.chorusIn);
      this.chorusIn.connect(this.dry);
      this.delays = [0, 1].map((k) => {
        const d = ctx.createDelay(0.05); d.delayTime.value = 0.012 + 0.007 * k;
        const lfo = ctx.createOscillator(); lfo.frequency.value = 0.6 + 0.37 * k;
        const depth = ctx.createGain(); depth.gain.value = 0.003;
        lfo.connect(depth); depth.connect(d.delayTime); lfo.start();
        this.chorusIn.connect(d); d.connect(this.chorusMix);
        return { d, lfo };
      });
      this.chorusMix.connect(this.dry);
      this.reverb = ctx.createConvolver();
      this.reverb.buffer = impulse(ctx, 2.6, 3.2);
      this.dry.connect(this.reverb); this.reverb.connect(this.wet);
      this.dry.connect(this.out); this.wet.connect(this.out);
      this.out.connect(out || ctx.destination);
      this.setControls(this.c);
    }
    setControls(ch) {
      Object.assign(this.c, ch || {});
      const c = this.c, t = this.ctx.currentTime;
      this.shaper.curve = c.drive > 0.001 ? driveCurve(c.drive) : null;
      this.chorusMix.gain.setTargetAtTime(0.8 * c.chorus, t, 0.02);
      this.wet.gain.setTargetAtTime(0.7 * c.reverb, t, 0.02);
      this.dry.gain.setTargetAtTime(1, t, 0.02);
      this.out.gain.setTargetAtTime(Math.pow(10, c.volume / 20) * (1 - 0.35 * c.drive), t, 0.02);
      for (const vs of this.voices.values()) for (const v of vs) {
        v.filter.frequency.setTargetAtTime(this._cutoff(v.vel), t, 0.02);
        v.filter.Q.setTargetAtTime(this._q(), t, 0.02);
        if (v.vib) { v.vib.depth.gain.setTargetAtTime(c.vibrato, t, 0.02); v.vib.lfo.frequency.setTargetAtTime(c.rate, t, 0.02); }
      }
    }
    _cutoff(vel) { const c = this.c; return Math.min(20000, c.cutoff * Math.pow(2, (vel - 1) * c.velocity * 1.5)); }
    _q() { return Math.pow(10, this.c.resonance / 20) * 0.7071; }
    zoneFor(midi, vel) {
      let zs = (this.preset.sampler || {}).zones || [];
      if (vel != null) {                                    // velocity layers (vlo..vhi); zones without them: every velocity
        const layer = zs.filter((z) => (z.vlo == null ? 0 : z.vlo) <= vel && vel <= (z.vhi == null ? 1 : z.vhi));
        if (layer.length) zs = layer;
      }
      const inside = zs.filter((z) => z.lo <= midi && midi <= z.hi);
      const pool = inside.length ? inside : zs;
      let best = null;
      for (const z of pool) if (!best || Math.abs(z.root - midi) < Math.abs(best.root - midi)) best = z;
      return best;
    }
    /** Play a note; returns the voice (or null: no zone, no kit piece). */
    noteOn(midi, vel, when) {
      const ctx = this.ctx, c = this.c, sp = this.preset.sampler || {};
      vel = vel == null ? 0.8 : vel;
      const t0 = Math.max(when || 0, ctx.currentTime);
      let buf, rate = 1, detune = 0, loop = null, gainDb = 0, group = null;
      if (sp.kit) {
        const piece = sp.kit[String(Math.round(midi))];
        if (!piece) return null;
        buf = this.buffers[piece.sample]; gainDb = piece.gain || 0; group = piece.group || null;
      } else {
        const m = midi + 12 * (c.octave | 0);
        const z = this.zoneFor(m, vel);
        if (!z) return null;
        buf = this.buffers[z.sample];
        rate = Math.pow(2, (m - z.root) / 12);
        detune = c.tune - (z.tune || 0) + this.bend;
        loop = z.loop; gainDb = z.gain || 0;
      }
      if (!buf) return null;
      if (group) for (const [k, vs] of this.voices) for (const v of vs) if (v.group === group) this._stop(v, t0, 0.03);
      const src = ctx.createBufferSource();
      src.buffer = buf;
      src.playbackRate.value = rate;
      if (src.detune) src.detune.value = detune;
      else src.playbackRate.value = rate * Math.pow(2, detune / 1200);
      if (loop && loop[1] > loop[0]) { src.loop = true; src.loopStart = loop[0]; src.loopEnd = loop[1]; }
      const env = ctx.createGain(), filter = ctx.createBiquadFilter();
      filter.type = "lowpass"; filter.frequency.value = this._cutoff(vel); filter.Q.value = this._q();
      src.connect(env); env.connect(filter); filter.connect(this.bus);
      const g = (1 - c.velocity + c.velocity * vel) * Math.pow(10, gainDb / 20);
      const a = Math.max(0, c.attack), d = Math.max(1e-3, c.decay), s = S.clamp(c.sustain, 0, 1);
      env.gain.setValueAtTime(a > 0 ? 0 : g, t0);
      if (a > 0) env.gain.linearRampToValueAtTime(g, t0 + a);
      if (s < 0.999 && !sp.kit) env.gain.setTargetAtTime(g * s, t0 + a, d / 5);
      let vib = null;
      if (!sp.kit && src.detune) {                          // vibrato: an LFO on the detune (cents)
        const lfo = ctx.createOscillator(), depth = ctx.createGain();
        lfo.frequency.value = c.rate; depth.gain.value = c.vibrato;
        lfo.connect(depth); depth.connect(src.detune); lfo.start(t0);
        vib = { lfo, depth };
      }
      src.start(t0);
      const v = { midi, src, env, filter, vel, g, t0, a, d, s, vib, group, oneShot: !!(sp.oneShot || sp.kit), ended: false, detune0: detune - this.bend };
      src.onended = () => { v.ended = true; this._forget(v); };
      const list = this.voices.get(midi) || [];
      list.push(v);
      this.voices.set(midi, list);
      return v;
    }
    noteOff(midi, when) {
      const vs = this.voices.get(midi);
      if (!vs) return;
      const t = Math.max(when || 0, this.ctx.currentTime);
      for (const v of vs) {
        if (v.oneShot || v.released) continue;
        if (this.pedal && !when) { v.held = true; continue; }        // (the pedal holds it)
        this._stop(v, t, this.c.release);
      }
    }
    /** The sustain pedal (MIDI CC 64): down, notes let go of keep sounding; up, they are released. */
    setSustain(on) {
      this.pedal = !!on;
      if (on) return;
      const t = this.ctx.currentTime;
      for (const vs of this.voices.values()) for (const v of vs) if (v.held && !v.released) this._stop(v, t, this.c.release);
    }
    /** Pitch bend (cents), on the notes sounding and the next ones. */
    setBend(cents) {
      this.bend = cents || 0;
      const t = this.ctx.currentTime;
      for (const vs of this.voices.values()) for (const v of vs) if (v.src.detune && !v.oneShot) v.src.detune.setTargetAtTime(v.detune0 + this.bend, t, 0.008);
    }
    _stop(v, t, release) {
      v.released = true;
      const e = v.env.gain;
      // the level where it is now (the same formula as the envelope scheduled above)
      const el = Math.max(0, t - v.t0);
      let lvl = v.g * (v.a > 0 ? Math.min(1, el / v.a) : 1);
      if (v.s < 0.999 && !(this.preset.sampler || {}).kit) lvl *= v.s + (1 - v.s) * Math.exp(-Math.max(0, el - v.a) / (v.d / 5));
      if (e.cancelAndHoldAtTime) e.cancelAndHoldAtTime(t); else e.cancelScheduledValues(t);
      e.setValueAtTime(lvl, t);
      e.setTargetAtTime(0, t, Math.max(0.003, release) / 6.9);
      try { v.src.stop(t + Math.max(0.02, release) * 1.2 + 0.05); } catch (err) { /* stopped already */ }
      if (v.vib) try { v.vib.lfo.stop(t + Math.max(0.02, release) * 1.2 + 0.05); } catch (err) { /* */ }
    }
    _forget(v) {
      const vs = this.voices.get(v.midi);
      if (!vs) return;
      const i = vs.indexOf(v);
      if (i >= 0) vs.splice(i, 1);
      if (!vs.length) this.voices.delete(v.midi);
      try { v.src.disconnect(); v.env.disconnect(); v.filter.disconnect(); } catch (e) { /* */ }
    }
    allOff(fast) {
      const t = this.ctx.currentTime;
      for (const vs of this.voices.values()) for (const v of vs) this._stop(v, t, fast ? 0.02 : Math.min(this.c.release, 0.3));
    }
    dispose() {
      this.allOff(true);
      setTimeout(() => { try { this.out.disconnect(); this.delays.forEach((x) => x.lfo.stop()); } catch (e) { /* */ } }, 400);
    }
    get active() { let n = 0; for (const vs of this.voices.values()) n += vs.length; return n; }
  }
  S.Instrument = Instrument;

  /** The audio context, a master bus with a limiter and a level meter. */
  class Engine {
    constructor() { this.ctx = null; this.volume = 0.8; }
    ensure() {
      if (!this.ctx) {
        if (!AC) throw new Error("This browser has no Web Audio.");
        const ctx = (this.ctx = new AC({ latencyHint: "interactive" }));
        this.master = ctx.createGain(); this.master.gain.value = this.volume;
        this.limiter = ctx.createDynamicsCompressor();
        this.limiter.threshold.value = -6; this.limiter.knee.value = 6; this.limiter.ratio.value = 12;
        this.limiter.attack.value = 0.003; this.limiter.release.value = 0.15;
        this.analyser = ctx.createAnalyser(); this.analyser.fftSize = 1024;
        this.master.connect(this.limiter); this.limiter.connect(this.analyser); this.analyser.connect(ctx.destination);
        // the song and its stems: straight to the speakers (no limiter: the lanes must add up to the song)
        this.song = ctx.createGain(); this.song.gain.value = this.volume;
        this.song.connect(ctx.destination); this.song.connect(this.analyser2 = ctx.createAnalyser());
        this.analyser2.fftSize = 1024;
      }
      if (this.ctx.state === "suspended") this.ctx.resume();
      return this.ctx;
    }
    setVolume(v) {
      this.volume = v;
      if (this.master) { this.master.gain.setTargetAtTime(v, this.ctx.currentTime, 0.02); this.song.gain.setTargetAtTime(v, this.ctx.currentTime, 0.02); }
    }
    /** The bus the song player plays into (its own volume, no limiter). */
    songBus() { this.ensure(); return this.song; }
    async instrument(preset) {
      const ctx = this.ensure();
      const buffers = await decodeAll(ctx, preset);
      return new Instrument(ctx, preset, buffers, this.master);
    }
    level() {
      if (!this.analyser) return 0;
      const a = new Float32Array(this.analyser.fftSize);
      let m = 0;
      for (const an of [this.analyser, this.analyser2]) {
        an.getFloatTimeDomainData(a);
        for (const x of a) m = Math.max(m, Math.abs(x));
      }
      return m;
    }
  }
  S.Engine = Engine;

  /** Notes [[midi, start s, length s, velocity]] of a preset -> an AudioBuffer (mono mixdown), offline. */
  S.renderOffline = async function (preset, notes, seconds, sampleRate) {
    if (!OAC) throw new Error("no OfflineAudioContext");
    const sr = sampleRate || 44100;
    const ctx = new OAC(1, Math.ceil(seconds * sr), sr);
    const buffers = await decodeAll(ctx, preset);
    const ins = new Instrument(ctx, preset, buffers, ctx.destination);
    for (const [m, t, len, vel] of notes) {
      ins.noteOn(m, vel == null ? 1 : vel, t);
      if (len != null) ins.noteOff(m, t + len);
    }
    return ctx.startRendering();
  };
})(window);
