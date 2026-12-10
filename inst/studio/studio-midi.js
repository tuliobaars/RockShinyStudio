/* ---------------------------------------------------------------------------
 * studio-midi.js -- RockShiny Studio: MIDI controllers (Web MIDI API), and a virtual one.
 *
 *   RSStudio.midi.enable()                    ask the browser for MIDI access (Chrome, Edge, Opera;
 *                                             Firefox with a permission); listens to every input
 *   RSStudio.midi.on(fn)                      fn(event) for every message, from any input:
 *       {type: "noteon"|"noteoff", note, velocity (0..1), channel}
 *       {type: "cc", controller, value (0..1), channel}   (64 sustain, 1 modulation, 7 volume, 74 cutoff ...)
 *       {type: "bend", value (-1..1), channel}
 *       {type: "program", program, channel}
 *   RSStudio.midi.inputs()                    the connected inputs: [{id, name, manufacturer}]
 *   RSStudio.midi.virtual                     a controller in the page (tests, the on-screen keyboard):
 *       .noteOn(note, velocity 0..127), .noteOff(note), .cc(controller, value), .bend(value -8192..8191),
 *       .send([status, data1, data2])          raw bytes, parsed exactly as a real device's
 *
 * Messages from a real device and from the virtual one go through the same parser, so what
 * the tests play is what a keyboard would play.
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const listeners = new Set();
  const state = { access: null, enabled: false, error: null, log: [], selected: "all" };

  /** Raw MIDI bytes -> an event (or null: clock, sysex, what the Studio does not use). */
  function parse(bytes, source) {
    const st = bytes[0] & 0xf0, ch = (bytes[0] & 0x0f) + 1, d1 = bytes[1], d2 = bytes[2];
    const base = { channel: ch, source: source || "midi", raw: Array.from(bytes) };
    if (st === 0x90 && d2 > 0) return Object.assign(base, { type: "noteon", note: d1, velocity: d2 / 127 });
    if (st === 0x80 || (st === 0x90 && d2 === 0)) return Object.assign(base, { type: "noteoff", note: d1, velocity: (d2 || 0) / 127 });
    if (st === 0xb0) return Object.assign(base, { type: "cc", controller: d1, value: d2 / 127 });
    if (st === 0xe0) return Object.assign(base, { type: "bend", value: Math.max(-1, ((d2 << 7) | d1) - 8192) / 8192 });
    if (st === 0xc0) return Object.assign(base, { type: "program", program: d1 });
    return null;
  }
  function dispatch(bytes, source, deviceId) {
    if (state.selected !== "all" && deviceId && deviceId !== state.selected) return null;
    const ev = parse(bytes, source);
    if (!ev) return null;
    state.log.push(ev);
    if (state.log.length > 200) state.log.shift();
    for (const f of listeners) try { f(ev); } catch (e) { console.error(e); }
    return ev;
  }
  function attach(access) {
    for (const inp of access.inputs.values()) inp.onmidimessage = (m) => dispatch(m.data, inp.name || "midi", inp.id);
  }

  S.midi = {
    parse,
    on(f) { listeners.add(f); return () => listeners.delete(f); },
    get enabled() { return state.enabled; },
    get error() { return state.error; },
    get supported() { return !!(root.navigator && root.navigator.requestMIDIAccess); },
    get log() { return state.log.slice(); },
    get selected() { return state.selected; },
    select(id) { state.selected = id || "all"; },
    inputs() {
      const out = [{ id: "virtual", name: "Virtual keyboard (this page)", manufacturer: "RockShiny" }];
      if (state.access) for (const i of state.access.inputs.values()) out.push({ id: i.id, name: i.name, manufacturer: i.manufacturer });
      return out;
    },
    async enable() {
      if (state.enabled) return true;
      if (!this.supported) { state.error = "This browser has no Web MIDI (Chrome, Edge or Opera have it; Firefox asks for a permission)."; return false; }
      try {
        state.access = await root.navigator.requestMIDIAccess({ sysex: false });
        attach(state.access);
        state.access.onstatechange = () => { attach(state.access); for (const f of listeners) try { f({ type: "devices" }); } catch (e) { /* */ } };
        state.enabled = true; state.error = null;
        return true;
      } catch (e) { state.error = "MIDI access was refused: " + (e.message || e.name); return false; }
    },
    virtual: {
      send: (bytes) => dispatch(Uint8Array.from(bytes), "virtual", "virtual"),
      noteOn(note, velocity, channel) { return this.send([0x90 | ((channel || 1) - 1), note & 127, velocity == null ? 100 : velocity & 127]); },
      noteOff(note, channel) { return this.send([0x80 | ((channel || 1) - 1), note & 127, 0]); },
      cc(controller, value, channel) { return this.send([0xb0 | ((channel || 1) - 1), controller & 127, value & 127]); },
      bend(value, channel) { const v = Math.max(0, Math.min(16383, (value | 0) + 8192)); return this.send([0xe0 | ((channel || 1) - 1), v & 127, v >> 7]); },
      program(p, channel) { return this.send([0xc0 | ((channel || 1) - 1), p & 127]); },
    },
  };

  /** Standard MIDI File (bytes) -> {bpm, format, tracks: [{name, channel, drums, program, notes: [[midi, beat, len, vel]]}]}. */
  S.readMidiFile = function (bytes) {
    const b = bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes);
    let p = 0;
    const u32 = () => { const v = (b[p] << 24) | (b[p + 1] << 16) | (b[p + 2] << 8) | b[p + 3]; p += 4; return v >>> 0; };
    const u16 = () => { const v = (b[p] << 8) | b[p + 1]; p += 2; return v; };
    const id = () => String.fromCharCode(b[p++], b[p++], b[p++], b[p++]);
    if (b.length < 14 || id() !== "MThd") throw new Error("Not a Standard MIDI File (.mid).");
    const hl = u32(), fmt = u16(), ntr = u16(), div = u16();
    p += Math.max(0, hl - 6);
    const ppq = div & 0x8000 ? 480 : Math.max(1, div);
    let bpm = null;
    const tracks = [];
    for (let k = 0; k < ntr && p + 8 <= b.length; k++) {
      if (id() !== "MTrk") break;
      const len = u32(), end = Math.min(b.length, p + len);
      let t = 0, run = 0, name = null, chan = null, program = null;
      const on = new Map(), notes = [];
      const vl = () => { let v = 0, c; do { c = b[p++]; v = (v << 7) | (c & 0x7f); } while ((c & 0x80) && p < end); return v; };
      while (p < end) {
        t += vl();
        if (p >= end) break;
        let st = b[p];
        if (st & 0x80) p++; else st = run;
        if (st === 0xff) {
          const type = b[p++], l = vl(), data = b.subarray(p, p + l);
          if (type === 0x51 && l === 3 && bpm == null) bpm = 60e6 / ((data[0] << 16) | (data[1] << 8) | data[2]);
          if (type === 0x03 && name == null) name = new TextDecoder("utf-8", { fatal: false }).decode(data);
          p += l;
          continue;
        }
        if (st === 0xf0 || st === 0xf7) { p += vl(); continue; }
        run = st;
        const kind = st & 0xf0, ch = (st & 15) + 1;
        const d1 = b[p++], d2 = kind === 0xc0 || kind === 0xd0 ? 0 : b[p++];
        if (kind === 0xc0 && program == null) program = d1;
        if (kind === 0x90 && d2 > 0) { on.set(ch * 128 + d1, [t, d2]); chan = chan || ch; }
        else if (kind === 0x80 || (kind === 0x90 && d2 === 0)) {
          const o = on.get(ch * 128 + d1);
          if (o) { notes.push([d1, o[0] / ppq, Math.max(1 / 64, (t - o[0]) / ppq), o[1] / 127]); on.delete(ch * 128 + d1); }
        }
      }
      p = end;
      if (notes.length) tracks.push({ name: name || `Track ${tracks.length + 1}`, channel: chan || 1, drums: chan === 10, program: program || 0, notes: notes.sort((x, y) => x[1] - y[1]) });
    }
    return { bpm: Math.round(bpm || 120), format: fmt, tracks };
  };

  /** What a controller's knobs do (the Smart Controls they turn): CC -> [control, from value 0..1]. */
  S.MIDI_CC = {
    1: ["vibrato", (v) => 60 * v], 7: ["volume", (v) => -24 + 36 * v], 74: ["cutoff", (v) => 80 * Math.pow(250, v)],
    71: ["resonance", (v) => 18 * v], 73: ["attack", (v) => 4 * v * v], 72: ["release", (v) => 0.01 * Math.pow(800, v)],
    91: ["reverb", (v) => v], 93: ["chorus", (v) => v], 94: ["drive", (v) => v],
  };
})(window);
