"""What cyberdrop-dl fails on is noticed: it exits 0 whatever happened, and
lists its failures only in CSV files."""
import csv
import json
import sys
import time
from pathlib import Path

import httpx
import pytest

import simp.cli as cli
import simp.download as download
from simp.cdl_errors import BUSY, GONE, REFUSED, UNREADABLE, describe, read_failures
from simp.config import Config
from simp.download import cdl_paths, download_model, failed_path, later_model, later_path, retry_model
from simp.hosts import MediaKind, MediaLink
from simp.space import DriveFull

THREAD = "https://simpcity.cr/threads/model.123/"
ALBUM = "https://bunkr.pk/a/pHnF98TP"
TURBO = [f"https://turbo.cr/embed/video{n}" for n in range(4)]
DOWNLOAD = ("log_download_errors", ("url", "error", "referer", "origin"))
PAGE = ("log_scrape_errors", ("url", "error", "origin"))
UNSUPPORTED = ("log_unsupported", ("url", "origin"))


def write_errors(cfg, *rows):
    """rows: (which file, its values), as cyberdrop-dl 10.10 writes them."""
    for (log, names), *values in rows:
        path = cdl_paths(cfg)[log]
        new = not path.is_file() or not path.stat().st_size
        with path.open("a", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh, quoting=csv.QUOTE_ALL)
            writer.writerows([names, values] if new else [values])


def refused(n, link=ALBUM, reason="403 Forbidden"):
    return (DOWNLOAD, f"https://c1.cdn.cr/storage/{n}.jpg?n=x", reason, f"https://bunkr.cr/f/{n}", link)


def busy(n):
    return (DOWNLOAD, f"https://dl100.turbocdn.st/data/{n}.mp4?exp=1&token=a", "503 Service Unavailable", f"https://turbo.cr/d/video{n}", "")


class Cyberdrop:
    """Stands in for run_cyberdrop_dl: each run answers with the next turn's errors."""

    def __init__(self, *turns):
        self.turns, self.runs = list(turns), []

    def __call__(self, cfg, urls_file, out, **options):
        for log in ("log_download_errors", "log_scrape_errors", "log_unsupported"):
            cdl_paths(cfg)[log].unlink(missing_ok=True)
        self.runs.append((urls_file.read_text().split(), options))
        turn = self.turns.pop(0) if self.turns else []
        if isinstance(turn, int):
            return turn
        write_errors(cfg, *turn)
        return 0

    @property
    def links(self):
        return [links for links, _ in self.runs]


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(download, "CDL_AGAIN_AFTER", (0, 0, 0))
    return Config(root=tmp_path)


@pytest.fixture
def cyberdrop(monkeypatch):
    def install(*turns):
        fake = Cyberdrop(*turns)
        monkeypatch.setattr(download, "run_cyberdrop_dl", fake)
        return fake
    return install


def links(*urls):
    return [MediaLink(url, MediaKind.VIDEO, "href", prefer_cdl=True) for url in urls]


def listed(cfg):
    path = failed_path(cfg, "model")
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def run(cfg, *urls, **more):
    with httpx.Client() as client:
        return download_model(client, THREAD, "", links(*urls), cfg, **more)


def retry(cfg):
    with httpx.Client() as client:
        return retry_model(client, cfg, "model")


def test_failures_are_traced_to_their_link_and_sorted(cfg):
    given = [ALBUM, *TURBO, "https://goonbox.cr/img/Y4xA2xg", "https://www.imagebam.com/view/ME13ZR92",
             "https://krakenfiles.com/view/abc/file.html", "https://mega.nz/fm/h6oG3QRJ"]
    write_errors(
        cfg,
        refused(1),
        refused(1),  # the same file twice
        busy(2),
        (DOWNLOAD, "https://dl100.turbocdn.st/data/9.mp4", "410 Gone", "https://turbo.cr/d/video3", ""),
        (DOWNLOAD, "https://cdn.example/x.jpg", "ClientConnectorDNSError", "https://elsewhere.example/x", ""),
        (PAGE, "https://goonbox.cr/img/Y4xA2xg", "404 Not Found", ""),
        (PAGE, "https://www.imagebam.com/view/ME13ZR92", "422 Unprocessable Content", ""),
        (PAGE, "https://mega.nz/fm/h6oG3QRJ", "Unknown URL path", ""),
        (UNSUPPORTED, "https://krakenfiles.com/view/abc/file.html", ""),
    )
    found = {f.link: f.kind for f in read_failures(cdl_paths(cfg), given)}
    assert found == {
        ALBUM: REFUSED,  # by its album, though another of Bunkr's domains is in the thread
        TURBO[2]: BUSY,  # /embed/<id> in the thread, /d/<id> in the error
        TURBO[3]: BUSY,  # the signed address ran out: a new one works
        "https://elsewhere.example/x": BUSY,  # not traceable: its own page
        "https://goonbox.cr/img/Y4xA2xg": GONE,
        "https://www.imagebam.com/view/ME13ZR92": REFUSED,  # the site was down, not the picture gone
        "https://mega.nz/fm/h6oG3QRJ": UNREADABLE,
        "https://krakenfiles.com/view/abc/file.html": UNREADABLE,
    }
    failures = read_failures(cdl_paths(cfg), given)
    assert describe([f for f in failures if f.link in (ALBUM, TURBO[2])]) == "1 from bunkr (403 Forbidden), 1 from turbo.cr (503 Service Unavailable)"
    assert describe(failures, most=1).endswith("7 more")


def test_links_that_all_end_alike_are_told_apart(cfg):
    given = [f"https://krakenfiles.com/view/{n}/file.html" for n in "abc"] + [f"https://drive.example/uc?id={n}" for n in "abc"]
    write_errors(
        cfg,
        (DOWNLOAD, "https://cdn.example/x.mp4?t=1", "403 Forbidden", given[1], ""),
        (PAGE, given[2], "403 Forbidden", ""),
        (PAGE, given[4], "403 Forbidden", ""),
        (PAGE, given[5], "403 Forbidden", ""),
    )
    assert [f.link for f in read_failures(cdl_paths(cfg), given)] == [given[1], given[2], given[4], given[5]]


@pytest.mark.parametrize("reason,kind", [
    ("429 Too Many Requests", BUSY), ("999 Timeout", BUSY), ("523 Origin Is Unreachable", BUSY), ("Timeout", BUSY),
    ("HTTP Server Error (598)", BUSY), ("Corrupted File", BUSY), ("ServerDisconnectedError", BUSY),
    ("509 Bandwidth Limit Exceeded", REFUSED), ("Insufficient Free Space", REFUSED), ("Password Protected", REFUSED),
    ("DDoS-Guard", REFUSED), ("Bunkr Maintenance", REFUSED), ("404 Not Found", GONE), ("See logs for details", REFUSED),
])
def test_kinds(cfg, reason, kind):
    write_errors(cfg, refused(1, reason=reason))
    assert [f.kind for f in read_failures(cdl_paths(cfg), [ALBUM])] == [kind]


def test_a_busy_host_is_asked_again_slower_while_that_helps(cfg, cyberdrop, capsys):
    cdl = cyberdrop([busy(0), busy(1), busy(2)], [busy(1), busy(2)], [busy(1), busy(2)], [])
    result = run(cfg, *TURBO)
    assert cdl.links == [TURBO, TURBO[:3], TURBO[1:3]]  # the last pass brought nothing: enough
    assert [options.get("gentle", False) for _, options in cdl.runs] == [False, True, True]
    assert [f.link for f in result.host_failed] == TURBO[1:3]
    assert [(row["via"], row["url"], row["files"], row["reason"]) for row in listed(cfg)] == [
        ("cdl", link, 1, "503 Service Unavailable") for link in TURBO[1:3]]
    out = capsys.readouterr().out
    assert "3 files to ask for again" in out and "failed: 2 files: 2 from turbo.cr (503 Service Unavailable)" in out
    assert not list((cfg.root / "state").glob("*.again.txt"))

    # Retry: only those two, and the list is gone once they came.
    cdl = cyberdrop([])
    assert not retry(cfg).host_failed
    assert cdl.links == [TURBO[1:3]] and not listed(cfg)


def test_all_refused_is_a_failure_and_deleted_is_not(cfg, cyberdrop, capsys):
    cdl = cyberdrop([refused(1), refused(2), refused(3)])
    result = run(cfg, ALBUM, TURBO[0])
    assert len(cdl.runs) == 1  # 403: asking again at once changes nothing
    assert cli._summarize([result]) == 1
    assert "3 failed: 3 from bunkr (403 Forbidden)" in capsys.readouterr().out
    assert [(row["url"], row["files"]) for row in listed(cfg)] == [(ALBUM, 3)]

    cyberdrop([refused(1, reason="404 Not Found"), (UNSUPPORTED, "https://krakenfiles.com/view/a", "")])
    result = run(cfg, ALBUM)
    assert cli._summarize([result]) == 0 and not listed(cfg)
    assert "0 failed · 1 deleted from their site · 1 link(s) cyberdrop-dl cannot open" in capsys.readouterr().out


def test_later_hands_its_failures_to_retry(cfg, cyberdrop):
    failed = failed_path(cfg, "model")
    failed.parent.mkdir(parents=True)
    others = [{"via": "direct", "thread": THREAD, "url": "https://host.example/a.jpg", "reason": "HTTP 403"},
              {"via": "cdl", "thread": THREAD, "url": TURBO[0], "only": "", "files": 1, "reason": "503 Service Unavailable"},
              {"via": "cdl", "thread": THREAD, "url": ALBUM, "only": "", "files": 9, "reason": "403 Forbidden"}]
    failed.write_text("".join(json.dumps(row) + "\n" for row in others))
    later_path(cfg, "model").parent.mkdir(parents=True)
    later_path(cfg, "model").write_text(ALBUM + "\nhttps://bunkr.cr/f/fine\n")
    later_path(cfg, "model").with_suffix(".only").write_text("images\n")
    cyberdrop([refused(1)])
    later_model(cfg, "model")
    # Not left in later/: Edging Heaven would start the same job again and again.
    assert not later_path(cfg, "model").exists()
    assert listed(cfg)[:2] == others[:2]  # what this run did not touch stays
    assert [(row["url"], row["files"], row["only"]) for row in listed(cfg)[2:]] == [(ALBUM, 1, "images")]

    # Retry keeps the type filter per link, also when that fails again.
    failed.write_text("".join(json.dumps(row) + "\n" for row in listed(cfg)[1:]))
    cdl = cyberdrop([], [refused(1)])
    retry(cfg)
    assert [(links, options["only"]) for links, options in cdl.runs] == [([TURBO[0]], ""), ([ALBUM], "images")]
    assert [(row["url"], row["only"]) for row in listed(cfg)] == [(ALBUM, "images")]


def test_a_broken_off_run_is_listed_whole(cfg, cyberdrop):
    cyberdrop(1)
    assert run(cfg, ALBUM, TURBO[0]).cdl_failed
    assert listed(cfg) == [{"via": "cdl", "thread": THREAD, "exit": 1, "only": ""}]  # state/cdl_model.txt has the links
    cdl = cyberdrop(1)
    retry(cfg)  # breaks off again: still all of them
    assert cdl.links == [[ALBUM, TURBO[0]]] and listed(cfg)
    cdl = cyberdrop([])
    retry(cfg)
    assert cdl.links == [[ALBUM, TURBO[0]]] and not listed(cfg)
    # Broken off in a second pass: every link is kept, the ones that came too.
    cyberdrop([busy(0)], 1)
    run(cfg, ALBUM, TURBO[0])
    assert listed(cfg)[0]["exit"] == 1


def test_no_room_is_not_a_failure_of_the_files(cfg, cyberdrop, monkeypatch):
    cdl = cyberdrop([refused(1, reason="Insufficient Free Space"), busy(0), refused(2)])
    checks = iter([None, None, DriveFull("Drive nearly full")])

    def check(*args):
        error = next(checks)
        if error:
            raise error

    monkeypatch.setattr(download, "check_space", check)
    with pytest.raises(DriveFull):
        run(cfg, ALBUM, TURBO[0])
    assert len(cdl.runs) == 1  # no second pass on a full drive
    assert [(row["url"], row["files"]) for row in listed(cfg)] == [(TURBO[0], 1), (ALBUM, 1)]


def test_errors_of_an_earlier_run_are_not_taken_for_this_ones(cfg, tmp_path, monkeypatch):
    """A cyberdrop-dl that stops at once never gets to clear its lists."""
    write_errors(cfg, refused(1))
    exe = tmp_path / "cyberdrop-dl"
    exe.write_text("#!/bin/sh\nexit 0\n")
    exe.chmod(0o700)
    monkeypatch.setattr(download.shutil, "which", lambda name: str(exe))
    assert not run(cfg, ALBUM).host_failed


def test_the_web_queue_shows_refused_bunkr_files_as_failed(tmp_path, monkeypatch):
    """December 2026: Bunkr refused 156 files of a model and the page said
    "done, 0 failed". The app's own queue and the real command line."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2]))
    from simpjobs import SimpJobs

    root = tmp_path / "data"
    (root / "state/later").mkdir(parents=True)
    (root / "config.toml").write_text("[scrape]\n")
    (root / "state/later/model.txt").write_text(ALBUM + "\n")
    binary = tmp_path / "simp-test"
    binary.write_text(
        f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {str(Path(__file__).parent)!r})\n"
        "import simp.cli as cli, simp.download as download, test_cdl_errors as t\n"
        "download.run_cyberdrop_dl = t.Cyberdrop([t.refused(n) for n in range(156)])\n"
        "cli.main()\n")
    binary.chmod(0o700)
    jobs = SimpJobs(root, binary)
    jobs.submit({"action": "later"})
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and jobs.status()["jobs"][0]["status"] in ("queued", "running"):
        time.sleep(0.05)
    time.sleep(0.2)
    status = jobs.status()
    assert [job["status"] for job in status["jobs"]] == ["failed"], jobs.log(status["jobs"][0]["id"], 0)  # and not queued again
    assert "156 failed: 156 from bunkr (403 Forbidden)" in status["jobs"][0]["summary"]
    assert [(row["model"], row["cyberdrop"]) for row in status["failed"]] == [("model", True)] and not status["later"]
