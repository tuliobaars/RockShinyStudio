/* ---------------------------------------------------------------------------
 * studio-ui.js -- RockShiny Studio, the page: three steps, one tab each.
 *
 *   1 Song         pick a song (or open your own MP3 / M4A / WAV ...) and listen: waveform,
 *                  transport, loop a selection; take it apart; make a preset of a selection
 *   2 Components   the song taken apart: one lane per instrument found (bass, chords, lead,
 *                  drums ...), each to solo or mute under the original, or to play with its
 *                  own preset; open a lane's preset to play it
 *   3 Instruments  the preset library (families and their versions, presets from songs, your
 *                  libraries), the Smart Controls, and a keyboard (or drum pads) to play
 *
 *   const app = RSStudio.start(el, {base: "studio/", host: RSStudio.hosts.auto()})
 *   app.select(id) / app.showTab("parts") / app.openSong(id) / app.tour.start()
 *
 * Hosts: where songs are taken apart -- the Python server (python3 server.py: /api/...),
 * the Shiny app (rockshiny_studio.shiny: app.py, or a page of RockShiny), or nobody (the page opened from disk: songs of
 * the library come taken apart already, presets of a selection are made in the browser).
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const h = (...a) => S.h(...a), clamp = (...a) => S.clamp(...a);
  const NS_KEY = "rs-studio-settings";

  // ---- knobs ------------------------------------------------------------------------------------------
  function toNorm(k, v) {
    const [, , lo, hi, sc] = S.CONTROLS[k];
    if (sc === "log") return clamp(Math.log(Math.max(v, lo) / lo) / Math.log(hi / lo), 0, 1);
    if (sc === "pow") return clamp(Math.sqrt(Math.max(0, v - lo) / (hi - lo)), 0, 1);
    return clamp((v - lo) / (hi - lo), 0, 1);
  }
  function fromNorm(k, n) {
    const [, , lo, hi, sc] = S.CONTROLS[k];
    n = clamp(n, 0, 1);
    if (sc === "log") return lo * Math.pow(hi / lo, n);
    if (sc === "pow") return lo + n * n * (hi - lo);
    if (sc === "int") return Math.round(lo + n * (hi - lo));
    return lo + n * (hi - lo);
  }
  function fmtValue(k, v) {
    const u = S.CONTROLS[k][5];
    if (k === "attack" && v <= 0.0005) return "as recorded";
    if (k === "cutoff") return v >= 19500 ? "open" : v >= 1000 ? `${(v / 1000).toFixed(1)} kHz` : `${Math.round(v)} Hz`;
    if (u === "s") return S.fmtSec(v);
    if (u === "%") return `${Math.round(100 * v)} %`;
    if (u === "dB") return `${v > 0 ? "+" : ""}${(+v).toFixed(1)} dB`;
    if (u === "cents") return `${Math.round(v)} \u00a2`;
    if (u === "Hz") return `${(+v).toFixed(1)} Hz`;
    if (k === "octave") return `${v > 0 ? "+" : ""}${v}`;
    return String(Math.round(v));
  }
  S.knobValue = { toNorm, fromNorm, fmtValue };

  class Knob {
    constructor(parent, key, onChange) {
      this.key = key; this.onChange = onChange;
      const el = (this.el = h("div", "rss-knob", parent));
      el.tabIndex = 0; el.dataset.key = key; el.setAttribute("role", "slider");
      el.setAttribute("aria-label", S.CONTROLS[key][0]);
      el.title = S.CONTROL_HELP[key] || "";
      el.innerHTML = '<svg viewBox="0 0 48 48"><circle class="rss-knob-face" cx="24" cy="24" r="15"/><path class="rss-knob-track"/>' +
        '<path class="rss-knob-arc"/><line class="rss-knob-mark" x1="24" y1="24" x2="24" y2="11"/></svg>';
      [this.track, this.arc, this.mark] = ["track", "arc", "mark"].map((c) => el.querySelector(".rss-knob-" + c));
      this.valEl = h("div", "rss-knob-val", el);
      h("div", "rss-knob-label", el, S.CONTROLS[key][0]);
      this.track.setAttribute("d", this._arc(0, 1));
      let y0 = null, n0 = 0;
      el.addEventListener("pointerdown", (e) => {
        e.preventDefault(); el.focus(); el.setPointerCapture(e.pointerId);
        y0 = e.clientY; n0 = toNorm(key, this.value); el.classList.add("is-drag");
      });
      el.addEventListener("pointermove", (e) => { if (y0 != null) this.set(fromNorm(key, n0 + (y0 - e.clientY) / (e.shiftKey ? 600 : 160)), true); });
      const up = () => { y0 = null; el.classList.remove("is-drag"); };
      el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
      el.addEventListener("wheel", (e) => { e.preventDefault(); this.set(fromNorm(key, toNorm(key, this.value) - Math.sign(e.deltaY) * (e.shiftKey ? 0.005 : 0.03)), true); }, { passive: false });
      el.addEventListener("dblclick", () => { if (this.def != null) this.set(this.def, true); });
      el.addEventListener("keydown", (e) => {
        const step = S.CONTROLS[key][4] === "int" ? 1 / (S.CONTROLS[key][3] - S.CONTROLS[key][2]) : e.shiftKey ? 0.005 : 0.02;
        if (e.key === "ArrowUp" || e.key === "ArrowRight") this.set(fromNorm(key, toNorm(key, this.value) + step), true);
        else if (e.key === "ArrowDown" || e.key === "ArrowLeft") this.set(fromNorm(key, toNorm(key, this.value) - step), true);
        else if (e.key === "Home" || e.key === "Delete") { if (this.def != null) this.set(this.def, true); }
        else return;
        e.preventDefault(); e.stopPropagation();
      });
    }
    _arc(a, b) {
      const ang = (n) => (-225 + 270 * n) * Math.PI / 180, R = 19, p = (n) => [24 + R * Math.cos(ang(n)), 24 + R * Math.sin(ang(n))];
      const [x0, y0] = p(a), [x1, y1] = p(b);
      return `M${x0.toFixed(2)} ${y0.toFixed(2)} A${R} ${R} 0 ${(b - a) * 270 > 180 ? 1 : 0} 1 ${x1.toFixed(2)} ${y1.toFixed(2)}`;
    }
    set(v, user) {
      const [, , lo, hi, sc] = S.CONTROLS[this.key];
      v = clamp(sc === "int" ? Math.round(v) : v, lo, hi);
      this.value = v;
      const n = toNorm(this.key, v), bip = lo < 0 && hi > 0, z = bip ? toNorm(this.key, 0) : 0;
      this.arc.setAttribute("d", n >= z ? this._arc(z, Math.max(n, z + 1e-4)) : this._arc(n, z));
      this.mark.setAttribute("transform", `rotate(${-135 + 270 * n} 24 24)`);
      this.valEl.textContent = fmtValue(this.key, v);
      this.el.setAttribute("aria-valuenow", String(v));
      this.el.setAttribute("aria-valuetext", this.valEl.textContent);
      this.el.classList.toggle("is-changed", this.def != null && Math.abs(toNorm(this.key, v) - toNorm(this.key, this.def)) > 1e-3);
      if (user && this.onChange) this.onChange(this.key, v);
    }
  }
  S.Knob = Knob;

  // ---- hosts: who takes songs apart ----------------------------------------------------------------
  S.hosts = {
    none() {
      return { kind: "none", label: "In the browser", canDecompose: false,
               help: "Opened from disk: the library's songs come taken apart already, and a selection of any song becomes a preset right here. To take your own songs apart, run python3 -m rockshiny_studio (it opens http://127.0.0.1:8765).",
               status: async () => ({ ok: true }) };
    },
    /** The Python server (python3 server.py): same origin, /api/... */
    http(base) {
      base = base || "";
      const host = {
        kind: "server", label: "Python server", canDecompose: false,
        help: "The Python server takes songs apart (python3 server.py).",
        async status() {
          const r = await fetch(base + "api/status", { cache: "no-store" });
          const j = await r.json();
          host.canDecompose = !!(j.ok && j.ffmpeg);
          return j;
        },
        async decompose(file, progress, songId) {
          const r = await fetch(base + "api/decompose?name=" + encodeURIComponent(file.name) + (songId ? "&id=" + encodeURIComponent(songId) : ""),
                                { method: "POST", body: file });
          const j = await r.json();
          if (!r.ok) throw new Error(j.error || r.statusText);
          for (;;) {
            await new Promise((res) => setTimeout(res, 800));
            const s = await (await fetch(base + "api/jobs/" + j.job, { cache: "no-store" })).json();
            if (s.log && progress) progress(s.log[s.log.length - 1] || "working\u2026", s.progress);
            if (s.state === "done") return s.result;
            if (s.state === "error") throw new Error(s.error || "the analysis failed");
          }
        },
      };
      return host;
    },
    /** The Shiny app: requests through inputs, replies through custom messages (studio-shiny.js). */
    shiny(binding) { return binding.host(); },
    auto() {
      return /^https?:/.test(location.protocol) && !root.Shiny ? S.hosts.http("") : S.hosts.none();
    },
  };

  // ---- help texts ------------------------------------------------------------------------------------
  const HELP = {
    songs: ["Songs", "The songs you can take apart. The library's songs come with their components already found. Open your own file (MP3, M4A / AAC, WAV, FLAC, Ogg) with \u201cOpen a song\u201d or by dropping it here."],
    song: ["Listen", "Play the song as it was recorded. Drag across the waveform to select a part of it (then \u201cLoop\u201d repeats it). Space plays and pauses; \u2190 \u2192 move by 5 s."],
    selection: ["A preset from a selection", "Select one note of the song (or a drum hit) on the waveform, then make it a preset: the sound becomes an instrument you can play on the keyboard, at any pitch. Short, clean notes work best."],
    parts: ["Components", "The song taken apart into stems, one lane per instrument, with its notes (or drum hits) over time; they add up to the song: \u201cAll components\u201d mutes the original and plays every lane \u2014 you hear the song, exactly (\u201cOriginal\u201d to compare). Listen to one on its own with S (solo), silence it with M (mute). \u266a plays a lane with its preset instead of the recording \u2014 or with any other instrument you pick for it (the lane's panel). Click a lane to see its sound and its preset."],
    lane: ["This component", "A stem of the song: this instrument separated from the rest (by Demucs, or by masks that share out the song's spectrum among the lanes). Its preset is made of its own notes, so it sounds like the original."],
    library: ["Library", "Pick a family, then a version \u2014 like choosing an instrument in GarageBand. \u201cFrom songs\u201d holds the instruments taken out of songs; \u201cMy libraries\u201d the presets you saved or imported. Export a library as a pack to share it, or import one."],
    controls: ["Smart Controls", "Shape the sound: envelope (how it starts and ends), tone (brighter or darker, drive), space (chorus, reverb), pitch. Double-click a knob to put it back; \u201cReset\u201d puts them all back."],
    keyboard: ["Keyboard", "Click the keys or play with your computer keyboard: A W S E D F T G Y H U J K O L P ; (Z and X: octave down and up). Velocity: how hard the keys are hit. Drum kits show pads: C2 kick, D2 snare, F#2 hi-hat."],
    riffs: ["Riffs", "Patterns that repeat: drum grooves, bass lines, guitar parts, piano comping, arpeggios, strings, brass, leads \u2014 from the library, taken out of the songs, or yours. \u25b6 listens (it loops, on its instrument); + puts it in your song (a new track, or the selected one if it suits). Search by name, style or instrument."],
    arrange: ["Arrangement", "Your song: one track per instrument, its clips along the bars. A clip plays its pattern over and over for as long as it lasts: drag it to move it, drag its right edge to make it longer, double-click an empty bar for a new clip. Pick a track's instrument from the library; M mutes it, S soloes it. Loop repeats the selected clip (or the song); \u25cf records your MIDI keyboard (or the computer's: A W S E D\u2026) into the selected track; Export makes a WAV, a MIDI file, or keeps the project."],
    roll: ["Notes", "The selected clip's notes (a drum kit's pieces, for drums): click to add a note on the grid, drag it to move it, drag its end to lengthen it, double-click (or Alt-click) to remove it. Shift-click selects several; the arrows move them by a semitone; Velocity sets how hard they are played. \u201cSave as riff\u201d keeps the pattern in your riffs."],
    instriffs: ["Riffs for this sound", "Riffs made for this kind of instrument, played with the sound shown \u2014 so you hear it in context. Change the key; + takes the riff to Create, on this instrument."],
    about: ["About this sound", "What the preset is made of: its samples (one note recorded every few keys, played in between at other pitches), and for a sound taken out of a song, its measured envelope and harmonics."],
  };
  S.HELP = HELP;

  // ---- the app ---------------------------------------------------------------------------------------
  class App {
    constructor(el, opts) {
      this.el = el; this.opts = opts || {};
      S.base = this.opts.base != null ? this.opts.base : S.base;
      this.engine = new S.Engine();
      this.player = new S.SongPlayer(this.engine);
      this.laneIns = new Map();
      this.scheduler = new S.LaneScheduler(this.engine, (lane) => this._laneInstrumentPeek(lane));   // (loaded before \u266a is on)
      this.player.scheduler = this.scheduler;
      this.host = this.opts.host || S.hosts.auto();
      this.settings = this._loadSettings();
      this.songs = S.songs();
      this.presets = S.builtIn();
      this.libs = [];
      this.family = this.settings.family || "Keyboards";
      this.query = "";
      this.kbBase = 48; this.velocity = 0.85;
      this.held = new Map();
      this.selection = null;
      this.build();
      this.player.on((ev, arg) => this._onPlayer(ev, arg));
      this._keys();
      if (S.midi) S.midi.on((ev) => this.onMidi(ev));
      this.refreshLibraries().then(() => {
        const want = (location.hash || "").replace(/^#/, "");
        this.select(decodeURIComponent(want) || this.settings.preset || "grand-piano", true) || this.select((this.presets[0] || {}).id, true);
      });
      this.host.status().then((st) => this._hostStatus(st), () => this._hostStatus(null));
      const first = this.songs.find((s) => s.id === this.settings.song) || this.songs[0];
      if (first) this.openSong(first.id, true);
      this.showTab(this.settings.tab || "song");
      if (!this.settings.toured && this.opts.tour !== false) setTimeout(() => { if (!this.settings.toured) this.tour.start(); }, 600);
      root.addEventListener("resize", () => this.redraw());
    }
    _loadSettings() { try { return JSON.parse(localStorage.getItem(NS_KEY) || "{}"); } catch (e) { return {}; } }
    saveSettings(ch) {
      Object.assign(this.settings, ch || {});
      try { localStorage.setItem(NS_KEY, JSON.stringify(this.settings)); } catch (e) { /* private mode */ }
    }

    // ---- the page ------------------------------------------------------------------------------------
    build() {
      const el = this.el;
      el.classList.add("rss");
      el.innerHTML = "";
      const top = h("header", "rss-top", el);
      if (this.opts.brand !== false) {
        const b = h("div", "rss-brand", top);
        b.innerHTML = '<svg viewBox="0 0 32 32" class="rss-logo" aria-hidden="true"><defs><linearGradient id="rssg" x1="0" y1="0" x2="1" y2="1">' +
          '<stop offset="0" stop-color="#ffc46b"/><stop offset="1" stop-color="#f08a00"/></linearGradient></defs>' +
          '<path fill="url(#rssg)" d="M16 2C9 2 4 5 4 10c0 8 7 17 12 20 5-3 12-12 12-20 0-5-5-8-12-8z"/>' +
          '<path fill="#1a1206" d="M13 9h6v2h-2v9.3a3 3 0 1 1-2-2.8V11h-2z"/></svg>' +
          '<span class="rss-brand-name">RockShiny</span><span class="rss-brand-sub">Studio</span>';
      }
      const tabs = h("nav", "rss-tabs", top);
      tabs.setAttribute("role", "tablist");
      this.tabEls = {};
      [["song", "1", "Song", "Listen to a song"], ["parts", "2", "Components", "The song taken apart"], ["inst", "3", "Instruments", "Play the presets"],
       ["create", "4", "Create", "Riffs into songs"]].forEach(([id, n, label, sub]) => {
        const t = h("button", "rss-tab", tabs);
        t.type = "button"; t.dataset.tab = id; t.setAttribute("role", "tab");
        t.innerHTML = `<b>${n}</b><span><i>${label}</i><small>${sub}</small></span>`;
        t.addEventListener("click", () => this.showTab(id));
        this.tabEls[id] = t;
      });
      const lcd = (this.lcd = h("div", "rss-lcd", top));
      this.lcdName = h("div", "rss-lcd-name", lcd, "RockShiny Studio");
      this.lcdSub = h("div", "rss-lcd-sub", lcd, "");
      this.meter = h("div", "rss-meter", lcd);
      this.meterBar = h("i", null, this.meter);
      const act = h("div", "rss-top-actions", top);
      const isPt = !!(S.isPt && S.isPt());
      const karLink = h("a", "rss-btn rss-small rss-kar-link", act, isPt ? "Karaok\u00ea" : "Karaoke");
      karLink.href = isPt
        ? "https://tuliobaars.github.io/RockShiny/karaoke/pt.html"
        : "https://tuliobaars.github.io/RockShiny/karaoke/";
      karLink.target = "_blank"; karLink.rel = "noopener";
      karLink.title = isPt ? "Abrir o RockShiny Karaok\u00ea (98 m\u00fasicas) em Portugu\u00eas" : "Open RockShiny Karaoke (98 songs)";
      karLink.style.textDecoration = "none";
      const langLink = h("a", "rss-btn rss-small rss-lang-link", act, isPt ? "EN" : "PT");
      langLink.href = isPt ? "index.html" : "pt.html";
      langLink.title = isPt ? "Switch to English" : "Abrir vers\u00e3o em Portugu\u00eas (BR)";
      langLink.style.textDecoration = "none";
      this.tourBtn = this.btn(act, "Tutorial", "tutorial", () => this.showTab(this.tab === "tutorial" ? "song" : "tutorial"), "Open the Studio Tutorial page (and guided tour)");
      this.tourBtn.classList.add("rss-tour-btn");
      const vol = h("label", "rss-vol", act);
      vol.title = "Volume";
      vol.innerHTML = '<svg viewBox="0 0 24 24"><path d="M4 9h4l5-4v14l-5-4H4zm12.5 3a4.5 4.5 0 0 0-2.5-4v8a4.5 4.5 0 0 0 2.5-4z"/></svg>';
      const vr = h("input", null, vol);
      vr.type = "range"; vr.min = 0; vr.max = 1; vr.step = 0.01; vr.value = this.settings.volume != null ? this.settings.volume : 0.8;
      this.engine.setVolume(+vr.value);
      vr.addEventListener("input", () => { this.engine.setVolume(+vr.value); this.player._apply(); this.saveSettings({ volume: +vr.value }); });
      this.hostEl = h("span", "rss-host", act, "\u2026");
      const main = h("main", "rss-main", el);
      this.pages = {};
      this.pages.song = this.buildSongPage(h("section", "rss-page rss-page-song", main));
      this.pages.parts = this.buildPartsPage(h("section", "rss-page rss-page-parts", main));
      this.pages.inst = this.buildInstPage(h("section", "rss-page rss-page-inst", main));
      this.create = new S.CreatePage(this, h("section", "rss-page rss-page-create", main));
      this.pages.create = this.create;
      this.pages.tutorial = this.buildTutorialPage(h("section", "rss-page rss-page-tutorial", main));
      this.toastEl = h("div", "rss-toast", el);
      this.toastEl.setAttribute("role", "status");
      this.tour = new Tour(this);
      if (S.isPt && S.isPt() && S.installPtDomTranslator) S.installPtDomTranslator(el);
      this.fileInput = h("input", null, el);
      this.fileInput.type = "file"; this.fileInput.hidden = true;
      this.fileInput.accept = "audio/*,.mp3,.m4a,.aac,.wav,.flac,.ogg,.opus,.webm,.json,.mid,.midi";
      this.fileInput.addEventListener("change", () => { const f = this.fileInput.files[0]; this.fileInput.value = ""; if (f) this.openFile(f); });
      // drop a file anywhere
      el.addEventListener("dragover", (e) => { if ([...(e.dataTransfer.types || [])].includes("Files")) { e.preventDefault(); el.classList.add("is-drop"); } });
      el.addEventListener("dragleave", (e) => { if (e.target === el) el.classList.remove("is-drop"); });
      el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("is-drop"); const f = e.dataTransfer.files[0]; if (f) this.openFile(f); });
      this._meterLoop();
    }
    btn(parent, label, icon, fn, title, cls) {
      const b = h("button", "rss-btn" + (cls ? " " + cls : ""), parent);
      b.type = "button";
      b.innerHTML = (ICONS[icon] ? `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[icon]}</svg>` : "") + (label ? `<span>${S.esc(label)}</span>` : "");
      if (title) b.title = title;
      if (!label && title) b.setAttribute("aria-label", title);
      if (fn) b.addEventListener("click", fn);
      return b;
    }
    panel(parent, cls, title, helpKey) {
      const p = h("div", "rss-panel " + (cls || ""), parent);
      const hd = h("div", "rss-panel-head", p);
      h("h3", null, hd, title);
      if (helpKey) this.helpBtn(hd, helpKey);
      return [p, hd];
    }
    helpBtn(parent, key) {
      const b = h("button", "rss-help", parent, "?");
      b.type = "button"; b.dataset.help = key;
      b.setAttribute("aria-label", "Help: " + HELP[key][0]);
      b.addEventListener("click", (e) => { e.stopPropagation(); this.showHelp(b, key); });
      return b;
    }
    showHelp(anchor, key) {
      let pop = this.el.querySelector(".rss-pop");
      if (pop && pop.dataset.key === key) { pop.remove(); return; }
      if (pop) pop.remove();
      pop = h("div", "rss-pop", this.el);
      pop.dataset.key = key;
      pop.setAttribute("role", "dialog");
      h("b", null, pop, HELP[key][0]);
      h("p", null, pop, HELP[key][1]);
      const r = anchor.getBoundingClientRect(), R = this.el.getBoundingClientRect();
      pop.style.left = Math.max(8, Math.min(R.width - 330, r.left - R.left - 150)) + "px";
      pop.style.top = (r.bottom - R.top + 8) + "px";
      const close = (e) => { if (!pop.contains(e.target)) { pop.remove(); document.removeEventListener("pointerdown", close, true); } };
      setTimeout(() => document.addEventListener("pointerdown", close, true), 0);
    }
    toast(text, level, ms) {
      const t = this.toastEl;
      t.textContent = text || "";
      t.className = "rss-toast" + (text ? " is-on is-" + (level || "info") : "");
      clearTimeout(this._toastT);
      if (text) this._toastT = setTimeout(() => { t.className = "rss-toast"; }, ms || 4500);
    }
    showTab(id) {
      if (!this.pages[id]) id = "song";
      this.tab = id;
      this.el.dataset.tab = id;
      for (const [k, t] of Object.entries(this.tabEls)) { t.classList.toggle("is-on", k === id); t.setAttribute("aria-selected", k === id); }
      if (this.tourBtn) this.tourBtn.classList.toggle("is-on", id === "tutorial");
      for (const [k, p] of Object.entries(this.pages)) p.root.classList.toggle("is-on", k === id);
      if (id !== "tutorial") this.saveSettings({ tab: id });
      if (id === "parts") this.prepareStems();
      if (id === "inst" && this._needInstrument) this.loadInstrument();
      if (id === "tutorial") this.updateTutorialStats();
      this.updateLcd();
      requestAnimationFrame(() => this.redraw());
    }
    updateLcd() {
      if (this.tab === "tutorial") {
        this.lcdName.textContent = "Tutorial & Guide";
        this.lcdSub.textContent = "Demucs v4 separation \u00b7 Presets \u00b7 MIDI \u00b7 Create DAW";
      } else if (this.tab === "create" && this.create) {
        const pr = this.create.project;
        this.lcdName.textContent = pr.name || "My song";
        this.lcdSub.textContent = `${pr.tracks.length} track${pr.tracks.length === 1 ? "" : "s"} \u00b7 ${pr.bpm} bpm \u00b7 ${S.Project.length(pr)} bars`;
      } else if (this.tab === "inst" && this.current) {
        this.lcdName.textContent = this.current.name;
        const s = this.current.source || {};
        this.lcdSub.textContent = [this.current.family, this.current.category, s.song ? `from \u201c${s.song}\u201d` : null].filter(Boolean).join(" \u00b7 ");
      } else if (this.song) {
        this.lcdName.textContent = this.song.title;
        this.lcdSub.textContent = [this.song.artist, this.song.genre, this.analysis ? `${this.analysis.lanes.length} components` : "not taken apart yet"].filter(Boolean).join(" \u00b7 ");
      } else { this.lcdName.textContent = "RockShiny Studio"; this.lcdSub.textContent = "Pick a song"; }
    }
    _meterLoop() {
      const step = () => {
        const l = this.engine.level();
        this.meterBar.style.width = Math.min(100, 100 * l) + "%";
        requestAnimationFrame(step);
      };
      requestAnimationFrame(step);
    }
    _hostStatus(st) {
      const can = !!this.host.canDecompose;
      const dm = st && st.demucs;
      const q = st && st.demucs_quality;
      this.hostEl.textContent = can ? (dm ? `Demucs v4 (${q || "on"})` : "Analysis: on") : "Analysis: off";
      this.hostEl.classList.toggle("is-on", can);
      this.hostEl.title = can
        ? (dm ? `Demucs v4 (${q || "ready"}) via ${this.host.label}: your songs are separated into stems, presets, and MIDI.`
           : `Your own songs can be taken apart (${this.host.label}; numpy engine).`)
        : this.host.help || "";
      this.updateSongActions();
    }
    redraw() {
      if (this.tab === "song") this.drawSong();
      if (this.tab === "parts") this.drawParts();
      if (this.tab === "create") { this.create.drawArrangement(); this.create.drawRoll(); }
    }

    // ---- 1 Song ----------------------------------------------------------------------------------------
    buildSongPage(sec) {
      const pg = { root: sec };
      const [lp] = this.panel(sec, "rss-songs", "Songs", "songs");
      pg.list = h("div", "rss-song-list", lp);
      pg.list.setAttribute("role", "listbox");
      const open = this.btn(lp, "Open a song\u2026", "open", () => this.fileInput.click(), "MP3, M4A / AAC, WAV, FLAC, Ogg", "rss-btn-wide is-accent");
      open.dataset.act = "open";
      h("div", "rss-hint", lp, "or drop an audio file anywhere on the page.");
      const [mp, mh] = this.panel(sec, "rss-listen", "Listen", "song");
      pg.title = h("div", "rss-song-title", mp);
      pg.credit = h("div", "rss-song-credit", mp);
      const wrap = h("div", "rss-wave-wrap", mp);
      pg.wave = h("canvas", "rss-wave", wrap);
      pg.waveTime = h("div", "rss-wave-time", wrap);
      const tr = h("div", "rss-transport", mp);
      pg.play = this.btn(tr, "", "play", () => { this.engine.ensure(); this.player.toggle(); }, "Play / pause (Space)", "rss-play");
      this.btn(tr, "", "stop", () => { this.player.pause(); this.player.seek(this.selection ? this.selection[0] : 0); }, "Back to the start", "rss-round");
      pg.time = h("span", "rss-time", tr, "0:00.0 / 0:00.0");
      pg.loop = this.btn(tr, "Loop", "loop", () => this.toggleLoop(), "Repeat the selection", "rss-toggle");
      pg.selInfo = h("span", "rss-sel-info", tr, "");
      const [ap] = this.panel(mp, "rss-song-actions", "Do something with it", "selection");
      const row = h("div", "rss-actions-row", ap);
      pg.decomp = this.btn(row, "Take it apart", "split", () => this.decompose(), "Find the instruments of this song (needs the Python server or the Shiny app)", "is-accent");
      pg.toParts = this.btn(row, "See its components", "parts", () => this.showTab("parts"), "The instruments found in this song");
      pg.makePreset = this.btn(row, "Make a preset from the selection", "spark", () => this.presetFromSelection(), "The selected note becomes an instrument");
      pg.actNote = h("div", "rss-hint", ap, "");
      pg.progress = h("div", "rss-progress", ap);
      pg.progress.innerHTML = "<i></i><span></span>";
      // waveform: click seeks, drag selects
      let down = null;
      const tOf = (e) => { const r = pg.wave.getBoundingClientRect(); return clamp((e.clientX - r.left) / r.width, 0, 1) * (this.player.duration || 0); };
      pg.wave.addEventListener("pointerdown", (e) => { pg.wave.setPointerCapture(e.pointerId); down = tOf(e); this._drag = false; });
      pg.wave.addEventListener("pointermove", (e) => {
        if (down == null) return;
        const t = tOf(e);
        if (Math.abs(t - down) > 0.05 * Math.max(1, this.player.duration / 60)) { this._drag = true; this.setSelection([Math.min(t, down), Math.max(t, down)]); }
      });
      pg.wave.addEventListener("pointerup", (e) => {
        if (down != null && !this._drag) { this.setSelection(null); this.player.seek(tOf(e)); }
        down = null;
      });
      return pg;
    }
    renderSongList() {
      const pg = this.pages.song;
      pg.list.innerHTML = "";
      for (const s of this.songs) {
        const row = h("div", "rss-song-item" + (this.song && this.song.id === s.id ? " is-on" : ""), pg.list);
        row.setAttribute("role", "option"); row.tabIndex = 0; row.dataset.id = s.id;
        const tile = h("button", "rss-song-tile", row);
        tile.type = "button"; tile.dataset.act = "tile";
        tile.innerHTML = `<i>${S.esc((s.title || "?").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase())}</i><span class="rss-tile-play"></span>`;
        tile.style.background = `linear-gradient(135deg, ${S.CATEGORY_COLORS[["Bass", "Lead", "Pad", "Keys", "Voice", "Pluck"][Math.abs(hash(s.id)) % 6]]}, #1a1f2e)`;
        tile.addEventListener("click", (e) => { e.stopPropagation(); this.tilePlay(s.id); });
        const meta = h("span", "rss-song-meta", row);
        h("b", null, meta, s.title);
        h("span", null, meta, [s.artist, s.genre, s.duration ? S.fmtTime(s.duration).replace(/\.\d$/, "") : null].filter(Boolean).join(" \u00b7 "));
        const isDjDemo = !!(S.DJ_DEMOS && S.DJ_DEMOS[s.id]);
        if (isDjDemo && (s.analysis || s.analysisData)) {
          const djb = h("button", "rss-badge rss-badge-dj", row, "DJ Demo");
          djb.type = "button";
          djb.title = "Open straight in DJ Mode with the interactive DJ Highway";
          djb.addEventListener("click", (e) => { e.stopPropagation(); this.openSongInDjMode(s.id); });
        }
        const badge = h("span", "rss-badge" + (s.analysis || s.analysisData ? " is-on" : ""), row, s.analysis || s.analysisData ? "taken apart" : s.local ? "yours" : "");
        if (!badge.textContent) badge.remove();
        row.addEventListener("click", () => this.openSong(s.id));
        row.addEventListener("keydown", (e) => { if (e.key === "Enter") this.openSong(s.id); });
      }
      if (!this.songs.length) h("div", "rss-empty", pg.list, "No songs yet: open one.");
      this.updateSongTiles();
    }
    /** A song's square: play it (opening it first), or pause it. */
    async tilePlay(id) {
      this.engine.ensure();
      if (this.song && this.song.id === id) { this.player.toggle(); return; }
      await this.openSong(id, true);
      this.player.play();
    }
    /** Open a song straight into Components -> DJ Mode with the DJ Highway ready. */
    async openSongInDjMode(id) {
      this.engine.ensure();
      this.saveSettings({ toured: true });
      if (this.tour && this.tour.stop) this.tour.stop();
      await this.openSong(id, true);
      this.showTab("parts");
      this.toggleDjMode(true);
      await this.prepareStems();
      this.listenAllLanes();
      this.updateDjDeck();
      if (!this.player.playing) this.player.play();
    }
    updateSongTiles() {
      const pg = this.pages.song;
      if (!pg) return;
      for (const row of pg.list.querySelectorAll(".rss-song-item")) {
        const on = !!(this.song && this.song.id === row.dataset.id && this.player.playing);
        const t = row.querySelector(".rss-tile-play");
        if (!t) continue;
        row.classList.toggle("is-playing", on);
        t.innerHTML = `<svg viewBox="0 0 24 24">${on ? ICONS.pause : ICONS.play}</svg>`;
        row.querySelector(".rss-song-tile").setAttribute("aria-label", (on ? "Pause " : "Play ") + (this.songs.find((x) => x.id === row.dataset.id) || {}).title);
      }
    }
    async openSong(id, quiet) {
      const s = this.songs.find((x) => x.id === id);
      if (!s) return false;
      this.song = s; this.analysis = null; this.selection = null; this.peaks = s.peaks || null; this.laneSwap = {};
      this.player.load(s, null);
      this.renderSongList();
      this.saveSettings({ song: s.id });
      this.updateSongPage();
      try {
        const a = await S.analysisOf(s);
        if (this.song !== s) return true;
        if (a) {
          this.analysis = a;
          this.peaks = a.peaks || this.peaks;
          this.player.load(s, a);
          this.addSongPresets(a, s);
        }
      } catch (e) { this.toast(`Could not load the components of ${s.title}: ${e.message}`, "error"); }
      if (!this.peaks && s.file instanceof Blob) this.decodeLocal(s);
      this.updateSongPage();
      this.renderParts();
      if (this.tab === "parts") this.prepareStems();
      this.updateLcd();
      if (!quiet) this.toast(`${s.title}${this.analysis ? ` \u2014 ${this.analysis.lanes.length} components` : ""}`, "info", 2000);
      return true;
    }
    /** A local file: decoded in the browser (waveform, presets of a selection). */
    async decodeLocal(s) {
      try {
        const ctx = this.engine.ensure();
        const buf = await ctx.decodeAudioData(await s.file.arrayBuffer());
        s.buffer = buf; s.duration = buf.duration;
        s.peaks = S.peaksOf(buf);
        if (this.song === s) { this.peaks = s.peaks; this.updateSongPage(); }
      } catch (e) { this.toast(`This browser cannot decode ${s.title}: ${e.message}`, "error"); }
    }
    openFile(f) {
      if (/\.json$/i.test(f.name)) { this.importPackFile(f); return; }
      if (/\.(mid|midi)$/i.test(f.name) || /^audio\/(x-)?midi$/i.test(f.type)) {
        this.showTab("create");
        this.create.importMidiFile(f);
        return;
      }
      if (!/^audio\//.test(f.type) && !/\.(mp3|m4a|aac|wav|wave|flac|ogg|oga|opus|webm|aif|aiff)$/i.test(f.name)) {
        this.toast(`${f.name}: not an audio file (MP3, M4A, WAV, FLAC, Ogg), MIDI (.mid), nor a preset pack.`, "error");
        return;
      }
      const title = f.name.replace(/\.[^.]+$/, "").replace(/[-_]+/g, " ").replace(/\s+/g, " ").trim();
      const s = { id: "local-" + Date.now().toString(36), title, artist: "", genre: "", local: true, file: f, url: URL.createObjectURL(f), name: f.name };
      this.songs.push(s);
      this.showTab("song");
      this.openSong(s.id);
    }
    updateSongPage() {
      const pg = this.pages.song, s = this.song;
      pg.title.textContent = s ? s.title : "No song";
      pg.credit.innerHTML = s ? S.esc([s.artist, s.genre, s.license].filter(Boolean).join(" \u00b7 ")) +
        (s.source ? ` \u00b7 <a href="${S.esc(s.source)}" target="_blank" rel="noopener">source</a>` : "") : "";
      this.updateSongActions();
      this.drawSong();
    }
    updateSongActions() {
      const pg = this.pages.song, s = this.song;
      if (!pg || !s) return;
      const has = !!this.analysis;
      pg.decomp.style.display = has ? "none" : "";
      pg.decomp.disabled = !this.host.canDecompose;
      pg.toParts.style.display = has ? "" : "none";
      pg.makePreset.disabled = !this.selection;
      pg.actNote.textContent = has ? `Taken apart: ${this.analysis.lanes.map((l) => l.name).join(", ")}.`
        : this.host.canDecompose ? "Find its bass, chords, lead, drums\u2026 (about a minute)."
        : "Taking a song apart needs Python: run python3 -m rockshiny_studio (or the Shiny app). A selection still becomes a preset here.";
      pg.selInfo.textContent = this.selection ? `selected ${S.fmtTime(this.selection[0])} \u2013 ${S.fmtTime(this.selection[1])}` : "";
      pg.loop.classList.toggle("is-on", !!this.player.loop);
    }
    setSelection(sel) {
      this.selection = sel && sel[1] - sel[0] > 0.02 ? sel : null;
      if (this.player.loop) this.player.setLoop(this.selection);
      this.updateSongActions();
      this.drawSong();
    }
    toggleLoop() {
      if (!this.selection) { this.toast("Select a part of the waveform first (drag across it).", "info"); return; }
      this.player.setLoop(this.player.loop ? null : this.selection);
      this.updateSongActions();
    }
    drawSong() {
      const pg = this.pages.song;
      if (!pg || !this.song) return;
      S.drawWave(pg.wave, this.peaks, { duration: this.player.duration || this.song.duration || 1, time: this.player.time,
                                         selection: this.selection, empty: this.song.file ? "Reading the song\u2026" : "No waveform" });
      pg.time.textContent = `${S.fmtTime(this.player.time)} / ${S.fmtTime(this.player.duration)}`;
    }
    /** The song's audio as a File (a song of the library: fetched -- not from disk, file://). */
    async songFile(s) {
      if (s.file instanceof Blob) return s.file;
      const b = s._bytes || (s._bytes = await S.songBytes(s));
      return new File([b], (s.name || s.file || s.url || s.id + ".mp3").split("/").pop().replace(/\.js$/, ".mp3"), { type: "audio/mpeg" });
    }
    async decompose() {
      const s = this.song;
      if (!s || !this.host.canDecompose) return;
      const pg = this.pages.song;
      pg.decomp.disabled = true;
      pg.progress.classList.add("is-on");
      const say = (txt, frac) => { pg.progress.querySelector("span").textContent = txt; pg.progress.querySelector("i").style.width = frac != null ? (100 * frac) + "%" : ""; };
      say("Sending the song\u2026", 0.02);
      try {
        const res = await this.host.decompose(await this.songFile(s), say, s.id);
        if (res.song && res.song.id && res.song.id !== s.id) s.id = res.song.id;      // (the analysis names the song by its id)
        s.analysis = res.analysis; s.analysisData = res.analysisData || null;
        if (res.song && res.song.url) s.url = res.song.url;
        if (res.presets) res.presets.forEach((p) => { if (!this.presets.find((q) => q.id === p.id)) this.presets.push(Object.assign(p, { _builtIn: true })); });
        if (res.riffs && S.addRiffs) S.addRiffs(res.riffs);
        say("Done.", 1);
        await this.openSong(s.id, true);
        this.renderLibrary();
        this.toast(`${s.title}: ${this.analysis ? this.analysis.lanes.length : 0} components found.`, "ok");
        this.showTab("parts");
      } catch (e) {
        this.toast(`Could not take ${s.title} apart: ${e.message}`, "error", 8000);
      } finally {
        pg.progress.classList.remove("is-on");
        this.updateSongActions();
      }
    }
    /** The selection -> a preset (the server makes it from the full-quality audio; else the browser). */
    async presetFromSelection() {
      const s = this.song, sel = this.selection;
      if (!s || !sel) return;
      try {
        let buf = s.buffer || (this.player.song === s && this.player.buf ? this.player.buf.original : null);
        if (!buf) {
          const ctx = this.engine.ensure();
          const bytes = await (await this.songFile(s)).arrayBuffer();
          buf = s.buffer = await ctx.decodeAudioData(bytes);
        }
        const sr = buf.sampleRate, a = Math.floor(sel[0] * sr), b = Math.min(buf.length, Math.floor(sel[1] * sr));
        const x = new Float32Array(b - a);
        for (let c = 0; c < buf.numberOfChannels; c++) { const d = buf.getChannelData(c); for (let i = 0; i < x.length; i++) x[i] += d[a + i] / buf.numberOfChannels; }
        const p = S.presetFromSelection(x, sr, { source: s.title, start: sel[0], end: sel[1] });
        await this.saveToLibrary(p, null, true);
        this.showTab("inst");
        this.select(p.id);
        this.toast(`${p.name}: a preset made of ${(sel[1] - sel[0]).toFixed(2)} s of ${s.title}, in \u201c${this.libs[0].name}\u201d.`, "ok", 6000);
      } catch (e) {
        this.toast(/fetch|Failed/.test(e.message) ? "The page was opened from disk: the browser will not read the song's file. Open it with \u201cOpen a song\u201d (or run python3 server.py)."
          : `Could not make a preset: ${e.message}`, "error", 9000);
      }
    }
    /** A song taken apart elsewhere (the Shiny sidebar): listed, its presets added, opened. */
    addDecomposed(res) {
      const sg = res.song || {};
      let s = this.songs.find((x) => x.id === sg.id);
      if (!s) { s = { id: sg.id, title: sg.title || "Song", artist: "", genre: "", local: true }; this.songs.push(s); }
      Object.assign(s, { url: sg.url || s.url, analysis: res.analysis, duration: sg.duration || s.duration });
      (res.presets || []).forEach((p) => { if (!this.presets.find((q) => q.id === p.id)) this.presets.push(Object.assign(p, { _builtIn: true })); });
      if (res.riffs && S.addRiffs) S.addRiffs(res.riffs);
      this.renderLibrary();
      this.showTab("parts");
      return this.openSong(s.id);
    }
    addSongPresets(a, s) {
      // presets of a song's lanes that are not in the catalogue yet (a song taken apart just now)
      for (const ln of a.lanes || []) if (ln.presetData && !this.presets.find((p) => p.id === ln.presetData.id)) this.presets.push(Object.assign(ln.presetData, { _builtIn: true }));
    }

    // ---- 2 Components ----------------------------------------------------------------------------------
    buildPartsPage(sec) {
      const pg = { root: sec };
      const [mp, mh] = this.panel(sec, "rss-mixer", "Components", "parts");
      pg.head = h("div", "rss-parts-head", mp);
      const tr = h("div", "rss-transport", pg.head);
      pg.play = this.btn(tr, "", "play", () => { this.engine.ensure(); this.player.toggle(); }, "Play / pause (Space)", "rss-play");
      pg.time = h("span", "rss-time", tr, "");
      pg.songName = h("span", "rss-parts-song", tr, "");
      pg.abOrig = this.btn(tr, "Original", "wave", () => this.listenOriginal(), "The song as recorded (every lane muted)", "rss-small rss-ab");
      pg.abAll = this.btn(tr, "All components", "parts", () => this.listenAllLanes(), "Every lane together, the original muted: they add up to the song", "rss-small rss-ab");
      pg.djBtn = this.btn(tr, "DJ Mode", "spark", () => this.toggleDjMode(), "Live DJ performance deck: DJ Highway (24 styles), mnemonic keys + O (Other), macros, filter, tempo, key lock & pitch", "rss-small rss-dj-btn");
      pg.exportMidi = this.btn(tr, "Export MIDI", "midi", () => this.exportAnalysisMidi(), "Download all separated instrument lanes as a Standard MIDI File (.mid)", "rss-small");
      pg.toCreate = this.btn(tr, "Send to Create", "create", () => this.sendAnalysisToCreate(), "Open the separated lanes as editable MIDI tracks in Create", "rss-small");
      pg.stemState = h("span", "rss-stem-state", tr, "");
      pg.rulerWrap = h("div", "rss-lane rss-ruler-row", mp);
      h("div", "rss-lane-strip", pg.rulerWrap, "");
      pg.ruler = h("canvas", "rss-ruler", pg.rulerWrap);
      pg.lanes = h("div", "rss-lanes", mp);
      pg.djDeck = h("div", "rss-dj-deck", mp);
      pg.empty = h("div", "rss-empty", mp, "");
      const [dp] = this.panel(sec, "rss-lane-info", "This component", "lane");
      pg.info = h("div", "rss-lane-detail", dp);
      // click on the ruler: seek
      pg.ruler.addEventListener("pointerdown", (e) => { const r = pg.ruler.getBoundingClientRect(); this.player.seek(((e.clientX - r.left) / r.width) * (this.player.duration || 0)); });
      return pg;
    }
    renderParts() {
      const pg = this.pages.parts, a = this.analysis;
      pg.lanes.innerHTML = "";
      pg.songName.textContent = this.song ? this.song.title : "";
      pg.empty.textContent = !this.song ? "Pick a song first (step 1)." : !a ? "This song has not been taken apart yet: \u201cTake it apart\u201d in step 1."
        : !a.lanes.length ? "No instrument stood out in this recording (a lane needs a few notes, or a drum that repeats). For one note, select it on the waveform in step 1 and make it a preset." : "";
      pg.empty.style.display = pg.empty.textContent ? "" : "none";
      pg.rulerWrap.style.display = a ? "" : "none";
      this.laneEls = new Map();
      if (!a) { pg.info.innerHTML = ""; return; }
      const rows = [{ id: "original", name: "Original", kind: "mix", category: "the recording", color: "#e8eaf1" }].concat(a.lanes);
      for (const ln of rows) {
        const row = h("div", "rss-lane" + (ln.id === "original" ? " is-original" : ""), pg.lanes);
        row.dataset.lane = ln.id;
        const strip = h("div", "rss-lane-strip", row);
        strip.style.setProperty("--lc", ln.color);
        const nm = h("div", "rss-lane-name", strip);
        h("b", null, nm, ln.name);
        const n = ln.notes ? (ln.notes.t || []).length : 0;
        h("span", null, nm, ln.id === "original" ? "the whole mix" : ln.residual ? "the rest of the song"
          : ln.kind === "audio" ? `${ln.category} \u00b7 audio` : `${ln.category} \u00b7 ${n} ${ln.kind === "hits" ? "hits" : "notes"}` +
          (ln.range ? ` \u00b7 ${S.noteName(ln.range[0])}\u2013${S.noteName(ln.range[1])}` : ""));
        const btns = h("div", "rss-lane-btns", strip);
        const solo = h("button", "rss-ms", btns, "S"); solo.type = "button"; solo.title = "Solo: hear only this"; solo.dataset.act = "solo";
        const mute = h("button", "rss-ms", btns, "M"); mute.type = "button"; mute.title = "Mute"; mute.dataset.act = "mute";
        solo.addEventListener("click", (e) => { e.stopPropagation(); this.toggleSolo(ln.id); });
        mute.addEventListener("click", (e) => { e.stopPropagation(); this.toggleMute(ln.id); });
        let byp = null;
        if (ln.id !== "original" && ln.preset) {
          byp = h("button", "rss-ms rss-bypreset", btns, "\u266a"); byp.type = "button"; byp.dataset.act = "preset";
          byp.title = "Play this lane with its preset instead of the recording";
          byp.addEventListener("click", (e) => { e.stopPropagation(); this.toggleByPreset(ln.id); });
        }
        const vol = h("input", "rss-lane-vol", strip);
        vol.type = "range"; vol.min = 0; vol.max = 1; vol.step = 0.01; vol.value = 1; vol.title = "Volume";
        vol.addEventListener("input", () => this.player.setLane(ln.id, { volume: +vol.value }));
        vol.addEventListener("click", (e) => e.stopPropagation());
        const cv = h("canvas", "rss-lane-canvas", row);
        row.addEventListener("click", () => this.selectLane(ln.id));
        cv.addEventListener("dblclick", (e) => { const r = cv.getBoundingClientRect(); this.player.seek(((e.clientX - r.left) / r.width) * (this.player.duration || 0)); });
        this.laneEls.set(ln.id, { row, cv, solo, mute, byp, lane: ln });
      }
      this.updateMixer();
      this.selectLane(this.laneSel && a.lanes.find((l) => l.id === this.laneSel) ? this.laneSel : (a.lanes[0] || {}).id);
      this.renderDjDeck();
      this.updateStemState();
      this.drawParts();
    }
    toggleDjMode(on) {
      this.djMode = on == null ? !this.djMode : !!on;
      const pg = this.pages.parts;
      if (!pg) return;
      pg.root.classList.toggle("is-dj", this.djMode);
      pg.djBtn.classList.toggle("is-on", this.djMode);
      if (this.djMode && this.analysis) {
        this.engine.ensure();
        this.prepareStems();
        const P = this.player;
        const origOnly = P._audible(P.mix.original) && [...P.lanes.values()].every((l) => !P._audible(l));
        if (origOnly) this.listenAllLanes();
        this.renderDjDeck();
        this.drawParts();
      }
      requestAnimationFrame(() => this.redraw());
    }
    setDjStyle(styleId) {
      this.djStyle = styleId || "signature";
      this.djDemo = S.djDemoFor ? S.djDemoFor(this.song, this.analysis, this.djStyle) : null;
      this.djHits = new Map();
      this.djAutoDone = new Set();
      this.djStreak = 0;
      this.djLastTime = this.player ? this.player.time : 0;
      if (this.djEls && this.djEls.styleSel) this.djEls.styleSel.value = this.djStyle;
      if (this.djEls && this.djEls.styleDesc && this.djDemo) this.djEls.styleDesc.textContent = this.djDemo.styleDesc || "";
      this.updateDjDeck();
      this.drawParts();
    }
    shuffleDjStyle() {
      const list = S.DJ_STYLES || [];
      if (list.length < 2) return;
      const others = list.filter((s) => s.id !== this.djStyle);
      const pick = others[Math.floor(Math.random() * others.length)];
      this.setDjStyle(pick.id);
      this.toast(`DJ Style: ${pick.name} (${pick.group})`, "info", 2400);
    }
    toggleDjAuto(on) {
      this.djAuto = on == null ? !this.djAuto : !!on;
      if (this.djAuto) {
        this.djAutoDone = new Set();
        const t = this.player ? this.player.time : 0;
        if (this.djDemo) {
          this.djDemo.cues.forEach((c, i) => { if (c.t < t - 0.2) this.djAutoDone.add(i); });
        }
      }
      if (this.djEls && this.djEls.autoBtn) {
        this.djEls.autoBtn.classList.toggle("is-on", this.djAuto);
        this.djEls.autoBtn.innerHTML = this.djAuto ? "\u26a1 Auto-DJ: ON <kbd>F</kbd>" : "Play Along <kbd>F</kbd>";
      }
      this.toast(this.djAuto ? "Auto-DJ ON: watch & hear the routine live!" : "Play Along mode: hit the keys on the DJ Highway!", "info", 2200);
    }
    jumpNextDjCue() {
      if (!this.djDemo || !this.djDemo.cues.length) return;
      const t = this.player.time;
      const next = this.djDemo.cues.find((c) => c.t > t + 0.6) || this.djDemo.cues[0];
      const target = Math.max(0, next.t - 2.2);
      this.engine.ensure();
      this.player.seek(target);
      if (!this.player.playing) this.player.play();
    }
    _recordDjAction(kind, detail) {
      if (!this.djMode || !this.djDemo || !this.djDemo.cues.length || this.djAuto) return;
      const t = this.player.time;
      const cues = this.djDemo.cues;
      for (let i = 0; i < cues.length; i++) {
        if (this.djHits.has(i)) continue;
        const c = cues[i];
        if (t < c.t - 2.0 || t > c.t + 2.6) continue;
        let match = false;
        if ((c.kind === "mute" || c.kind === "unmute") && kind === "lane" && detail === c.lane) match = true;
        else if (c.kind === "macro" && kind === "macro" && detail === c.macro) match = true;
        else if (c.kind === "drop" && ((kind === "macro" && detail === "all") || (kind === "filter" && Math.abs(detail || 0) < 0.08))) match = true;
        else if (c.kind === "filter" && kind === "filter") {
          if (c.filter < -0.05 && detail < -0.1) match = true;
          else if (c.filter > 0.05 && detail > 0.1) match = true;
          else if (Math.abs(c.filter || 0) <= 0.05 && Math.abs(detail || 0) < 0.08) match = true;
        } else if (c.kind === "tempo" && (kind === "tempo" || kind === "keylock")) match = true;
        else if (c.kind === "pitch" && kind === "pitch") match = true;
        else if (c.kind === "loop" && kind === "loop") match = true;
        else if (c.kind === "cue" && kind === "cue") match = true;
        if (match) {
          this.djHits.set(i, "hit");
          this.djStreak = (this.djStreak || 0) + 1;
          this.djFlashUntil = performance.now() + 700;
          this._updateDjDemoHud(t);
          break;
        }
      }
    }
    _executeDjCue(c, idx) {
      if (!c || !this.analysis) return;
      const P = this.player;
      if (c.kind === "mute" && c.lane && P.lanes.has(c.lane)) {
        P.soloOnly(null);
        P.setLane("original", { mute: true });
        P.setLane(c.lane, { mute: true, byPreset: false });
      } else if (c.kind === "unmute" && c.lane && P.lanes.has(c.lane)) {
        P.soloOnly(null);
        P.setLane("original", { mute: true });
        P.setLane(c.lane, { mute: false, byPreset: false });
      } else if (c.kind === "macro" && c.macro) {
        this.djMacro(c.macro, true);
      } else if (c.kind === "drop") {
        this.djMacro(c.macro || "all", true);
        if (c.filter != null) P.setFilter(c.filter);
      } else if (c.kind === "filter" && c.filter != null) {
        P.setFilter(c.filter);
      } else if (c.kind === "tempo") {
        if (c.keyLock != null) P.setKeyLock(c.keyLock);
        if (c.rate != null) P.setRate(c.rate);
      } else if (c.kind === "pitch" && c.pitch != null) {
        P.setPitch(c.pitch);
      } else if (c.kind === "loop") {
        P.setBeatLoop(c.loopBars || 0);
      } else if (c.kind === "cue" && c.cueIdx != null) {
        if (P.cues[c.cueIdx] == null) P.triggerCue(c.cueIdx);
      }
      this.djHits.set(idx, "auto");
      this.updateMixer();
      this.updateDjDeck();
    }
    _tickDjDemo(t) {
      if (!this.djMode || !this.djDemo) return;
      if (this.djLastTime != null && t < this.djLastTime - 0.8) {
        // User sought backwards: re-arm cues after the new seek time
        this.djDemo.cues.forEach((c, i) => {
          if (c.t >= t - 0.1) { this.djAutoDone.delete(i); this.djHits.delete(i); }
        });
      }
      this.djLastTime = t;
      if (this.djAuto && this.player.playing) {
        const cues = this.djDemo.cues;
        for (let i = 0; i < cues.length; i++) {
          const c = cues[i];
          if (!this.djAutoDone.has(i) && t >= c.t && t < c.t + 1.5) {
            this.djAutoDone.add(i);
            this._executeDjCue(c, i);
          }
        }
      }
      this._updateDjDemoHud(t);
    }
    _updateDjDemoHud(t) {
      const d = this.djEls;
      if (!d || !this.djDemo || !d.promptBox) return;
      const cues = this.djDemo.cues || [];
      let cur = null, curIdx = -1, next = null;
      for (let i = 0; i < cues.length; i++) {
        const c = cues[i];
        if (t >= c.t - 2.4 && t <= (c.end ? Math.max(c.t + 2.0, c.end) : c.t + 2.2)) {
          cur = c; curIdx = i;
        }
        if (!next && c.t > t + 0.15 && i !== curIdx) next = c;
      }
      if (!cur) {
        cur = cues.find((c) => c.t > t) || cues[cues.length - 1] || null;
        curIdx = cur ? cues.indexOf(cur) : -1;
        next = (curIdx >= 0 && curIdx + 1 < cues.length) ? cues[curIdx + 1] : null;
      }

      // Highlight active target pad / macro / control
      for (const [, el] of d.strips) el.pad.classList.remove("is-cue-target");
      for (const [, b] of Object.entries(d.macroBtns)) b.classList.remove("is-cue-target");
      [d.fBox, d.tBox, d.pBox, d.lBox, d.cBox].forEach((b) => b && b.classList.remove("is-cue-target"));

      const hitState = curIdx >= 0 ? this.djHits.get(curIdx) : null;
      const dt = cur ? cur.t - t : 99;
      const isNow = cur && dt <= 0.65 && dt >= -1.8;
      const isSoon = cur && dt > 0.65 && dt <= 3.0;

      if (cur && (isNow || isSoon)) {
        if ((cur.kind === "mute" || cur.kind === "unmute") && cur.lane && d.strips.has(cur.lane)) {
          d.strips.get(cur.lane).pad.classList.add("is-cue-target");
        } else if ((cur.kind === "macro" || cur.kind === "drop") && d.macroBtns[cur.macro || "all"]) {
          d.macroBtns[cur.macro || "all"].classList.add("is-cue-target");
          if (cur.filter != null && d.fBox) d.fBox.classList.add("is-cue-target");
        } else if (cur.kind === "filter" && d.fBox) d.fBox.classList.add("is-cue-target");
        else if (cur.kind === "tempo" && d.tBox) d.tBox.classList.add("is-cue-target");
        else if (cur.kind === "pitch" && d.pBox) d.pBox.classList.add("is-cue-target");
        else if (cur.kind === "loop" && d.lBox) d.lBox.classList.add("is-cue-target");
        else if (cur.kind === "cue" && d.cBox) d.cBox.classList.add("is-cue-target");
      }

      const col = hitState === "hit" ? "#46c878" : hitState === "auto" ? "#45d4ff" : ((cur && cur.color) || "#f5a524");
      d.promptBox.style.setProperty("--pc", col);
      d.promptBox.classList.toggle("is-now", !!(isNow && !hitState));
      d.promptBox.classList.toggle("is-hit", hitState === "hit" || (this.djFlashUntil && performance.now() < this.djFlashUntil));

      if (cur) {
        d.promptKey.textContent = cur.key || "0";
        let status = dt > 0.65 ? `IN ${dt.toFixed(1)}s` : "NOW!";
        if (hitState === "hit") status = "\u2713 HIT!";
        else if (hitState === "auto") status = "\u26a1 AUTO-DJ";
        d.promptTag.textContent = `${status} \u00b7 ${cur.badge}`;
        d.promptText.textContent = cur.text;
        const pct = dt > 0 ? clamp(1 - dt / 4.0, 0.04, 1) : 1;
        d.promptBar.style.width = Math.round(pct * 100) + "%";
      } else {
        d.promptKey.textContent = "\u266b";
        d.promptTag.textContent = "FREESTYLE";
        d.promptText.textContent = "Mix freely with stem keys, O (Other), macros, filter [, ], \\, tempo & pitch!";
        d.promptBar.style.width = "100%";
      }

      const lyric = S.djLyricAt ? S.djLyricAt(this.djDemo, t) : "";
      d.promptLyric.textContent = lyric ? `\u266a \u201c${lyric}\u201d` : (this.djDemo.styleDesc || "");

      if (next) {
        const ndt = Math.max(0, next.t - t);
        d.promptNext.innerHTML = `<small>NEXT IN ${ndt.toFixed(1)}s</small><b><kbd>${S.esc(next.key || "?")}</kbd> ${S.esc(next.badge)}</b>`;
      } else {
        d.promptNext.innerHTML = `<small>FINALE</small><b>Ride the outro!</b>`;
      }

      const hitCount = [...this.djHits.values()].filter((v) => v === "hit").length;
      const autoCount = [...this.djHits.values()].filter((v) => v === "auto").length;
      d.scoreEl.textContent = this.djAuto
        ? `\u26a1 Auto ${autoCount}/${cues.length}`
        : `Hits ${hitCount}/${cues.length} \u00b7 \u00d7${this.djStreak || 0}`;
    }
    djMacro(kind, silentDemo) {
      if (!this.analysis) return;
      const P = this.player;
      const isDrum = (l) => l.lane.kind === "hits" || ["kick", "snare", "hat", "percussion"].includes(l.lane.id);
      const isVocal = (l) => l.lane.id === "vocals" || l.lane.category === "Voice";
      this.engine.ensure();
      this.prepareStems();
      P.soloOnly(null);
      P.setLane("original", { mute: true });
      if (kind === "all") {
        for (const id of P.lanes.keys()) P.setLane(id, { mute: false, byPreset: false });
      } else if (kind === "instrumental") {
        for (const [id, l] of P.lanes) P.setLane(id, { mute: isVocal(l), byPreset: false });
      } else if (kind === "acapella") {
        const hasV = [...P.lanes.values()].some(isVocal);
        if (!hasV) { this.toast("This song has no separate vocals lane.", "info", 2500); return; }
        for (const [id, l] of P.lanes) P.setLane(id, { mute: !isVocal(l), byPreset: false });
      } else if (kind === "drums") {
        const hasD = [...P.lanes.values()].some(isDrum);
        if (!hasD) { this.toast("This song has no separate drum lanes.", "info", 2500); return; }
        for (const [id, l] of P.lanes) P.setLane(id, { mute: !isDrum(l), byPreset: false });
      } else if (kind === "nodrums") {
        for (const [id, l] of P.lanes) P.setLane(id, { mute: isDrum(l), byPreset: false });
      }
      if (!silentDemo) this._recordDjAction("macro", kind);
      this.updateMixer();
      this.updateDjDeck();
    }
    djTogglePad(idx, solo) {
      const a = this.analysis;
      if (!a || !a.lanes[idx]) return;
      const id = a.lanes[idx].id;
      this.engine.ensure();
      this.prepareStems();
      if (solo) { this.toggleSolo(id); }
      else {
        if (this.player._soloing()) {
          this.player.soloOnly(null);
          this.player.setLane("original", { mute: true });
          for (const [k] of this.player.lanes) this.player.setLane(k, { mute: k === id });
        } else if (this.player._audible(this.player.mix.original)) {
          this.player.setLane("original", { mute: true });
          for (const [k] of this.player.lanes) this.player.setLane(k, { mute: k === id });
        } else {
          this.toggleMute(id);
        }
      }
      this._recordDjAction("lane", id);
      this.updateMixer();
      this.updateDjDeck();
    }
    renderDjDeck() {
      const pg = this.pages.parts, a = this.analysis;
      if (!pg || !pg.djDeck) return;
      pg.djDeck.innerHTML = "";
      this.djEls = null;
      if (!a || !a.lanes.length) return;
      const deck = pg.djDeck;

      this.djKeyMap = S.djKeysFor ? S.djKeysFor(a.lanes) : { byLaneId: new Map(), byCode: new Map() };
      this.djStyle = this.djStyle || "signature";
      this.djDemo = S.djDemoFor ? S.djDemoFor(this.song, a, this.djStyle) : null;
      this.djHits = new Map();
      this.djAutoDone = new Set();
      this.djStreak = 0;
      this.djLastTime = this.player ? this.player.time : 0;

      // ---- 1. DJ Highway & Instruction Rectangle ----------------------------------------------------
      const demoWrap = h("div", "rss-dj-demo", deck);
      const demoBar = h("div", "rss-dj-demo-bar", demoWrap);
      h("span", "rss-dj-label rss-dj-highway-tag", demoBar, "DJ HIGHWAY");

      const styleSel = h("select", "rss-dj-select", demoBar);
      styleSel.setAttribute("aria-label", "DJ Style or Approach");
      const groups = new Map();
      (S.DJ_STYLES || []).forEach((st) => {
        if (!groups.has(st.group)) groups.set(st.group, []);
        groups.get(st.group).push(st);
      });
      for (const [grp, items] of groups) {
        const og = h("optgroup", null, styleSel);
        og.label = grp;
        items.forEach((st, idx) => {
          const opt = h("option", null, og, `${st.name}`);
          opt.value = st.id;
          if (st.id === this.djStyle) opt.selected = true;
        });
      }
      styleSel.addEventListener("change", () => this.setDjStyle(styleSel.value));

      const shufBtn = h("button", "rss-dj-mini rss-dj-shuf", demoBar, "Shuffle");
      shufBtn.type = "button"; shufBtn.title = "Pick a random DJ style from the 24 approaches";
      shufBtn.addEventListener("click", () => this.shuffleDjStyle());

      // Featured DJ Demo song switcher (shows any featured tracks available in the loaded catalog)
      const featuredAvail = (this.songs || []).filter((s) => S.DJ_DEMOS && S.DJ_DEMOS[s.id]);
      if (featuredAvail.length) {
        const songSel = h("select", "rss-dj-select rss-dj-songsel", demoBar);
        songSel.setAttribute("aria-label", "Featured DJ Demo Song");
        const curIsFeat = this.song && S.DJ_DEMOS && S.DJ_DEMOS[this.song.id];
        if (!curIsFeat) {
          const curOpt = h("option", null, songSel, `Song: ${(this.song && this.song.title) || "Current"}`);
          curOpt.value = ""; curOpt.selected = true;
        }
        featuredAvail.forEach((s) => {
          const opt = h("option", null, songSel, `DJ Demo: ${s.title}`);
          opt.value = s.id;
          if (this.song && this.song.id === s.id) opt.selected = true;
        });
        songSel.addEventListener("change", () => { if (songSel.value) this.openSongInDjMode(songSel.value); });
      }

      const autoBtn = h("button", "rss-dj-mini rss-dj-auto" + (this.djAuto ? " is-on" : ""), demoBar);
      autoBtn.type = "button";
      autoBtn.innerHTML = this.djAuto ? "\u26a1 Auto-DJ: ON <kbd>F</kbd>" : "Play Along <kbd>F</kbd>";
      autoBtn.title = "Toggle Play Along (you hit the keys) vs Auto-DJ (watch & hear the routine live)";
      autoBtn.addEventListener("click", () => this.toggleDjAuto());

      const nextBtn = h("button", "rss-dj-mini", demoBar, "Next Cue \u23ed");
      nextBtn.type = "button"; nextBtn.title = "Jump straight to 2 seconds before the next DJ cue";
      nextBtn.addEventListener("click", () => this.jumpNextDjCue());

      const scoreEl = h("span", "rss-dj-score", demoBar, "Hits 0/0 \u00b7 \u00d70");

      // Big Active Instruction Rectangle
      const promptBox = h("div", "rss-dj-prompt", demoWrap);
      const promptKey = h("div", "rss-dj-prompt-key", promptBox, "0");
      const promptMid = h("div", "rss-dj-prompt-mid", promptBox);
      const promptTag = h("div", "rss-dj-prompt-tag", promptMid, "GET READY");
      const promptText = h("div", "rss-dj-prompt-text", promptMid, "Press Space to start the DJ Demo!");
      const promptLyric = h("div", "rss-dj-prompt-lyric", promptMid, "");
      const promptNext = h("div", "rss-dj-prompt-next", promptBox);
      const promptBarWrap = h("div", "rss-dj-prompt-bar", promptBox);
      const promptBar = h("i", null, promptBarWrap);

      // Scrolling DJ Highway Canvas
      const hwWrap = h("div", "rss-dj-highway-wrap", demoWrap);
      const djHighway = h("canvas", "rss-dj-highway", hwWrap);
      djHighway.title = "DJ Cue Highway — cues scroll toward the golden NOW line";

      // ---- 2. Waveform Overview ---------------------------------------------------------------------
      const waveWrap = h("div", "rss-dj-wave-wrap", deck);
      const djWave = h("canvas", "rss-dj-wave", waveWrap);
      djWave.addEventListener("pointerdown", (e) => {
        const r = djWave.getBoundingClientRect();
        this.player.seek(((e.clientX - r.left) / r.width) * (this.player.duration || 0));
      });

      // ---- 3. Macros Bar (with dedicated keyboard shortcuts) ----------------------------------------
      const macros = h("div", "rss-dj-macros", deck);
      h("span", "rss-dj-label", macros, "MACROS");
      const macroBtns = {};
      [["all", "All Stems", "0"], ["instrumental", "Instrumental", "X"], ["acapella", "Acapella", "A"],
       ["drums", "Drums Only", "D"], ["nodrums", "No Drums", "N"]].forEach(([k, lbl, hk]) => {
        const b = h("button", "rss-btn rss-small rss-dj-macro", macros);
        b.type = "button"; b.dataset.macro = k;
        b.innerHTML = `<span>${lbl}</span>` + (hk ? `<kbd>${hk}</kbd>` : "");
        b.addEventListener("click", () => this.djMacro(k));
        macroBtns[k] = b;
      });
      const styleDesc = h("span", "rss-dj-styledesc", macros, (this.djDemo && this.djDemo.styleDesc) || "");

      // ---- 4. Performance Controls: DJ Filter, Tempo + Key Lock, Pitch, Beat Loop, Hot Cues ---------
      const ctrl = h("div", "rss-dj-controls", deck);

      const fBox = h("div", "rss-dj-mod", ctrl);
      const fHead = h("div", "rss-dj-mod-head", fBox);
      h("b", null, fHead, "DJ Filter");
      const fVal = h("span", "rss-dj-val", fHead, "Flat");
      const fReset = h("button", "rss-dj-mini", fHead, "Flat \\"); fReset.type = "button";
      const fRange = h("input", "rss-dj-slider rss-dj-filter", fBox);
      fRange.type = "range"; fRange.min = -1; fRange.max = 1; fRange.step = 0.01; fRange.value = this.player.filterVal || 0;
      fRange.setAttribute("aria-label", "Master DJ Filter");
      fRange.addEventListener("input", () => { this.player.setFilter(+fRange.value); this._recordDjAction("filter", +fRange.value); });
      fRange.addEventListener("dblclick", () => { this.player.setFilter(0); this._recordDjAction("filter", 0); });
      fReset.addEventListener("click", () => { this.player.setFilter(0); this._recordDjAction("filter", 0); });
      const fScale = h("div", "rss-dj-scale", fBox);
      h("span", null, fScale, "[ LPF"); h("span", null, fScale, "\\ Flat"); h("span", null, fScale, "HPF ]");

      const tBox = h("div", "rss-dj-mod", ctrl);
      const tHead = h("div", "rss-dj-mod-head", tBox);
      h("b", null, tHead, "Tempo");
      const tVal = h("span", "rss-dj-val", tHead, "1.00\u00d7");
      const klBtn = h("button", "rss-dj-mini rss-dj-keylock", tHead, "Lock L");
      klBtn.type = "button"; klBtn.title = "Keep original pitch constant while changing Tempo (L)";
      klBtn.addEventListener("click", () => { this.player.setKeyLock(!this.player.keyLock); this._recordDjAction("keylock", this.player.keyLock); });
      const tReset = h("button", "rss-dj-mini", tHead, "1\u00d7"); tReset.type = "button";
      const tRange = h("input", "rss-dj-slider rss-dj-tempo", tBox);
      tRange.type = "range"; tRange.min = 0.5; tRange.max = 1.5; tRange.step = 0.01; tRange.value = this.player.rate || 1;
      tRange.setAttribute("aria-label", "Synced Tempo");
      tRange.addEventListener("input", () => { this.player.setRate(+tRange.value); this._recordDjAction("tempo", +tRange.value); });
      tRange.addEventListener("dblclick", () => { this.player.setRate(1); this._recordDjAction("tempo", 1); });
      tReset.addEventListener("click", () => { this.player.setRate(1); this._recordDjAction("tempo", 1); });
      const tScale = h("div", "rss-dj-scale", tBox);
      h("span", null, tScale, "- 0.5\u00d7"); h("span", null, tScale, `${Math.round((a.tempo && a.tempo.bpm) || 120)} BPM`); h("span", null, tScale, "1.5\u00d7 =");

      const pBox = h("div", "rss-dj-mod", ctrl);
      const pHead = h("div", "rss-dj-mod-head", pBox);
      h("b", null, pHead, "Pitch");
      const pVal = h("span", "rss-dj-val", pHead, "0 st");
      const pReset = h("button", "rss-dj-mini", pHead, "0 /"); pReset.type = "button";
      const pRange = h("input", "rss-dj-slider rss-dj-pitch", pBox);
      pRange.type = "range"; pRange.min = -12; pRange.max = 12; pRange.step = 0.5; pRange.value = this.player.pitchSemitones || 0;
      pRange.setAttribute("aria-label", "Master Pitch Semitones");
      pRange.addEventListener("input", () => { this.player.setPitch(+pRange.value); this._recordDjAction("pitch", +pRange.value); });
      pRange.addEventListener("dblclick", () => { this.player.setPitch(0); this._recordDjAction("pitch", 0); });
      pReset.addEventListener("click", () => { this.player.setPitch(0); this._recordDjAction("pitch", 0); });
      const pScale = h("div", "rss-dj-scale", pBox);
      h("span", null, pScale, ", -12 st"); h("span", null, pScale, "/ 0 st"); h("span", null, pScale, "+12 st .");

      const lBox = h("div", "rss-dj-mod", ctrl);
      const lHead = h("div", "rss-dj-mod-head", lBox);
      h("b", null, lHead, "Beat Loop");
      const lVal = h("span", "rss-dj-val", lHead, "Off · Z");
      const lRow = h("div", "rss-dj-btn-row", lBox);
      const loopBtns = {};
      [1, 2, 4, 8, 0].forEach((bars) => {
        const b = h("button", "rss-dj-pad-sm", lRow, bars ? `${bars}B` : "Exit");
        b.type = "button"; b.dataset.bars = bars;
        b.addEventListener("click", () => {
          this.engine.ensure();
          const nextBars = this.player.djLoopBars === bars ? 0 : bars;
          this.player.setBeatLoop(nextBars);
          this._recordDjAction("loop", nextBars);
        });
        loopBtns[bars] = b;
      });

      const cBox = h("div", "rss-dj-mod", ctrl);
      const cHead = h("div", "rss-dj-mod-head", cBox);
      h("b", null, cHead, "Hot Cues");
      h("span", "rss-dj-val", cHead, "Q W E R");
      const cRow = h("div", "rss-dj-btn-row", cBox);
      const cueBtns = [];
      const CUE_KEYS = ["Q", "W", "E", "R"];
      const CUE_COLS = ["#f5a524", "#6c7cff", "#2bb3a3", "#e0566b"];
      CUE_KEYS.forEach((key, idx) => {
        const b = h("button", "rss-dj-cue", cRow);
        b.type = "button"; b.dataset.cue = idx;
        b.style.setProperty("--cc", CUE_COLS[idx]);
        h("span", "rss-dj-cue-k", b, key);
        const sub = h("small", "rss-dj-cue-t", b, "Set");
        const clr = h("i", "rss-dj-cue-x", b, "\u00d7");
        clr.title = `Clear cue ${key}`;
        clr.addEventListener("click", (e) => { e.stopPropagation(); this.player.clearCue(idx); });
        b.addEventListener("click", () => { this.engine.ensure(); this.player.triggerCue(idx); this._recordDjAction("cue", idx); });
        b.addEventListener("contextmenu", (e) => { e.preventDefault(); this.player.clearCue(idx); });
        cueBtns.push({ btn: b, sub, color: CUE_COLS[idx] });
      });

      // ---- 5. Stem Strips (EVERY instrument gets its dedicated key; 'O' always reserved for Other) --
      const pads = h("div", "rss-dj-strips", deck);
      const strips = new Map();
      a.lanes.forEach((ln, idx) => {
        const st = h("div", "rss-dj-strip" + (ln.id === "other" || ln.residual ? " is-other" : ""), pads);
        st.dataset.lane = ln.id;
        st.style.setProperty("--lc", ln.color);
        const kEntry = this.djKeyMap.byLaneId.get(ln.id);
        const keyLabel = kEntry ? kEntry.key : (idx < 9 ? String(idx + 1) : "");
        const pad = h("button", "rss-dj-pad", st);
        pad.type = "button"; pad.dataset.djPad = ln.id;
        pad.title = `${ln.name}: click or press ${keyLabel || "pad"}${idx < 9 && keyLabel !== String(idx + 1) ? ` (or ${idx + 1})` : ""} to toggle (Shift to solo)`;
        if (keyLabel) {
          h("kbd", "rss-dj-hk" + (kEntry && kEntry.dedicatedOther ? " is-other-key" : ""), pad, keyLabel);
        }
        h("b", null, pad, ln.name);
        h("small", null, pad, ln.category);
        pad.addEventListener("click", (e) => {
          this.selectLane(ln.id);
          this.djTogglePad(idx, e.shiftKey);
        });
        const solo = h("button", "rss-ms rss-dj-solo", st, "S");
        solo.type = "button"; solo.title = `Solo ${ln.name}${keyLabel ? ` (Shift+${keyLabel})` : ""}`;
        solo.addEventListener("click", () => { this.selectLane(ln.id); this.toggleSolo(ln.id); this.updateDjDeck(); });
        const fWrap = h("div", "rss-dj-fader-wrap", st);
        const vu = h("div", "rss-dj-vu", fWrap);
        const vuBar = h("i", null, vu);
        const fad = h("input", "rss-dj-fader", fWrap);
        fad.type = "range"; fad.min = 0; fad.max = 1; fad.step = 0.01;
        const pl = this.player.lanes.get(ln.id);
        fad.value = pl ? pl.volume : 1;
        fad.setAttribute("aria-label", `${ln.name} volume`);
        fad.addEventListener("input", () => {
          this.player.setLane(ln.id, { volume: +fad.value });
          const rowVol = this.laneEls && this.laneEls.get(ln.id) && this.laneEls.get(ln.id).row.querySelector(".rss-lane-vol");
          if (rowVol) rowVol.value = fad.value;
        });
        strips.set(ln.id, { st, pad, solo, fad, vuBar });
      });

      this.djEls = {
        djWave, djHighway, styleSel, styleDesc, autoBtn, scoreEl,
        promptBox, promptKey, promptTag, promptText, promptLyric, promptNext, promptBar,
        fBox, fRange, fVal, tBox, tRange, tVal, klBtn, pBox, pRange, pVal, lBox, lVal, loopBtns, cBox, cueBtns, macroBtns, strips,
      };
      this.updateDjDeck();
      this._updateDjDemoHud(this.player ? this.player.time : 0);
    }
    updateDjDeck() {
      const d = this.djEls;
      if (!d || !this.analysis) return;
      const P = this.player;
      for (const [id, el] of d.strips) {
        const l = P.lanes.get(id);
        const on = l ? P._audible(l) : false;
        el.pad.classList.toggle("is-on", on);
        el.st.classList.toggle("is-muted", !on);
        el.solo.classList.toggle("is-on", !!(l && l.solo));
        if (l && document.activeElement !== el.fad) el.fad.value = l.volume;
      }
      const fv = P.filterVal || 0;
      if (document.activeElement !== d.fRange) d.fRange.value = fv;
      if (Math.abs(fv) < 0.02) d.fVal.textContent = "Flat";
      else if (fv < 0) d.fVal.textContent = `LP ${Math.round(120 * Math.pow(160, 1 + fv))} Hz`;
      else d.fVal.textContent = `HP ${Math.round(55 * Math.pow(150, fv))} Hz`;
      const r = P.rate || 1;
      if (document.activeElement !== d.tRange) d.tRange.value = r;
      const baseBpm = (this.analysis.tempo && this.analysis.tempo.bpm) || 120;
      d.tVal.textContent = `${r.toFixed(2)}\u00d7 \u00b7 ${Math.round(baseBpm * r)}`;
      if (d.klBtn) {
        d.klBtn.classList.toggle("is-on", !!P.keyLock);
        d.klBtn.textContent = P.keyLock ? "Lock \u2713" : "Lock L";
      }
      const st = P.pitchSemitones || 0;
      if (d.pRange && document.activeElement !== d.pRange) d.pRange.value = st;
      if (d.pVal) d.pVal.textContent = st === 0 ? "0 st" : `${st > 0 ? "+" : ""}${st} st`;
      d.lVal.textContent = P.djLoopBars ? `${P.djLoopBars} bar${P.djLoopBars > 1 ? "s" : ""}` : "Off \u00b7 Z";
      for (const [bars, b] of Object.entries(d.loopBtns)) {
        b.classList.toggle("is-on", +bars > 0 && P.djLoopBars === +bars);
      }
      d.cueBtns.forEach((c, i) => {
        const t = P.cues[i];
        c.btn.classList.toggle("is-set", t != null);
        c.sub.textContent = t != null ? S.fmtTime(t).replace(/\.\d$/, "") : "Set";
      });
    }
    /** Download the separated song's extracted notes/hits (or one lane) as a Standard MIDI File. */
    exportAnalysisMidi(laneIds) {
      if (!this.analysis) { this.toast("Take the song apart first.", "info"); return; }
      const pr = S.analysisToProject(this.analysis, this.song, (id) => this._presetById(id), laneIds);
      if (!pr.tracks.length) { this.toast("No extracted notes or hits to export as MIDI.", "info"); return; }
      const bytes = S.midiFile(pr, (id) => this._presetById(id));
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([bytes], { type: "audio/midi" }));
      const suffix = laneIds && laneIds.length === 1 ? "-" + S.slug(laneIds[0]) : "";
      a.download = S.slug((this.song && this.song.title) || "song") + suffix + ".mid";
      document.body.appendChild(a); a.click();
      setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
      this.toast(`MIDI exported: ${pr.tracks.length} track(s) at ${pr.bpm} BPM.`, "ok");
    }
    /** Load the separated song's lanes (or one lane) as tracks into the Create tab. */
    sendAnalysisToCreate(laneIds) {
      if (!this.analysis) { this.toast("Take the song apart first.", "info"); return; }
      const pr = S.analysisToProject(this.analysis, this.song, (id) => this._presetById(id), laneIds);
      if (!pr.tracks.length) { this.toast("No extracted notes or hits to send to Create.", "info"); return; }
      this.create.remember();
      this.create.setProject(pr);
      this.showTab("create");
      this.toast(`${pr.tracks.length} separated track(s) loaded in Create (${pr.bpm} BPM).`, "ok", 5000);
    }
    listenOriginal() {
      this.player.soloOnly(null);
      this.player.setLane("original", { mute: false });
      for (const id of this.player.lanes.keys()) this.player.setLane(id, { mute: true, byPreset: false });
      this.updateMixer();
    }
    /** The gold test: the original muted, every lane on -- they add up to the song. */
    listenAllLanes() {
      this.player.soloOnly(null);
      this.player.setLane("original", { mute: true });
      for (const id of this.player.lanes.keys()) this.player.setLane(id, { mute: false, byPreset: false, volume: 1 });
      for (const [id, e] of this.laneEls || []) { const v = e.row.querySelector(".rss-lane-vol"); if (v && id !== "original") v.value = 1; }
      this.prepareStems();
      this.updateMixer();
    }
    /** The stems decoded (the Components page): from then on the lanes play sample-accurate. */
    prepareStems() {
      if (!this.analysis || !this.player.hasStems || this.player.ready) return;
      this.player.prepare();
    }
    updateStemState(p) {
      const pg = this.pages.parts;
      if (!pg || !pg.stemState) return;
      const ready = this.player.ready, has = this.analysis && this.player.hasStems;
      pg.stemState.textContent = !has ? "" : ready ? "stems ready \u00b7 in step to the sample"
        : p ? `loading the stems\u2026 ${p.done}/${p.total}` : "the stems load when you play";
      pg.stemState.classList.toggle("is-on", !!ready);
      const P = this.player, lanes = [...P.lanes.values()], orig = P._audible(P.mix.original);
      pg.abAll.classList.toggle("is-on", !!(has && !orig && lanes.every((l) => P._audible(l) && !l.byPreset)));
      pg.abOrig.classList.toggle("is-on", !!(has && orig && lanes.every((l) => !P._audible(l))));
    }
    toggleSolo(id) {
      const l = id === "original" ? this.player.mix.original : this.player.lanes.get(id);
      if (!l) return;
      if (l.solo) this.player.soloOnly(null); else { this.player.soloOnly(id); if (id !== "original") this.player.setLane(id, { mute: false }); }
      this.engine.ensure();
      this.prepareStems();
      if (!this.player.playing) this.player.play();
      this.updateMixer();
    }
    toggleMute(id) {
      const l = id === "original" ? this.player.mix.original : this.player.lanes.get(id);
      if (!l) return;
      this.player.setLane(id, { mute: !l.mute });
      this.prepareStems();
      this.updateMixer();
    }
    async toggleByPreset(id) {
      const l = this.player.lanes.get(id);
      if (!l) return;
      if (!l.byPreset) {
        const ins = await this._laneInstrument(l.lane);
        if (!ins) { this.toast("This lane's preset is not available.", "error"); return; }
      }
      this.player.setLane(id, { byPreset: !l.byPreset, mute: false });
      this.updateMixer();
      this.toast(l.byPreset ? `${l.lane.name}: played by ${(this._presetById(this.lanePresetId(l.lane)) || {}).name || "its preset"}.` : `${l.lane.name}: the recording.`, "info", 2500);
    }
    /** The preset a lane is played with (♪): its own, or another one chosen for it. */
    lanePresetId(lane) { return (this.laneSwap && this.laneSwap[lane.id]) || lane.preset; }
    async _laneInstrument(lane) {
      const id = lane && this.lanePresetId(lane);
      if (!id) return null;
      const have = this.laneIns.get(id);
      if (have) return have.then ? await have : have;
      const p = this._presetById(id);
      if (!p) return null;
      const pr = this.engine.instrument(Object.assign({}, p, { controls: S.defaultControls(p.controls) })).then((ins) => { this.laneIns.set(id, ins); return ins; });
      this.laneIns.set(id, pr);
      return pr;
    }
    /** Play a lane with another preset (a bass line on the Finger Bass, the drums on the 808...). */
    async swapLane(laneId, presetId) {
      this.laneSwap = this.laneSwap || {};
      const l = this.player.lanes.get(laneId);
      if (!l) return;
      const old = this._laneInstrumentPeek(l.lane);
      if (old) old.allOff(true);
      if (presetId && presetId !== l.lane.preset) this.laneSwap[laneId] = presetId; else delete this.laneSwap[laneId];
      const ins = await this._laneInstrument(l.lane);
      if (!ins) { this.toast("That preset is not available.", "error"); return; }
      this.player.setLane(laneId, { byPreset: true, mute: false });
      this.scheduler.reset(this.player.time);
      this.updateMixer();
      const p = this._presetById(this.lanePresetId(l.lane));
      this.toast(`${l.lane.name}: played by ${p ? p.name : "its preset"} (♪).`, "info", 2500);
    }
    _laneInstrumentPeek(lane) { const v = lane && this.laneIns.get(this.lanePresetId(lane)); return v && !v.then ? v : null; }
    updateMixer() {
      if (!this.laneEls) return;
      const soloing = this.player._soloing();
      for (const [id, e] of this.laneEls) {
        const l = id === "original" ? this.player.mix.original : this.player.lanes.get(id);
        if (!l) continue;
        e.solo.classList.toggle("is-on", !!l.solo);
        e.mute.classList.toggle("is-on", !!l.mute && !soloing);
        if (e.byp) e.byp.classList.toggle("is-on", !!l.byPreset);
        e.row.classList.toggle("is-silent", soloing ? !l.solo : !!l.mute);
      }
      this.drawParts();
      this.updateDjDeck();
    }
    selectLane(id) {
      this.laneSel = id;
      if (!this.laneEls) return;
      for (const [k, e] of this.laneEls) e.row.classList.toggle("is-sel", k === id);
      const pg = this.pages.parts, a = this.analysis;
      const ln = a && a.lanes.find((l) => l.id === id);
      pg.info.innerHTML = "";
      if (!ln) { h("div", "rss-hint", pg.info, id === "original" ? "The song as it was recorded: every instrument together." : ""); return; }
      const p = this._presetById(ln.preset);
      const head = h("div", "rss-lane-info-head", pg.info);
      head.style.setProperty("--lc", ln.color);
      h("b", null, head, ln.name);
      h("span", null, head, ln.category);
      const n = (ln.notes.t || []).length;
      const facts = h("dl", "rss-facts", pg.info);
      const fact = (k, v) => { if (v == null || v === "") return; h("dt", null, facts, k); h("dd", null, facts, v); };
      if (ln.kind !== "audio") fact(ln.kind === "hits" ? "Hits" : "Notes", String(n));
      if (ln.level != null) fact("Level", `${ln.level > 0 ? "+" : ""}${ln.level} dB (re the song)`);
      if (ln.stem) fact("Stem", `${ln.stem.channels === 1 ? "mono" : "stereo"}, MP3 ${Math.round(ln.stem.bytes / 1024)} KB`);
      if (ln.residual || ln.kind === "audio") {
        const pr = ln.profile;
        if (ln.residual && pr) {
          if (pr.extracted && pr.extracted.length) {
            fact("Pulled out", pr.extracted.join(", "));
          }
          fact("Character", pr.summary || "");
          fact("Spectrum", `Low ${pr.lowPct}% \u00b7 Mid ${pr.midPct}% \u00b7 High ${pr.highPct}%`);
          fact("Texture", `${pr.tonalPct}% tonal / ${100 - pr.tonalPct}% ambient \u00b7 width ${pr.stereoWidth}%`);
          const sb = h("div", "rss-harm", pg.info);
          sb.title = "Residual energy across Low (<250 Hz), Mid (250\u20132500 Hz), and High (>2500 Hz)";
          [[pr.lowPct, "#6c7cff"], [pr.midPct, "#2bb3a3"], [pr.highPct, "#f5a524"]].forEach(([pct, col]) => {
            const bar = h("i", null, sb);
            bar.style.height = Math.max(4, pct) + "%";
            bar.style.background = col;
          });
        }
        h("p", "rss-hint", pg.info, ln.residual
          ? "The residual remainder of the song: ambient tails, effects, and unpitched textures left after extracting instrument stems. Played as the song less every other lane \u2014 so all lanes together equal the original exactly (\u201cAll components\u201d)."
          : "The rest of the drums: cymbals, toms, claps, shakers \u2014 the percussive part the kick, snare and hi-hat did not take.");
      }
      if (ln.origin === "other") fact("Sub-separated", "Extracted from Demucs\u2019 Other stem (harmonic-comb Wiener mask)");
      const eng = this.analysis.engine || "";
      if (eng) fact("Separated by", eng === "demucs-best" ? "Demucs (htdemucs_ft + htdemucs_6s)" : eng.startsWith("demucs") ? "Demucs (htdemucs_6s)"
        : "the numpy engine (masks that add up to the song)");
      if (ln.range) fact("Range", `${S.noteName(ln.range[0])} \u2013 ${S.noteName(ln.range[1])}`);
      if (ln.quality != null) fact("Cleanness", `${Math.round(100 * ln.quality)} %`);
      const tb = ln.timbre;
      if (tb) {
        fact("Envelope", `attack ${S.fmtSec(tb.attack || 0)}, ${tb.sustained ? `sustains at ${Math.round(100 * (tb.sustain || 0))} %` : `dies away in ${S.fmtSec(tb.decay || 0)}`}`);
        if (tb.harmonics && tb.harmonics.length) {
          const bars = h("div", "rss-harm", pg.info);
          bars.title = "Its harmonics (the best note): levels of partials 1, 2, 3\u2026";
          tb.harmonics.forEach((v) => { const i = h("i", null, bars); i.style.height = Math.max(2, 100 * Math.pow(v || 0, 0.5)) + "%"; i.style.background = ln.color; });
        }
      }
      if (p) {
        h("p", "rss-hint", pg.info, p.description || "");
        const row = h("div", "rss-actions-row", pg.info);
        this.btn(row, "Play its preset", "keys", () => { this.showTab("inst"); this.select(p.id); }, "Open it in Instruments", "is-accent");
        this.btn(row, "Save to my library", "star", () => this.saveToLibrary(p), "Keep a copy in one of your libraries");
        if (n > 0) this.btn(row, "Export lane MIDI", "midi", () => this.exportAnalysisMidi([ln.id]), "Download this lane's extracted notes as a MIDI file");
        // play this lane with another instrument of the library (kits for drums, the rest for notes)
        const lab = h("label", "rss-swap", pg.info, "Play this lane with ");
        const sel = h("select", null, lab);
        sel.setAttribute("aria-label", "Play this lane with");
        const kit = ln.kind === "hits", cur = this.lanePresetId(ln);
        const opt = (q, label) => { const o = h("option", null, sel, label || q.name); o.value = q.id; if (q.id === cur) o.selected = true; };
        opt(p, `its own preset (${p.name})`);
        const fams = {};
        for (const q of this.allPresets()) {
          if (q.id === p.id || !!(q.sampler || {}).kit !== kit) continue;
          (fams[q.family] = fams[q.family] || []).push(q);
        }
        for (const [f, qs] of Object.entries(fams)) { const g = h("optgroup", null, sel); g.label = f === "My library" ? "My libraries" : f; qs.forEach((q) => { const o = h("option", null, g, q.name); o.value = q.id; if (q.id === cur) o.selected = true; }); }
        sel.addEventListener("change", () => { this.engine.ensure(); this.swapLane(ln.id, sel.value); });
        h("div", "rss-hint", pg.info, "…then ♪ on the lane: the song's own notes, on another instrument.");
      }
    }
    drawParts() {
      const pg = this.pages.parts;
      if (!pg || !this.analysis || !this.laneEls) return;
      const t = this.player.time, dur = this.player.duration || this.analysis.duration || 1;
      const o = { t0: 0, t1: dur, time: t };
      S.drawRuler(pg.ruler, o);
      const soloing = this.player._soloing();
      for (const [id, e] of this.laneEls) {
        const l = id === "original" ? this.player.mix.original : this.player.lanes.get(id);
        const muted = l ? (soloing ? !l.solo : l.mute) : false;
        if (id === "original") S.drawWave(e.cv, this.peaks, { duration: dur, time: t });
        else S.drawLane(e.cv, e.lane, Object.assign({ muted, active: id === this.laneSel, duration: dur }, o));
      }
      if (this.djMode && this.djEls) {
        this._tickDjDemo(t);
        if (this.djEls.djHighway && this.djDemo && S.drawDjHighway) {
          S.drawDjHighway(this.djEls.djHighway, this.djDemo, { time: t, hits: this.djHits });
        }
        const cueMarks = (this.djDemo && this.djDemo.cues || [])
          .filter((c) => c.kind === "drop")
          .map((c) => [c.t, "rgba(245,165,36,0.55)"]);
        const marks = cueMarks.concat(this.player.cues.map((ct, i) => ct != null ? [ct, this.djEls.cueBtns[i].color] : null).filter(Boolean));
        S.drawWave(this.djEls.djWave, this.peaks, { duration: dur, time: t, selection: this.player.loop, marks });
        for (const [id, el] of this.djEls.strips) {
          const lvl = this.player.laneLevel(id);
          el.vuBar.style.height = Math.round(lvl * 100) + "%";
        }
      }
      pg.time.textContent = `${S.fmtTime(t)} / ${S.fmtTime(dur)}`;
    }
    _onPlayer(ev, arg) {
      if (ev === "time" || ev === "seek") {
        if (this.tab === "song") this.drawSong(); else if (this.tab === "parts") this.drawParts();
      }
      if (ev === "play" || ev === "pause" || ev === "ended") {
        this.updateSongTiles();
        if (ev === "play" && this.create) { this.create.stopPreview(); if (this.create.seq.playing) this.create.seq.stop(); }
        for (const pg of [this.pages.song, this.pages.parts]) {
          pg.play.innerHTML = `<svg viewBox="0 0 24 24">${this.player.playing ? ICONS.pause : ICONS.play}</svg>`;
          pg.play.classList.toggle("is-on", this.player.playing);
        }
        this.redraw();
      }
      if (ev === "error") this.toast(arg, "error");
      if (ev === "loaded") this.redraw();
      if (ev === "prepare") this.updateStemState(arg);
      if (ev === "ready") { this.updateStemState(); this.redraw(); }
      if (ev === "mix") { this.updateStemState(); this.updateDjDeck(); }
      if (ev === "dj") { this.updateDjDeck(); if (this.tab === "parts") this.drawParts(); }
    }

    // ---- 3 Instruments: library ----------------------------------------------------------------------
    buildInstPage(sec) {
      const pg = { root: sec };
      const [lp, lh] = this.panel(sec, "rss-library", "Library", "library");
      const sb = h("input", "rss-search", lp);
      sb.type = "search"; sb.placeholder = "Search instruments\u2026"; sb.setAttribute("aria-label", "Search the library");
      sb.addEventListener("input", () => { this.query = sb.value; this.renderLibrary(); });
      const cols = h("div", "rss-lib-cols", lp);
      pg.fams = h("div", "rss-fams", cols);
      pg.fams.setAttribute("role", "tablist");
      pg.list = h("div", "rss-presets", cols);
      pg.list.setAttribute("role", "listbox");
      const la = h("div", "rss-lib-actions", lp);
      pg.libActions = la;
      this.btn(la, "New library", "plus", () => this.newLibrary(), "An empty library of your own");
      this.btn(la, "Import\u2026", "open", () => this.fileInput.click(), "Import a preset pack (.rspack.json)");
      pg.exportBtn = this.btn(la, "Export\u2026", "save", () => this.exportLibrary(), "Download the library shown as a pack");
      const mid = h("div", "rss-inst-main", sec);
      const [cp] = this.panel(mid, "rss-preset-head", "", "controls");
      pg.tile = h("div", "rss-tile", cp);
      const meta = h("div", "rss-preset-meta", cp);
      pg.name = h("h2", null, meta, "");
      pg.sub = h("div", "rss-preset-sub", meta, "");
      pg.desc = h("div", "rss-preset-desc", meta, "");
      const acts = h("div", "rss-preset-acts", cp);
      pg.save = this.btn(acts, "Save", "star", () => this.saveToLibrary(this.current), "Keep this preset (with your settings) in one of your libraries");
      pg.reset = this.btn(acts, "Reset", "reset", () => this.resetControls(), "Back to the preset's own settings");
      pg.listen = this.btn(acts, "Hear it in its song", "wave", () => this.listenInSong(), "Where this sound comes from");
      pg.remove = this.btn(acts, "", "trash", () => this.removePreset(), "Remove it from your library", "rss-danger");
      pg.knobs = h("div", "rss-knobs", cp);
      const low = h("div", "rss-inst-low", mid);
      const [ab] = this.panel(low, "rss-about", "About this sound", "about");
      pg.about = h("div", "rss-about-body", ab);
      const [rp, rh] = this.panel(low, "rss-inst-riffs", "Riffs for this sound", "instriffs");
      const kl = h("label", "rsc-field", rh, "Key ");
      pg.riffKey = h("select", null, kl);
      for (let k = -6; k <= 6; k++) { const o = h("option", null, pg.riffKey, k === 0 ? "as written" : (k > 0 ? "+" : "") + k); o.value = k; }
      pg.riffKey.value = 0;
      pg.riffKey.title = "Play the riffs higher or lower (semitones)";
      pg.riffKey.addEventListener("change", () => { const pv = this.create._previewId; if (pv) { const r = S.riffs().find((x) => x.id === pv); this.create.stopPreview(); if (r) this.playRiffHere(r); } });
      pg.riffs = h("div", "rsc-riffs rss-inst-riff-list", rp);
      const [kp, kh] = this.panel(sec, "rss-kb-panel", "Keyboard", "keyboard");
      const kc = h("div", "rss-kb-controls", kh);
      this.btn(kc, "", "down", () => this.shiftOctave(-1), "Octave down (Z)", "rss-round");
      pg.oct = h("span", "rss-oct", kc, "");
      this.btn(kc, "", "up", () => this.shiftOctave(1), "Octave up (X)", "rss-round");
      const vl = h("label", "rss-velo", kc, "Velocity ");
      const vr = h("input", null, vl); vr.type = "range"; vr.min = 0.1; vr.max = 1; vr.step = 0.01; vr.value = this.velocity;
      vr.addEventListener("input", () => { this.velocity = +vr.value; });
      pg.kb = h("div", "rss-kb", kp);
      this.knobs = {};
      const groups = {};
      for (const [k, spec] of Object.entries(S.CONTROLS)) (groups[spec[1]] = groups[spec[1]] || []).push(k);
      for (const [g, keys] of Object.entries(groups)) {
        const box = h("div", "rss-kgroup", pg.knobs);
        h("div", "rss-kgroup-title", box, g);
        const row = h("div", "rss-krow", box);
        for (const k of keys) this.knobs[k] = new Knob(row, k, (key, v) => this.setControl(key, v));
      }
      return pg;
    }
    async refreshLibraries() {
      this.libs = await S.store.list();
      this.renderLibrary();
    }
    allPresets() {
      const mine = [];
      for (const lib of this.libs) for (const p of lib.presets) mine.push(Object.assign(p, { _lib: lib.id }));
      return this.presets.concat(mine);
    }
    _presetById(id) { return id ? this.allPresets().find((p) => p.id === id) || null : null; }
    familiesShown() {
      const fams = Object.keys(S.FAMILIES).filter((f) => f !== "My library" && this.presets.some((p) => p.family === f));
      return fams.concat(["My library"]);
    }
    renderLibrary() {
      const pg = this.pages.inst;
      if (!pg) return;
      const words = this.query.toLowerCase().split(/\s+/).filter(Boolean);
      const match = (p) => words.every((w) => [p.name, p.family, p.category, (p.source || {}).song, (p.tags || []).join(" ")].join(" ").toLowerCase().includes(w));
      pg.fams.innerHTML = "";
      const all = this.allPresets();
      for (const f of this.familiesShown()) {
        const n = f === "My library" ? this.libs.reduce((a, l) => a + l.presets.length, 0) : all.filter((p) => p.family === f && !p._lib).length;
        const b = h("button", "rss-fam" + (this.family === f ? " is-on" : ""), pg.fams);
        b.type = "button"; b.dataset.family = f; b.setAttribute("role", "tab");
        b.style.setProperty("--fc", S.familyColor(f));
        b.innerHTML = S.icon(f);
        h("span", null, b, f === "My library" ? "My libraries" : f);
        h("i", null, b, String(n));
        b.addEventListener("click", () => { this.family = f; this.saveSettings({ family: f }); this.renderLibrary(); });
      }
      pg.list.innerHTML = "";
      const row = (p, label) => {
        const r = h("div", "rss-preset" + (this.current && this.current.id === p.id ? " is-on" : ""), pg.list);
        r.setAttribute("role", "option"); r.tabIndex = 0; r.dataset.id = p.id;
        r.style.setProperty("--fc", S.familyColor(p.family));
        h("b", null, r, label || p.name);
        const sub = [p.category, p.quality != null && p.source && p.source.song ? `${Math.round(100 * p.quality)} % clean` : null].filter(Boolean).join(" \u00b7 ");
        h("span", null, r, sub);
        r.addEventListener("click", () => this.select(p.id));
        r.addEventListener("keydown", (e) => { if (e.key === "Enter") this.select(p.id); });
      };
      const group = (title) => h("div", "rss-list-group", pg.list, title);
      if (words.length) {
        const hits = all.filter(match);
        hits.forEach((p) => row(p, p.name));
        if (!hits.length) h("div", "rss-empty", pg.list, "Nothing matches.");
      } else if (this.family === "My library") {
        if (!this.libs.length) h("div", "rss-empty", pg.list, "No libraries yet. Save a preset (\u2605 Save), make one from a selection of a song, or import a pack.");
        for (const lib of this.libs) {
          const g = group(lib.name);
          g.classList.add("is-lib");
          g.dataset.lib = lib.id;
          g.title = "Double-click to rename";
          g.addEventListener("dblclick", () => this.renameLibrary(lib));
          const del = h("button", "rss-x", g, "\u00d7"); del.type = "button"; del.title = "Delete this library";
          del.addEventListener("click", (e) => { e.stopPropagation(); this.deleteLibrary(lib); });
          lib.presets.forEach((p) => row(p));
          if (!lib.presets.length) h("div", "rss-empty", pg.list, "Empty.");
        }
      } else if (this.family === "From songs") {
        const bySong = {};
        all.filter((p) => p.family === "From songs" && !p._lib).forEach((p) => ((bySong[(p.source || {}).song || "?"] = bySong[(p.source || {}).song || "?"] || []).push(p)));
        for (const [song, ps] of Object.entries(bySong)) { group(song); ps.forEach((p) => row(p, p.name.startsWith(song + " ") ? p.name.slice(song.length + 1) : p.name)); }
      } else {
        all.filter((p) => p.family === this.family && !p._lib).forEach((p) => row(p));
      }
      pg.exportBtn.disabled = !(this.family === "My library" ? this.libs.length : true);
    }

    // ---- 3 Instruments: the preset, its controls -------------------------------------------------------
    select(id, quiet) {
      const p = this._presetById(id);
      if (!p) return false;
      this.original = p;
      this.current = S.copy(p);
      this.current.controls = S.defaultControls(p.controls);
      this.edited = false;
      if (this.family !== "My library" || !p._lib) this.family = p._lib ? "My library" : p.family;
      const pg = this.pages.inst;
      pg.tile.style.setProperty("--fc", S.familyColor(p.family));
      pg.tile.innerHTML = S.icon(p.family);
      pg.name.textContent = p.name;
      const s = p.source || {};
      pg.sub.textContent = [p.family === "My library" ? "My library" : p.family, p.category, s.song ? `from \u201c${s.song}\u201d${s.artist ? " by " + s.artist : ""}` : null,
                            p.quality != null && s.song ? `${Math.round(100 * p.quality)} % clean` : null].filter(Boolean).join(" \u00b7 ");
      pg.desc.textContent = p.description || s.method || "";
      pg.listen.style.display = s.song && this.songs.some((x) => x.title === s.song) ? "" : "none";
      pg.remove.style.display = p._lib ? "" : "none";
      this.syncKnobs(true);
      this.renderAbout();
      this.renderInstRiffs();
      this.buildKeyboard(true);
      this.renderLibrary();
      const row = pg.list.querySelector(".rss-preset.is-on");
      if (row) row.scrollIntoView({ block: "nearest" });
      this.saveSettings({ preset: p.id });
      try { if (!quiet) history.replaceState(null, "", "#" + encodeURIComponent(p.id)); } catch (e) { /* file:// */ }
      this.updateLcd();
      if (this.tab === "inst" || this.instrument) this.loadInstrument();     // (else when the Instruments page is shown)
      else this._needInstrument = true;
      return true;
    }
    async loadInstrument() {
      this._needInstrument = false;
      const p = this.current, want = p.id;
      this.pages.inst.root.classList.add("is-loading");
      try {
        const ins = await this.engine.instrument(p);
        if (!this.current || this.current.id !== want) { ins.dispose(); return; }
        if (this.instrument) this.instrument.dispose();
        this.instrument = ins;
        ins.setControls(this.current.controls);
      } catch (e) {
        this.toast(`${p.name}: ${e.message}`, "error", 7000);
      } finally { this.pages.inst.root.classList.remove("is-loading"); }
    }
    syncKnobs(defaults) {
      const c = this.current ? this.current.controls : S.defaultControls();
      for (const [k, kn] of Object.entries(this.knobs)) {
        if (defaults) kn.def = this.original ? S.defaultControls(this.original.controls)[k] : S.CONTROLS[k][6];
        kn.set(c[k]);
      }
      const kit = this.current && this.current.sampler && this.current.sampler.kit;
      for (const k of ["vibrato", "rate", "octave", "tune", "attack", "decay", "sustain", "release"]) this.knobs[k].el.classList.toggle("is-off", !!kit);
    }
    setControl(k, v) {
      if (!this.current) return;
      this.current.controls[k] = v;
      this.edited = true;
      if (this.instrument) this.instrument.setControls({ [k]: v });
      this.pages.inst.reset.classList.toggle("is-on", true);
    }
    resetControls() {
      if (!this.original) return;
      this.current.controls = S.defaultControls(this.original.controls);
      this.edited = false;
      this.syncKnobs(false);
      if (this.instrument) this.instrument.setControls(this.current.controls);
      this.pages.inst.reset.classList.remove("is-on");
    }
    /** Riffs that suit the preset shown (its own first): played with it, looped; + takes one to Create. */
    renderInstRiffs() {
      const pg = this.pages.inst, p = this.current;
      if (!pg || !pg.riffs) return;
      pg.riffs.innerHTML = "";
      if (!p) return;
      const cats = S.riffCategoriesFor(p), all = S.riffs();
      const mine = all.filter((r) => r.preset === p.id || r.preset === (p.savedFrom || ""));
      const rest = all.filter((r) => !mine.includes(r) && cats.includes(r.category) && !(r.source && r.source.song));
      const list = mine.concat(rest).slice(0, 40);
      for (const r of list) {
        const row = h("div", "rsc-riff" + (this.create._previewId === r.id ? " is-playing" : ""), pg.riffs);
        row.dataset.id = r.id;
        row.style.setProperty("--fc", S.riffColor(r.category));
        const play = h("button", "rsc-riff-play", row);
        play.type = "button"; play.title = "Play it with this sound (loops)"; play.dataset.act = "preview";
        play.innerHTML = `<svg viewBox="0 0 24 24">${this.create._previewId === r.id ? ICONS.stop : ICONS.play}</svg>`;
        play.addEventListener("click", () => this.playRiffHere(r));
        const meta = h("div", "rsc-riff-meta", row);
        h("b", null, meta, r.name);
        h("span", null, meta, [r.category, r.style, `${Math.round(r.bpm)} bpm`].filter(Boolean).join(" \u00b7 "));
        const add = h("button", "rsc-riff-add", row, "+");
        add.type = "button"; add.title = "Use it in Create, with this sound"; add.dataset.act = "add";
        add.addEventListener("click", () => { this.create.addRiff(r, { preset: p.id, newTrack: true, transpose: +pg.riffKey.value || 0 }); this.showTab("create"); });
      }
      if (!list.length) h("div", "rss-empty", pg.riffs, "No riffs for this sound yet.");
    }
    async playRiffHere(r) {
      const pg = this.pages.inst;
      r._transpose = (r.category === "Drums" ? 0 : +pg.riffKey.value || 0);
      await this.create.previewRiff(r, this.current ? this.current.id : null);
      this.renderInstRiffs();
    }
    renderAbout() {
      const el = this.pages.inst.about, p = this.current;
      el.innerHTML = "";
      if (!p) return;
      const sp = p.sampler || {};
      const facts = h("dl", "rss-facts", el);
      const fact = (k, v) => { h("dt", null, facts, k); h("dd", null, facts, v); };
      if (sp.kit) {
        const keys = Object.keys(sp.kit).map(Number).sort((a, b) => a - b);
        fact("Kit", `${new Set(keys.map((k) => sp.kit[k].name)).size} drums on ${keys.length} keys (${S.noteName(keys[0])}\u2013${S.noteName(keys[keys.length - 1])})`);
      } else {
        const zs = sp.zones || [], roots = [...new Set(zs.map((z) => z.root))].sort((a, b) => a - b);
        const layers = new Set(zs.map((z) => `${z.vlo == null ? 0 : z.vlo}-${z.vhi == null ? 1 : z.vhi}`)).size;
        if (zs.length) fact("Samples", `${roots.length} note${roots.length > 1 ? "s" : ""} recorded${layers > 1 ? `, each at ${layers} velocities (soft notes darker)` : ""}: ${roots.map((r) => S.noteName(r)).join(", ")}`);
        if (zs.some((z) => z.loop)) fact("Held notes", "looped: they sustain while the key is down");
        else if (zs.length) fact("Held notes", "play out (the sound decays on its own)");
      }
      const t = p.timbre;
      if (t && t.adsr) {
        const a = t.adsr;
        fact("Measured", `attack ${S.fmtSec(a.attack)}, ${a.sustained ? `sustain ${Math.round(100 * a.sustain)} %` : `decays in ${S.fmtSec(a.decay)}`}${t.pitch ? `, ${t.pitch.note}` : ""}`);
        const amp = ((t.harmonics || {}).amp || []).slice(0, 16);
        if (amp.length) {
          const bars = h("div", "rss-harm", el);
          bars.title = "Its harmonics: levels of partials 1, 2, 3\u2026";
          amp.forEach((v) => { const i = h("i", null, bars); i.style.height = Math.max(2, 100 * Math.pow(v || 0, 0.5)) + "%"; i.style.background = S.familyColor(p.family); });
        }
      }
      if ((p.tags || []).length) { const tg = h("div", "rss-tags", el); p.tags.forEach((x) => h("span", null, tg, x)); }
    }
    listenInSong() {
      const s = (this.current || {}).source || {};
      const song = this.songs.find((x) => x.title === s.song);
      if (!song) return;
      this.openSong(song.id).then(() => {
        this.showTab("parts");
        if (s.lane) { this.selectLane(s.lane); this.toggleSolo(s.lane); }
        if (s.start != null) this.player.seek(Math.max(0, s.start - 0.5));
      });
    }

    // ---- keyboard ----------------------------------------------------------------------------------------
    buildKeyboard(recenter) {
      const pg = this.pages.inst, el = pg.kb, p = this.current;
      el.innerHTML = "";
      const sp = (p && p.sampler) || {};
      if (sp.kit) {
        el.classList.add("is-pads");
        const keys = Object.keys(sp.kit).map(Number).sort((a, b) => a - b);
        const seen = new Set();
        for (const k of keys) {
          if (seen.has(sp.kit[k].name)) continue;
          seen.add(sp.kit[k].name);
          const pad = h("button", "rss-pad", el);
          pad.type = "button"; pad.dataset.midi = k;
          pad.innerHTML = `<b>${S.esc(sp.kit[k].name)}</b><span>${S.noteName(k)}</span>`;
          this._press(pad, k);
        }
        pg.oct.textContent = "";
        return;
      }
      el.classList.remove("is-pads");
      const zs = sp.zones || [];
      if (zs.length && recenter) {                        // a new preset: the keyboard over its range
        const lo = Math.min(...zs.map((z) => z.root)), hi = Math.max(...zs.map((z) => z.root));
        const mid = Math.round((lo + hi) / 2) + 12 * ((this.current.controls || {}).octave | 0) * -1;
        this.kbBase = clamp(12 * Math.floor((mid - 6) / 12), 12, 96);
      }
      const n = 29, BLACK = [1, 3, 6, 8, 10];
      const whites = [];
      for (let m = this.kbBase; m < this.kbBase + n; m++) if (!BLACK.includes(m % 12)) whites.push(m);
      const W = 100 / whites.length;
      for (let m = this.kbBase; m < this.kbBase + n; m++) {
        const black = BLACK.includes(m % 12);
        const k = h("div", "rss-key" + (black ? " is-black" : ""), el);
        k.dataset.midi = m;
        const wi = whites.indexOf(black ? m - 1 : m);
        k.style.left = (black ? (wi + 1) * W - W * 0.3 : wi * W) + "%";
        k.style.width = (black ? W * 0.6 : W) + "%";
        const off = m - this.kbBase;
        const lbl = Object.entries(KEYMAP).find(([, v]) => v === off);
        if (lbl) h("span", "rss-key-hint", k, lbl[0] === "Semicolon" ? ";" : lbl[0].slice(3));
        if (m % 12 === 0) h("span", "rss-key-c", k, S.noteName(m));
        this._press(k, m);
      }
      pg.oct.textContent = `${S.noteName(this.kbBase)}\u2013${S.noteName(this.kbBase + n - 1)}`;
    }
    _press(el, m) {
      const down = (e) => { e.preventDefault(); try { el.setPointerCapture(e.pointerId); } catch (err) { /* (a synthetic event) */ } this.noteOn(m); };
      const up = () => this.noteOff(m);
      el.addEventListener("pointerdown", down);
      el.addEventListener("pointerup", up); el.addEventListener("pointercancel", up);
      el.addEventListener("pointerleave", (e) => { if (e.buttons) up(); });
    }
    noteOn(m) {
      this.engine.ensure();
      if (this._needInstrument) this.loadInstrument();
      if (!this.instrument) return;
      if (this.held.has(m)) this.instrument.noteOff(m);
      this.instrument.noteOn(m, this.velocity);
      this.held.set(m, true);
      const k = this.pages.inst.kb.querySelector(`[data-midi="${m}"]`);
      if (k) k.classList.add("is-down");
    }
    noteOff(m) {
      if (!this.held.has(m)) return;
      this.held.delete(m);
      if (this.instrument) this.instrument.noteOff(m);
      const k = this.pages.inst.kb.querySelector(`[data-midi="${m}"]`);
      if (k) k.classList.remove("is-down");
    }
    shiftOctave(d) { this.kbBase = clamp(this.kbBase + 12 * d, 12, 96); this.buildKeyboard(); }
    _keys() {
      root.addEventListener("keydown", (e) => {
        if (!this.el.isConnected || this.el.offsetParent === null) return;             // (hidden: another page of the app)
        if (e.target && /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName) && e.target.type !== "range") return;
        if (this.tab === "create" && this.create.key(e)) return;
        if (e.metaKey || e.ctrlKey || e.altKey) return;
        if (e.code === "Space" && this.tab !== "inst") { e.preventDefault(); this.engine.ensure(); this.player.toggle(); return; }
        if (this.tab !== "inst" && this.tab !== "create") {
          if (this.tab === "parts" && this.djMode && this.analysis) {
            // Macros: 0 All Stems, X Instrumental, A Acapella, D Drums Only, N No Drums
            const macroMap = { Digit0: "all", KeyX: "instrumental", KeyA: "acapella", KeyD: "drums", KeyN: "nodrums" };
            if (macroMap[e.code] && !e.repeat) { e.preventDefault(); this.djMacro(macroMap[e.code]); return; }
            // Dedicated 'O' (Other) and semantic instrument keys (never limited to 1-9!)
            const laneEntry = this.djKeyMap && this.djKeyMap.byCode && this.djKeyMap.byCode.get(e.code);
            if (laneEntry && !e.repeat) { e.preventDefault(); this.djTogglePad(laneEntry.idx, e.shiftKey); return; }
            // Positional 1-9 aliases for quick strip toggling
            const dm = /^Digit([1-9])$/.exec(e.code);
            if (dm && !e.repeat) { e.preventDefault(); this.djTogglePad(parseInt(dm[1], 10) - 1, e.shiftKey); return; }
            // DJ Filter: [ LPF down, ] HPF up, \ Flat reset (supports smooth hold-repeat!)
            if (e.code === "BracketLeft") { e.preventDefault(); const v = clamp((this.player.filterVal || 0) - 0.08, -1, 1); this.player.setFilter(v); this._recordDjAction("filter", v); return; }
            if (e.code === "BracketRight") { e.preventDefault(); const v = clamp((this.player.filterVal || 0) + 0.08, -1, 1); this.player.setFilter(v); this._recordDjAction("filter", v); return; }
            if (e.code === "Backslash" && !e.repeat) { e.preventDefault(); this.player.setFilter(0); this._recordDjAction("filter", 0); return; }
            // Tempo & Key Lock: - slower, = faster, Backspace reset, L toggle Key Lock
            if (e.code === "Minus") { e.preventDefault(); const r = clamp(Math.round(((this.player.rate || 1) - 0.02) * 100) / 100, 0.5, 1.5); this.player.setRate(r); this._recordDjAction("tempo", r); return; }
            if (e.code === "Equal") { e.preventDefault(); const r = clamp(Math.round(((this.player.rate || 1) + 0.02) * 100) / 100, 0.5, 1.5); this.player.setRate(r); this._recordDjAction("tempo", r); return; }
            if (e.code === "Backspace" && !e.repeat) { e.preventDefault(); this.player.setRate(1); this._recordDjAction("tempo", 1); return; }
            if (e.code === "KeyL" && !e.repeat) { e.preventDefault(); this.player.setKeyLock(!this.player.keyLock); this._recordDjAction("keylock", this.player.keyLock); return; }
            // Pitch: , down 1 st, . up 1 st, / reset 0 st
            if (e.code === "Comma") { e.preventDefault(); const st = clamp((this.player.pitchSemitones || 0) - 1, -12, 12); this.player.setPitch(st); this._recordDjAction("pitch", st); return; }
            if (e.code === "Period") { e.preventDefault(); const st = clamp((this.player.pitchSemitones || 0) + 1, -12, 12); this.player.setPitch(st); this._recordDjAction("pitch", st); return; }
            if (e.code === "Slash" && !e.repeat) { e.preventDefault(); this.player.setPitch(0); this._recordDjAction("pitch", 0); return; }
            // Beat Loop cycle (Z): Off -> 4B -> 2B -> 1B -> Off
            if (e.code === "KeyZ" && !e.repeat) {
              e.preventDefault(); this.engine.ensure();
              const seq = { 0: 4, 4: 2, 2: 1, 1: 0, 8: 0 };
              const nextBars = seq[this.player.djLoopBars || 0] ?? 0;
              this.player.setBeatLoop(nextBars); this._recordDjAction("loop", nextBars); return;
            }
            // Auto-DJ Demo toggle (F)
            if (e.code === "KeyF" && !e.repeat) { e.preventDefault(); this.toggleDjAuto(); return; }
            // Hot Cues: Q W E R
            const cq = { KeyQ: 0, KeyW: 1, KeyE: 2, KeyR: 3 }[e.code];
            if (cq != null && !e.repeat) { e.preventDefault(); this.engine.ensure(); this.player.triggerCue(cq); this._recordDjAction("cue", cq); return; }
          }
          if (e.code === "ArrowLeft") { this.player.seek(this.player.time - 5); e.preventDefault(); }
          if (e.code === "ArrowRight") { this.player.seek(this.player.time + 5); e.preventDefault(); }
          return;
        }
        if (e.code === "KeyZ") { this.shiftOctave(-1); return; }
        if (e.code === "KeyX") { this.shiftOctave(1); return; }
        if (e.code === "Escape" && this.instrument) { this.instrument.allOff(true); return; }
        const off = KEYMAP[e.code];
        if (off == null || e.repeat) return;
        if (this.tab === "create") {                          // the computer's keyboard plays (and records) the selected track
          const t = this.create.track(), p = t && this._presetById(t.preset), kit = p && p.sampler && p.sampler.kit;
          const m = kit ? Number(Object.keys(kit).sort((a, b) => a - b)[off]) : this.kbBase + off;
          if (Number.isFinite(m)) { this.engine.ensure(); this.create.liveNote(m, this.velocity, true); this._kmap = Object.assign(this._kmap || {}, { [e.code]: [m, "create"] }); e.preventDefault(); }
          return;
        }
        const sp = (this.current || {}).sampler || {};
        const m = sp.kit ? Number(Object.keys(sp.kit).sort((a, b) => a - b)[off]) : this.kbBase + off;
        if (Number.isFinite(m)) { this.noteOn(m); this._kmap = Object.assign(this._kmap || {}, { [e.code]: [m, "inst"] }); e.preventDefault(); }
      });
      root.addEventListener("keyup", (e) => {
        const k = (this._kmap || {})[e.code];
        if (k == null) return;
        delete this._kmap[e.code];
        if (k[1] === "create") this.create.liveNote(k[0], 0, false); else this.noteOff(k[0]);
      });
      root.addEventListener("blur", () => { for (const m of [...this.held.keys()]) this.noteOff(m); });
    }
    /** A MIDI controller (RSStudio.midi: a device, or the virtual one): notes play the instrument shown --
     *  on Create, the selected track (recorded when armed); knobs turn the Smart Controls. */
    onMidi(ev) {
      if (ev.type === "devices") { this.toast(`MIDI: ${S.midi.inputs().filter((i) => i.id !== "virtual").map((i) => i.name).join(", ") || "no device"}.`, "info", 2500); return; }
      if (!this.el.isConnected || this.el.offsetParent === null) return;
      this.engine.ensure();
      this.midiSeen = (this.midiSeen || 0) + 1;
      if (this.tab === "create") {
        if (ev.type === "noteon") this.create.liveNote(ev.note, ev.velocity, true);
        else if (ev.type === "noteoff") this.create.liveNote(ev.note, 0, false);
        else {
          const t = this.create.track(), ins = t && this.create.seq.instruments.get(t.id);
          if (ins) this._midiControl(ins, ev, false);
        }
        return;
      }
      if (ev.type === "noteon") { const was = this.velocity; this.velocity = ev.velocity; this.noteOn(ev.note); this.velocity = was; }
      else if (ev.type === "noteoff") this.noteOff(ev.note);
      else if (this.instrument) this._midiControl(this.instrument, ev, true);
    }
    _midiControl(ins, ev, knobs) {
      if (ev.type === "bend") { ins.setBend(200 * ev.value); return; }
      if (ev.type !== "cc") return;
      if (ev.controller === 64) { ins.setSustain(ev.value >= 0.5); return; }
      if (ev.controller === 123 || ev.controller === 120) { ins.allOff(true); return; }
      const map = S.MIDI_CC[ev.controller];
      if (!map) return;
      const [k, f] = map, v = f(ev.value);
      if (knobs && this.current) { this.setControl(k, v); if (this.knobs[k]) this.knobs[k].set(v); }
      else ins.setControls({ [k]: v });
    }

    // ---- your libraries ------------------------------------------------------------------------------
    async pickLibrary(title) {
      if (!this.libs.length) { const l = S.store.newLibrary("My library"); await S.store.save(l); this.libs = await S.store.list(); return this.libs[0]; }
      if (this.libs.length === 1) return this.libs[0];
      const names = this.libs.map((l, i) => `${i + 1}. ${l.name}`).join("\n");
      const ans = root.prompt(`${title || "Which library?"}\n${names}`, "1");
      const i = parseInt(ans, 10) - 1;
      return this.libs[i] || null;
    }
    async saveToLibrary(p, lib, quiet) {
      if (!p) return;
      try {
        lib = lib || (await this.pickLibrary("Save it in which library?"));
        if (!lib) return;
        const q = await S.selfContained(p === this.current ? this.current : p);
        q.family = "My library";
        if (this.edited && p === this.current) q.name = q.name.replace(/( \(edited\))?$/, " (edited)");
        if (this.allPresets().some((x) => x.id === q.id)) q.id = S.slug(q.name) + "-" + Date.now().toString(36);   // (ids stay unique)
        q.savedFrom = p.id;
        lib.presets.push(q);
        await S.store.save(lib);
        await this.refreshLibraries();
        if (p === this.current || this.tab === "inst") { this.family = "My library"; this.select(q.id, true); }
        if (!quiet) this.toast(`\u201c${q.name}\u201d is in \u201c${lib.name}\u201d.`, "ok");
        return q;
      } catch (e) { this.toast(`Could not save it: ${e.message} (the browser's storage may be full).`, "error", 8000); }
    }
    async newLibrary() {
      const name = root.prompt("Name of the new library:", `My library ${this.libs.length + 1}`);
      if (!name) return;
      await S.store.save(S.store.newLibrary(name.trim().slice(0, 80)));
      this.family = "My library";
      await this.refreshLibraries();
      this.toast(`Library \u201c${name}\u201d made: save presets into it with \u2605 Save.`, "ok");
    }
    async renameLibrary(lib) {
      const name = root.prompt("Rename the library:", lib.name);
      if (!name) return;
      lib.name = name.trim().slice(0, 80);
      await S.store.save(lib);
      await this.refreshLibraries();
    }
    async deleteLibrary(lib) {
      if (!root.confirm(`Delete the library \u201c${lib.name}\u201d and its ${lib.presets.length} preset(s)?`)) return;
      await S.store.remove(lib.id);
      await this.refreshLibraries();
    }
    async removePreset() {
      const p = this.original;
      if (!p || !p._lib) return;
      const lib = this.libs.find((l) => l.id === p._lib);
      if (!lib || !root.confirm(`Remove \u201c${p.name}\u201d from \u201c${lib.name}\u201d?`)) return;
      lib.presets = lib.presets.filter((x) => x.id !== p.id);
      await S.store.save(lib);
      await this.refreshLibraries();
      this.select((lib.presets[0] || this.presets[0]).id);
    }
    async exportLibrary() {
      try {
        let name, presets;
        if (this.family === "My library") {
          const lib = await this.pickLibrary("Export which library?");
          if (!lib) return;
          name = lib.name; presets = lib.presets;
        } else {
          name = this.family === "From songs" ? "Instruments from songs" : `RockShiny ${this.family}`;
          presets = this.allPresets().filter((p) => p.family === this.family && !p._lib);
        }
        this.toast(`Packing ${presets.length} preset(s)\u2026`, "info");
        const pack = await S.makePack(name, presets);
        S.download(S.slug(name) + ".rspack.json", JSON.stringify(pack));
        this.toast(`\u201c${name}\u201d: ${presets.length} preset(s) downloaded as a pack.`, "ok");
      } catch (e) { this.toast(`Could not export: ${e.message}`, "error"); }
    }
    async importPackFile(f) {
      try {
        const lib = S.readPack(JSON.parse(await f.text()));
        await S.store.save(lib);
        this.family = "My library";
        await this.refreshLibraries();
        this.showTab("inst");
        this.select(lib.presets[0].id);
        this.toast(`Imported \u201c${lib.name}\u201d: ${lib.presets.length} preset(s).`, "ok");
      } catch (e) { this.toast(`${f.name}: ${e.message}`, "error", 8000); }
    }

    // ---- Tutorial page -----------------------------------------------------------------------------------
    buildTutorialPage(sec) {
      const wrap = h("div", "rss-tut-wrap", sec);
      const hero = h("div", "rss-tut-hero", wrap);
      const htext = h("div", "rss-tut-hero-text", hero);
      h("div", "rss-tut-kicker", htext, "Interactive Guide");
      h("h2", null, htext, "Welcome to RockShiny Studio");
      h("p", null, htext, "Separate any song with Demucs v4 into sample-accurate stems, pull synths, strings & pads out of the Other stem, extract playable sampler presets and Standard MIDI files, and build tracks in the browser.");
      const stats = (this.tutStatsEl = h("div", "rss-tut-stats", htext, ""));
      const hacts = h("div", "rss-tut-hero-actions", hero);
      this.btn(hacts, "Start 12-step guided tour", "spark", () => this.tour.start(), "Launch the interactive spotlight tour across all 4 steps", "is-accent");
      const docLink = h("a", "rss-btn", hacts, "Open full documentation \u2197");
      docLink.href = (S.base || "") + "docs/index.html";
      docLink.target = "_blank"; docLink.rel = "noopener";
      this.btn(hacts, "Back to Studio", "play", () => this.showTab("song"), "Return to step 1: Song");

      const grid = h("div", "rss-tut-grid", wrap);
      const steps = [
        { num: "1", title: "Song \u2014 Listen, Select & Take Apart", tab: "song",
          body: "Pick any built-in song or drag-and-drop your own MP3, M4A, WAV, FLAC, or Ogg anywhere on the page. Scrub the waveform, drag to highlight a region and click Loop, click Make a preset to turn a single note into a playable instrument right in the browser, or click Take it apart to run Demucs v4.",
          bullets: ["Play/pause from the song tile or press Space", "Drag waveform to loop or capture a one-note sampler preset", "Drop .mid files anywhere to import directly into Create"] },
        { num: "2", title: "Components \u2014 Stems, Smart Other & MIDI", tab: "parts",
          body: "Demucs v4 splits Vocals, Bass, Guitar, Piano, Drums (factorized into Kick, Snare, Hi-hat, Percussion), and Other. Our upgraded Other engine sub-separates pitched instruments (Strings, Pads, Synth Leads, Plucks) out of Other with exact harmonic-comb masks and extracts playable presets for them.",
          bullets: ["Click All components to verify the \u2212140 dB exact-sum gold test", "Toggle DJ Mode for live stem pads (1\u20139), macros, filter, tempo, beat loops & hot cues (Q W E R)", "Click Export MIDI or Send to Create to turn separated lanes into MIDI tracks"] },
        { num: "3", title: "Instruments \u2014 220+ Presets & Smart Controls", tab: "inst",
          body: "Explore multi-sampled instruments across 12 families (Keyboards, Mallets, Guitars, Bass, Strings, Brass, Woodwinds, Synths, Voices, World, Drums, Percussion), every instrument extracted from songs, and your own IndexedDB libraries.",
          bullets: ["Shape Envelope, Tone, Drive, Chorus, Reverb, Vibrato with Smart Controls", "Play with mouse, computer keyboard (A W S E D\u2026), or Web MIDI hardware", "Save edits (\u2605 Save) and share libraries as .rspack.json files"] },
        { num: "4", title: "Create \u2014 Riffs, Piano Roll & DAW Export", tab: "create",
          body: "Arrange 180+ standard and song-extracted riffs, or separated song lanes, on a multi-track timeline. Edit notes in the piano roll (or drum grid for kits), record live from a MIDI keyboard with quantization, and export finished tracks.",
          bullets: ["Export stereo WAV audio, Standard MIDI (.mid), or Project (.json)", "Import external .mid files via Export \u2192 Import MIDI or drag-and-drop", "Save custom clip patterns as reusable riffs in My riffs"] },
      ];
      for (const st of steps) {
        const card = h("article", "rss-tut-card", grid);
        const top = h("div", "rss-tut-card-top", card);
        h("span", "rss-tut-num", top, st.num);
        h("h3", null, top, st.title);
        h("p", null, card, st.body);
        const ul = h("ul", null, card);
        st.bullets.forEach((b) => h("li", null, ul, b));
        const foot = h("div", "rss-tut-card-foot", card);
        this.btn(foot, `Open step ${st.num} \u2192`, "play", () => this.showTab(st.tab), `Jump to step ${st.num}`, "rss-small");
      }

      const refRow = h("div", "rss-tut-refs", wrap);
      const kbCard = h("div", "rss-tut-card", refRow);
      h("h3", null, kbCard, "Keyboard & MIDI Controls");
      const ktbl = h("dl", "rss-tut-dl", kbCard);
      [
        ["Space", "Play / pause song or sequencer"],
        ["\u2190 / \u2192", "Seek \u00b15 seconds on waveform"],
        ["1\u20139 / Shift+1\u20139 / 0", "DJ Mode: toggle stem pads, instant-solo, or drop all stems in"],
        ["Q / W / E / R", "DJ Mode: set or jump to Hot Cues 1\u20134 (right-click to clear)"],
        ["A W S E D F T G Y H U J K", "Play instrument notes (Z / X shift octave)"],
        ["CC 64 / Pitch Bend", "Sustain pedal & \u00b12 semitone pitch bend"],
        ["CC 1 / 7 / 74 / 71", "Vibrato, Volume, Tone cutoff, Resonance"],
        ["CC 73 / 72 / 91 / 93 / 94", "Attack, Release, Reverb, Chorus, Drive"],
      ].forEach(([k, v]) => { h("dt", null, ktbl, k); h("dd", null, ktbl, v); });

      const cliCard = h("div", "rss-tut-card", refRow);
      h("h3", null, cliCard, "Demucs v4 Pipeline & CLI Shortcuts");
      h("p", null, cliCard, "When running via ./run.sh (local Python server) or ./run.sh app (Shiny), uploads run Demucs v4 locally using the weights in models/demucs/.");
      const pre = h("pre", "rss-tut-code", cliCard,
        "./run.sh                             # Web Studio (http://127.0.0.1:8765)\n" +
        "./run.sh app                         # Shiny app (http://127.0.0.1:8000)\n" +
        "./run.sh midi song.mp3 -o song.mid   # Demucs v4 -> Standard MIDI (.mid)\n" +
        "./run.sh decompose song.mp3 -o out/  # Stems, Other sub-lanes & presets\n" +
        "./run.sh check                       # Verify Python, FFmpeg & Demucs v4");
      void pre;
      void stats;
      return { root: sec };
    }
    updateTutorialStats() {
      if (!this.tutStatsEl) return;
      const np = this.allPresets().length, ns = this.songs.length, nr = S.riffs ? S.riffs().length : 0;
      this.tutStatsEl.innerHTML = `<span><b>${np}</b> presets</span><span><b>${ns}</b> songs</span><span><b>${nr}</b> riffs</span><span><b>Demucs v4</b> htdemucs_ft + 6s</span>`;
    }
  }
  S.App = App;

  function hash(s) { let x = 0; for (const c of String(s)) x = (x * 31 + c.charCodeAt(0)) | 0; return x; }
  const KEYMAP = { KeyA: 0, KeyW: 1, KeyS: 2, KeyE: 3, KeyD: 4, KeyF: 5, KeyT: 6, KeyG: 7, KeyY: 8, KeyH: 9,
                   KeyU: 10, KeyJ: 11, KeyK: 12, KeyO: 13, KeyL: 14, KeyP: 15, Semicolon: 16 };
  S.KEYMAP = KEYMAP;
  const ICONS = {
    play: '<path d="M7 4.5v15l13-7.5z"/>', pause: '<path d="M6 4h4.5v16H6zm7.5 0H18v16h-4.5z"/>', stop: '<path d="M6 6h12v12H6z"/>',
    loop: '<path d="M7 7h10l-2-2 1.4-1.4L20.8 8l-4.4 4.4L15 11l2-2H7v3H5V9a2 2 0 0 1 2-2zm10 10H7l2 2-1.4 1.4L3.2 16l4.4-4.4L9 13l-2 2h10v-3h2v3a2 2 0 0 1-2 2z"/>',
    open: '<path d="M4 5h6l2 2h8v3H6.5L4 18V5zm2.5 7H22l-3 8H3.5z"/>', split: '<path d="M3 5h18v3H3zm0 5h11v3H3zm0 5h15v3H3z"/>',
    parts: '<path d="M3 4h3v16H3zm5 4h3v12H8zm5-3h3v15h-3zm5 6h3v9h-3z"/>', spark: '<path d="M12 2l2.2 6.3L20.5 10l-6.3 1.7L12 18l-2.2-6.3L3.5 10l6.3-1.7zM19 15l1 2.6 2.6 1-2.6.9-1 2.5-.9-2.5-2.6-.9 2.6-1z"/>',
    wave: '<path d="M2 11h2v2H2zm3-3h2v8H5zm3-4h2v16H8zm3 5h2v6h-2zm3-3h2v12h-2zm3 4h2v4h-2zm3-1h2v6h-2z"/>',
    keys: '<path d="M3 5h18v14H3zm2 2v10h2.5v-4H7V7zm4.5 0v6H9v4h3V7zm3.5 0v6h-.5v4h3v-4H16V7z"/>',
    star: '<path d="M12 2.5l2.9 6.2 6.8.8-5 4.7 1.3 6.7L12 17.6l-6 3.3 1.3-6.7-5-4.7 6.8-.8z"/>',
    reset: '<path d="M12 5a7 7 0 1 1-6.6 4.7l1.9.7A5 5 0 1 0 12 7v3L7.5 6 12 2z"/>', trash: '<path d="M9 3h6l1 2h4v2H4V5h4zm-3 6h12l-1 12H7z"/>',
    plus: '<path d="M11 5h2v6h6v2h-6v6h-2v-6H5v-2h6z"/>', save: '<path d="M5 3h11l3 3v15H5zm3 2v5h7V5zm4 9a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z"/>',
    up: '<path d="M12 6l7 8h-5v5h-4v-5H5z"/>', down: '<path d="M12 18l-7-8h5V5h4v5h5z"/>',
    rec: '<circle cx="12" cy="12" r="6.5"/>', metro: '<path d="M10 3h4l4.5 17h-13zm1.4 2L8.3 18h7.4l-1.2-4.6-3.8 3.2-1-1.1 4.3-3.7L12.6 5z"/>',
    midi: '<path d="M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18zm0 2a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM8 10.5a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4zm8 0a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4zM9.6 7a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4zm4.8 0a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4zM12 6a1.2 1.2 0 1 1 0 2.4A1.2 1.2 0 0 1 12 6z"/>',
    grid: '<path d="M3 3h8v8H3zm10 0h8v8h-8zM3 13h8v8H3zm10 0h8v8h-8z"/>',
    tutorial: '<path d="M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18zm-1 13v2h2v-2zm1-9a3.5 3.5 0 0 0-3.5 3.5h2A1.5 1.5 0 1 1 12 12c-.8 0-1 .5-1 1v1.5h2v-.8A3.5 3.5 0 0 0 12 7z"/>',
  };
  S.ICONS = ICONS;

  // ---- the guided tour ---------------------------------------------------------------------------------
  const STEPS = [
    { tab: "song", sel: ".rss-tabs", title: "Four steps", text: "RockShiny Studio takes songs apart into their instruments and lets you play them and make your own. 1 Song: listen. 2 Components: the instruments found. 3 Instruments: play them, and every other preset of the library. 4 Create: riffs into songs." },
    { tab: "song", sel: ".rss-songs", title: "1 \u00b7 Pick a song", text: "The library's songs are here, already taken apart. Open your own file (MP3, M4A, WAV\u2026) or drop it on the page." },
    { tab: "song", sel: ".rss-listen .rss-wave-wrap", title: "Listen to the original", text: "Play it with the button or the Space bar; click the waveform to jump, drag across it to select a part and loop it." },
    { tab: "song", sel: ".rss-song-actions", title: "Take it apart, or keep a sound", text: "\u201cTake it apart\u201d finds the instruments of a song (needs Python: python3 -m rockshiny_studio, or the Shiny app). \u201cMake a preset from the selection\u201d turns one selected note into an instrument, right in the browser." },
    { tab: "parts", sel: ".rss-lanes", title: "2 \u00b7 The components", text: "One lane per instrument found: its notes (or drum hits) under the song. S soloes a lane (only it is heard), M mutes it, \u266a plays it with its preset instead of the recording \u2014 or with another instrument, picked in the lane's panel." },
    { tab: "parts", sel: ".rss-lane-info", title: "A component's sound", text: "Its range, how clean it came out, its envelope and harmonics, and the preset made of its own notes: \u201cPlay its preset\u201d opens it." },
    { tab: "inst", sel: ".rss-library", title: "3 \u00b7 The library", text: "Families (Keyboards, Guitars, Bass, Strings, Brass, Synths, Drums\u2026) and their versions, the instruments from songs, and your own libraries \u2014 new, import, export as packs." },
    { tab: "inst", sel: ".rss-knobs", title: "Smart Controls", text: "Shape the sound: attack and release, tone, drive, chorus, reverb, vibrato. Double-click a knob to reset it. \u2605 Save keeps your version." },
    { tab: "inst", sel: ".rss-kb-panel", title: "Play it", text: "Click the keys or use your computer keyboard (A W S E D \u2026; Z / X change octave), or a MIDI keyboard (Web MIDI). Drum kits get pads. The ? buttons explain each panel any time." },
    { tab: "create", sel: ".rsc-browser", title: "4 \u00b7 Riffs", text: "Grooves, bass lines, guitar parts, piano comping, arpeggios \u2026 and the riffs of the songs taken apart. \u25b6 listens, + puts one in your song." },
    { tab: "create", sel: ".rsc-arrange", title: "Your song", text: "A track per instrument, clips along the bars: drag them, stretch them, loop, record from a MIDI keyboard, export a WAV or a MIDI file." },
    { tab: "create", sel: ".rsc-editor", title: "Edit the notes", text: "The selected clip in a piano roll (drum kits: a grid of their pieces). Click to add, drag to move, double-click to remove; save a pattern as your own riff." },
  ];
  class Tour {
    constructor(app) { this.app = app; this.i = -1; }
    start() { this.i = 0; this.show(); }
    stop() {
      this.i = -1;
      const o = this.app.el.querySelector(".rss-tour");
      if (o) o.remove();
      this.app.saveSettings({ toured: true });
    }
    show() {
      const app = this.app, st = STEPS[this.i];
      if (!st) { this.stop(); return; }
      app.showTab(st.tab);
      let o = app.el.querySelector(".rss-tour");
      if (!o) {
        o = h("div", "rss-tour", app.el);
        o.innerHTML = '<div class="rss-tour-hole"></div><div class="rss-tour-card" role="dialog" aria-live="polite"><div class="rss-tour-n"></div><b></b><p></p>' +
          '<div class="rss-tour-btns"><button type="button" data-t="skip">Skip</button><span></span><button type="button" data-t="back">Back</button>' +
          '<button type="button" data-t="next" class="is-accent">Next</button></div></div>';
        o.addEventListener("click", (e) => {
          const t = e.target.dataset.t;
          if (t === "skip") this.stop();
          else if (t === "back") { this.i = Math.max(0, this.i - 1); this.show(); }
          else if (t === "next") { this.i++; this.show(); }
        });
      }
      requestAnimationFrame(() => {
        const target = app.el.querySelector(st.sel), R = app.el.getBoundingClientRect();
        const hole = o.querySelector(".rss-tour-hole"), card = o.querySelector(".rss-tour-card");
        if (target) {
          const r = target.getBoundingClientRect();
          Object.assign(hole.style, { left: r.left - R.left - 6 + "px", top: r.top - R.top - 6 + "px", width: r.width + 12 + "px", height: r.height + 12 + "px" });
          const below = r.bottom - R.top + 14, above = r.top - R.top - 214;
          if (below + 200 < R.height) { card.style.left = Math.min(R.width - 360, Math.max(10, r.left - R.left)) + "px"; card.style.top = below + "px"; }
          else if (above > 10) { card.style.left = Math.min(R.width - 360, Math.max(10, r.left - R.left)) + "px"; card.style.top = above + "px"; }
          else {                                               // a tall target: beside it
            const right = r.right - R.left + 16;
            card.style.left = (right + 360 < R.width ? right : Math.max(10, r.left - R.left - 366)) + "px";
            card.style.top = Math.max(10, Math.min(R.height - 220, r.top - R.top + r.height / 2 - 100)) + "px";
          }
        }
        o.querySelector(".rss-tour-n").textContent = `${this.i + 1} / ${STEPS.length}`;
        o.querySelector("b").textContent = st.title;
        o.querySelector("p").textContent = st.text;
        o.querySelector("[data-t=back]").disabled = this.i === 0;
        o.querySelector("[data-t=next]").textContent = this.i === STEPS.length - 1 ? "Done" : "Next";
      });
    }
  }
  S.TOUR = STEPS;

  /** Start the Studio in an element. */
  S.start = function (el, opts) {
    el = el || document.getElementById("rs-studio");
    const app = new App(el, opts);
    S.app = app;
    return app;
  };
})(window);
