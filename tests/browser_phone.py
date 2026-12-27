"""The whole site on a phone: every mode and page, Back, and coming back.

Opens every mode at the phone's size (and smaller, and held sideways for the
pages you browse) on a library with very long names, and checks that nothing
scrolls sideways, no button lies under another thing or off the screen, no
field makes the phone zoom in, and nothing fails in the console. Then the
bugs found on the phone, one check each. Runs against a temporary copy of
the test library.

Run: python3 tests/browser_phone.py [--media-dir DIR] [--shots DIR] [--firefox]

--firefox uses Playwright's Firefox, the engine of the phone's browser.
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
parser.add_argument("--shots", type=Path, default=None, help="save screenshots here")
parser.add_argument("--firefox", action="store_true", help="run in Firefox instead of Chromium")
args = parser.parse_args()
# Only a marked test library is accepted, never the real one.
args.media_dir = synthetic_library.ensure(args.media_dir)

LONG = "a_very_long_model_name_that_never_seems_to_end_supercalifragilistic"
BROWSE = ["home", "gallery", "ranked", "bookmarks", "downloads", "storage", "health"]
fails = []


def check(name, ok, detail=None):
    print(("  ok   " if ok else "  FAIL ") + name + ("" if ok or detail is None else f"  -> {detail}"), flush=True)
    if not ok:
        fails.append(name)


# What is wrong with the part of the page that can be used right now.
AUDIT = """() => {
  const out = [], W = innerWidth, H = innerHeight;
  if (document.documentElement.scrollWidth > W) out.push('page scrolls sideways');
  const top = ['.drawer.open', '#modeLauncher.open', '.mode-panel.active'].map(s => document.querySelector(s)).find(Boolean);
  const root = document.body.classList.contains('panel-open') ? document.getElementById('themePanel') : top;
  const name = n => (n.id ? '#' + n.id : n.className) + ' "' + (n.getAttribute('aria-label') || n.textContent).trim().slice(0, 30) + '"';
  const seen = n => n.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  root.querySelectorAll('input:not([type=range]):not([type=checkbox]):not([type=file]), textarea, select').forEach(n => {
    if (seen(n) && parseFloat(getComputedStyle(n).fontSize) < 16) out.push('field under 16 px: ' + name(n));
  });
  // Rows that slide sideways on purpose.
  const slides = n => n.closest('.mix-track, .mix-stories, .frame-strip, .mix-post');
  root.querySelectorAll('button, a[href], select, input:not([type=file])').forEach(n => {
    if (n.disabled || !seen(n) || slides(n) || n.closest('.mode-panel:not(.active)')) return;
    n.scrollIntoView({ block: 'center', inline: 'nearest', behavior: 'instant' });
    const r = n.getBoundingClientRect();
    if (r.width < 3 || r.height < 3) return;
    const x = r.left + r.width / 2, y = r.top + r.height / 2;
    if (r.left < -1 || r.right > W + 1) { out.push('off the side: ' + name(n)); return; }
    if (y < 0 || y > H) { out.push('cannot be reached: ' + name(n)); return; }
    const hit = document.elementFromPoint(x, y);
    if (hit && hit !== n && !n.contains(hit) && !hit.contains(n) && !hit.closest('label')?.contains(n)) out.push('covered: ' + name(n) + ' by ' + name(hit));
    if (r.height < 24 && !n.matches('input')) out.push('under 24 px high: ' + name(n));
  });
  return out;
}"""
STAGE = """() => [...document.querySelectorAll('.mode-panel.active :is(img, video)')]
  .filter(n => n.checkVisibility({ visibilityProperty: true }) && n.getBoundingClientRect().width > 60)
  .map(n => n.tagName === 'VIDEO' ? (n.getAttribute('src') ? (n.paused ? 'paused' : 'playing') : 'none') : (n.getAttribute('src') ? 'photo' : 'none'))"""
AWAY = """away => {
  Object.defineProperty(document, 'hidden', { configurable: true, get: () => away });
  document.dispatchEvent(new Event('visibilitychange'));
}"""


def build(tmp):
    media = tmp / "media"
    for folder in sorted(p for p in args.media_dir.iterdir() if p.is_dir()):
        shutil.copytree(folder, media / folder.name)
    deep = media / LONG / "Loose files (Bunkr) with an unusually long folder name"
    deep.mkdir(parents=True)
    photos = sorted((args.media_dir / "bella").glob("*.jpg"))
    for index, path in enumerate(photos):
        shutil.copy(path, deep / f"IMG_{'x' * 60}_{index:04d}.jpg")
    for index, path in enumerate(sorted((args.media_dir / "bella").glob("*.webm"))):
        shutil.copy(path, deep / f"{'0123456789abcdef' * 5}_{index}.webm")
    library = MediaLibrary(media, tmp / "data" / "state.json")
    items = library.library_payload()
    for item in items["images"][:14] + items["videos"][:6]:
        library.set_rating(item["path"], "like")
    long_names = [item["path"] for item in items["images"] if item["path"].startswith(LONG)]
    for first, second in zip(long_names[::2], long_names[1::2]):
        library.record_duel(first, second)
    library.set_marks(items["videos"][1]["path"], [[1, 3]])
    library.set_marks(items["videos"][2]["path"], [[1, 3]])
    return library


with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
    library = build(Path(folder))
    server = AppServer(("127.0.0.1", 0), RequestHandler, library)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    if args.firefox:
        browser = pw.firefox.launch(firefox_user_prefs={"browser.navigation.requireUserInteraction": True})
    else:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE") or None, args=["--no-sandbox"])
    errors = []

    def phone(width=412, height=783):
        options = {} if args.firefox else {"is_mobile": True}
        context = browser.new_context(viewport={"width": width, "height": height}, has_touch=True, **options)
        page = context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("dialog", lambda dialog: dialog.accept())
        page.goto("about:blank")
        page.goto(url)
        page.wait_for_function("state.libraryReady")
        page.wait_for_timeout(300)
        return page

    def go(page, mode, wait=500):
        page.evaluate("mode => setMode(mode)", mode)
        page.wait_for_timeout(wait)

    def shot(page, name):
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(args.shots / f"{name}.png"))

    # ---- every page, every sheet ----
    for width, height in ((412, 783), (412, 847), (360, 640), (915, 412)):
        print(f"{width}x{height}")
        page = phone(width, height)
        sideways = width > height
        modes = BROWSE if sideways else ["home", *page.evaluate("ALL_MODES")]
        for mode in modes:
            go(page, mode)
            shot(page, f"{width}-{mode}")
            found = page.evaluate(AUDIT)
            if page.evaluate("mode => DRAWER_MODES.includes(mode)", mode):
                page.evaluate("mode => { closeDrawers(); toggleDrawer(mode); }", mode)
                page.wait_for_timeout(330)
                page.evaluate("document.querySelector('.drawer.open').classList.add('show-extra')")
                found += ["options: " + line for line in page.evaluate(AUDIT)]
                shot(page, f"{width}-{mode}-options")
                if page.locator(".drawer.open .drawer-tab").count() > 1:
                    page.evaluate("mode => showDrawerTab(mode, 'folders')", mode)
                    page.wait_for_timeout(80)
                    found += ["folders: " + line for line in page.evaluate(AUDIT)]
            check(f"{mode}: everything can be reached", not found, found[:6])
        page.evaluate("setMode('home'); openModeLauncher()")
        page.wait_for_timeout(350)
        found = page.evaluate(AUDIT)
        check("mode list: everything can be reached", not found, found[:6])
        page.evaluate("openSettings()")
        page.wait_for_timeout(350)
        found = page.evaluate(AUDIT)
        check("settings: everything can be reached", not found, found[:6])
        page.context.close()

    print("Back")
    page = phone()
    where = """() => [state.currentMode, state.launcherOpen && 'list', state.activeDrawer && 'options',
      !controls.galleryLightbox.hidden && 'viewer', mixStoryOpen() && 'story', state.themePanelVisible && 'settings',
      state.ranked.model && 'model'].filter(Boolean).join(' ')"""

    def tap(selector):
        page.locator(selector).first.tap()
        page.wait_for_timeout(400)

    def goes_back(name, before, after):
        first = page.evaluate(where)
        page.go_back(wait_until="commit")
        page.wait_for_timeout(400)
        then = page.evaluate(where) if page.url.startswith("http") else page.url
        check(name, (first, then) == (before, after), (first, then))

    tap('#homeMode .mode-link[data-mode="swipe"]')
    tap("#swipeDrawerToggle")
    goes_back("closes the options", "swipe options", "swipe")
    tap("#modeMenuButton")
    goes_back("closes the mode list", "swipe list", "swipe")
    goes_back("a mode goes to the start screen", "swipe", "home")
    tap('#homeMode .mode-link[data-mode="gallery"]')
    tap("#galleryGrid .gallery-tile")
    goes_back("closes the viewer", "gallery viewer", "gallery")
    goes_back("Gallery goes to the start screen", "gallery", "home")
    tap('#homeMode .mode-link[data-mode="mix"]')
    tap(".mix-bubble")
    goes_back("closes a story", "mix story", "mix")
    goes_back("Mix goes to the start screen", "mix", "home")
    tap('#homeMode .mode-link[data-mode="ranked"]')
    tap("#rankedFolders .ranked-model-link")
    goes_back("closes a model", "ranked model", "ranked")
    goes_back("Collection goes to the start screen", "ranked", "home")
    tap("#themeButton")
    goes_back("closes the settings", "home settings", "home")
    tap("#themeButton")
    page.evaluate("document.getElementById('themeButton').click()")
    page.wait_for_timeout(500)
    goes_back("with nothing open it leaves at once", "home", "about:blank")
    page.context.close()

    print("Messages")
    page = phone()
    go(page, "swipe")
    before = page.evaluate("state.swipeIndex")
    page.evaluate("toast('A message ' + 'x'.repeat(80), 9000, { label: 'Undo', run() { window.undone = true; } })")

    def touch(selector):
        # Straight on the glass: tap() would wait until the message is gone.
        box = page.locator(selector).bounding_box()
        page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.wait_for_timeout(400)

    touch("#skipButton")
    check("a message leaves the buttons free", page.evaluate("state.swipeIndex") == before + 1)
    touch("#swipeDrawerToggle")
    check("and the bottom row", page.evaluate("state.activeDrawer") == "swipe")
    page.evaluate("state.activeDrawer || toggleDrawer('swipe')")
    page.wait_for_timeout(350)
    box = page.evaluate("[workspaceToast.getBoundingClientRect().bottom, document.querySelector('.drawer.open').getBoundingClientRect().top]")
    check("and the options sheet", box[0] <= box[1], box)
    tap(".toast-action")
    check("its button still works", page.evaluate("window.undone") is True)

    print("Coming back")
    page.evaluate("closeDrawers()")
    for mode in ("beat", "redlight", "dice", "ladder", "spotlight"):
        for kind in ("photos", "videos"):
            page.evaluate("([mode, kind]) => { state.settings[mode + 'Kind'] = kind; state.settings[mode + 'RatingFilter'] = 'all'; invalidateMediaPools(); }", [mode, kind])
            go(page, mode, 200)
            page.evaluate("mode => el(mode + 'HudStart').click()", mode)
            page.wait_for_timeout(900)
            go(page, "home", 200)
            go(page, mode, 900)
            stage = page.evaluate(STAGE)
            check(f"{mode}, {kind}: the picture is back after a look elsewhere", any(entry != "none" for entry in stage), stage)
            page.evaluate("mode => el(mode + 'ToggleButton').click()", mode)
    for mode in ("duel", "rediscover"):
        go(page, mode)
        page.evaluate("mode => { state.settings[mode + 'Kind'] = 'videos'; state.settings[mode + 'RatingFilter'] = 'all'; invalidateMediaPools(); refreshMode(mode); }", mode)
        page.wait_for_timeout(1200)
        page.evaluate(AWAY, True)
        page.wait_for_timeout(250)
        page.evaluate(AWAY, False)
        page.wait_for_timeout(900)
        stage = page.evaluate(STAGE)
        check(f"{mode}: clips play on after another app", "playing" in stage and "paused" not in stage, stage)

    print("Gallery and viewer")
    go(page, "gallery")
    page.evaluate("() => { state.settings.gallerySort = 'random'; renderGallery(true); window.order = state.gallery.items.map(i => i.path).join(); renderGallery(false); }")
    check("Random keeps its order over pages", page.evaluate("window.order === state.gallery.items.map(i => i.path).join()"))
    tap("#galleryGrid .gallery-tile:nth-child(3)")
    shown = page.evaluate("lightboxItem().path")
    page.evaluate("renderGallery(true)")
    tap("#lightboxPass" if page.locator("#lightboxPass").count() else ".lightbox-actions .pass")
    page.wait_for_timeout(300)
    rated = page.evaluate("path => [...state.library.images, ...state.library.videos].find(i => i.path === path).rating", shown)
    check("a rating goes to the file on screen, whatever loads under it", rated == "dislike", rated)
    page.evaluate("() => { closeLightbox(); state.settings.galleryKind = 'videos'; state.gallery.search = 'zzz'; openModeLauncher(); launcherSearch.value = 'photo_0'; searchFiles(); }")
    page.wait_for_timeout(400)
    check("Find files looks through everything", page.evaluate("state.gallery.items.length") > 0)
    page.evaluate("() => { state.gallery.search = 'zzz'; renderGallery(true); }")
    check("a Gallery with nothing says so", page.locator("#galleryPageInfo").is_visible())
    page.evaluate("() => { state.settings.swipeRatingFilter = 'loved'; syncDrawerSummaries(); }")
    check("Show Loved reads as loved", "unrated" not in page.evaluate("swipeSummary.textContent"), page.evaluate("swipeSummary.textContent"))

    print("No connection")
    page.evaluate("() => { state.settings.swipeRatingFilter = 'all'; invalidateMediaPools(); refreshMode('swipe'); }")
    go(page, "swipe")
    count = page.evaluate("state.library.images.length")
    # A picture the browser still has would load without a connection.
    page.context.route("**/media?*", lambda route: route.abort())
    page.context.set_offline(True)
    for _ in range(4):
        page.evaluate("skipDeckItem('swipe')")
        page.wait_for_timeout(500)
    check("healthy photos stay in the library", page.evaluate("state.library.images.length") == count, page.evaluate("state.library.images.length"))
    go(page, "feed", 700)
    page.evaluate("rateFeedItem(state.feed.activeIndex, 'like')")
    page.wait_for_timeout(300)
    check("a Feed rating that did not save says so", "Could not save" in page.evaluate("workspaceToast.textContent"))
    message = page.evaluate("postJson('/api/seen', {}).catch(error => error.message)")
    check("the message is in plain words", message.startswith("Could not reach the server"), message)
    page.context.set_offline(False)
    page.context.unroute("**/media?*")
    page.wait_for_timeout(300)
    check("and the server hid nothing", not library.state.get("brokenPaths"), library.state.get("brokenPaths"))
    broken = library.media_dir / page.evaluate("state.library.images[0].path")
    broken.write_bytes(b"\xff\xd8\xff not a photo")
    page.evaluate("path => { reportBrokenMedia(path); }", broken.relative_to(library.media_dir).as_posix())
    page.wait_for_timeout(500)
    check("a file that really is broken is still hidden", len(library.state.get("brokenPaths")) == 1)
    page.context.close()

    check("no errors on any page", not errors, errors[:5])
    browser.close()
    server.shutdown()

print("\nPASS" if not fails else f"\nFAILED: {fails}")
sys.exit(1 if fails else 0)
