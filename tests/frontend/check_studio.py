"""
RockShiny Studio in a real browser (Chromium, Playwright): the page on its own (index.html,
opened from disk and served by python3 server.py).

  python3 tests/frontend/check_studio.py            (needs: pip install playwright; playwright install chromium)

1. the page opens from disk without errors; four tabs; the tutorial on the first visit
   (and not after "Skip"); every panel's ? explains it
2. the library: families and versions; every preset loads and plays in tune in the browser's
   sampler (rendered offline), and plays like the reference sampler (rockshiny_studio.sampler):
   same pitch, same envelope; a piano's velocity layers (soft notes darker)
3. the keyboard and the drum pads play; Smart Controls change the sound (Tone darkens it)
4. songs: the library's songs are listed, taken apart; a song's square plays and pauses it;
   one plays, the waveform follows
5. components -- the gold test: the stems decoded, every lane together (the original muted) is
   the original, sample for sample; "other" is only the rest (the lanes are in step); solo /
   mute; a lane played by its preset (the sampler), or by another instrument
6. your libraries: new, save a preset, export a pack (a download), import it back
7. MIDI: a (virtual) MIDI keyboard plays the instrument shown, with velocity; the sustain pedal
   holds notes; pitch bend; a knob (CC 74) turns Tone
8. riffs: the Instruments page lists riffs for the sound shown and plays one with it
9. Create: riffs into a song (tracks, clips), played on the audio clock; a note drawn in the
   piano roll; recording from the MIDI keyboard, on the grid; save as a riff; undo; export a
   WAV (rendered: the drum hits on the beat), a MIDI file, the project (and open it again)
10. with the server: a selection of a song becomes a preset; a song opened from a file is
   taken apart (python3 server.py) and its components (and riffs) show up
"""
import asyncio
import json
import os
import socket
import sys
import tempfile
import threading

import numpy as np
from playwright.async_api import async_playwright

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)
from rockshiny_studio import sampler as SM  # noqa: E402
from rockshiny_studio.fixtures import make_song  # noqa: E402
from rockshiny_studio.server import make_server  # noqa: E402

failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


def catalog():
    with open(os.path.join(ROOT, "studio", "presets", "catalog.js"), encoding="utf-8") as f:
        txt = f.read()
    return json.loads(txt[txt.index("{"):txt.rindex("}") + 1])


RENDER_ALL = """async (ids) => {
  const out = {};
  for (const id of ids) {
    const p = RSStudio.app.presets.find(x => x.id === id);
    const sp = p.sampler;
    let m = 60;
    if (sp.kit) m = sp.kit["38"] ? 38 : +Object.keys(sp.kit)[0];
    else { const r = sp.zones.map(z => z.root); m = r[Math.floor(r.length / 2)]; }
    const q = Object.assign({}, p, {controls: RSStudio.defaultControls(Object.assign({}, p.controls, {reverb: 0, chorus: 0}))});
    try {
      const buf = await RSStudio.renderOffline(q, [[m, 0.05, 0.8, 1]], 1.6);
      const x = buf.getChannelData(0);
      let pk = 0, bad = 0; for (const v of x) { if (!isFinite(v)) bad++; pk = Math.max(pk, Math.abs(v)); }
      const sr = buf.sampleRate, seg = x.slice(Math.floor(0.25 * sr), Math.floor(0.65 * sr));
      out[id] = {m, peak: pk, bad, f: sp.kit ? null : RSStudio.pitchOf(seg, sr, 25, 4000)};
    } catch (e) { out[id] = {error: String(e)}; }
  }
  return out;
}"""


async def main():
    cat = catalog()
    presets = cat["presets"]
    print(f"{len(presets)} presets in the catalogue")
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--autoplay-policy=no-user-gesture-required"])

        async def page(url, fresh=True, w=1440, h=900):
            ctx = await b.new_context(viewport={"width": w, "height": h}, accept_downloads=True)
            pg = await ctx.new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            await pg.goto(url)
            await pg.wait_for_function("() => window.RSStudio && RSStudio.app && RSStudio.app.presets.length > 0", timeout=20000)
            return pg, errs

        file_url = "file://" + os.path.join(ROOT, "index.html")
        print("1. the page, from disk")
        pg, errs = await page(file_url)
        await pg.wait_for_timeout(1200)
        st = await pg.evaluate("""() => ({tabs: [...document.querySelectorAll('.rss-tab')].map(t => t.dataset.tab), tour: !!document.querySelector('.rss-tour'),
            songs: RSStudio.app.songs.length, host: document.querySelector('.rss-host').textContent})""")
        check(st["tabs"] == ["song", "parts", "inst", "create"] and st["tour"] and not errs,
              f"tabs {st['tabs']}, the tutorial on the first visit: {st['tour']}, {st['songs']} songs, {st['host']}; errors {errs}")
        steps = 0
        while await pg.query_selector(".rss-tour"):
            steps += 1
            await pg.click(".rss-tour [data-t=next]")
            await pg.wait_for_timeout(250)
            if steps > 20:
                break
        tabs_seen = await pg.evaluate("() => RSStudio.app.tab")
        check(steps == 12 and tabs_seen == "create", f"the tour: {steps} steps through the four tabs (ends on {tabs_seen})")
        await pg.click(".rss-tour-btn")
        await pg.wait_for_timeout(300)
        tut = await pg.evaluate("() => [RSStudio.app.tab, document.querySelectorAll('.rss-tut-card').length, !!document.querySelector('.rss-tut-hero')]")
        check(tut[0] == "tutorial" and tut[1] >= 6 and tut[2], f"in-app Tutorial page opens: tab={tut[0]}, {tut[1]} cards, hero={tut[2]}")
        await pg.click(".rss-tab[data-tab=song]")
        await pg.reload()
        await pg.wait_for_timeout(1500)
        check(not await pg.query_selector(".rss-tour"), "after the tour: not shown again")
        helps = await pg.evaluate("() => [...document.querySelectorAll('.rss-help')].map(b => b.dataset.help)")
        ok = 0
        for key in ("songs", "song", "selection"):
            await pg.click(".rss-tab[data-tab=song]")
            await pg.click(f".rss-help[data-help={key}]")
            t = await pg.evaluate("() => (document.querySelector('.rss-pop') || {}).textContent || ''")
            ok += bool(t and len(t) > 40)
            await pg.mouse.click(5, 890)
        check(ok == 3 and len(set(helps)) >= 12, f"help: {len(set(helps))} panels have a ?; {ok} of 3 opened their explanation")

        print("2. the library: every preset plays, in tune")
        await pg.click(".rss-tab[data-tab=inst]")
        fams = await pg.evaluate("() => [...document.querySelectorAll('.rss-fam')].map(f => [f.dataset.family, +f.querySelector('i').textContent])")
        check(len(fams) >= 14 and dict(fams).get("Keyboards", 0) >= 20 and dict(fams).get("Drums", 0) >= 13 and dict(fams).get("World", 0) >= 10
              and dict(fams).get("Percussion", 0) == 3 and len(presets) >= 190,
              f"{len(presets)} presets; families: {', '.join(f'{a} {n}' for a, n in fams)}")
        res = await pg.evaluate(RENDER_ALL, [q["id"] for q in presets])
        bad, off = [], []
        for q in presets:
            r = res.get(q["id"], {})
            if r.get("error") or r.get("bad") or not (0.02 < r.get("peak", 0) < 4):
                bad.append((q["id"], r))
            elif r.get("f") and not q["sampler"].get("kit") and q["family"] != "From songs" and q.get("category") != "FX":
                c = 1200 * np.log2(r["f"] / (440 * 2 ** ((r["m"] - 69) / 12)))
                oct_ = round(c / 1200)
                if abs(c - 1200 * oct_) > 35 and q["id"] not in ("jazz-organ", "rock-organ"):
                    off.append((q["id"], round(c)))
        check(not bad, f"{len(presets)} presets render (non-silent, finite)" + (f"; failing {bad[:5]}" if bad else ""))
        check(not off, "the standard instruments play their note (within 35 cents, any octave)" + (f"; off: {off}" if off else ""))

        # the browser's sampler against the reference sampler (numpy): pitch and envelope
        pid = "clarinet"
        pj = SM.load_preset(os.path.join(ROOT, "studio", "presets", "woodwinds", pid + ".json"))
        pj["controls"] = SM.default_controls(**dict(pj["controls"], reverb=0.0, chorus=0.0, release=0.3))
        samples = SM.decode_samples(SM.preset_sample_data(pj, os.path.join(ROOT, "studio", "presets")))
        y_py, sr = SM.render_sampler(pj, midi=67, gate=1.0, samples=samples, sr=44100, tail=0.6)
        y_js = np.array(await pg.evaluate("""async () => {
            const p = RSStudio.app.presets.find(x => x.id === 'clarinet');
            const q = Object.assign({}, p, {controls: RSStudio.defaultControls(Object.assign({}, p.controls, {reverb: 0, chorus: 0, release: 0.3}))});
            const buf = await RSStudio.renderOffline(q, [[67, 0, 1.0, 1]], 1.6);
            return Array.from(buf.getChannelData(0));
        }"""))
        n = min(len(y_py), len(y_js))
        def env(y):
            w = int(0.05 * sr)
            return np.array([20 * np.log10(np.sqrt(np.mean(y[i:i + w] ** 2)) + 1e-9) for i in range(0, n - w, w)])
        e_py, e_js = env(y_py[:n]), env(y_js[:n])
        loud = e_py > e_py.max() - 40
        d_env = float(np.max(np.abs(e_py[loud] - e_js[loud])))
        from rockshiny_studio.timbre import extract_timbre
        mp = extract_timbre(y_py[: int(0.9 * sr)].astype(np.float32), sr=sr, name="py")["pitch"]["midi"]
        mj = extract_timbre(y_js[: int(0.9 * sr)].astype(np.float32), sr=sr, name="js")["pitch"]["midi"]
        check(d_env < 2.0 and abs(mp - mj) < 0.05 and abs(mp - 67) < 0.1,
              f"browser = reference sampler ({pid}, G4, 1 s held): envelopes within {d_env:.2f} dB, pitch {mj:.3f} vs {mp:.3f}")

        layers = await pg.evaluate("""async () => {
            const p = RSStudio.app.presets.find(x => x.id === 'grand-piano');
            const q = Object.assign({}, p, {controls: RSStudio.defaultControls(Object.assign({}, p.controls, {reverb: 0, velocity: 0}))});
            const hf = async (v) => { const buf = await RSStudio.renderOffline(q, [[60, 0, 0.6, v]], 0.6); const x = buf.getChannelData(0);
              let d = 0, e = 0; for (let i = 1; i < x.length; i++) { d += Math.abs(x[i] - x[i-1]); e += Math.abs(x[i]); } return d / e; };
            return [await hf(0.4), await hf(1.0), p.sampler.zones.filter(z => z.vlo != null).length, p.sampler.zones.length];
        }""")
        check(layers[0] < 0.9 * layers[1] and layers[2] == layers[3], f"piano velocity layers ({layers[3]} zones): soft darker than hard ({layers[0]:.4f} vs {layers[1]:.4f})")

        print("3. keyboard, pads, Smart Controls")
        await pg.evaluate("() => RSStudio.app.select('grand-piano')")
        await pg.wait_for_function("() => RSStudio.app.instrument && RSStudio.app.instrument.preset.id === 'grand-piano'", timeout=15000)
        await pg.focus(".rss-kb")
        await pg.keyboard.down("KeyA")
        await pg.wait_for_timeout(150)
        k1 = await pg.evaluate("() => [RSStudio.app.instrument.active, !!document.querySelector('.rss-key.is-down')]")
        await pg.keyboard.up("KeyA")
        await pg.wait_for_timeout(1200)
        k2 = await pg.evaluate("() => RSStudio.app.instrument.active")
        key = await pg.query_selector(".rss-key:not(.is-black) >> nth=5")
        await key.dispatch_event("pointerdown")
        k3 = await pg.evaluate("() => RSStudio.app.instrument.active")
        await key.dispatch_event("pointerup")
        check(k1 == [1, True] and k2 == 0 and k3 == 1, f"computer key A: a voice and a lit key {k1}, released {k2}; a click on a key: {k3} voice")
        await pg.evaluate("() => RSStudio.app.select('electronic-kit')")
        await pg.wait_for_function("() => RSStudio.app.instrument && RSStudio.app.instrument.preset.id === 'electronic-kit'", timeout=15000)
        pads = await pg.evaluate("() => [...document.querySelectorAll('.rss-pad b')].map(b => b.textContent)")
        await (await pg.query_selector(".rss-pad")).dispatch_event("pointerdown")
        act = await pg.evaluate("() => RSStudio.app.instrument.active")
        check("Kick" in pads and "Snare" in pads and len(pads) >= 8 and act == 1, f"a kit shows pads ({', '.join(pads)}); a pad plays ({act})")
        bright = await pg.evaluate("""async () => {
            const p = RSStudio.app.presets.find(x => x.id === 'saw-lead');
            const c = (over) => RSStudio.defaultControls(Object.assign({}, p.controls, {reverb: 0, chorus: 0}, over));
            const cen = async (over) => { const buf = await RSStudio.renderOffline(Object.assign({}, p, {controls: c(over)}), [[60, 0, 0.8, 1]], 1.0);
              const x = buf.getChannelData(0); let d = 0, e = 0; for (let i = 1; i < x.length; i++) { d += Math.abs(x[i] - x[i-1]); e += Math.abs(x[i]); } return d / e; };
            return [await cen({}), await cen({cutoff: 600})];
        }""")
        check(bright[1] < 0.5 * bright[0], f"Tone at 600 Hz darkens the saw lead (high-frequency share {bright[0]:.3f} -> {bright[1]:.3f})")
        knob = await pg.query_selector(".rss-knob[data-key=reverb]")
        await knob.focus()
        await pg.keyboard.press("ArrowUp")
        changed = await pg.evaluate("() => [RSStudio.app.current.controls.reverb, RSStudio.app.instrument.c.reverb, RSStudio.app.edited]")
        check(changed[0] == changed[1] and changed[2], f"a knob turned with the keys: reverb {changed[0]:.2f} in the preset and in the sound")

        print("4. songs")
        await pg.click(".rss-tab[data-tab=song]")
        songs = await pg.evaluate("() => [...document.querySelectorAll('.rss-song-item')].map(e => [e.querySelector('b').textContent, (e.querySelector('.rss-badge') || {}).textContent])")
        check(len(songs) >= 6 and all(s[1] == "taken apart" for s in songs), f"songs: {songs}")
        await pg.click(".rss-song-item[data-id=happy-epic] .rss-song-tile")
        try:
            await pg.wait_for_function("() => RSStudio.app.player.playing && RSStudio.app.player.time > 0.3", timeout=15000)
        except Exception:                                            # noqa: BLE001 -- reported below
            pass
        tile = await pg.evaluate("""() => [RSStudio.app.song.id, RSStudio.app.player.playing,
            document.querySelector('.rss-song-item[data-id=happy-epic]').classList.contains('is-playing'),
            document.querySelector('.rss-song-item[data-id=happy-epic] .rss-tile-play svg').innerHTML.includes('h4.5v16')]""")
        await pg.click(".rss-song-item[data-id=happy-epic] .rss-song-tile")
        await pg.wait_for_timeout(300)
        tile2 = await pg.evaluate("() => [RSStudio.app.player.playing, !!document.querySelector('.rss-song-item.is-playing')]")
        check(tile[0] == "happy-epic" and tile[1] and tile[2] and tile[3] and tile2 == [False, False],
              f"a song's square: plays it with a pause mark {tile}, and pauses it {tile2}")
        await pg.click(".rss-song-item >> nth=3")
        await pg.wait_for_function("() => RSStudio.app.analysis", timeout=20000)
        await pg.click(".rss-page-song .rss-play")
        try:
            await pg.wait_for_function("() => RSStudio.app.player.time > 1.0", timeout=15000)
        except Exception:                                            # noqa: BLE001 -- reported below
            pass
        t = await pg.evaluate("() => [RSStudio.app.player.playing, RSStudio.app.player.time, RSStudio.app.peaks.length]")
        check(t[0] and t[1] > 1.0 and t[2] > 1000, f"the song plays from disk ({t[1]:.1f} s), its waveform has {t[2]} columns")
        box = await pg.eval_on_selector(".rss-wave", "e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
        await pg.mouse.move(box[0] + box[2] * 0.3, box[1] + box[3] / 2)
        await pg.mouse.down()
        await pg.mouse.move(box[0] + box[2] * 0.32, box[1] + box[3] / 2, steps=5)
        await pg.mouse.up()
        sel = await pg.evaluate("() => [RSStudio.app.selection, !document.querySelector('.rss-song-actions .rss-btn:nth-child(3)').disabled]")
        check(sel[0] and sel[0][1] > sel[0][0] and sel[1], f"a drag selects {sel[0] and [round(x, 2) for x in sel[0]]}; \u201cMake a preset\u201d enabled: {sel[1]}")

        print("5. components: the gold test")
        await pg.click(".rss-tab[data-tab=parts]")
        await pg.wait_for_function("() => RSStudio.app.player.ready", timeout=60000)
        lanes = await pg.evaluate("() => [...document.querySelectorAll('.rss-lane[data-lane]')].map(e => e.dataset.lane)")
        check(lanes[0] == "original" and len(lanes) >= 6 and lanes[-1] == "other", f"lanes: {lanes}; the stems decoded")
        await pg.click(".rss-parts-head .rss-ab >> nth=1")                    # "All components": the original muted
        gold = await pg.evaluate("""async () => {
            const P = RSStudio.app.player, an = RSStudio.app.analysis, o = P.buf.original, sr = o.sampleRate;
            const g = P.gains(), t0 = Math.min(40, an.duration / 3), dur = 8;
            const mix = await P.renderMix(t0, dur);
            const a = Math.floor(t0 * sr);
            const rms = (get) => { let e = 0, n = 0; for (let c = 0; c < o.numberOfChannels; c++) { const x = get(c); for (let i = 0; i < x.length; i++) { e += x[i] * x[i]; n++; } } return e / n; };
            let e = 0, r = 0;
            for (let c = 0; c < o.numberOfChannels; c++) { const x = o.getChannelData(c), y = mix.getChannelData(c);
              for (let i = 0; i < y.length; i++) { const d = y[i] - x[a + i]; e += d * d; r += x[a + i] * x[a + i]; } }
            const lanes = {}; for (const id of Object.keys(g.lanes)) lanes[id] = 0;
            const other = await P.renderMix(0, an.duration, {original: 1, minus: -1, lanes});
            const full = rms((c) => o.getChannelData(c));
            const py = an.lanes.find(l => l.residual).level;
            return {orig: g.original, minus: g.minus, on: Object.values(g.lanes).every(v => v === 1), errDb: 10 * Math.log10(e / r),
                    otherDb: 10 * Math.log10(rms((c) => other.getChannelData(c)) / full), pyOtherDb: py, mode: P.mode};
        }""")
        check(gold["orig"] == 1 and gold["minus"] == -1 and gold["on"] and gold["errDb"] < -90 and gold["mode"] == "mix",
              f"every lane, the original muted = the original: error {gold['errDb']:.0f} dB (Web Audio, to the sample)")
        check(abs(gold["otherDb"] - gold["pyOtherDb"]) < 1.5,
              f"“other” is only the rest ({gold['otherDb']:.1f} dB, {gold['pyOtherDb']:.1f} dB in Python): the lanes' MP3s are in step with the song")
        if not await pg.evaluate("() => RSStudio.app.player.playing"):
            await pg.click(".rss-page-parts .rss-play")
        await pg.wait_for_timeout(1500)
        run = await pg.evaluate("() => [RSStudio.app.player.playing, RSStudio.app.player.time, RSStudio.app.engine.level()]")
        check(run[0] and run[1] > 0.5 and run[2] > 0.01, f"all the lanes play ({run[1]:.1f} s, level {run[2]:.2f})")
        lane = lanes[1]
        await pg.click(f".rss-lane[data-lane='{lane}'] [data-act=solo]")
        await pg.wait_for_timeout(400)
        g = await pg.evaluate("() => RSStudio.app.player.gains()")
        check(g["original"] == 0 and g["minus"] == 0 and g["lanes"][lane] == 1 and sum(g["lanes"].values()) == 1,
              f"solo {lane}: only it is heard {g}")
        await pg.click(".rss-lane[data-lane=other] [data-act=solo]")
        await pg.wait_for_timeout(300)
        g = await pg.evaluate("() => RSStudio.app.player.gains()")
        check(g["original"] == 1 and g["minus"] == -1 and sum(g["lanes"].values()) == 0, f"solo other: the song less every lane {g}")
        await pg.click(f".rss-lane[data-lane='{lane}'] [data-act=solo]")
        await pg.click(f".rss-lane[data-lane='{lane}'] [data-act=preset]")
        await pg.wait_for_timeout(2500)
        byp = await pg.evaluate(f"""() => {{ const P = RSStudio.app.player, l = P.lanes.get('{lane}');
            return [l.byPreset, P.gains().lanes['{lane}']]; }}""")
        sched = await pg.evaluate("() => [...RSStudio.app.scheduler.next.values()].reduce((a, b) => a + b, 0)")
        check(byp[0] and byp[1] == 0 and sched > 0, f"♪: {lane} played by its preset instead of the recording ({sched} notes scheduled)")
        await pg.evaluate(f"() => RSStudio.app.selectLane('{lane}')")
        other = await pg.evaluate("() => [...document.querySelectorAll('.rss-swap option')].map(o => o.value).find(v => v === 'finger-bass' || v === 'grand-piano')")
        await pg.select_option(".rss-swap select", other)
        await pg.wait_for_timeout(2500)
        sw = await pg.evaluate(f"""async () => {{ const ins = RSStudio.app.laneIns.get('{other}'); let lvl = 0;
            for (let i = 0; i < 40; i++) {{ lvl = Math.max(lvl, RSStudio.app.engine.level()); await new Promise(r => setTimeout(r, 50)); }}
            return [RSStudio.app.lanePresetId({{id: '{lane}'}}), ins && !ins.then ? ins.active : -1, lvl]; }}""")
        check(sw[0] == other and sw[1] >= 0 and sw[2] > 0.005, f"{lane} played by another instrument ({other}): sounding, level {sw[2]:.2f}")
        await pg.click(".rss-parts-head .rss-ab >> nth=0")
        orig = await pg.evaluate("() => [RSStudio.app.player.gains(), [...RSStudio.app.player.lanes.values()].every(l => !l.byPreset && l.mute)]")
        check(orig[0]["original"] == 1 and orig[0]["minus"] == 0 and orig[1], f"“Original”: the mix again {orig}")
        # DJ Mode: pads (1-9 / 0), macros, DJ Filter, synced tempo, beat loops, hot cues (Q W E R)
        await pg.click(".rss-dj-btn")
        await pg.wait_for_timeout(200)
        dj1 = await pg.evaluate("() => [RSStudio.app.djMode, document.querySelectorAll('.rss-dj-pad').length, document.querySelectorAll('.rss-dj-pad.is-on').length]")
        check(dj1[0] and dj1[1] >= 6 and dj1[2] == dj1[1], f"DJ Mode deck opens: {dj1[1]} live stem pads all active")
        await pg.keyboard.press("Digit1")
        await pg.wait_for_timeout(120)
        muted1 = await pg.evaluate("() => document.querySelectorAll('.rss-dj-pad.is-on').length")
        await pg.keyboard.press("Digit0")
        await pg.wait_for_timeout(120)
        restored = await pg.evaluate("() => document.querySelectorAll('.rss-dj-pad.is-on').length")
        check(muted1 == dj1[1] - 1 and restored == dj1[1], f"DJ hotkeys: key 1 muted lane 1 ({muted1}/{dj1[1]} on), key 0 restored all ({restored})")
        await pg.click(".rss-dj-macro[data-macro=drums]")
        await pg.wait_for_timeout(120)
        dr_only = await pg.evaluate("() => [...RSStudio.app.player.lanes.values()].filter(l => RSStudio.app.player._audible(l)).map(l => l.lane.id)")
        await pg.click(".rss-dj-macro[data-macro=nodrums]")
        await pg.wait_for_timeout(120)
        no_dr = await pg.evaluate("() => [...RSStudio.app.player.lanes.values()].filter(l => RSStudio.app.player._audible(l)).map(l => l.lane.id)")
        check(set(dr_only) <= {"kick", "snare", "hat", "percussion"} and len(dr_only) >= 2 and not (set(no_dr) & {"kick", "snare", "hat", "percussion"}),
              f"DJ macros: Drums Only {dr_only}, No Drums {no_dr}")
        await pg.click(".rss-dj-macro[data-macro=all]")
        dj_fx = await pg.evaluate("""async () => {
            const P = RSStudio.app.player;
            P.setRate(1.25);
            const ratesOk = !P.nodes || P.nodes.all.every(n => Math.abs(n.src.playbackRate.value - 1.25) < 1e-4);
            P.setBeatLoop(2);
            const lp = P.loop ? +(P.loop[1] - P.loop[0]).toFixed(2) : 0;
            P.seek(12.5); P.triggerCue(0); P.seek(25.0); P.triggerCue(0);
            const cueT = +P.time.toFixed(1);
            const hf = async (fv) => {
                const b = await P.renderMix(10, 1.5, null, {filterVal: fv});
                const x = b.getChannelData(0); let d = 0, e = 0;
                for (let i = 1; i < x.length; i++) { d += Math.abs(x[i] - x[i-1]); e += Math.abs(x[i]); }
                return d / (e + 1e-9);
            };
            const flat = await hf(0), lpf = await hf(-0.8), hpf = await hf(0.8);
            P.setBeatLoop(0); P.setRate(1); P.setFilter(0); P.clearCue(0);
            return {ratesOk, lp, cueT, flat, lpf, hpf};
        }""")
        check(dj_fx["ratesOk"] and dj_fx["lp"] > 1.5 and abs(dj_fx["cueT"] - 12.5) < 0.3 and dj_fx["lpf"] < 0.5 * dj_fx["flat"] and dj_fx["hpf"] > 1.3 * dj_fx["flat"],
              f"DJ FX/Sync: tempo 1.25x locked={dj_fx['ratesOk']}, 2B loop={dj_fx['lp']}s, Cue Q jump={dj_fx['cueT']}s, filter HF share LPF={dj_fx['lpf']:.3f} < Flat={dj_fx['flat']:.3f} < HPF={dj_fx['hpf']:.3f}")
        await pg.click(".rss-dj-btn")
        await pg.evaluate("() => RSStudio.app.player.pause()")

        print("6. your libraries: new, save, export, import")
        pg.on("dialog", lambda d: asyncio.ensure_future(d.accept("Test library" if d.type == "prompt" else None)))
        await pg.click(".rss-tab[data-tab=inst]")
        await pg.click(".rss-lib-actions .rss-btn >> nth=0")
        await pg.wait_for_timeout(500)
        await pg.evaluate("() => RSStudio.app.select('flute')")
        await pg.wait_for_timeout(300)
        await pg.click(".rss-preset-acts .rss-btn >> nth=0")
        await pg.wait_for_timeout(800)
        libs = await pg.evaluate("() => RSStudio.app.libs.map(l => [l.name, l.presets.map(p => p.name), !!(l.presets[0] && l.presets[0].sampler.data)])")
        check(libs and libs[0][0] == "Test library" and libs[0][1] == ["Flute"] and libs[0][2], f"libraries: {libs}")
        async with pg.expect_download() as dl:
            await pg.click(".rss-lib-actions .rss-btn >> nth=2")
        d = await dl.value
        path = os.path.join(tempfile.mkdtemp(), d.suggested_filename)
        await d.save_as(path)
        with open(path, encoding="utf-8") as f:
            pack = json.load(f)
        check(pack["format"] == "rockshiny-presetpack/1" and pack["name"] == "Test library" and len(pack["presets"]) == 1,
              f"export: {d.suggested_filename}, {len(pack['presets'])} preset, {os.path.getsize(path) // 1024} KB")
        await pg.set_input_files("input[type=file]", path)
        await pg.wait_for_timeout(1200)
        libs = await pg.evaluate("() => RSStudio.app.libs.map(l => l.name)")
        cur = await pg.evaluate("() => [RSStudio.app.current.name, RSStudio.app.family]")
        check(libs.count("Test library") == 2 and cur == ["Flute", "My library"], f"import: libraries {libs}; showing {cur}")
        persisted = await pg.evaluate("async () => (await RSStudio.store.list()).length")
        check(persisted == 2, f"kept in the browser (IndexedDB): {persisted} libraries")

        print("7. MIDI (a virtual keyboard, through the same parser as a device's)")
        await pg.evaluate("() => RSStudio.app.select('grand-piano')")
        await pg.wait_for_function("() => RSStudio.app.instrument && RSStudio.app.instrument.preset.id === 'grand-piano'", timeout=15000)
        mid = await pg.evaluate("""async () => {
            const A = RSStudio.app, M = RSStudio.midi.virtual, ins = () => A.instrument, wait = (ms) => new Promise(r => setTimeout(r, ms));
            const ev = M.noteOn(64, 40);
            await wait(50);
            const v = ins().voices.get(64), on = [ev.type, ev.note, +ev.velocity.toFixed(3), v ? v.length : 0, v ? +v[0].vel.toFixed(3) : 0,
                                                  !!document.querySelector('.rss-key[data-midi="64"].is-down')];
            M.cc(64, 127); M.noteOff(64); await wait(50);
            const held = ins().voices.get(64).some(x => !x.released);
            M.cc(64, 0); await wait(50);
            const released = ins().voices.get(64) ? ins().voices.get(64).every(x => x.released) : true;
            M.noteOn(60, 100); M.bend(8191); await wait(30);
            const bent = ins().bend; M.bend(0); M.noteOff(60);
            M.cc(74, 20); await wait(30);
            return {on, held, released, bent, cutoff: A.current.controls.cutoff, knob: A.knobs.cutoff.value, log: RSStudio.midi.log.length};
        }""")
        check(mid["on"][:3] == ["noteon", 64, 0.315] and mid["on"][3] == 1 and abs(mid["on"][4] - 0.315) < 0.01 and mid["on"][5],
              f"note on (E4, velocity 40): a voice at velocity {mid['on'][4]}, the key lit")
        check(mid["held"] and mid["released"], "the sustain pedal (CC 64) holds the note let go of, and releases it")
        check(abs(mid["bent"] - 200) < 1 and 80 < mid["cutoff"] < 2000 and abs(mid["knob"] - mid["cutoff"]) < 1e-6,
              f"pitch bend: +{mid['bent']:.0f} cents; CC 74 turns Tone to {mid['cutoff']:.0f} Hz (and its knob)")
        sup = await pg.evaluate("() => [RSStudio.midi.supported, RSStudio.midi.inputs().map(i => i.id)]")
        check(sup[1][0] == "virtual", f"Web MIDI in this browser: {sup[0]}; inputs {sup[1]}")

        print("8. riffs for the sound shown")
        await pg.evaluate("() => RSStudio.app.select('finger-bass')")
        await pg.wait_for_timeout(500)
        rl = await pg.evaluate("() => [...document.querySelectorAll('.rss-inst-riff-list .rsc-riff')].map(e => e.dataset.id)")
        await pg.click(".rss-inst-riff-list .rsc-riff >> nth=0 >> [data-act=preview]")
        await pg.wait_for_timeout(1500)
        pv = await pg.evaluate("() => [RSStudio.app.create.previewing, [...RSStudio.app.create.preview.instruments.values()][0].preset.id, RSStudio.app.engine.level()]")
        check(len(rl) >= 10 and pv[0] == rl[0] and pv[1] == "finger-bass" and pv[2] > 0.005,
              f"{len(rl)} bass riffs for the Finger Bass; ▶ loops {pv[0]} on it (level {pv[2]:.2f})")
        await pg.click(".rss-inst-riff-list .rsc-riff >> nth=0 >> [data-act=preview]")

        print("9. Create")
        await pg.evaluate("() => { localStorage.removeItem('rs-studio-project'); RSStudio.app.create.setProject(RSStudio.Project.create('Check song')); RSStudio.app.showTab('create'); }")
        await pg.wait_for_timeout(300)
        cats = await pg.evaluate("() => [...document.querySelectorAll('.rsc-cat')].map(c => [c.dataset.cat, +c.querySelector('i').textContent])")
        riffs = dict(cats)
        check(sum(v for k, v in cats if k not in ("From songs", "My riffs")) >= 80 and riffs.get("Drums", 0) >= 20 and riffs.get("From songs", 0) >= 4,
              f"riffs: {', '.join(f'{a} {n}' for a, n in cats)}")
        await pg.click(".rsc-cat[data-cat=Drums]")
        await pg.click(".rsc-browser .rsc-riff[data-id=rock-beat] [data-act=add]")
        await pg.click(".rsc-cat[data-cat=Bass]")
        await pg.click(".rsc-browser .rsc-riff[data-id=rock-eighths] [data-act=add]")
        await pg.wait_for_timeout(1500)
        pr = await pg.evaluate("() => RSStudio.app.create.project.tracks.map(t => [t.preset, t.clips.map(c => [c.start, c.length, c.pattern.bars, c.pattern.notes.length])])")
        check(pr == [["acoustic-kit", [[0, 4, 1, 13]]], ["pick-bass", [[0, 4, 2, 16]]]], f"two riffs, two tracks: {pr}")
        await pg.click(".rsc-transport .rss-play")
        await pg.wait_for_function("() => RSStudio.app.create.seq.playing", timeout=15000)
        run = await pg.evaluate("""async () => { const C = RSStudio.app.create, ctx = RSStudio.app.engine.ctx;
            const b0 = C.seq.position(), t0 = ctx.currentTime; let lvl = 0;
            for (let i = 0; i < 25; i++) { await new Promise(r => setTimeout(r, 40)); lvl = Math.max(lvl, RSStudio.app.engine.level()); }
            return [C.seq.playing, (C.seq.position() - b0) / (ctx.currentTime - t0), lvl, document.querySelector('.rsc-pos').textContent, C.project.bpm]; }""")
        bps = run[4] / 60
        check(run[0] and abs(run[1] - bps) < 0.15 and run[2] > 0.01 and run[4] == 110,
              f"it plays on the audio clock (the first riff's tempo, {run[4]} bpm): {run[1]:.2f} beats a second ({run[3]}), level {run[2]:.2f}")
        await pg.click(".rsc-transport .rss-play")
        # a note drawn in the piano roll (the bass clip is selected)
        box = await pg.eval_on_selector(".rsc-roll", "e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }")
        n0 = await pg.evaluate("() => RSStudio.app.create.clip().pattern.notes.length")
        await pg.mouse.click(box[0] + 64 + (box[2] - 64) * (1.5 / 8) + 3, box[1] + 30)
        await pg.wait_for_timeout(200)
        n1 = await pg.evaluate("() => { const c = RSStudio.app.create.clip(); const n = c.pattern.notes[c.pattern.notes.length - 1]; return [c.pattern.notes.length, n]; }")
        check(n1[0] == n0 + 1 and abs(n1[1][0] - 1.5) < 1e-6 and n1[1][1] == 0.25, f"a click in the roll adds a note on the grid: {n1[1]}")
        await pg.keyboard.press("Control+z")
        n2 = await pg.evaluate("() => RSStudio.app.create.clip().pattern.notes.length")
        check(n2 == n0, f"undo takes it back ({n2} notes)")
        # recording from the (virtual) MIDI keyboard, quantized, into the selected track
        rec = await pg.evaluate("""async () => {
            const C = RSStudio.app.create, M = RSStudio.midi.virtual, wait = (ms) => new Promise(r => setTimeout(r, ms));
            C.project.loop = [0, 4]; C.toggleRecord(true);
            await wait(300);
            for (let i = 0; i < 3; i++) { M.noteOn(45 + i, 100); await wait(180); M.noteOff(45 + i); await wait(80); }
            C.toggleRecord(false); C.seq.stop();
            const notes = C.clip().pattern.notes.filter(n => n[2] >= 45 && n[2] <= 47);
            return notes.map(n => [n[0], n[1], n[2]]);
        }""")
        check(len(rec) == 3 and all(abs(b * 4 - round(b * 4)) < 1e-6 for b, _, _ in rec), f"recorded from MIDI, on the 1/16 grid: {rec}")
        # save as riff, export
        await pg.evaluate("() => { window.prompt = () => 'Check riff'; window.confirm = () => true; }")
        await pg.click(".rsc-edit-tools .rss-btn:has-text('Save as riff')")
        mine = await pg.evaluate("() => RSStudio.riffStore.list().map(r => [r.name, r.category, r.preset, r.notes.length])")
        check(mine and mine[-1][0] == "Check riff" and mine[-1][1] == "Bass", f"saved as a riff: {mine[-1] if mine else None}")
        wav = await pg.evaluate("""async () => {
            const A = RSStudio.app, pr = A.create.project;
            const buf = await RSStudio.renderProject(pr, id => A._presetById(id), {bars: 1, tail: 0.5});
            const bytes = RSStudio.wavBytes(buf);
            // the kick's hits (the drum track alone) fall on beats 1 and 3 (and the and of 3)
            const solo = JSON.parse(JSON.stringify(pr)); solo.tracks = [solo.tracks[0]];
            const b2 = await RSStudio.renderProject(solo, id => A._presetById(id), {bars: 1, tail: 0.3});
            const x = b2.getChannelData(0), sr = b2.sampleRate, w = Math.floor(0.005 * sr), on = [], r = [];
            for (let i = 0; i + w < x.length; i += w) { let e = 0; for (let k = 0; k < w; k++) e += x[i + k] * x[i + k]; r.push(Math.sqrt(e / w)); }
            let last = -1;                                     // an onset: the level jumping to 3x what it was just before
            for (let j = 2; j < r.length; j++) { const before = Math.min(...r.slice(Math.max(0, j - 8), j - 1));
              if (r[j] > 0.05 && r[j] > 3 * before + 0.01 && (last < 0 || j - last > 12)) { on.push(+(j * w / sr).toFixed(3)); last = j; } }
            return {n: bytes.length, head: String.fromCharCode(...bytes.slice(0, 4)), dur: buf.duration, onsets: on, bpm: pr.bpm};
        }""")
        beat = 60 / wav["bpm"]
        kicks = [t for t in wav["onsets"]]
        near = all(any(-0.006 < t - k * beat / 4 < 0.025 for k in range(16)) for t in kicks)
        check(wav["head"] == "RIFF" and abs(wav["dur"] - (4 * beat + 0.5)) < 0.01 and kicks and near,
              f"WAV: {wav['n'] // 1024} KB, {wav['dur']:.2f} s; drum hits at {kicks[:6]} s (on the 16th grid at {wav['bpm']} bpm)")
        async with pg.expect_download() as dl:
            await pg.evaluate("() => RSStudio.app.create.exportMidi()")
        d = await dl.value
        mpath = os.path.join(tempfile.mkdtemp(), d.suggested_filename)
        await d.save_as(mpath)
        with open(mpath, "rb") as f:
            mb = f.read()
        ntrk = int.from_bytes(mb[10:12], "big")
        check(mb[:4] == b"MThd" and ntrk == 3 and mb.count(b"MTrk") == 3 and b"\x99" in mb, f"MIDI file: {d.suggested_filename}, {ntrk} tracks (tempo + 2), drums on channel 10")
        async with pg.expect_download() as dl:
            await pg.evaluate("() => RSStudio.app.create.exportProject()")
        d = await dl.value
        ppath = os.path.join(tempfile.mkdtemp(), d.suggested_filename)
        await d.save_as(ppath)
        await pg.evaluate("() => RSStudio.app.create.setProject(RSStudio.Project.create('Empty'))")
        async with pg.expect_file_chooser() as fc:
            await pg.evaluate("() => RSStudio.app.create.openProject()")
        await (await fc.value).set_files(ppath)
        await pg.wait_for_timeout(600)
        back = await pg.evaluate("() => [RSStudio.app.create.project.name, RSStudio.app.create.project.tracks.length, RSStudio.app.create.project.tracks[1].clips[0].pattern.notes.length]")
        check(back[0] == "Check song" and back[1] == 2 and back[2] >= 19, f"the project exported and opened again: {back}")
        await pg.evaluate("() => RSStudio.app.create.setProject(RSStudio.Project.create('Empty'))")
        async with pg.expect_file_chooser() as fc:
            await pg.evaluate("() => RSStudio.app.create.openMidi()")
        await (await fc.value).set_files(mpath)
        await pg.wait_for_timeout(500)
        imp = await pg.evaluate("() => [RSStudio.app.create.project.tracks.length, RSStudio.app.create.project.bpm, RSStudio.app.create.project.tracks.some(t => t._kit)]")
        check(imp[0] == 2 and imp[1] == 110 and imp[2], f"MIDI file imported back into Create: {imp[0]} tracks at {imp[1]} BPM (drums={imp[2]})")
        check(not errs, f"no errors on the page: {errs}")
        await pg.close()

        print("10. with the server: presets of a selection, a song taken apart")
        srv = make_server(port=0, root=ROOT, cache_dir=tempfile.mkdtemp(prefix="rs-check-cache-"))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{srv.server_address[1]}/"
        pg, errs = await page(url)
        await pg.wait_for_function("() => document.querySelector('.rss-host').classList.contains('is-on')", timeout=10000)
        await pg.evaluate("() => { RSStudio.app.tour.stop(); RSStudio.app.showTab('song'); }")
        await pg.evaluate("() => RSStudio.app.openSong('city-bgm')")
        await pg.wait_for_function("() => RSStudio.app.analysis", timeout=20000)
        await pg.evaluate("() => RSStudio.app.setSelection([9.70, 10.6])")
        await pg.evaluate("() => RSStudio.app.presetFromSelection()")
        await pg.wait_for_function("() => RSStudio.app.tab === 'inst' && RSStudio.app.current && RSStudio.app.current.family === 'My library'", timeout=20000)
        made = await pg.evaluate("() => [RSStudio.app.current.name, RSStudio.app.current.sampler.zones[0].root, RSStudio.app.current.sampler.data[0].slice(0, 22)]")
        check(made[0].startswith("City BGM") and made[2] == "data:audio/wav;base64,", f"a selection became a preset: {made[0]} (root {made[1]})")
        song, _ = make_song(tempfile.mkdtemp())
        await pg.evaluate("() => RSStudio.app.showTab('song')")
        await pg.set_input_files("input[type=file]", song)
        await pg.wait_for_timeout(800)
        await pg.click(".rss-song-actions .rss-btn >> nth=0")
        await pg.wait_for_function("() => RSStudio.app.tab === 'parts' && RSStudio.app.analysis", timeout=300000)
        got = await pg.evaluate("() => [RSStudio.app.song.title, RSStudio.app.analysis.lanes.map(l => l.category), RSStudio.app.presets.filter(p => (p.source || {}).song === 'synthetic song').length]")
        check("Bass" in got[1] and "Kick" in got[1] and got[2] >= 2 and not errs, f"{got[0]} taken apart by the server: {got[1]}, {got[2]} presets; errors {errs}")
        await pg.wait_for_function("() => RSStudio.app.player.ready", timeout=60000)
        g2 = await pg.evaluate("""async () => { const P = RSStudio.app.player, o = P.buf.original, sr = o.sampleRate;
            const lanes = {}; for (const id of P.lanes.keys()) if (!P.lanes.get(id).residual) lanes[id] = 1;
            const mix = await P.renderMix(2, 4, {original: 0, minus: 0, lanes: Object.assign({}, lanes)});
            const all = await P.renderMix(2, 4, {original: 1, minus: 0, lanes: Object.fromEntries(Object.keys(lanes).map(k => [k, 0]))});
            let e = 0, r = 0; const a = mix.getChannelData(0), b = all.getChannelData(0);
            for (let i = 0; i < a.length; i++) { e += (b[i] - a[i]) ** 2; r += b[i] * b[i]; }
            return [10 * Math.log10(e / r), RSStudio.riffs().filter(x => (x.source || {}).song === 'synthetic song').length]; }""")
        check(g2[0] < 0, f"its lanes (without the rest) are most of the song: {g2[0]:.1f} dB left; {g2[1]} riff(s) of it in Create")
        host_txt = await pg.evaluate("() => document.querySelector('.rss-host').textContent")
        check("Demucs" in host_txt or "Analysis: on" in host_txt, f"host status badge: {host_txt}")
        async with pg.expect_download() as dl:
            await pg.evaluate("() => RSStudio.app.exportAnalysisMidi()")
        dm = await dl.value
        dmpath = os.path.join(tempfile.mkdtemp(), dm.suggested_filename)
        await dm.save_as(dmpath)
        with open(dmpath, "rb") as f:
            dmb = f.read()
        check(dmb[:4] == b"MThd" and dmb.count(b"MTrk") >= 3, f"Components Export MIDI: {dm.suggested_filename} ({dmb.count(b'MTrk')} tracks)")
        await pg.evaluate("() => RSStudio.app.sendAnalysisToCreate()")
        await pg.wait_for_timeout(400)
        stc = await pg.evaluate("() => [RSStudio.app.tab, RSStudio.app.create.project.tracks.length]")
        check(stc[0] == "create" and stc[1] >= 2, f"Components Send to Create: tab={stc[0]}, {stc[1]} tracks")
        srv.shutdown()
        await b.close()
    print("\nALL CHECKS PASSED" if not failures else f"\n{len(failures)} FAILURE(S)")
    sys.exit(1 if failures else 0)


asyncio.run(main())
