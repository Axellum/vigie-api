"""The landscapes the card ships (`custom_components/vigie/frontend/landscapes/`) are what `tools/build_card_landscapes.mjs` wrote:
the workflow `card-landscapes.yml` checks, with the website's code, that they are still its drawings."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "custom_components" / "vigie" / "frontend"
FOLDER = FRONTEND / "landscapes"
SOURCE = json.loads((FOLDER / "source.json").read_text(encoding="utf-8"))
BY_HAND = {"README.md", "LICENSE.txt", "source.json"}


def test_each_file_is_the_one_built() -> None:
    assert {path.name for path in FOLDER.iterdir()} - BY_HAND == set(SOURCE["files"])
    for name, digest in SOURCE["files"].items():
        assert hashlib.sha256((FOLDER / name).read_bytes()).hexdigest() == digest, f"{name}: changed by hand, or its line ends"
    assert re.fullmatch(r"[0-9a-f]{40}", SOURCE["commit"])


def test_the_card_asks_them_at_the_address_of_their_content() -> None:
    digest = hashlib.sha256(json.dumps(SOURCE["files"], separators=(",", ":")).encode()).hexdigest()[:12]
    assert f"const LANDSCAPES_VERSION = '{digest}'" in (FRONTEND / "vigie-card.js").read_text(encoding="utf-8")


def test_the_scripts_ask_nobody_else() -> None:
    """A landscape is drawn from the folder alone, wherever it is served from: no address of a site in the scripts."""
    for path in FOLDER.glob("*.mjs"):
        script = path.read_text(encoding="utf-8")
        assert not re.findall(r"https?://[^\s'\"`]+", script), path.name
        assert "/_app/" not in script and "/assets/" not in script


def test_their_licences_go_with_them() -> None:
    assert "GNU AFFERO GENERAL PUBLIC LICENSE" in (FOLDER / "LICENSE.txt").read_text(encoding="utf-8")
    assert "la-clusaz.bin" in (FOLDER / "README.md").read_text(encoding="utf-8")
    assert "Open Database License" in (FOLDER / "NOTICE-data.md").read_text(encoding="utf-8")
