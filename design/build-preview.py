"""Packs design/calm.css and its font into static/js/50-calm.js, the preview
opened with ?look=calm. A script, because an older running server only serves
styles.css and /js/. Run it after editing calm.css."""
import base64, json
from pathlib import Path
here = Path(__file__).parent
font = base64.b64encode((here / "nunito.woff2").read_bytes()).decode()
css = '@font-face { font-family: "Nunito"; font-weight: 200 1000; font-display: block; src: url("data:font/woff2;base64,' + font + '") format("woff2"); }\n' + (here / "calm.css").read_text()
(here.parent / "static/js/50-calm.js").write_text(
    "// Built by design/build-preview.py from design/calm.css. Only loaded with ?look=calm.\n"
    "// Font: Nunito, SIL Open Font License 1.1 (design/Nunito-OFL.txt).\n"
    'document.head.append(Object.assign(document.createElement("style"), { textContent: ' + json.dumps(css) + " }));\n")
