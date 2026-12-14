"""
RockShiny Studio as a Shiny app (app.py: rockshiny_studio.shiny) in a real browser (Chromium,
Playwright): the Studio in the page, the sidebar, a song chosen there taken apart by the server.

  pip install shiny playwright && playwright install chromium
  python3 tests/frontend/check_shiny.py

1. the page: the brand, the sidebar, the Studio filling the stage (its library, its songs), no errors
2. a song plays from its square, and pauses
3. a song chosen in the sidebar is taken apart by the server (the numpy engine here, for time)
   and shows up with its components; its riffs join Create
"""
import asyncio
import os
import socket
import subprocess
import sys
import tempfile
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from playwright.async_api import async_playwright  # noqa: E402

from rockshiny_studio.fixtures import make_song  # noqa: E402

failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


async def main():
    port = free_port()
    tmp = tempfile.mkdtemp(prefix="rs-shiny-check-")
    env = dict(os.environ, ROCKSHINY_STUDIO_CACHE=os.path.join(tmp, "cache"), ROCKSHINY_STUDIO_ENGINE="dsp", PYTHONPATH=ROOT)
    srv = subprocess.Popen([sys.executable, "-m", "shiny", "run", "--port", str(port), "app.py"], cwd=ROOT, env=env,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.2)
        async with async_playwright() as p:
            b = await p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])
            pg = await b.new_page(viewport={"width": 1440, "height": 900})
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            t0 = time.time()
            await pg.goto(f"http://127.0.0.1:{port}/")
            await pg.wait_for_function("() => window.RSStudio && RSStudio.app && RSStudio.app.presets.length > 100", timeout=30000)
            dt = time.time() - t0
            await pg.evaluate("() => RSStudio.app.tour.stop()")
            st = await pg.evaluate("""() => ({brand: (document.querySelector('.rss-app-brand') || {}).textContent,
                side: !!document.querySelector('.rss-app-sidebar #studio-file'), h: document.querySelector('.rs-studio').getBoundingClientRect().height,
                songs: RSStudio.app.songs.length, host: document.querySelector('.rss-host').textContent, tabs: document.querySelectorAll('.rss-tab').length})""")
            print("1. the page")
            check((st["brand"] or "").strip() == "RockShinyStudio" and st["side"] and st["h"] > 600 and st["songs"] >= 6 and st["host"] == "Analysis: on" and st["tabs"] == 4 and not errs,
                  f"the Studio in Shiny ({dt:.1f} s to start): {st}; errors {errs}")
            print("2. play, pause")
            await pg.click(".rss-song-item >> nth=0 >> .rss-song-tile")
            await pg.wait_for_function("() => RSStudio.app.player.playing && RSStudio.app.player.time > 0.5", timeout=20000)
            await pg.click(".rss-song-item >> nth=0 >> .rss-song-tile")
            await pg.wait_for_timeout(300)
            check(not await pg.evaluate("() => RSStudio.app.player.playing"), "a song plays from its square, and pauses")
            print("3. a song taken apart by the server")
            song, _ = make_song(os.path.join(tmp, "audio"))
            await pg.set_input_files("#studio-file", song)
            await pg.wait_for_function("() => RSStudio.app.tab === 'parts' && RSStudio.app.analysis && RSStudio.app.song.title === 'synthetic song'", timeout=300000)
            got = await pg.evaluate("() => [RSStudio.app.analysis.lanes.map(l => l.category), RSStudio.app.song.url, RSStudio.riffs().filter(r => (r.source || {}).song === 'synthetic song').length]")
            check("Bass" in got[0] and "Kick" in got[0] and "studio-cache/" in (got[1] or "") and not errs,
                  f"chosen in the sidebar, taken apart by the server: {got[0]}; {got[2]} riff(s); errors {errs}")
            await pg.wait_for_function("() => RSStudio.app.player.ready", timeout=60000)
            g = await pg.evaluate("""async () => { const P = RSStudio.app.player, o = P.buf.original;
                P.soloOnly(null); P.setLane('original', {mute: true}); for (const id of P.lanes.keys()) P.setLane(id, {mute: false});
                const m = await P.renderMix(1, 3); let e = 0, r = 0; const a = Math.floor(o.sampleRate);
                for (let c = 0; c < o.numberOfChannels; c++) { const x = o.getChannelData(c), y = m.getChannelData(c);
                  for (let i = 0; i < y.length; i++) { e += (y[i] - x[a + i]) ** 2; r += x[a + i] ** 2; } } return 10 * Math.log10(e / r); }""")
            check(g < -90, f"its lanes together, the original muted, are the song: {g:.0f} dB")
            await b.close()
    finally:
        srv.terminate()
        try:
            err = srv.communicate(timeout=10)[1]
        except subprocess.TimeoutExpired:
            err = ""
        tb = [blk.strip().splitlines()[-1] for blk in (err or "").split("Traceback")[1:] if "CancelledError" not in blk]
        if tb:
            print("server errors:\n  " + "\n  ".join(tb[:10]))
    print("\nALL CHECKS PASSED" if not failures else f"\n{len(failures)} FAILURE(S)")
    sys.exit(1 if failures else 0)


asyncio.run(main())
