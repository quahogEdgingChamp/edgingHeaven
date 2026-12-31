"""Library health: which files cannot play in a browser, and why.

check_file() looks at a file's first bytes and, for MP4s, its box layout,
never the media itself, so checking a whole library reads a few kilobytes
per file. HealthScanner runs those checks on a background thread and keeps
the answers in health.json, keyed by path with each file's size and mtime,
so a second check only reads files that are new or changed since.

What it finds, most serious first:
  empty         0 bytes
  ts            MPEG-TS stream bytes under a video name (.mp4 that is not)
  unsupported   a container no browser plays (.avi, .wmv, ...), or a web
                page saved under a video name
  incomplete    an MP4 whose boxes run past the end, or with no index (moov)
  encrypted     a track that really is DRM-protected
  drm-header    a stray DRM header on plain tracks: the server hides it, so
                it plays here (only information)
  image-bad     a "photo" that is not one a browser can show
"""
import json
import os
import struct
import threading
from datetime import datetime, timezone
from pathlib import Path

from faststart import atoms, layout

TS_PACKET = 188
EBML_MAGIC = b"\x1a\x45\xdf\xa3"
MP4_EXTENSIONS = {".mp4", ".m4v", ".mov"}
MATROSKA_EXTENSIONS = {".mkv", ".webm"}
TS_EXTENSIONS = {".ts", ".mts", ".m2ts"}
# By extension: containers that no current browser plays, with the name
# the page shows for each.
UNSUPPORTED = {
    ".avi": "AVI",
    ".wmv": "Windows Media (WMV)",
    ".flv": "Flash video (FLV)",
    ".mpg": "MPEG-1/2 (MPG)",
    ".mpeg": "MPEG-1/2 (MPEG)",
    ".3gp": "3GP phone video",
    ".ts": "MPEG-TS",
}
VIDEO_LIKE = MP4_EXTENSIONS | MATROSKA_EXTENSIONS | TS_EXTENSIONS | set(UNSUPPORTED)
IMAGE_FAMILIES = {
    ".jpg": "jpeg", ".jpeg": "jpeg", ".jfif": "jpeg", ".png": "png", ".gif": "gif",
    ".webp": "webp", ".avif": "avif", ".bmp": "bmp",
}
# Movie indexes larger than this are not read for the DRM checks; the
# box layout is still checked. Long 4K clips have moovs of a few MB.
MOOV_READ_LIMIT = 64 * 1024 * 1024
MAX_TOP_BOXES = 4096


def _issue(kind, detail, severity="error"):
    return {"kind": kind, "severity": severity, "detail": detail}


def _looks_like_html(head: bytes) -> bool:
    start = head.lstrip()[:15].lower()
    return start.startswith((b"<!doctype html", b"<html", b"<?xml", b"<head", b"{\"error"))


def _image_format(head: bytes):
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    if head.startswith(b"BM"):
        return "bmp"
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        # HEIC is what iPhones save. Only Safari shows it.
        return "avif" if brand in {b"avif", b"avis"} else "heic"
    return None


def check_image(path: Path, size: int, head: bytes):
    family = IMAGE_FAMILIES.get(path.suffix.lower())
    if family is None:
        return None
    if not head.strip(b"\0"):
        return _issue("image-bad", "Blank: the file holds only zero bytes, so the copy or download never finished.")
    found = _image_format(head)
    if found == "heic":
        return _issue("image-bad", "An iPhone photo (HEIC). Firefox and Chrome cannot show it.")
    if found is None:
        if _looks_like_html(head):
            return _issue("image-bad", "Not a picture: a web page saved under a picture name (a failed download).")
        return _issue("image-bad", f"Not a picture a browser can show: it does not start like a {family.upper()} file.")
    # A PNG named .jpg still shows: browsers go by the bytes for pictures.
    return None


def _walk_top_level(handle, size):
    """Top-level MP4 boxes as (start, length, kind), read with seeks. Returns
    (boxes, problem) where problem says how the layout is broken, if it is."""
    boxes, pos = [], 0
    while pos < size and len(boxes) < MAX_TOP_BOXES:
        handle.seek(pos)
        header = handle.read(16)
        if len(header) < 8:
            # A few stray bytes after the last whole box (some downloaders
            # leave them) are too short to be a box at all; browsers never
            # read them, and such files play. 50 of 53 "unfinished" MP4s in
            # the real library were this.
            return boxes, (None if boxes else "short")
        length, kind = struct.unpack_from(">I4s", header)
        minimum = 8
        if length == 1:
            if len(header) < 16:
                return boxes, "short"
            length = struct.unpack_from(">Q", header, 8)[0]
            minimum = 16
        elif length == 0:
            length = size - pos
        if not all(32 <= byte < 127 for byte in kind):
            return boxes, "garbage"
        if length < minimum:
            return boxes, "garbage"
        if pos + length > size:
            boxes.append((pos, length, kind))
            return boxes, "short"
        boxes.append((pos, length, kind))
        pos += length
    return boxes, None


def _sample_entries(moov: bytes):
    """Every sample entry (codec box) of every track: (kind, bytes)."""
    found = []

    def walk(start, end, path):
        for pos, length, kind, header in atoms(moov, start, end):
            body = pos + header
            if kind == b"stsd" and path[-1:] == [b"stbl"]:
                # Full box: version/flags and an entry count, then the entries.
                for epos, elength, ekind, _eheader in atoms(moov, body + 8, pos + length):
                    found.append((ekind, moov[epos:epos + elength]))
            elif kind in {b"moov", b"trak", b"mdia", b"minf", b"stbl"}:
                walk(body, pos + length, path + [kind])

    walk(0, len(moov), [])
    return found


def _has_pssh(moov: bytes) -> bool:
    def walk(start, end):
        for pos, length, kind, header in atoms(moov, start, end):
            if kind == b"pssh":
                return True
            if kind in {b"moov", b"trak"} and walk(pos + header, pos + length):
                return True
        return False
    return walk(0, len(moov))


def check_mp4(path: Path, size: int, handle):
    boxes, problem = _walk_top_level(handle, size)
    kinds = [kind for _pos, _length, kind in boxes]
    if problem == "garbage" and not boxes:
        return _issue("unsupported", f"Not a real {path.suffix[1:].upper()}: the file does not start like one, so browsers cannot play it.")
    if problem == "short":
        # The last box is the one cut off. With the index (moov) whole before
        # it, browsers play up to the cut; without it, nothing plays.
        if b"moov" in kinds[:-1]:
            return _issue("incomplete", "Unfinished download: the file ends early. It may play up to where it stops.")
        return _issue("incomplete", "Unfinished download: the file ends early, before its index (moov box), so nothing can play it.")
    if problem == "garbage" and not {b"moov", b"mdat"} <= set(kinds):
        return _issue("incomplete", "Damaged: part of the file is not where its index says (an unfinished or broken copy).")
    # Junk after a complete movie (some downloaders append to the file) does
    # not stop it playing: browsers never read past the boxes they need.
    if b"moov" not in kinds:
        return _issue("incomplete", "Unfinished download: it has no index (moov box), so nothing can play it.")
    moov_pos, moov_length, _ = next(box for box in boxes if box[2] == b"moov")
    if moov_length > MOOV_READ_LIMIT:
        return None
    handle.seek(moov_pos)
    moov = handle.read(moov_length)
    try:
        entries = _sample_entries(moov)
        pssh = _has_pssh(moov)
    except (ValueError, struct.error):
        return _issue("incomplete", "Damaged: its index (moov box) is broken, so browsers cannot play it.")
    if any(kind in {b"encv", b"enca"} or b"sinf" in body for kind, body in entries):
        return _issue("encrypted", "DRM-protected: its tracks are encrypted. No browser can play it here.")
    if pssh:
        try:
            mtime_ns = path.stat().st_mtime_ns
        except OSError:
            mtime_ns = 0
        # The server's fast-start layout is where the header gets hidden; a
        # file it cannot lay out (fragmented, a huge index) is sent as is.
        if layout(path, size, mtime_ns) is not None:
            return _issue("drm-header", "Has a DRM header although nothing in it is encrypted. "
                          "It plays here because the server hides the header.", "info")
        return _issue("drm-header", "Has a DRM header although nothing in it is encrypted, and the server "
                      "cannot hide it in this file. Firefox refuses to play it; Chrome may.")
    return None


def check_file(path: Path, size: int):
    """What is wrong with one file, as {kind, severity, detail}, or None when
    a browser should play it. Reads headers and boxes only."""
    ext = path.suffix.lower()
    is_video = ext in VIDEO_LIKE
    if ext not in IMAGE_FAMILIES and not is_video:
        return None
    if size == 0:
        return _issue("empty", "Empty file (0 bytes): nothing was downloaded.")
    with path.open("rb") as handle:
        head = handle.read(2 * TS_PACKET + 1)
        if not is_video:
            return check_image(path, size, head[:16])
        if len(head) > 2 * TS_PACKET and all(head[n] == 0x47 for n in (0, TS_PACKET, 2 * TS_PACKET)):
            if ext in TS_EXTENSIONS:
                return _issue("ts", "A broadcast stream (MPEG-TS). Browsers cannot play it. "
                              "Converting it needs ffmpeg, which is not installed.")
            return _issue("ts", f"Not a real {ext[1:].upper()}: a broadcast stream (MPEG-TS). Browsers cannot play it. "
                          "Converting it needs ffmpeg, which is not installed.")
        if ext in UNSUPPORTED:
            return _issue("unsupported", f"{UNSUPPORTED[ext]} file. Browsers cannot play this format.")
        if not head[:64].strip(b"\0"):
            return _issue("incomplete", "Blank: the file starts with only zero bytes, so the copy or download never finished.")
        if _looks_like_html(head):
            return _issue("unsupported", "Not a video: a web page saved under a video name (a failed download).")
        if ext in MATROSKA_EXTENSIONS:
            if not head.startswith(EBML_MAGIC):
                return _issue("unsupported", f"Not a real {ext[1:].upper()}: the file does not start like one, so browsers cannot play it.")
            return None
        if ext in MP4_EXTENSIONS:
            if head.startswith(EBML_MAGIC):
                # A WebM/MKV under an MP4 name. Browsers look at the bytes for
                # video too, and Firefox and Chrome play WebM, so leave it.
                return None
            return check_mp4(path, size, handle)
    return None


def _iso_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class HealthScanner:
    """Checks every file of the library on a background thread.

    files() returns the library as (relative path, absolute Path) pairs; it
    is called on the scanner's thread when a check starts. Results persist
    in cache_path, so the page has them after a restart and a re-check only
    reads files whose size or mtime changed."""

    def __init__(self, cache_path: Path, files, root=lambda: None):
        self.cache_path = cache_path
        self.files = files
        self.root = root
        self.lock = threading.Lock()
        self.thread = None
        self.checked = 0
        self.total = 0
        self.read = 0  # files actually opened in the last check (for the tests)
        self.cache = {}  # relative path -> {"size", "mtime", "issue"}
        self.scanned_at = None
        self.library = None
        self._load()

    def _load(self):
        try:
            payload = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if not isinstance(payload, dict) or not isinstance(payload.get("files"), dict):
            return
        self.cache = payload["files"]
        self.scanned_at = payload.get("scannedAt")
        self.library = payload.get("library")
        self.total = self.checked = len(self.cache)

    def _save(self, cache, scanned_at, library):
        # Written aside and renamed, so a crash mid-write leaves the old file.
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.cache_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"library": library, "scannedAt": scanned_at, "files": cache},
                                        separators=(",", ":")), encoding="utf-8")
        os.replace(temporary, self.cache_path)

    @property
    def scanning(self) -> bool:
        return self.thread is not None and self.thread.is_alive()

    def start(self) -> bool:
        """Start a check unless one is running. True when this call started it."""
        with self.lock:
            if self.scanning:
                return False
            self.checked = 0
            self.total = 0
            self.thread = threading.Thread(target=self._run, name="health-scan", daemon=True)
            self.thread.start()
            return True

    def wait(self, timeout=None):
        thread = self.thread
        if thread is not None:
            thread.join(timeout)

    def _run(self):
        try:
            library = self.root()
            library = str(library) if library is not None else None
            files = list(self.files())
            with self.lock:
                self.total = len(files)
                # Another library: nothing cached applies to it.
                previous = self.cache if library == self.library else {}
            fresh, read = {}, 0
            for relative, absolute in files:
                try:
                    info = absolute.stat()
                except OSError:
                    with self.lock:
                        self.checked += 1
                    continue
                known = previous.get(relative)
                if known and known.get("size") == info.st_size and known.get("mtime") == info.st_mtime_ns:
                    fresh[relative] = known
                else:
                    try:
                        issue = check_file(absolute, info.st_size)
                    except (OSError, ValueError, struct.error, OverflowError):
                        issue = None
                    read += 1
                    fresh[relative] = {"size": info.st_size, "mtime": info.st_mtime_ns, "issue": issue}
                with self.lock:
                    self.checked += 1
            scanned_at = _iso_now()
            try:
                self._save(fresh, scanned_at, library)
            except OSError:
                pass
            with self.lock:
                self.cache = fresh
                self.scanned_at = scanned_at
                self.library = library
                self.read = read
        except Exception:  # noqa: BLE001 -- a failed check must not leave "scanning" stuck
            with self.lock:
                self.total = self.checked
            raise

    def snapshot(self, present=None) -> dict:
        """Progress and issues. `present`, when given, is {path: size} of the
        files still in the library; issues for files gone since are left out."""
        with self.lock:
            issues = []
            for path, row in self.cache.items():
                issue = row.get("issue") if isinstance(row, dict) else None
                if not issue or (present is not None and path not in present):
                    continue
                issues.append({"path": path, **issue, "size": row.get("size", 0)})
            issues.sort(key=lambda item: (item["severity"] != "error", item["path"].lower()))
            return {
                "scanning": self.scanning,
                "checked": self.checked,
                "total": self.total,
                "scannedAt": self.scanned_at,
                "issues": issues,
            }


PLAYBACK_ROW_LIMIT = 200


def _browser(ua) -> str:
    ua = ua if isinstance(ua, str) else ""
    if "Firefox/" in ua:
        return "Firefox"
    if "Edg/" in ua:
        return "Edge"
    if "Chrome/" in ua or "CriOS/" in ua:
        return "Chrome"
    if "Safari/" in ua:
        return "Safari"
    return ""


def playback_summary(log_path: Path, present) -> list:
    """playback.jsonl per file, newest first: how often it failed, froze or
    lost its connection, and what the browser said last. Only files still in
    the library (`present`), and only files with a failure worth showing."""
    rows = {}
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for line in lines:
        try:
            event = json.loads(line)
        except ValueError:
            continue  # a line half-written while we read
        if not isinstance(event, dict):
            continue
        path, kind = event.get("path"), event.get("kind")
        # "recovered" is a freeze that fixed itself: not a problem.
        if not isinstance(path, str) or kind not in {"error", "frozen", "resume", "slow-load"} or path not in present:
            continue
        row = rows.setdefault(path, {"path": path, "errors": 0, "networkErrors": 0, "freezes": 0, "resumes": 0,
                                     "slowLoads": 0, "lastKind": None, "lastCode": None, "lastMessage": None,
                                     "lastAt": None, "browser": ""})
        code = event.get("error") if isinstance(event.get("error"), int) else None
        if kind == "error":
            row["errors"] += 1
            if code == 2:
                row["networkErrors"] += 1
            row["lastCode"] = code
            row["lastMessage"] = event.get("errorMessage") if isinstance(event.get("errorMessage"), str) else None
        elif kind == "frozen":
            row["freezes"] += 1
        elif kind == "resume":
            row["resumes"] += 1
        else:
            row["slowLoads"] += 1
        at = event.get("at") if isinstance(event.get("at"), str) else None
        if kind != "slow-load" or row["lastKind"] is None:
            row["lastKind"] = kind
            row["lastAt"] = at
            row["browser"] = _browser(event.get("ua")) or row["browser"]
    shown = [row for row in rows.values() if row["errors"] or row["freezes"] or row["resumes"]]
    shown.sort(key=lambda row: row["lastAt"] or "", reverse=True)
    return shown[:PLAYBACK_ROW_LIMIT]
