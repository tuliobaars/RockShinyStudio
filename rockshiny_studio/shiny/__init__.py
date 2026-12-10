"""
rockshiny_studio.shiny -- RockShiny Studio as a Shiny for Python module: the Studio (songs
taken apart, the instruments, Create) in a page, and the server taking songs apart. A host app
(RockShiny) adds it as one of its pages; app.py runs it on its own (shiny run app.py).

  from rockshiny_studio.shiny import studio_sidebar_ui, studio_stage_ui, studio_server, studio_static_assets
  ui.nav_panel("Studio", ui.layout_sidebar(ui.sidebar(studio_sidebar_ui("studio")), studio_stage_ui("studio")))
  h = studio_server("studio")                   # await h["pause"]() when the host shows another page
  App(app_ui, server, static_assets=studio_static_assets())

  make_app()                                    # the Studio alone: the app of app.py

Everything the page needs is in inst/studio/ (studio-*.js, studio.css, studio-shiny.js and
studio-shiny.css for the Shiny frame) and studio/ (the library); nothing of the host's.
"""
import os
import shutil
import tempfile

from htmltools import HTML, HTMLDependency, TagList, tags
from shiny import App, module, reactive, render, req, ui
from shiny.module import resolve_id
from shiny.render.renderer import Renderer
from shiny.ui.fill import as_fill_item

from .. import VERSION
from ..paths import ASSETS, STUDIO, cache_dir

AUDIO_ACCEPT = [".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".webm"]
STUDIO_KEYS = [(["Space"], "play / pause"), (["\u2190", "\u2192"], "\u00b15 s"), (["A"], "\u2026 ;  play"), (["Z", "X"], "octave")]
LOGO = ('<svg viewBox="0 0 32 32" class="rss-app-logo" aria-hidden="true"><defs><linearGradient id="rssag" x1="0" y1="0" x2="1" y2="1">'
        '<stop offset="0" stop-color="#ffc46b"/><stop offset="1" stop-color="#f08a00"/></linearGradient></defs>'
        '<path fill="url(#rssag)" d="M16 2C9 2 4 5 4 10c0 8 7 17 12 20 5-3 12-12 12-20 0-5-5-8-12-8z"/>'
        '<path fill="#1a1206" d="M13 9h6v2h-2v9.3a3 3 0 1 1-2-2.8V11h-2z"/></svg>')
_JOBS = {}


def jobs():
    """The songs taken apart for this process (one at a time, cached by the file's md5) -- under /studio-cache/."""
    if "j" not in _JOBS:
        from ..jobs import Jobs
        _JOBS["j"] = Jobs(os.path.join(cache_dir(), "songs"), "studio-cache/")
    return _JOBS["j"]


def studio_static_assets():
    """The folders the page reads besides its scripts: the library (studio/) and the songs taken apart here."""
    return {"/studio": STUDIO, "/studio-cache": jobs().cache_dir}


def studio_dependency():
    return HTMLDependency("rockshiny-studio", VERSION, source={"subdir": ASSETS},
                          script=[{"src": f} for f in ("studio-core.js", "studio-sampler.js", "studio-song.js", "studio-dj-demos.js",
                                                       "studio-i18n-pt.js", "studio-midi.js", "studio-create.js", "studio-ui.js", "studio-shiny.js")],
                          stylesheet=[{"href": "studio.css"}, {"href": "studio-shiny.css"}], all_files=False)


def studio_theme():
    """The look of RockShiny (amber on near-black, Inter) for the page around the Studio."""
    return ui.Theme(preset="shiny").add_defaults(
        body_bg="#0b0d13", body_color="#e8eaf1", primary="#f5a524", secondary="#3a4256",
        font_family_sans_serif='Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
        font_size_base="0.9rem", border_radius="0.55rem", input_bg="#141824",
        input_border_color="rgba(255,255,255,0.10)", accordion_bg="transparent")


def brand():
    return tags.div(studio_dependency(), HTML(LOGO), tags.span("RockShiny", class_="rss-app-name"), tags.span("Studio", class_="rss-app-sub"),
                    class_="rss-app-brand")


def hint(*children):
    return tags.div(*children, class_="rss-app-hint")


def shortcuts(items=STUDIO_KEYS):
    return tags.div(*[tags.span(*[tags.kbd(k) for k in keys], " " + what) for keys, what in items], class_="rss-app-keys")


def studio_output(output_id, file_input=None):
    return TagList(
        tags.script(src="studio/presets/catalog.js"), tags.script(src="studio/songs/catalog.js"), tags.script(src="studio/riffs/catalog.js"),
        studio_dependency(),
        as_fill_item(tags.div(id=resolve_id(output_id), class_="rs-studio", tabindex="0", data_file_input=file_input,
                              style="width:100%;height:100%")))


class render_studio(Renderer[dict]):
    """Start the Studio in a studio_output(): dict(base=..., options=...)."""

    def auto_output_ui(self):
        return studio_output(self.output_id)

    async def transform(self, value):
        return value


@module.ui
def studio_sidebar_ui():
    return ui.accordion(
        ui.accordion_panel(
            "Take a song apart",
            ui.input_file("file", None, accept=AUDIO_ACCEPT, width="100%", button_label="Choose a song\u2026",
                          placeholder="MP3, M4A, WAV, FLAC, Ogg"),
            hint("It is split into stems that add up to it (Demucs, when its weights are in models/demucs/), one per "
                 "instrument \u2014 each a lane to hear on its own, a preset made of its own notes, its riffs. A minute or two a song."),
            ui.output_ui("job"),
            value="song", icon=HTML('<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M2 11h2v2H2zm3-3h2v8H5zm3-4h2v16H8zm3 5h2v6h-2zm3-3h2v12h-2zm3 4h2v4h-2zm3-1h2v6h-2z"/></svg>')),
        ui.accordion_panel(
            "How it works",
            tags.ol(tags.li(tags.b("Song"), ": pick a song and listen (its square plays it); select a note to make it a preset."),
                    tags.li(tags.b("Components"), ": one lane (a stem) per instrument: solo, mute, hear it played by its preset; "
                            "\u201cAll components\u201d plays every lane, the original muted \u2014 the song."),
                    tags.li(tags.b("Instruments"), ": the library, Smart Controls, a keyboard (or a MIDI keyboard), riffs."),
                    tags.li(tags.b("Create"), ": riffs into songs \u2014 tracks, piano roll, recording, WAV / MIDI export."),
                    class_="rss-app-hint", style="padding-left:1.1rem;margin:0 0 .6rem"),
            hint("The Tutorial button walks through it; every panel has a ?. The Studio also runs on its own: open index.html, "
                 "or python3 -m rockshiny_studio."),
            value="help", icon=HTML('<svg viewBox="0 0 24 24" width="14" height="14" fill="currentColor"><path d="M12 3a9 9 0 1 1 0 18 9 9 0 0 1 0-18zm-1 13v2h2v-2zm1-9a3.5 3.5 0 0 0-3.5 3.5h2A1.5 1.5 0 1 1 12 12c-.8 0-1 .5-1 1v1.5h2v-.8A3.5 3.5 0 0 0 12 7z"/></svg>')),
        id="panels", multiple=True, open=["song", "help"], class_="rss-app-accordion")


@module.ui
def studio_stage_ui():
    return ui.card(ui.card_body(studio_output("stage", file_input=resolve_id("file")), padding=0), full_screen=True, class_="rss-app-stage")


@module.server
def studio_server(input, output, session):
    pending = reactive.value(())                                  # this session's songs being taken apart: dict(id, name, shown)

    @render_studio
    def stage():
        return dict(base="", options=dict(tour=True))

    @reactive.effect
    @reactive.event(input.file)
    async def _():
        f = input.file()[0]
        fd, path = tempfile.mkstemp(suffix=os.path.splitext(f["name"])[1], prefix="rs-studio-")
        os.close(fd)
        shutil.copyfile(f["datapath"], path)
        sid = "shiny-" + os.path.basename(path)[10:18].replace("_", "x")
        jid = jobs().submit(path, f["name"], song_id=sid)
        with reactive.isolate():
            pending.set(pending() + (dict(id=jid, name=f["name"], shown=0),))

    @reactive.effect
    async def _():
        js = pending()
        req(js)
        out = dict(id=session.ns("stage"))
        left = []
        for j in js:
            st = jobs().status(j["id"])
            if st is None:
                continue
            if st["state"] == "done":
                await session.send_custom_message("rs-studio", dict(out, cmd="decomposed", result=st["result"]))
                ui.notification_show("%s: %d components." % (j["name"], st["result"]["song"].get("lanes", 0)), duration=4)
                continue
            if st["state"] == "error":
                await session.send_custom_message("rs-studio", dict(out, cmd="failed", error="%s: %s" % (j["name"], st.get("error"))))
                continue
            if len(st["log"]) != j["shown"]:
                j["shown"] = len(st["log"])
                await session.send_custom_message("rs-studio", dict(out, cmd="progress", text="%s: %s" % (j["name"], st["log"][-1]),
                                                                    progress=st.get("progress")))
            left.append(j)
        if len(left) != len(js):
            pending.set(tuple(left))
        if left:
            reactive.invalidate_later(0.7)

    @render.ui
    def job():
        js = pending()
        if not js:
            return None
        return hint("Taking %s apart\u2026" % ", ".join(j["name"] for j in js))

    async def pause(everything=True):
        """Stop what plays (the host shows another page)."""
        await session.send_custom_message("rs-studio", dict(id=session.ns("stage"), cmd="pause", everything=everything))

    return dict(pause=pause)


def make_app():
    """RockShiny Studio alone as a Shiny app: the Studio, its sidebar, the server taking songs apart."""
    page = ui.page_sidebar(
        ui.sidebar(studio_sidebar_ui("studio"), shortcuts(), width=320, class_="rss-app-sidebar"),
        studio_stage_ui("studio"),
        title=brand(), window_title="RockShiny Studio", theme=studio_theme(), fillable=True, padding=0, gap=0)

    def server(input, output, session):
        studio_server("studio")

    return App(page, server, static_assets=studio_static_assets())
