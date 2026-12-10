"""
The README's screenshots of RockShiny Studio (docs/studio-*.jpg), taken in Chromium
(Playwright) from the Studio on its own, served by its Python server.

  python3 tools/studio_screenshots.py            (pip install playwright; playwright install chromium)
"""
import asyncio
import os
import sys
import tempfile
import threading

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

from playwright.async_api import async_playwright  # noqa: E402

from rockshiny_studio.server import make_server  # noqa: E402

DOCS = os.path.join(ROOT, "docs")

DEMO = """() => {
  const C = RSStudio.app.create, R = RSStudio.riffs(), P = RSStudio.Project;
  const pr = P.create("Sunday Groove"); pr.bpm = 100;
  C.setProject(pr);
  const add = (id, opts) => C.addRiff(R.find(r => r.id === id), Object.assign({newTrack: true}, opts || {}));
  add("funk-ghost"); add("funk-sixteenths"); add("clav-funk"); add("brass-hits"); add("neo-soul", {preset: "suitcase-ep"});
  const t = C.project.tracks;
  t[4].clips[0].start = 4; t[3].clips[0].start = 2; t[3].clips[0].length = 2;
  C.select(t[1].id, t[1].clips[0].id);
  C.changed();
}"""


async def main():
    srv = make_server(port=0, root=ROOT, cache_dir=tempfile.mkdtemp(prefix="rs-shots-"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
        pg = await b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        await pg.goto(url)
        await pg.wait_for_function("() => window.RSStudio && RSStudio.app && RSStudio.app.presets.length > 100", timeout=30000)
        await pg.wait_for_timeout(900)
        await pg.screenshot(path=os.path.join(DOCS, "studio-tour.jpg"), quality=82, type="jpeg")
        await pg.evaluate("() => RSStudio.app.tour.stop()")
        shot = lambda name: pg.screenshot(path=os.path.join(DOCS, name), quality=82, type="jpeg")  # noqa: E731
        # 1 Song: a song playing (its square shows the pause mark), a selection
        await pg.evaluate("() => RSStudio.app.showTab('song')")
        await pg.click(".rss-song-item[data-id=happy-epic] .rss-song-tile")
        await pg.wait_for_function("() => RSStudio.app.player.time > 1", timeout=20000)
        await pg.evaluate("() => RSStudio.app.setSelection([30.2, 31.0])")
        await pg.mouse.move(5, 5)
        await shot("studio-song.jpg")
        await pg.evaluate("() => RSStudio.app.player.pause()")
        # 2 Components: every lane playing
        await pg.evaluate("() => RSStudio.app.openSong('edyn')")
        await pg.evaluate("() => RSStudio.app.showTab('parts')")
        await pg.wait_for_function("() => RSStudio.app.player.ready", timeout=60000)
        await pg.evaluate("() => { RSStudio.app.listenAllLanes(); RSStudio.app.player.seek(42); RSStudio.app.selectLane('bass'); RSStudio.app.player.play(); }")
        await pg.wait_for_timeout(2500)
        await shot("studio-components.jpg")
        await pg.evaluate("() => RSStudio.app.player.pause()")
        # 3 Instruments: the grand piano, riffs for it
        await pg.evaluate("() => { RSStudio.app.showTab('inst'); RSStudio.app.select('grand-piano'); }")
        await pg.wait_for_timeout(1200)
        await shot("studio-instruments.jpg")
        await pg.evaluate("() => { RSStudio.app.family = 'From songs'; RSStudio.app.renderLibrary(); }")
        await pg.wait_for_timeout(300)
        await shot("studio-from-songs.jpg")
        # 4 Create: a little song made of riffs, playing
        await pg.evaluate("() => RSStudio.app.showTab('create')")
        await pg.evaluate(DEMO)
        await pg.wait_for_timeout(800)
        await pg.click(".rsc-transport .rss-play")
        await pg.wait_for_timeout(2200)
        await shot("studio-create.jpg")
        await pg.click(".rsc-transport .rss-play")
        await b.close()
    srv.shutdown()
    print("screenshots ->", DOCS)


if __name__ == "__main__":
    asyncio.run(main())
