"""Library health: files that cannot play, and why, in headless Chromium.

Runs against a temporary copy of the test library with problems added: an
MPEG-TS stream named .mp4, an MP4 cut short, one with a stray DRM header
(information only), a photo hidden as unreadable, and playback.jsonl
entries for a clip that dropped its connection and one the decoder
refused. The check is slowed down so its progress can be seen. Then the
same page against a server without the "health" feature.

Run: python3 tests/browser_health.py [--media-dir DIR] [--shots DIR]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from playwright.sync_api import sync_playwright  # noqa: E402
import synthetic_library  # noqa: E402
import health  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402
from test_health import TS, movie  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("--media-dir", type=Path, default=None, help="a test library; default: build one (tests/synthetic_library.py)")
parser.add_argument("--shots", type=Path, default=None, help="save screenshots here")
args = parser.parse_args()
# Only a marked test library is accepted, never the real one.
args.media_dir = synthetic_library.ensure(args.media_dir)

fails = []


def check(name, ok, detail=None):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok or detail is None else f"  -> {detail}"))
    if not ok:
        fails.append(name)


FIREFOX = "Mozilla/5.0 (Android 15; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0"
ROWS = """() => [...document.querySelectorAll('#healthRows .health-row')].map(e => ({
    path: e.dataset.path, status: e.querySelector('.health-status').textContent,
    text: [...e.querySelectorAll('.health-problem')].map(p => p.textContent).join(' | '),
    meta: e.querySelector('.health-meta').textContent,
    buttons: [...e.querySelectorAll('.health-actions button')].map(b => [b.textContent, b.disabled]) }))"""
TILES = """() => Object.fromEntries([...document.querySelectorAll('#healthStats .ranked-stat')]
    .map(e => [e.querySelector('span').textContent.split(' · ')[0], e.querySelector('strong').textContent]))"""

# Slow the check down (in this process: the server runs on a thread here),
# so the page has time to show its progress.
real_check = health.check_file


def slow_check(path, size):
    time.sleep(0.06)
    return real_check(path, size)


health.check_file = slow_check

with tempfile.TemporaryDirectory() as tmp:
    media = Path(tmp) / "media"
    for folder in sorted(p for p in args.media_dir.iterdir() if p.is_dir()):
        shutil.copytree(folder, media / folder.name)
    (media / "bella" / "stream.mp4").write_bytes(TS * 50)
    (media / "bella" / "cut.mp4").write_bytes(movie(fast_start=True)[:-60])
    (media / "dana" / "drm.mp4").write_bytes(movie(pssh=True))
    lib = MediaLibrary(media, Path(tmp) / "data" / "state.json")
    lib.mark_broken("cara_mia/photo_03.jpg")
    for _ in range(3):
        lib.record_playback({"path": "alice_example/clip_01.webm", "kind": "error", "error": 2, "errorMessage": "", "ua": FIREFOX})
        lib.record_playback({"path": "alice_example/clip_01.webm", "kind": "resume", "ua": FIREFOX})
    lib.record_playback({"path": "dana/clip_00.webm", "kind": "error", "error": 4, "errorMessage": "Failed to init decoder", "ua": FIREFOX})
    lib.record_playback({"path": "dana/clip_00.webm", "kind": "recovered", "ua": FIREFOX})
    total = len(lib.health_files())

    srv = AppServer(("127.0.0.1", 0), RequestHandler, lib)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1440, "height": 900}, reduced_motion="reduce")
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(url)
        pg.wait_for_function("state.libraryReady && state.library.images.length > 0")

        # ---- the shell knows Library health ----
        nav = pg.eval_on_selector_all("#workspaceLinks .workspace-link", "els => els.map(e => e.dataset.mode)")
        check("in the sidebar, after Storage", nav[nav.index("storage") + 1] == "health", nav)
        card = pg.locator('.home-mode[data-mode="health"]')
        check("an overview card", card.count() == 1 and "Library health" in card.text_content(), card.text_content() if card.count() else None)

        pg.click('#workspaceLinks .workspace-link[data-mode="health"]')
        check("titled Library health, Your library", pg.text_content("#workspaceTitle") == "Library health"
              and pg.text_content("#workspaceEyebrow") == "Your library")
        check("no restart message on a server that has it", not pg.is_visible("#healthRestart"))

        # ---- the first visit checks the library, and shows how far it is ----
        try:
            pg.wait_for_function(f"document.querySelector('#healthNote').textContent.endsWith(' of {total}')", timeout=5000)
            progress = pg.text_content("#healthNote")
        except Exception:
            progress = pg.text_content("#healthNote")
        check("progress while it checks", progress.startswith("Checked ") and progress.endswith(f"of {total}"), progress)
        check("the button says it is checking", pg.is_disabled("#healthScan") and pg.inner_text("#healthScan") == "Checking…", pg.inner_text("#healthScan"))
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(args.shots / "health-checking.png"))
        pg.wait_for_function("document.querySelector('#healthNote').textContent.startsWith('Last checked')", timeout=30000)
        check("done: last checked", pg.text_content("#healthNote") == "Last checked just now", pg.text_content("#healthNote"))
        check("the button is back", not pg.is_disabled("#healthScan") and pg.inner_text("#healthScan") == "Check library")

        # ---- what it found ----
        rows = {row["path"]: row for row in pg.evaluate(ROWS)}
        stream = rows.get("bella/stream.mp4", {})
        check("the MPEG-TS file can't play, in words", stream.get("status") == "Can't play"
              and stream.get("text", "").startswith("Not a real MP4: a broadcast stream (MPEG-TS). Browsers cannot play it.")
              and "ffmpeg, which is not installed" in stream.get("text", ""), stream)
        cut = rows.get("bella/cut.mp4", {})
        check("the cut MP4 is an unfinished download", cut.get("status") == "Can't play"
              and cut.get("text") == "Unfinished download: the file ends early. It may play up to where it stops.", cut)
        check("rows say where and how big", stream.get("meta", "").startswith("bella · ") and "KB" in stream.get("meta", ""), stream.get("meta"))
        drops = rows.get("alice_example/clip_01.webm", {})
        check("dropped connections blame the network", drops.get("status") == "Keeps failing"
              and drops.get("text") == "Dropped connection 3 times — usually the network, not the file.", drops)
        check("and say when it last failed", "last failed just now" in drops.get("meta", ""), drops.get("meta"))
        decoder = rows.get("dana/clip_00.webm", {})
        check("a decoder error quotes the browser", decoder.get("text") == "Firefox: Failed to init decoder.", decoder)
        hidden = rows.get("cara_mia/photo_03.jpg", {})
        check("the hidden photo is listed", hidden.get("status") == "Hidden" and hidden.get("text", "").startswith("Hidden from every mode"), hidden)
        check("Try again only on hidden files", [b for b, _ in hidden.get("buttons", [])] == ["Play", "Try again", "Move to trash"]
              and [b for b, _ in stream.get("buttons", [])] == ["Play", "Move to trash"], (hidden.get("buttons"), stream.get("buttons")))
        drm = rows.get("dana/drm.mp4", {})
        check("a stray DRM header is information", drm.get("status") == "Info" and "server hides the header" in drm.get("text", ""), drm)
        check("nothing else is flagged", set(rows) == {"bella/stream.mp4", "bella/cut.mp4", "alice_example/clip_01.webm",
                                                        "dana/clip_00.webm", "cara_mia/photo_03.jpg", "dana/drm.mp4"}, sorted(rows))
        order = [row["status"] for row in pg.evaluate(ROWS)]
        check("can't play first, information last", order == sorted(order, key=["Can't play", "Keeps failing", "Hidden", "Info"].index), order)
        tiles = pg.evaluate(TILES)
        check("tiles", tiles.get("can't play") == "3" and tiles.get("playback problems") == "2" and tiles.get("hidden as unreadable") == "1"
              and tiles.get("checked") == str(total), tiles)
        check("status is icon and words, not colour alone",
              pg.evaluate("() => [...document.querySelectorAll('#healthRows .health-status')].every(s => s.querySelector('svg') && s.textContent.trim())"))
        if args.shots:
            pg.screenshot(path=str(args.shots / "health-desktop.png"), full_page=True)

        # ---- filters ----
        def shown():
            return sorted(row["path"] for row in pg.evaluate(ROWS))
        for chip, expected in (("cantplay", ["bella/cut.mp4", "bella/stream.mp4", "cara_mia/photo_03.jpg"]),
                               ("playback", ["alice_example/clip_01.webm", "dana/clip_00.webm"]),
                               ("hidden", ["cara_mia/photo_03.jpg"]),
                               ("info", ["dana/drm.mp4"])):
            pg.click(f'#healthFilter [data-health-filter="{chip}"]')
            check(f"filter {chip}", shown() == expected and pg.get_attribute(f'[data-health-filter="{chip}"]', "aria-pressed") == "true", shown())
        chip_text = " ".join(pg.text_content('[data-health-filter="cantplay"]').split())
        check("chips carry counts", chip_text == "Can't play 3", chip_text)
        pg.click('#healthFilter [data-health-filter="all"]')
        check("All again", len(shown()) == 6)

        # ---- Play opens the Gallery's preview ----
        pg.click('#healthRows .health-row[data-path="dana/clip_00.webm"] button:has-text("Play")')
        pg.wait_for_timeout(300)
        check("Play opens the preview on that file", pg.is_visible("#galleryLightbox")
              and pg.evaluate("() => state.gallery.items[state.gallery.lightboxIndex].path") == "dana/clip_00.webm"
              and pg.evaluate("() => controls.lightboxVideo.getAttribute('src') || ''").find("clip_00.webm") >= 0)
        pg.evaluate("closeLightbox()")

        # ---- Try again un-hides one file ----
        check("the photo is not in the library while hidden",
              not pg.evaluate("() => state.library.images.some(i => i.path === 'cara_mia/photo_03.jpg')"))
        pg.wait_for_timeout(1500)
        pg.click('#healthRows .health-row[data-path="cara_mia/photo_03.jpg"] button:has-text("Try again")')
        pg.wait_for_function("() => !document.querySelector('#healthRows .health-row[data-path=\"cara_mia/photo_03.jpg\"]')", timeout=5000)
        check("Try again: back in the library", pg.evaluate("() => state.library.images.some(i => i.path === 'cara_mia/photo_03.jpg')"))
        check("and back in the photo deck", pg.evaluate("() => state.swipeItems.some(i => i.path === 'cara_mia/photo_03.jpg')"))
        check("the server forgot it", "cara_mia/photo_03.jpg" not in lib.state["brokenPaths"])
        check("it says so", "is back in every mode" in pg.inner_text("#workspaceToast"), pg.inner_text("#workspaceToast"))
        check("hidden tile now 0", pg.evaluate(TILES).get("hidden as unreadable") == "0")

        # ---- Move to trash, then Undo ----
        pg.click('#healthRows .health-row[data-path="bella/stream.mp4"] button:has-text("Move to trash")')
        pg.wait_for_function("() => !document.querySelector('#healthRows .health-row[data-path=\"bella/stream.mp4\"]')", timeout=5000)
        check("trashed: gone from the drive folder", not (media / "bella" / "stream.mp4").exists()
              and any((media / ".heaven-trash").glob("*/media")))
        check("and from the library", not pg.evaluate("() => state.library.videos.some(i => i.path === 'bella/stream.mp4')"))
        check("toast with Undo", "Moved stream.mp4 to trash." in pg.inner_text("#workspaceToast") and pg.is_visible("#workspaceToast .toast-action"))
        pg.click("#workspaceToast .toast-action")
        pg.wait_for_function("() => !!document.querySelector('#healthRows .health-row[data-path=\"bella/stream.mp4\"]')", timeout=5000)
        check("Undo brings it back, row and all", (media / "bella" / "stream.mp4").exists()
              and pg.evaluate("() => state.library.videos.some(i => i.path === 'bella/stream.mp4')"))

        # ---- Check library again: only changed files are read ----
        calls = []

        def counted(path, size):
            calls.append(path.name)
            return real_check(path, size)
        health.check_file = counted
        (media / "bella" / "cut.mp4").write_bytes(movie(fast_start=True))
        with pg.expect_response("**/api/health/scan"):
            pg.click("#healthScan")
        pg.wait_for_function("document.querySelector('#healthNote').textContent.startsWith('Last checked')", timeout=30000)
        check("a second check reads only the changed file", calls == ["cut.mp4"], calls)
        check("the fixed file left the list", "bella/cut.mp4" not in shown(), shown())
        health.check_file = slow_check

        # ---- phone ----
        phone = browser.new_context(viewport={"width": 320, "height": 568}, reduced_motion="reduce", has_touch=True, is_mobile=True)
        mobile = phone.new_page()
        mobile.on("pageerror", lambda e: errors.append(str(e)))
        mobile.goto(url)
        mobile.wait_for_function("state.libraryReady && state.library.images.length > 0")
        mobile.evaluate("() => setMode('health')")
        mobile.wait_for_selector("#healthRows .health-row")
        wide = mobile.evaluate("() => document.documentElement.scrollWidth > innerWidth + 1")
        clipped = mobile.evaluate("""() => [...document.querySelectorAll('#healthMode button, #healthMode .health-row')]
            .filter(n => n.getClientRects().length).filter(n => { const r = n.getBoundingClientRect(); return r.right > innerWidth + 1 || r.left < -1; }).length""")
        check("320 px wide: nothing sticks out", not wide and not clipped, (wide, clipped))
        short = mobile.evaluate("() => [...document.querySelectorAll('#healthRows .health-row')].filter(r => r.getBoundingClientRect().height < 48).length")
        check("rows at least 48 px", short == 0, short)
        if args.shots:
            mobile.screenshot(path=str(args.shots / "health-phone.png"), full_page=True)
        phone.close()
        check("no page errors", not errors, errors)
    srv.shutdown()
    srv.server_close()

    # ---- nothing wrong: the empty state ----
    with tempfile.TemporaryDirectory() as clean:
        root = Path(clean) / "media"
        (root / "only").mkdir(parents=True)
        shutil.copy(next(args.media_dir.glob("bella/*.jpg")), root / "only" / "a.jpg")
        shutil.copy(next(args.media_dir.glob("bella/*.webm")), root / "only" / "b.webm")
        clean_lib = MediaLibrary(root, Path(clean) / "data" / "state.json")
        clean_srv = AppServer(("127.0.0.1", 0), RequestHandler, clean_lib)
        threading.Thread(target=clean_srv.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox"])
            pg = browser.new_page(viewport={"width": 1024, "height": 768})
            empty_errors = []
            pg.on("pageerror", lambda e: empty_errors.append(str(e)))
            pg.goto(f"http://127.0.0.1:{clean_srv.server_port}")
            pg.wait_for_function("state.libraryReady && state.library.images.length > 0")
            pg.evaluate("() => setMode('health')")
            pg.wait_for_function("!document.querySelector('#healthEmpty').hidden && document.querySelector('#healthNote').textContent.startsWith('Last checked')", timeout=15000)
            check("empty: No problems found", pg.inner_text("#healthEmpty strong") == "No problems found")
            check("empty: when it was checked", pg.inner_text("#healthEmptyNote") == "Last checked just now, 2 files.", pg.inner_text("#healthEmptyNote"))
            check("empty: a Check button there too", pg.is_visible("#healthEmptyScan") and pg.locator("#healthRows .health-row").count() == 0)
            check("empty: no page errors", not empty_errors, empty_errors)
            browser.close()
        clean_srv.shutdown()
        clean_srv.server_close()

    # ---- a server started before this page: restart message ----
    old_lib = MediaLibrary(media, Path(tmp) / "old-data" / "state.json")
    old_srv = AppServer(("127.0.0.1", 0), RequestHandler, old_lib)
    threading.Thread(target=old_srv.serve_forever, daemon=True).start()
    old_url = f"http://127.0.0.1:{old_srv.server_port}"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox"])
        ctx = browser.new_context(viewport={"width": 1280, "height": 800})
        old_errors, health_calls = [], []

        def old_state(route):
            response = route.fetch()
            payload = response.json()
            payload["features"] = [f for f in payload["features"] if f != "health"]
            payload["brokenCount"] = 3
            route.fulfill(response=response, body=json.dumps(payload))

        def no_health(route):
            health_calls.append(route.request.url)
            route.fulfill(status=404, content_type="application/json", body='{"error": "Not found."}')
        ctx.route("**/api/state", old_state)
        ctx.route("**/api/health**", no_health)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: old_errors.append(str(e)))
        pg.goto(old_url)
        pg.wait_for_function("state.libraryReady && state.library.images.length > 0")
        check("old server: the card says it needs the update",
              "needs server update" in pg.inner_text('.home-mode[data-mode="health"]'))
        # This browser hid one file in this visit.
        pg.evaluate("() => { state.brokenPaths.add('bella/photo_02.jpg'); setMode('health'); }")
        pg.wait_for_timeout(300)
        check("old server: restart message", pg.is_visible("#healthRestart")
              and pg.inner_text("#healthRestart") == "Restart the server to turn this page on.")
        check("old server: no tiles, filters or Check button", not pg.is_visible("#healthStats .ranked-stat")
              and not pg.is_visible("#healthFilter") and not pg.is_visible("#healthScan"))
        rows = pg.evaluate(ROWS)
        check("old server: the hidden file is listed", [r["path"] for r in rows] == ["bella/photo_02.jpg"] and rows[0]["status"] == "Hidden", rows)
        check("old server: Try again is off", dict(rows[0]["buttons"]).get("Try again") is True, rows[0]["buttons"] if rows else None)
        check("old server: the others are counted", pg.inner_text("#healthOldNote") == "2 more hidden files are listed after the restart.",
              pg.inner_text("#healthOldNote"))
        check("old server: no 'No problems found'", not pg.is_visible("#healthEmpty"))
        check("old server: never asks for /api/health", not health_calls, health_calls)
        check("old server: no page errors", not old_errors, old_errors)
        if args.shots:
            pg.screenshot(path=str(args.shots / "health-old-server.png"))
        browser.close()
    old_srv.shutdown()
    old_srv.server_close()
print("FAILED:", fails) if fails else print("all passed")
sys.exit(1 if fails else 0)
