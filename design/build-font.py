"""Packs design/hanken-grotesk.woff2 into static/js/00-font.js. A script, because
the server only serves styles.css and /js/. Run it after changing the font."""
import base64
from pathlib import Path
here = Path(__file__).parent
font = base64.b64encode((here / "hanken-grotesk.woff2").read_bytes()).decode()
(here.parent / "static/js/00-font.js").write_text(
    "// Built by design/build-font.py. Hanken Grotesk, SIL Open Font License 1.1 (design/HankenGrotesk-OFL.txt).\n"
    'document.fonts.add(new FontFace("Hanken Grotesk", "url(data:font/woff2;base64,' + font + ')", { weight: "100 900", display: "block" }));\n')
