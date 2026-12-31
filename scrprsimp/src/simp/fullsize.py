"""The address of the original, for a picture a post shows small or under an old name.

Posts often embed a host's smaller copy: pbs.twimg.com without ?name=orig gives
at most 1200 px, i0.wp.com is a resizing proxy in front of the real site, and
jpg5-style hosts keep .md./.th. copies next to the file. fullsize_url() works
the original's address out from the posted one, without asking anyone; an
address it does not know comes back unchanged.

The rules can be wrong for a single picture (deleted, or never stored bigger),
so the address as posted stays with the link (MediaLink.posted) and is tried
when the original is not there.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import imagesize

# GoonBox under its earlier names (cyberdrop-dl 10.10, crawlers/goonbox.py):
# the ids and file names stayed the same, but the old addresses now answer
# with a web page or a 403.
GOONBOX_OLD = (
    "host.church", "jpg.homes", "jpg.church", "jpg.fish", "jpg.fishing", "jpg.pet", "jpeg.pet",
    "jpg1.su", "jpg2.su", "jpg3.su", "jpg4.su", "jpg5.su", "jpg6.su", "jpg7.cr", "selti-delivery.ru",
)
GOONBOX = "goonbox.cr"
GOONBOX_FILES = "cuckcapital.cr"

_IMAGE_NAME = re.compile(r"\.(?:jpe?g|png|webp|gif|avif|bmp)$", re.I)
_TWITTER = re.compile(
    r"(/(?:media|ext_tw_video_thumb|amplify_video_thumb|tweet_video_thumb)/.+?)(?:\.(jpe?g|png|webp))?(?::[a-z]+)?", re.I)


def _goonbox(host: str, path: str) -> str | None:
    old = next((d for d in GOONBOX_OLD if host == d or host.endswith("." + d)), None)
    if old is None:
        return None
    server = host[: -len(old)].rstrip(".")
    if re.fullmatch(r"simp\d*", server):
        return f"https://{server}.{GOONBOX_FILES}{path}"
    m = re.fullmatch(r"/(img|image|a|album)/([^/]+)/?", path)
    if m and server in ("", "www") and not _IMAGE_NAME.search(m[2]):
        # /img/<name>.<id> and /img/<id> are the same page
        return f"https://{GOONBOX}/{'img' if m[1].startswith('i') else 'a'}/{m[2].rsplit('.', 1)[-1]}"
    return None


def _step(url: str) -> str:
    parts = urlparse(url)
    host, path = (parts.hostname or "").lower(), parts.path
    if parts.scheme not in ("http", "https") or not host:
        return url

    if host == "pbs.twimg.com":
        m = _TWITTER.fullmatch(path)
        if not m:  # profile pictures and banners have no ?name=
            return url
        ext = (m[2] or (parse_qs(parts.query).get("format") or ["jpg"])[0]).lower()
        # The original is stored as .jpg or .png; .webp exists only for the small ones.
        return f"https://{host}{m[1]}.{'png' if ext == 'png' else 'jpg'}?name=orig"

    if re.fullmatch(r"i(\d+|-[a-z]+)?\.bunkrr?\.[a-z]+", host):
        # Bunkr's former picture servers (i8.bunkr.ru, i-burger.bunkr.ru) are
        # gone; the picture's page still opens under the same name.
        m = re.fullmatch(r"/([^/]+)", path)
        if m and _IMAGE_NAME.search(m[1]):
            return f"https://bunkr.cr/f/{m[1]}"

    if re.fullmatch(r"i\d\.wp\.com", host):
        # https://i0.wp.com/<site>/<path>?w=300&ssl=1: everything in the query is
        # for the proxy, except q, which holds the site's own query.
        m = re.fullmatch(r"/([a-z0-9-]+(?:\.[a-z0-9-]+)+)(/.+)", path, re.I)
        if m:
            own = (parse_qs(parts.query).get("q") or [""])[0]
            return f"https://{m[1]}{m[2]}" + (f"?{own}" if own else "")

    if host == "preview.redd.it" and _IMAGE_NAME.search(path):
        # /<id>.jpg or /<title>-v0-<id>.jpg, always resized
        return "https://i.redd.it/" + path.rsplit("/", 1)[-1].rsplit("-", 1)[-1]

    m = re.fullmatch(r"t(\d+)\.pixhost\.(?:to|cc|org)", host)
    if m and path.startswith("/thumbs/"):
        return f"https://img{m[1]}.pixhost.cc/images/{path.removeprefix('/thumbs/')}"

    m = re.fullmatch(r"thumbs(\d*)\.imgbox\.com", host)
    if m:
        return f"https://images{m[1]}.imgbox.com" + re.sub(r"_[a-z](\.\w+)$", r"_o\1", path)

    moved = _goonbox(host, path)
    if moved:
        return moved

    # jpg5-style hosts: file.md.jpg and file.th.jpg next to file.jpg
    bigger = re.sub(r"\.(?:md|th)(?=[./])", "", path)
    return parts._replace(path=bigger).geturl() if bigger != path else url


def fullsize_url(url: str) -> str:
    """The address of the original of the picture at url (url itself if unknown)."""
    for _ in range(4):  # a proxy may wrap an address with a rule of its own
        bigger = _step(url)
        if bigger == url:
            break
        url = bigger
    return url


def picture_size(path: Path) -> tuple[int, int]:
    """(width, height) read from the file's header, (0, 0) when it has none."""
    try:
        width, height = imagesize.get(str(path))
    except Exception:  # a damaged header must never stop a download
        return 0, 0
    return (width, height) if width > 0 and height > 0 else (0, 0)


def is_bigger_copy(new: Path, old: Path) -> bool:
    """True when new can be old's picture in more pixels: the same shape, or
    old is a square crop that fits in it. False whenever that is not certain."""
    (w, h), (old_w, old_h) = picture_size(new), picture_size(old)
    if not w or not old_w or w * h <= old_w * old_h:
        return False
    if old_w == old_h:
        return min(w, h) >= old_w
    # Either way up: a camera's rotation can be baked into one of them.
    return any(abs(w / h - shape) <= 0.03 * shape for shape in (old_w / old_h, old_h / old_w))
