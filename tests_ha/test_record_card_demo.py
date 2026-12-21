"""`tools/record_card_demo.py`, which records the answers of the card's online demo, loads the integration's modules without
Home Assistant, through stand-ins for the names they import from it. On 2026-12-20 it no longer loaded: `weather_data.py`
had come to import `CALLBACK_TYPE` and `homeassistant.helpers.event`. The tool is run here in a fresh interpreter, as it is
run by hand, so that such an import fails in the pull request that brings it. Every name of the integration that the tool
uses must also be there once loaded. The instance itself is not asked: the tool's network calls are not run here.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "record_card_demo.py"

SCRIPT = r"""
import ast, importlib.util, json, sys
spec = importlib.util.spec_from_file_location("record_card_demo", sys.argv[1])
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
loaded = tool._integration()
roots = vars(loaded)

def chain(node):
    names = []
    while isinstance(node, ast.Attribute):
        names.append(node.attr)
        node = node.value
    return [node.id, *reversed(names)] if isinstance(node, ast.Name) and node.id in roots else None

used, missing = set(), []
for node in ast.walk(ast.parse(open(sys.argv[1], encoding="utf-8").read())):
    names = chain(node) if isinstance(node, ast.Attribute) else None
    if names and ".".join(names) not in used:
        used.add(".".join(names))
        target = roots[names[0]]
        for name in names[1:]:
            if not hasattr(target, name):
                missing.append(".".join(names))
                break
            target = getattr(target, name)
stand_in = sys.modules["homeassistant.core"]
print(json.dumps({"used": sorted(used), "missing": sorted(set(missing)), "stand_in": getattr(stand_in, "__file__", None) is None}))
"""


def test_the_demo_recorder_loads_the_integration_without_home_assistant(tmp_path: Path) -> None:
    script = tmp_path / "load.py"
    script.write_text(SCRIPT, encoding="utf-8")
    done = subprocess.run([sys.executable, str(script), str(TOOL)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout.strip().splitlines()[-1])
    # Loaded through the stand-ins, as where Home Assistant is not installed.
    assert out["stand_in"] is True
    assert out["missing"] == []
    # The helpers the recorder calls are among the names checked.
    assert {"weather_data.map_spots", "weather_data.beach_outlook", "api.VigieClient", "models.parse_response"} <= set(out["used"])


def test_the_demo_recorder_starts() -> None:
    done = subprocess.run([sys.executable, str(TOOL), "--help"], capture_output=True, text=True, encoding="utf-8", check=False)
    assert done.returncode == 0, done.stderr
    assert "--only" in done.stdout
