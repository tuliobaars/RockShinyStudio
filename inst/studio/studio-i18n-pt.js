/* ---------------------------------------------------------------------------
 * studio-i18n-pt.js -- Brazilian Portuguese (PT-BR) localization for
 * RockShiny Studio, DJ Highway (all 24 styles), and Karaoke Stage.
 *
 * Activated automatically when window.RSStudioLang === "pt" (used by pt.html)
 * or ?lang=pt. English (index.html) stays 100% untouched when inactive.
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});

  function detectLang() {
    if (root.RSStudioLang) return String(root.RSStudioLang).toLowerCase().startsWith("pt") ? "pt" : "en";
    try {
      const q = new URLSearchParams(root.location && root.location.search || "").get("lang");
      if (q && q.toLowerCase().startsWith("pt")) return "pt";
    } catch (e) { /* */ }
    return "en";
  }

  S.lang = detectLang();
  S.isPt = () => S.lang === "pt";
  S.t = (en, pt) => (S.lang === "pt" && pt != null ? pt : en);

  if (S.lang !== "pt") return;

  // ---- 1. Translate Smart Controls metadata -------------------------------------------------------
  const CTRL_PT = {
    attack: ["Ataque", "Envelope", "Tempo para o som subir de volume ao tocar. 0: ataque original da grava\u00e7\u00e3o."],
    decay: ["Decaimento", "Envelope", "Velocidade com que o volume cai at\u00e9 a Sustenta\u00e7\u00e3o ap\u00f3s o ataque."],
    sustain: ["Sustenta\u00e7\u00e3o", "Envelope", "N\u00edvel mantido enquanto a tecla est\u00e1 pressionada (100%: envelope original)."],
    release: ["Libera\u00e7\u00e3o", "Envelope", "Tempo para o som desaparecer depois que voc\u00ea solta a tecla."],
    cutoff: ["Brilho", "Timbre", "Filtro passa-baixas: diminua para um som mais escuro e suave."],
    resonance: ["Resson\u00e2ncia", "Timbre", "\u00canfase na frequ\u00eancia de Brilho: cria um pico estilo sintetizador."],
    drive: ["Distor\u00e7\u00e3o", "Timbre", "Overdrive: calor e presen\u00e7a at\u00e9 distor\u00e7\u00e3o pesada."],
    chorus: ["Chorus", "Espa\u00e7o", "C\u00f3pias levemente desafinadas: largura est\u00e9reo e brilho."],
    reverb: ["Reverb", "Espa\u00e7o", "A sala: de seco at\u00e9 um grande sal\u00e3o."],
    vibrato: ["Vibrato", "Afina\u00e7\u00e3o", "Profundidade da oscila\u00e7\u00e3o de tom (cents)."],
    rate: ["Velocidade", "Afina\u00e7\u00e3o", "Velocidade do vibrato."],
    octave: ["Oitava", "Afina\u00e7\u00e3o", "Toca oitavas acima ou abaixo."],
    tune: ["Afina\u00e7\u00e3o", "Afina\u00e7\u00e3o", "Ajuste fino em cents."],
    volume: ["Volume", "Sa\u00edda", "N\u00edvel de volume do instrumento."],
    velocity: ["Din\u00e2mica", "Sa\u00edda", "Quanto o som fica mais suave quando voc\u00ea toca fraco."],
  };
  if (S.CONTROLS) {
    for (const [k, [lbl, grp, help]] of Object.entries(CTRL_PT)) {
      if (S.CONTROLS[k]) { S.CONTROLS[k][0] = lbl; S.CONTROLS[k][1] = grp; }
      if (S.CONTROL_HELP) S.CONTROL_HELP[k] = help;
    }
  }

  // ---- 2. Translate all 24 DJ Styles / Approaches -------------------------------------------------
  const STYLES_PT = {
    signature: ["Set Clube Assinatura", "Destaques", "Remix completo: tens\u00e3o em Acapella, subidas de HPF, cortes de instrumentos e Trava de Tom."],
    "acapella-drop": ["Ca\u00e7ador de Drop Acapella", "Voz e Drops", "Deixa s\u00f3 a Voz (A) antes dos refr\u00f5es e solta Todos os Canais (0) bem na batida!"],
    "hpf-riser": ["Tens\u00e3o & Soltura (HPF)", "Arte do Filtro", "Sobe o Filtro Agudo (]) cortando o Bumbo (K) e volta pro Plano (\\) no drop!"],
    "lpf-dive": ["Mergulho Subaqu\u00e1tico (LPF)", "Arte do Filtro", "Mergulha os versos no grave abafado ([) e explode cristalino (\\) no refr\u00e3o."],
    "filter-pendulum": ["P\u00eandulo de Filtro", "Arte do Filtro", "Alterna mergulhos graves ([) e subidas agudas (]) frase por frase."],
    "kick-tease": ["Suspense no Bumbo", "Controle de Bateria", "Tira o Bumbo (K) por 4 compassos e devolve com for\u00e7a na cabe\u00e7a do compasso!"],
    "drum-break": ["Solo de Bateria & Percuss\u00e3o", "Controle de Bateria", "Corta para S\u00f3 Bateria (D), brinca com Caixa (S) e Chimbal (H), e volta com a banda toda (0)."],
    "other-sculptor": ["Escultor de Outros (Tecla O)", "Cirurgia de Canais", "Destaca a tecla exclusiva O (Outros): limpa ambi\u00eancias nos versos e abre no refr\u00e3o."],
    "bass-dropper": ["Drop de Sub-Grave", "Graves", "Corta o Baixo (B) antes do refr\u00e3o para o grave bater com o dobro de impacto no drop!"],
    "crowd-singalong": ["Coro da Plateia", "Voz e Drops", "Muta a Voz (V) no refr\u00e3o para a galera cantar junto e traz a Voz de volta!"],
    "dub-mix": ["Mix Dub & Eco", "Estilos Remix", "Base Instrumental (X) com entradas de Voz (V), filtro grave ([) e cortes de Caixa/Outros."],
    "floating-breakdown": ["Pausa Flutuante", "Mel\u00f3dico", "Tira toda a bateria (N) para deixar melodias e voz flutuarem antes do drop (0)."],
    "keylock-ramp": ["Acelera\u00e7\u00e3o com Tom Travado", "Tempo e Tom", "Ativa Trava de Tom (L) e acelera o andamento (=) at\u00e9 1.14x sem alterar a voz!"],
    "slowed-vibe": ["Vibe Lenta & Grave", "Tempo e Tom", "Desacelera (-) para 0.86x com Tom mais grave (-2 st) e filtro quente ([)."],
    "nightcore-flip": ["Virada Nightcore Turbo", "Tempo e Tom", "Destrava o tom, acelera para 1.18x + Tom +2 st com cortes r\u00e1pidos de Bumbo e Voz."],
    "pitch-mashup": ["Modula\u00e7\u00e3o de Tom ao Vivo", "Tempo e Tom", "Mant\u00e9m o andamento fixo enquanto sobe/desce o Tom (+2, +3, -2, 0 st) ao vivo!"],
    "vinyl-brake": ["Freio de Vinil & Retomada", "Turntablism", "Simula o disco parando (Trava OFF, andamento 0.72x + LPF) e solta de volta a 1.0x!"],
    "loop-stutter": ["Loop Repetido no Compasso", "Loops e Cues", "Trava um loop de 4 compassos (Z) com subida de HPF (]) e solta direto no drop!"],
    "cue-juggler": ["Malabarismo de Hot Cues", "Loops e Cues", "Marca pontos Cue (Q W E R) nos momentos-chave para saltar e brincar ao vivo."],
    "strip-minimal": ["Constru\u00e7\u00e3o Camada a Camada", "Cirurgia de Canais", "Come\u00e7a s\u00f3 na Bateria (D) e vai somando Baixo, Guitarra, Outros (O) e Voz!"],
    "lead-spotlight": ["Holofote na Guitarra & Solo", "Mel\u00f3dico", "Limpa Outros (O) e Voz (V) para deixar Guitarra (G), Piano (P) ou Solo brilharem."],
    "chaos-glitch": ["Desafio Arcade Fren\u00e9tico", "Desafio", "Trocas r\u00e1pidas a cada 2 compassos: cortes, Acapella, filtros e saltos de tom!"],
    "festival-mainstage": ["Palco Principal de Festival", "Destaques", "F\u00f3rmula de festival: Sem Bateria -> Acapella -> Tom Travado +5% -> HPF m\u00e1ximo -> DROP!"],
    "lofi-chill": ["Lounge Lo-Fi Relaxante", "Estilos Remix", "Desacelera para 0.90x com Tom Travado (L), suaviza agudos ([) e tira o Chimbal (H)."],
  };
  if (S.DJ_STYLES) {
    for (const st of S.DJ_STYLES) {
      if (STYLES_PT[st.id]) {
        st.name = STYLES_PT[st.id][0];
        st.group = STYLES_PT[st.id][1];
        st.desc = STYLES_PT[st.id][2];
      }
    }
  }

  // ---- 3. Wrap djDemoFor so every cue badge & instruction renders in natural PT-BR ----------------
  const BADGE_PT = {
    "MUTE OTHER": "MUTAR OUTROS",
    "BRING OTHER": "VOLTAR OUTROS",
    "OTHER IN": "OUTROS IN",
    "OTHER SWELL!": "OUTROS ABRE!",
    "CLEAR OTHER": "LIMPAR OUTROS",
    "CUT OTHER": "CORTAR OUTROS",
    "STRIP OTHER": "TIRAR OUTROS",
    "LPF WARM": "LPF QUENTE",
    "LPF GROOVE": "LPF GRAVE",
    "LPF DIVE": "MERGULHO LPF",
    "LPF DIP": "LPF SUAVE",
    "LPF OUTRO": "FINAL LPF",
    "LPF CHOKE": "LPF ABAFA",
    "LO-FI LPF": "LPF LO-FI",
    "WARM LPF": "LPF QUENTE",
    "SWING LPF": "FILTRO GRAVE",
    "SWING HPF": "FILTRO AGUDO",
    "FILTER FLAT": "FILTRO PLANO",
    "CENTER FLAT": "FILTRO PLANO",
    "FLAT!": "PLANO!",
    "SURFACE!": "ABRE TUDO!",
    "KILL BASS": "CORTAR BAIXO",
    "CUT BASS": "CORTAR BAIXO",
    "BASS DROP!": "DROP BAIXO!",
    "ACAPELLA!": "ACAPELLA!",
    "HPF RISE": "SUBIDA HPF",
    "HPF RISE!": "SUBIDA HPF!",
    "HPF RISER!": "SUBIDA HPF!",
    "HPF BUILD": "SUBIDA HPF",
    "HPF BUILD!": "SUBIDA HPF!",
    "HPF TRIM": "HPF LEVE",
    "HPF KISS": "TOQUE HPF",
    "HPF STAB": "GOLPE HPF",
    "HPF PEAK!": "PICO HPF!",
    "AIRY HPF": "HPF A\u00c9REO",
    "MAX HPF!!": "HPF M\u00c1XIMO!!",
    "CLUB DROP #1!": "DROP CLUBE #1!",
    "GROOVE DROP!": "DROP GROOVE!",
    "OPEN INTRO!": "ABRE INTRO!",
    "LPF INTRO": "INTRO LPF",
    "FULL GROOVE!": "GROOVE TOTAL!",
    "KICK TEASE": "TIRA BUMBO",
    "BEAT DROP!": "DROP BATIDA!",
    "SUB BACK!": "VOLTA GRAVE!",
    "FULL BEAT!": "BATIDA TOTAL!",
    "KEY LOCK -8%": "TOM TRAV. -8%",
    "MASSIVE DROP!": "DROP PESADO!",
    "CROWD HOOK!": "PLATEIA CANTA!",
    "HPF LIFT": "TOQUE HPF",
    "BAND IN!": "BANDA ENTRA!",
    "PIANO SURGE!": "ENTRA PIANO!",
    "CLEAN MIX": "MIX LIMPO",
    "CLIMAX DROP!": "DROP CL\u00cdMAX!",
    "PIANO & SOLO!": "PIANO & SOLO!",
    "DROP!": "DROP!",
    "DROP #1!": "DROP #1!",
    "DROP #2!!": "DROP #2!!",
    "MEGA DROP!": "MEGA DROP!",
    "BIG DROP!": "GRANDE DROP!",
    "HOUSE DROP!": "DROP HOUSE!",
    "CHORUS DROP!": "DROP REFR\u00c3O!",
    "FINALE DROP!": "DROP FINAL!",
    "HYPER DROP!": "DROP TURBO!",
    "FULL DROP!": "DROP TOTAL!",
    "MUTE KICK": "MUTAR BUMBO",
    "CUT KICK": "CORTAR BUMBO",
    "KILL KICK": "CORTAR BUMBO",
    "KICK OUT": "TIRA BUMBO",
    "KICK BACK!": "VOLTA BUMBO!",
    "KICK IN!": "BUMBO IN!",
    "KICK SLAM!": "BUMBO FORTE!",
    "DROP KICK!": "SOLTA BUMBO!",
    "FAKEOUT!": "SUSPENSE!",
    "DRUMS ONLY": "S\u00d3 BATERIA",
    "DRUMS START": "S\u00d3 BATERIA",
    "DRUMS BACK!": "VOLTA BATERIA!",
    "NO DRUMS": "SEM BATERIA",
    "HANDS UP!": "M\u00c3OS PRO ALTO!",
    "ALL STEMS": "TODOS CANAIS",
    "ALL STEMS!": "TODOS CANAIS!",
    "ALL IN!": "ENTRA TUDO!",
    "FULL BAND!": "BANDA TODA!",
    "FULL MIX!": "MIX COMPLETO!",
    "REBUILD ALL!": "TUDO DE VOLTA!",
    "MUTE GUITAR": "MUTAR GUITARRA",
    "GUITAR IN!": "GUITARRA IN!",
    "GUITAR SOLO!": "SOLO GUITARRA!",
    "PIANO INTRO": "INTRO PIANO",
    "MUTE VOCALS": "MUTAR VOZ",
    "VOCALS BACK!": "VOLTA VOZ!",
    "VOCALS IN!": "VOZ IN!",
    "VOCAL ECHO": "ECO DE VOZ",
    "VOCAL OUT": "TIRA VOZ",
    "CROWD SING!": "PLATEIA CANTA!",
    "KEY LOCK +5%": "TOM TRAV. +5%",
    "KEY LOCK +6%": "TOM TRAV. +6%",
    "KEY LOCK +8%": "TOM TRAV. +8%",
    "TEMPO 1.0x": "TEMPO 1.0x",
    "RESET 1.0x": "TEMPO 1.0x",
    "NORMAL 1.0x": "TEMPO 1.0x",
    "FULL SPEED!": "VEL. NORMAL!",
    "PITCH +2 ST": "TOM +2 ST",
    "PITCH -2 ST": "TOM -2 ST",
    "PITCH +3 ST": "TOM +3 ST",
    "PITCH 0 ST": "TOM 0 ST",
    "PITCH RESET": "TOM ORIGINAL",
    "ORIGINAL KEY": "TOM ORIGINAL",
    "MODULATE +1": "SUBIR +1 ST",
    "4-BAR LOOP": "LOOP 4 COMP.",
    "LOOP HPF!": "LOOP + HPF!",
    "VINYL BRAKE!": "FREIO VINIL!",
    "HOLD THE LINE!": "HOLD THE LINE!",
    "CHORUS #2!": "REFR\u00c3O #2!",
    "FINAL CHORUS!": "REFR\u00c3O FINAL!",
    "DUB BASE": "BASE DUB",
    "DUB WASH": "FILTRO DUB",
    "OPEN MIX": "ABRIR MIX",
    "STRIP BACK": "LIMPAR MIX",
    "SOFT HATS": "CHIMBAL OFF",
    "WARM BLOOM": "VOLTA SUAVE",
    "CHILL 0.90x": "SUAVE 0.90x",
    "SLOW 0.88x": "LENTO 0.88x",
    "HYPER 1.18x": "TURBO 1.18x",
    "CLEAR MIX": "FILTRO PLANO",
    "CUT SNARE": "CORTAR CAIXA",
    "+ ADD BASS": "+ SOMAR BAIXO",
    "+ ADD LEAD": "+ SOMAR SOLO",
    "+ ADD OTHER": "+ SOMAR OUTROS",
  };

  function translateCueTextPt(c) {
    if (c.kind === "mute") {
      if (c.lane === "other") return "Aperte O para mutar 'Outros' — deixe os instrumentos principais bem limpos!";
      if (c.lane === "kick") return "Tire o Bumbo (K) para criar suspense antes da pr\u00f3xima batida!";
      if (c.lane === "bass") return "Corte o Baixo (B) para dar mais impacto quando ele voltar!";
      if (c.lane === "guitar") return "Mute a Guitarra (G) para destacar o ritmo e o groove!";
      if (c.lane === "vocals") return "Mute a Voz (V) — deixe a plateia cantar esse trecho!";
      return `Mute este instrumento (${c.key}) para abrir espa\u00e7o na mix!`;
    }
    if (c.kind === "unmute") {
      if (c.lane === "other") return "Aperte O para trazer 'Outros' de volta com toda a ambi\u00eancia!";
      if (c.lane === "kick") return "Solte o Bumbo (K) de volta bem na cabe\u00e7a do compasso!";
      if (c.lane === "bass") return "Devolva o Baixo (B) — sinta o peso do grave!";
      if (c.lane === "guitar") return "Traga a Guitarra (G) de volta com tudo!";
      if (c.lane === "vocals") return "Traga a Voz (V) de volta na hora certa!";
      return `Desmute este canal (${c.key}) para somar na batida!`;
    }
    if (c.kind === "drop") return "HORA DO DROP!! Aperte 0 (Todos os Canais) + \\ (Filtro Plano)!";
    if (c.kind === "macro") {
      if (c.macro === "acapella") return "Mude para ACAPELLA (A) — deixe s\u00f3 a voz flutuando antes do drop!";
      if (c.macro === "drums") return "V\u00e1 para S\u00f3 Bateria (D) — destaque total para a percuss\u00e3o!";
      if (c.macro === "nodrums") return "Aperte Sem Bateria (N) — pausa mel\u00f3dica flutuante!";
      if (c.macro === "instrumental") return "Mude para Instrumental (X) — modo karaok\u00ea / solo de instrumentos!";
      return "Aperte 0 para trazer Todos os Canais de volta!";
    }
    if (c.kind === "filter") {
      if (c.filter < -0.05) return "Segure [ para mergulhar no Filtro Grave (LPF) quente e abafado";
      if (c.filter > 0.05) return "Segure ] para subir o Filtro Agudo (HPF) e criar tens\u00e3o pro drop!";
      return "Aperte \\ para voltar o Filtro DJ ao Plano cristalino!";
    }
    if (c.kind === "tempo") {
      if (Math.abs((c.rate || 1) - 1) < 0.005) return "Aperte Backspace (\u232b) para voltar o andamento para 1.00x!";
      const pct = Math.round(((c.rate || 1) - 1) * 100);
      if (c.keyLock) return `Ative Travar Tom (L) e ajuste o andamento (${pct > 0 ? "=" : "-"}) para ${(c.rate || 1).toFixed(2)}x — mesmo tom original!`;
      return `Ajuste o andamento (${pct > 0 ? "=" : "-"}) para ${(c.rate || 1).toFixed(2)}x (efeito vinil)!`;
    }
    if (c.kind === "pitch") {
      if (!c.pitch) return "Aperte / para voltar o Tom para 0 semitons (tom original)!";
      return `Mude o Tom (${c.pitch > 0 ? "." : ","}) para ${c.pitch > 0 ? "+" : ""}${c.pitch} semitons!`;
    }
    if (c.kind === "loop") {
      return c.loopBars ? `Aperte Z para travar um Loop de ${c.loopBars} compassos!` : "Aperte Z para sair do Loop direto no drop!";
    }
    if (c.kind === "cue") return `Aperte ${c.key} para marcar o Ponto Cue ${c.key} bem na batida!`;
    return c.text;
  }

  if (typeof S.djDemoFor === "function") {
    const origDjDemoFor = S.djDemoFor;
    S.djDemoFor = function (song, analysis, styleId) {
      const demo = origDjDemoFor(song, analysis, styleId);
      if (!demo) return demo;
      demo.cues = (demo.cues || []).map((c) => {
        let badge = BADGE_PT[c.badge] || c.badge;
        badge = badge
          .replace(/^ACAPELLA #/, "ACAPELLA #")
          .replace(/^DROP #/, "DROP #")
          .replace(/^RELEASE #/, "SOLTA #")
          .replace(/^SUB DROP #/, "GRAVE #")
          .replace(/^EXIT LOOP #/, "SAIR LOOP #")
          .replace(/^SLAM 1\.0x #/, "VOLTA 1.0x #")
          .replace(/^SET CUE /, "MARCAR CUE ")
          .replace(/^LOCK \+/, "TRAVA +")
          .replace(/^EASE \+/, "ALIVIA +")
          .replace(/^MAX \+/, "M\u00c1X +");
        return Object.assign({}, c, { badge, text: translateCueTextPt(c) });
      });
      return demo;
    };
  }

  // ---- 4. Comprehensive Exact UI String Dictionary (EN -> PT-BR) ----------------------------------
  const EXACT_PT = {
    // Top tabs & header
    "Song": "M\u00fasica",
    "Listen to a song": "Ouvir uma m\u00fasica",
    "Components": "Componentes",
    "The song taken apart": "Instrumentos separados",
    "Instruments": "Instrumentos",
    "Play the presets": "Tocar os presets",
    "Create": "Criar",
    "Riffs into songs": "Criar m\u00fasicas",
    "Tutorial": "Tutorial",
    "Tutorial & Guide": "Tutorial e Guia",
    "ANALYSIS: OFF": "AN\u00c1LISE: OFF",
    "ANALYSIS: ON": "AN\u00c1LISE: ON",
    "In the browser": "No navegador",

    // Song page
    "Songs": "M\u00fasicas",
    "Open a song\u2026": "Abrir uma m\u00fasica\u2026",
    "or drop an audio file anywhere on the page.": "ou arraste um arquivo de \u00e1udio para qualquer lugar da p\u00e1gina.",
    "Listen": "Ouvir",
    "Loop": "Repetir",
    "Do something with it": "O que fazer com ela",
    "Take it apart": "Separar instrumentos",
    "See its components": "Ver componentes",
    "Make a preset from the selection": "Criar instrumento da sele\u00e7\u00e3o",
    "taken apart": "separada",
    "yours": "sua",
    "DJ Demo": "Demo DJ",
    "Karaoke": "Karaok\u00ea",
    "No songs yet: open one.": "Nenhuma m\u00fasica ainda: abra uma.",

    // Components / Mixer / DJ Mode
    "Original": "Original",
    "All components": "Todos os canais",
    "DJ Mode": "Modo DJ",
    "Export MIDI": "Exportar MIDI",
    "Send to Create": "Enviar para Criar",
    "This component": "Este componente",
    "the whole mix": "a m\u00fasica completa",
    "the rest of the song": "o restante da m\u00fasica",
    "the stems load when you play": "os canais carregam ao apertar play",
    "stems ready": "canais prontos",
    "Play its preset": "Tocar este som",
    "Save to my library": "Salvar na biblioteca",
    "Export lane MIDI": "Exportar MIDI do canal",
    "Play this lane with": "Tocar este canal com",
    "DJ HIGHWAY": "PISTA DJ",
    "Shuffle": "Aleat\u00f3rio",
    "Next Cue \u23ed": "Pr\u00f3x. Dica \u23ed",
    "GET READY": "PREPARE-SE",
    "Press Space to start the DJ Demo!": "Aperte Espa\u00e7o para come\u00e7ar a Demo DJ!",
    "FREESTYLE": "ESTILO LIVRE",
    "FINALE": "FINAL",
    "Ride the outro!": "Curta o encerramento!",
    "MACROS": "ATALHOS",
    "All Stems": "Todos Canais",
    "Instrumental": "Instrumental",
    "Acapella": "Acapella",
    "Drums Only": "S\u00f3 Bateria",
    "No Drums": "Sem Bateria",
    "DJ Filter": "Filtro DJ",
    "Flat": "Plano",
    "Flat \\": "Plano \\",
    "Play Along": "Tocar Junto",
    "Auto-DJ: ON": "Auto-DJ: ON",
    "Level": "N\u00edvel",
    "Stem": "Canal",
    "Separated by": "Separado por",
    "Range": "Extens\u00e3o",
    "Cleanness": "Clareza",
    "Envelope": "Envelope",
    "Tempo": "Andam.",
    "Lock L": "Tom L",
    "Lock \u2713": "Tom \u2713",
    "\\ Flat": "\\ Plano",
    "Pitch": "Tom",
    "Beat Loop": "Loop Compasso",
    "Hot Cues": "Pontos Cue",
    "Set": "Marcar",
    "Exit": "Sair",

    // Stem / Lane names & categories
    "Vocals": "Voz",
    "Voice": "Voz",
    "Bass": "Baixo",
    "Guitar": "Guitarra",
    "Piano": "Piano",
    "Strings": "Cordas",
    "Synth Lead": "Sint. Solo",
    "Synth Keys": "Sint. Teclas",
    "Synth Pluck": "Sint. Dedilh.",
    "Pad": "Pad",
    "Kick": "Bumbo",
    "Snare": "Caixa",
    "Hi-hat": "Chimbal",
    "Hat": "Chimbal",
    "Percussion": "Percuss\u00e3o",
    "Other": "Outros",
    "Pluck": "Cordas",
    "Keys": "Teclas",
    "Lead": "Solo",

    // Instruments & Library
    "Library": "Biblioteca",
    "Smart Controls": "Controles Inteligentes",
    "Keyboard": "Teclado",
    "Reset": "Redefinir",
    "Riffs for this sound": "Riffs para este som",
    "About this sound": "Sobre este som",
    "Keyboards": "Teclados",
    "Mallets": "Perc. Mel\u00f3dica",
    "Guitars": "Guitarras",
    "Brass": "Metais",
    "Woodwinds": "Madeiras",
    "Synths": "Sintetizadores",
    "Voices": "Vozes",
    "World": "Mundo",
    "Drums": "Bateria",
    "From songs": "Das m\u00fasicas",
    "My library": "Minha biblioteca",
    "My libraries": "Minhas bibliotecas",
    "New library": "Nova biblioteca",
    "Export pack": "Exportar pacote",
    "Import pack": "Importar pacote",
    "Save": "Salvar",
    "as recorded": "original",
    "open": "aberto",

    // Create DAW
    "Riffs": "Riffs",
    "Arrangement": "Arranjo",
    "Notes": "Notas",
    "BPM ": "BPM ",
    "Key ": "Tom ",
    "Swing ": "Swing ",
    "Grid ": "Grade ",
    "Pattern ": "Padr\u00e3o ",
    "Velocity ": "For\u00e7a ",
    "as written": "original",
    "Undo": "Desfazer",
    "Export": "Exportar",
    "Save as riff": "Salvar como riff",
    "Pick a clip (or add a riff) to see its notes.": "Escolha um trecho (ou adicione um riff) para ver as notas.",
    "Nothing here.": "Nada por aqui.",

    // Tour & generic
    "Skip": "Pular",
    "Next": "Pr\u00f3ximo",
    "Back": "Voltar",
    "Done": "Concluir",
    "Start guided tour": "Iniciar tour guiado",
    "Close": "Fechar",
  };

  function translateString(txt) {
    if (!txt) return txt;
    const trimmed = txt.trim();
    if (!trimmed) return txt;
    if (EXACT_PT[trimmed]) return txt.replace(trimmed, EXACT_PT[trimmed]);
    if (EXACT_PT[txt]) return EXACT_PT[txt];
    // Dynamic pattern translations
    if (trimmed.startsWith("loading the stems")) return trimmed.replace("loading the stems", "carregando canais");
    if (trimmed.startsWith("DJ Demo: ")) return "Demo DJ: " + trimmed.slice(9);
    if (trimmed.startsWith("Song: ")) return "M\u00fasica: " + trimmed.slice(6);
    if (trimmed.startsWith("Hits ")) return trimmed.replace(/^Hits /, "Acertos ");
    if (trimmed.startsWith("NEXT IN ")) return trimmed.replace(/^NEXT IN /, "PR\u00d3X. EM ");
    if (trimmed.startsWith("IN ") && trimmed.includes("\u00b7")) return trimmed.replace(/^IN /, "EM ");
    if (trimmed.startsWith("NOW!")) return trimmed.replace(/^NOW!/, "AGORA!");
    if (trimmed.startsWith("\u2713 HIT!")) return trimmed.replace(/^\u2713 HIT!/, "\u2713 ACERTOU!");
    if (trimmed === "Off \u00b7 Z") return "Off \u00b7 Z";
    if (/^\d+ bars?$/.test(trimmed)) return trimmed.replace(/bars?/, (m) => (m === "bar" ? "compasso" : "compassos"));
    return txt;
  }

  function translateTree(node) {
    if (!node) return;
    if (node.nodeType === 3) {
      const next = translateString(node.nodeValue);
      if (next !== node.nodeValue) node.nodeValue = next;
      return;
    }
    if (node.nodeType !== 1) return;
    // Skip dynamic lyric lines and user song titles/artists so we never mangle lyrics!
    if (
      node.classList &&
      (node.classList.contains("rss-dj-prompt-lyric") ||
        node.classList.contains("rss-kar-lines") ||
        node.classList.contains("rss-song-title") ||
        node.classList.contains("rss-parts-song") ||
        node.classList.contains("rss-lcd-name"))
    ) {
      return;
    }
    if (node.tagName === "INPUT" && node.placeholder) {
      const phMap = {
        "Search instruments\u2026": "Buscar instrumentos\u2026",
        "Search riffs\u2026": "Buscar riffs\u2026",
      };
      if (phMap[node.placeholder]) node.placeholder = phMap[node.placeholder];
    }
    for (let ch = node.firstChild; ch; ch = ch.nextSibling) {
      translateTree(ch);
    }
  }

  /** Attach live PT-BR DOM translator on the Studio root element. */
  S.installPtDomTranslator = function (el) {
    if (!el || typeof MutationObserver === "undefined") return;
    let scheduled = false;
    const run = () => {
      scheduled = false;
      obs.disconnect();
      translateTree(el);
      obs.observe(el, { childList: true, subtree: true, characterData: true });
    };
    const obs = new MutationObserver(() => {
      if (!scheduled) {
        scheduled = true;
        requestAnimationFrame(run);
      }
    });
    run();
  };
})(typeof window !== "undefined" ? window : globalThis);
