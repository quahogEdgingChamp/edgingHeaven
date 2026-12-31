"""launch/cyberdrop_dl_simp.py: starts cyberdrop-dl with simp's corrections."""
import importlib.util
import subprocess
import sys
import types
from pathlib import Path

import pytest

import simp.download as download

START = Path(download.__file__).with_name("launch") / "cyberdrop_dl_simp.py"


@pytest.fixture
def start():
    spec = importlib.util.spec_from_file_location("cyberdrop_dl_simp", START)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _fake_bunkr(monkeypatch, **names):
    """A stand-in for cyberdrop_dl.crawlers.bunkr, so the test needs no install."""
    bunkr = types.ModuleType("cyberdrop_dl.crawlers.bunkr")
    vars(bunkr).update(names)
    crawlers = types.ModuleType("cyberdrop_dl.crawlers")
    crawlers.bunkr = bunkr
    monkeypatch.setitem(sys.modules, "cyberdrop_dl", types.ModuleType("cyberdrop_dl"))
    monkeypatch.setitem(sys.modules, "cyberdrop_dl.crawlers", crawlers)
    monkeypatch.setitem(sys.modules, "cyberdrop_dl.crawlers.bunkr", bunkr)
    return bunkr


def test_bunkr_files_are_signed_where_the_page_says(start, monkeypatch):
    class API:
        SIGN_ENDPOINT = "https://old.example/sign"

    page = {"jsCDN": "https://cdn/x.jpg"}
    bunkr = _fake_bunkr(monkeypatch, BunkrAPI=API, _extract_js_vars=lambda soup: page)
    assert start.follow_bunkr_sign_address() is True
    assert API.SIGN_ENDPOINT == start.BUNKR_SIGN_URL  # before any page was read

    assert bunkr._extract_js_vars("soup") is page  # what the page held is passed on
    assert API.SIGN_ENDPOINT == start.BUNKR_SIGN_URL  # a page that names none
    page["signUrl"] = "https://moved-again.example/sign"
    bunkr._extract_js_vars("soup")
    assert API.SIGN_ENDPOINT == "https://moved-again.example/sign"
    page["signUrl"] = "http://not-encrypted.example/sign"
    bunkr._extract_js_vars("soup")
    assert API.SIGN_ENDPOINT == "https://moved-again.example/sign"


def test_a_cyberdrop_dl_that_reads_the_address_itself_is_left_alone(start, monkeypatch):
    class API:
        sign_endpoint = "its own"

    bunkr = _fake_bunkr(monkeypatch, BunkrAPI=API, _extract_js_vars=len)
    assert start.follow_bunkr_sign_address() is False
    assert bunkr._extract_js_vars is len and not hasattr(API, "SIGN_ENDPOINT")


def test_the_installed_cyberdrop_dl_takes_the_correction():
    """Against the real package: a page's address ends up in the request."""
    if importlib.util.find_spec("cyberdrop_dl") is None:
        pytest.skip("cyberdrop-dl not installed")
    code = f"""
import asyncio, runpy
start = runpy.run_path({str(START)!r})
corrected = start["follow_bunkr_sign_address"]()
from bs4 import BeautifulSoup
from cyberdrop_dl.crawlers import bunkr
from cyberdrop_dl.url_objects import AbsoluteHttpURL
if corrected:
    asked = []
    class API(bunkr.BunkrAPI):
        def __init__(self): pass
        async def request_json(self, url, *args, **kwargs):
            asked.append(str(url))
            return {{"token": "t", "ex": 1}}
    api, src = API(), AbsoluteHttpURL("https://cdn.example/storage/a.jpg")
    signed = asyncio.run(api.sign(src))
    page = '<script>var jsCDN = "https:\\\\/\\\\/cdn.example\\\\/storage\\\\/a.jpg"; var signUrl = "https:\\\\/\\\\/moved.example\\\\/sign";</script>'
    found = bunkr._extract_js_vars(BeautifulSoup(page, "html.parser"))
    asyncio.run(api.sign(src))
    assert found["jsCDN"] == "https://cdn.example/storage/a.jpg", found
    assert asked == [start["BUNKR_SIGN_URL"] + "?path=/storage/a.jpg", "https://moved.example/sign?path=/storage/a.jpg"], asked
    assert str(signed) == "https://cdn.example/storage/a.jpg?token=t&ex=1", signed
print("ok")
"""
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert done.stdout.strip().endswith("ok"), done.stderr[-2000:]
