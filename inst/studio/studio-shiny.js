/* ---------------------------------------------------------------------------
 * studio-shiny.js -- RockShiny Studio in a Shiny page (rockshiny_studio/shiny: on its own, or a page of RockShiny).
 *
 *   output value {base, songs, options}      the Studio starts in the output's element (once)
 *   custom message "rs-studio" {id, cmd, ...}:
 *     pause {everything}                      stop the song and the keyboard (another page is shown;
 *                                             everything: the Create page's song too)
 *     progress {text, progress}               a song being taken apart
 *     decomposed {result}                     it is done: the song, its analysis, its presets
 *     failed {error}
 *   songs go to the server through the module's file input (<id>-file: the sidebar's,
 *   or "Take it apart" in the page, which hands the file to it)
 * ------------------------------------------------------------------------- */
(function (root) {
  "use strict";
  const S = (root.RSStudio = root.RSStudio || {});
  const apps = (S.shinyApps = S.shinyApps || new Map());

  function makeHost(el) {
    const st = { pending: null };
    const host = {
      kind: "shiny", label: "the Shiny server", canDecompose: true,
      help: "The server takes songs apart: open one here, or choose it in the sidebar.",
      status: async () => ({ ok: true }),
      decompose(file, progress) {
        const input = document.getElementById(el.dataset.fileInput || "");
        if (!input) return Promise.reject(new Error("no upload input"));
        return new Promise((resolve, reject) => {
          st.pending = { resolve, reject, progress };
          const dt = new DataTransfer();
          dt.items.add(file);
          input.files = dt.files;
          input.dispatchEvent(new Event("change", { bubbles: true }));
        });
      },
    };
    host._st = st;
    return host;
  }

  function message(m) {
    const el = document.getElementById(m.id);
    const a = el && apps.get(el.id);
    if (!a) return;
    const st = a.host._st;
    if (m.cmd === "pause") {
      a.app.player.pause();
      if (a.app.instrument) a.app.instrument.allOff();
      if (m.everything && a.app.create) { a.app.create.stopPreview(); if (a.app.create.seq.playing) a.app.create.seq.stop(); }
      return;
    }
    if (m.cmd === "progress") {
      if (st.pending && st.pending.progress) st.pending.progress(m.text, m.progress);
      else a.app.toast(m.text, "info", 2500);
      return;
    }
    if (m.cmd === "decomposed") {
      if (st.pending) { const p = st.pending; st.pending = null; p.resolve(m.result); return; }
      a.app.addDecomposed(m.result);                    // dropped on the sidebar: a new song
      return;
    }
    if (m.cmd === "failed") {
      if (st.pending) { const p = st.pending; st.pending = null; p.reject(new Error(m.error)); return; }
      a.app.toast(m.error, "error", 8000);
    }
  }

  function register() {
    const Shiny = root.Shiny;
    const binding = new Shiny.OutputBinding();
    Object.assign(binding, {
      find: (scope) => $(scope).find(".rs-studio"),
      renderValue(el, data) {
        if (!data) return;
        let a = apps.get(el.id);
        if (!a) {
          const host = makeHost(el);
          S.base = data.base || "";
          const app = S.start(el, Object.assign({ base: data.base || "", host, brand: false }, data.options || {}));
          a = { app, host };
          apps.set(el.id, a);
        }
      },
    });
    Shiny.outputBindings.register(binding, "rockshiny.studio");
    Shiny.addCustomMessageHandler("rs-studio", message);
  }
  if (root.Shiny && root.Shiny.OutputBinding) register();
  else document.addEventListener("DOMContentLoaded", () => { if (root.Shiny) register(); });
})(window);
