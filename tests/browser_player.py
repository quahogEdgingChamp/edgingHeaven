"""The shared player (static/js/05-player.js) on a phone, in headless Chromium.

Real touch input (CDP Input.dispatchTouchEvent), because the swipe cards
capture the pointer and synthetic clicks would miss exactly what broke:
- every stage video has a player;
- a double tap on the right/left third of the Video deck jumps the clip
  and shows the jump, without pausing it on the way;
- a single tap in the middle pauses at once, one on a side pauses after the
  double-tap window;
- a resume after a dropped connection keeps the clip's speed;
- the video bar moves smoothly while a clip plays, follows the finger, and
  goes back to following the clip however the touch ends (let go where it
  began, cancelled, the next clip loading under the finger);
- full screen: faded controls stay while the bar is held, and the tap that
  brings them back does nothing else.

Runs against a temporary copy of the test library.

Run: python3 tests/browser_player.py [--media-dir DIR]
"""
import argparse
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from playwright.sync_api import sync_playwright  # noqa: E402
import synthetic_library  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--media-dir", type=Path, default=None, help="a test library; default: build one (tests/synthetic_library.py)")
args = parser.parse_args()
args.media_dir = synthetic_library.ensure(args.media_dir)

fails = []


def check(name, ok, detail=None):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok or detail is None else f"  -> {detail}"))
    if not ok:
        fails.append(name)


with tempfile.TemporaryDirectory() as tmp:
    media = Path(tmp) / "library"
    media.mkdir()
    for folder in sorted(p for p in args.media_dir.iterdir() if p.is_dir()):
        shutil.copytree(folder, media / folder.name)
    lib = MediaLibrary(media, Path(tmp) / "data" / "state.json")
    srv = AppServer(("127.0.0.1", 0), RequestHandler, lib)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, has_touch=True, is_mobile=True)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        cdp = ctx.new_cdp_session(pg)

        def tap(x, y):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

        pg.goto(url)
        pg.wait_for_function("state.libraryReady && state.library.videos.length > 0")

        # ---- every stage video has a player ----
        missing = pg.evaluate("""() => [...document.querySelectorAll('.mode-panel video')]
            .filter(v => v.closest(OVERLAY_HOSTS) && !v.closest('.gallery-grid, .ranked-grid') && !playerFor(v)).map(v => v.id || v.className)""")
        check("every stage video has a player", not missing, missing)

        # ---- the Video deck: taps and double taps ----
        pg.evaluate("setMode('toktinder')")
        pg.wait_for_function("controls.toktinderVideo.readyState >= 2 && !controls.toktinderVideo.paused", timeout=15000)
        box = pg.evaluate("(() => { const r = controls.toktinderVideo.getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()")
        y = box["y"] + box["h"] * 0.4
        right = box["x"] + box["w"] * 0.85
        left = box["x"] + box["w"] * 0.15
        middle = box["x"] + box["w"] * 0.5

        pg.evaluate("controls.toktinderVideo.currentTime = 0.5")
        pg.wait_for_timeout(200)
        tap(right, y)
        pg.wait_for_timeout(80)
        tap(right, y)
        # The test clips are 6 s and loop, so read the time straight away:
        # +10 s lands at the end and the loop wraps it soon after.
        jumped = pg.evaluate("controls.toktinderVideo.currentTime")
        pg.wait_for_timeout(500)
        state = pg.evaluate("({t: controls.toktinderVideo.currentTime, d: controls.toktinderVideo.duration, paused: controls.toktinderVideo.paused, badge: document.querySelector('.player-jump')?.textContent})")
        check("double tap on the right jumps ahead", jumped > 3, jumped)
        check("the jump is shown", state["badge"] == "+10 s", state)
        check("a double tap does not pause the clip", not state["paused"], state)

        pg.evaluate("controls.toktinderVideo.loop = false; controls.toktinderVideo.currentTime = 4")
        pg.wait_for_timeout(200)
        tap(left, y)
        pg.wait_for_timeout(80)
        tap(left, y)
        pg.wait_for_timeout(500)
        state = pg.evaluate("({t: controls.toktinderVideo.currentTime, paused: controls.toktinderVideo.paused})")
        check("double tap on the left jumps back", state["t"] < 2, state)
        check("still playing after jumping back", not state["paused"], state)
        pg.evaluate("controls.toktinderVideo.loop = true")

        tap(middle, y)
        pg.wait_for_timeout(120)
        check("a tap in the middle pauses at once", pg.evaluate("controls.toktinderVideo.paused"))
        tap(middle, y)
        pg.wait_for_timeout(120)
        check("and plays again", not pg.evaluate("controls.toktinderVideo.paused"))
        tap(right, y)
        pg.wait_for_timeout(120)
        early = pg.evaluate("controls.toktinderVideo.paused")
        pg.wait_for_timeout(400)
        late = pg.evaluate("controls.toktinderVideo.paused")
        check("a single tap on a side waits out the double-tap window", not early and late, (early, late))
        tap(middle, y)
        pg.wait_for_timeout(200)

        # ---- a swipe is not a tap ----
        before = pg.evaluate("controls.toktinderVideo.currentTime")
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": right, "y": y}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": right - 40, "y": y}]})
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        pg.wait_for_timeout(600)
        check("no jump badge after a short drag", pg.evaluate("document.querySelector('.player-jump').hidden"))

        # ---- the transport: play button and seek on release ----
        pg.click('#toktinderTransport [data-pt="play"]')
        pg.wait_for_timeout(150)
        check("the transport's play button pauses", pg.evaluate("controls.toktinderVideo.paused"))
        check("and says Play", pg.inner_text('#toktinderTransport [data-pt="play"]') == "Play")
        pg.click('#toktinderTransport [data-pt="play"]')
        pg.wait_for_timeout(150)
        check("and plays again", not pg.evaluate("controls.toktinderVideo.paused"))

        # ---- resume keeps the speed ----
        pg.evaluate("controls.toktinderVideo.playbackRate = 1.5; playerFor(controls.toktinderVideo).setRate(1.5); controls.toktinderVideo.currentTime = 2")
        pg.wait_for_timeout(150)
        pg.evaluate("playerFor(controls.toktinderVideo).resume({ force: true })")
        pg.wait_for_function("controls.toktinderVideo.getAttribute('src').endsWith('&resume=1') && controls.toktinderVideo.readyState >= 2", timeout=10000)
        pg.wait_for_timeout(300)
        state = pg.evaluate("({t: controls.toktinderVideo.currentTime, rate: controls.toktinderVideo.playbackRate, paused: controls.toktinderVideo.paused})")
        check("a resume continues near the same second", 1.8 <= state["t"] <= 3.5, state)
        check("at the same speed", state["rate"] == 1.5, state)
        check("and playing", not state["paused"], state)

        # ---- Swipe (Dangerous): the card captures the pointer too ----
        pg.evaluate("state.settings.dangerousKind = 'video'; setMode('dangerous'); startDangerous(true)")
        pg.wait_for_function("!el('dangerousVideo').hidden && el('dangerousVideo').readyState >= 2 && !el('dangerousVideo').paused", timeout=15000)
        dbox = pg.evaluate("(() => { const r = el('dangerousVideo').getBoundingClientRect(); return {x: r.left, y: r.top, w: r.width, h: r.height}; })()")
        dy = dbox["y"] + dbox["h"] * 0.35
        dright = dbox["x"] + dbox["w"] * 0.85
        dpath = pg.evaluate("el('dangerousVideo').dataset.path")
        pg.evaluate("el('dangerousVideo').currentTime = 0.5")
        pg.wait_for_timeout(200)
        tap(dright, dy)
        pg.wait_for_timeout(80)
        tap(dright, dy)
        djumped = pg.evaluate("el('dangerousVideo').currentTime")
        pg.wait_for_timeout(500)
        dstate = pg.evaluate("({paused: el('dangerousVideo').paused, path: el('dangerousVideo').dataset.path})")
        check("Swipe: double tap on the right jumps ahead", djumped > 3, djumped)
        check("Swipe: without pausing", not dstate["paused"], dstate)
        check("Swipe: and without swiping the card away", dstate["path"] == dpath, (dpath, dstate))
        tap(dbox["x"] + dbox["w"] * 0.5, dy)
        pg.wait_for_timeout(150)
        check("Swipe: a tap in the middle pauses", pg.evaluate("el('dangerousVideo').paused"))

        # ---- the video bar ----
        def bar(video, prefix):
            return pg.evaluate("""([video, prefix]) => { const v = el(video), s = el(prefix + 'Seek'), r = s.getBoundingClientRect();
                return { t: v.currentTime, bar: Number(s.value), max: Number(s.max), time: el(prefix + 'Time').textContent, paused: v.paused,
                         x: r.left, y: r.top + r.height / 2, w: r.width, off: s.disabled }; }""", [video, prefix])

        def touch(kind, x=None, y=None):
            cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [] if x is None else [{"x": x, "y": y}]})

        def drag(x1, x2, y, steps=15):
            for n in range(1, steps + 1):
                touch("touchMove", x1 + (x2 - x1) * n / steps, y)
                pg.wait_for_timeout(16)

        def follows(name, video, prefix):
            """Playing, and the bar is where the clip is and moves with it."""
            pg.evaluate("(v) => el(v).play()", video)
            pg.wait_for_timeout(400)
            one = bar(video, prefix)
            pg.wait_for_timeout(500)
            two = bar(video, prefix)
            check(name, abs(two["bar"] - two["t"]) < 0.35 and two["bar"] != one["bar"] and not two["paused"], (one, two))

        NEXT = {"toktinderVideo": "skipDeckItem('toktinder')", "dangerousVideo": "actDangerous('skip')"}
        for mode, video, prefix in (("toktinder", "toktinderVideo", "toktinder"), ("dangerous", "dangerousVideo", "dangerous")):
            pg.evaluate("(m) => { state.settings.dangerousKind = 'video'; setMode(m); if (m === 'dangerous') startDangerous(true); }", mode)
            ready = "!el('%s').hidden && el('%s').readyState >= 2 && !el('%s').paused" % (video, video, video)
            pg.wait_for_function(ready, timeout=15000)
            pg.evaluate("(v) => { el(v).currentTime = 1; }", video)
            pg.wait_for_timeout(300)
            follows(f"{mode}: the bar follows the clip", video, prefix)

            # Smooth: many small steps in a second, not the 4 of timeupdate.
            places = pg.evaluate("""(prefix) => new Promise(done => { const seen = new Set(), end = performance.now() + 1000;
                (function look() { seen.add(el(prefix + 'Seek').value); if (performance.now() < end) requestAnimationFrame(look); else done(seen.size); })(); })""", prefix)
            check(f"{mode}: and moves smoothly", places >= 12, places)

            # Nothing is drawn while the clip is paused.
            pg.evaluate("(v) => el(v).pause()", video)
            pg.wait_for_timeout(400)
            frames = pg.evaluate("""() => new Promise(done => { const real = window.requestAnimationFrame; let asked = 0;
                window.requestAnimationFrame = fn => { asked += 1; return real(fn); };
                setTimeout(() => { window.requestAnimationFrame = real; done(asked); }, 600); })""")
            check(f"{mode}: no drawing while paused", frames == 0, frames)

            # The thumb and the time follow the finger; the clip waits for the end.
            pg.evaluate("(v) => { el(v).currentTime = 1; }", video)
            pg.wait_for_timeout(300)
            at = bar(video, prefix)
            left, right = at["x"] + at["w"] * 0.25, at["x"] + at["w"] * 0.8
            touch("touchStart", left, at["y"])
            pg.wait_for_timeout(30)
            pressed = bar(video, prefix)
            drag(left, right, at["y"])
            held = bar(video, prefix)
            check(f"{mode}: the bar answers the touch at once", abs(pressed["bar"] - at["max"] * 0.25) < 0.4, pressed)
            check(f"{mode}: the bar and the time follow the finger", abs(held["bar"] - at["max"] * 0.8) < 0.4 and held["time"] == f"0:{int(held['bar']):02d}", held)
            check(f"{mode}: the clip does not move before that", abs(held["t"] - 1) < 0.2, held)
            touch("touchEnd")
            pg.wait_for_timeout(250)
            let = bar(video, prefix)
            check(f"{mode}: letting go lands where the finger was", abs(let["t"] - held["bar"]) < 0.4, (held, let))
            follows(f"{mode}: and the bar follows again", video, prefix)

            # Let go exactly where the touch began: no `change` comes. In
            # Firefox this froze the bar for this clip and every next one.
            pg.evaluate("(v) => { el(v).pause(); el(v).currentTime = 2; }", video)
            pg.wait_for_timeout(300)
            touch("touchStart", left, at["y"])
            touch("touchEnd")
            pg.wait_for_timeout(300)
            touch("touchStart", left, at["y"])
            drag(left, left + 40, at["y"], 6)
            drag(left + 40, left, at["y"], 6)
            touch("touchEnd")
            pg.wait_for_timeout(100)
            follows(f"{mode}: let go where it began, the bar goes on", video, prefix)

            # The browser takes the touch away (a back swipe, a call).
            pg.evaluate("(v) => { el(v).pause(); el(v).currentTime = 1; }", video)
            pg.wait_for_timeout(300)
            touch("touchStart", left, at["y"])
            drag(left, right, at["y"], 6)
            touch("touchCancel")
            pg.wait_for_timeout(150)
            gone = bar(video, prefix)
            check(f"{mode}: a cancelled touch does not move the clip", abs(gone["t"] - 1) < 0.2 and abs(gone["bar"] - 1) < 0.2, gone)
            follows(f"{mode}: a cancelled touch, the bar goes on", video, prefix)

            # The next clip loads under the finger.
            path = pg.evaluate("(v) => el(v).dataset.path", video)
            touch("touchStart", left, at["y"])
            drag(left, right, at["y"], 4)
            pg.evaluate(NEXT[video])
            pg.wait_for_function("([v, p]) => el(v).dataset.path !== p", arg=[video, path])
            pg.wait_for_function(ready, timeout=15000)
            drag(right, right - 5, at["y"], 3)
            touch("touchEnd")
            pg.wait_for_timeout(100)
            fresh = bar(video, prefix)
            check(f"{mode}: a new clip starts clean", fresh["t"] < 2 and abs(fresh["bar"] - fresh["t"]) < 0.35, fresh)
            follows(f"{mode}: and its bar follows it", video, prefix)

            # Firefox: no `change` at all. The same endings, as events.
            for name, events in {
                "cancelled": [["pointerdown"], ["input", 4], ["pointercancel"], ["input", 0]],
                "let go where it began": [["pointerdown"], ["input", 4], ["pointerup"], ["input", 1]],
            }.items():
                pg.evaluate("""([prefix, events]) => events.forEach(([type, value]) => { const s = el(prefix + 'Seek');
                    if (type === 'input') { s.value = value; s.dispatchEvent(new Event('input', { bubbles: true })); }
                    else s.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerId: 77, isPrimary: true, pointerType: 'touch' })); })""", [prefix, events])
                follows(f"{mode}: Firefox, {name}: the bar goes on", video, prefix)

        # ---- a reload after a dropped connection keeps the place on the bar ----
        pg.evaluate("setMode('toktinder')")
        pg.wait_for_function("controls.toktinderVideo.readyState >= 2 && !controls.toktinderVideo.paused", timeout=15000)
        pg.evaluate("controls.toktinderVideo.currentTime = 3")
        pg.wait_for_timeout(300)
        lowest = pg.evaluate("""() => new Promise(done => { let low = 99; const s = el('toktinderSeek'), end = performance.now() + 700;
            playerFor(controls.toktinderVideo).resume({ force: true });
            (function look() { low = Math.min(low, Number(s.value)); if (performance.now() < end) requestAnimationFrame(look); else done(low); })(); })""")
        check("a reload keeps the place on the bar", lowest > 2.5, lowest)

        # ---- the clips opened big have the same bar ----
        pg.evaluate("setMode('gallery'); state.settings.galleryKind = 'videos'; renderGallery(true)")
        pg.wait_for_function("state.gallery.items.length > 1")
        for name, opened, video, box in (
            ("gallery preview", "openLightbox(0)", "lightboxVideo", "lightboxTransport"),
            ("cleanup viewer", "closeLightbox(); setMode('dgrid'); openCleanupViewer({ ...state.library.videos[0], kind: 'video' }, { isMarked: () => false, onToggle() {} })", "cleanupViewerVideo", "cleanupViewerTransport"),
        ):
            pg.evaluate(opened)
            pg.wait_for_function("(v) => el(v).readyState >= 2 && !el(v).paused", arg=video, timeout=15000)
            pg.wait_for_timeout(300)
            look = """([video, box]) => { const v = el(video), s = el(box).querySelector('input'), r = s.getBoundingClientRect(), c = v.getBoundingClientRect();
                return { t: v.currentTime, bar: Number(s.value), max: Number(s.max), paused: v.paused, x: r.left, y: r.top + r.height / 2, w: r.width, h: r.height, below: r.top >= c.bottom - 1, native: v.controls }; }"""
            one = pg.evaluate(look, [video, box])
            pg.wait_for_timeout(400)
            two = pg.evaluate(look, [video, box])
            check(f"{name}: the app's own bar, under the clip", two["below"] and not two["native"] and two["h"] >= 44, two)
            check(f"{name}: it follows the clip", two["bar"] > one["bar"] and abs(two["bar"] - two["t"]) < 0.35, (one, two))
            touch("touchStart", two["x"] + two["w"] * 0.2, two["y"])
            drag(two["x"] + two["w"] * 0.2, two["x"] + two["w"] * 0.6, two["y"], 8)
            held = pg.evaluate(look, [video, box])
            touch("touchEnd")
            pg.wait_for_timeout(200)
            let = pg.evaluate(look, [video, box])
            check(f"{name}: the clip moves when the finger lets go", abs(held["t"] - held["bar"]) > 0.6 and abs(let["t"] - held["bar"]) < 0.5, (held, let))
            check(f"{name}: the arrow keys are free again", pg.evaluate("document.activeElement.type") != "range")
            tap(195, 300)
            pg.wait_for_timeout(200)
            check(f"{name}: a tap on the clip pauses it", pg.evaluate("(v) => el(v).paused", video))
        pg.evaluate("closeCleanupViewer(); setMode('toktinder')")
        pg.wait_for_function("controls.toktinderVideo.readyState >= 2 && !controls.toktinderVideo.paused", timeout=15000)

        # ---- full screen: controls that fade ----
        pg.evaluate("setFocusMode(true)")
        pg.wait_for_timeout(300)
        at = bar("toktinderVideo", "toktinder")
        touch("touchStart", at["x"] + at["w"] * 0.3, at["y"])
        for n in range(20):
            touch("touchMove", at["x"] + at["w"] * (0.3 + n / 100), at["y"])
            pg.wait_for_timeout(180)
        check("full screen: the controls stay while the bar is held", not pg.evaluate("document.body.classList.contains('idle')"))
        touch("touchEnd")
        pg.wait_for_function("document.body.classList.contains('idle')", timeout=8000)
        pg.wait_for_timeout(500)
        for spot, name in ((0.5, "bar"), (None, "picture")):
            pg.evaluate("controls.toktinderVideo.play(); document.body.classList.add('idle')")
            pg.wait_for_timeout(500)
            t0 = pg.evaluate("controls.toktinderVideo.currentTime")
            tap(at["x"] + at["w"] * spot, at["y"]) if spot else tap(206, 300)
            pg.wait_for_timeout(450)
            woke = pg.evaluate("({ idle: document.body.classList.contains('idle'), paused: controls.toktinderVideo.paused, t: controls.toktinderVideo.currentTime })")
            check(f"full screen: a tap on the faded {name} only shows the controls", not woke["idle"] and not woke["paused"], (t0, woke))
        tap(206, 300)
        pg.wait_for_timeout(150)
        check("full screen: the next tap pauses", pg.evaluate("controls.toktinderVideo.paused"))
        here = pg.evaluate("({ mode: state.currentMode, focus: state.focusMode, path: controls.toktinderVideo.dataset.path })")
        pg.evaluate("document.body.classList.add('idle')")
        pg.wait_for_timeout(500)
        button = pg.evaluate("(() => { const r = controls.toktinderSkipButton.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()")
        tap(*button)
        pg.wait_for_timeout(500)
        check("full screen: a tap on a button nobody can see does not press it", pg.evaluate("controls.toktinderVideo.dataset.path") == here["path"])
        tap(*button)
        pg.wait_for_timeout(600)
        check("full screen: the next one does", pg.evaluate("controls.toktinderVideo.dataset.path") != here["path"])

        check("no page errors", not errors, errors)
        browser.close()
    srv.shutdown()

print(f"{'all passed' if not fails else f'{len(fails)} failed: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
