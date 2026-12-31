"""Pictures come in full size where the host has it: addresses worked out from
the posted ones, the posted copy when the original is not there, and copies
from earlier runs replaced where they are."""
import json
import os
import struct

import httpx
import pytest

import simp.cli as cli
import simp.download as download
from simp.config import Config
from simp.download import direct_download_one, download_direct_batch, download_model, failed_path, retry_model
from simp.filters import Budget, RunFilter, parse_thread_pages
from simp.fullsize import fullsize_url, is_bigger_copy, picture_size
from simp.hosts import classify_url, link_to_dict, links_from_rows
from simp.index import DownloadIndex, index_path

THREAD_URL = "https://simpcity.cr/threads/model.1/"
SMALL = "https://pbs.twimg.com/media/X.jpg"
FULL = "https://pbs.twimg.com/media/X.jpg?name=orig"


def png(width: int, height: int, filler: bytes = b"p") -> bytes:
    """Enough of a PNG to have a size."""
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I4sII", 13, b"IHDR", width, height) + b"\x08\x02\0\0\0" + filler * (width * height // 1000)


class Host:
    """Answers by address: bytes, a status code, or a list of answers in turn."""

    def __init__(self):
        self.answers, self.hits = {}, []

    def __setitem__(self, url, answer):
        self.answers[url] = answer

    def handler(self, request):
        url = str(request.url)
        self.hits.append(url)
        answer = self.answers.get(url, 404)
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, int):
            return httpx.Response(answer)
        if isinstance(answer, str):
            return httpx.Response(200, headers={"content-type": "text/html"}, text=answer)
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, headers={"content-type": "image/jpeg"}, content=answer)

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))


class OneClient:
    """Stands in for ThreadClients, which opens connections of its own."""

    def __init__(self, client, timeout):
        self.client = client

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def get(self):
        return self.client


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "retry_after_seconds", lambda *a, **k: 0)
    monkeypatch.setattr(download, "polite_sleep", lambda *a: None)
    monkeypatch.setattr(download, "ThreadClients", OneClient)
    cfg = Config(root=tmp_path)
    cfg.download.redownload_missing = False  # deleted files stay deleted
    return cfg


@pytest.fixture
def host():
    return Host()


@pytest.fixture
def folder(cfg):
    path = cfg.models_root() / "model"
    path.mkdir(parents=True)
    return path


def get(cfg, host, link, folder, **more):
    """One download with the state of a new run."""
    with host.client() as client:
        return direct_download_one(client, link, folder, cfg, DownloadIndex.for_model(cfg, "model"), **more)


def had_small(cfg, folder, data=png(120, 90), url=SMALL, name="X.jpg"):
    """An earlier run saved the copy the post shows."""
    (folder / name).write_bytes(data)
    DownloadIndex.for_model(cfg, "model").record(name, url)
    return folder / name


# ---- the rules


def test_bunkrs_former_picture_servers():
    """Posts from 2022-24 show pictures straight from servers that are gone;
    the picture's page has the same name (checked on 23 links, 2026-12-30)."""
    page = "https://bunkr.cr/f/"
    assert fullsize_url("https://i8.bunkr.ru/Screenshot_1-gSlyoCKR.png") == page + "Screenshot_1-gSlyoCKR.png"
    assert fullsize_url("https://i-burger.bunkr.ru/1536x2048_ab-k7NwGWPj.jpeg?x=1") == page + "1536x2048_ab-k7NwGWPj.jpeg"
    assert fullsize_url("https://i.bunkr.ru/a.jpg") == page + "a.jpg"
    for same in ("https://i-wiener.bunkr.ru/thumbs/bc9e.png", "https://cdn9.bunkr.ru/x.mp4", "https://bunkr.cr/f/abc", "https://i8.bunkr.ru/"):
        assert fullsize_url(same) == same
    link = classify_url("https://i8.bunkr.ru/a-gSlyoCKR.png")
    assert link.prefer_cdl and link.url == page + "a-gSlyoCKR.png" and link.posted == "https://i8.bunkr.ru/a-gSlyoCKR.png"


@pytest.mark.parametrize("posted,full", [
    # Twitter: without name=orig at most 1200 px; the original is a jpg or png
    (SMALL, FULL),
    ("https://pbs.twimg.com/media/X?format=jpg&name=small", FULL),
    ("https://pbs.twimg.com/media/X.jpg:large", FULL),
    ("https://pbs.twimg.com/media/X?format=webp&name=900x900", FULL),
    ("https://pbs.twimg.com/media/X?format=png&name=medium", "https://pbs.twimg.com/media/X.png?name=orig"),
    (FULL, None),
    ("https://pbs.twimg.com/profile_images/1/a_400x400.jpg", None),
    ("https://video.twimg.com/ext_tw_video/1/pu/vid/720x1280/a.mp4?tag=12", None),
    # WordPress' resizing proxy, also around an address with a rule of its own
    ("https://i0.wp.com/site.example/p/a.jpg?w=300&ssl=1", "https://site.example/p/a.jpg"),
    ("https://i2.wp.com/pbs.twimg.com/media/X.jpg?w=300", FULL),
    ("https://i0.wp.com/nohost", None),
    # reddit
    ("https://preview.redd.it/my-title-v0-abc12.jpg?width=640&s=1", "https://i.redd.it/abc12.jpg"),
    ("https://preview.redd.it/abc12.png?width=640", "https://i.redd.it/abc12.png"),
    ("https://i.redd.it/abc12.jpg", None),
    # image hosts with a server of their own for thumbnails
    ("https://t97.pixhost.to/thumbs/12/34_a.jpg", "https://img97.pixhost.cc/images/12/34_a.jpg"),
    ("https://thumbs2.imgbox.com/40/4d/abcDEF_t.jpg", "https://images2.imgbox.com/40/4d/abcDEF_o.jpg"),
    # copies next to the file
    ("https://host.example/a/pic.md.jpg", "https://host.example/a/pic.jpg"),
    ("https://host.example/a/pic.th.png?x=1", "https://host.example/a/pic.png?x=1"),
    ("https://site.md/a/pic.jpg", None),
    # GoonBox under its old names
    ("https://jpg5.su/img/some-name.AbC1", "https://goonbox.cr/img/AbC1"),
    ("https://www.jpg6.su/img/AbC1", "https://goonbox.cr/img/AbC1"),
    ("https://jpg.church/album/set.AbC1/", "https://goonbox.cr/a/AbC1"),
    ("https://simp6.jpg5.su/images3/pic.md.jpg", "https://simp6.cuckcapital.cr/images3/pic.jpg"),
    ("https://notjpg5.su/img/AbC1", None),
    ("https://goonbox.cr/img/AbC1", None),
    # nothing to do
    ("https://host.example/pic.jpg", None),
    ("not a url", None),
    ("", None),
])
def test_fullsize_url(posted, full):
    assert fullsize_url(posted) == (full or posted)
    assert fullsize_url(fullsize_url(posted)) == fullsize_url(posted)


def test_bigger_copy_needs_more_pixels_of_the_same_shape(tmp_path):
    def file(name, *size):
        (tmp_path / name).write_bytes(png(*size) if size else b"not a picture")
        return tmp_path / name

    small = file("small", 1200, 882)
    assert picture_size(small) == (1200, 882)
    assert is_bigger_copy(file("full", 4032, 2962), small)
    assert is_bigger_copy(file("turned", 2962, 4032), small)
    assert not is_bigger_copy(small, small)
    assert not is_bigger_copy(file("tiny", 600, 441), small)
    assert not is_bigger_copy(file("other", 4000, 1000), small)
    assert not is_bigger_copy(file("broken"), small) and not is_bigger_copy(small, tmp_path / "broken")
    assert not is_bigger_copy(small, tmp_path / "missing")
    crop = file("crop", 300, 300)
    assert is_bigger_copy(small, crop) and not is_bigger_copy(file("strip", 4000, 200), crop)


def test_links_carry_the_posted_address(tmp_path):
    link = classify_url(SMALL, "bbimage")
    assert (link.url, link.posted, link.prefer_cdl) == (FULL, SMALL, False)
    assert classify_url(FULL).posted == ""
    # an old image-host address is one for cyberdrop-dl now
    assert classify_url("https://jpg5.su/img/x.AbC").prefer_cdl
    # XenForo's 150 px previews are never media, its videos are
    assert classify_url("https://simp6.cuckcapital.cr/simpo/data/attachments/1/12-a.jpg?hash=x") is None
    assert classify_url("https://simpcity.cr/data/video/1/12-a.mp4").kind.value == "video"
    # state: saved with the link, and rows from before this get it too
    assert links_from_rows([link_to_dict(link)]) == [link]
    assert links_from_rows([{"url": SMALL, "source": "bbimage"}]) == [link]
    assert "posted" not in link_to_dict(classify_url(FULL))


# ---- one download


def test_new_picture_comes_in_full_size(cfg, host, folder):
    host[FULL], host[SMALL] = png(4000, 3000), png(1200, 900)
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "ok"
    assert host.hits == [FULL] and picture_size(folder / "X.jpg") == (4000, 3000)
    assert get(cfg, host, classify_url(SMALL), folder) == ("skip", "X.jpg") and len(host.hits) == 1


def test_original_not_there_leaves_the_posted_one_for_good(cfg, host, folder):
    host[SMALL] = png(1200, 900)
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "small"
    assert host.hits == [FULL, SMALL] and (folder / "X.jpg").is_file()
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "skip" and len(host.hits) == 2


@pytest.mark.parametrize("trouble", [503, httpx.ConnectTimeout("timed out")])
def test_original_out_of_reach_is_asked_for_again(cfg, host, folder, trouble):
    host[FULL], host[SMALL] = trouble, png(1200, 900)
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "small"
    # still nothing: the copy stays, and this is no failure
    status, detail = get(cfg, host, classify_url(SMALL), folder)
    assert status == "skip" and "still the smaller copy" in detail
    host[FULL] = png(4000, 3000)
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "better"
    assert [p.name for p in folder.iterdir()] == ["X.jpg"] and picture_size(folder / "X.jpg") == (4000, 3000)


def test_both_gone_is_one_failure(cfg, host, folder):
    assert get(cfg, host, classify_url(SMALL), folder) == ("fail", "HTTP 404")
    host[FULL] = 403
    assert get(cfg, host, classify_url(SMALL), folder) == ("fail", "HTTP 403, and as posted: HTTP 404")
    assert not list(folder.iterdir()) and not index_path(cfg, "model").exists()


@pytest.mark.parametrize("deduplicate", [True, False])
def test_smaller_copy_is_replaced_where_it_is(cfg, host, folder, deduplicate):
    cfg.download.deduplicate = deduplicate
    (folder / "set").mkdir()
    old = had_small(cfg, folder, name="set/X_1.jpg")
    os.utime(old, (1_700_000_000, 1_700_000_000))
    host[FULL] = png(4000, 3000)
    budget = Budget(1)
    assert get(cfg, host, classify_url(SMALL), folder, budget=budget)[0] == "better"
    assert picture_size(old) == (4000, 3000) and old.stat().st_mtime == 1_700_000_000
    assert [p for p in folder.rglob("*") if p.is_file()] == [old]
    assert not budget.spent()  # no new file
    assert get(cfg, host, classify_url(SMALL), folder) == ("skip", "set/X_1.jpg") and host.hits == [FULL]


def test_replaced_file_is_known_by_its_new_contents(cfg, host, folder):
    had_small(cfg, folder)
    host[FULL] = host["https://host.example/again.jpg"] = png(4000, 3000)
    get(cfg, host, classify_url(SMALL), folder)
    status, detail = get(cfg, host, classify_url("https://host.example/again.jpg"), folder)
    assert (status, detail) == ("skip", "duplicate content → X.jpg")


@pytest.mark.parametrize("answer,asked_again", [
    (png(120, 90, b"q"), False),    # the copy was the original's size already
    (png(4000, 1000), False),       # another shape: not the same picture
    (404, False),
    ("<html>a page</html>", False),
    (500, True),
])
def test_smaller_copy_stays_when_there_is_nothing_better(cfg, host, folder, answer, asked_again):
    old = had_small(cfg, folder)
    before = old.read_bytes()
    host[FULL] = answer
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "skip"
    assert [p.name for p in folder.iterdir()] == ["X.jpg"] and old.read_bytes() == before
    seen = len(host.hits)
    get(cfg, host, classify_url(SMALL), folder)
    assert (len(host.hits) > seen) is asked_again


def test_deleted_smaller_copy_stays_deleted(cfg, host, folder):
    had_small(cfg, folder).unlink()
    host[FULL] = png(4000, 3000)
    assert get(cfg, host, classify_url(SMALL), folder) == ("skip", "downloaded before, no longer here")
    assert not host.hits and not list(folder.iterdir())
    cfg.download.redownload_missing = True
    assert get(cfg, host, classify_url(SMALL), folder)[0] == "ok"


def test_original_that_is_here_already_leaves_the_copy_alone(cfg, host, folder):
    small = had_small(cfg, folder)
    (folder / "album").mkdir()
    (folder / "album/full.jpg").write_bytes(png(4000, 3000))
    host[FULL] = png(4000, 3000)
    assert get(cfg, host, classify_url(SMALL), folder) == ("skip", "duplicate content → album/full.jpg")
    assert small.read_bytes() == png(120, 90)


# ---- pictures inside a link


def wrapped(url, shown):
    return links_from_rows([{"url": url, "posted": shown}])[0]


def test_dead_link_leaves_the_picture_it_showed(cfg, host, folder):
    shown = "https://images2.imgbox.com/a/b/Z_o.jpg"
    host[shown] = png(900, 600)
    assert get(cfg, host, wrapped("https://imgbox.com/Z", shown), folder)[0] == "small"
    assert get(cfg, host, wrapped("https://imgbox.com/Z", shown), folder)[0] == "skip" and len(host.hits) == 2


def test_link_that_works_later_replaces_only_the_same_picture(cfg, host, folder):
    link = wrapped("https://a.example/full.jpg", "https://b.example/shown.jpg")
    host[link.url], host[link.posted] = 503, png(120, 90)
    assert get(cfg, host, link, folder)[0] == "small"
    host[link.url] = png(3000, 500)  # it was a different picture all along
    assert get(cfg, host, link, folder)[0] == "ok"
    assert sorted(p.name for p in folder.iterdir()) == ["full.jpg", "shown.jpg"]


def test_viewer_page_showing_a_copy_gives_the_original(cfg, host, folder):
    host["https://imgbox.com/Z"] = '<img id="img" src="https://host.example/pic.md.jpg">'
    host["https://host.example/pic.jpg"], host["https://host.example/pic.md.jpg"] = png(3000, 2000), png(300, 200)
    with host.client() as client:
        res = download_direct_batch(client, [classify_url("https://imgbox.com/Z")], folder, cfg, DownloadIndex.for_model(cfg, "model"))
    assert (res.ok, res.small) == (1, 0) and picture_size(folder / "pic.jpg") == (3000, 2000)


# ---- whole models


def test_batch_counts_and_limit(cfg, host, folder):
    had_small(cfg, folder)
    host[FULL], host["https://host.example/new.jpg"], host["https://host.example/b.md.jpg"] = png(4000, 3000), png(10, 10), png(20, 10)
    links = [classify_url(u) for u in (SMALL, "https://host.example/new.jpg", "https://host.example/b.md.jpg")]
    with host.client() as client:
        res = download_direct_batch(client, links, folder, cfg, DownloadIndex.for_model(cfg, "model"), budget=Budget(2))
    assert (res.better, res.ok, res.small, res.skipped, res.failed) == (1, 2, 1, 0, [])


def test_failures_listed_under_the_posted_address_are_settled(cfg, host, folder):
    """state/failed from before the full-size rules has the small addresses."""
    path = failed_path(cfg, "model")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"via": "direct", "thread": THREAD_URL, "reason": "HTTP 500", "url": SMALL}) + "\n")
    host[FULL] = png(4000, 3000)
    link = links_from_rows([{"url": SMALL, "thread_page": 1}])
    with host.client() as client:
        download_model(client, THREAD_URL, "", link, cfg, filt=RunFilter(pages=parse_thread_pages("1")))
    assert (folder / "X.jpg").is_file() and not path.exists()


def test_retry_hands_moved_hosts_to_cyberdrop_dl(cfg, host, folder, monkeypatch):
    runs = []
    monkeypatch.setattr(download, "run_cyberdrop_dl", lambda cfg, urls, out, **kw: runs.append(urls.read_text().split()) or 0)
    path = failed_path(cfg, "model")
    path.parent.mkdir(parents=True)
    rows = [{"via": "direct", "thread": THREAD_URL, "url": u, "reason": "got a web page"} for u in ("https://jpg5.su/img/n.AbC", SMALL)]
    host[FULL] = png(40, 30)
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    with host.client() as client:
        result = retry_model(client, cfg, "model")
    assert runs == [["https://goonbox.cr/img/AbC"]] and result.ok == 1 and not path.exists()
    # together with a list whose cyberdrop-dl run failed: both, once
    (cfg.root / "state/cdl_model.txt").write_text("https://bunkr.cr/a/x\nhttps://goonbox.cr/img/AbC\n")
    path.write_text("".join(json.dumps(r) + "\n" for r in [rows[0], {"via": "cdl", "thread": THREAD_URL, "exit": 1}]))
    with host.client() as client:
        retry_model(client, cfg, "model")
    assert runs[1:] == [["https://bunkr.cr/a/x", "https://goonbox.cr/img/AbC"]] and not path.exists()


def test_the_forum_says_why_an_attachment_failed(cfg, host, folder):
    url = "https://simpcity.cr/attachments/photo-jpg.12/"
    host[url] = (
        '<noscript><div class="blockMessage blockMessage--important u-noJsOnly">JavaScript is disabled.</div></noscript>'
        '<div class="p-body-pageContent"><div class="blockMessage">This attachment cannot be shown\n at this time.</div></div>')
    assert get(cfg, host, classify_url(url), folder) == ("fail", "the forum says: This attachment cannot be shown at this time.")


def test_fullsize_command(cfg, host, folder, monkeypatch, capsys):
    had_small(cfg, folder)
    other = cfg.models_root() / "other"
    other.mkdir()
    DownloadIndex.for_model(cfg, "other").record("a.jpg", "https://host.example/a.jpg")
    host[FULL] = png(4000, 3000)
    monkeypatch.setattr(cli, "build_client", lambda cfg: host.client())
    args = cli._parser().parse_args(["fullsize"])
    assert args.func(args, cfg) == 0
    out = capsys.readouterr().out
    assert "1 replaced by their full size" in out and "other" not in out
    assert picture_size(folder / "X.jpg") == (4000, 3000)
    assert args.func(args, cfg) == 0 and "No smaller copies" in capsys.readouterr().out
    args = cli._parser().parse_args(["fullsize", "nobody"])
    assert args.func(args, cfg) == 0 and "nothing downloaded for: nobody" in capsys.readouterr().out
