"""Storage: how much space each model takes, in headless Chromium.

Runs against a temporary copy of the test library, with a photo at the
library root and 30 one-photo models added so the page has more than its
first 25 rows. Sizes the page shows are checked against the files on disk.

Run: python3 tests/browser_storage.py [--media-dir DIR] [--shots DIR]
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
from server import IMAGE_EXTENSIONS, VIDEO_EXTENSIONS, AppServer, MediaLibrary, RequestHandler  # noqa: E402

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


BARS_ALIGNED = """() => { const r = [...document.querySelectorAll('#storageRows .storage-bar')].map(b => b.getBoundingClientRect());
  return r.length > 1 && r.every(x => Math.abs(x.left - r[0].left) < 1 && Math.abs(x.right - r[0].right) < 1); }"""


def on_disk(media):
    """model -> {all, videos, photos: bytes} from the files themselves."""
    sizes = {}
    for path in media.rglob("*"):
        ext = path.suffix.lower()
        if not path.is_file() or ext not in IMAGE_EXTENSIONS | VIDEO_EXTENSIONS or path.stat().st_size == 0:
            continue
        rel = path.relative_to(media)
        model = rel.parts[0] if len(rel.parts) > 1 else ""
        row = sizes.setdefault(model, {"all": 0, "videos": 0, "photos": 0})
        row["all"] += path.stat().st_size
        row["videos" if ext in VIDEO_EXTENSIONS else "photos"] += path.stat().st_size
    return sizes


with tempfile.TemporaryDirectory() as tmp:
    media = Path(tmp) / "media"
    for folder in sorted(p for p in args.media_dir.iterdir() if p.is_dir()):
        shutil.copytree(folder, media / folder.name)
    photo = next(media.glob("bella/*.jpg"))
    shutil.copy(photo, media / "at-the-root.jpg")
    for n in range(30):
        (media / f"zz_extra_{n:02d}").mkdir()
        shutil.copy(photo, media / f"zz_extra_{n:02d}" / "one.jpg")
    lib = MediaLibrary(media, Path(tmp) / "data" / "state.json")
    cat = lib.library_payload()
    # One kept and one passed file in bella, so the kept / passed bytes show.
    bella_photos = sorted(i["path"] for i in cat["images"] if i["path"].startswith("bella/"))
    lib.set_rating(bella_photos[0], "like")
    lib.set_rating(bella_photos[1], "dislike")
    passed_bytes = (media / bella_photos[1]).stat().st_size
    expected = on_disk(media)
    by_size = sorted(expected, key=lambda m: (-expected[m]["all"], m))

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
        fmt = lambda n: pg.evaluate("(n) => storageSize(n)", n)

        # ---- the shell knows Storage ----
        nav = pg.eval_on_selector_all("#workspaceLinks .workspace-link", "els => els.map(e => e.dataset.mode)")
        check("Storage is in the sidebar, last of Your library", nav[nav.index("downloads") + 1] == "storage", nav)
        heading = pg.evaluate("() => { const b = document.querySelector('#workspaceLinks .workspace-link[data-mode=storage]'); "
                              "let n = b.previousElementSibling; while (n && !n.classList.contains('nav-label')) n = n.previousElementSibling; return n?.textContent; }")
        check("under the Your library heading", heading == "Your library", heading)
        card = pg.locator('.home-mode[data-mode="storage"]')
        check("an overview card", card.count() == 1)
        total = sum(row["all"] for row in expected.values())
        check("the card says how much media there is", f"{fmt(total)} of media" in card.inner_text(), card.inner_text())

        pg.click('#workspaceLinks .workspace-link[data-mode="storage"]')
        pg.wait_for_timeout(300)
        check("the button opens Storage", pg.evaluate("() => state.currentMode") == "storage" and pg.is_visible("#storageMode"))
        check("titled Storage, Your library", pg.text_content("#workspaceTitle") == "Storage" and pg.text_content("#workspaceEyebrow") == "Your library")

        # ---- the totals ----
        tiles = pg.eval_on_selector_all("#storageStats .ranked-stat", "els => els.map(e => [e.querySelector('strong').textContent, e.querySelector('span').textContent])")
        values = {label.split(" · ")[0]: value for value, label in tiles}
        check("total tile", values.get("in the library") == fmt(total), tiles)
        check("small sizes in KB, not 0.0 MB", fmt(40_000) == "39 KB" and fmt(5 * 1024 ** 3) == "5.0 GB", (fmt(40_000), fmt(5 * 1024 ** 3)))
        check("videos tile", values.get("videos") == fmt(sum(r["videos"] for r in expected.values())), tiles)
        check("photos tile", values.get("photos") == fmt(sum(r["photos"] for r in expected.values())), tiles)
        check("models tile counts every model and the root", values.get("models") == str(len(expected)), tiles)
        check("passed tile", values.get("passed, still on the drive") == fmt(passed_bytes), tiles)
        check("no free-space tile without a download status", "free on the drive" not in values)

        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(args.shots / "storage-desktop-top.png"))

        # ---- the rows ----
        rows = lambda: pg.eval_on_selector_all("#storageRows .storage-row", """els => els.map(e => ({
            rank: e.querySelector('.ranked-rank').textContent, name: e.querySelector('.ranked-model-link').textContent,
            size: e.querySelector('.storage-size').textContent, meta: e.querySelector('.subtle').textContent,
            split: e.querySelector('.storage-split')?.textContent || '', subs: e.querySelector('.ranked-subs')?.textContent || '',
            bars: [...e.querySelectorAll('.storage-bar i')].map(i => [i.className, parseFloat(i.style.width)]) }))""")
        label = lambda model: model or "Library root"
        shown = rows()
        check("the 25 largest first", len(shown) == 25, len(shown))
        check("largest first, sizes match the drive",
              [(r["name"], r["size"]) for r in shown] == [(label(m), fmt(expected[m]["all"])) for m in by_size[:25]],
              [(r["name"], r["size"]) for r in shown[:6]])
        check("ranks 1..25", [r["rank"] for r in shown] == [str(n) for n in range(1, 26)])
        lead = shown[0]
        check("the largest bar fills the row", abs(sum(w for _c, w in lead["bars"]) - 100) < 0.5, lead["bars"])
        check("bars are videos then photos", [c for c, _w in lead["bars"]] == ["is-video", "is-photo"], lead["bars"])
        bella = next(r for r in shown if r["name"] == "bella")
        check("kept and passed bytes on bella's row", "kept" in bella["meta"] and f"{fmt(passed_bytes)} passed" in bella["meta"], bella["meta"])
        check("videos and photos apart", bella["split"].startswith(f"Videos {fmt(expected['bella']['videos'])} (3)")
              and f"Photos {fmt(expected['bella']['photos'])} (9)" in bella["split"], bella["split"])
        alice = next(r for r in shown if r["name"] == "alice_example")
        check("a model with a sub-folder says which takes most", alice["subs"].startswith("Most space: ")
              and "loose files" in alice["subs"] and "set_1" in alice["subs"], alice["subs"])
        check("one-folder models have no folder line", not bella["subs"])
        check("every bar starts and ends at the same place", pg.evaluate(BARS_ALIGNED))
        check("legend shown when both kinds count", pg.is_visible("#storageLegend"))
        check("says what is not counted", "trash" in pg.inner_text(".storage-scope"))

        more = pg.locator("#storageMore")
        check("Show all, with the count", more.is_visible() and more.inner_text() == f"Show all {len(expected)} models", more.inner_text())
        more.click()
        check("every model after Show all", len(rows()) == len(expected))
        check("bars still line up with the small rows", pg.evaluate(BARS_ALIGNED))
        check("the library root is a row", any(r["name"] == "Library root" for r in rows()))
        check("and back to the 25 largest", more.inner_text() == "Show the 25 largest")
        more.click()
        check("collapsed again", len(rows()) == 25)
        if args.shots:
            args.shots.mkdir(parents=True, exist_ok=True)
            pg.screenshot(path=str(args.shots / "storage-desktop.png"), full_page=False)

        # ---- videos only / photos only ----
        pg.click('#storageKind [data-storage-kind="videos"]')
        shown = rows()
        with_videos = sorted((m for m in expected if expected[m]["videos"]), key=lambda m: (-expected[m]["videos"], m))
        check("Videos: only models with videos, by video size",
              [(r["name"], r["size"]) for r in shown] == [(label(m), fmt(expected[m]["videos"])) for m in with_videos], shown)
        check("Videos: one-colour bars, no split, no legend",
              all([c for c, _w in r["bars"]] == ["is-video"] for r in shown) and not any(r["split"] for r in shown)
              and not pg.is_visible("#storageLegend"))
        check("Videos: share of all videos", "of all videos" in shown[0]["meta"] and " clips" in shown[0]["meta"], shown[0]["meta"])
        pg.click('#storageKind [data-storage-kind="photos"]')
        check("Photos: largest photo model first", rows()[0]["size"] == fmt(max(r["photos"] for r in expected.values())))
        pg.click('#storageKind [data-storage-kind="all"]')

        # ---- A–Z, search ----
        pg.click('#storageSort [data-storage-sort="name"]')
        shown = rows()
        names = [r["name"] for r in shown]
        check("A–Z shows every model, by name", len(shown) == len(expected) and names == sorted(names, key=lambda s: s.lower()), names[:6])
        check("A–Z keeps the size rank", next(r for r in shown if r["name"] == label(by_size[0]))["rank"] == "1")
        check("no Show all in A–Z", not more.is_visible())
        pg.click('#storageSort [data-storage-sort="size"]')
        pg.fill("#storageSearch", "BEL")
        pg.wait_for_timeout(300)
        check("search, any case", [r["name"] for r in rows()] == ["bella"], [r["name"] for r in rows()])
        pg.fill("#storageSearch", "nobody-has-this-name")
        pg.wait_for_timeout(300)
        check("no match says so", pg.is_visible("#storageEmpty") and pg.inner_text("#storageEmpty") == "No model matches.")
        pg.fill("#storageSearch", "")
        pg.wait_for_timeout(300)

        # ---- free space, from the download status ----
        free = pg.evaluate("() => { downloads.status = { target: state.currentMediaDirectory + '/', freeBytes: 123456789 }; renderStorage(); "
                           "return [...document.querySelectorAll('#storageStats .ranked-stat')].map(e => e.textContent); }")
        check("free space when downloads go to this drive", f"{fmt(123456789)}free on the drive" in free, free)
        free = pg.evaluate("() => { downloads.status = { target: '/somewhere/else', freeBytes: 123456789 }; renderStorage(); "
                           "return [...document.querySelectorAll('#storageStats .ranked-stat')].map(e => e.textContent); }")
        check("not when they go to another folder", not any("free on the drive" in t for t in free), free)
        pg.evaluate("() => { downloads.status = null; renderStorage(); }")

        # ---- a file arriving while the page is open ----
        clip = next(media.glob("dana/*.webm"))
        shutil.copy(clip, media / "zz_extra_00" / "new.webm")
        lib.add_new_files([str(media / "zz_extra_00")])
        grown = fmt(expected["zz_extra_00"]["all"] + clip.stat().st_size)
        pg.fill("#storageSearch", "zz_extra_00")
        pg.wait_for_timeout(300)
        try:
            pg.wait_for_function("(want) => document.querySelector('#storageRows .storage-size')?.textContent === want", arg=grown, timeout=15000)
            arrived = True
        except Exception:
            arrived = False
        check("a downloaded file updates the page by itself", arrived, rows()[:1])
        pg.fill("#storageSearch", "")
        pg.wait_for_timeout(300)

        # ---- a name opens the model ----
        pg.click('#storageRows .ranked-model-link >> text="bella"')
        pg.wait_for_timeout(300)
        check("a name opens that model's page", pg.evaluate("() => state.currentMode === 'ranked' && state.ranked.model === 'bella'")
              and pg.is_visible("#rankedModelPage") and pg.inner_text("#modelName") == "bella")

        # ---- phone ----
        phone = browser.new_context(viewport={"width": 320, "height": 568}, reduced_motion="reduce", has_touch=True, is_mobile=True)
        mobile = phone.new_page()
        mobile.on("pageerror", lambda e: errors.append(str(e)))
        mobile.goto(url)
        mobile.wait_for_function("state.libraryReady && state.library.images.length > 0")
        mobile.evaluate("() => setMode('storage')")
        mobile.wait_for_timeout(300)
        wide = mobile.evaluate("() => document.documentElement.scrollWidth > innerWidth + 1")
        clipped = mobile.evaluate("""() => [...document.querySelectorAll('#storageMode .storage-size, #storageMode .segment, #storageSearch')]
            .filter(n => { const r = n.getBoundingClientRect(); return r.right > innerWidth + 1 || r.left < -1; }).length""")
        check("320 px wide: nothing sticks out", not wide and not clipped, (wide, clipped))
        mobile.click("#storageMore")
        check("320 px wide: bars line up", mobile.evaluate(BARS_ALIGNED))
        if args.shots:
            mobile.screenshot(path=str(args.shots / "storage-phone.png"))
            mobile.evaluate("() => document.querySelector('#storageRows').scrollIntoView()")
            mobile.screenshot(path=str(args.shots / "storage-phone-rows.png"))
            mobile.evaluate("() => { state.settings.theme = 'light'; document.body.dataset.theme = 'light'; }")
            mobile.screenshot(path=str(args.shots / "storage-phone-light.png"))

        check("no page errors", not errors, errors)
    srv.shutdown()
print("FAILED:", fails) if fails else print("all passed")
sys.exit(1 if fails else 0)
