"""Mix: photos and clips as a feed of posts, in headless Chromium on a phone
viewport. Reads the synthetic test library (never the real one); ratings go
to a temporary state file.

Run: python3 tests/browser_mix.py [--media-dir DIR] [--shots DIR]
"""
import argparse
import os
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
parser.add_argument("--shots", type=Path, default=None, help="Folder for screenshots")
args = parser.parse_args()
args.media_dir = synthetic_library.ensure(args.media_dir)
OUT = args.shots
if OUT:
    OUT.mkdir(parents=True, exist_ok=True)
fails = []


def check(name, ok, detail=""):
    print(("  ok   " if ok else "  FAIL ") + name + (f"  [{detail}]" if not ok and detail != "" else ""))
    if not ok:
        fails.append(name)


# Bring a post to the line the feed plays from, and wait for it to be active.
SHOW_POST = """(id) => {
  const node = document.querySelector(`.mix-post[data-post="${id}"]`);
  const root = el('mixScroller');
  root.scrollTop = node.offsetTop - root.offsetTop - 8;
  syncMixActive();
  return mix.activeId;
}"""

with tempfile.TemporaryDirectory() as tmp:
    lib = MediaLibrary(args.media_dir, Path(tmp) / "data" / "state.json")
    srv = AppServer(("127.0.0.1", 0), RequestHandler, lib)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"),
                                     args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        ctx = browser.new_context(viewport={"width": 390, "height": 844}, reduced_motion="reduce", has_touch=True, is_mobile=True)
        pg = ctx.new_page()
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "Failed to load resource" not in m.text and errors.append(m.text))
        pg.goto(url)
        pg.wait_for_function("state.libraryReady")

        # ---- the shell knows Mix ----
        group = pg.evaluate("() => MODE_GROUPS.find((g) => g.modes.includes('mix')).label")
        check("Mix sits in Sort & rate", group == "Sort & rate", group)
        order = pg.evaluate("() => MODE_GROUPS[0].modes")
        check("…right after Feed", order.index("mix") == order.index("feed") + 1, order)
        check("Mix has no number key (keys 1-0 unchanged)", pg.evaluate("() => modeForDigit('3')") == "feed")

        pg.evaluate("() => setMode('mix')")
        pg.wait_for_function("() => document.querySelectorAll('#mixPosts .mix-post').length > 0")
        pg.wait_for_timeout(400)
        posts = pg.evaluate("() => mix.posts.map((p) => p.items.map((i) => i.kind))")
        kinds = {k for post in posts for k in post}
        check(f"first batch mixes photos and clips ({len(posts)} posts)", kinds == {"photo", "video"}, posts)
        check("every post has header, media, buttons, caption",
              pg.evaluate("() => [...document.querySelectorAll('.mix-post')].every((p) => p.querySelector('.mix-head .mix-post-avatar') && p.querySelector('.mix-media') && p.querySelectorAll('.mix-act').length === 3 && p.querySelector('.mix-caption').textContent)"))
        check("header names the model (top folder)",
              pg.evaluate("() => mix.posts.every((p) => p.node.querySelector('.mix-who strong').textContent === p.items[0].folder.split('/')[0])"))
        check("progress note counts files", " of " in pg.inner_text("#mixProgress"), pg.inner_text("#mixProgress"))

        # ---- sets (carousel posts) ----
        found = pg.evaluate("""() => {
          for (let tries = 0; tries < 30; tries += 1) {
            // The checks below also need a photo on its own and a clip.
            if (mix.posts.some((p) => p.items.length > 1) && mix.posts.some((p) => p.items[0].kind === 'video')
              && mix.posts.some((p) => p.items.length === 1 && p.items[0].kind === 'photo')) return true;
            rebuildMix();
          }
          return false;
        }""")
        check("photo sets get dealt", found)
        set_ok = pg.evaluate("""() => mix.posts.filter((p) => p.items.length > 1).every((p) => {
          const names = p.items.map((i) => i.path);
          const sorted = [...names].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
          return p.items.every((i) => i.kind === 'photo' && i.folder === p.items[0].folder) && names.join() === sorted.join();
        })""")
        check("a set is one folder's photos in name order", set_ok)
        sid = pg.evaluate("() => mix.posts.find((p) => p.items.length > 1).id")
        n = pg.evaluate(f"() => mix.posts[{sid}].items.length")
        check("set shows one dot per photo", pg.evaluate(f"() => mix.posts[{sid}].node.querySelectorAll('.mix-dots i').length") == n)
        # text_content: a post still off screen is not drawn, so it has no inner text.
        check("set shows 1/N", pg.text_content(f'.mix-post[data-post="{sid}"] .mix-count') == f"1/{n}")
        check("set post becomes active when on screen", pg.evaluate(SHOW_POST, sid) == sid)
        pg.keyboard.press("ArrowRight")
        pg.wait_for_timeout(300)
        check("→ moves to the next photo in the set", pg.evaluate(f"() => mix.posts[{sid}].slide") == 1)
        check("…and the counter follows", pg.inner_text(f'.mix-post[data-post="{sid}"] .mix-count') == f"2/{n}")
        if OUT:
            pg.screenshot(path=str(OUT / "mix-set.png"))

        # ---- double tap keeps; Love; Pass folds with Undo ----
        pid = pg.evaluate("() => mix.posts.find((p) => p.items.length === 1 && p.items[0].kind === 'photo' && !p.items[0].rating).id")
        pg.evaluate(SHOW_POST, pid)
        path = pg.evaluate(f"() => mix.posts[{pid}].items[0].path")
        pg.dblclick(f'.mix-post[data-post="{pid}"] .mix-media')
        pg.wait_for_timeout(500)
        check("double tap keeps the photo (saved on the server)", lib.state["ratings"].get(path) == "like", lib.state["ratings"].get(path))
        check("heart button lights up", pg.evaluate(f"() => mix.posts[{pid}].node.querySelector('.mix-keep').classList.contains('on')"))
        pg.click(f'.mix-post[data-post="{pid}"] .mix-love')
        pg.wait_for_timeout(400)
        check("Love saves love", lib.state["ratings"].get(path) == "love")
        pg.click(f'.mix-post[data-post="{pid}"] .mix-love')
        pg.wait_for_timeout(400)
        check("tapping Love again takes it back", path not in lib.state["ratings"], lib.state["ratings"].get(path))
        pg.click(f'.mix-post[data-post="{pid}"] .mix-pass')
        pg.wait_for_timeout(400)
        check("Pass saves dislike", lib.state["ratings"].get(path) == "dislike")
        check("Pass folds the post", pg.evaluate(f"() => mix.posts[{pid}].node.classList.contains('is-folded')"))
        pg.click(f'.mix-post[data-post="{pid}"] .mix-folded button')
        pg.wait_for_timeout(400)
        check("Undo brings it back unrated", path not in lib.state["ratings"] and not pg.evaluate(f"() => mix.posts[{pid}].node.classList.contains('is-folded')"))

        # ---- one clip plays, muted ----
        vid = pg.evaluate("() => mix.posts.find((p) => p.items[0].kind === 'video').id")
        pg.evaluate(SHOW_POST, vid)
        pg.wait_for_function(f"() => {{ const v = mix.posts[{vid}].node.querySelector('video'); return v && !v.paused && v.currentTime > 0; }}", timeout=8000)
        state = pg.evaluate("() => [...document.querySelectorAll('#mixPosts video')].map((v) => ({ post: Number(v.closest('.mix-post').dataset.post), paused: v.paused, muted: v.muted }))")
        playing = [v for v in state if not v["paused"]]
        check("only the clip on screen plays", [v["post"] for v in playing] == [vid], state)
        check("it starts muted", all(v["muted"] for v in playing))
        if OUT:
            pg.screenshot(path=str(OUT / "mix-clip.png"))
        pg.click(f'.mix-post[data-post="{vid}"] .mix-sound')
        pg.wait_for_timeout(200)
        check("the speaker turns sound on", pg.evaluate(f"() => !mix.posts[{vid}].node.querySelector('video').muted"))
        pg.click(f'.mix-post[data-post="{vid}"] .mix-sound')
        nxt = pg.evaluate("() => mix.posts.find((p) => p.id > mix.activeId && p.node && !p.node.classList.contains('is-folded')).id")
        pg.keyboard.press("j")
        pg.wait_for_timeout(500)
        pg.evaluate("() => syncMixActive()")
        check("J goes to the next post", pg.evaluate("() => mix.activeId") == nxt, pg.evaluate("() => mix.activeId"))
        check("…and the clip left behind pauses", pg.evaluate(f"() => mix.posts[{vid}].node.querySelector('video').paused"))

        # ---- a long scroll gives media back ----
        pg.evaluate("""async () => {
          const root = el('mixScroller');
          for (let i = 0; i < 40 && (photosLeft() || videosLeft()); i += 1) {
            root.scrollTop = root.scrollHeight;
            await new Promise((r) => setTimeout(r, 120));
          }
        }""")
        pg.wait_for_timeout(500)
        far = pg.evaluate("() => [...document.querySelectorAll('.mix-post')].slice(0, 2).map((p) => [...p.querySelectorAll('img:not(.m-cover), video')].some((m) => m.getAttribute('src')))")
        check("posts far above hold no media", far == [False, False], far)
        total = pg.evaluate("() => mix.total")
        check("the whole library gets dealt, each file once", pg.evaluate("() => mix.used.size") == total and pg.evaluate("() => mix.posts.reduce((n, p) => n + p.items.length, 0)") == total)
        check("the end says caught up", pg.is_visible("#mixEnd") and "caught up" in pg.inner_text("#mixEnd"))

        # ---- Adjust ----
        pg.evaluate("() => toggleDrawer('mix')")
        pg.wait_for_timeout(300)
        pg.click('#mixDrawer [data-setting="mixCarousels"]')
        pg.wait_for_timeout(300)
        check("sets off: every post is one file", pg.evaluate("() => mix.posts.every((p) => p.items.length === 1)"))
        pg.click('#mixDrawer [data-value="videos"]')
        pg.wait_for_timeout(300)
        check("Mix setting saved in state", pg.evaluate("() => state.settings.mixBlend") == "videos" and pg.evaluate("() => state.settings.mixCarousels") is False)
        check("summary reads back the mix", "mostly clips" in pg.inner_text("#mixSummary"), pg.inner_text("#mixSummary"))
        pg.click('#mixRatingFilter [data-rating-filter="liked"]')
        pg.wait_for_timeout(400)
        check("Show: Liked with nothing kept empties the feed", pg.evaluate("() => mix.posts.length") == 0 and "Nothing matches" in pg.inner_text("#mixEnd"))
        pg.click('#mixRatingFilter [data-rating-filter="all"]')
        pg.click("#mixResetSettingsButton")
        pg.wait_for_timeout(300)
        check("Defaults puts sets back on", pg.evaluate("() => state.settings.mixCarousels") is True and pg.evaluate("() => state.settings.mixBlend") == "even")
        pg.evaluate("() => closeDrawers()")
        if OUT:
            pg.screenshot(path=str(OUT / "mix-phone.png"))

        # ---- leaving releases clips ----
        pg.evaluate("() => setMode('swipe')")
        pg.wait_for_timeout(300)
        check("leaving Mix pauses every clip", pg.evaluate("() => [...document.querySelectorAll('#mixPosts video')].every((v) => v.paused)"))
        check("no page errors", not errors, errors[:3])
        browser.close()
    srv.shutdown()

print(f"\n{'FAILED: ' + ', '.join(fails) if fails else 'all passed'}")
sys.exit(1 if fails else 0)
