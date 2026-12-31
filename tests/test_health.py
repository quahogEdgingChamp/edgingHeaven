import json
import struct
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import health
from health import HealthScanner, check_file, playback_summary
from server import AppServer, MediaLibrary, RequestHandler


def atom(kind, payload=b""):
    return struct.pack(">I4s", 8 + len(payload), kind) + payload


def movie(entry=None, pssh=False, fast_start=False, fragmented=False):
    """A tiny MP4: ftyp, one track whose sample entry is `entry` (avc1 by
    default), a chunk table, and some media. moov after mdat unless
    fast_start; a moof box makes it fragmented."""
    ftyp = atom(b"ftyp", b"isom0000")
    media = atom(b"mdat", b"0123456789" * 20)
    entry = entry if entry is not None else atom(b"avc1", b"\0" * 78)
    stsd = atom(b"stsd", b"\0\0\0\0" + struct.pack(">I", 1) + entry)
    offset = len(ftyp) + 8
    stco = atom(b"stco", b"\0" * 4 + struct.pack(">I", 1) + struct.pack(">I", offset))
    stbl = atom(b"stbl", stsd + stco)
    trak = atom(b"trak", atom(b"mdia", atom(b"minf", stbl)))
    moov = atom(b"moov", (atom(b"pssh", b"\0" * 24) if pssh else b"") + trak)
    if fast_start:
        body = ftyp + moov + media
    else:
        body = ftyp + media + moov
    if fragmented:
        body += atom(b"moof", atom(b"mfhd", b"\0" * 8)) + atom(b"mdat", b"x" * 10)
    return body


def write(folder, name, data):
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def kind_of(path):
    issue = check_file(path, path.stat().st_size)
    return issue and issue["kind"], issue and issue["severity"]


TS = bytes([0x47] + [0] * 187) * 4
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 60
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 60


class CheckFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_fine_files_pass(self):
        for name, data in (("a.mp4", movie()), ("b.mp4", movie(fast_start=True)), ("c.webm", b"\x1a\x45\xdf\xa3" + b"\0" * 40),
                           ("d.mkv", b"\x1a\x45\xdf\xa3" + b"\0" * 40), ("e.jpg", JPEG), ("f.png", PNG),
                           ("g.gif", b"GIF89a" + b"\0" * 20), ("h.webp", b"RIFF\0\0\0\0WEBPVP8 " + b"\0" * 20),
                           ("i.avif", b"\0\0\0\x1cftypavif" + b"\0" * 20), ("j.mp4", movie(fragmented=True)),
                           # A PNG under a .jpg name still shows: browsers sniff pictures.
                           ("k.jpg", PNG), ("l.jfif", JPEG), ("notes.txt", b"hello")):
            self.assertEqual(kind_of(write(self.dir, name, data)), (None, None), name)

    def test_empty(self):
        self.assertEqual(kind_of(write(self.dir, "a.mp4", b"")), ("empty", "error"))
        self.assertEqual(kind_of(write(self.dir, "a.jpg", b"")), ("empty", "error"))
        self.assertEqual(kind_of(write(self.dir, "a.jfif", b"")), ("empty", "error"))

    def test_mpeg_ts_under_any_video_name(self):
        for name in ("a.mp4", "b.mkv", "c.mov", "d.avi", "e.ts"):
            path = write(self.dir, name, TS)
            self.assertEqual(kind_of(path), ("ts", "error"), name)
        detail = check_file(self.dir / "a.mp4", len(TS))["detail"]
        self.assertIn("Not a real MP4: a broadcast stream (MPEG-TS)", detail)
        self.assertIn("ffmpeg, which is not installed", detail)
        self.assertTrue(check_file(self.dir / "e.ts", len(TS))["detail"].startswith("A broadcast stream"))

    def test_unsupported_containers_say_which(self):
        for name, label in (("a.avi", "AVI"), ("b.wmv", "WMV"), ("c.flv", "FLV"), ("d.mpg", "MPG"),
                            ("e.mpeg", "MPEG"), ("f.3gp", "3GP"), ("g.ts", "MPEG-TS")):
            path = write(self.dir, name, b"RIFF" + b"\x01" * 400)
            issue = check_file(path, path.stat().st_size)
            self.assertEqual(issue["kind"], "unsupported", name)
            self.assertIn(label, issue["detail"])
        page = write(self.dir, "page.mp4", b"<!DOCTYPE html><html>nope</html>")
        self.assertEqual(kind_of(page), ("unsupported", "error"))
        self.assertIn("web page", check_file(page, page.stat().st_size)["detail"])
        self.assertEqual(kind_of(write(self.dir, "fake.webm", b"\x00\x00\x00\x18ftypisom" * 5)), ("unsupported", "error"))

    def test_incomplete_mp4(self):
        whole = movie(fast_start=True)
        cut = write(self.dir, "cut.mp4", whole[:-50])
        self.assertEqual(kind_of(cut), ("incomplete", "error"))
        self.assertIn("ends early. It may play up to where it stops", check_file(cut, cut.stat().st_size)["detail"])
        # moov last, and cut: no index at all.
        tail_cut = write(self.dir, "tailcut.mp4", movie()[:-30])
        self.assertEqual(kind_of(tail_cut), ("incomplete", "error"))
        self.assertIn("before its index", check_file(tail_cut, tail_cut.stat().st_size)["detail"])
        no_index = write(self.dir, "noindex.mp4", atom(b"ftyp", b"isom0000") + atom(b"mdat", b"x" * 100))
        self.assertEqual(kind_of(no_index), ("incomplete", "error"))
        self.assertIn("no index", check_file(no_index, no_index.stat().st_size)["detail"])
        blank = write(self.dir, "blank.mp4", b"\0" * 4096)
        self.assertEqual(kind_of(blank), ("incomplete", "error"))
        # A few stray bytes after the last box (too short to be a box) are
        # not a cut: most "unfinished" files in the real library were this.
        for stray in (1, 4, 7):
            self.assertEqual(kind_of(write(self.dir, f"stray{stray}.mp4", movie(fast_start=True) + b"\0" * stray)), (None, None), stray)
            self.assertEqual(kind_of(write(self.dir, f"strayend{stray}.mp4", movie() + b"\0" * stray)), (None, None), stray)
        # Junk after a whole movie does not stop it playing.
        self.assertEqual(kind_of(write(self.dir, "tail.mp4", movie() + b"\xff\xfe" * 20)), (None, None))

    def test_encrypted_tracks(self):
        encv = atom(b"encv", b"\0" * 78 + atom(b"sinf", atom(b"frma", b"avc1")))
        self.assertEqual(kind_of(write(self.dir, "a.mp4", movie(entry=encv, pssh=True))), ("encrypted", "error"))
        sinf = atom(b"avc1", b"\0" * 78 + atom(b"sinf", atom(b"frma", b"avc1")))
        self.assertEqual(kind_of(write(self.dir, "b.mp4", movie(entry=sinf))), ("encrypted", "error"))
        self.assertEqual(kind_of(write(self.dir, "c.mp4", movie(entry=atom(b"enca", b"\0" * 28)))), ("encrypted", "error"))

    def test_drm_header_on_plain_tracks(self):
        for name, data in (("a.mp4", movie(pssh=True)), ("b.mp4", movie(pssh=True, fast_start=True))):
            path = write(self.dir, name, data)
            self.assertEqual(kind_of(path), ("drm-header", "info"), name)
            self.assertIn("server hides the header", check_file(path, path.stat().st_size)["detail"])
        # Fragmented: the server sends it as it is, so Firefox refuses it.
        path = write(self.dir, "c.mp4", movie(pssh=True, fragmented=True))
        self.assertEqual(kind_of(path), ("drm-header", "error"))
        self.assertIn("cannot hide it", check_file(path, path.stat().st_size)["detail"])

    def test_bad_images(self):
        self.assertEqual(kind_of(write(self.dir, "a.jpg", b"\0" * 64)), ("image-bad", "error"))
        self.assertEqual(kind_of(write(self.dir, "b.png", b"<html><body>404</body></html>")), ("image-bad", "error"))
        self.assertEqual(kind_of(write(self.dir, "c.jpeg", b"hello world, not a picture")), ("image-bad", "error"))
        heic = write(self.dir, "d.jpg", b"\0\0\0\x18ftypheic" + b"\0" * 20)
        self.assertEqual(kind_of(heic), ("image-bad", "error"))
        self.assertIn("HEIC", check_file(heic, heic.stat().st_size)["detail"])

    def test_only_headers_are_read(self):
        path = write(self.dir, "big.mp4", movie(fast_start=True) + atom(b"free", b"\0" * 2_000_000))
        reads = []
        real_open = Path.open

        def counting_open(self, *args, **kwargs):
            handle = real_open(self, *args, **kwargs)
            real_read = handle.read

            def read(n=-1):
                data = real_read(n)
                reads.append(len(data))
                return data
            handle.read = read
            return handle
        with mock.patch.object(Path, "open", counting_open):
            check_file(path, path.stat().st_size)
        self.assertLess(sum(reads), 10_000)


class ScannerTests(unittest.TestCase):
    def test_cache_only_reads_new_or_changed_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "media"
            files = {
                "m/fine.mp4": write(root, "m/fine.mp4", movie()),
                "m/stream.mp4": write(root, "m/stream.mp4", TS),
                "m/cut.mp4": write(root, "m/cut.mp4", movie(fast_start=True)[:-40]),
                "m/a.jpg": write(root, "m/a.jpg", JPEG),
            }
            cache = Path(tmp) / "data" / "health.json"
            listing = lambda: list(files.items())
            scanner = HealthScanner(cache, listing, lambda: root)
            self.assertTrue(scanner.start())
            scanner.wait(10)
            snap = scanner.snapshot()
            self.assertFalse(snap["scanning"])
            self.assertEqual((snap["checked"], snap["total"]), (4, 4))
            self.assertTrue(snap["scannedAt"])
            self.assertEqual({i["path"]: i["kind"] for i in snap["issues"]}, {"m/stream.mp4": "ts", "m/cut.mp4": "incomplete"})
            self.assertTrue(cache.exists())
            self.assertEqual(scanner.read, 4)

            # A second check, and one from a fresh scanner reading health.json:
            # nothing changed, so no file is opened.
            for again in (scanner, HealthScanner(cache, listing, lambda: root)):
                with mock.patch.object(health, "check_file", wraps=health.check_file) as spy:
                    again.start()
                    again.wait(10)
                self.assertEqual(spy.call_count, 0)
                self.assertEqual(len(again.snapshot()["issues"]), 2)

            # One file fixed, one new: only those two are read.
            files["m/cut.mp4"].write_bytes(movie(fast_start=True))
            files["m/new.mp4"] = write(root, "m/new.mp4", b"")
            with mock.patch.object(health, "check_file", wraps=health.check_file) as spy:
                scanner.start()
                scanner.wait(10)
            self.assertEqual(sorted(call.args[0].name for call in spy.call_args_list), ["cut.mp4", "new.mp4"])
            self.assertEqual({i["path"]: i["kind"] for i in scanner.snapshot()["issues"]}, {"m/stream.mp4": "ts", "m/new.mp4": "empty"})
            # Files no longer in the library are left out.
            self.assertEqual([i["path"] for i in scanner.snapshot({"m/new.mp4": 0})["issues"]], ["m/new.mp4"])

            # Another library: the cache does not apply.
            other = HealthScanner(cache, listing, lambda: Path(tmp) / "elsewhere")
            with mock.patch.object(health, "check_file", wraps=health.check_file) as spy:
                other.start()
                other.wait(10)
            self.assertEqual(spy.call_count, 5)

    def test_one_check_at_a_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            gate = threading.Event()

            def slow():
                gate.wait(5)
                return []
            scanner = HealthScanner(Path(tmp) / "health.json", slow)
            self.assertTrue(scanner.start())
            self.assertTrue(scanner.snapshot()["scanning"])
            self.assertFalse(scanner.start())
            gate.set()
            scanner.wait(5)
            self.assertFalse(scanner.snapshot()["scanning"])


class PlaybackSummaryTests(unittest.TestCase):
    def test_per_file_newest_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "playback.jsonl"
            firefox = "Mozilla/5.0 (Android 15; Mobile; rv:140.0) Gecko/140.0 Firefox/140.0"
            events = [
                {"at": "2026-12-01T10:00:00Z", "path": "a.mp4", "kind": "error", "error": 2, "errorMessage": "NS_ERROR_NET", "ua": firefox},
                {"at": "2026-12-01T10:00:01Z", "path": "a.mp4", "kind": "resume", "ua": firefox},
                {"at": "2026-12-01T10:00:05Z", "path": "a.mp4", "kind": "recovered", "ua": firefox},
                {"at": "2026-12-02T09:00:00Z", "path": "b.mp4", "kind": "error", "error": 3, "errorMessage": "Failed to init decoder", "ua": firefox},
                {"at": "2026-12-02T09:30:00Z", "path": "b.mp4", "kind": "frozen", "ua": firefox},
                {"at": "2026-12-03T09:00:00Z", "path": "gone.mp4", "kind": "error", "error": 3},
                {"at": "2026-12-03T09:00:00Z", "path": "c.mp4", "kind": "recovered"},
                {"at": "2026-12-03T09:00:00Z", "path": "d.mp4", "kind": "slow-load"},
            ]
            log.write_text("".join(json.dumps(e) + "\n" for e in events) + '{"half a line', encoding="utf-8")
            rows = playback_summary(log, {"a.mp4", "b.mp4", "c.mp4", "d.mp4"})
            self.assertEqual([row["path"] for row in rows], ["b.mp4", "a.mp4"])
            b, a = rows
            self.assertEqual((b["errors"], b["freezes"], b["resumes"]), (1, 1, 0))
            self.assertEqual((b["lastKind"], b["lastCode"], b["lastMessage"]), ("frozen", 3, "Failed to init decoder"))
            self.assertEqual((b["lastAt"], b["browser"]), ("2026-12-02T09:30:00Z", "Firefox"))
            self.assertEqual((a["errors"], a["networkErrors"], a["resumes"], a["freezes"]), (1, 1, 1, 0))
            self.assertEqual(a["lastKind"], "resume")
            self.assertEqual(playback_summary(Path(tmp) / "missing.jsonl", {"a.mp4"}), [])


class HealthHTTPTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.media = root / "media"
        write(self.media, "m/fine.mp4", movie())
        write(self.media, "m/stream.mp4", TS)
        write(self.media, "m/photo.jpg", JPEG)
        write(self.media, "m/hidden.jpg", JPEG)
        self.library = MediaLibrary(self.media, root / "data" / "state.json")
        self.library.mark_broken("m/hidden.jpg")
        self.library.record_playback({"path": "m/fine.mp4", "kind": "error", "error": 3, "errorMessage": "Failed to init decoder"})
        self.server = AppServer(("127.0.0.1", 0), RequestHandler, self.library)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def call(self, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            with error:
                return error.code, json.loads(error.read())

    def test_scan_report_and_try_again(self):
        status, state = self.call("/api/state")
        self.assertIn("health", state["features"])
        status, before = self.call("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual((before["scannedAt"], before["issues"]), (None, []))
        self.assertEqual(before["hidden"], [{"path": "m/hidden.jpg", "size": len(JPEG)}])
        self.assertEqual([(row["path"], row["errors"], row["lastMessage"]) for row in before["playback"]],
                         [("m/fine.mp4", 1, "Failed to init decoder")])

        status, started = self.call("/api/health/scan", {})
        self.assertEqual(status, 200)
        self.assertIn("scanning", started)
        deadline = time.monotonic() + 10
        report = started
        while (report["scanning"] or not report["scannedAt"]) and time.monotonic() < deadline:
            time.sleep(0.05)
            report = self.call("/api/health")[1]
        self.assertFalse(report["scanning"])
        self.assertEqual((report["checked"], report["total"]), (4, 4))
        self.assertEqual([(i["path"], i["kind"], i["severity"], i["size"]) for i in report["issues"]],
                         [("m/stream.mp4", "ts", "error", len(TS))])
        self.assertTrue((self.library.state_path.parent / "health.json").exists())

        # Try again on the hidden photo: back in the catalog, as an addition.
        status, result = self.call("/api/broken/clear", {"path": "m/hidden.jpg"})
        self.assertEqual(status, 200)
        self.assertEqual(result["item"]["path"], "m/hidden.jpg")
        self.assertEqual(result["item"]["kind"], "image")
        self.assertNotIn("m/hidden.jpg", self.library.state["brokenPaths"])
        self.assertIn("m/hidden.jpg", {item["path"] for item in self.library.catalog["images"]})
        saved = json.loads(self.library.state_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["brokenPaths"], [])
        self.assertEqual(self.call("/api/health")[1]["hidden"], [])
        status, _ = self.call("/api/broken/clear", {"path": "m/hidden.jpg"})
        self.assertEqual(status, 404)

    def test_hidden_files_can_go_to_the_trash(self):
        status, result = self.call("/api/trash", {"path": "m/hidden.jpg", "library": str(self.library.media_dir)})
        self.assertEqual(status, 200, result)
        self.assertFalse((self.media / "m/hidden.jpg").exists())
        self.assertEqual(self.call("/api/health")[1]["hidden"], [])
        # Restored, it stays hidden.
        status, _ = self.call("/api/restore", {"token": result["token"], "library": str(self.library.media_dir)})
        self.assertEqual(status, 200)
        self.assertNotIn("m/hidden.jpg", {item["path"] for item in self.library.catalog["images"]})
        self.assertEqual([h["path"] for h in self.call("/api/health")[1]["hidden"]], ["m/hidden.jpg"])

    def test_behind_the_pin(self):
        self.library.set_pin("1234")
        for path, body in (("/api/health", None), ("/api/health/scan", {}), ("/api/broken/clear", {"path": "m/hidden.jpg"})):
            status, payload = self.call(path, body)
            self.assertEqual(status, 401, path)
            self.assertTrue(payload.get("locked"))
        self.assertIn("m/hidden.jpg", self.library.state["brokenPaths"])


if __name__ == "__main__":
    unittest.main()
