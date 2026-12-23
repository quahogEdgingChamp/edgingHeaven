"""Browser checks for Grip, Fuse and Verdict (49-stakes.js): one file at stake.

Most of these are about what must NOT cost a file: looking at it, stopping,
leaving, a sheet over the stage, a touch the browser takes away, a bluff. Files
are really moved to trash and brought back, on a temporary copy of the test
library (the test library itself is never written to).

Run: python3 tests/browser_stakes.py [--media-dir DIR]
Needs Playwright. BROWSER_EXECUTABLE optionally selects a Chromium binary.
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright  # noqa: E402
import synthetic_library  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--media-dir", type=Path, default=None, help="a test library; default: build one (tests/synthetic_library.py)")
args = parser.parse_args()
# Only a marked test library is accepted, never the real one.
args.media_dir = synthetic_library.ensure(args.media_dir)

passed = []


def check(label, condition, detail=""):
    assert condition, f"{label} failed. {detail}"
    passed.append(label)


def on_disk(root):
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file() and ".heaven-trash" not in p.parts}


with tempfile.TemporaryDirectory(prefix="heaven-stakes-", ignore_cleanup_errors=True) as tmp:
    tmp = Path(tmp)
    lib = tmp / "library"
    for folder in sorted(path for path in args.media_dir.iterdir() if path.is_dir())[:3]:
        shutil.copytree(folder, lib / folder.name)
    library = MediaLibrary(lib, tmp / "data" / "state.json")
    server = AppServer(("127.0.0.1", 0), RequestHandler, library)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    posts, errors = [], []
    everything = on_disk(lib)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        context = browser.new_context(viewport={"width": 412, "height": 915}, reduced_motion="reduce")
        page = context.new_page()
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.on("console", lambda msg: errors.append(msg.text) if msg.type == "error" and "Failed to load resource" not in msg.text else None)
        page.on("request", lambda request: posts.append(request.url.split(url, 1)[-1]) if request.method == "POST" else None)
        # Anything that would buzz or beep, and any flourish drawn on a canvas.
        page.add_init_script("""(() => {
          window.noise = 0;
          const Real = window.AudioContext;
          window.AudioContext = class extends Real { constructor(...a) { super(...a); window.noise += 1; } };
          navigator.vibrate = () => { window.noise += 1; return true; };
        })()""")
        page.goto(url)
        page.wait_for_function("state.libraryReady && state.library.images.length > 0")
        trash_posts = lambda: [p for p in posts if "trash" in p]  # noqa: E731
        js = page.evaluate

        def stage_centre(mode):
            box = page.locator(f"#{mode}Stage").bounding_box()
            return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

        def press(mode):
            page.mouse.move(*stage_centre(mode))
            page.mouse.down()

        def deal(mode):
            js("(m) => setMode(m)", mode)
            page.wait_for_function("(m) => stakes[m].item && !stakes[m].busy", arg=mode)
            if js("(m) => stakes[m].phase !== 'idle'", mode):
                js("(m) => { stopStake(stakes[m]); dealStake(stakes[m]); }", mode)

        def risk(mode):
            page.click(f"#{mode}Risk")

        # ---- the shell knows them
        for name in ("Grip", "Fuse", "Verdict"):
            card = page.locator(f'.home-group[data-group="danger"] .home-mode[data-mode="{name.lower()}"]')
            check(f"{name} is on the overview, under Dangerous", card.count() == 1 and name in card.text_content())

        # ---- looking costs nothing
        deal("grip")
        check("one file is shown before anything starts", page.is_visible("#gripRisk") and page.text_content("#gripName") != "")
        check("it says what losing does", "trash" in page.text_content("#gripStatus"), page.text_content("#gripStatus"))
        page.mouse.click(*stage_centre("grip"))
        check("touching the picture does not start a round", js("stakes.grip.phase") == "idle")
        ratings = js("""() => { const items = [...state.library.images, ...state.library.videos];
          items[0].rating = 'like'; items[1].rating = 'love'; dangerousKept.paths.add(items[2].path);
          const has = (i) => stakePool('grip').some(x => x.path === items[i].path);
          const open = [has(0), has(1), has(2), has(3)];
          state.settings.stakesPool = 'loved'; const loved = stakePool('grip').map(x => x.path).join() === items[1].path;
          state.settings.stakesPool = 'open'; items[0].rating = null; items[1].rating = null; dangerousKept.paths.delete(items[2].path);
          return { open, loved }; }""")
        check("liked, loved and kept files are never at stake by default", ratings["open"] == [False, False, False, True], ratings)
        check("unless you put Loved files at stake", ratings["loved"])

        # ---- Grip
        risk("grip")
        page.wait_for_timeout(400)
        check("Grip waits for your hand", js("stakes.grip.phase === 'ready' && stakes.grip.restLeft === 90"))
        press("grip")
        page.wait_for_timeout(500)
        check("holding plays and climbs", js("stakes.grip.phase === 'on' && stakes.grip.held > 0.2 && toy.level > 0 && !stakes.grip.stage.frozen"))
        check("only Stop is left on the stage", page.is_visible("#gripToggleButton") and page.is_hidden("#gripActions"))
        js("stakes.grip.since = 12")
        page.mouse.up()
        check("letting go stops at once", js("stakes.grip.phase === 'rest' && toy.level === 0 && stakes.grip.stage.frozen"))
        check("a real rest counts as an edge", js("stakes.grip.edges") == 1)
        page.wait_for_timeout(500)
        check("the first two seconds of a rest are free", js("stakes.grip.restLeft") == 90)
        js("stakes.grip.since = 5")
        page.wait_for_timeout(300)
        check("then the rest runs out", js("stakes.grip.restLeft < 90"))
        press("grip")
        js("el('gripPad').dispatchEvent(new PointerEvent('pointercancel', { pointerId: stakes.grip.pointer }))")
        check("a touch the browser takes away is a rest, not a loss", js("stakes.grip.phase") == "rest" and not trash_posts())
        page.mouse.up()

        # Leaving, and a sheet on top: time stands still, the toy is off.
        press("grip")
        js("setMode('home')")
        left = js("[stakes.grip.paused, stakes.grip.restLeft, stakes.grip.held, toy.level]")
        page.mouse.up()
        page.wait_for_timeout(400)
        check("leaving pauses the round", left[0] and left[3] == 0 and js("[stakes.grip.restLeft, stakes.grip.held]") == left[1:3], left)
        js("setMode('grip')")
        check("coming back says so", page.text_content("#gripCue") == "Paused")
        press("grip")
        page.wait_for_timeout(200)
        check("one press goes on", js("stakes.grip.phase === 'on' && !stakes.grip.paused"))
        page.mouse.up()
        page.click("#gripToggleButton")
        check("Stop keeps the file and never asks", js("stakes.grip.phase") == "idle" and not trash_posts() and on_disk(lib) == everything)

        # Win: the file is kept, for the other Dangerous modes too.
        risk("grip")
        saved = js("stakes.grip.item.path")
        press("grip")
        page.wait_for_timeout(150)
        js("stakes.grip.held = 239.95")
        page.wait_for_function("stakes.grip.phase === 'won'")
        page.mouse.up()
        page.wait_for_function("(p) => dangerousKept.paths.has(p)", arg=saved)
        check("holding on saves it", page.text_content("#gripCue") == "It stays" and saved in library.dangerous_kept_payload(), library.dangerous_kept_payload())
        check("and nothing was deleted", not trash_posts() and on_disk(lib) == everything)
        page.click("#gripLove")
        page.wait_for_function("stakes.grip.stage.item.rating === 'love'")
        check("Love it from the end screen", page.text_content("#gripLove span") == "Loved")
        page.click("#gripNext")
        check("a saved file does not come up again", js("(p) => !stakePool('grip').some(i => i.path === p)", saved))

        # Loss: that one file, silently, and Undo.
        risk("grip")
        gone = js("stakes.grip.item.path")
        press("grip")
        page.wait_for_timeout(150)
        js("noise = 0")
        page.mouse.up()
        js("Object.assign(stakes.grip, { since: 5, restLeft: 0.05 })")
        page.wait_for_function("stakes.grip.phase === 'lost' && !stakes.grip.busy")
        check("running out of rest loses exactly that file", everything - on_disk(lib) == {gone}, everything - on_disk(lib))
        check("without a sound, a buzz or an effect", js("noise") == 0 and page.locator("#gripStage canvas").count() == 0)
        check("the picture is simply gone", js("!stakes.grip.stage.item && el('gripStage').dataset.activeKind === 'idle'") and page.text_content("#gripCue") == "Gone")
        page.click("#gripUndo")
        page.wait_for_function("stakes.grip.phase === 'idle' && !stakes.grip.busy")
        check("Undo brings it back where it was", on_disk(lib) == everything and js("stakes.grip.stage.item.path") == gone)

        # Tap instead of hold.
        js("state.settings.stakesTap = true")
        risk("grip")
        page.mouse.click(*stage_centre("grip"))
        page.wait_for_timeout(200)
        check("tap to hold: lifting the finger keeps playing", js("stakes.grip.phase") == "on")
        page.mouse.click(*stage_centre("grip"))
        check("and the next tap lets go", js("stakes.grip.phase") == "rest")
        js("stopStake(stakes.grip); state.settings.stakesTap = false")

        # Keyboard.
        js("document.activeElement.blur()")
        page.keyboard.press("Enter")
        page.keyboard.down(" ")
        page.keyboard.down(" ")
        page.wait_for_timeout(200)
        check("Enter starts, Space holds", js("stakes.grip.phase") == "on")
        page.keyboard.up(" ")
        page.wait_for_timeout(100)
        check("and lifting Space lets go", js("stakes.grip.phase") == "rest")
        js("stopStake(stakes.grip)")

        # ---- Fuse
        deal("fuse")
        bounds = js("""() => { const out = []; const r = { rules: { longest: 90 }, cycle: 0 };
          for (r.cycle = 0; r.cycle < 40; r.cycle++) for (let i = 0; i < 50; i++) { lightNextFuse(r); out.push(r.fuse >= r.high * 0.25 && r.fuse <= r.high && r.high >= 36); }
          return out.every(Boolean); }""")
        check("a fuse never blows inside its white part", bounds)
        risk("fuse")
        page.wait_for_timeout(300)
        check("Fuse waits until you light it, and says the range", js("stakes.fuse.phase === 'ready' && stakes.fuse.burn === 0") and "0:22 and 1:30" in page.text_content("#fuseSub"), page.text_content("#fuseSub"))
        page.mouse.dblclick(*stage_centre("fuse"))
        check("a double tap does not waste the fuse", js("stakes.fuse.phase") == "on")
        js("Object.assign(stakes.fuse, { burn: 20, fuse: 60, since: 20 })")
        js("toggleDrawer('fuse')")
        page.wait_for_function("stakes.fuse.paused")
        burnt = js("stakes.fuse.burn")
        page.wait_for_timeout(300)
        check("a sheet over the stage stops the fuse", js("stakes.fuse.burn") == burnt and js("toy.level") == 0)
        js("closeDrawers()")
        page.wait_for_timeout(350)
        page.mouse.click(*stage_centre("fuse"))
        check("a tap only goes on, it does not bank", js("stakes.fuse.phase === 'on' && !stakes.fuse.paused && stakes.fuse.edges === 0"))
        page.mouse.click(*stage_centre("fuse"))
        check("tapping out banks the time and rests you", js("stakes.fuse.phase === 'rest' && stakes.fuse.bank >= 20 && stakes.fuse.edges === 1 && toy.level === 0"))
        check("the next fuse is a tenth shorter", js("Math.abs(stakes.fuse.high - 81) < 0.01"))
        js("stakes.fuse.restLeft = 0.05")
        page.wait_for_function("stakes.fuse.phase === 'ready'")
        js("stakes.fuse.bank = 239.8")
        page.mouse.click(*stage_centre("fuse"))
        page.wait_for_function("stakes.fuse.phase === 'won'")
        check("banking enough saves it", js("stakes.fuse.bank") == 240 and on_disk(lib) == everything)
        page.click("#fuseNext")
        js("state.settings.stakesLoss = 'bluff'")
        risk("fuse")
        before = len(trash_posts())
        page.mouse.click(*stage_centre("fuse"))
        js("stakes.fuse.fuse = 0.1")
        page.wait_for_function("stakes.fuse.phase === 'bluff'")
        check("a bluff never asks the server to delete", len(trash_posts()) == before and on_disk(lib) == everything and "nothing was deleted" in page.text_content("#fuseSub"))
        page.click("#fuseNext")
        js("state.settings.stakesLoss = 'trash'; state.canTrash = false")
        risk("fuse")
        check("a read-only drive makes every round a bluff", js("stakes.fuse.rules.bluff"))
        js("stopStake(stakes.fuse); state.canTrash = true")
        # The server says no: the file is still there and the page says so.
        page.route("**/api/trash-many", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error": "No."}'))
        risk("fuse")
        page.mouse.click(*stage_centre("fuse"))
        js("stakes.fuse.fuse = 0.1")
        page.wait_for_function("stakes.fuse.phase === 'bluff' && !stakes.fuse.busy")
        check("a failed delete says the file is still here", page.text_content("#fuseCue") == "Still here" and on_disk(lib) == everything and js("!!stakes.fuse.stage.item"))
        page.unroute("**/api/trash-many")

        # ---- Verdict
        deal("verdict")
        risk("verdict")
        page.wait_for_timeout(700)
        page.mouse.click(*stage_centre("verdict"))
        check("an edge too soon rests you but earns nothing", js("stakes.verdict.phase === 'rest' && stakes.verdict.odds === 20 && stakes.verdict.edges === 0") and "Too soon" in page.text_content("#verdictSub"))
        js("stakes.verdict.restLeft = 0.05")
        page.wait_for_function("stakes.verdict.phase === 'on'")
        js("stakes.verdict.since = 31")
        page.mouse.click(*stage_centre("verdict"))
        check("a real edge adds to the odds", js("stakes.verdict.odds") == 32 and page.text_content("#verdictValueB") == "32%")
        check("the odds stop at 95", js("""() => { const r = stakes.verdict; const keep = [r.odds, r.edges]; r.phase = 'on'; r.since = 31; r.odds = 90; edgeVerdict(r);
          const top = r.odds; [r.odds, r.edges] = keep; return top; }""") == 95)
        js("showCompany(stakes.verdict)")
        same = js("[stakes.verdict.item.folder.split('/')[0], stakes.verdict.stage.item.folder.split('/')[0]]")
        check("company comes from the same model, and the file at stake is named", same[0] == same[1] and js("stakes.verdict.item.name") in js("`${el('verdictStatus').textContent} ${el('verdictName').textContent}`"), same)
        for luck, phase in ((0.31, "won"), (0.33, "lost")):
            js("Object.assign(stakes.verdict, { held: 600, restLeft: 0.05, phase: 'rest', odds: 32 })")
            page.wait_for_function("stakes.verdict.phase === 'reveal'")
            check("the verdict is about the file at stake", js("stakes.verdict.stage.item.path === stakes.verdict.item.path"))
            press("verdict")
            page.wait_for_timeout(300)
            page.mouse.up()
            check("letting go early tells nothing", js("stakes.verdict.phase === 'reveal' && stakes.verdict.revealing === 0"))
            js("(n) => { Math.realRandom = Math.random; Math.random = () => n; }", luck)
            press("verdict")
            js("stakes.verdict.revealing = 2.9")
            page.wait_for_function("(p) => stakes.verdict.phase === p && !stakes.verdict.busy", arg=phase)
            js("Math.random = Math.realRandom")
            page.mouse.up()
            check(f"32% odds: a roll of {luck} is {phase}", True)
            if phase == "won":
                page.click("#verdictNext")
                risk("verdict")
        lost = js("stakes.verdict.item.path")
        check("the lost file is the one that was on trial", everything - on_disk(lib) == {lost}, everything - on_disk(lib))
        page.keyboard.press("u")
        page.wait_for_function("stakes.verdict.phase === 'idle' && !stakes.verdict.busy")
        check("U undoes it", on_disk(lib) == everything)

        # ---- settings, log, and a round keeps its own rules
        risk("verdict")
        js("toggleDrawer('verdict')")
        page.click('#verdictPreset [data-preset="harsh"]')
        check("changing the rules mid-round does not touch the round", js("stakes.verdict.rules.goal === 600 && stakes.verdict.rules.perEdge === 12 && state.settings.verdictMinutes === 15"))
        page.wait_for_timeout(700)
        check("the settings are saved", library.state["settings"]["verdictMinutes"] == 15, library.state["settings"].get("verdictMinutes"))
        js("closeDrawers(); stopStake(stakes.verdict)")
        reply = js("""async () => { await postJson('/api/sessions', { mode: 'grip', seconds: 300, edges: 4, ending: 'kept' });
          return (await fetch('/api/sessions').then(r => r.json())); }""")
        check("a round is logged like a session", '"grip"' in json.dumps(reply), reply)
        check("two losses, one refused: three requests in all", len(trash_posts()) == 3, trash_posts())
        assert not errors, errors
        browser.close()
    server.shutdown()
    server.server_close()

print(f"{len(passed)} checks passed")
