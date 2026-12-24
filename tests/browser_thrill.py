"""Browser checks for Survivor and the Dangerous payoff (burn/shred, streak,
rewards, toy). Fake catalog only: no media files exist, /media is answered
with a generated flat-colour PNG, and every trash/restore call is answered by
the test itself, so nothing on any drive is touched.

Run: python3 tests/browser_thrill.py [screenshot dir]
Needs Playwright and websockets. BROWSER_EXECUTABLE selects a Chromium binary."""
import hashlib
import json
import os
import struct
import sys
import tempfile
import threading
import zlib
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
SHOTS = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp(prefix="heaven-thrill-shots-"))
SHOTS.mkdir(exist_ok=True)
sys.path.insert(0, str(APP))
from playwright.sync_api import sync_playwright  # noqa: E402
from server import AppServer, MediaLibrary, RequestHandler  # noqa: E402
from websockets.sync.server import serve as ws_serve  # noqa: E402

passed = []


# Counts what a delete must not do any more: start audio, buzz, or draw a
# canvas over the page.
WATCH_NOISE = """() => {
  window.noise = { audio: 0, buzz: 0, canvas: 0 };
  const Real = window.AudioContext;
  window.AudioContext = class extends Real { constructor(...a) { super(...a); window.noise.audio += 1; } };
  navigator.vibrate = () => { window.noise.buzz += 1; return true; };
  new MutationObserver((records) => records.forEach((r) => r.addedNodes.forEach((n) => {
    if (n.nodeType === 1 && (n.matches('canvas:not(.m-glow)') || n.querySelector('canvas:not(.m-glow)'))) window.noise.canvas += 1;
  }))).observe(document, { childList: true, subtree: true });
}"""
QUIET_STATE = "() => window.noise"


def quiet_delete(page):
    return page.evaluate("() => !noise.audio && !noise.buzz && !noise.canvas")


def check(label, condition, detail=""):
    if not condition:
        print("FAIL", label, detail)
        raise SystemExit(1)
    passed.append(label)
    print("ok  ", label)


def png(path):
    digest = hashlib.md5(path.encode()).digest()
    w, h = 64, 48
    rows = b""
    for y in range(h):
        rows += b"\x00" + bytes([digest[0], (digest[1] + y * 3) % 256, digest[2]]) * w
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


# ---- a fake Intiface server: records every ScalarCmd level ----
toy_levels = []


def intiface(ws):
    for raw in ws:
        for message in json.loads(raw):
            kind, body = next(iter(message.items()))
            if kind == "RequestServerInfo":
                ws.send(json.dumps([{"ServerInfo": {"Id": body["Id"], "ServerName": "fake", "MessageVersion": 3, "MaxPingTime": 0}}]))
            elif kind == "RequestDeviceList":
                ws.send(json.dumps([{"DeviceList": {"Id": body["Id"], "Devices": [{"DeviceIndex": 0, "DeviceName": "Fake toy", "DeviceMessages": {"ScalarCmd": [{"ActuatorType": "Vibrate"}]}}]}}]))
            elif kind == "ScalarCmd":
                toy_levels.append(body["Scalars"][0]["Scalar"])
                ws.send(json.dumps([{"Ok": {"Id": body["Id"]}}]))
            elif kind == "StopAllDevices":
                toy_levels.append(0)
                ws.send(json.dumps([{"Ok": {"Id": body["Id"]}}]))
            else:
                ws.send(json.dumps([{"Ok": {"Id": body.get("Id", 0)}}]))


ws_server = ws_serve(intiface, "127.0.0.1", 0)
threading.Thread(target=ws_server.serve_forever, daemon=True).start()
ws_port = ws_server.socket.getsockname()[1]

with tempfile.TemporaryDirectory(prefix="heaven-thrill-") as tmp:
    tmp = Path(tmp)
    (tmp / "library").mkdir()
    lib = MediaLibrary(tmp / "library", tmp / "data" / "state.json")
    images = []
    MB = 1024 * 1024
    # Big model: 12 photos of 100 MB; small model: 6 photos; a subfolder.
    for i in range(12):
        images.append({"path": f"Alpha/a{i:02d}.jpg", "folder": "Alpha", "size": 100 * MB, "mtime": 1000 + i})
    for i in range(4):
        images.append({"path": f"Alpha/Loose Files (Bunkr)/l{i}.jpg", "folder": "Alpha/Loose Files (Bunkr)", "size": 50 * MB, "mtime": 900 + i})
    for i in range(6):
        images.append({"path": f"Beta/b{i}.jpg", "folder": "Beta", "size": 10 * MB, "mtime": 800 + i})
    images.append({"path": "Gamma/loved.jpg", "folder": "Gamma", "size": 1 * MB, "mtime": 1, "rating": "love"})
    images.append({"path": "Gamma/loved2.jpg", "folder": "Gamma", "size": 1 * MB, "mtime": 2, "rating": "love"})
    lib.state["ratings"]["Gamma/loved.jpg"] = "love"
    lib.state["ratings"]["Gamma/loved2.jpg"] = "love"
    lib.catalog = {"images": images, "videos": [], "updatedAt": "x"}
    by_path = {item["path"]: item for item in images}
    server = AppServer(("127.0.0.1", 0), RequestHandler, lib)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"

    trashed = []      # every path the page asked to trash
    restored = []
    tokens = {}

    def route_media(route):
        from urllib.parse import urlparse, parse_qs
        path = parse_qs(urlparse(route.request.url).query)["path"][0]
        route.fulfill(status=200, content_type="image/png", body=png(path))

    # The stand-in keeps the server's catalog true, as the real trash does:
    # the page polls every 5 s and would otherwise bring the files back.
    def moved(path, back, stamp):
        kept = [item for item in lib.catalog["images"] if item["path"] != path]
        lib.catalog = {**lib.catalog, "images": kept + ([by_path[path]] if back else []), "updatedAt": stamp}

    def route_trash_many(route):
        body = json.loads(route.request.post_data)
        out = []
        for path in body["paths"]:
            token = f"t{len(tokens)}"
            tokens[token] = path
            trashed.append(path)
            out.append({"path": path, "token": token})
            moved(path, False, f"u{len(trashed)}")
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "trashed": out, "failed": [], "updatedAt": f"u{len(trashed)}"}))

    def route_trash(route):
        body = json.loads(route.request.post_data)
        token = f"t{len(tokens)}"
        tokens[token] = body["path"]
        trashed.append(body["path"])
        moved(body["path"], False, f"u{len(trashed)}")
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "token": token, "path": body["path"], "updatedAt": f"u{len(trashed)}"}))

    def route_restore_many(route):
        body = json.loads(route.request.post_data)
        items = []
        for token in body["tokens"]:
            path = tokens[token]
            restored.append(path)
            moved(path, True, f"r{len(restored)}")
            items.append({**by_path[path], "kind": "image"})
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "items": items, "failed": [], "updatedAt": f"r{len(restored)}"}))

    def route_restore(route):
        body = json.loads(route.request.post_data)
        path = tokens[body["token"]]
        restored.append(path)
        moved(path, True, f"r{len(restored)}")
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok": True, "path": path, "item": {**by_path[path], "kind": "image"}, "updatedAt": f"r{len(restored)}"}))

    errors = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get("BROWSER_EXECUTABLE") or None)
        context = browser.new_context(viewport={"width": 1280, "height": 860})
        # The options panel closed, as someone who prefers the whole picture has it.
        context.add_init_script("localStorage.setItem('heaven-panel', 'closed')")
        page = context.new_page()
        page.add_init_script(f"({WATCH_NOISE})()")
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: m.type == "error" and errors.append(m.text))
        page.route("**/media?*", route_media)
        page.route("**/api/trash-many", route_trash_many)
        page.route("**/api/trash", lambda r: route_trash(r) if r.request.method == "POST" else r.continue_())
        page.route("**/api/restore-many", route_restore_many)
        page.route("**/api/restore", route_restore)
        # These files exist only in this page, so the server cannot keep their covers.
        page.route("**/api/thumb*", lambda r: r.fulfill(status=200, body="{}") if r.request.method == "POST" else r.continue_())
        page.goto(url)
        page.wait_for_function("() => state.library && state.library.images && state.library.images.length > 0")
        page.evaluate("() => { state.audioUnlocked = false; }")

        def go(mode):
            # Any mode is two clicks away: its group in the header, then its name.
            page.click('.nav-group[data-group="Dangerous"]')
            page.click(f'#launcherGrid [data-mode="{mode}"]')

        # ---- the shell knows Survivor ----
        nav = page.eval_on_selector_all("#homeModes .mode-link", "els => els.map(e => e.dataset.mode)")
        check("Survivor is in the mode list after Swipe", nav[nav.index("dangerous") + 1] == "survivor", nav)
        check("Survivor is in the Dangerous group", page.locator('#homeModes .mode-group[data-group="Dangerous"] [data-mode="survivor"]').count() == 1)
        sections = page.evaluate("() => DANGEROUS_MODES.map(m => document.querySelectorAll(`#${m}Drawer [data-setting=rewardEveryMb]`).length)")
        check("Rewards section in all six Dangerous drawers", sections == [1] * 6, sections)
        check("Survivor drawer has no folder-tree tab", page.locator("#survivorFolderPanel").count() == 0)

        # ---- Survivor ----
        go("survivor")
        page.wait_for_selector("#survivorArena:not([hidden])")
        check("Biggest model chosen by default", page.text_content("#survivorModel") == "Alpha")
        status = page.text_content("#survivorStatus")
        check("Status: round 1, 16 left down to 8", "Round 1" in status and "16 left, down to 8" in status, status)
        options = page.eval_on_selector_all("#survivorFolder option", "os => os.map(o => o.textContent)")
        check("Folder list: models, subfolder under its model, loved-only Gamma left out", options[0].startswith("Alpha") and "Loose Files" in options[1] and options[2].startswith("Beta") and not any(o.startswith("Gamma") for o in options), options)
        page.wait_for_function("() => [...document.querySelectorAll('#survivorArena img')].every(i => i.complete && i.naturalWidth)")
        page.screenshot(path=str(SHOTS / "survivor-desktop.png"))
        pair = page.evaluate("() => survivor.pair.map(i => i.path)")
        page.click("#survivorLeft")
        page.wait_for_function("() => !survivor.busy")
        check("The loser just goes: nothing drawn, no sound", quiet_delete(page), page.evaluate(QUIET_STATE))
        check("Right side (loser) went to trash", trashed == [pair[1]], trashed)
        check("Winner has one win", page.evaluate(f"() => survivor.wins.get({json.dumps(pair[0])})") == 1)
        check("Arena shrank to 15", page.evaluate("() => survivor.arena.length") == 15)
        loser_mb = f"{by_path[pair[1]]['size'] / MB:.1f} MB"
        check("Freed meter counts it", f"Freed {loser_mb}" in page.text_content("#survivorMode [data-cleanup-meter]"), loser_mb)
        # Undo
        page.click("#survivorUndo")
        page.wait_for_function("() => survivor.arena.length === 16")
        check("Undo restores the loser", restored == [pair[1]], restored)
        check("Undo takes the win back", page.evaluate(f"() => survivor.wins.get({json.dumps(pair[0])}) || 0") == 0)
        # Keys: ← → ↑ and X
        page.keyboard.press("ArrowRight")
        page.wait_for_function("() => !survivor.busy && survivor.arena.length === 15")
        page.keyboard.press("ArrowUp")
        page.wait_for_function("() => !survivor.busy")
        check("↑ both stay: nobody deleted, both got a win", page.evaluate("() => survivor.arena.length") == 15 and len(trashed) == 2)
        # Two quick deletes so far, but streaks are off until turned on.
        check("Streaks are off by default: no streak, no combo", page.evaluate("() => !state.settings.showStreaks && thrill.streak === 0 && (!el('thrillCombo') || el('thrillCombo').hidden)"))
        check("…and the drawer says so", page.text_content("#survivorDrawer [data-thrill-streak]") == "Streaks are off.")
        page.click("#survivorDrawerToggle")
        page.click('#survivorDrawer [data-setting="showStreaks"]')
        check("The drawer switch turns streaks on", page.evaluate("() => state.settings.showStreaks") is True)
        page.click("#survivorDrawerToggle")
        before = len(trashed)
        page.keyboard.press("x")
        page.wait_for_function("() => !survivor.busy && survivor.arena.length === 13")
        check("X both go: two deleted", len(trashed) == before + 2)
        check("Round 1 pairs the files with fewest wins first", page.evaluate("() => survivor.pair.every(i => (survivor.wins.get(i.path) || 0) === 0)"))

        # ---- the streak (turned on above) ----
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !survivor.busy")
        combo = page.evaluate("() => ({ hidden: el('thrillCombo')?.hidden, text: el('thrillCombo')?.textContent, streak: thrill.streak })")
        check("Quick deletes build a purge streak shown on screen", combo["streak"] >= 2 and combo["hidden"] is False and "×" in combo["text"], combo)

        # ---- rewards: 500 MB by default; Alpha files are 100 MB ----
        page.evaluate("() => { state.settings.rewardEveryMb = 250; queueSettingsSave(); thrillSettingChanged('rewardEveryMb'); }"); page.wait_for_timeout(400)
        given = page.evaluate("() => thrill.rewardsGiven")
        check("Changing the rate does not pay out what was freed before", given == page.evaluate("() => Math.floor(cleanup.freed / (250 * MB))"))
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !survivor.busy")
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !survivor.busy")
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !survivor.busy")
        page.wait_for_selector("#rewardOverlay:not([hidden])", timeout=3000)
        check("A reward plays once enough is freed", True)
        page.wait_for_function("() => el('rewardImage').complete && el('rewardImage').naturalWidth")
        src = page.get_attribute("#rewardImage", "src")
        check("Reward shows a Loved file", "Gamma%2Floved" in src, src)
        page.screenshot(path=str(SHOTS / "reward.png"))
        count = len(trashed)
        page.keyboard.press("ArrowLeft")
        page.keyboard.press("x")
        page.wait_for_timeout(300)
        check("Keys during a reward never delete underneath", len(trashed) == count)
        page.keyboard.press("Escape")
        check("Escape ends the reward", page.is_hidden("#rewardOverlay"))
        page.evaluate("() => { thrill.banked = Math.max(thrill.banked, 1); syncRewardReady(); }")
        check("A waiting reward shows a Reward button in the tool bar", page.is_visible(".stage-toolbar[data-mode=survivor] [data-reward-play]"))
        page.screenshot(path=str(SHOTS / "reward-tool.png"))
        page.keyboard.press("r")
        page.wait_for_selector("#rewardOverlay:not([hidden])")
        check("R plays it; the button hides while it plays", page.is_hidden(".stage-toolbar[data-mode=survivor] [data-reward-play]"))
        page.click("#rewardDone")
        page.evaluate("() => { thrill.banked = 0; syncRewardReady(); }")
        # Undo does not earn twice
        given = page.evaluate("() => thrill.rewardsGiven")
        page.click("#survivorUndo")
        page.wait_for_function("() => !cleanup.busy && !survivor.busy")
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !survivor.busy")
        check("Delete, undo, delete again earns nothing new", page.evaluate("() => thrill.rewardsGiven") == given and page.is_hidden("#rewardOverlay"))

        # ---- run Survivor to the end on Beta (6 → 3) ----
        page.click("#survivorDrawerToggle")
        page.select_option("#survivorFolder", "Beta")
        page.keyboard.press("Escape")
        page.wait_for_function("() => survivor.start === 6 && survivor.target === 3")
        for _ in range(3):
            page.keyboard.press("ArrowLeft")
            page.wait_for_function("() => !survivor.busy")
        page.wait_for_selector("#survivorDone:not([hidden])")
        check("No Champion badge on a tie", page.locator("#survivorGrid .sweep-badge", has_text="Champion").count() == 0)
        check("Ends at the target with the survivors", page.locator("#survivorGrid .sweep-tile").count() == 3)
        page.screenshot(path=str(SHOTS / "survivor-done.png"))
        page.click("#survivorKeepLove")
        page.wait_for_function("() => survivor.settled")
        kept = page.evaluate("() => [...dangerousKept.paths].filter(p => p.startsWith('Beta/'))")
        loved = [p for p, r in lib.state["ratings"].items() if p.startswith("Beta/") and r == "love"]
        check("Keep all, Love the top 3: kept and loved on the server", len(loved) == 3 and len(kept) == 3, (kept, loved))
        page.click("#survivorUndo")
        page.wait_for_function("() => !survivor.settled && !survivor.busy && !cleanup.busy")
        loved = [p for p, r in lib.state["ratings"].items() if p.startswith("Beta/") and r == "love"]
        check("Undo takes the Loves back", loved == [], loved)
        page.click("#survivorCutAgain")
        check("Cut again: 3 down to 2", page.evaluate("() => [survivor.start, survivor.target]") == [3, 2])

        # ---- toy ----
        page.evaluate(f"() => {{ state.settings.toyUrl = 'ws://127.0.0.1:{ws_port}'; toyConnect(); }}")
        page.wait_for_function("() => toyConnected() && toy.devices.size")
        page.evaluate("() => { thrill.toyLevel = 0; state.settings.toyCleanup = 'delete'; state.settings.toyCleanupStep = 0.1; queueSettingsSave(); }"); page.wait_for_timeout(400)
        page.keyboard.press("ArrowLeft")  # Beta: 3 → 2, last fight
        page.wait_for_function("() => !survivor.busy")
        page.wait_for_timeout(250)
        level = page.evaluate("() => thrill.toyLevel")
        check("A delete pushes the toy up one step", abs(level - 0.1) < 1e-9, level)
        check("Intiface got the level (scaled by Max intensity 70%)", 0.07 in toy_levels, toy_levels[-5:])
        go("dangerous")
        page.wait_for_selector("#dangerousImage:not([hidden])")
        page.wait_for_function("() => el('dangerousImage').complete && el('dangerousImage').naturalWidth")
        page.keyboard.press("ArrowRight")  # keep
        page.wait_for_function("() => !dangerous.busy")
        check("A keep brings it down a step", abs(page.evaluate("() => thrill.toyLevel")) < 1e-9)
        page.evaluate("() => { state.settings.toyCleanup = 'keep'; queueSettingsSave(); }"); page.wait_for_timeout(400)
        page.keyboard.press("ArrowRight")
        page.wait_for_function("() => !dangerous.busy")
        check("Keeps mode: a keep pushes it up", abs(page.evaluate("() => thrill.toyLevel") - 0.1) < 1e-9)
        page.evaluate("() => { state.settings.toyCleanupHurry = true; queueSettingsSave(); armHurry(); }")
        page.wait_for_timeout(3300)
        check("Waiting over 3 s stops the toy", page.evaluate("() => thrill.toyIdle") and toy_levels[-1] == 0, toy_levels[-3:])
        page.keyboard.press("ArrowRight")
        page.wait_for_function("() => !dangerous.busy")
        check("Next decision resumes at half, plus a step", abs(page.evaluate("() => thrill.toyLevel") - 0.15) < 1e-9, page.evaluate("() => thrill.toyLevel"))
        page.evaluate("() => { state.settings.toyCleanupHurry = false; state.settings.toyCleanup = 'delete'; queueSettingsSave(); }"); page.wait_for_timeout(400)
        go("dgrid")
        page.wait_for_timeout(300)
        go("dangerous")
        check("Leaving the mode stopped the toy (quietAllModes)", 0 in toy_levels)

        # ---- Swipe: a delete is silent and plain ----
        # An auto reward would (rightly) swallow the arrow keys below.
        page.evaluate("() => { state.settings.rewardEveryMb = 0; queueSettingsSave(); thrillSettingChanged('rewardEveryMb'); endReward(); }"); page.wait_for_timeout(400)
        page.wait_for_function("() => el('dangerousImage').complete && el('dangerousImage').naturalWidth")
        before = len(trashed)
        page.keyboard.press("ArrowLeft")
        page.wait_for_function("() => !dangerous.busy")
        check("Swipe delete went to the trash", len(trashed) == before + 1)
        check("…with nothing drawn over the card and no sound", quiet_delete(page), page.evaluate(QUIET_STATE))
        check("No burn, shred or sound setting is left in any drawer", page.locator('[data-setting="thrillEffect"], [data-setting="thrillSound"]').count() == 0)

        # ---- Grid: marked tiles go on commit ----
        go("dgrid")
        page.wait_for_selector("#dgridGrid .sweep-tile")
        page.wait_for_function("() => [...document.querySelectorAll('#dgridGrid img')].slice(0, 3).every(i => i.complete && i.naturalWidth)")
        tiles = page.locator("#dgridGrid .sweep-tile .sweep-hit")
        tiles.nth(0).click()
        tiles.nth(1).click()
        page.click("#dgridCommit")
        page.wait_for_function("() => !cleanup.busy")
        check("Grid: marked tiles just go, no effect, no sound", quiet_delete(page), page.evaluate(QUIET_STATE))

        # ---- settings: shared across drawers, saved on the server ----
        check("The options opened in Survivor are open here too", page.evaluate("() => state.activeDrawer") == "dgrid")
        page.click('#dgridDrawer [data-setting="rewardSeconds"] [data-value="60"]')
        check("A payoff setting syncs every Dangerous drawer", page.evaluate("() => DANGEROUS_MODES.every(m => document.querySelector(`#${m}Drawer [data-setting=rewardSeconds] [data-value='60']`).classList.contains('active') || document.querySelector(`#${m}Drawer [data-setting=rewardSeconds] [data-value='60']`).getAttribute('aria-pressed') === 'true')"))
        page.wait_for_timeout(1500)
        check("…and is saved on the server", lib.state["settings"].get("rewardSeconds") == 60, lib.state["settings"].get("rewardSeconds"))
        check("Streaks on is saved on the server", lib.state["settings"].get("showStreaks") is True, lib.state["settings"].get("showStreaks"))
        page.evaluate("() => syncPrivacyCards()")
        check("…and Settings → Streaks shows it on", page.get_attribute('#streaksCard [data-setting="showStreaks"]', "aria-checked") == "true")
        check("Best streak is saved", lib.state["settings"].get("thrillBestStreak", 0) >= 2, lib.state["settings"].get("thrillBestStreak"))
        page.keyboard.press("Escape")

        # ---- phone ----
        # Swipe and Grid deal at random and may have trashed both Loved files, the reward's source.
        for path in ("Gamma/loved.jpg", "Gamma/loved2.jpg"):
            moved(path, True, f"loved-{path}")
        phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True, device_scale_factor=2)
        mp = phone.new_page()
        mp.on("pageerror", lambda e: errors.append(str(e)))
        mp.route("**/media?*", route_media)
        mp.goto(url)
        mp.wait_for_function("() => state.library && state.library.images.length > 0")
        mp.evaluate("() => setMode('survivor')")
        mp.wait_for_selector("#survivorArena:not([hidden])")
        mp.wait_for_function("() => [...document.querySelectorAll('#survivorArena img')].every(i => i.complete && i.naturalWidth)")
        mp.screenshot(path=str(SHOTS / "survivor-phone.png"))
        width = mp.evaluate("() => document.documentElement.scrollWidth")
        check("Phone: no sideways scroll", width <= 390, width)
        mp.evaluate("() => { state.settings.rewardEveryMb = 500; thrill.banked = 2; syncRewardReady(); }")
        mp.screenshot(path=str(SHOTS / "reward-ready-phone.png"))
        mp.evaluate("() => playReward(false)")
        mp.wait_for_selector("#rewardOverlay:not([hidden])")
        mp.wait_for_timeout(400)
        mp.screenshot(path=str(SHOTS / "reward-phone.png"))
        mp.evaluate("() => document.dispatchEvent(new Event('visibilitychange'))")
        browser.close()

    real_errors = [e for e in errors if "favicon" not in e]
    check("No page errors", not real_errors, real_errors)
    print(f"\n{len(passed)} checks passed")
ws_server.shutdown()
