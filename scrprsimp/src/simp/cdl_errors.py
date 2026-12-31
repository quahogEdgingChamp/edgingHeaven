"""What cyberdrop-dl could not download, and whether asking again can help.

cyberdrop-dl exits 0 however many files it failed on. It only lists them, in
CSV files it starts afresh on every run, so they are read right after it ends.
"""
from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urlparse

from .hosts import site_of

# Deleted from its site.
GONE = "gone"
# A site, or a kind of page, that cyberdrop-dl has nothing for.
UNREADABLE = "unreadable"
# The host was busy or the connection broke: worth asking again in the same run.
BUSY = "busy"
# Refused, or a page that could not be read (a site that is down shows its
# front page instead of the picture): asking again at once changes nothing.
REFUSED = "refused"

NO_SUPPORT = "no support for this site"
NO_ROOM = "Insufficient Free Space"
_BROKE_OFF = re.compile(r"time ?out|timed out|connect|reset|clientos|payload|corrupted|curl error", re.I)


@dataclass(frozen=True)
class HostFailure:
    link: str  # the thread's link it belongs to: what to hand over again
    file: str  # the file or page that failed
    reason: str  # in cyberdrop-dl's words: "403 Forbidden"
    kind: str  # GONE, UNREADABLE, BUSY or REFUSED


def _kind(reason: str, downloading: bool) -> str:
    m = re.match(r"(\d{3})\b", reason) or re.search(r"\((\d{3})\)", reason)
    status = int(m[1]) if m else 0
    if reason in ("Unknown URL path", NO_SUPPORT):
        return UNREADABLE
    if status == 404 or (status == 410 and not downloading):
        return GONE
    # 410 for a file: TurboVid's download addresses run out while they wait
    # their turn, and asking again gets a new one. 509: the day's quota is used up.
    if status in (408, 410, 425, 429) or (status >= 500 and status != 509):
        return BUSY
    return BUSY if not status and _BROKE_OFF.search(reason) else REFUSED


def _page(url: str) -> str:
    """A link without what may differ between two spellings of it."""
    parts = urlparse(url)
    return f"{parts.netloc.lower()}{parts.path.rstrip('/')}?{parts.query}"


def _name(url: str) -> str:
    """A link's last part: the id on the hosts cyberdrop-dl knows, whichever of
    a host's domains or page addresses (/embed/<id>, /d/<id>) it is written with."""
    return unquote(urlparse(url).path.rstrip("/").rsplit("/", 1)[-1]) or url


def read_failures(paths: dict[str, Path], links: list[str]) -> list[HostFailure]:
    """The failures of the cyberdrop-dl run that just ended.

    paths: see download.cdl_paths. links: the list the run was given; a failed
    file is traced back to the link it came from (an album, or its own page)."""
    given: dict[str, str] = {}
    for link in links:
        given.setdefault(_page(link), link)
        given.setdefault(_name(link), link)
    found: dict[tuple[str, str, str], HostFailure] = {}
    for log in ("log_download_errors", "log_scrape_errors", "log_unsupported"):
        try:
            with paths[log].open(encoding="utf-8", errors="replace", newline="") as fh:
                rows = list(csv.DictReader(fh))
        except FileNotFoundError:
            continue
        for row in rows:
            file = row.get("url") or ""
            # origin: the album the file is in. referer: the file's own page.
            places = [place for place in (row.get("origin"), row.get("referer"), file) if place]
            if not places:
                continue
            # The very same address first: on some sites every link ends alike.
            keys = [_page(place) for place in places] + [_name(place) for place in places]
            link = next((given[key] for key in keys if key in given), places[0])
            reason = " ".join((row.get("error") or NO_SUPPORT).split())
            address = urlparse(file)  # without the query: a signature there differs every time
            found[link, address.netloc, address.path] = HostFailure(
                link, file, reason, _kind(reason, log == "log_download_errors"))
    return list(found.values())


def describe(failures: list[HostFailure], most: int = 3) -> str:
    """'156 from bunkr (403 Forbidden), 3 from turbo.cr (503 Service Unavailable)'"""
    counts = Counter((site_of(f.link), f.reason) for f in failures).most_common()
    words = [f"{n} from {site} ({reason})" for (site, reason), n in counts[:most]]
    rest = sum(n for _, n in counts[most:])
    return ", ".join(words + ([f"{rest} more"] if rest else []))
