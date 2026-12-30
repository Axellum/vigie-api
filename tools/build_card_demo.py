"""Put the online demo of the Home Assistant card together in a folder, as GitHub Pages serves it (`.github/workflows/pages.yml`).

    python tools/build_card_demo.py _site

The page, its script and style, the recorded answers and the font come from `demo/`; the card itself is the integration's file
(`custom_components/vigie/frontend/vigie-card.js`), copied as it is, so the demo always shows the card of the commit it is built
from; the icon is the integration's. The font is Roboto in the weights the card uses (`demo/fonts/roboto/`, with its licence),
the files Home Assistant's frontend serves: the demo serves it itself, so that no visitor's browser asks another site for it.
MapLibre GL JS, which draws the card's Map page, is the integration's too (`frontend/maplibre/`, with its licence), copied
beside the card as the integration serves it: the card loads it from the folder it was loaded from. So are the landscapes of the
Sea and Mountain pages (`frontend/landscapes/`, with their licences and their credits). The background of that
map is OpenFreeMap's, as in Home Assistant and on the Vigie website: the one other site the page calls, and says so.
"""

from __future__ import annotations

import argparse
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEMO = ROOT / "demo"
CARD = ROOT / "custom_components" / "vigie" / "frontend" / "vigie-card.js"
MAPLIBRE = ROOT / "custom_components" / "vigie" / "frontend" / "maplibre"
LANDSCAPES = ROOT / "custom_components" / "vigie" / "frontend" / "landscapes"
LANGUAGES = ROOT / "custom_components" / "vigie" / "frontend" / "lang"
ICON = ROOT / "custom_components" / "vigie" / "brand" / "icon.png"
PAGE_FILES = ("index.html", "demo.js", "demo.css")
FONTS = DEMO / "fonts"


def build(out: Path) -> list[Path]:
    """Write the site into `out` (emptied first); the files written."""
    data = sorted((DEMO / "data").glob("*.json"))
    if not data:
        raise SystemExit("demo/data has no recorded answer: run tools/record_card_demo.py")
    if out.exists():
        shutil.rmtree(out)
    (out / "data").mkdir(parents=True)
    written = []
    for name in PAGE_FILES:
        written.append(Path(shutil.copy2(DEMO / name, out / name)))
    for path in data:
        written.append(Path(shutil.copy2(path, out / "data" / path.name)))
    for path in sorted(p for p in FONTS.rglob("*") if p.is_file()):
        target = out / path.relative_to(DEMO)
        target.parent.mkdir(parents=True, exist_ok=True)
        written.append(Path(shutil.copy2(path, target)))
    written.append(Path(shutil.copy2(CARD, out / "vigie-card.js")))
    (out / LANGUAGES.name).mkdir()
    for path in sorted(LANGUAGES.glob("*.js")):
        written.append(Path(shutil.copy2(path, out / LANGUAGES.name / path.name)))
    (out / MAPLIBRE.name).mkdir()
    for path in sorted(p for p in MAPLIBRE.iterdir() if p.is_file() and p.suffix != ".gz"):
        written.append(Path(shutil.copy2(path, out / MAPLIBRE.name / path.name)))
    (out / LANDSCAPES.name).mkdir()
    for path in sorted(p for p in LANDSCAPES.iterdir() if p.is_file()):
        written.append(Path(shutil.copy2(path, out / LANDSCAPES.name / path.name)))
    written.append(Path(shutil.copy2(ICON, out / "icon.png")))
    (out / ".nojekyll").write_text("", encoding="utf-8")
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("out", type=Path, help="the folder to write (emptied first)")
    out = parser.parse_args().out
    for path in build(out):
        print(path.relative_to(out).as_posix(), path.stat().st_size)


if __name__ == "__main__":
    main()
