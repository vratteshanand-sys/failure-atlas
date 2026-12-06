"""Build a static demo with no server dependency."""
import argparse
import json
from pathlib import Path
from shutil import copyfile

from engine import demo

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("output", type=Path)
output = parser.parse_args().output
output.mkdir(parents=True, exist_ok=True)
static = Path(__file__).with_name("static")
for name in ("app.js", "browser-engine.js", "style.css"):
    copyfile(static / name, output / name)
html = (static / "index.html").read_text().replace('<html lang="en">', '<html lang="en" data-mode="browser">')
html = html.replace("Estimates assume", "Runs in your browser. Estimates assume")
(output / "index.html").write_text(html)
(output / "demo.json").write_text(json.dumps(demo(), indent=2) + "\n")
(output / ".nojekyll").touch()
