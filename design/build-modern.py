"""Packs design/modern.css and its font into static/js/50-modern-css.js, for the
preview opened with ?look=modern. A script, because an older running server only
serves styles.css and /js/. Run it after editing modern.css."""
import base64, json
from pathlib import Path
here = Path(__file__).parent
font = base64.b64encode((here / "hanken-grotesk.woff2").read_bytes()).decode()
css = '@font-face { font-family: "Hanken Grotesk"; font-weight: 100 900; font-display: block; src: url("data:font/woff2;base64,' + font + '") format("woff2"); }\n' + (here / "modern.css").read_text()
(here.parent / "static/js/50-modern-css.js").write_text(
    "// Built by design/build-modern.py from design/modern.css. Only loaded with ?look=modern.\n"
    "// Font: Hanken Grotesk, SIL Open Font License 1.1 (design/HankenGrotesk-OFL.txt).\n"
    'document.documentElement.classList.add("modern");\n'
    'document.head.append(Object.assign(document.createElement("style"), { textContent: ' + json.dumps(css) + " }));\n")
