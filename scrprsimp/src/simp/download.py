from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlparse

import httpx
from bs4 import BeautifulSoup
from rich.console import Console
from rich.progress import BarColumn, Progress, TextColumn, TimeElapsedColumn

from . import archives, unpack_worker
from .cdl_errors import BUSY, GONE, NO_ROOM, UNREADABLE, HostFailure, describe, read_failures
from .config import Config
from .content import ContentIndex, complete_files, swap_in
from .filters import Budget, RunFilter
from .fullsize import fullsize_url, is_bigger_copy
from .hosts import MediaKind, MediaLink, blocked_extensions, is_excluded_url, link_to_dict, links_from_rows
from .index import DownloadIndex, index_path
from .net import MEDIA_ACCEPT, ThreadClients, bounded_results, retry_after_seconds
from .space import DriveFull, check_space
from .util import ensure_dir, polite_sleep, sanitize_filename, thread_slug_from_url

# soft_wrap: a long line stays one line in job logs (the page wraps it)
console = Console(soft_wrap=True)

_FILENAME_RE = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^\";]+)"?', re.I)
_HTML_TYPES = {"text/html", "application/xhtml+xml"}


class FileTooLarge(Exception):
    """The actual decoded body exceeded the configured size limit."""


def _filename_from_response(url: str, response: httpx.Response) -> str:
    cd = response.headers.get("content-disposition", "")
    m = _FILENAME_RE.search(cd)
    if m:
        return sanitize_filename(unquote(m.group(1).strip()))

    path = urlparse(str(response.url)).path
    name = unquote(path.rstrip("/").split("/")[-1] or "")
    # XenForo attachments often look like: foo.12345/  or foo-jpg.12345
    if not name or name.isdigit():
        name = unquote(urlparse(url).path.rstrip("/").split("/")[-1] or "file")
    name = sanitize_filename(name)
    if "." not in name:
        ctype = response.headers.get("content-type", "").split(";")[0].strip().lower()
        ext_map = {
            "image/jpeg": ".jpg",
            "image/jpg": ".jpg",
            "image/png": ".png",
            "image/gif": ".gif",
            "image/webp": ".webp",
            "video/mp4": ".mp4",
            "video/webm": ".webm",
            "application/pdf": ".pdf",
            "application/zip": ".zip",
        }
        name += ext_map.get(ctype, "")
    return name


def image_from_page(html: str, base: str) -> str | None:
    """Full-size image URL on an image-host viewer page (jpg5 /img/, pixhost /show/, imgbox)."""
    soup = BeautifulSoup(html, "lxml")
    for selector, attr in (
        ("img#img", "src"),  # imgbox
        ("img#image", "src"),  # pixhost
        ("meta[property='og:image']", "content"),  # jpg5 / chevereto hosts
        ("link[rel='image_src']", "href"),
    ):
        el = soup.select_one(selector)
        if el and el.get(attr):
            return urljoin(base, el[attr])
    return None


def _refusal(r: httpx.Response, link: MediaLink, otherwise: str) -> str:
    """Why there is no file: the forum's own words on its error page, if any
    ("This attachment cannot be shown at this time. ...")."""
    if link.source != "attachment" or r.headers.get("content-type", "").split(";")[0].strip().lower() not in _HTML_TYPES:
        return otherwise
    r.read()
    # Not its notices about JavaScript or an old browser, which every page has.
    message = BeautifulSoup(r.text, "lxml").select_one(".blockMessage:not(.blockMessage--important)")
    words = " ".join(message.get_text(" ", strip=True).split()) if message else ""
    return f"the forum says: {words[:160]}" if words else otherwise


def _track_line(model: str, link: MediaLink, *, status: str, detail: str = "") -> str:
    page = f"p.{link.thread_page}" if link.thread_page else "p.?"
    host = urlparse(link.url).hostname or "?"
    extra = f" | {detail}" if detail else ""
    return (
        f"    [{status}] {model} | thread {page} | {link.kind.value} | "
        f"{link.source} | {host}{extra}"
    )


def _report(label: str, link: MediaLink, status: str, detail: str) -> tuple[str, str]:
    # The Downloads page knows three kinds of line: ok, skip and fail.
    shown = "ok" if status in ("small", "better") else status
    # markup=False: rich would read "[ok]" (and brackets in file names) as tags
    console.print(_track_line(label, link, status=shown, detail=detail), markup=False, highlight=False)
    if status == "fail":
        console.print(f"         {link.url}", markup=False, highlight=False)
    return status, detail


def direct_download_one(
    client: httpx.Client,
    link: MediaLink,
    dest_dir: Path,
    cfg: Config,
    index: DownloadIndex,
    retries: int = 4,
    *,
    url: str | None = None,
    aliases: tuple[str, ...] | list[str] = (),
    model: str = "",
    only: str = "",
    budget: Budget | None = None,
    save_as: str | None = None,
) -> tuple[str, str]:
    """
    Download one direct link. Returns (status, detail):
      ok / skip / fail — detail is the filename or the failure reason
      small            — ok, but only in the size the post shows (link.posted)
      better           — the full size took the place of a smaller copy here
      page             — link is an image-host viewer page; detail is the image URL on it
      limit            — the model's budget of new files (--max-files) is spent

    only= skips a file whose name shows it is the other type, without
    recording it, so a later run without the filter still gets it.

    url= fetches that URL on link's behalf (the image found on its page);
    aliases are more page links that resolved to the same image.

    save_as= stores the file under that path inside dest_dir (e.g.
    "Twitter/2026-11-13 123 1.jpg") instead of the name the host gives it.

    A smaller copy saved by an earlier run is replaced where it is, under its
    own name. If the original cannot be had, link.posted is saved instead; it
    counts as the full size only when the host says there is no other.
    """
    ensure_dir(dest_dir)
    label = model or dest_dir.name
    target = url or link.url
    record_as = list(dict.fromkeys([target, link.url, *aliases]))
    # A smaller copy of this picture that is here already: by its address the
    # same picture (sure), or the one the post shows around the link.
    sure = here = None
    if cfg.download.skip_existing:
        for u in record_as:
            have = index.done(u)
            if have:
                name = have.relative_to(index.folder).as_posix()
                index.record(name, *record_as)
                return _report(label, link, "skip", name)
        if any(index.is_gone(u, link.posted) for u in record_as):
            return _report(label, link, "skip", "downloaded before, no longer here")
        sure = next((p for u in record_as if (p := index.small(u))), None)
        here = sure or index.small(target, link.posted)

    def fetch(address: str, names: list[str], **more) -> _Answer:
        return _fetch(client, link, address, dest_dir, cfg, index, names, only=only, budget=budget, save_as=save_as, **more)

    is_page = url is None and link.kind == MediaKind.IMAGE
    if here is not None:
        got = fetch(target, record_as, follow=is_page, retries=min(retries, 2), here=here, sure=sure is not None)
        if got.status == "fail":
            name = here.relative_to(index.folder).as_posix()
            if got.final:
                index.record(name, *record_as)  # nothing bigger there: not asked again
            why = "no bigger one" if got.final else "still the smaller copy"
            got = _Answer("skip", f"{name} ({why}: {got.detail})")
    else:
        got = fetch(target, record_as, follow=is_page, retries=retries)
    if got.status == "fail" and link.posted and link.posted != target:
        # Recorded as the picture itself only when the original is really not
        # there. After a time-out or an overloaded host, the next run finds a
        # smaller copy (above) and asks for the original again.
        posted = fetch(link.posted, [link.posted, *record_as] if got.final else [link.posted], retries=retries)
        if posted.status == "ok":
            got = _Answer("small", posted.detail)
        elif posted.status != "fail":
            got = posted
        elif posted.detail != got.detail:
            got = _Answer("fail", f"{got.detail}, and as posted: {posted.detail}")
    if got.status in ("page", "limit"):
        return got[:2]
    return _report(label, link, got.status, got.detail)


class _Answer(NamedTuple):
    status: str
    detail: str
    final: bool = True  # of a failure: asking again will not change it


def _fetch(
    client: httpx.Client,
    link: MediaLink,
    target: str,
    dest_dir: Path,
    cfg: Config,
    index: DownloadIndex,
    record_as: list[str],
    *,
    retries: int,
    follow: bool = False,
    here: Path | None = None,
    sure: bool = False,
    only: str = "",
    budget: Budget | None = None,
    save_as: str | None = None,
) -> _Answer:
    """Get the file at one address, with retries, into the model folder.

    follow: a web page there may be an image host's viewer page.
    here, sure: see _keep."""
    if sure:
        budget = None  # it can only take the place of the old file
    reuse = cfg.download.skip_existing
    content = index.content if cfg.download.deduplicate and reuse else None
    blocked = blocked_extensions(cfg.download.exclude_extensions)
    last = ""
    for attempt in range(1, retries + 1):
        try:
            with client.stream(
                "GET",
                target,
                headers={"Accept": MEDIA_ACCEPT},
                follow_redirects=True,
                timeout=120.0,
            ) as r:
                if r.status_code == 429 or r.status_code >= 500:
                    last = _refusal(r, link, f"HTTP {r.status_code}")
                    time.sleep(retry_after_seconds(r, attempt, base=5.0, cap=60.0))
                    continue
                if r.status_code >= 400:
                    return _Answer("fail", _refusal(r, link, f"HTTP {r.status_code}"))

                ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype in _HTML_TYPES:
                    # Only image links follow their viewer page: for a video the
                    # page's og:image is just a thumbnail (fileditch, …).
                    if not follow:
                        return _Answer("fail", _refusal(r, link, "got a web page, not media"))
                    r.read()
                    image = image_from_page(r.text, str(r.url))
                    if not image or image == target:
                        return _Answer("fail", "web page with no image on it")
                    return _Answer("page", image)

                name = save_as or _filename_from_response(target, r)
                if any(name.lower().endswith(ext) for ext in blocked):
                    return _Answer("skip", f"{name} (excluded)")
                if cfg.archives.unpack and archives.is_archive(name):
                    # Unpacked only from cyberdrop-dl's staging folder, never here.
                    return _Answer("skip", f"{name} (archive from a direct link)")
                if RunFilter(only=only).wrong_file(name):
                    return _Answer("skip", f"{name} (not {only})")

                cl = r.headers.get("content-length", "")
                # Compressed bodies don't match Content-Length once decoded.
                encoded = r.headers.get("content-encoding", "identity") != "identity"
                expected = int(cl) if cl.isdigit() and not encoded else None
                limit = cfg.download.max_file_bytes
                if limit and expected is not None and expected > limit:
                    return _Answer("skip", f"{name} (too large: {expected} B)")
                check_space(cfg, dest_dir, expected or 0)

                name, have = index.claim(target, name, expected, reuse=reuse, verify_content=content is not None)
                if have:
                    index.record(name, *record_as)
                    return _Answer("skip", name)
                if budget is not None and not budget.take():
                    index.release(name)
                    return _Answer("limit", "")

                dest = dest_dir / name
                tmp = dest_dir / (name + ".part")
                try:
                    size, digest = _write_body(r, tmp, cfg, name, expected)
                    kept, how = _keep(tmp, dest, digest, content, here, sure)
                except BaseException as exc:
                    tmp.unlink(missing_ok=True)
                    index.release(name)
                    if budget is not None:
                        budget.give_back()
                    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
                        raise DriveFull(f"Drive full: no space left for {name}.") from exc
                    raise
                index.release(name)
                name = kept.relative_to(dest_dir).as_posix()
                index.record(name, *record_as)
                if how == "ok":
                    return _Answer("ok", f"{name} ({size} B)")
                if budget is not None:  # no file more than before
                    budget.give_back()
                if how == "better":
                    return _Answer("better", f"{name} ({size} B)")
                return _Answer("skip", f"{name} (no bigger one)" if how == "same" else f"duplicate content → {name}")
        except DriveFull:
            raise
        except FileTooLarge as exc:
            return _Answer("skip", str(exc))
        except (httpx.TransportError, OSError) as exc:
            last = str(exc) or exc.__class__.__name__
            # Errno 11 / transient CDN blips — back off and retry.
            polite_sleep(0.4 * attempt, 0.8 * attempt)
        except Exception as exc:
            return _Answer("fail", str(exc))
    return _Answer("fail", last, final=False)


def _write_body(r: httpx.Response, tmp: Path, cfg: Config, name: str, expected: int | None) -> tuple[int, str]:
    """The response's body into tmp: (size, SHA-256)."""
    limit = cfg.download.max_file_bytes
    tmp.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    written = checked = 0
    with tmp.open("wb") as fh:
        for chunk in r.iter_bytes(1024 * 256):
            if limit and written + len(chunk) > limit:
                raise FileTooLarge(f"{name} (too large: more than {limit} B)")
            fh.write(chunk)
            digest.update(chunk)
            written += len(chunk)
            if written - checked >= 8 * 1024 * 1024:  # hosts that sent no size
                check_space(cfg, tmp.parent)
                checked = written
    size = tmp.stat().st_size
    if expected is not None and size != expected:
        raise OSError(f"incomplete: got {size} of {expected} B")
    return size, digest.hexdigest()


def _keep(
    tmp: Path, dest: Path, digest: str, content: ContentIndex | None, here: Path | None, sure: bool
) -> tuple[Path, str]:
    """Put a finished download in its place: (the file that has it now, how).

    here: a smaller copy that is in the folder already. The new file takes its
    place if it is bigger ("better"). If it is not, the old one stays when both
    are surely the same picture ("same"); if not, this is a file of its own."""
    if here is not None:
        if is_bigger_copy(tmp, here):
            if content is None:
                swap_in(tmp, here)
                return here, "better"
            kept = content.replace(tmp, here, digest)
            return kept, "better" if kept == here else "duplicate"
        if sure:
            tmp.unlink()
            return here, "same"
    if content is None:
        tmp.replace(dest)
        return dest, "ok"
    kept, duplicate = content.finish(tmp, dest, digest)
    return kept, "duplicate" if duplicate else "ok"


@dataclass
class DirectResult:
    ok: int = 0
    skipped: int = 0
    better: int = 0  # smaller copies replaced by their full size
    small: int = 0  # of ok: only the smaller copy could be had
    failed: list[tuple[MediaLink, str]] = field(default_factory=list)
    full: str = ""  # set when the drive reserve stopped the batch


def download_direct_batch(
    client: httpx.Client,
    links: list[MediaLink],
    dest_dir: Path,
    cfg: Config,
    index: DownloadIndex,
    *,
    model: str = "",
    only: str = "",
    budget: Budget | None = None,
    fetch: dict[str, tuple[str, str]] | None = None,
) -> DirectResult:
    """Download non-CDL links with a small thread pool.

    fetch: link URL → (the URL to download it from, path to save it as). The
    link URL is what the index remembers it by (Twitter: the post's photo
    permalink, which stays the same when the media address changes)."""
    res = DirectResult()
    if not links:
        return res
    workers = max(1, min(cfg.scrape.concurrency, 4))
    label = model or dest_dir.name
    # The reserve was reached: files not started yet are left for the next run.
    full = threading.Event()

    def tally(status: str, detail: str, group: list[MediaLink]) -> None:
        # A group is several page links that turned out to show one image:
        # the first carries the result, the rest are duplicates of it.
        if status in ("stopped", "limit"):
            return
        if status == "fail":
            res.failed.extend((link, detail) for link in group)
            return
        if status in ("ok", "small"):
            res.ok += 1
            res.small += status == "small"
        elif status == "better":
            res.better += 1
        else:
            res.skipped += 1
        res.skipped += len(group) - 1

    with ThreadClients(client, httpx.Timeout(120.0, connect=30.0)) as clients, Progress(
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("direct downloads", total=len(links))

        def job(
            link: MediaLink, url: str | None = None, aliases: list[str] | None = None
        ) -> tuple[str, str]:
            if full.is_set():
                return "stopped", ""
            polite_sleep(0.05, 0.25)
            save_as = None
            if fetch and link.url in fetch:
                url, save_as = fetch[link.url]
            try:
                return direct_download_one(
                    clients.get(), link, dest_dir, cfg, index,
                    url=url, aliases=aliases or [], model=label,
                    only=only, budget=budget, save_as=save_as,
                )
            except DriveFull as exc:
                if not full.is_set():
                    res.full = str(exc)
                    full.set()
                return "stopped", str(exc)

        with ThreadPoolExecutor(max_workers=workers) as pool:
            # Pass 1: every link. Viewer pages only report the image they show;
            # pass 2 fetches those after the direct images are on disk, so a page
            # and the thumbnail it duplicates can't race into two copies.
            pages: dict[str, list[MediaLink]] = {}

            def remaining_links():
                seen = set()
                for link in links:
                    if full.is_set() or (budget is not None and budget.spent()):
                        break
                    if link.url in seen:
                        res.skipped += 1
                        progress.advance(task)
                        continue
                    seen.add(link.url)
                    yield link

            for link, (status, detail) in bounded_results(pool, job, remaining_links(), workers):
                if status == "page":
                    pages.setdefault(detail, []).append(link)
                    continue
                tally(status, detail, [link])
                progress.advance(task)

            def page_groups():
                for item in pages.items():
                    if full.is_set() or (budget is not None and budget.spent()):
                        break
                    yield item

            def fetch_group(item):
                image, group = item
                full = fullsize_url(image)  # the page may show a smaller copy too
                first = group[0] if full == image else replace(group[0], posted=image)
                return job(first, full, [l.url for l in group[1:]])

            for (_, group), (status, detail) in bounded_results(pool, fetch_group, page_groups(), workers):
                tally(status, detail, group)
                progress.advance(task, len(group))

    return res


def export_url_list(path: Path, urls: list[str]) -> None:
    ensure_dir(path.parent)
    path.write_text("\n".join(urls) + ("\n" if urls else ""), encoding="utf-8")


def read_url_list(path: Path) -> list[str]:
    """The links in such a list; none when there is no list."""
    return path.read_text(encoding="utf-8").split() if path.is_file() else []


def cdl_paths(cfg: Config) -> dict[str, Path]:
    """Project-local cyberdrop-dl paths (not ~/.local)."""
    root = ensure_dir(cfg.resolve(cfg.paths.cdl_dir))
    logs = ensure_dir(root / "logs")
    return {
        "root": root,
        # cyberdrop-dl's own config.yaml and fallbacks (CDL_APPDATA_FOLDER)
        "appdata": root / "appdata",
        "db": root / "cyberdrop.db",
        "cache": root / "cache.json",
        "logs": logs,
        "log_main": logs / "downloader.log",
        "log_download_errors": logs / "download_errors.csv",
        "log_scrape_errors": logs / "scrape_errors.csv",
        "log_unsupported": logs / "unsupported_urls.csv",
        "log_dedupe": logs / "dedupe.csv",
        # Settings with no working command-line flag (see run_cyberdrop_dl)
        "config": root / "simp-cdl.yaml",
    }


# What cyberdrop-dl counts as media (constants.FileExt.MEDIA in 10.x), plus
# .avif and .bmp, photos it files under "other". With archives on, its
# --no-non-media is off, so the regex below keeps everything else out.
CDL_MEDIA_EXT = frozenset({
    ".gif", ".gifv", ".heic", ".jfif", ".jif", ".jpe", ".jpeg", ".jpg", ".jxl", ".png", ".svg", ".tif",
    ".tiff", ".webp", ".avif", ".bmp",
    ".3gp", ".avchd", ".avi", ".f4v", ".flv", ".m2ts", ".m4p", ".m4v", ".mkv", ".mov", ".mp2", ".mp4",
    ".mpe", ".mpeg", ".mpg", ".mpv", ".mts", ".ogg", ".ogv", ".qt", ".swf", ".ts", ".webm", ".wmv",
    ".flac", ".m4a", ".mka", ".mp3", ".wav",
})


def cdl_exclude_regex(exclude: list[str] | None, keep_archives: frozenset[str] = frozenset()) -> str | None:
    """cyberdrop-dl --filename-regex-exclude for the configured extensions (None = keep all).

    keep_archives: archive extensions this run unpacks. They are let through,
    and so that nothing else that is not media comes with them, so is only
    a name ending in media or one of them. Multi-part RARs never are."""
    exts = sorted(e.lstrip(".") for e in blocked_extensions(exclude) - keep_archives)
    parts = []
    if exts:
        # (\.|$) also catches split archives like .7z.001
        parts.append(r"\.(" + "|".join(re.escape(e) for e in exts) + r")(\.|$)")
    if keep_archives:
        allowed = sorted(e.lstrip(".") for e in CDL_MEDIA_EXT | keep_archives)
        parts.append(r"^(?!.*\.(" + "|".join(re.escape(e) for e in allowed) + r")$)")
        parts.append(r"\.part\d+\.rar$")
    return "(?i)" + "|".join(parts) if parts else None


CDL_START = Path(__file__).with_name("launch") / "cyberdrop_dl_simp.py"


def cdl_command(resolved: str) -> list[str]:
    """How to start the cyberdrop-dl command found at resolved: through
    launch/cyberdrop_dl_simp.py, which corrects what the installed version gets
    wrong, run by the Python the command names in its first line. A command
    that is not a Python script is started as it is."""
    try:
        with open(resolved, "rb") as fh:
            first = fh.readline(4096)
    except OSError:
        return [resolved]
    python = first[2:].decode("utf-8", "replace").strip() if first.startswith(b"#!") else ""
    if os.path.isabs(python) and "python" in os.path.basename(python) and os.access(python, os.X_OK):
        return [python, str(CDL_START)]
    return [resolved]


def run_cyberdrop_dl(
    cfg: Config,
    urls_file: Path,
    download_dir: Path,
    *,
    only: str = "",
    stop: threading.Event | None = None,
    parallel: int = 0,
    staging: bool = False,
    gentle: bool = False,
) -> int:
    """Invoke cyberdrop-dl on a URL list. Returns process exit code.

    staging: download_dir is the staging folder, so archives may come too
    (see archives.py); straight into a model folder they never do.

    only= "images" / "videos" skips the other type inside albums (it is not
    marked done, so a later run gets it). Setting stop ends the run early, as
    Ctrl-C would (its .part files stay for the next run). parallel > 0 lowers
    how many files it fetches at once (its default is 15). gentle: few files at
    once with pauses between them, for hosts that were busy."""
    bin_name = cfg.download.cyberdrop_dl_bin
    resolved = shutil.which(bin_name) or shutil.which("cyberdrop-dl-patched") or shutil.which("cyberdrop")
    if not resolved:
        console.print(
            "[yellow]cyberdrop-dl not found on PATH.[/]\n"
            "  Install:  pipx install cyberdrop-dl-patched\n"
            "  Or set download.use_cyberdrop_dl = false to skip."
        )
        return 127

    ensure_dir(download_dir)
    paths = cdl_paths(cfg)
    # CDL requires --cache-file / log paths to already exist (errors out otherwise).
    if not paths["cache"].is_file():
        paths["cache"].write_text("{}", encoding="utf-8")
    for log_path in (paths["log_main"], paths["log_dedupe"]):
        if not log_path.is_file():
            log_path.touch()
    # What failed is read from these afterwards (cdl_errors.py). Emptied here:
    # a run that stops before it starts them afresh must not leave the last one's.
    for log_path in (paths["log_download_errors"], paths["log_scrape_errors"], paths["log_unsupported"]):
        log_path.write_bytes(b"")
    if not paths["db"].is_file():
        paths["db"].touch()
    # cyberdrop-dl 10.10's `--hashing off` crashes its argument parser (IndexError
    # in cyclopts, exit 1 before any download), so hashing goes in a config file.
    # Quoted: a bare YAML `off` is the boolean false.
    paths["config"].write_text('hashing:\n  mode: "off"\n', encoding="utf-8")

    # Keep db/cache/logs inside the project instead of ~/.local/share/cyberdrop-dl
    cmd = [
        *cdl_command(resolved),
        "download",
        "--config-file",
        str(paths["config"]),
        "-i",
        str(urls_file),
        "-o",
        str(download_dir),
        "--db",
        str(paths["db"]),
        "--cache-file",
        str(paths["cache"]),
        "--logs.folder",
        str(paths["logs"]),
        "--log-file",
        str(paths["log_main"]),
        "--logs.files.download-errors",
        str(paths["log_download_errors"]),
        "--logs.files.scrape-errors",
        str(paths["log_scrape_errors"]),
        "--logs.files.unsupported",
        str(paths["log_unsupported"]),
        "--logs.files.dedupe",
        str(paths["log_dedupe"]),
        "--ui",
        "disabled",
        "--subfolders.no-create",
        "--logs.console-level",
        "WARNING",
        "--logs.level",
        "INFO",
        "--logs.no-http-traffic",
    ]
    # simp owns verification. CDL's deduper searches its global DB across
    # models; its redundant hashes are turned off in paths["config"] (URL
    # history is independent).
    cmd.append("--no-auto-dedupe")
    keep_archives = archives.supported(cfg) if staging else frozenset()
    if not keep_archives:
        # Skip archives / non-media inside host albums
        cmd.append("--no-non-media")
    if gentle:
        parallel = min(parallel or CDL_GENTLE, CDL_GENTLE)
        cmd.extend(["--downloads.per-domain", "2", "--delay", "1", "--jitter", "2"])
    if parallel:
        cmd.extend(["--downloads", str(min(parallel, CDL_PARALLEL))])
    if only == "images":
        cmd.append("--no-videos")
    elif only == "videos":
        cmd.append("--no-images")
    exclude = cdl_exclude_regex(cfg.download.exclude_extensions, keep_archives)
    if exclude:
        cmd.extend(["--filename-regex-exclude", exclude])
    if cfg.download.min_free_bytes:
        # cyberdrop-dl skips (not fails) files that would cross it.
        cmd.extend(["--min-free-space", str(cfg.download.min_free_bytes)])
    limit = cfg.download.max_file_bytes
    if limit:
        for kind in ("image", "video", "audio", "non_media"):
            cmd.extend([f"--{kind}.size.max", str(limit)])
    cookies = cfg.resolve(cfg.auth.cookies_file)
    if cookies.is_file():
        cmd.extend(["--cookies", str(cookies)])
    # Without this cyberdrop-dl also writes config.yaml, cache and logs under
    # ~/.config, ~/.cache and ~/.local/state, which a sandboxed service (read-only
    # home) cannot. Keep them with the rest of its state; an explicit
    # CDL_APPDATA_FOLDER in the environment still wins.
    env = dict(os.environ)
    env.setdefault("CDL_APPDATA_FOLDER", str(paths["appdata"]))
    # Without the interpreter in front: the page shows the first word's name.
    console.print(f"[bold]Running[/] {' '.join(cmd[cmd.index('download') - 1:])}")
    try:
        proc = subprocess.Popen(cmd, env=env)
    except FileNotFoundError:
        console.print(f"[red]Could not execute {resolved}[/]")
        return 127
    try:
        while True:
            try:
                return proc.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
            if stop is not None and stop.is_set():
                console.print("  enough new files: stopping cyberdrop-dl")
                return _end_cyberdrop_dl(proc)
    except BaseException:
        # Ctrl-C / cancel from the web page: the signal reached it too. Give it
        # a moment to shut down, then make sure it is gone.
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        raise


def _end_cyberdrop_dl(proc: subprocess.Popen) -> int:
    """Ctrl-C first (it shuts down cleanly), then SIGTERM, then SIGKILL."""
    for send, wait in ((lambda: proc.send_signal(signal.SIGINT), 20), (proc.terminate, 10), (proc.kill, 10)):
        if proc.poll() is not None:
            break
        send()
        try:
            proc.wait(timeout=wait)
        except subprocess.TimeoutExpired:
            continue
    # Stopped on purpose: not a failure to retry.
    return 0


# Hosts that download slowly through cyberdrop-dl: its Bunkr downloader takes
# one file at a time from each Bunkr server (server_lock in its bunkr.py, as
# Bunkr refuses more), often under 1 MB/s. With --slow-later a model's links to
# them wait in state/later/<model>.txt for `simp later`, so every other host's
# files (for this and the next models) land first.
SLOW_HOSTS = ("bunkr",)


def is_slow_host(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    return any(name in host for name in SLOW_HOSTS)


def later_path(cfg: Config, slug: str) -> Path:
    return cfg.resolve(cfg.paths.state_dir) / "later" / f"{slug}.txt"


def later_slugs(cfg: Config) -> list[str]:
    folder = cfg.resolve(cfg.paths.state_dir) / "later"
    return sorted(p.stem for p in folder.glob("*.txt")) if folder.is_dir() else []


def later_only(cfg: Config, slug: str) -> str:
    """The type filter (--only) of the run that saved a model's later list."""
    try:
        only = later_path(cfg, slug).with_suffix(".only").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return only if only in ("images", "videos") else ""


def _save_later(cfg: Config, slug: str, links: list[MediaLink], filt: RunFilter | None = None) -> None:
    """Keep a model's slow-host links for `simp later` (none: forget the old list).

    A run that took only part of the thread adds to a list saved with the same
    type filter instead of replacing it. A list for another type is replaced:
    its links are not recorded as done, so the next run of the thread queues
    them again."""
    path = later_path(cfg, slug)
    only = filt.only if filt else ""
    urls = [link.url for link in links]
    if filt is not None and filt.active and path.is_file() and later_only(cfg, slug) == only:
        urls = list(dict.fromkeys(path.read_text(encoding="utf-8").split() + urls))
    if not urls:
        path.unlink(missing_ok=True)
        path.with_suffix(".only").unlink(missing_ok=True)
        return
    export_url_list(path, urls)
    if only:
        path.with_suffix(".only").write_text(only + "\n", encoding="utf-8")
    else:
        path.with_suffix(".only").unlink(missing_ok=True)
    console.print(f"  later: {len(urls)} Bunkr links saved for the end ({path.name}); `simp later` downloads them")


def drop_excluded(cfg: Config, urls_file: Path) -> bool:
    """Take config exclude_urls out of a saved URL list (one written before
    the link was excluded). False when nothing is left: the list is removed."""
    urls = urls_file.read_text(encoding="utf-8").split()
    kept = [url for url in urls if not is_excluded_url(url, cfg.download.exclude_urls)]
    if len(kept) < len(urls):
        console.print(f"  excluded: {len(urls) - len(kept)} links in download.exclude_urls skipped")
        export_url_list(urls_file, kept)
    if not kept:
        urls_file.unlink(missing_ok=True)
    return bool(kept)


def partition_links(links: list[MediaLink]) -> tuple[list[MediaLink], list[MediaLink]]:
    """Split into (cdl_links, direct_links)."""
    cdl: list[MediaLink] = []
    direct: list[MediaLink] = []
    for link in links:
        if link.prefer_cdl:
            cdl.append(link)
        else:
            direct.append(link)
    return cdl, direct


def model_folder(cfg: Config, thread_url: str, title: str = "") -> Path:
    """Always name folders from the URL slug (model-name), never 'Thread …'.

    Layout:
      whereto.txt set  → <whereto>/<models_subdir>/<slug>/
      otherwise        → <download_dir>/<slug>/   (default: ./downloads/<slug>/)
    """
    slug = thread_slug_from_url(thread_url)
    return ensure_dir(cfg.models_root() / slug)


def _queue_cdl(cfg: Config, slug: str, cdl_links: list[MediaLink]) -> Path:
    """Write state/cdl_<slug>.txt (+ .jsonl provenance sidecar) for cyberdrop-dl."""
    state = ensure_dir(cfg.resolve(cfg.paths.state_dir))
    per_thread = state / f"cdl_{slug}.txt"
    export_url_list(per_thread, [l.url for l in cdl_links])
    # Sidecar with thread-page provenance for host URLs (CDL can't print this).
    meta = state / f"cdl_{slug}.jsonl"
    with meta.open("w", encoding="utf-8") as fh:
        for link in cdl_links:
            fh.write(
                json.dumps(
                    {
                        "model": slug,
                        "thread_page": link.thread_page,
                        "kind": link.kind.value,
                        "source": link.source,
                        "url": link.url,
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    console.print(
        f"  queued {len(cdl_links)} host URLs for cyberdrop-dl ({per_thread.name})"
    )
    # One tracking line per host URL so you can grep thread pages.
    for link in cdl_links:
        console.print(_track_line(slug, link, status="cdl", detail=link.url[:80]), markup=False, highlight=False)
    return per_thread


@dataclass
class ModelResult:
    slug: str
    ok: int = 0
    skipped: int = 0
    better: int = 0  # smaller copies replaced by their full size
    failed: list[tuple[MediaLink, str]] = field(default_factory=list)
    cdl_exit: int | None = None  # None = cyberdrop-dl not run
    # What cyberdrop-dl was given: link → its type filter ("images", "videos", "").
    cdl_links: dict[str, str] = field(default_factory=dict)
    host_failed: list[HostFailure] = field(default_factory=list)  # to retry
    host_lost: list[HostFailure] = field(default_factory=list)  # deleted, or cyberdrop-dl cannot open it

    @property
    def cdl_failed(self) -> bool:
        return self.cdl_exit not in (None, 0)


def failed_path(cfg: Config, slug: str) -> Path:
    return cfg.resolve(cfg.paths.state_dir) / "failed" / f"{slug}.jsonl"


def failed_slugs(cfg: Config) -> list[str]:
    folder = cfg.resolve(cfg.paths.state_dir) / "failed"
    return sorted(p.stem for p in folder.glob("*.jsonl")) if folder.is_dir() else []


def write_failures(
    cfg: Config,
    thread_url: str,
    result: ModelResult,
    *,
    tried: set[str] | None = None,
) -> None:
    """Record what failed for `simp retry`; remove the file once nothing has.

    A "direct" row is one file. A "cdl" row is one link cyberdrop-dl did not get
    all files from, or, without "url", the whole list of the model's last run
    (state/cdl_<model>.txt), when cyberdrop-dl itself broke off.

    tried: the addresses a run that took only part of the thread looked at.
    Earlier failures outside them stay listed (the run said nothing about those)."""
    path = failed_path(cfg, result.slug)
    rows = [
        {"via": "direct", "thread": thread_url, "reason": reason, **link_to_dict(link)}
        for link, reason in result.failed
    ]
    if tried is not None and path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                old = json.loads(line)
            except ValueError:
                continue
            if old.get("via") == "direct" and fullsize_url(old.get("url") or "") not in tried:
                rows.append(old)
            elif old.get("via") == "cdl" and any(url not in result.cdl_links for url in _cdl_row_links(cfg, result.slug, old)):
                rows.append(old)
    whole = {"via": "cdl", "thread": thread_url, "exit": result.cdl_exit, "only": next(iter(result.cdl_links.values()), "")}
    if result.cdl_failed and set(_cdl_row_links(cfg, result.slug, whole)) == set(result.cdl_links):
        rows.append(whole)
    else:
        broke_off = f"cyberdrop-dl exited {result.cdl_exit}"
        files: dict[str, list[str]] = {link: [] for link in result.cdl_links} if result.cdl_failed else {}
        for failure in result.host_failed:
            files.setdefault(failure.link, []).append(failure.reason)
        for link, reasons in files.items():
            rows.append({
                "via": "cdl", "thread": thread_url, "url": link, "only": result.cdl_links.get(link, ""),
                "files": len(reasons), "reason": max(reasons, key=reasons.count) if reasons else broke_off,
            })
    if not rows:
        path.unlink(missing_ok=True)
        return
    ensure_dir(path.parent)
    path.write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )


def _cdl_row_links(cfg: Config, slug: str, row: dict) -> list[str]:
    """The links a "cdl" row of the failed list stands for (see write_failures)."""
    if row.get("url"):
        return [row["url"]]
    return read_url_list(cfg.resolve(cfg.paths.state_dir) / f"cdl_{slug}.txt")


def _run_direct(
    client: httpx.Client,
    cfg: Config,
    slug: str,
    dest: Path,
    links: list[MediaLink],
    result: ModelResult,
    *,
    only: str = "",
    budget: Budget | None = None,
) -> None:
    console.print(f"  direct: {len(links)} files → {dest}")
    index = DownloadIndex.for_model(cfg, slug)
    d = download_direct_batch(client, links, dest, cfg, index, model=slug, only=only, budget=budget)
    result.ok, result.skipped, result.better, result.failed = d.ok, d.skipped, d.better, d.failed
    console.print(
        f"  direct done: [green]{d.ok} ok[/] / {d.skipped} skipped / "
        f"[red]{len(d.failed)} fail[/]"
        + (f" · {d.better} smaller copies replaced by their full size" if d.better else "")
    )
    if d.small:
        console.print(f"  {d.small} saved only in the size the post shows: the host did not give the original")
    if budget is not None and budget.spent():
        console.print("  [bold]enough new files[/] (--max-files): the rest is left for another run")
    if d.full:
        raise DriveFull(d.full)


# While cyberdrop-dl runs, finished files move into the model folder this often,
# once nothing has touched them for CDL_SETTLED_SECONDS.
CDL_PUBLISH_EVERY = 15.0
CDL_SETTLED_SECONDS = 30.0


# With --max-files, how often finished files are counted while cyberdrop-dl
# runs. It then fetches no more files at once than may still come (at most its
# default 15): files in flight when it is stopped can still finish.
CDL_COUNT_EVERY = 1.0
CDL_PARALLEL = 15

# What a busy host refused (503, 429, a timeout) is asked for again in the same
# run: after each of these pauses (seconds), at most CDL_GENTLE files at once,
# and only as long as the pass before still brought some in.
CDL_AGAIN_AFTER = (20.0, 60.0, 120.0)
CDL_GENTLE = 3


def _cdl_passes(
    cfg: Config,
    urls_file: Path,
    out: Path,
    result: ModelResult,
    *,
    stop: threading.Event | None = None,
    **options,
) -> int:
    """Run cyberdrop-dl on a list, then again, slower, on what a busy host or a
    broken connection cost, as long as that brings files in (CDL_AGAIN_AFTER).
    What is still missing afterwards goes into result. Returns the exit code."""
    given = read_url_list(urls_file)
    only = options.get("only", "")
    result.cdl_links.update(dict.fromkeys(given, only))
    paths = cdl_paths(cfg)
    if stop is not None:
        options["stop"] = stop
    code = run_cyberdrop_dl(cfg, urls_file, out, **options)
    failures = read_failures(paths, given)
    again_file = cfg.resolve(cfg.paths.state_dir) / f"cdl_{result.slug}.again.txt"
    try:
        for pause in CDL_AGAIN_AFTER:
            busy = [f for f in failures if f.kind == BUSY]
            if code or not busy or (stop is not None and stop.is_set()) or any(f.reason == NO_ROOM for f in failures):
                break
            console.print(f"  {len(busy)} files to ask for again, slower, in {pause:.0f} s: {describe(busy)}")
            if stop is None:
                time.sleep(pause)
            elif stop.wait(pause):
                break
            links = list(dict.fromkeys(f.link for f in busy))
            export_url_list(again_file, links)
            code = run_cyberdrop_dl(cfg, again_file, out, gentle=True, **options)
            if code:
                break
            # A link asked for again (an album) was gone through completely:
            # this pass says what is still missing from it.
            failures = [f for f in failures if f.link not in links] + read_failures(paths, links)
            if sum(f.kind == BUSY for f in failures) >= len(busy):
                break
    finally:
        again_file.unlink(missing_ok=True)
    lost = {kind: [f for f in failures if f.kind == kind] for kind in (GONE, UNREADABLE)}
    failed = [f for f in failures if f.kind not in lost]
    result.host_failed += failed
    result.host_lost += lost[GONE] + lost[UNREADABLE]
    for failure in failed:  # one that could not be traced back to a link given
        result.cdl_links.setdefault(failure.link, only)
    if failed:
        console.print(f"  [red]failed: {len(failed)} files:[/] {describe(failed)}")
    if lost[GONE]:
        console.print(f"  deleted from their site: {describe(lost[GONE])}")
    if lost[UNREADABLE]:
        console.print(f"  links cyberdrop-dl cannot open: {describe(lost[UNREADABLE])}")
    return code


def _run_cdl(
    cfg: Config,
    urls_file: Path,
    dest: Path,
    result: ModelResult,
    rerun: str = "",
    *,
    only: str = "",
    budget: Budget | None = None,
) -> None:
    """budget: new files the model may still get. Files are counted as they
    finish in the staging folder, and cyberdrop-dl is stopped once there are
    enough. Small files can finish faster than it stops, so only as many as the
    budget allows move into the library; the rest wait in the staging folder
    and come in first with the model's next download. Without a staging folder
    there is nothing to count by.

    Albums often hold a picture twice, in full and as a thumbnail. Pictures
    named like a small copy wait until cyberdrop-dl got through its list, and
    are left out if the full one came too (unpack_worker.small_copies)."""
    console.print(f"  cyberdrop-dl → {dest}")
    if cfg.download.deduplicate and cfg.download.skip_existing:
        models = cfg.models_root().resolve()
        staging_root = (cfg.resolve(cfg.paths.cdl_staging_dir) if cfg.paths.cdl_staging_dir
                        else models.parent / f".{models.name}.simp-incoming").resolve()
        if staging_root == models or staging_root.is_relative_to(models):
            raise RuntimeError("paths.cdl_staging_dir must be outside the media library")
        ensure_dir(staging_root)
        if staging_root.stat().st_dev != dest.stat().st_dev:
            raise RuntimeError("paths.cdl_staging_dir must be on the download drive")
        staging = staging_root / result.slug
        if staging.is_symlink():
            raise RuntimeError(f"Staging folder must not be a symlink: {staging}")
        ensure_dir(staging)
        index = ContentIndex(cfg.resolve(cfg.paths.state_dir) / "content" / f"{result.slug}.jsonl", dest)

        cap = budget.left if budget is not None else None
        before = result.ok
        unpack_work = staging_root / ".unpack" / result.slug

        def drop_small_copies():
            files, sizes = [], []
            for folder in (staging, dest):
                for path in complete_files(folder):
                    try:
                        sizes.append((path.relative_to(folder).as_posix(), path.stat().st_size))
                    except FileNotFoundError:
                        continue
                    files.append(path)
            small = [files[i] for i in unpack_worker.small_copies(sizes)
                     if files[i].is_relative_to(staging) and unpack_worker.named_small(files[i].name)]
            for path in small:
                path.unlink(missing_ok=True)
            if small:
                result.skipped += len(small)
                console.print(f"  left out {len(small)} small copies of pictures that came in full")

        def publish(settled: float = 0.0, finished: bool = False):
            # Archives turn into the photos and videos in them first; one
            # that is still here waits for space or to settle.
            archives.unpack_waiting(cfg, staging, unpack_work, only=only, settled=settled)
            if finished and any(unpack_worker.named_small(p.name) for p in complete_files(staging)):
                drop_small_copies()
            for incoming in complete_files(staging):
                if archives.is_archive(incoming) or (not finished and unpack_worker.named_small(incoming.name)):
                    continue
                if cap is not None and result.ok - before >= cap:
                    return
                try:
                    # cyberdrop-dl still sets the date just after renaming its .part
                    if settled and time.time() - incoming.stat().st_ctime < settled:
                        continue
                    kept, duplicate = index.finish(incoming, dest / incoming.relative_to(staging))
                except FileNotFoundError:
                    continue
                if duplicate:
                    result.skipped += 1
                    console.print(f"  duplicate content → {kept.relative_to(dest)}")
                else:
                    result.ok += 1

        # Move finished files in while it runs, so the library gets them as they
        # land instead of after the last (often slow) video.
        stop = threading.Event()
        enough = threading.Event()

        def publish_while_running():
            last = time.monotonic()
            while not stop.wait(CDL_COUNT_EVERY if budget is not None else CDL_PUBLISH_EVERY):
                if budget is None or time.monotonic() - last >= CDL_PUBLISH_EVERY:
                    last = time.monotonic()
                    try:
                        publish(settled=CDL_SETTLED_SECONDS)
                    except OSError as exc:
                        console.print(f"  [yellow]could not move a finished file yet:[/] {exc}")
                if budget is not None and not enough.is_set():
                    waiting = sum(1 for p in complete_files(staging) if not unpack_worker.named_small(p.name))
                    if result.ok - before + waiting >= budget.left:
                        enough.set()

        publish()  # recover completed files from an interrupted run first
        mover = threading.Thread(target=publish_while_running, name="cdl-publish", daemon=True)
        mover.start()
        finished = False
        try:
            extra = {"stop": enough, "parallel": budget.left} if budget is not None else {}
            result.cdl_exit = _cdl_passes(cfg, urls_file, staging, result, only=only, staging=True, **extra)
            finished = result.cdl_exit == 0 and not enough.is_set()
        finally:
            stop.set()
            mover.join()
            publish(finished=finished)
        if budget is not None:
            budget.left = max(0, budget.left - (result.ok - before))
        waiting = sum(1 for _ in complete_files(staging))
        if waiting:
            console.print(f"  {waiting} more finished files wait in {staging} for the next download of {result.slug}")
    else:
        result.cdl_exit = _cdl_passes(cfg, urls_file, dest, result, only=only)
    if result.cdl_failed:
        console.print(
            f"  [yellow]cyberdrop-dl exited {result.cdl_exit}.[/] "
            f"Its links are kept: `{rerun or f'simp retry {result.slug}'}` runs it again"
        )


def download_model(
    client: httpx.Client,
    thread_url: str,
    title: str,
    links: list[MediaLink],
    cfg: Config,
    slow_later: bool = False,
    filt: RunFilter | None = None,
) -> ModelResult:
    """Direct downloads, then cyberdrop-dl, into the model's folder. With
    slow_later, links to SLOW_HOSTS are saved for `simp later` instead.

    filt: what this run takes (see filters.py); links are already chosen and
    ordered by it. Its type also applies inside albums, and max_files caps the
    new files (Bunkr then runs now, not later, so the cap covers it).

    Raises DriveFull when the drive reaches the reserve; what was not fetched
    is not recorded anywhere, so the next run for this thread fetches it."""
    filt = filt or RunFilter()
    budget = Budget(filt.max_files) if filt.max_files else None
    slug = thread_slug_from_url(thread_url)
    check_space(cfg, cfg.models_root())
    dest = model_folder(cfg, thread_url, title)
    # Edging Heaven reads this line to add new files to its library as they land.
    console.print(f"Model folder: {dest}")
    excluded = [link for link in links if is_excluded_url(link.url, cfg.download.exclude_urls)]
    if excluded:
        console.print(f"  excluded: {len(excluded)} links in download.exclude_urls skipped")
        links = [link for link in links if link not in excluded]
    adopt_existing(cfg, slug, dest, links)
    # From now on the index exists, even if only cyberdrop-dl downloads: the
    # adoption above is for folders from before it, and must not run again
    # after a run that took only some pages or one type.
    index = index_path(cfg, slug)
    if not index.exists():
        ensure_dir(index.parent)
        index.touch()
    result = ModelResult(slug)
    cdl_links, direct_links = partition_links(links)
    if slow_later and budget is None:
        _save_later(cfg, slug, [link for link in cdl_links if is_slow_host(link.url)], filt)
        cdl_links = [link for link in cdl_links if not is_slow_host(link.url)]
    elif cdl_links and cfg.download.use_cyberdrop_dl and not filt.active:
        # This run takes every host again, so an older saved list is covered.
        later_path(cfg, slug).unlink(missing_ok=True)
        later_path(cfg, slug).with_suffix(".only").unlink(missing_ok=True)
    tried = {link.url for link in links} if filt.active else None

    try:
        if cfg.download.use_direct and direct_links:
            _run_direct(client, cfg, slug, dest, direct_links, result, only=filt.only, budget=budget)
        if cdl_links and budget is not None and budget.spent():
            console.print(f"  {len(cdl_links)} host links left for another run (enough new files)")
        elif cdl_links:
            urls_file = _queue_cdl(cfg, slug, cdl_links)
            if cfg.download.use_cyberdrop_dl:
                check_space(cfg, dest)
                _run_cdl(cfg, urls_file, dest, result, only=filt.only, budget=budget)
                check_space(cfg, dest)  # it skipped what did not fit: stop here too
    except DriveFull:
        # Files never tried are not failures; only record the real ones.
        result.host_failed = [f for f in result.host_failed if f.reason != NO_ROOM]
        if result.failed or result.cdl_failed or result.host_failed:
            write_failures(cfg, thread_url, result, tried=tried)
        raise
    write_failures(cfg, thread_url, result, tried=tried)
    return result


_ATTACHMENT_NAME = re.compile(r"(.+)-(jpe?g|png|gif|webp|avif|mp4|m4v|mov|webm)\.\d+", re.I)


def guess_filename(url: str) -> str | None:
    """The file name a direct link most likely saved as, without asking the host."""
    last = unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1])
    m = _ATTACHMENT_NAME.fullmatch(last)  # XenForo: /attachments/photo-jpg.123/ → photo.jpg
    if m:
        last = f"{m.group(1)}.{m.group(2)}"
    name = sanitize_filename(last)
    return name if "." in name else None


def adopt_existing(cfg: Config, slug: str, dest: Path, links: list[MediaLink]) -> None:
    """First run for a model downloaded before simp kept state/done/<model>.jsonl.

    Files already in the folder are recorded under their URLs (no request
    needed). Direct links from thread pages that earlier run covered (the
    highest page in its state/cdl_<model>.jsonl, or of a file found here) but
    whose file is not in the folder count as deleted, so with
    redownload_missing = false they are not fetched again. Newer pages
    download as usual."""
    if index_path(cfg, slug).exists():
        return
    try:
        # name → path inside the model folder (cyberdrop-dl files sit in subfolders)
        on_disk = {p.name.lower(): p.relative_to(dest).as_posix() for p in dest.rglob("*") if p.is_file()}
    except OSError:
        return
    if not on_disk:
        return
    covered = 0
    sidecar = cfg.resolve(cfg.paths.state_dir) / f"cdl_{slug}.jsonl"
    if sidecar.is_file():
        for line in sidecar.read_text(encoding="utf-8").splitlines():
            try:
                covered = max(covered, int(json.loads(line).get("thread_page") or 0))
            except (ValueError, AttributeError):
                continue
    index = DownloadIndex.for_model(cfg, slug)
    adopted, unmatched = 0, []
    for link in links:
        if link.prefer_cdl:
            continue
        name = next((n for u in (link.url, link.posted) if (n := guess_filename(u)) and n.lower() in on_disk), None)
        if name:
            if not cfg.download.deduplicate:
                index.record(on_disk[name.lower()], link.url)
            adopted += 1
            covered = max(covered, link.thread_page or 0)
        else:
            unmatched.append(link)
    gone = [link.url for link in unmatched if covered and link.thread_page and link.thread_page <= covered]
    index.mark_gone(gone)
    found_detail = "existing files to verify" if cfg.download.deduplicate else "files recorded"
    console.print(
        f"  earlier download found: {adopted} {found_detail}, {len(gone)} older links not in the folder "
        f"treated as deleted (thread pages 1-{covered}), {len(unmatched) - len(gone)} newer to fetch"
    )


def later_model(cfg: Config, slug: str) -> ModelResult:
    """Download the slow-host links saved by --slow-later. The list is dropped
    once cyberdrop-dl gets through it, and kept when it stops early (Ctrl-C,
    a crash, a full drive), so the next `simp later` goes on with it:
    cyberdrop-dl skips what it finished and resumes its .part files.

    Files it got through to but could not have join the model's failures, for
    `simp retry`. They must not stay in this list: Edging Heaven takes a list
    written while this runs for a new one, and would start this again for ever."""
    urls_file = later_path(cfg, slug)
    check_space(cfg, cfg.models_root())
    dest = ensure_dir(cfg.models_root() / slug)
    console.print(f"Model folder: {dest}")
    result = ModelResult(slug)
    if not cfg.download.use_cyberdrop_dl:
        console.print("  [yellow]download.use_cyberdrop_dl is off: nothing downloads these.[/]")
        result.cdl_exit = 1
        return result
    if not drop_excluded(cfg, urls_file):
        return result
    check_space(cfg, dest)
    only = later_only(cfg, slug)
    _run_cdl(cfg, urls_file, dest, result, rerun=f"simp later {slug}", only=only)
    check_space(cfg, dest)
    if not result.cdl_failed:
        write_failures(cfg, "", result, tried=set())
        urls_file.unlink(missing_ok=True)
        urls_file.with_suffix(".only").unlink(missing_ok=True)
    return result


def retry_model(client: httpx.Client, cfg: Config, slug: str) -> ModelResult:
    """Re-run whatever state/failed/<slug>.jsonl lists."""
    path = failed_path(cfg, slug)
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    thread_url = next((r["thread"] for r in rows if r.get("thread")), "")
    check_space(cfg, cfg.models_root())
    dest = ensure_dir(cfg.models_root() / slug)
    console.print(f"Model folder: {dest}")
    result = ModelResult(slug)
    # Stopped for space: the list stays as it was, and the next retry reruns it.
    _retry_rows(client, cfg, slug, dest, rows, result)
    write_failures(cfg, thread_url, result)
    return result


def smaller_copies(cfg: Config, slug: str) -> list[MediaLink]:
    """Links to the originals of pictures here that came as a smaller copy."""
    links = links_from_rows(DownloadIndex.for_model(cfg, slug).small_ones())
    return [link for link in links if not link.prefer_cdl and not is_excluded_url(link.url, cfg.download.exclude_urls)]


def fullsize_model(client: httpx.Client, cfg: Config, slug: str) -> ModelResult:
    """Replace a model's smaller copies by their originals. The next download
    of its thread does the same; this needs no crawl, as the done list has
    the addresses."""
    check_space(cfg, cfg.models_root())
    dest = cfg.models_root() / slug
    console.print(f"Model folder: {dest}")
    result = ModelResult(slug)
    _run_direct(client, cfg, slug, dest, smaller_copies(cfg, slug), result)
    return result


def _retry_rows(client: httpx.Client, cfg: Config, slug: str, dest: Path, rows: list[dict], result: ModelResult) -> None:
    """Rerun one model's failed direct files, then its failed cyberdrop-dl run."""
    direct = links_from_rows(
        [r for r in rows if r.get("via") == "direct"],
        exclude_extensions=cfg.download.exclude_extensions,
    )
    direct = [link for link in direct if not is_excluded_url(link.url, cfg.download.exclude_urls)]
    # An address that failed here may be one cyberdrop-dl takes by now (an
    # image host that moved, see fullsize.py).
    moved, direct = partition_links(direct)
    if direct:
        _run_direct(client, cfg, slug, dest, direct, result)

    if moved and not cfg.download.use_cyberdrop_dl:
        result.failed.extend((link, "needs cyberdrop-dl") for link in moved)
        moved = []
    # One cyberdrop-dl run per type filter the failed runs had: usually one.
    lists: dict[str, list[str]] = {}
    for row in rows:
        if row.get("via") == "cdl":
            lists.setdefault(row.get("only") or "", []).extend(_cdl_row_links(cfg, slug, row))
    if moved:
        lists.setdefault("", []).extend(link.url for link in moved)
    urls_file = cfg.resolve(cfg.paths.state_dir) / f"cdl_{slug}.retry.txt"
    try:
        for only, urls in lists.items():
            export_url_list(urls_file, list(dict.fromkeys(urls)))
            if not urls or not drop_excluded(cfg, urls_file):
                continue  # all excluded now: nothing left to fail
            if not cfg.download.use_cyberdrop_dl:
                result.cdl_links.update(dict.fromkeys(urls, only))  # cannot run them: they stay listed
                result.cdl_exit = 1
                continue
            before = result.cdl_exit or 0
            check_space(cfg, dest)
            _run_cdl(cfg, urls_file, dest, result, only=only)
            result.cdl_exit = result.cdl_exit or before
            check_space(cfg, dest)
    finally:
        urls_file.unlink(missing_ok=True)
