/* ---------------------------------------------------------------------------
 * studio-dj-demos.js -- RockShiny Studio: DJ Mode keyboard map, 24 DJ Styles /
 * Approaches, featured songs with synced lyrics, and the live DJ Cue Highway.
 *
 *   RSStudio.DJ_KEYS                  global DJ control shortcuts (macros, filter, tempo, pitch, key lock)
 *   RSStudio.djKeysFor(lanes)         per-song instrument key map (dedicated O for "Other", semantic letters, no 1-9 cap)
 *   RSStudio.DJ_STYLES                24 distinct DJ approaches / styles selectable on ANY song
 *   RSStudio.DJ_DEMOS                 featured song metadata, synced lyrics, and signature charts
 *   RSStudio.djDemoFor(song, an, sty) builds a hydrated DJ Demo for any song + any of the 24 styles
 *   RSStudio.drawDjHighway(...)       renders the live scrolling DJ Cue Highway canvas
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});

  // ---- Expanded DJ keyboard layout (zero collisions across the whole keyboard) ----------------------
  //   Stems:      V Vocals · B Bass · G Guitar · P Piano · K Kick · S Snare · H Hi-hat · C Percussion
  //               Y Pad/Strings · U Synth Lead · I Synth Keys · O Other (ALWAYS dedicated!)
  //               (Plus 1-9 still toggle strips 1-9 as positional aliases.)
  //   Macros:     0 All Stems (Drop!) · A Acapella · D Drums Only · N No Drums · X Instrumental
  //   DJ Filter:  [ LPF sweep · ] HPF sweep · \ Flat reset
  //   Tempo:      - Slower · = Faster · Backspace 1.00x · L Key Lock (keep pitch)
  //   Pitch:      , -1 st · . +1 st · / 0 st reset
  //   Hot Cues:   Q W E R
  //   Loop / DJ:  Z beat loop cycle · F Auto-DJ Demo toggle
  S.DJ_KEYS = {
    macros: {
      all: { key: "0", code: "Digit0", label: "All Stems" },
      instrumental: { key: "X", code: "KeyX", label: "Instrumental" },
      acapella: { key: "A", code: "KeyA", label: "Acapella" },
      drums: { key: "D", code: "KeyD", label: "Drums Only" },
      nodrums: { key: "N", code: "KeyN", label: "No Drums" },
    },
    filter: {
      lpf: { key: "[", code: "BracketLeft" },
      hpf: { key: "]", code: "BracketRight" },
      reset: { key: "\\", code: "Backslash" },
    },
    tempo: {
      down: { key: "-", code: "Minus" },
      up: { key: "=", code: "Equal" },
      reset: { key: "\u232b", code: "Backspace" },
      keyLock: { key: "L", code: "KeyL" },
    },
    pitch: {
      down: { key: ",", code: "Comma" },
      up: { key: ".", code: "Period" },
      reset: { key: "/", code: "Slash" },
    },
    loop: { toggle4: { key: "Z", code: "KeyZ" } },
    demo: { auto: { key: "F", code: "KeyF" } },
  };

  const SEMANTIC_LANE_KEYS = {
    vocals: ["V", "KeyV"],
    bass: ["B", "KeyB"],
    guitar: ["G", "KeyG"],
    piano: ["P", "KeyP"],
    kick: ["K", "KeyK"],
    snare: ["S", "KeyS"],
    hat: ["H", "KeyH"],
    percussion: ["C", "KeyC"],
    "other-pad": ["Y", "KeyY"],
    "other-lead": ["U", "KeyU"],
    "other-keys": ["I", "KeyI"],
    other: ["O", "KeyO"],
  };
  const FALLBACK_LANE_KEYS = [
    ["J", "KeyJ"],
    ["T", "KeyT"],
    ["M", "KeyM"],
    ["1", "Digit1"],
    ["2", "Digit2"],
    ["3", "Digit3"],
    ["4", "Digit4"],
    ["5", "Digit5"],
    ["6", "Digit6"],
    ["7", "Digit7"],
    ["8", "Digit8"],
    ["9", "Digit9"],
  ];

  /** Assign a dedicated, collision-free keyboard key to every lane (always 'O' for Other). */
  S.djKeysFor = function (lanes) {
    const byLaneId = new Map();
    const byCode = new Map();
    const usedCodes = new Set();
    const list = lanes || [];

    // Reserve 'O' strictly for the residual / "other" lane first.
    list.forEach((ln, idx) => {
      if (ln.id === "other" || ln.residual) {
        const entry = { key: "O", code: "KeyO", idx, lane: ln, dedicatedOther: true };
        byLaneId.set(ln.id, entry);
        byCode.set("KeyO", entry);
        usedCodes.add("KeyO");
      }
    });

    // Assign semantic keys for known instrument lanes.
    list.forEach((ln, idx) => {
      if (byLaneId.has(ln.id)) return;
      const pref = SEMANTIC_LANE_KEYS[ln.id];
      if (pref && !usedCodes.has(pref[1])) {
        const entry = { key: pref[0], code: pref[1], idx, lane: ln, dedicatedOther: false };
        byLaneId.set(ln.id, entry);
        byCode.set(pref[1], entry);
        usedCodes.add(pref[1]);
      }
    });

    // Assign fallback keys to any remaining custom/extra lanes.
    list.forEach((ln, idx) => {
      if (byLaneId.has(ln.id)) return;
      const fb = FALLBACK_LANE_KEYS.find(([, code]) => !usedCodes.has(code));
      if (fb) {
        const entry = { key: fb[0], code: fb[1], idx, lane: ln, dedicatedOther: false };
        byLaneId.set(ln.id, entry);
        byCode.set(fb[1], entry);
        usedCodes.add(fb[1]);
      }
    });

    return { byLaneId, byCode };
  };

  // ---- 24 Distinct DJ Styles / Approaches ---------------------------------------------------------
  S.DJ_STYLES = [
    { id: "signature", name: "Signature Club Set", group: "Featured", desc: "Full choreographed remix: acapella tension, HPF risers, stem cuts & Key Lock drops." },
    { id: "acapella-drop", name: "Acapella Drop Hunter", group: "Vocals & Drops", desc: "Repeatedly strips to pure Acapella (A) right before hooks, then slams All Stems (0) on the 1." },
    { id: "hpf-riser", name: "HPF Tension & Release", group: "Filter Craft", desc: "Sweeps High-Pass (]) into thin air while cutting Kick (K), then slams Flat (\\) on the drop." },
    { id: "lpf-dive", name: "Underwater LPF Dive", group: "Filter Craft", desc: "Submerges verses in warm deep Low-Pass ([), bursting crystal-clear (\\) on every chorus." },
    { id: "filter-pendulum", name: "Filter Pendulum", group: "Filter Craft", desc: "Alternates warm LPF dips ([) and crisp HPF risers (]) phrase by phrase." },
    { id: "kick-tease", name: "Kick Tease & Fakeout", group: "Drum Control", desc: "Pulls the Kick (K) out for 4 bars of tension, then slams it back on the downbeat." },
    { id: "drum-break", name: "Drum & Percussion Break", group: "Drum Control", desc: "Cuts to Drums Only (D), isolates Snare (S) & Hi-Hat (H), then drops the whole band back in." },
    { id: "other-sculptor", name: "Other-Stem Sculptor", group: "Stem Surgery", desc: "Spotlights the dedicated O (Other) key: carves out residual synths/ambience and swells them back." },
    { id: "bass-dropper", name: "Sub-Bass Dropper", group: "Low-End", desc: "Kills Bass (B) on pre-chorus tension bars so the low-end hits twice as hard on the drop." },
    { id: "crowd-singalong", name: "Crowd Singalong Cut", group: "Vocals & Drops", desc: "Mutes Vocals (V) on iconic chorus lines so the crowd sings, then punches Vocals back in." },
    { id: "dub-mix", name: "Dub & Echo Strip", group: "Remix Styles", desc: "Instrumental (X) base with Vocal (V) stabs, deep LPF ([) washes, and Snare (S)/Other (O) cuts." },
    { id: "floating-breakdown", name: "Floating Breakdown", group: "Melodic", desc: "Drops into weightless No Drums (N) melodic passages before bringing full percussion back (0)." },
    { id: "keylock-ramp", name: "Key Lock Turbo Ramp", group: "Tempo & Pitch", desc: "Locks Pitch (L) and ramps Tempo (=) from 1.00x up to 1.14x without changing key!" },
    { id: "slowed-vibe", name: "Slowed & Deep Vibe", group: "Tempo & Pitch", desc: "Drags Tempo down (-) to 0.86x with deep Pitch (-2 st) and warm LPF ([) sweeps." },
    { id: "nightcore-flip", name: "Nightcore Hyper Flip", group: "Tempo & Pitch", desc: "Unlocks Key Lock, boosts Tempo to 1.18x + Pitch +2 st with rapid Kick/Vocal punches." },
    { id: "pitch-mashup", name: "Harmonic Pitch Mashup", group: "Tempo & Pitch", desc: "Keeps Tempo locked while shifting Pitch live (+2, +3, -2, 0 st) on phrase boundaries." },
    { id: "vinyl-brake", name: "Vinyl Brake & Slam", group: "Turntablism", desc: "Simulates a turntable power-down (Key Lock off, slow tempo + LPF), then snaps back to full speed!" },
    { id: "loop-stutter", name: "Beat-Loop Stutter Build", group: "Looping & Cues", desc: "Builds energy with 4-bar -> 2-bar -> 1-bar Beat Loops + HPF sweep, releasing straight into the drop." },
    { id: "cue-juggler", name: "Hot-Cue Juggler", group: "Looping & Cues", desc: "Drops Hot Cues (Q W E R) across key moments and mixes rapid stem flips around them." },
    { id: "strip-minimal", name: "Minimalist Layer Build", group: "Stem Surgery", desc: "Strips down to Kick + Bass, then rebuilds the track instrument by instrument (+O, +H, +G, +V)." },
    { id: "lead-spotlight", name: "Guitar & Lead Spotlight", group: "Melodic", desc: "Carves away backing Other (O) and Vocals (V) to put Guitar (G), Piano (P), or Lead (U) front and center." },
    { id: "chaos-glitch", name: "Chaos Arcade Remix", group: "Challenge", desc: "Rapid-fire 2-bar stem punches, filter stabs, Acapella flicks, and pitch jumps — fast highway mode!" },
    { id: "festival-mainstage", name: "Festival Mainstage", group: "Featured", desc: "Classic big-room formula: No Drums -> Acapella -> Key Lock +5% -> max HPF riser -> MASSIVE DROP!" },
    { id: "lofi-chill", name: "Lo-Fi Lounge Cut", group: "Remix Styles", desc: "Slows to 0.90x with Key Lock (L), trims sharp Hi-Hat (H) & Percussion (C), and warms with LPF ([)." },
  ];

  // ---- Featured DJ Demo songs (with synced lyrics from the attached .lrc files) -------------------
  S.DJ_DEMOS = {
    "cest-beau-la-bourgeoisie-radio": {
      id: "cest-beau-la-bourgeoisie-radio",
      title: "C'est beau la bourgeoisie (Radio Edit)",
      artist: "Discobitch",
      bpm: 128,
      downbeat: 0.85,
      drops: [48.0, 67.5, 108.5, 175.3],
      breakdowns: [16.0, 41.5, 97.8, 142.5, 159.6],
      tagline: "Electro House Drop & Filter Showcase \u00b7 128 BPM",
      featured: true,
      lyrics: [
        [2.24, "I'm a bitch"],
        [6.07, "I'm a bitch"],
        [9.48, "C'est pour la petite bourgeoisie qui boit du champagne"],
        [13.76, "C'est pour tous les quotas fran\u00e7ais que j'parle plus anglais"],
        [17.97, "I'm not crazy, I'm just fond of you"],
        [21.76, "And all the piles of money that grows next to you"],
        [24.56, "C'est pour la petite bourgeoisie qui fl\u00e2ne \u00e0 Hawa\u00ef"],
        [28.76, "Qui s'paie les bulles diamant, la coupe de champagne"],
        [33.03, "I'm not crazy, I'm just fond of you"],
        [36.7, "And all the piles of money that grows next to you, you, you, you, you"],
        [41.54, "Just recordin' that track for all the bitches out there"],
        [45.76, "Shakin' their ass like they just don't care"],
        [50.64, "Like they just don't care"],
        [53.58, "T'as pass\u00e9 ta vie \u00e0 prendre ton temps"],
        [57.23, "Du fric en masse que tu caches dans tes gants"],
        [61.02, "Craqu\u00e9 jusqu'aux dents, tu claques la caisse des parents"],
        [64.64, "Pour rentrer dans les soir\u00e9es c\u00e9lib' moins d'30 ans"],
        [67.5, "C'est pour la petite bourgeoisie qui boit du champagne"],
        [71.79, "C'est pour tous les quotas fran\u00e7ais que j'parle plus anglais"],
        [76.08, "I'm not crazy, I'm just fond of you"],
        [79.72, "And all the piles of money that grows next to you"],
        [82.63, "C'est pour la petite bourgeoisie qui fl\u00e2ne \u00e0 Hawa\u00ef"],
        [86.82, "Qui s'paie les bulles diamant, la coupe de champagne"],
        [90.92, "I'm not crazy, I'm just fond of you"],
        [94.89, "And all the piles of money that grows next to you"],
        [97.82, "I'm a bitch"],
        [105.33, "I'm a bitch"],
        [109.17, "I'm a bitch"],
        [113.45, "La coupe or massif, tu comptes pas le prix dedans"],
        [117.33, "Faudra pas trimer pour t'faire cracher l'billet d'100"],
        [121.03, "Y a des choses qui n'ont pas de prix"],
        [124.88, "Comme le dernier sac Versace, ah"],
        [127.69, "I'm just recordin' that track for all the bitches out there"],
        [131.9, "Shakin' their ass like they just don't care"],
        [136.94, "Like they just don't care (la-la-la-la-la)"],
        [142.67, "I'm just recording a track for all the bitches out there"],
        [147.07, "Shakin' their ass like they just don't care (ooh, aye-aye)"],
        [152.29, "They just don't care (ooh, aye-aye)"],
        [156.12, "They just don't care"],
        [159.68, "J'aimerais boire un v-, un, un verre, de boisson, de champagne"],
        [167.89, "C'est pour la petite"],
        [171.87, "Qui boit du champa-pa-pagne, pa-pa-pagne"],
        [175.33, "C'est pour la petite bourgeoisie qui boit du champagne"],
        [179.64, "C'est pour tous les quotas fran\u00e7ais que j'parle plus anglais"],
        [183.95, "I'm not crazy, I'm just fond of you"],
        [187.68, "And all the piles of money that grows next to you"],
        [190.45, "C'est pour la petite bourgeoisie qui fl\u00e2ne \u00e0 Hawa\u00ef"],
        [194.7, "Qui s'paie les bulles diamant, la coupe de champagne"],
        [199.89, "Dans la coupe de champagne"],
        [203.54, "Dans la coupe de champagne"],
      ],
      cues: [
        { t: 2.0, end: 8.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Strip the 'Other' ambience — let the raw intro kick & vocal breathe", color: "#ff7a45" },
        { t: 9.4, end: 15.5, kind: "unmute", lane: "other", badge: "BRING OTHER", text: "Bring 'Other' back in as the French vocal enters!", color: "#46c878" },
        { t: 17.8, end: 24.0, kind: "filter", filter: -0.5, badge: "LPF WARM", text: "Hold [ to sweep Low-Pass warm over the bassline groove", color: "#2bb3a3" },
        { t: 24.5, kind: "filter", filter: 0, badge: "FILTER FLAT", text: "Snap filter back to Flat (\\) on 'C'est pour la petite bourgeoisie'", color: "#2bb3a3" },
        { t: 33.0, end: 41.0, kind: "mute", lane: "bass", badge: "KILL BASS", text: "Cut Bass to build tension before the pre-drop hook!", color: "#6c7cff" },
        { t: 41.5, end: 47.6, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA — let 'Shakin' their ass...' float solo!", color: "#e0566b" },
        { t: 45.2, end: 47.8, kind: "filter", filter: 0.58, badge: "HPF RISE", text: "Push HPF up (]) for a huge club riser right before the kick hits!", color: "#2bb3a3" },
        { t: 48.0, kind: "drop", macro: "all", filter: 0, badge: "DROP #1!", text: "SLAM THE DROP! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 67.5, end: 75.5, kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick out for 4 bars of chorus groove — tease the crowd!", color: "#ff7a45" },
        { t: 75.5, kind: "unmute", lane: "kick", badge: "KICK BACK!", text: "Slam Kick back in on 'I'm not crazy'!", color: "#46c878" },
        { t: 97.8, end: 108.0, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Drums Only (D) breakdown over the 'I'm a bitch' section!", color: "#8aa0c8" },
        { t: 108.5, kind: "macro", macro: "all", badge: "ALL STEMS", text: "Bring the full band back in (0)!", color: "#f5a524" },
        { t: 113.4, end: 127.0, kind: "tempo", rate: 1.06, keyLock: true, badge: "KEY LOCK +6%", text: "Turn on Key Lock (L) & bump Tempo (=) to 1.06x — faster groove, SAME pitch!", color: "#6c7cff" },
        { t: 127.6, kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Snap Tempo back to 1.00x (Backspace) as the hook hits!", color: "#6c7cff" },
        { t: 142.5, end: 158.0, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Breakdown! Press No Drums (N) and let the synths & vocals glide", color: "#c266d6" },
        { t: 159.6, end: 174.8, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) on 'J'aimerais boire un verre de champagne' — pure vocal tension!", color: "#e0566b" },
        { t: 171.5, end: 175.0, kind: "filter", filter: 0.65, badge: "HPF BUILD!", text: "Sweep HPF (]) hard on 'champa-pa-pagne!' — get ready to DROP!", color: "#2bb3a3" },
        { t: 175.3, kind: "drop", macro: "all", filter: 0, badge: "MEGA DROP!", text: "MASSIVE FINAL DROP!! Hit All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 199.5, end: 207.0, kind: "filter", filter: -0.65, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) down smoothly to close out the mix!", color: "#2bb3a3" },
      ],
    },

    "come-on-chair-model": {
      id: "come-on-chair-model",
      title: "Come On",
      artist: "Chair Model",
      bpm: 138,
      downbeat: 0.19,
      drops: [23.8, 51.8, 96.0, 119.3],
      breakdowns: [19.8, 38.2, 80.0, 109.7],
      tagline: "High-Energy Indie Rock Stem Flip \u00b7 138 BPM",
      featured: true,
      lyrics: [
        [10.67, "You've been, you've been"],
        [12.16, "Running through my mind"],
        [13.77, "And I've been I've been thinking that it's just about time"],
        [16.56, "We get together, get together"],
        [20.02, "So come on"],
        [23.81, "Come on"],
        [30.85, "So come on"],
        [38.24, "I've been, I've been"],
        [40.18, "Doing just fine"],
        [41.55, "And you've been, you've been doing alright"],
        [44.59, "Let's get together, get together"],
        [48.32, "So come on"],
        [51.88, "Come on"],
        [59.23, "Come on"],
        [79.88, "You've been, you've been, running"],
        [83.65, "You've been, you've been, running"],
        [87.23, "You've been, you've been, running"],
        [90.47, "You've-You've been, running"],
        [91.97, "You've-You've-You've-You've-You've"],
        [102.15, "Come on"],
        [109.76, "You've been, you've been"],
        [111.26, "Running through my mind"],
        [113.05, "And I've been I've been thinking that it's just about time"],
        [116.06, "We get together, get together"],
        [119.32, "So come on"],
        [123.19, "Come on"],
        [126.33, "So come on"],
        [130.05, "Come on"],
        [133.54, "So come on"],
      ],
      cues: [
        { t: 3.5, end: 10.2, kind: "mute", lane: "guitar", badge: "MUTE GUITAR", text: "Kill the Guitar right in the intro — build anticipation on drums!", color: "#ff7a45" },
        { t: 10.6, kind: "unmute", lane: "guitar", badge: "GUITAR IN!", text: "Unmute Guitar as the vocals enter: 'You've been running through my mind!'", color: "#46c878" },
        { t: 19.8, end: 23.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Hit ACAPELLA (A) on 'So come on' — hold it right until the bass hits!", color: "#e0566b" },
        { t: 23.8, kind: "drop", macro: "all", filter: 0, badge: "BASS DROP!", text: "DROP IT! All Stems (0) right on 'Come on!'", color: "#f5a524" },
        { t: 38.2, end: 47.8, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Cut all Drums (N) for Verse 2 — let the indie vocals & guitar shine", color: "#c266d6" },
        { t: 44.5, end: 51.4, kind: "filter", filter: -0.45, badge: "LPF DIP", text: "Dip the Low-Pass ([) before the chorus explodes!", color: "#2bb3a3" },
        { t: 51.8, kind: "drop", macro: "all", filter: 0, badge: "CHORUS DROP!", text: "BOOM! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 66.0, end: 78.0, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Mute 'Other' (O) during the instrumental guitar riff for punchy raw tone", color: "#ff7a45" },
        { t: 72.0, end: 78.5, kind: "pitch", pitch: 2, badge: "PITCH +2 ST", text: "Bump Pitch up +2 semitones (.) on the riff — instant key-change energy!", color: "#6c7cff" },
        { t: 79.6, kind: "pitch", pitch: 0, badge: "PITCH RESET", text: "Reset Pitch (/) right as the breakdown drops!", color: "#6c7cff" },
        { t: 80.2, end: 94.8, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) on 'You've been, you've been, running...'", color: "#e0566b" },
        { t: 90.5, end: 95.5, kind: "filter", filter: 0.62, badge: "HPF RISER!", text: "Sweep HPF (]) up through 'You've-You've-You've' — HUGE buildup!", color: "#2bb3a3" },
        { t: 96.0, kind: "drop", macro: "all", filter: 0, badge: "BIG DROP!", text: "UNLEASH EVERYTHING! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 109.7, end: 118.8, kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick out for the final verse buildup", color: "#ff7a45" },
        { t: 119.3, kind: "unmute", lane: "kick", badge: "KICK SLAM!", text: "Kick back in on 'So come on!' — ride the finale!", color: "#46c878" },
      ],
    },

    "deixe-me-ir-liva-remix": {
      id: "deixe-me-ir-liva-remix",
      title: "Deixe-Me Ir (LIVA Remix)",
      artist: "1Kilo & LIVA",
      bpm: 122,
      downbeat: 0.04,
      drops: [48.0, 88.0, 212.2, 245.8],
      breakdowns: [18.2, 81.5, 152.0, 206.0, 229.5],
      tagline: "Brazilian Bass & Acapella Drop Set \u00b7 122 BPM",
      featured: true,
      lyrics: [
        [18.18, "Menina, me d\u00e1 sua m\u00e3o"],
        [19.85, "Pense bem antes de agir"],
        [21.94, "Se n\u00e3o for agora, te espero l\u00e1 fora"],
        [23.89, "Ent\u00e3o, deixe-me ir"],
        [25.64, "Um dia te encontro nessas suas voltas"],
        [27.81, "Minha mente \u00e9 m\u00f3 confus\u00e3o"],
        [29.39, "Solta a minha m\u00e3o, que eu sei que 'c\u00ea volta"],
        [31.55, "O tempo mostra nossa dire\u00e7\u00e3o"],
        [32.82, "Se eu soubesse que era assim, eu nem vinha"],
        [34.62, "T\u00f4 bebendo champanhe e catando latinha"],
        [36.64, "Mas tive que perder, pra aprender dar valor"],
        [38.58, "Pra voc\u00ea entender seu amor, mas n\u00e3o quer ser mais minha"],
        [41.54, "Ent\u00e3o diz que n\u00e3o me quer por perto"],
        [43.38, "Mas diz olhando nos meus olhos"],
        [45.44, "Desculpe, se eu n\u00e3o fui sincero"],
        [47.14, "Mas a vida que eu levo, erros l\u00f3gicos"],
        [49.39, "\u00d3bvio, cada letra em rap \u00e9 um c\u00f3digo"],
        [51.29, "S\u00f3rdido, psicografado, som s\u00f3lido"],
        [53.05, "S\u00fabito, nunca fui de fazer som pra p\u00fablico"],
        [54.94, "Verso, meu universo, pe\u00e7o que entenda meu mundo, mina"],
        [57.91, "A gente briga por bobeira demais"],
        [59.43, "A gente pira, o tempo vira por bobeira demais"],
        [61.76, "O amor \u00e9 bandeira de paz"],
        [63.15, "Mas se n\u00e3o der, vai em paz, meto o p\u00e9"],
        [64.85, "T\u00f4 vivo e quero viver, ensinar e aprender"],
        [66.5, "Menina, eu sigo com ou sem voc\u00ea, mas tente entender"],
        [68.56, "Eu tentei, a vida \u00e9 curta pra chorar pela ex"],
        [70.51, "Eu falei pra mim mesmo, enquanto eu chorava outra vez"],
        [73.19, "\u00c9, eu vou ficar, mas vou pela manh\u00e3"],
        [75.26, "Sem me despedir, vou antes do caf\u00e9"],
        [77.18, "Que \u00e9 pra n\u00e3o te acordar, sei que n\u00e3o sou nenhum Don Juan"],
        [78.87, "Sou todo errado, mas t\u00f4 certo que voc\u00ea me quer"],
        [81.52, "Eu vou ficar, mas vou pela manh\u00e3"],
        [82.92, "Sem me despedir, vou antes do caf\u00e9"],
        [84.77, "Que \u00e9 pra n\u00e3o te acordar, sei que n\u00e3o sou nenhum Don Juan"],
        [86.66, "Sou todo errado, mas t\u00f4 certo que voc\u00ea me quer"],
        [87.94, "Ei, amor"],
        [88.86, "Sei que t\u00e1 t\u00e3o dif\u00edcil n\u00e3o falar de amor"],
        [90.91, "Porque l\u00e1 fora \u00e9 tanto \u00f3dio e rancor"],
        [92.96, "Que eu preciso muito te falar"],
        [95.88, "Ei, amor"],
        [96.96, "Eu t\u00f4 contigo independente do ca\u00f4"],
        [98.65, "'C\u00ea sabe que aonde voc\u00ea for, eu vou"],
        [100.63, "E j\u00e1 passou da hora da gente se encontrar"],
        [103.94, "E se amar, nega"],
        [105.7, "'C\u00ea sabe que contigo nada vai me abalar"],
        [107.78, "A viagem \u00e9 longa, ent\u00e3o fa\u00e7a a mala"],
        [109.44, "Na vibe mais positiva, no pique, manda l\u00e1"],
        [111.59, "Esse papo de que se tu n\u00e3o existisse eu te inventaria \u00e9 t\u00e3o clich\u00ea"],
        [114.33, "Mas cai t\u00e3o bem quando se trata de voc\u00ea"],
        [116.38, "S\u00f3 vem comigo, c\u00ea n\u00e3o vai se arrepender"],
        [118.41, "S\u00f3 vem comigo, c\u00ea n\u00e3o vai se arrepender"],
        [120.46, "Noites em claro, tentando n\u00e3o me envolver"],
        [124.35, "Seja o que Deus quiser"],
        [128.36, "Noites em claro, tentando n\u00e3o me envolver"],
        [132.52, "Seja o que Deus quiser, deixe-me ir"],
        [136.05, "N\u00e3o vou me despedir, porque d\u00f3i"],
        [138.64, "N\u00e3o vou brigar pra ficar"],
        [140.02, "Quero estar contigo e sentir"],
        [142.24, "Ser seu e s\u00f3"],
        [144.1, "Sem ter que justificar o tempo"],
        [145.91, "Em que eu sumi"],
        [148.12, "Seja o que Deus quiser"],
        [150.42, "Deixe-me ir"],
        [182.83, "\u00c9, eu vou ficar, mas vou pela manh\u00e3"],
        [185.39, "Sem me despedir, vou antes do caf\u00e9"],
        [187.18, "Que \u00e9 pra n\u00e3o te acordar, sei que n\u00e3o sou nenhum Don Juan"],
        [189.37, "Sou todo errado, mas t\u00f4 certo que voc\u00ea me quer"],
        [191.55, "Eu vou ficar, mas vou pela manh\u00e3"],
        [192.9, "Sem me despedir, vou antes do caf\u00e9"],
        [195.13, "Que \u00e9 pra n\u00e3o te acordar, sei que n\u00e3o sou nenhum Don Juan"],
        [196.34, "Sou todo errado, mas t\u00f4 certo que voc\u00ea me quer"],
        [198.26, "Ei, amor"],
        [199.19, "Sei que t\u00e1 t\u00e3o dif\u00edcil n\u00e3o falar de amor"],
        [200.98, "Porque l\u00e1 fora \u00e9 tanto \u00f3dio e rancor"],
        [203.2, "Que eu preciso muito te falar"],
        [206.19, "Ei, amor"],
        [207.26, "Eu t\u00f4 contigo independente do ca\u00f4"],
        [208.74, "'C\u00ea sabe que aonde voc\u00ea for, eu vou"],
        [211.19, "E j\u00e1 passou da hora da gente se encontrar"],
        [213.99, "E se amar"],
        [221.83, "Nega"],
        [229.7, "Nega"],
        [237.76, "Nega"],
        [245.69, "Nega"],
        [246.07, "Noites em claro, tentando n\u00e3o me envolver"],
        [250.29, "Seja o que Deus quiser"],
        [254.44, "Noites em claro, tentando n\u00e3o me envolver"],
        [258.6, "Seja o que Deus quiser, deixe-me ir"],
        [262.31, "N\u00e3o vou me despedir, porque d\u00f3i"],
        [264.09, "N\u00e3o vou brigar pra ficar"],
        [265.71, "Quero estar contigo e sentir"],
        [267.73, "Ser seu e s\u00f3"],
        [269.4, "Sem ter que justificar o tempo"],
        [271.63, "Em que eu sumi"],
        [273.95, "Seja o que Deus quiser"],
        [276.11, "Deixe-me ir"],
      ],
      cues: [
        { t: 7.5, end: 17.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Mute 'Other' (O) for crystal-clear acoustic guitar intro", color: "#ff7a45" },
        { t: 18.1, kind: "unmute", lane: "other", badge: "OTHER IN", text: "Bring 'Other' (O) back as vocals start: 'Menina, me d\u00e1 sua m\u00e3o'", color: "#46c878" },
        { t: 32.8, end: 47.5, kind: "filter", filter: -0.45, badge: "LPF GROOVE", text: "Warm Low-Pass ([) while the rap verse builds", color: "#2bb3a3" },
        { t: 48.0, kind: "filter", filter: 0, badge: "FILTER FLAT", text: "Open filter to Flat (\\) as the sub-bass enters!", color: "#2bb3a3" },
        { t: 81.5, end: 87.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Hit ACAPELLA (A) on 'Eu vou ficar, mas vou pela manh\u00e3' — build for the drop!", color: "#e0566b" },
        { t: 84.5, end: 87.6, kind: "filter", filter: 0.62, badge: "HPF RISE!", text: "Sweep HPF (]) up high right before 'Ei, amor'!", color: "#2bb3a3" },
        { t: 88.0, kind: "drop", macro: "all", filter: 0, badge: "HOUSE DROP!", text: "MONSTER DROP #1!! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 103.9, end: 111.5, kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick out for 4 bars on 'E se amar, nega'!", color: "#ff7a45" },
        { t: 111.5, kind: "unmute", lane: "kick", badge: "KICK BACK!", text: "Drop the Kick back in!", color: "#46c878" },
        { t: 120.4, end: 136.0, kind: "tempo", rate: 1.05, keyLock: true, badge: "KEY LOCK +5%", text: "Enable Key Lock (L) + nudge Tempo (=) to 128 BPM — faster club feel, SAME vocal pitch!", color: "#6c7cff" },
        { t: 136.5, kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Reset Tempo (Backspace) smoothly to 122 BPM", color: "#6c7cff" },
        { t: 152.0, end: 182.0, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Breakdown! Switch to No Drums (N) and let the acoustic guitar breathe", color: "#c266d6" },
        { t: 206.0, end: 211.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) on 'Ei, amor' — get ready for Drop #2!", color: "#e0566b" },
        { t: 209.0, end: 211.8, kind: "filter", filter: 0.65, badge: "HPF BUILD!", text: "Push HPF (]) high — drop hits in 3 seconds!", color: "#2bb3a3" },
        { t: 212.2, kind: "drop", macro: "all", filter: 0, badge: "DROP #2!!", text: "MASSIVE DROP #2!! Hit All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 229.5, end: 244.5, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Drums Only (D) percussion break on the 'Nega' chant!", color: "#8aa0c8" },
        { t: 245.8, kind: "drop", macro: "all", filter: 0, badge: "FINALE DROP!", text: "ALL STEMS (0) for 'Noites em claro' finale!", color: "#f5a524" },
        { t: 270.0, end: 278.0, kind: "filter", filter: -0.68, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) down for a smooth club outro!", color: "#2bb3a3" },
      ],
    },

    "hold-the-line": {
      id: "hold-the-line",
      title: "Hold the Line",
      artist: "Toto",
      bpm: 96,
      downbeat: 1.23,
      drops: [44.6, 89.6, 174.9, 204.8],
      breakdowns: [30.5, 65.5, 108.5, 160.5],
      tagline: "Classic Rock Stems, Piano & Guitar Solo Remix \u00b7 96 BPM",
      featured: true,
      lyrics: [
        [20.9, "It's not in the way that you hold me"],
        [25.65, "It's not in the way you say you care"],
        [30.74, "It's not in the way you've been treating my friends"],
        [35.67, "It's not in the way that you stayed till the end"],
        [40.61, "It's not in the way you look or the things that you say that you'll do"],
        [44.68, "Hold the line"],
        [48.17, "Love isn't always on time, oh oh oh"],
        [54.78, "Hold the line"],
        [58.33, "Love isn't always on time, oh oh oh"],
        [65.59, "It's not in the words that you told me, girl"],
        [70.62, "It's not in the way you say you're mine, ooh"],
        [75.71, "It's not in the way that you came back to me"],
        [80.63, "It's not in the way that your love set me free"],
        [85.66, "It's not in the way you look or the things that you say that you'll do"],
        [89.65, "Hold the line"],
        [93.23, "Love isn't always on time, oh oh oh"],
        [99.79, "Hold the line"],
        [103.21, "Love isn't always on time, oh oh oh"],
        [150.93, "It's not in the words that you told me"],
        [155.74, "It's not in the way you say you're mine, ooh"],
        [160.8, "It's not in the way that you came back to me"],
        [165.9, "It's not in the way that your love set me free"],
        [170.84, "It's not in the way you look or the things that you say that you'll do"],
        [174.92, "Hold the line"],
        [178.44, "Love isn't always on time, oh oh oh"],
        [185.01, "Hold the line"],
        [188.39, "Love isn't always on time"],
        [194.87, "Hold the line"],
        [198.49, "Love isn't always on time"],
        [204.86, "Hold the line"],
        [208.42, "Love isn't always on time"],
        [218.43, "Love isn't always on time"],
        [223.39, "Love isn't always on time, oh oh oh"],
      ],
      cues: [
        { t: 4.0, end: 11.8, kind: "mute", lane: "guitar", badge: "PIANO INTRO", text: "Mute Guitar (G) — spotlight that iconic Toto piano riff & drums!", color: "#ff7a45" },
        { t: 12.0, kind: "unmute", lane: "guitar", badge: "GUITAR IN!", text: "Bring the crunch Guitar (G) roaring back in!", color: "#46c878" },
        { t: 30.5, end: 39.8, kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick out mid-verse to create space before the chorus", color: "#ff7a45" },
        { t: 40.5, end: 44.3, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) on '...the things that you say that you'll do'!", color: "#e0566b" },
        { t: 44.6, kind: "drop", macro: "all", filter: 0, badge: "HOLD THE LINE!", text: "SLAM THE CHORUS! All Stems (0) right on 'HOLD THE LINE!'", color: "#f5a524" },
        { t: 65.5, end: 79.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Cut 'Other' (O) in Verse 2 for an intimate studio-monitor mix", color: "#ff7a45" },
        { t: 84.5, end: 89.2, kind: "filter", filter: 0.56, badge: "HPF BUILD", text: "Sweep HPF (]) up into the second chorus!", color: "#2bb3a3" },
        { t: 89.6, kind: "drop", macro: "all", filter: 0, badge: "CHORUS #2!", text: "DROP! All Stems (0) + Filter Flat (\\) on 'HOLD THE LINE!'", color: "#f5a524" },
        { t: 108.5, end: 147.0, kind: "macro", macro: "instrumental", badge: "GUITAR SOLO!", text: "Instrumental (X) — let Lukather's legendary guitar solo rip!", color: "#6c7cff" },
        { t: 120.0, end: 138.0, kind: "tempo", rate: 1.08, keyLock: true, badge: "KEY LOCK +8%", text: "Key Lock (L) + Tempo (=) to 1.08x — turbocharge the solo while keeping the exact key!", color: "#6c7cff" },
        { t: 138.5, kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Bring Tempo back to 1.00x (Backspace) as the solo wraps up", color: "#6c7cff" },
        { t: 160.5, end: 169.5, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Drums Only (D) groove tease before the final chorus!", color: "#8aa0c8" },
        { t: 170.5, end: 174.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) on '...the things that you say that you'll do!'", color: "#e0566b" },
        { t: 174.9, kind: "drop", macro: "all", filter: 0, badge: "FINAL CHORUS!", text: "EXPLODE INTO THE FINALE! All Stems (0) on 'HOLD THE LINE!'", color: "#f5a524" },
        { t: 204.8, end: 214.0, kind: "mute", lane: "vocals", badge: "CROWD SING!", text: "Mute Vocals (V) — let the crowd sing 'Hold the line!'", color: "#e0566b" },
        { t: 214.5, kind: "unmute", lane: "vocals", badge: "VOCALS BACK!", text: "Bring Vocals (V) back for the big outro!", color: "#46c878" },
      ],
    },

    "cest-beau-la-bourgeoisie-extended": {
      id: "cest-beau-la-bourgeoisie-extended",
      title: "C'est beau la bourgeoisie (Extended)",
      artist: "Discobitch",
      bpm: 128,
      downbeat: 1.36,
      drops: [56.0, 92.0, 158.0, 228.0],
      breakdowns: [24.0, 64.0, 184.0, 208.0],
      tagline: "Extended Club Mix — Long Intro, Big Breakdown & Outro · 128 BPM",
      featured: true,
      lyrics: [],
      cues: [
        { t: 4.0, end: 15.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Strip 'Other' (O) in the club DJ intro — pure four-on-the-floor kick!", color: "#ff7a45" },
        { t: 16.0, end: 31.0, kind: "filter", filter: -0.55, badge: "LPF INTRO", text: "Sweep Low-Pass ([) warm over the extended club beat", color: "#2bb3a3" },
        { t: 32.0, kind: "drop", macro: "all", filter: 0, badge: "OPEN INTRO!", text: "Snap Filter Flat (\\) + All Stems (0) as the intro builds!", color: "#f5a524" },
        { t: 48.0, end: 55.5, kind: "filter", filter: 0.58, badge: "HPF RISE", text: "Push HPF (]) up into the vocal entrance!", color: "#2bb3a3" },
        { t: 56.0, kind: "drop", macro: "all", filter: 0, badge: "GROOVE DROP!", text: "Filter Flat (\\) + All Stems (0) as the bass & French vocals hit!", color: "#f5a524" },
        { t: 72.0, end: 84.0, kind: "mute", lane: "bass", badge: "KILL BASS", text: "Cut Bass (B) for 4 bars to build tension before the main kick drop!", color: "#6c7cff" },
        { t: 84.5, end: 91.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) right before the main club drop!", color: "#e0566b" },
        { t: 92.0, kind: "drop", macro: "all", filter: 0, badge: "CLUB DROP #1!", text: "SLAM THE DROP! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 120.0, end: 135.0, kind: "tempo", rate: 1.05, keyLock: true, badge: "KEY LOCK +5%", text: "Turn on Key Lock (L) + push Tempo (=) to 134 BPM keeping exact vocal pitch!", color: "#6c7cff" },
        { t: 136.0, kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Snap Tempo back to 128 BPM (Backspace)", color: "#6c7cff" },
        { t: 148.0, end: 157.0, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Drums Only (D) club tool breakdown!", color: "#8aa0c8" },
        { t: 158.0, kind: "drop", macro: "all", filter: 0, badge: "FULL GROOVE!", text: "Bring All Stems (0) roaring back in!", color: "#f5a524" },
        { t: 184.0, end: 207.0, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Huge extended breakdown! Press No Drums (N) and let the synths float", color: "#c266d6" },
        { t: 208.0, end: 226.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) through the vocal climax — build maximum tension!", color: "#e0566b" },
        { t: 221.0, end: 227.5, kind: "filter", filter: 0.68, badge: "HPF PEAK!", text: "Sweep HPF (]) all the way up — get ready for the MEGA DROP!", color: "#2bb3a3" },
        { t: 228.0, kind: "drop", macro: "all", filter: 0, badge: "MEGA DROP!", text: "UNLEASH EVERYTHING! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 264.0, end: 288.0, kind: "mute", lane: "kick", badge: "KICK TEASE", text: "Pull Kick (K) out in the extended outro tool, then bring it back!", color: "#ff7a45" },
        { t: 288.0, kind: "unmute", lane: "kick", badge: "KICK BACK!", text: "Kick (K) back in for the DJ mix-out!", color: "#46c878" },
        { t: 300.0, end: 318.0, kind: "filter", filter: -0.68, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) smoothly down to end the extended set!", color: "#2bb3a3" },
      ],
    },

    "get-back": {
      id: "get-back",
      title: "Get Back",
      artist: "Ludacris",
      bpm: 172,
      downbeat: 1.21,
      drops: [16.0, 40.0, 96.0, 144.0, 192.0, 224.0],
      breakdowns: [8.0, 72.0, 128.0, 176.0, 248.0],
      tagline: "Crunk Hip-Hop Acapella Stabs & Heavy Sub Drops · 172 BPM",
      featured: true,
      lyrics: [],
      cues: [
        { t: 2.0, end: 11.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Mute 'Other' (O) in the intro to spotlight the crunchy rock guitar & vocal hype!", color: "#ff7a45" },
        { t: 12.0, end: 15.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Flash ACAPELLA (A) right before the beat slams in!", color: "#e0566b" },
        { t: 16.0, kind: "drop", macro: "all", filter: 0, badge: "BEAT DROP!", text: "SLAM THE BEAT! All Stems (0) — massive kick & sub hit!", color: "#f5a524" },
        { t: 32.0, end: 39.5, kind: "mute", lane: "kick", badge: "CUT KICK", text: "Pull the Kick (K) out for 4 bars — let Ludacris ride the bass & snare!", color: "#ff7a45" },
        { t: 40.0, kind: "unmute", lane: "kick", badge: "KICK SLAM!", text: "Drop the Kick (K) right back in on the heavy sub bar!", color: "#46c878" },
        { t: 60.0, end: 71.5, kind: "mute", lane: "bass", badge: "KILL BASS", text: "Cut Bass (B) to starve the room of low-end...", color: "#6c7cff" },
        { t: 72.0, kind: "unmute", lane: "bass", badge: "SUB BACK!", text: "Bring Bass (B) roaring back in!", color: "#46c878" },
        { t: 88.0, end: 95.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) — raw vocal solo before the hook!", color: "#e0566b" },
        { t: 92.5, end: 95.6, kind: "filter", filter: 0.58, badge: "HPF RISE!", text: "Sweep HPF (]) up tight!", color: "#2bb3a3" },
        { t: 96.0, kind: "drop", macro: "all", filter: 0, badge: "DROP #2!", text: "BOOM!! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" },
        { t: 120.0, end: 135.0, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Drums Only (D) crunk break — pure rhythm!", color: "#8aa0c8" },
        { t: 136.0, kind: "drop", macro: "all", filter: 0, badge: "FULL BEAT!", text: "All Stems (0) back in!", color: "#f5a524" },
        { t: 152.0, end: 168.0, kind: "tempo", rate: 0.92, keyLock: true, badge: "KEY LOCK -8%", text: "Enable Key Lock (L) + drop Tempo (-) to 0.92x — heavier chopped feel, SAME voice pitch!", color: "#6c7cff" },
        { t: 168.5, kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Snap Tempo back to 1.00x (Backspace)!", color: "#6c7cff" },
        { t: 184.0, end: 191.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) buildup for the final verse explosion!", color: "#e0566b" },
        { t: 192.0, kind: "drop", macro: "all", filter: 0, badge: "MASSIVE DROP!", text: "UNLEASH ALL STEMS (0)!!", color: "#f5a524" },
        { t: 216.0, end: 223.5, kind: "mute", lane: "vocals", badge: "CROWD HOOK!", text: "Mute Vocals (V) — let the crowd shout 'GET BACK!'", color: "#e0566b" },
        { t: 224.0, kind: "unmute", lane: "vocals", badge: "VOCALS IN!", text: "Bring Vocals (V) back!", color: "#46c878" },
        { t: 248.0, end: 266.0, kind: "filter", filter: -0.62, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) down over the instrumental beat outro!", color: "#2bb3a3" },
      ],
    },

    "black": {
      id: "black",
      title: "Black",
      artist: "Pearl Jam",
      bpm: 154,
      downbeat: 1.09,
      drops: [24.0, 96.0, 168.0, 224.0, 272.0],
      breakdowns: [16.0, 120.0, 212.0, 248.0],
      tagline: "Grunge Rock Stems, Piano & Iconic Vocal Climax · 154 BPM",
      featured: true,
      lyrics: [],
      cues: [
        { t: 4.0, end: 21.5, kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Mute 'Other' (O) in the intro — pure raw Pearl Jam opening guitar!", color: "#ff7a45" },
        { t: 22.0, end: 23.8, kind: "filter", filter: 0.42, badge: "HPF LIFT", text: "Light HPF (]) right before the full band enters!", color: "#2bb3a3" },
        { t: 24.0, kind: "drop", macro: "all", filter: 0, badge: "BAND IN!", text: "All Stems (0) + Filter Flat (\\) as vocals, bass & drums enter!", color: "#f5a524" },
        { t: 48.0, end: 63.0, kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick (K) out mid-verse for a floating acoustic feel", color: "#ff7a45" },
        { t: 64.0, kind: "unmute", lane: "kick", badge: "KICK BACK!", text: "Bring Kick (K) softly back into the groove!", color: "#46c878" },
        { t: 88.0, end: 95.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) — spotlight Eddie Vedder's raw vocal before the piano enters!", color: "#e0566b" },
        { t: 96.0, kind: "drop", macro: "all", filter: 0, badge: "PIANO SURGE!", text: "DROP All Stems (0) as Piano & Guitar swell together!", color: "#f5a524" },
        { t: 120.0, end: 138.0, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Intimate Verse 2! Press No Drums (N) + gentle LPF ([)", color: "#c266d6" },
        { t: 140.0, kind: "drop", macro: "all", filter: 0, badge: "FULL BAND!", text: "Bring All Stems (0) + Filter Flat (\\) back for the emotional build!", color: "#f5a524" },
        { t: 168.0, end: 192.0, kind: "mute", lane: "other", badge: "CLEAN MIX", text: "Mute 'Other' (O) to hear crystal-clear Vocals, Guitar & Piano interplay", color: "#ff7a45" },
        { t: 192.5, kind: "unmute", lane: "other", badge: "OTHER SWELL!", text: "Bring 'Other' (O) back in as the intensity climbs!", color: "#46c878" },
        { t: 214.0, end: 223.5, kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "ACAPELLA (A) right into the iconic climax — feel the goosebumps!", color: "#e0566b" },
        { t: 224.0, kind: "drop", macro: "all", filter: 0, badge: "CLIMAX DROP!", text: "UNLEASH EVERYTHING! All Stems (0) on the peak emotional chorus!", color: "#f5a524" },
        { t: 248.0, end: 266.0, kind: "macro", macro: "instrumental", badge: "PIANO & SOLO!", text: "Instrumental (X) — spotlight the gorgeous Piano & Guitar outro solo!", color: "#6c7cff" },
        { t: 272.0, end: 292.0, kind: "mute", lane: "vocals", badge: "CROWD SING!", text: "Mute Vocals (V) — let the crowd sing the iconic 'Doo-doo-doo...' outro!", color: "#e0566b" },
        { t: 292.5, kind: "unmute", lane: "vocals", badge: "VOCALS IN!", text: "Bring Vocals (V) back for the finale!", color: "#46c878" },
        { t: 310.0, end: 328.0, kind: "filter", filter: -0.62, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) warmly as the track fades out", color: "#2bb3a3" },
      ],
    },
  };

  /** Attach exact key badges from djKeysFor(lanes) onto a demo's cue list. */
  function hydrateDemo(raw, analysis) {
    const keyInfo = S.djKeysFor((analysis && analysis.lanes) || []);
    const laneIds = new Set(((analysis && analysis.lanes) || []).map((l) => l.id));
    const cues = raw.cues.map((c, idx) => {
      const q = Object.assign({ idx }, c);
      if ((q.kind === "mute" || q.kind === "unmute") && q.lane) {
        const entry = keyInfo.byLaneId.get(q.lane);
        q.key = entry ? entry.key : "?";
        q.code = entry ? entry.code : null;
        q.laneAvailable = laneIds.has(q.lane);
      } else if (q.kind === "drop") {
        q.key = q.filter != null ? "0 + \\" : "0";
        q.code = "Digit0";
      } else if (q.kind === "macro") {
        const m = S.DJ_KEYS.macros[q.macro];
        q.key = m ? m.key : "0";
        q.code = m ? m.code : "Digit0";
      } else if (q.kind === "filter") {
        if (q.filter < -0.05) { q.key = "["; q.code = "BracketLeft"; }
        else if (q.filter > 0.05) { q.key = "]"; q.code = "BracketRight"; }
        else { q.key = "\\"; q.code = "Backslash"; }
      } else if (q.kind === "tempo") {
        if (Math.abs((q.rate || 1) - 1) < 0.005) { q.key = "\u232b"; q.code = "Backspace"; }
        else if (q.keyLock) { q.key = q.rate > 1 ? "L + =" : "L + -"; q.code = q.rate > 1 ? "Equal" : "Minus"; }
        else { q.key = q.rate > 1 ? "=" : "-"; q.code = q.rate > 1 ? "Equal" : "Minus"; }
      } else if (q.kind === "pitch") {
        if (!q.pitch) { q.key = "/"; q.code = "Slash"; }
        else { q.key = q.pitch > 0 ? "." : ","; q.code = q.pitch > 0 ? "Period" : "Comma"; }
      } else if (q.kind === "loop") {
        q.key = "Z";
        q.code = "KeyZ";
      } else if (q.kind === "cue") {
        const ck = ["Q", "W", "E", "R"][q.cueIdx || 0] || "Q";
        q.key = ck;
        q.code = "Key" + ck;
      }
      return q;
    });
    return Object.assign({}, raw, { cues });
  }

  /** Synthesize a musically aligned cue chart for any of the 24 DJ styles on any song. */
  function generateStyleCues(styleId, song, analysis, baseMeta) {
    const dur = Math.max(30, (analysis && analysis.duration) || 120);
    const bpm = S.clamp((baseMeta && baseMeta.bpm) || (analysis && analysis.tempo && analysis.tempo.bpm) || 120, 60, 200);
    const db = (baseMeta && baseMeta.downbeat != null) ? baseMeta.downbeat : ((analysis && analysis.tempo && analysis.tempo.downbeat) || 0);
    const bar = (4 * 60) / bpm;
    const snap = (t) => S.clamp(db + Math.round((t - db) / bar) * bar, 1.5, Math.max(4, dur - 3));
    const lanes = (analysis && analysis.lanes) || [];
    const has = (id) => lanes.some((l) => l.id === id);
    const pick = (...ids) => ids.find(has) || (lanes[0] && lanes[0].id) || "other";

    // Key musical anchors (drops / choruses) from featured metadata or proportional phrase grid
    const drops = (baseMeta && baseMeta.drops && baseMeta.drops.length)
      ? baseMeta.drops.filter((t) => t > 8 && t < dur - 8)
      : [snap(dur * 0.22), snap(dur * 0.48), snap(dur * 0.72), snap(dur * 0.88)];

    const cues = [];
    const add = (c) => {
      if (c.t >= 0.5 && c.t < dur - 1.5) cues.push(c);
    };
    const loopPhrase = (startSec, stepBars, marginBars, fn) => {
      const step = Math.max(1.5, bar * stepBars);
      const limit = dur - Math.max(3.5, bar * marginBars);
      for (let t = snap(startSec); t < limit; ) {
        fn(t);
        const next = snap(t + step);
        if (next <= t + 0.5) break;
        t = next;
      }
    };

    const kick = pick("kick", "snare", "bass");
    const bass = pick("bass", "kick", "other");
    const vocal = has("vocals") ? "vocals" : pick("other-lead", "guitar", "piano");
    const lead = pick("guitar", "piano", "other-lead", "other-keys", "bass");
    const snare = pick("snare", "hat", "percussion", "kick");
    const hat = pick("hat", "percussion", "snare", "other");
    const other = has("other") ? "other" : pick("other-pad", "other-keys", "bass");

    if (styleId === "acapella-drop") {
      drops.forEach((dt, i) => {
        const pre = Math.max(2, dt - Math.min(8, bar * 3));
        if (has("vocals")) {
          add({ t: pre, end: dt - 0.3, kind: "macro", macro: "acapella", badge: `ACAPELLA #${i + 1}`, text: "Strip to pure ACAPELLA (A) — let the vocal tension build!", color: "#e0566b" });
        } else {
          add({ t: pre, end: dt - 0.3, kind: "macro", macro: "nodrums", badge: `MELODY #${i + 1}`, text: "Strip Drums (N) — let the melody float before the drop!", color: "#c266d6" });
        }
        add({ t: Math.max(pre + 1.5, dt - bar), end: dt - 0.2, kind: "filter", filter: 0.55, badge: "HPF KISS", text: "Touch HPF (]) right before the drop!", color: "#2bb3a3" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: `DROP #${i + 1}!`, text: "SLAM All Stems (0) + Filter Flat (\\) right on the 1!", color: "#f5a524" });
      });
    } else if (styleId === "hpf-riser") {
      drops.forEach((dt, i) => {
        add({ t: Math.max(2, dt - bar * 4), end: dt - 0.3, kind: "mute", lane: kick, badge: "CUT KICK", text: "Pull the Kick out to open the low end for the riser", color: "#ff7a45" });
        add({ t: Math.max(3, dt - bar * 3), end: dt - 0.2, kind: "filter", filter: 0.42, badge: "HPF 40%", text: "Hold ] to sweep High-Pass up smoothly", color: "#2bb3a3" });
        add({ t: Math.max(4, dt - bar * 1.5), end: dt - 0.15, kind: "filter", filter: 0.78, badge: "HPF PEAK!", text: "Push HPF (]) to peak tension — HOLD IT!", color: "#2bb3a3" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: `RELEASE #${i + 1}!`, text: "SNAP Filter Flat (\\) + All Stems (0) — BOOM!", color: "#f5a524" });
      });
    } else if (styleId === "lpf-dive") {
      loopPhrase(4, 8, 4, (t) => {
        add({ t, end: t + bar * 3.8, kind: "filter", filter: -0.62, badge: "LPF DIVE", text: "Submerge the track in deep Low-Pass ([) — warm club bass only", color: "#2bb3a3" });
        add({ t: snap(t + bar * 4), kind: "filter", filter: 0, badge: "SURFACE!", text: "Snap back to Flat (\\) — bright highs burst back in!", color: "#f5a524" });
      });
    } else if (styleId === "filter-pendulum") {
      let dir = -1;
      loopPhrase(4, 6, 4, (t) => {
        if (dir < 0) {
          add({ t, end: t + bar * 2.8, kind: "filter", filter: -0.58, badge: "SWING LPF", text: "Swing Low-Pass ([) deep & warm", color: "#2bb3a3" });
        } else {
          add({ t, end: t + bar * 2.8, kind: "filter", filter: 0.58, badge: "SWING HPF", text: "Swing High-Pass (]) bright & crispy", color: "#2bb3a3" });
        }
        add({ t: snap(t + bar * 3), kind: "filter", filter: 0, badge: "CENTER FLAT", text: "Return Filter to center Flat (\\) on the phrase change!", color: "#f5a524" });
        dir *= -1;
      });
    } else if (styleId === "kick-tease") {
      loopPhrase(6, 8, 4, (t) => {
        add({ t, end: t + bar * 2, kind: "mute", lane: kick, badge: "KICK OUT", text: "Pull the Kick out for 2 bars — keep them guessing!", color: "#ff7a45" });
        add({ t: snap(t + bar * 2), kind: "unmute", lane: kick, badge: "KICK SLAM!", text: "Slam Kick back on the 1!", color: "#46c878" });
        add({ t: snap(t + bar * 4), end: snap(t + bar * 5.5), kind: "mute", lane: kick, badge: "FAKEOUT!", text: "Quick 1-bar Kick fakeout before the drop!", color: "#ff7a45" });
        add({ t: snap(t + bar * 6), kind: "unmute", lane: kick, badge: "DROP KICK!", text: "Unmute Kick right on the bar!", color: "#f5a524" });
      });
    } else if (styleId === "drum-break") {
      loopPhrase(8, 12, 6, (t) => {
        add({ t, end: t + bar * 4, kind: "macro", macro: "drums", badge: "DRUMS ONLY", text: "Switch to Drums Only (D) — pure rhythm showcase!", color: "#8aa0c8" });
        add({ t: snap(t + bar * 2), end: snap(t + bar * 3.8), kind: "mute", lane: snare, badge: "CUT SNARE", text: "Mute Snare/Perc to expose the kick & hats", color: "#ff7a45" });
        add({ t: snap(t + bar * 4), kind: "drop", macro: "all", filter: 0, badge: "FULL BAND!", text: "Bring All Stems (0) slamming back in!", color: "#f5a524" });
      });
    } else if (styleId === "other-sculptor") {
      loopPhrase(3, 8, 4, (t) => {
        add({ t, end: t + bar * 3.8, kind: "mute", lane: other, badge: "MUTE OTHER", text: "Press dedicated O key to strip the 'Other' residual layer!", color: "#ff7a45" });
        add({ t: snap(t + bar * 2), end: snap(t + bar * 3.8), kind: "filter", filter: 0.35, badge: "HPF TRIM", text: "Add light HPF (]) while 'Other' is muted", color: "#2bb3a3" });
        add({ t: snap(t + bar * 4), kind: "unmute", lane: other, badge: "OTHER SWELL!", text: "Press O to bring 'Other' swelling back in!", color: "#46c878" });
        add({ t: snap(t + bar * 4.2), kind: "filter", filter: 0, badge: "FILTER FLAT", text: "Snap Filter Flat (\\) for full width!", color: "#2bb3a3" });
      });
    } else if (styleId === "bass-dropper") {
      drops.forEach((dt, i) => {
        add({ t: Math.max(2, dt - bar * 4), end: dt - 0.2, kind: "mute", lane: bass, badge: "KILL BASS", text: "Kill the Bass (B) for 4 bars — starve the room of sub-bass!", color: "#6c7cff" });
        add({ t: Math.max(3, dt - bar * 1.5), end: dt - 0.2, kind: "mute", lane: kick, badge: "KILL KICK", text: "Pull Kick out too for maximum lift!", color: "#ff7a45" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: `SUB DROP #${i + 1}!`, text: "UNLEASH THE LOW END! All Stems (0)!", color: "#f5a524" });
      });
    } else if (styleId === "crowd-singalong") {
      loopPhrase(12, 10, 6, (t) => {
        add({ t, end: t + bar * 3.8, kind: "mute", lane: vocal, badge: "CROWD SING!", text: "Mute Vocals (V) — hand the mic to the crowd for 4 bars!", color: "#e0566b" });
        add({ t: snap(t + bar * 4), kind: "unmute", lane: vocal, badge: "VOCALS IN!", text: "Punch Vocals (V) right back in on the beat!", color: "#46c878" });
      });
    } else if (styleId === "dub-mix") {
      add({ t: snap(2), end: snap(14), kind: "macro", macro: "instrumental", badge: "DUB BASE", text: "Drop into Instrumental (X) for a classic dub foundation", color: "#2bb3a3" });
      loopPhrase(10, 10, 6, (t) => {
        add({ t, end: t + bar * 2.5, kind: "filter", filter: -0.55, badge: "DUB WASH", text: "Wash the rhythm in warm Low-Pass ([)", color: "#2bb3a3" });
        add({ t: snap(t + bar * 2.5), end: snap(t + bar * 5.5), kind: "unmute", lane: vocal, badge: "VOCAL ECHO", text: "Punch Vocals (V) in for a 3-bar dub phrase!", color: "#e0566b" });
        add({ t: snap(t + bar * 5.5), kind: "mute", lane: vocal, badge: "VOCAL OUT", text: "Cut Vocals (V) back out — keep the dub rolling", color: "#ff7a45" });
        add({ t: snap(t + bar * 6), kind: "filter", filter: 0, badge: "OPEN MIX", text: "Open Filter Flat (\\) + toggle Other (O)!", color: "#f5a524" });
      });
    } else if (styleId === "floating-breakdown") {
      loopPhrase(8, 12, 6, (t) => {
        add({ t, end: t + bar * 5.8, kind: "macro", macro: "nodrums", badge: "NO DRUMS", text: "Press No Drums (N) — float weightlessly on harmony & vocals", color: "#c266d6" });
        add({ t: snap(t + bar * 4), end: snap(t + bar * 5.8), kind: "filter", filter: 0.45, badge: "AIRY HPF", text: "Lift HPF (]) gently into the drop", color: "#2bb3a3" });
        add({ t: snap(t + bar * 6), kind: "drop", macro: "all", filter: 0, badge: "DRUMS BACK!", text: "Slam All Stems (0) + Flat (\\)!", color: "#f5a524" });
      });
    } else if (styleId === "keylock-ramp") {
      const steps = [
        [0.08, 1.04, "LOCK +4%", "Enable Key Lock (L) & bump Tempo (=) to 1.04x — SAME pitch!"],
        [0.24, 1.08, "LOCK +8%", "Push Tempo (=) to 1.08x — notice vocals stay in exact original key!"],
        [0.44, 1.12, "LOCK +12%", "Turbo club energy at 1.12x with Key Lock ON!"],
        [0.64, 1.06, "EASE +6%", "Ease Tempo (-) back to 1.06x for the groove"],
        [0.78, 1.14, "MAX +14%", "Peak-hour 1.14x Key Lock sprint!"],
        [0.90, 1.0, "RESET 1.0x", "Snap back to original 1.00x Tempo (Backspace)!"],
      ];
      steps.forEach(([frac, rate, badge, text]) => {
        add({ t: snap(dur * frac), kind: "tempo", rate, keyLock: true, badge, text, color: "#6c7cff" });
      });
    } else if (styleId === "slowed-vibe") {
      add({ t: snap(4), end: snap(dur * 0.35), kind: "tempo", rate: 0.88, keyLock: false, badge: "SLOW 0.88x", text: "Slow Tempo (-) to 0.88x (Key Lock OFF) for heavy slowed-vinyl mood", color: "#6c7cff" });
      add({ t: snap(dur * 0.14), end: snap(dur * 0.34), kind: "filter", filter: -0.48, badge: "WARM LPF", text: "Wrap the slowed groove in warm Low-Pass ([)", color: "#2bb3a3" });
      add({ t: snap(dur * 0.36), kind: "drop", macro: "all", filter: 0, badge: "CLEAR MIX", text: "Open Filter Flat (\\) & keep riding slow", color: "#f5a524" });
      add({ t: snap(dur * 0.45), end: snap(dur * 0.68), kind: "pitch", pitch: -2, badge: "PITCH -2 ST", text: "Drop Pitch -2 semitones (,) for ultra-deep late-night bass!", color: "#6c7cff" });
      add({ t: snap(dur * 0.72), kind: "pitch", pitch: 0, badge: "PITCH 0 ST", text: "Reset Pitch (/) back to 0 st", color: "#6c7cff" });
      add({ t: snap(dur * 0.76), kind: "tempo", rate: 1.0, keyLock: false, badge: "FULL SPEED!", text: "Snap back to 1.00x Tempo (Backspace) for the finale!", color: "#f5a524" });
    } else if (styleId === "nightcore-flip") {
      add({ t: snap(3), kind: "tempo", rate: 1.18, keyLock: false, badge: "HYPER 1.18x", text: "Key Lock OFF + boost Tempo (=) to 1.18x — instant Nightcore energy!", color: "#e0566b" });
      add({ t: snap(dur * 0.25), end: snap(dur * 0.42), kind: "pitch", pitch: 2, badge: "PITCH +2 ST", text: "Kick Pitch up +2 semitones (.) for hyperpop lift!", color: "#6c7cff" });
      add({ t: snap(dur * 0.44), kind: "pitch", pitch: 0, badge: "PITCH 0 ST", text: "Reset extra pitch (/) while staying fast at 1.18x", color: "#6c7cff" });
      drops.forEach((dt) => {
        add({ t: Math.max(6, dt - bar * 2), end: dt - 0.2, kind: "macro", macro: has("vocals") ? "acapella" : "nodrums", badge: "HYPER BREAK!", text: "Flash Acapella (A) right before the fast drop!", color: "#e0566b" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: "HYPER DROP!", text: "SLAM All Stems (0) at hyper speed!", color: "#f5a524" });
      });
      add({ t: snap(dur * 0.9), kind: "tempo", rate: 1.0, keyLock: false, badge: "NORMAL 1.0x", text: "Return to 1.00x (Backspace) for the outro", color: "#6c7cff" });
    } else if (styleId === "pitch-mashup") {
      const seq = [
        [0.08, 2, "PITCH +2 ST", "Lift the whole song +2 semitones (.) — bright key-change energy!"],
        [0.24, 0, "ORIGINAL KEY", "Snap back to 0 st (/) for the verse"],
        [0.40, -2, "PITCH -2 ST", "Drop -2 semitones (,) — darker, heavier club key!"],
        [0.56, 3, "PITCH +3 ST", "Jump +3 semitones (.) on the bridge for euphoria!"],
        [0.72, 0, "ORIGINAL KEY", "Back to original key (/) for the big drop!"],
        [0.84, 1, "MODULATE +1", "Classic +1 semitone final-chorus key modulation (.)!"],
      ];
      seq.forEach(([frac, st, badge, text]) => {
        add({ t: snap(dur * frac), kind: "pitch", pitch: st, badge, text, color: "#6c7cff" });
      });
    } else if (styleId === "vinyl-brake") {
      drops.forEach((dt, i) => {
        add({ t: Math.max(3, dt - bar * 3), end: dt - 0.3, kind: "tempo", rate: 0.72, keyLock: false, badge: "VINYL BRAKE!", text: "Power down the turntable! Slow Tempo (-) to 0.72x (Key Lock OFF)", color: "#e0566b" });
        add({ t: Math.max(4, dt - bar * 2), end: dt - 0.2, kind: "filter", filter: -0.62, badge: "LPF CHOKE", text: "Pull LPF ([) down as the vinyl slows!", color: "#2bb3a3" });
        add({ t: dt, kind: "tempo", rate: 1.0, keyLock: false, badge: `SLAM 1.0x #${i + 1}`, text: "RELEASE THE PLATTER! Reset Tempo (Backspace)!", color: "#f5a524" });
        add({ t: dt + 0.15, kind: "drop", macro: "all", filter: 0, badge: "FULL DROP!", text: "Snap Filter Flat (\\) + All Stems (0)!", color: "#f5a524" });
      });
    } else if (styleId === "loop-stutter") {
      drops.forEach((dt, i) => {
        add({ t: Math.max(4, dt - bar * 6), end: dt - bar * 2, kind: "loop", loopBars: 4, badge: "4-BAR LOOP", text: "Lock a 4-bar Beat Loop (Z) to build hype!", color: "#f5a524" });
        add({ t: Math.max(5, dt - bar * 3), end: dt - 0.2, kind: "filter", filter: 0.6, badge: "LOOP HPF!", text: "Sweep HPF (]) while the loop cycles!", color: "#2bb3a3" });
        add({ t: dt, kind: "loop", loopBars: 0, badge: `EXIT LOOP #${i + 1}`, text: "Exit Loop (Z) + Filter Flat (\\) straight into the drop!", color: "#46c878" });
        add({ t: dt + 0.15, kind: "filter", filter: 0, badge: "FILTER FLAT", text: "Snap Filter Flat (\\)!", color: "#2bb3a3" });
      });
    } else if (styleId === "cue-juggler") {
      const pts = [0.06, 0.24, 0.48, 0.72];
      pts.forEach((f, idx) => {
        const ck = ["Q", "W", "E", "R"][idx];
        add({ t: snap(dur * f), kind: "cue", cueIdx: idx, badge: `SET CUE ${ck}`, text: `Tap ${ck} to mark Hot Cue ${ck} right on the downbeat!`, color: ["#f5a524", "#6c7cff", "#2bb3a3", "#e0566b"][idx] });
      });
      drops.forEach((dt) => {
        add({ t: Math.max(5, dt - bar * 2), end: dt - 0.2, kind: "mute", lane: other, badge: "MUTE OTHER", text: "Cut Other (O) before jumping cues or hitting the drop", color: "#ff7a45" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: "ALL STEMS!", text: "Slam All Stems (0) — try tapping Q/W/E/R to juggle!", color: "#f5a524" });
      });
    } else if (styleId === "strip-minimal") {
      add({ t: snap(2), end: snap(10), kind: "macro", macro: "drums", badge: "DRUMS START", text: "Start stripped down: Drums Only (D)!", color: "#8aa0c8" });
      add({ t: snap(Math.min(12, dur * 0.12)), kind: "unmute", lane: bass, badge: "+ ADD BASS", text: "Layer Bass (B) on top of the drums", color: "#6c7cff" });
      add({ t: snap(Math.min(22, dur * 0.22)), kind: "unmute", lane: lead, badge: "+ ADD LEAD", text: "Bring in the lead instrument!", color: "#46c878" });
      add({ t: snap(Math.min(32, dur * 0.32)), kind: "unmute", lane: other, badge: "+ ADD OTHER", text: "Press O to swell 'Other' ambience into the groove!", color: "#ff7a45" });
      add({ t: snap(Math.min(44, dur * 0.44)), kind: "drop", macro: "all", filter: 0, badge: "FULL MIX!", text: "All Stems (0) — full arrangement unlocked!", color: "#f5a524" });
      add({ t: snap(dur * 0.65), end: snap(dur * 0.76), kind: "macro", macro: "drums", badge: "STRIP BACK", text: "Strip back to Drums Only (D) for a minimalist second build", color: "#8aa0c8" });
      add({ t: snap(dur * 0.77), kind: "drop", macro: "all", filter: 0, badge: "REBUILD ALL!", text: "Bring everything back (0) for the finale!", color: "#f5a524" });
    } else if (styleId === "lead-spotlight") {
      loopPhrase(6, 10, 6, (t) => {
        add({ t, end: t + bar * 4, kind: "mute", lane: other, badge: "CLEAR OTHER", text: "Mute Other (O) to carve room for the lead instrument", color: "#ff7a45" });
        if (has("vocals")) {
          add({ t: snap(t + bar * 1), end: snap(t + bar * 4), kind: "mute", lane: "vocals", badge: "MUTE VOCALS", text: "Mute Vocals (V) — spotlight Guitar / Piano / Synth!", color: "#e0566b" });
        }
        add({ t: snap(t + bar * 4.5), kind: "drop", macro: "all", filter: 0, badge: "ALL IN!", text: "Bring Vocals & Other back in (0)!", color: "#f5a524" });
      });
    } else if (styleId === "chaos-glitch") {
      let step = 0;
      const moves = [
        () => ({ kind: "mute", lane: kick, badge: "KILL KICK", text: "Quick Kick cut!", color: "#ff7a45" }),
        () => ({ kind: "unmute", lane: kick, badge: "KICK IN!", text: "Kick back!", color: "#46c878" }),
        () => ({ kind: "macro", macro: has("vocals") ? "acapella" : "drums", badge: has("vocals") ? "ACAPELLA!" : "DRUMS!", text: "Instant scene flip!", color: "#e0566b" }),
        () => ({ kind: "drop", macro: "all", filter: 0, badge: "ALL STEMS!", text: "Slam All Stems (0)!", color: "#f5a524" }),
        () => ({ kind: "mute", lane: other, badge: "CUT OTHER", text: "Snap Other (O) off!", color: "#ff7a45" }),
        () => ({ kind: "filter", filter: 0.65, badge: "HPF STAB", text: "Sharp HPF stab (])!", color: "#2bb3a3" }),
        () => ({ kind: "filter", filter: 0, badge: "FLAT!", text: "Snap Flat (\\)!", color: "#2bb3a3" }),
        () => ({ kind: "pitch", pitch: 2, badge: "PITCH +2!", text: "Quick +2 st jump (.)!", color: "#6c7cff" }),
        () => ({ kind: "pitch", pitch: 0, badge: "PITCH 0!", text: "Snap Pitch back (/)!", color: "#6c7cff" }),
        () => ({ kind: "mute", lane: bass, badge: "CUT BASS", text: "Cut Bass (B)!", color: "#6c7cff" }),
        () => ({ kind: "drop", macro: "all", filter: 0, badge: "BOOM! ALL", text: "Full drop (0)!", color: "#f5a524" }),
      ];
      loopPhrase(4, 2, 3, (t) => {
        const m = moves[step % moves.length]();
        add(Object.assign({ t, end: t + bar * 1.8 }, m));
        step++;
      });
    } else if (styleId === "festival-mainstage") {
      drops.forEach((dt, i) => {
        add({ t: Math.max(2, dt - bar * 8), end: dt - bar * 4, kind: "macro", macro: "nodrums", badge: "HANDS UP!", text: "No Drums (N) — hands in the air for the festival breakdown!", color: "#c266d6" });
        add({ t: Math.max(3, dt - bar * 4), end: dt - 0.3, kind: "macro", macro: has("vocals") ? "acapella" : "nodrums", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) — let the stadium sing!", color: "#e0566b" });
        add({ t: Math.max(3.5, dt - bar * 3), kind: "tempo", rate: 1.05, keyLock: true, badge: "KEY LOCK +5%", text: "Key Lock (L) + Tempo +5% (=) for mainstage energy!", color: "#6c7cff" });
        add({ t: Math.max(4, dt - bar * 2), end: dt - 0.15, kind: "filter", filter: 0.72, badge: "MAX HPF!!", text: "Push HPF (]) ALL THE WAY UP — 3... 2... 1...", color: "#2bb3a3" });
        add({ t: dt, kind: "drop", macro: "all", filter: 0, badge: `DROP #${i + 1}!!`, text: "MAINSTAGE DROP!! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" });
      });
      add({ t: snap(dur * 0.92), kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Reset Tempo (Backspace) to close out the set", color: "#6c7cff" });
    } else if (styleId === "lofi-chill") {
      add({ t: snap(2), kind: "tempo", rate: 0.9, keyLock: true, badge: "CHILL 0.90x", text: "Key Lock (L) + slow Tempo (-) to 0.90x — cozy lounge pace, original pitch!", color: "#6c7cff" });
      add({ t: snap(5), end: snap(dur * 0.85), kind: "filter", filter: -0.38, badge: "LO-FI LPF", text: "Roll off harsh highs with gentle Low-Pass ([)", color: "#2bb3a3" });
      add({ t: snap(10), end: snap(dur * 0.45), kind: "mute", lane: hat, badge: "SOFT HATS", text: "Mute Hi-Hat/Perc for pillowy lo-fi drums", color: "#ff7a45" });
      add({ t: snap(dur * 0.48), end: snap(dur * 0.65), kind: "mute", lane: other, badge: "STRIP OTHER", text: "Mute Other (O) for clean late-night chords & bass", color: "#ff7a45" });
      add({ t: snap(dur * 0.68), kind: "drop", macro: "all", filter: -0.25, badge: "WARM BLOOM", text: "Bring All Stems (0) softly back in", color: "#f5a524" });
      add({ t: snap(dur * 0.88), kind: "tempo", rate: 1.0, keyLock: true, badge: "RESET 1.0x", text: "Return Tempo (Backspace) & Filter (\\) to normal", color: "#6c7cff" });
    } else {
      // Fallback generic signature for non-featured songs
      if (has("other")) {
        add({ t: snap(dur * 0.06), end: snap(dur * 0.14), kind: "mute", lane: "other", badge: "MUTE OTHER", text: "Mute 'Other' (O) to isolate the core groove", color: "#ff7a45" });
        add({ t: snap(dur * 0.14), kind: "unmute", lane: "other", badge: "OTHER IN", text: "Bring 'Other' (O) back into the mix!", color: "#46c878" });
      }
      if (has("kick")) {
        add({ t: snap(dur * 0.24), end: snap(dur * 0.34), kind: "mute", lane: "kick", badge: "MUTE KICK", text: "Pull the Kick out for a floating breakdown", color: "#ff7a45" });
      }
      add({ t: snap(dur * 0.30), end: snap(dur * 0.35), kind: "filter", filter: 0.58, badge: "HPF RISE", text: "Hold ] to sweep High-Pass up before the drop!", color: "#2bb3a3" });
      add({ t: snap(dur * 0.36), kind: "drop", macro: "all", filter: 0, badge: "DROP!", text: "SLAM THE DROP! All Stems (0) + Filter Flat (\\)!", color: "#f5a524" });
      if (has("vocals")) {
        add({ t: snap(dur * 0.50), end: snap(dur * 0.58), kind: "macro", macro: "acapella", badge: "ACAPELLA!", text: "Switch to ACAPELLA (A) — let the vocals shine!", color: "#e0566b" });
        add({ t: snap(dur * 0.58), kind: "drop", macro: "all", filter: 0, badge: "ALL STEMS!", text: "Drop the whole band back in (0)!", color: "#f5a524" });
      } else {
        add({ t: snap(dur * 0.50), end: snap(dur * 0.58), kind: "mute", lane: bass, badge: "KILL BASS", text: "Cut the Bass (B) for tension", color: "#6c7cff" });
        add({ t: snap(dur * 0.58), kind: "unmute", lane: bass, badge: "BASS DROP!", text: "Drop the Bass (B) back in!", color: "#46c878" });
      }
      add({ t: snap(dur * 0.66), end: snap(dur * 0.78), kind: "tempo", rate: 1.06, keyLock: true, badge: "KEY LOCK +6%", text: "Enable Key Lock (L) & bump Tempo (=) to +6% keeping exact pitch!", color: "#6c7cff" });
      add({ t: snap(dur * 0.78), kind: "tempo", rate: 1.0, keyLock: true, badge: "TEMPO 1.0x", text: "Snap Tempo back to 1.00x (Backspace)", color: "#6c7cff" });
      add({ t: snap(dur * 0.88), end: snap(dur * 0.96), kind: "filter", filter: -0.6, badge: "LPF OUTRO", text: "Sweep Low-Pass ([) smoothly into the outro", color: "#2bb3a3" });
    }

    cues.sort((a, b) => a.t - b.t);
    return cues;
  }

  /** Build a DJ Demo routine for any song + any of the 24 DJ styles. */
  S.djDemoFor = function (song, analysis, styleId) {
    if (!song || !analysis) return null;
    const chosenId = styleId || "signature";
    const styleMeta = S.DJ_STYLES.find((st) => st.id === chosenId) || S.DJ_STYLES[0];
    const base = S.DJ_DEMOS[song.id] || null;
    const bpm = (base && base.bpm) || Math.round((analysis.tempo && analysis.tempo.bpm) || 120);
    const downbeat = (base && base.downbeat != null) ? base.downbeat : ((analysis.tempo && analysis.tempo.downbeat) || 0);
    const cues = (chosenId === "signature" && base && base.cues)
      ? base.cues
      : generateStyleCues(chosenId, song, analysis, base);

    return hydrateDemo({
      id: song.id,
      styleId: styleMeta.id,
      styleName: styleMeta.name,
      styleGroup: styleMeta.group,
      styleDesc: styleMeta.desc,
      title: (base && base.title) || song.title || song.id,
      artist: (base && base.artist) || song.artist || "",
      bpm,
      downbeat,
      tagline: `${styleMeta.name} \u00b7 ${bpm} BPM`,
      featured: !!(base && base.featured),
      lyrics: (base && base.lyrics) || [],
      cues,
    }, analysis);
  };

  /** Current synced lyric line for a given time `t` (s). */
  S.djLyricAt = function (demo, t) {
    if (!demo || !demo.lyrics || !demo.lyrics.length) return "";
    let line = "";
    for (let i = 0; i < demo.lyrics.length; i++) {
      if (demo.lyrics[i][0] <= t + 0.15) line = demo.lyrics[i][1];
      else break;
    }
    return line;
  };

  /** Full karaoke state (prev, current, next, next2, line progress 0..1) + optional .lrc parser. */
  S.karaokeStateAt = function (lyrics, t) {
    const list = lyrics || [];
    if (!list.length) return { idx: -1, prev: "", cur: "", next: "", next2: "", progress: 0, untilFirst: 0 };
    let idx = -1;
    for (let i = 0; i < list.length; i++) {
      if (list[i][0] <= t + 0.12) idx = i;
      else break;
    }
    if (idx < 0) {
      return {
        idx: -1,
        prev: "",
        cur: "",
        next: list[0] ? list[0][1] : "",
        next2: list[1] ? list[1][1] : "",
        progress: 0,
        untilFirst: Math.max(0, list[0][0] - t),
      };
    }
    const start = list[idx][0];
    const end = idx + 1 < list.length ? list[idx + 1][0] : start + 4.5;
    const span = Math.max(0.4, end - start);
    return {
      idx,
      prev: idx > 0 ? list[idx - 1][1] : "",
      cur: list[idx][1],
      next: idx + 1 < list.length ? list[idx + 1][1] : "",
      next2: idx + 2 < list.length ? list[idx + 2][1] : "",
      progress: S.clamp((t - start) / span, 0, 1),
      untilFirst: 0,
    };
  };

  /** Parse a standard .lrc lyrics file into sorted [timeSec, text] pairs. */
  S.parseLrc = function (text) {
    const out = [];
    const lines = String(text || "").split(/\r?\n/);
    for (const raw of lines) {
      const m = raw.match(/\[(\d+):(\d+(?:\.\d+)?)\]\s*(.*)$/);
      if (m) {
        const sec = parseInt(m[1], 10) * 60 + parseFloat(m[2]);
        const txt = (m[3] || "").trim();
        if (txt) out.push([sec, txt]);
      }
    }
    out.sort((a, b) => a[0] - b[0]);
    return out;
  };

  // ---- DJ Cue Highway Canvas Renderer (horizontal Guitar-Hero-style DJ runway) ----------------------
  function cueRow(c) {
    if (c.kind === "mute" || c.kind === "unmute") return 0;
    if (c.kind === "macro" || c.kind === "drop" || c.kind === "cue") return 1;
    if (c.kind === "filter") return 2;
    return 3; // tempo / pitch / keylock / loop
  }

  function roundRect(ctx, x, y, w, h, r) {
    r = Math.min(r, w / 2, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  S.drawDjHighway = function (canvas, demo, state) {
    if (!canvas || !demo) return;
    const dpr = root.devicePixelRatio || 1;
    const W = Math.max(200, Math.floor(canvas.clientWidth || 720));
    const H = Math.max(76, Math.floor(canvas.clientHeight || 96));
    if (canvas.width !== Math.floor(W * dpr) || canvas.height !== Math.floor(H * dpr)) {
      canvas.width = Math.floor(W * dpr);
      canvas.height = Math.floor(H * dpr);
    }
    const ctx = canvas.getContext("2d");
    ctx.save();
    ctx.scale(dpr, dpr);

    // Background gradient
    const bg = ctx.createLinearGradient(0, 0, W, 0);
    bg.addColorStop(0, "#0a0d16");
    bg.addColorStop(0.18, "#101627");
    bg.addColorStop(1, "#090c14");
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    const t = (state && state.time) || 0;
    const lookBehind = 1.8;
    const lookAhead = 9.5;
    const totalWin = lookBehind + lookAhead;
    const hitX = Math.round(W * (lookBehind / totalWin));
    const xOf = (sec) => hitX + ((sec - t) / lookAhead) * (W - hitX - 10);

    // 4 horizontal lanes
    const ROWS = [
      { label: "STEMS", color: "#ff7a45" },
      { label: "SCENES", color: "#f5a524" },
      { label: "FILTER", color: "#2bb3a3" },
      { label: "TEMPO", color: "#6c7cff" },
    ];
    const padY = 5;
    const rowH = (H - padY * 2) / ROWS.length;
    ctx.font = "700 8.5px ui-monospace, SFMono-Regular, monospace";
    ctx.textBaseline = "middle";

    ROWS.forEach((row, i) => {
      const y = padY + i * rowH;
      ctx.fillStyle = i % 2 === 0 ? "rgba(255,255,255,0.02)" : "rgba(255,255,255,0.008)";
      ctx.fillRect(0, y, W, rowH);
      ctx.strokeStyle = "rgba(255,255,255,0.05)";
      ctx.beginPath();
      ctx.moveTo(0, y + rowH);
      ctx.lineTo(W, y + rowH);
      ctx.stroke();
      ctx.fillStyle = "rgba(255,255,255,0.28)";
      ctx.fillText(row.label, 6, y + rowH / 2);
    });

    // Beat-synced vertical grid lines
    const bpm = S.clamp(demo.bpm || 120, 60, 220);
    const beatSec = 60 / bpm;
    const db = demo.downbeat || 0;
    const firstBeat = Math.floor((t - lookBehind - db) / beatSec);
    const lastBeat = Math.ceil((t + lookAhead - db) / beatSec);
    for (let b = firstBeat; b <= lastBeat; b++) {
      const bt = db + b * beatSec;
      const x = xOf(bt);
      if (x < 44 || x > W) continue;
      const isBar = ((b % 4) + 4) % 4 === 0;
      ctx.strokeStyle = isBar ? "rgba(255,255,255,0.13)" : "rgba(255,255,255,0.04)";
      ctx.lineWidth = isBar ? 1.2 : 1;
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, H);
      ctx.stroke();
    }

    // Glowing NOW hit bar (pulses on beat)
    const beatPhase = (((t - db) / beatSec) % 1 + 1) % 1;
    const pulse = Math.pow(Math.max(0, 1 - beatPhase * 3.5), 2);
    const glow = ctx.createLinearGradient(hitX - 18, 0, hitX + 18, 0);
    glow.addColorStop(0, "rgba(245,165,36,0)");
    glow.addColorStop(0.5, `rgba(245,165,36,${0.18 + pulse * 0.22})`);
    glow.addColorStop(1, "rgba(245,165,36,0)");
    ctx.fillStyle = glow;
    ctx.fillRect(hitX - 18, 0, 36, H);

    ctx.strokeStyle = `rgba(255,210,122,${0.75 + pulse * 0.25})`;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(hitX, 0);
    ctx.lineTo(hitX, H);
    ctx.stroke();

    // Draw cue pills
    const hits = (state && state.hits) || new Map();
    const cues = demo.cues || [];
    for (let i = 0; i < cues.length; i++) {
      const c = cues[i];
      const endT = c.end || c.t + 1.2;
      if (endT < t - lookBehind || c.t > t + lookAhead + 0.5) continue;
      const row = cueRow(c);
      const y = padY + row * rowH + 2;
      const h = Math.max(15, rowH - 4);
      const x = xOf(c.t);
      const hitState = hits.get(i);
      const col = hitState === "hit" ? "#46c878" : hitState === "auto" ? "#45d4ff" : (c.color || ROWS[row].color);
      const isNow = t >= c.t - 0.65 && t <= c.t + 1.35;
      const isPast = t > c.t + 1.5 && !hitState;

      if (c.end && c.end > c.t + 0.5) {
        const xEnd = Math.min(W - 4, xOf(c.end));
        if (xEnd > x + 6) {
          ctx.save();
          ctx.globalAlpha = isPast ? 0.16 : 0.28;
          ctx.fillStyle = col;
          roundRect(ctx, Math.max(44, x), y + 4, Math.max(4, xEnd - Math.max(44, x)), h - 8, 4);
          ctx.fill();
          ctx.restore();
        }
      }

      if (x < 40 || x > W + 40) continue;

      const keyTxt = c.key || "?";
      const badgeTxt = (hitState === "hit" ? "\u2713 " : hitState === "auto" ? "\u26a1 " : "") + (c.badge || "");
      ctx.font = "800 10px ui-monospace, SFMono-Regular, monospace";
      const kw = Math.max(18, ctx.measureText(keyTxt).width + 10);
      ctx.font = "750 9.5px system-ui, -apple-system, sans-serif";
      const bw = ctx.measureText(badgeTxt).width + 10;
      const pillW = kw + bw + 4;

      ctx.save();
      ctx.globalAlpha = isPast ? 0.36 : 1.0;

      ctx.fillStyle = isNow ? col : "#161d2e";
      ctx.strokeStyle = col;
      ctx.lineWidth = isNow ? 2 : 1.3;
      if (isNow) {
        ctx.shadowColor = col;
        ctx.shadowBlur = 12;
      }
      roundRect(ctx, x, y, pillW, h, 6);
      ctx.fill();
      ctx.stroke();
      ctx.shadowBlur = 0;

      ctx.fillStyle = isNow ? "#0d111a" : col;
      roundRect(ctx, x + 2, y + 2, kw, h - 4, 4);
      ctx.fill();

      ctx.fillStyle = isNow ? "#ffffff" : "#0b0e15";
      ctx.font = "850 10px ui-monospace, SFMono-Regular, monospace";
      ctx.textAlign = "center";
      ctx.fillText(keyTxt, x + 2 + kw / 2, y + h / 2 + 0.5);

      ctx.fillStyle = isNow ? "#0d111a" : "#eef1f8";
      ctx.font = "750 9.5px system-ui, -apple-system, sans-serif";
      ctx.textAlign = "left";
      ctx.fillText(badgeTxt, x + kw + 6, y + h / 2 + 0.5);
      ctx.restore();
    }

    ctx.fillStyle = "#ffd27a";
    ctx.font = "850 8.5px ui-monospace, SFMono-Regular, monospace";
    ctx.textAlign = "center";
    ctx.fillText("NOW", hitX, 7);
    ctx.restore();
  };
})(typeof window !== "undefined" ? window : globalThis);
