"""Starts cyberdrop-dl, with what its installed version gets wrong put right.

simp runs this file instead of the cyberdrop-dl command, with the same Python
and the same arguments (download.py, cdl_command). Nothing installed is
changed: a correction lives only in the process started here, and does nothing
once cyberdrop-dl no longer has the code it corrects, so upgrading it is safe.

The file has a folder to itself because Python looks in a script's own folder
first: next to simp's modules, an import inside cyberdrop-dl could pick up one
of those. Its name starts with "cyberdrop" because Edging Heaven looks for that
to show the progress of a download (simpjobs.py, cdl_run_paths).
"""
import sys

# Bunkr's file servers only answer addresses signed here. Bunkr moved it at the
# end of December 2026. cyberdrop-dl up to 10.18 has the old address built in,
# which refuses every file with 403 (its issue 2248, fixed after 10.18).
BUNKR_SIGN_URL = "https://sign-1sze5u7f.cdn.cr/sign"


def follow_bunkr_sign_address() -> bool:
    """Sign Bunkr files where Bunkr's own pages do: each file page names the
    address in `var signUrl`. Until one was read, the address above is used.
    False when this cyberdrop-dl works differently and is left alone."""
    from cyberdrop_dl.crawlers import bunkr

    api = getattr(bunkr, "BunkrAPI", None)
    read_page = getattr(bunkr, "_extract_js_vars", None)
    if read_page is None or not hasattr(api, "SIGN_ENDPOINT"):
        return False
    as_url = type(api.SIGN_ENDPOINT)
    api.SIGN_ENDPOINT = as_url(BUNKR_SIGN_URL)

    def read_page_and_address(soup):
        found = read_page(soup)
        address = found.get("signUrl") or ""
        if address.startswith("https://"):
            api.SIGN_ENDPOINT = as_url(address)
        return found

    bunkr._extract_js_vars = read_page_and_address
    return True


def main() -> None:
    try:
        follow_bunkr_sign_address()
    except Exception as exc:  # the other hosts must still download
        print(f"simp: Bunkr's signing address was not corrected ({type(exc).__name__}: {exc})", file=sys.stderr, flush=True)
    from cyberdrop_dl.__main__ import main as cyberdrop_dl

    cyberdrop_dl()


if __name__ == "__main__":
    main()
