"""Browser checks for the viewfinder look (?look=finder), test library only.

The start screen's strip, groups, Start and Adjust; every mode fits at every
size; text stays readable whatever colour the picture gives the app; hidden
pages hold no media; and without ?look=finder nothing of it is there.

Run: python3 tests/browser_finder.py [--part 1/2]
FINDER_ENGINE=firefox runs it in Firefox. AXE_SCRIPT adds WCAG checks.
"""
import argparse
import os
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright  # noqa: E402
import synthetic_library  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--part", default="0/2", help="1/2: behaviour and colour, 2/2: every mode at every size; default both")
PART = int(parser.parse_args().part.split("/")[0])
FIREFOX = os.environ.get("FINDER_ENGINE") == "firefox"
SIZES = [(412, 860), (360, 640), (320, 568), (860, 412), (820, 1180), (1180, 820), (1440, 900)]
failures = []


def check(name, ok, detail=""):
    print(("ok    " if ok else "FAIL  ") + name + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(name)


LAYOUT = r"""() => {
  const vis = n => { const r = n.getBoundingClientRect(), s = getComputedStyle(n); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' ? r : null; };
  const all = [...document.querySelectorAll('.f-start, .f-key, .f-group, #themeButton, #finderWho, .f-say, .stage-toolbar.active button, #modeMenuButton, .mode-panel.active .deck-button, .play-start, .session-start')]
    .map(n => [n, vis(n)]).filter(([, r]) => r);
  const name = n => n.id || n.className || n.textContent;
  const out = all.filter(([n, r]) => !n.closest('.feed-item, .mix-scroller, .ranked-scroller') && (r.left < -1 || r.top < -1 || r.right > innerWidth + 1 || r.bottom > innerHeight + 1)).map(([n]) => name(n));
  const fixed = all.filter(([n]) => n.closest('#finder, .topbar'));
  const over = [];
  fixed.forEach(([a, x], i) => fixed.slice(i + 1).forEach(([b, y]) => { if (x.left < y.right - 1 && y.left < x.right - 1 && x.top < y.bottom - 1 && y.top < x.bottom - 1) over.push(name(a) + ' / ' + name(b)); }));
  const small = all.filter(([n, r]) => n.matches('.f-start, .f-key, .f-group') && (r.height < 44 || r.width < 32)).map(([n]) => name(n));
  return { out, over, small, wide: document.documentElement.scrollWidth > innerWidth + 1,
    left: document.querySelectorAll('.mode-panel:not(.active) :is(img, video)[src]').length };
}"""

# Every text colour on every ground it is used on, for hues all round the wheel.
CONTRAST = r"""() => {
  const root = document.documentElement, body = document.body, probe = document.body.appendChild(document.createElement('i'));
  const g = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d', { willReadFrequently: true });
  const lum = v => { probe.style.color = `var(${v})`; g.clearRect(0, 0, 1, 1); g.fillStyle = getComputedStyle(probe).color; g.fillRect(0, 0, 1, 1);
    const [r, gr, b] = [...g.getImageData(0, 0, 1, 1).data].slice(0, 3).map(c => (c /= 255) <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * gr + 0.0722 * b; };
  const pairs = ['--text', '--muted', '--faint'].flatMap(t => ['--bg', '--surface', '--surface-2'].map(s => [t, s])).concat([['--text', '--surface-3'], ['--text', '--accent-soft'], ['--accent-ink', '--accent'], ['--danger', '--bg'], ['--danger', '--surface'], ['--danger-ink', '--danger'], ['--love', '--bg']]);
  let worst = [99, ''];
  for (const theme of ['dark', 'velvet', 'light']) { body.dataset.theme = theme;
    for (let h = 0; h < 360; h += 15) for (const c of [0.25, 1]) { root.style.setProperty('--h', h); root.style.setProperty('--c', c);
      for (const [t, s] of pairs) { const [a, b] = [lum(t), lum(s)].sort((x, y) => y - x), ratio = (a + 0.05) / (b + 0.05); if (ratio < worst[0]) worst = [ratio, `${t} on ${s}, ${theme}, hue ${h}`]; } } }
  probe.remove(); body.dataset.theme = 'dark';
  return worst;
}"""

with tempfile.TemporaryDirectory(prefix="heaven-finder-") as tmp:
    library = MediaLibrary(synthetic_library.ensure(None), Path(tmp) / "state.json")
    server = AppServer(("127.0.0.1", 0), RequestHandler, library)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}/"
    with sync_playwright() as pw:
        if FIREFOX:
            browser = pw.firefox.launch(firefox_user_prefs={"media.autoplay.default": 0})
        else:
            browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        errors = []

        def open_page(size, query="?look=finder", motion="reduce"):
            touch = {} if FIREFOX else {"is_mobile": size[0] < 500}
            context = browser.new_context(viewport={"width": size[0], "height": size[1]}, has_touch=size[0] < 900, reduced_motion=motion, **touch)
            for route in ("**/api/trash*", "**/api/restore*", "**/api/empty-trash"):
                context.route(route, lambda r: r.abort() if r.request.method == "POST" else r.continue_())
            page = context.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url + query)
            page.wait_for_function("state.libraryReady && state.library.images.length > 0")
            return page

        if PART in (0, 1):
            plain = open_page((412, 860), "")
            check("without ?look=finder there is no viewfinder", plain.evaluate("!document.documentElement.classList.contains('finder') && !document.getElementById('finder')"))
            check("the normal overview is untouched", plain.locator("#homeModes .m-shelf").count() > 3)
            plain.context.close()

            page = open_page((412, 860), motion="no-preference")
            page.evaluate("Promise.all(state.library.images.map((x, i) => i % 2 ? 0 : fetch('/api/rating', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({path: x.path, rating: 'like'})})))")
            page.reload()
            page.wait_for_function("state.libraryReady && finder.view")
            groups = page.evaluate("MODE_GROUPS.map(g => [g.label, g.modes])")
            seen = []
            for label, modes in groups:
                page.click(f'#finderGroups [data-group="{label}"]')
                names = page.eval_on_selector_all("#finderStrip .f-name", "els => els.map(e => e.dataset.mode)")
                check(f"{label}: the strip holds its modes", names == modes, str(names))
                seen += names
            check("every mode is on a strip", sorted(seen) == sorted(page.evaluate("MODE_CARDS.map(c => c.mode)")))

            # A finger moves the strip: the name that stops in the middle is chosen.
            page.click('#finderGroups [data-group="Sort & rate"]')
            page.evaluate("chooseFinder('swipe')")
            page.wait_for_timeout(700)
            page.evaluate("""() => { finder.jumping = 0; const s = document.getElementById('finderStrip'), n = s.querySelector('[data-mode="mix"]');
              s.scrollTo({ left: n.offsetLeft + n.offsetWidth / 2 - s.clientWidth / 2 + 9, behavior: 'smooth' }); }""")
            page.wait_for_function("finder.mode === 'mix'")
            page.wait_for_function("finder.view.dataset.shape === 'three'")
            check("sliding the strip picks the mode and the picture takes its shape", True)
            page.click('.f-name[data-mode="feed"]')
            page.wait_for_timeout(900)
            off = page.evaluate("() => { const r = document.querySelector('.f-name[aria-checked=true]').getBoundingClientRect(); return [finder.mode, Math.abs(r.left + r.width / 2 - innerWidth / 2)]; }")
            check("a tapped name moves to the middle and stays chosen", off[0] == "feed" and off[1] < 6, str(off))
            page.focus('.f-name[data-mode="feed"]')
            page.keyboard.press("ArrowRight")
            check("arrow keys move along the strip", page.evaluate("finder.mode + document.activeElement.dataset.mode") == "mixmix")

            before = page.evaluate("chooseFinder('swipe'), new Promise(r => setTimeout(() => r(finder.view.querySelector('.f-full')?.src), 500))")
            page.click("#finderNext", position={"x": 200, "y": 200})
            page.wait_for_timeout(500)
            check("a tap on the picture shows another one", page.evaluate("finder.view.querySelector('.f-full')?.src") != before and page.evaluate("state.currentMode") == "home")

            page.evaluate("chooseFinder('gallery')")
            page.click("#finderStart")
            check("Start opens the chosen mode", page.evaluate("state.currentMode") == "gallery")
            page.click('#bottomNav [data-group="Dangerous"]')
            check("the groups under a page lead back to the start screen", page.evaluate("state.currentMode + groupOf(finder.mode).label") == "homeDangerous")
            for mode in ("session", "beat", "redlight", "dice", "spotlight", "ladder"):
                page.evaluate("m => { setMode('home'); chooseFinder(m); }", mode)
                page.click("#finderStart")
                try:  # Ladder first asks the server for the duel scores
                    page.wait_for_function("m => state.currentMode === m && el(m + 'Stage').dataset.phase !== 'idle'", arg=mode, timeout=3000)
                    ran = True
                except Exception:
                    ran = False
                check(f"Start runs {mode} with one press", ran)
            for mode in ("grip", "fuse", "verdict"):
                page.evaluate("m => { setMode('home'); chooseFinder(m); }", mode)
                page.click("#finderStart")
                page.wait_for_timeout(250)
                check(f"Start only opens {mode}, nothing is at stake yet", page.evaluate("m => state.currentMode === m && el(m + 'Stage').dataset.stake === 'idle'", mode))
            page.evaluate("setMode('home'), chooseFinder('swipe')")
            page.click("#finderAdjust")
            page.wait_for_timeout(400)
            check("Adjust opens the mode's controls", page.evaluate("state.currentMode === 'swipe' && !!document.querySelector('.drawer.open')"))
            page.keyboard.press("Escape")
            page.click("#modeMenuButton")
            page.wait_for_timeout(300)
            fits = page.evaluate("() => { const s = document.querySelector('#modeLauncher .launcher-sheet'); return [s.scrollHeight - s.clientHeight, s.querySelectorAll('.launcher-card').length]; }")
            check("All modes: every name on one screen", fits[0] <= 1 and fits[1] == len(seen), str(fits))
            page.click('.launcher-card[data-mode="mosaic"]')
            check("a name in the list opens its mode", page.evaluate("state.currentMode") == "mosaic")

            page.evaluate("setMode('home'), chooseFinder('swipe')")
            page.wait_for_timeout(600)
            page.evaluate("showLockScreen()")
            page.wait_for_timeout(100)
            check("locked: no picture stays loaded behind the PIN pad", page.evaluate("document.querySelectorAll('#finder :is(img, video)[src]').length") == 0)
            page.evaluate("state.locked = false, el('lockScreen').hidden = true, document.body.classList.remove('locked')")
            page.wait_for_timeout(500)
            check("unlocked: the picture is back", page.evaluate("!!finder.view && document.querySelectorAll('#finder .f-full[src]').length === 1"))

            ratio, where = page.evaluate(CONTRAST)
            check("text is readable for every colour a picture can give", ratio >= 4.5, f"{ratio:.2f} {where}")
            page.context.close()

            # The words over the whitest picture there can be.
            page = open_page((412, 860))
            page.evaluate("chooseFinder('grip')")
            page.wait_for_timeout(500)
            page.add_style_tag(content=".f-view { background: #fff !important; } .f-layer { opacity: 0 !important; } .f-say, .f-strip, .f-keys, .f-groups { visibility: hidden; }")
            box = page.evaluate("() => { const r = document.querySelector('.f-say').getBoundingClientRect(); return {x: 150, y: r.top, width: 100, height: 4}; }")
            shot = page.screenshot(clip=box)
            import base64
            ground = page.evaluate("""async data => { const i = new Image(); i.src = 'data:image/png;base64,' + data; await i.decode(); const c = document.createElement('canvas'); c.width = i.width; c.height = i.height;
              const g = c.getContext('2d'); g.drawImage(i, 0, 0); const [r, gr, b] = [...g.getImageData(4, 1, 1, 1).data].map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * gr + 0.0722 * b; }""", base64.b64encode(shot).decode())
            ink = page.evaluate("""() => { const g = document.createElement('canvas').getContext('2d'); g.fillStyle = getComputedStyle(document.querySelector('.f-say')).color; g.fillRect(0, 0, 1, 1);
              const [r, gr, b] = [...g.getImageData(0, 0, 1, 1).data].map(v => (v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * gr + 0.0722 * b; }""")
            over_white = (ink + 0.05) / (ground + 0.05)
            check("the words are readable over a white picture", over_white >= 4.5, f"{over_white:.2f}")
            axe = os.environ.get("AXE_SCRIPT")
            page.reload()
            page.wait_for_function("state.libraryReady && finder.view")
            if axe:
                page.add_script_tag(path=axe)
                for step in ("chooseFinder('duel')", "openModeLauncher()", "closeModeLauncher(), setMode('ranked')", "setMode('storage')", "setMode('beat')"):
                    page.evaluate(step)
                    page.wait_for_timeout(450)
                    bad = page.evaluate("async () => (await axe.run(document, {runOnly: {type: 'tag', values: ['wcag2a', 'wcag2aa']}})).violations.map(v => v.id + ': ' + v.nodes.slice(0, 3).map(n => n.target).join(' ; '))")
                    check(f"accessibility: {step}", not bad, str(bad))
            page.context.close()

        if PART in (0, 2):
            for size in SIZES:
                page = open_page(size)
                bad = []
                for mode in page.evaluate("MODE_CARDS.map(c => c.mode)"):
                    for step in ("m => { setMode('home'); chooseFinder(m); }", "m => setMode(m)"):
                        page.evaluate(step, mode)
                        page.wait_for_timeout(40)
                        found = page.evaluate(LAYOUT)
                        # A picture on its way out may linger for the length of the fade.
                        if found["out"] or found["over"] or found["small"] or found["wide"] or found["left"]:
                            page.wait_for_timeout(450)
                            found = page.evaluate(LAYOUT)
                        if found["out"] or found["over"] or found["small"] or found["wide"] or found["left"]:
                            bad.append((mode, "start" if "home" in step else "mode", {k: v for k, v in found.items() if v}))
                check(f"{size[0]}x{size[1]}: nothing cut off, overlapping, too small or left loaded", not bad, "\n        ".join(map(str, bad[:12])))
                page.context.close()
        check("no script errors", not errors, str(errors[:5]))
        browser.close()
    server.shutdown()

print(f"\n{len(failures)} failed" if failures else "\nall passed")
sys.exit(1 if failures else 0)
