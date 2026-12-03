"""The shared player (static/js/05-player.js) on a phone, in headless Chromium.

Real touch input (CDP Input.dispatchTouchEvent), because the swipe cards
capture the pointer and synthetic clicks would miss exactly what broke:
- every stage video has a player;
- a double tap on the right/left third of the Video deck jumps the clip
  and shows the jump, without pausing it on the way;
- a single tap in the middle pauses at once, one on a side pauses after the
  double-tap window;
- a resume after a dropped connection keeps the clip's speed.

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

        check("no page errors", not errors, errors)
        browser.close()
    srv.shutdown()

print(f"{'all passed' if not fails else f'{len(fails)} failed: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
