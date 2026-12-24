"""Browser checks for Mix's Stories row and viewer (48-mixstories.js) on a
phone-sized touch screen. Fake catalog only: /media answers with generated
PNGs, one short WebM made here for the clip, and garbage for a broken clip;
/api/rating and /api/broken are answered by the test, so nothing on any
drive is touched.

Run: python3 tests/browser_mixstories.py [screenshot dir]
Needs Playwright (and its ffmpeg, for the clip). BROWSER_EXECUTABLE selects
a Chromium binary."""
import base64
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="heaven-mixstories-shots-"))
SHOTS.mkdir(exist_ok=True)
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP / "tests"))
from playwright.sync_api import sync_playwright  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402
import synthetic_library  # noqa: E402

passed = []


def check(label, condition, detail=""):
    if not condition:
        print("FAIL", label, detail)
        raise SystemExit(1)
    passed.append(label)
    print("ok  ", label)


def png(path):
    digest = hashlib.md5(path.encode()).digest()
    w, h = 64, 96
    rows = b""
    for y in range(h):
        rows += b"\x00" + bytes([digest[0], (digest[1] + y * 3) % 256, digest[2]]) * w
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def make_clip(browser, target):
    """A 2-second VP8 clip, drawn by the browser and encoded by Playwright's ffmpeg."""
    page = browser.new_page()
    frames = page.evaluate(synthetic_library.DRAW, {"seed": 7, "w": 160, "h": 240, "type": "image/jpeg", "label": "clip", "frames": 20})
    page.close()
    subprocess.run(
        [synthetic_library._ffmpeg(), "-loglevel", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-framerate", "10", "-i", "pipe:0",
         "-c:v", "libvpx", "-b:v", "200k", "-pix_fmt", "yuv420p", str(target)],
        input=b"".join(base64.b64decode(f) for f in frames), check=True,
    )
    return target.read_bytes()


NOW = int(time.time())
images, videos = [], []
# Alpha: 12 photos; its story is the newest 10 (a02..a11), a02/a03 seen.
for i in range(12):
    images.append({"path": f"Alpha/a{i:02d}.jpg", "folder": "Alpha", "size": 1000, "mtime": NOW - 86400 * 3 + i})
# Beta: newest model; photo, a good clip, a broken clip, photo.
images.append({"path": "Beta/Twitter/b0.jpg", "folder": "Beta/Twitter", "size": 1000, "mtime": NOW - 400})
videos.append({"path": "Beta/Twitter/bclip.webm", "folder": "Beta/Twitter", "size": 1000, "mtime": NOW - 300})
videos.append({"path": "Beta/Twitter/bbad.mp4", "folder": "Beta/Twitter", "size": 1000, "mtime": NOW - 200})
images.append({"path": "Beta/b3.jpg", "folder": "Beta", "size": 1000, "mtime": NOW - 100})
# Delta: one unseen photo; Gamma: two seen photos, older than Delta.
images.append({"path": "Delta Rose/d0.jpg", "folder": "Delta Rose", "size": 1000, "mtime": NOW - 86400 * 10})
images.append({"path": "Gamma/g0.jpg", "folder": "Gamma", "size": 1000, "mtime": NOW - 86400 * 20})
images.append({"path": "Gamma/g1.jpg", "folder": "Gamma", "size": 1000, "mtime": NOW - 86400 * 20 + 1})
# 34 filler models, all seen and older still: the row stops at 30.
for i in range(34):
    images.append({"path": f"Filler{i:02d}/f.jpg", "folder": f"Filler{i:02d}", "size": 1000, "mtime": NOW - 86400 * 40 - i})
# A file in the library root belongs to no model.
images.append({"path": "loose.jpg", "folder": "", "size": 1000, "mtime": NOW})
SEEN = ["Alpha/a02.jpg", "Alpha/a03.jpg", "Gamma/g0.jpg", "Gamma/g1.jpg"] + [f"Filler{i:02d}/f.jpg" for i in range(34)]

POOL_JS = "() => [...state.library.images.map(i => ({ ...i, kind: 'photo' })), ...state.library.videos.map(v => ({ ...v, kind: 'video' }))]"
RENDER_JS = f"() => renderMixStories(document.getElementById('mixStories'), ({POOL_JS})())"

with tempfile.TemporaryDirectory(prefix="heaven-mixstories-") as tmp:
    tmp = Path(tmp)
    (tmp / "library").mkdir()
    lib = MediaLibrary(tmp / "library", tmp / "data" / "state.json")
    lib.catalog = {"images": images, "videos": videos, "updatedAt": "x"}
    lib.seen = {path: NOW - 3600 for path in SEEN}
    server = AppServer(("127.0.0.1", 0), RequestHandler, lib)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"

    ratings, broken = [], []
    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE") or None)
        clip = make_clip(browser, tmp / "clip.webm")

        def route_media(route):
            path = parse_qs(urlparse(route.request.url).query)["path"][0]
            if path.endswith(".webm"):
                route.fulfill(status=200, content_type="video/webm", body=clip)
            elif path.endswith(".mp4"):
                route.fulfill(status=200, content_type="video/mp4", body=b"not a video at all" * 64)
            else:
                route.fulfill(status=200, content_type="image/png", body=png(path))

        def route_rating(route):
            ratings.append(json.loads(route.request.post_data))
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))

        def route_broken(route):
            broken.append(json.loads(route.request.post_data)["path"])
            route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True}))

        context = browser.new_context(viewport={"width": 412, "height": 860}, device_scale_factor=2, has_touch=True, is_mobile=True)
        page = context.new_page()
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.route("**/media?*", route_media)
        page.route("**/api/rating", route_rating)
        page.route("**/api/broken", route_broken)
        # These files exist only in this page, so the server cannot keep their covers.
        page.route("**/api/thumb*", lambda r: r.fulfill(status=200, body="{}") if r.request.method == "POST" else r.continue_())
        cdp = context.new_cdp_session(page)

        def touch(points):
            cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [points[0]]})
            for point in points[1:]:
                cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [point]})
                page.wait_for_timeout(16)
            cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})

        def stage_point(fx, fy=0.5):
            box = page.locator(".mix-story-stage").bounding_box()
            return {"x": box["x"] + box["width"] * fx, "y": box["y"] + box["height"] * fy}

        def tap_stage(fx):
            touch([stage_point(fx)])
            page.wait_for_timeout(60)

        def swipe(dx, dy):
            start = stage_point(0.5, 0.4)
            touch([{"x": start["x"] + dx * step / 15, "y": start["y"] + dy * step / 15} for step in range(16)])
            page.wait_for_timeout(80)

        def tap_bubble(name):
            box = page.locator(f'.mix-bubble[data-model="{name}"]').bounding_box()
            touch([{"x": box["x"] + box["width"] / 2, "y": box["y"] + 30}])
            page.wait_for_selector("#mixStory:not([hidden])")

        def now_showing():
            return page.evaluate("() => ({ model: currentStoryModel()?.name, index: stories.fileIndex, path: currentStoryItem()?.path, open: mixStoryOpen() })")

        def bars():
            return page.evaluate("() => [...document.querySelectorAll('.mix-story-bar > i')].map(i => new DOMMatrix(getComputedStyle(i).transform).a)")

        page.goto(url)
        page.wait_for_function("() => state.libraryReady && state.library.images.length > 0")
        page.evaluate("() => { state.audioUnlocked = false; setMode('mix'); }")
        page.wait_for_selector("#mixMode.active")

        # ---- the row ----
        page.evaluate("() => renderMixStories(document.getElementById('mixStories'), [])")
        check("Row hides with no models", page.is_hidden("#mixStories"))
        page.evaluate("() => renderMixStories(document.getElementById('mixStories'), [{ path: 'loose.jpg', folder: '', mtime: 1, kind: 'photo' }])")
        check("Root files make no bubble", page.is_hidden("#mixStories"))
        page.evaluate(RENDER_JS)
        page.wait_for_function("() => seenState.loaded")
        page.evaluate(RENDER_JS)
        row = page.eval_on_selector_all(".mix-bubble", "bs => bs.map(b => [b.dataset.model, b.dataset.unseen])")
        check("Row is visible", page.is_visible("#mixStories"))
        check("Unseen models first, newest first", [m for m, _ in row[:4]] == ["Beta", "Alpha", "Delta Rose", "Gamma"], row[:5])
        check("Rings: unseen, unseen, unseen, then seen", [u for _, u in row[:4]] == ["true", "true", "true", "false"], row[:4])
        check("At most 30 bubbles", len(row) == 30, len(row))
        check("Avatars are initials, with a small stored cover on top, never the file itself",
              page.eval_on_selector_all("#mixStories img", "is => is.every(i => i.classList.contains('m-cover') && !(i.getAttribute('src') || '').includes('/media?'))")
              and page.text_content('.mix-bubble[data-model="Delta Rose"] .mix-avatar') == "DR"
              and page.text_content('.mix-bubble[data-model="Alpha"] .mix-avatar') == "AL")
        ring = page.eval_on_selector_all(".mix-bubble-ring", "rs => rs.slice(0, 4).map(r => getComputedStyle(r).backgroundImage)")
        check("Unseen ring is a gradient, seen ring is not", "gradient" in ring[0] and ring[3] == "none", ring)
        tap_size = page.eval_on_selector(".mix-bubble", "b => [b.offsetWidth, b.offsetHeight]")
        check("Bubbles are at least 44 px", min(tap_size) >= 44, tap_size)
        rebuilt = page.evaluate(f"() => {{ const first = document.querySelector('.mix-bubble'); ({RENDER_JS})(); return document.querySelector('.mix-bubble') === first; }}")
        check("Rendering again with nothing new keeps the row as it is", rebuilt)
        overflow = page.eval_on_selector("#mixStories", "r => [getComputedStyle(r).overflowX, getComputedStyle(r).overscrollBehaviorX, r.scrollWidth > r.clientWidth]")
        check("Row scrolls sideways and contains its overscroll", overflow == ["auto", "contain", True], overflow)
        for theme in ("dark", "velvet", "light"):
            page.evaluate(f"() => {{ state.settings.theme = '{theme}'; applyTheme(); }}")
            page.screenshot(path=str(SHOTS / f"row-{theme}.png"), clip={"x": 0, "y": 0, "width": 412, "height": 360})
        page.evaluate("() => { state.settings.theme = 'dark'; applyTheme(); }")

        # ---- open Alpha: starts at the first unseen of its 10 newest ----
        tap_bubble("Alpha")
        shown = now_showing()
        check("Tapping a bubble opens the viewer", shown["open"] and shown["model"] == "Alpha")
        rect = page.eval_on_selector("#mixStory", "e => { const r = e.getBoundingClientRect(); return [r.x, r.y, r.width, r.height, getComputedStyle(e).position]; }")
        check("Viewer covers the screen", rect == [0, 0, 412, 860, "fixed"], rect)
        check("One bar per file (10)", page.locator(".mix-story-bar").count() == 10)
        check("Starts at the first unseen file", shown["path"] == "Alpha/a04.jpg" and shown["index"] == 2, shown)
        check("Header: name and age", page.text_content(".mix-story-name") == "Alpha" and "days ago" in page.text_content(".mix-story-when"))
        page.wait_for_function("() => stories.ready")
        page.wait_for_timeout(1500)
        b = bars()
        check("Earlier bars full, current filling, later empty", b[0] == 1 and b[1] == 1 and 0.1 < b[2] < 0.7 and b[3] == 0, b)
        check("The file shown is marked seen", page.evaluate("() => seenAt('Alpha/a04.jpg') > 0"))
        page.screenshot(path=str(SHOTS / "viewer-photo.png"))

        # ---- tap right / left, keys ----
        tap_stage(0.8)
        check("Tap on the right: next file", now_showing()["path"] == "Alpha/a05.jpg")
        tap_stage(0.15)
        check("Tap on the left: previous file", now_showing()["path"] == "Alpha/a04.jpg")
        page.keyboard.press("ArrowRight")
        check("ArrowRight: next", now_showing()["path"] == "Alpha/a05.jpg")
        page.keyboard.press("ArrowLeft")
        check("ArrowLeft: previous", now_showing()["path"] == "Alpha/a04.jpg")

        # ---- hold pauses; it is not a tap ----
        page.wait_for_function("() => stories.ready")
        point = stage_point(0.8)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
        page.wait_for_timeout(450)
        held = page.evaluate("() => [stories.held, stories.elapsed, document.getElementById('mixStory').classList.contains('is-held')]")
        page.wait_for_timeout(700)
        later = page.evaluate("() => stories.elapsed")
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_timeout(100)
        check("Holding pauses the story", held[0] and held[2] and later == held[1], [held, later])
        check("Letting go resumes and does not move on", now_showing()["path"] == "Alpha/a04.jpg" and not page.evaluate("() => stories.held"))

        # ---- Space pauses ----
        page.keyboard.press(" ")
        before = page.evaluate("() => stories.elapsed")
        page.wait_for_timeout(500)
        check("Space pauses (badge shown, time stands)", page.is_visible(".mix-story-paused") and page.evaluate("() => stories.elapsed") == before)
        page.keyboard.press(" ")
        check("Space again resumes", page.is_hidden(".mix-story-paused"))

        # ---- rating ----
        page.keyboard.press("ArrowUp")
        page.wait_for_function("() => document.querySelector('.mix-story-rate[data-rating=like]').getAttribute('aria-pressed') === 'true'")
        check("Keep (↑) saves the rating through /api/rating", ratings[-1] == {"path": "Alpha/a04.jpg", "rating": "like"}, ratings)
        check("…and shows a heart burst", page.evaluate("() => document.querySelector('.mix-story-burst').classList.contains('is-on')"))
        check("…and the library knows", page.evaluate("() => state.library.images.find(i => i.path === 'Alpha/a04.jpg').rating") == "like")
        page.locator('.mix-story-rate[data-rating="love"]').tap()
        page.wait_for_function("() => document.querySelector('.mix-story-rate[data-rating=love]').getAttribute('aria-pressed') === 'true'")
        check("Love button rates love; Keep no longer marked", ratings[-1]["rating"] == "love"
              and page.get_attribute('.mix-story-rate[data-rating="like"]', "aria-pressed") == "false")
        page.keyboard.press("x")
        page.wait_for_function("() => currentStoryItem().path === 'Alpha/a05.jpg'")
        check("X passes and moves on (Keep and Love stay)", ratings[-1] == {"path": "Alpha/a04.jpg", "rating": "dislike"}, ratings[-1])
        sizes = page.eval_on_selector_all(".mix-story-rate, .mix-story-close", "bs => bs.map(b => Math.min(b.offsetWidth, b.offsetHeight))")
        check("Viewer buttons are at least 44 px", min(sizes) >= 44, sizes)
        page.screenshot(path=str(SHOTS / "viewer-rated.png"))

        # ---- a photo moves on by itself after 5 s ----
        page.wait_for_function("() => currentStoryItem().path === 'Alpha/a06.jpg'", timeout=7000)
        check("A photo moves on by itself after 5 s", True)

        # ---- swipe sideways: next / previous model ----
        swipe(-160, 0)
        check("Swipe left: next model", now_showing()["model"] == "Delta Rose")
        check("…its bars and avatar change", page.locator(".mix-story-bar").count() == 1 and page.text_content(".mix-story-avatar") == "DR")
        swipe(160, 0)
        shown = now_showing()
        check("Swipe right: previous model, at its first unseen", shown["model"] == "Alpha" and shown["path"] == "Alpha/a07.jpg", shown)

        # ---- Escape closes; rings update ----
        page.keyboard.press("Escape")
        check("Escape closes", page.is_hidden("#mixStory") and not page.evaluate("() => mixStoryOpen()"))
        row = page.eval_on_selector_all(".mix-bubble", "bs => bs.slice(0, 5).map(b => [b.dataset.model, b.dataset.unseen])")
        check("Rings update: Delta Rose was seen", ["Delta Rose", "false"] in row and row[:2] == [["Beta", "true"], ["Alpha", "true"]], row)
        check("Focus goes back to the bubble", page.evaluate("() => document.activeElement?.dataset?.model") == "Alpha")

        # ---- Beta: a clip, a broken clip ----
        # Mix's volume (47-mix.js owns the setting; set here so this test
        # does not depend on the server knowing it yet).
        page.evaluate("() => { state.settings.mixVolume = 0.45; }")
        tap_bubble("Beta")
        check("Beta starts at its oldest of the newest", now_showing()["path"] == "Beta/Twitter/b0.jpg")
        page.keyboard.press("ArrowRight")
        page.wait_for_function("() => { const v = document.querySelector('#mixStory video'); return v.currentTime > 0.4 && !v.paused; }", timeout=8000)
        clip_state = page.evaluate("() => { const v = document.querySelector('#mixStory video'); return { muted: v.muted, volume: v.volume, photo: document.querySelector('.mix-story-photo').hidden, player: !!playerFor(v) }; }")
        check("A clip plays through the shared player, muted until sound is unlocked", clip_state["muted"] and clip_state["photo"] and clip_state["player"], clip_state)
        check("Clip volume is Mix's volume", abs(clip_state["volume"] - 0.45) < 0.01, clip_state)
        b = bars()
        check("The clip's bar follows its time", 0.1 < b[1] < 1, b)
        page.screenshot(path=str(SHOTS / "viewer-clip.png"))
        point = stage_point(0.8)
        cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [point]})
        page.wait_for_timeout(400)
        check("Holding pauses the clip", page.evaluate("() => document.querySelector('#mixStory video').paused"))
        cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        page.wait_for_function("() => !document.querySelector('#mixStory video').paused")
        check("…and letting go plays it again", True)
        page.wait_for_function("() => currentStoryItem().path !== 'Beta/Twitter/bclip.webm'", timeout=6000)
        page.wait_for_function("() => currentStoryItem().path === 'Beta/b3.jpg'", timeout=6000)
        check("At the clip's end the broken clip is skipped and dropped", broken == ["Beta/Twitter/bbad.mp4"] and page.locator(".mix-story-bar").count() == 3, [broken, now_showing()])
        page.keyboard.press("ArrowRight")
        shown = now_showing()
        check("After a model's last file: the next model with an unseen ring", shown["model"] == "Alpha" and shown["path"] == "Alpha/a08.jpg", shown)

        # ---- swipe down closes and releases the clip ----
        swipe(0, 220)
        check("Swipe down closes", not page.evaluate("() => mixStoryOpen()"))
        check("Closing releases the clip", page.evaluate("() => !document.querySelector('#mixStory video').getAttribute('src')"))
        check("Watch time is closed off", page.evaluate("() => !watchState.open.has('mixstory')"))

        # ---- leaving the mode closes it ----
        # Chromium takes a tap right after a fling as "stop the fling" and
        # sends no click; a person does not tap again that fast.
        page.wait_for_timeout(600)
        tap_bubble("Gamma")
        check("Seen model starts from its first file", now_showing()["path"] == "Gamma/g0.jpg")
        page.evaluate("() => setMode('gallery')")
        check("Leaving the mode closes the story", not page.evaluate("() => mixStoryOpen()") and page.is_hidden("#mixStory"))

        check("No console errors", not errors, errors)
        browser.close()

print(f"{len(passed)} checks passed; screenshots in {SHOTS}")
