"""Full screen and a phone held sideways: nothing lies on anything else.

Every mode that can go full screen, with photos and with clips, with long file
and model names, standing still and running, with notes, timers and an Undo
message showing. In each scene the visible words and buttons are collected and
their boxes compared, and every button is asked whether a finger on it would
really reach it (elementFromPoint). Then the same with the controls faded.

Runs against a temporary copy of the test library.

Run: python3 tests/browser_fullscreen.py [--media-dir DIR] [--shots DIR]
     [--size 412x923] [--mode MODE]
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
parser.add_argument("--shots", type=Path, default=None, help="save a screenshot of every scene here")
parser.add_argument("--size", default=None, help="only this size, e.g. 412x923")
parser.add_argument("--mode", default=None, help="only this mode")
args = parser.parse_args()
args.media_dir = synthetic_library.ensure(args.media_dir)

# A Pixel 9a full screen, upright and sideways, the smallest phone, and a PC.
SIZES = [(412, 923), (923, 412), (360, 640), (640, 360), (1440, 900)]
MODEL = "A very long model name that goes on and on (Official Account)"
NAME = "2026-11-03_a_really_long_file_name_that_must_never_run_over_a_button_1080x1920_original"

LOOK = r"""() => {
  const W = innerWidth, H = innerHeight;
  const opacity = n => { let o = 1; for (; n && n.nodeType === 1; n = n.parentElement) o *= Number(getComputedStyle(n).opacity); return o; };
  const shown = n => { const s = getComputedStyle(n); return s.visibility !== 'hidden' && s.display !== 'none' && n.getClientRects().length > 0 && opacity(n) > 0.15; };
  // What is left of a box once everything around it has cut it off.
  const cut = (box, node) => {
    let { left, top, right, bottom } = box;
    for (let p = node; p && p !== document.body; p = p.parentElement) {
      const s = getComputedStyle(p);
      if (s.overflow !== 'visible') { const r = p.getBoundingClientRect(); left = Math.max(left, r.left); top = Math.max(top, r.top); right = Math.min(right, r.right); bottom = Math.min(bottom, r.bottom); }
      if (s.position === 'fixed') break;
    }
    return { left, top, right, bottom, w: right - left, h: bottom - top };
  };
  const toast = document.getElementById('workspaceToast');
  const name = n => n.id || [n.tagName.toLowerCase(), ...n.classList].join('.');
  const roots = [document.querySelector('.mode-panel.active'), document.querySelector('.topbar'), document.getElementById('workspaceToast')].filter(n => n && !n.hidden);
  // The picture itself is often one big button; words on it are fine.
  const PICTURE = '.duel-side, .sweep-hit, .stake-pad, .mosaic-tile';
  const controls = roots.flatMap(r => [...r.querySelectorAll('button, input, a[href]')])
    .filter(n => !n.closest('.drawer') && !n.matches(PICTURE) && shown(n))
    .map(n => ({ n, name: name(n), box: cut(n.getBoundingClientRect(), n) })).filter(c => c.box.w > 2 && c.box.h > 2);
  // Names for screen readers (1px, clipped away) are not on the screen.
  const words = roots.flatMap(r => [r, ...r.querySelectorAll('*')]).filter(n => !n.closest('.drawer') && !n.closest('svg') && [...n.childNodes].some(c => c.nodeType === 3 && c.textContent.trim()) && shown(n))
    .flatMap(n => { const range = document.createRange(); range.selectNodeContents(n); return [...range.getClientRects()].map(r => ({ n, name: name(n), text: n.textContent.trim().slice(0, 30), box: cut(r, n) })); })
    .filter(t => t.box.w > 3 && t.box.h > 3);
  const meet = (a, b) => Math.min(a.right, b.right) - Math.max(a.left, b.left) > 2 && Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top) > 3;
  const out = new Set();
  const say = (what, a, b) => out.add(`${what}: ${a.name}${a.text ? ` "${a.text}"` : ''} / ${b.name}${b.text ? ` "${b.text}"` : ''}`);
  // Posts scroll away under a message; everything else has to stay clear of it.
  const related = (a, b) => a.contains(b) || b.contains(a) || (toast.contains(a) && !!b.closest('.mix-scroller')) || (toast.contains(b) && !!a.closest('.mix-scroller'));
  // A message has its own ground: words under it for a moment are no mess.
  controls.forEach((a, i) => controls.slice(i + 1).forEach(b => { if (!related(a.n, b.n) && meet(a.box, b.box)) say('button on button', a, b); }));
  words.forEach((a, i) => {
    controls.forEach(b => { if (!related(a.n, b.n) && !toast.contains(b.n) && meet(a.box, b.box)) say('words on button', a, b); });
    words.slice(i + 1).forEach(b => { if (a.n !== b.n && !related(a.n, b.n) && toast.contains(a.n) === toast.contains(b.n) && meet(a.box, b.box)) say('words on words', a, b); });
  });
  // A page that scrolls (Mix) may be cut at its lower edge.
  const scrolls = n => n.closest('.mix-scroller');
  controls.forEach(c => {
    if (c.box.bottom > H + 1 || c.box.right > W + 1 || c.box.left < -1 || c.box.top < -1) { if (!scrolls(c.n)) out.add(`off the screen: ${c.name}`); }
    if (getComputedStyle(c.n).pointerEvents === 'none') return;
    // Half a round button at the edge of a list that scrolls: scroll, then press.
    if (c.n.matches('.sweep-open, .mix-scroller *') && c.box.h < c.n.offsetHeight - 2) return;
    for (const [x, y] of [[0.5, 0.5], [0.2, 0.25], [0.8, 0.25], [0.2, 0.75], [0.8, 0.75]]) {
      const px = c.box.left + c.box.w * x, py = c.box.top + c.box.h * y;
      if (px < 0 || py < 0 || px >= W || py >= H) continue;
      const hit = document.elementFromPoint(px, py);
      if (!hit || !(related(c.n, hit) && toast.contains(hit) || c.n.contains(hit) || hit.contains(c.n) && hit.matches('label'))) { out.add(`cannot be pressed: ${c.name} is under ${hit ? name(hit) : 'nothing'}`); break; }
    }
  });
  const smallest = controls.filter(c => c.n.matches('.deck-button, .tool-button, .stake-do, .transport-seek') && !scrolls(c.n) && c.box.h < 39.5).map(c => `too low to hit: ${c.name} ${Math.round(c.box.h)}px`);
  // Deleting keeps its distance from what does no harm.
  const red = controls.filter(c => c.n.matches('.delete, #survivorBothGo'));
  red.forEach(a => controls.forEach(b => {
    if (a === b || red.includes(b)) return;
    const dx = Math.max(a.box.left - b.box.right, b.box.left - a.box.right, 0), dy = Math.max(a.box.top - b.box.bottom, b.box.top - a.box.bottom, 0);
    if (Math.max(dx, dy) < 15.5) out.add(`too close to delete: ${b.name} ${Math.round(Math.max(dx, dy))}px from ${a.name}`);
  }));
  return { faults: [...out, ...smallest], buttons: controls.length, words: words.length };
}"""

UNDO = "toast('Moved to local trash. This message has a rather long text in it.', 60000, { label: 'Undo', run() {} })"
SHOW = {  # put this kind of file on the Rediscover deck
    "photo": "rediscover.items = rediscover.items.filter(i => i.kind === 'photo' && i.name.startsWith('2026')); rediscover.index = 0; renderRediscover()",
    "video": "rediscover.items = state.library.videos.filter(i => i.name.startsWith('2026')).map(i => ({ ...i, kind: 'video' })); rediscover.index = 0; renderRediscover()",
}


def deck(mode, key):
    return f"setMode('{mode}'); state.{key}Index = state.{key}Items.findIndex(i => i.name.startsWith('2026')); renderDeck('{mode}')"


def danger(kind):
    return f"state.settings.dangerousKind = '{kind}'; setMode('dangerous'); startDangerous(true); dangerous.index = dangerous.items.findIndex(i => i.name.startsWith('2026')); renderDangerous()"


def staged(mode, kind):
    """A long name on a timed stage, whatever the mode picked itself."""
    source = "images" if kind == "photo" else "videos"
    return f"const s = playStageFor('{mode}'), i = state.library.{source}.find(i => i.name.startsWith('2026')); s.show({{ ...i, kind: '{kind}' }})"


def stake(mode, then=""):
    return f"state.settings.stakesLoss = 'bluff'; setMode('{mode}'); const r = stakes['{mode}']; r.item = {{ ...state.library.images.find(i => i.name.startsWith('2026')), kind: 'photo' }}; r.stage.show(r.item); renderStake(r); {then}"


# (mode, scene, what to run, ends without clicking anything)
SCENES = [
    ("swipe", "photo", deck("swipe", "swipe")),
    ("swipe", "undo message", deck("swipe", "swipe") + "; " + UNDO),
    ("toktinder", "clip", deck("toktinder", "toktinder")),
    ("toktinder", "marking, undo message", deck("toktinder", "toktinder") + "; markFromToktinder(); " + UNDO),
    ("rediscover", "photo", "setMode('rediscover')", SHOW["photo"]),
    ("rediscover", "clip", "setMode('rediscover')", SHOW["video"]),
    ("dangerous", "photo", danger("photo")),
    ("dangerous", "clip", danger("video")),
    ("dangerous", "clip, blitz, undo message", danger("video") + "; startBlitz(); " + UNDO),
    ("dangerous", "clip, kept note", danger("video") + "; el('dangerousKeptNote').hidden = false"),
    ("dangerous", "photo, read-only drive", danger("photo") + "; el('dangerousReadOnly').hidden = false; thrill.banked = 2; syncRewardReady()"),
    ("dangerous", "all sorted", danger("photo") + "; dangerous.index = dangerous.items.length; renderDangerous()"),
    ("duel", "photos", "setMode('duel')", "duel.pair = state.library.images.filter(i => i.name.startsWith('2026')).slice(0, 2).map(i => ({ ...i, kind: 'photo' })); renderDuel()"),
    ("duel", "clips, undo message", "setMode('duel')", "duel.pair = state.library.videos.filter(i => i.name.startsWith('2026')).slice(0, 2).map(i => ({ ...i, kind: 'video' })); renderDuel(); " + UNDO),
    ("feed", "clip", "setMode('feed')", "state.feed.items.sort((a, b) => b.name.startsWith('2026') - a.name.startsWith('2026')); state.feed.rendered = 0; controls.feedScroller.replaceChildren(); appendFeedBatch(); activateFeedItem(0, true)"),
    ("mix", "posts", "setMode('mix')"),
    ("mix", "scrolled, undo message", "setMode('mix')", "el('mixScroller').scrollTop = 420; " + UNDO),
    ("mosaic", "wall", "setMode('mosaic')"),
    ("escalation", "running", "setMode('escalation')", "controls.escalationName.textContent = '%s'; controls.escalationFolder.textContent = '%s'" % (NAME, MODEL)),
    ("escalation", "small clips", "state.settings.escalationCorners = 2; setMode('escalation')", "controls.escalationFolder.textContent = '%s'" % MODEL),
    ("session", "start", "setMode('session')"),
    ("session", "running", "setMode('session'); startSession()", "controls.sessionFolder.textContent = '%s'" % MODEL),
    ("session", "hold", "setMode('session'); startSession(); edgeSession()", "controls.sessionFolder.textContent = '%s'" % MODEL),
    ("beat", "start", "setMode('beat')"),
    ("beat", "running", "setMode('beat'); startBeat()", staged("beat", "photo")),
    ("beat", "edge, clip", "setMode('beat'); startBeat()", staged("beat", "video") + "; edgeBeat()"),
    ("redlight", "start", "setMode('redlight')"),
    ("redlight", "running", "setMode('redlight'); startRedlight()", staged("redlight", "video")),
    ("redlight", "edge", "setMode('redlight'); startRedlight()", staged("redlight", "photo") + "; edgeRedlight()"),
    ("dice", "start", "setMode('dice')"),
    ("dice", "a card", "setMode('dice'); startDice()", staged("dice", "photo") + "; drawDiceCard()"),
    ("dice", "hold", "setMode('dice'); startDice()", staged("dice", "video") + "; startDiceHold('Hold still', 40)"),
    ("ladder", "start", "setMode('ladder')"),
    ("ladder", "running", "setMode('ladder'); startLadder()", staged("ladder", "photo")),
    ("spotlight", "start", "setMode('spotlight')"),
    ("spotlight", "running", "setMode('spotlight'); startSpotlight()", staged("spotlight", "video") + "; el('spotlightCue').textContent = '%s'" % MODEL),
    ("highlights", "nothing marked", "setMode('highlights')"),
    ("highlights", "moments", "const v = state.library.videos.filter(i => i.name.startsWith('2026')); v.forEach(i => { marksState.map[i.path] = [[1, 4]]; }); marksState.loaded = true; invalidateMediaPools(); setMode('highlights')"),
    ("dgrid", "tiles", "setMode('dgrid')"),
    ("dgrid", "marked, reward, undo message", "setMode('dgrid')", "markWholePage('dgrid'); thrill.banked = 2; syncRewardReady(); " + UNDO),
    ("dgrid", "read-only drive", "setMode('dgrid')", "el('dgridReadOnly').hidden = false"),
    ("djunk", "tiles", "setMode('djunk')"),
    ("dsimilar", "scan", "setMode('dsimilar')"),
    ("dsimilar", "a set", "setMode('dsimilar')", "similar.sets = [{ items: state.library.images.slice(0, 4).map(i => ({ ...i, kind: 'photo', w: 1080, h: 1920 })) }]; similar.index = 0; similar.built = true; pickSetDefaults(); renderSimilar(); el('dsimilarScan').hidden = true"),
    ("dfolders", "folder", "setMode('dfolders')", "el('dfoldersModel').textContent = '%s'; el('dfoldersName').textContent = 'A folder in this model that has a long name too'" % MODEL),
    ("survivor", "photos", "setMode('survivor')", "survivor.pair = state.library.images.filter(i => i.name.startsWith('2026')).slice(0, 2).map(i => ({ ...i, kind: 'photo' })); renderSurvivor()"),
    ("survivor", "done", "setMode('survivor')", "survivor.arena = survivor.arena.slice(0, survivor.target); renderSurvivor()"),
    ("grip", "before", stake("grip")),
    ("grip", "ready", stake("grip", "startStake(r)")),
    ("grip", "holding", stake("grip", "startStake(r); setStakePhase(r, 'on')")),
    ("grip", "rest", stake("grip", "startStake(r); r.held = 30; setStakePhase(r, 'rest')")),
    ("grip", "lost", stake("grip", "startStake(r); stakeLose(r)")),
    ("fuse", "before", stake("fuse")),
    ("fuse", "ready", stake("fuse", "startStake(r)")),
    ("fuse", "burning", stake("fuse", "startStake(r); setStakePhase(r, 'on')")),
    ("fuse", "rest", stake("fuse", "startStake(r); r.burn = 20; bankFuse(r)")),
    ("fuse", "won", stake("fuse", "startStake(r); cleanupKeep = async () => {}; stakeWin(r)")),
    ("verdict", "before", stake("verdict")),
    ("verdict", "running", stake("verdict", "startStake(r)")),
    ("verdict", "rest", stake("verdict", "startStake(r); r.since = 50; edgeVerdict(r)")),
    ("verdict", "verdict", stake("verdict", "startStake(r); setStakePhase(r, 'reveal')")),
    ("verdict", "lost", stake("verdict", "startStake(r); stakeLose(r)")),
]

RESET = """() => {
  el('workspaceToast').hidden = true;
  if (blitz.running) endBlitz(true);
  el('workspaceToast').hidden = true;
  Object.values(stakes).forEach(r => { if (stakeRunning(r)) endStake(r, 'idle'); r.phase = 'idle'; });
  ['dangerousReadOnly', 'dangerousKeptNote', 'dgridReadOnly'].forEach(id => { el(id).hidden = true; });
  thrill.banked = 0; syncRewardReady(); cancelPendingMark(); state.settings.escalationCorners = 0;
  setMode('home');
}"""

faults = []
seen = 0
with tempfile.TemporaryDirectory(prefix="heaven-fullscreen-") as tmp:
    media = Path(tmp) / "library"
    shutil.copytree(args.media_dir, media)
    # The same files again under names as long as they come.
    (media / MODEL).mkdir()
    first = sorted(p for p in media.iterdir() if p.is_dir() and p.name != MODEL)[0]
    for source in sorted(first.iterdir()):
        if source.is_file():
            shutil.copy(source, media / MODEL / f"{NAME}_{source.name}")
    library = MediaLibrary(media, Path(tmp) / "data" / "state.json")
    server = AppServer(("127.0.0.1", 0), RequestHandler, library)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE"), args=["--no-sandbox", "--autoplay-policy=no-user-gesture-required"])
        for width, height in SIZES:
            if args.size and args.size != f"{width}x{height}":
                continue
            context = browser.new_context(viewport={"width": width, "height": height}, is_mobile=width < 1000, has_touch=width < 1000, reduced_motion="reduce")
            page = context.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("dialog", lambda dialog: dialog.accept())
            # The real thing would resize the page; the size here is already that of a full screen.
            page.add_init_script("Element.prototype.requestFullscreen = () => Promise.resolve();")
            page.goto(f"http://127.0.0.1:{server.server_port}")
            page.wait_for_function("state.libraryReady && state.library.images.length > 0")
            # Something liked and loved, so every mode has files. Only in this page.
            page.evaluate("() => { state.library.images.concat(state.library.videos).forEach((item, n) => { if (item.name.startsWith('2026') || n % 3 === 0) item.rating = n % 2 ? 'love' : 'like'; }); state.settings.stakesPool = 'liked'; state.settings.rewardAuto = false; state.settings.swipeRatingFilter = 'all'; invalidateMediaPools(); }")
            # Sideways a phone gets the same layout without the full screen button,
            # with the names showing and the mode menu among the tools.
            sideways = height < 500
            for full, (mode, scene, setup, *more) in [(full, item) for full in ((True, False) if sideways else (True,)) for item in SCENES]:
                if args.mode and args.mode != mode:
                    continue
                label = f"{width}x{height} {mode}, {scene}{'' if full else ', held sideways'}"
                try:
                    page.evaluate("() => { %s }" % setup)
                    page.wait_for_timeout(250)
                    for code in more:
                        page.evaluate("() => { %s }" % code)
                    page.evaluate("(full) => setFocusMode(full)", full)
                    page.wait_for_timeout(350)
                    if not page.evaluate("document.body.classList.contains('immersive')"):
                        faults.append(f"{label}: this is not the full screen layout")
                    for idle in (False, True):
                        page.evaluate("(idle) => { wakeIdle(); clearTimeout(idleTimer); document.body.classList.toggle('idle', idle); }", idle)
                        page.wait_for_timeout(60)
                        found = page.evaluate(LOOK)
                        seen += 1
                        if args.shots and not idle:
                            args.shots.mkdir(parents=True, exist_ok=True)
                            page.screenshot(path=str(args.shots / f"{width}x{height}{'' if full else 'side'}-{mode}-{scene.replace(' ', '_').replace(',', '')}.png"))
                        if not found["words"] and not found["buttons"] and not idle:
                            faults.append(f"{label}: nothing on screen")
                        faults += [f"{label}{' (faded)' if idle else ''}: {fault}" for fault in found["faults"]]
                except Exception as error:  # a scene that cannot be set up is a fault of its own
                    faults.append(f"{label}: {str(error).splitlines()[0]}")
                page.evaluate("setFocusMode(false)")
                page.evaluate(RESET)
            covered = {scene[0] for scene in SCENES}
            missing = [mode for mode in page.evaluate("FOCUS_MODES") if mode not in covered]
            if missing:
                faults.append(f"no scene for {missing}")
            context.close()
        browser.close()
    server.shutdown()

faults += [f"page error: {error}" for error in dict.fromkeys(errors)]
for fault in faults:
    print("  FAIL " + fault)
print(f"{seen} scenes looked at, " + ("nothing overlaps" if not faults else f"{len(faults)} faults"))
sys.exit(1 if faults else 0)
