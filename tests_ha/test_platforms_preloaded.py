"""The entry's platforms are loaded with the integration (``__init__.py``): when the entry forwards to them at the start, Home
Assistant finds them, and their components (``weather``…), already imported and does not queue them on its import executor.
A fresh interpreter, because the other tests have imported them already."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from custom_components.vigie import PLATFORMS

ROOT = Path(__file__).resolve().parents[1]


def test_importing_the_integration_loads_its_platforms_and_their_components() -> None:
    names = [f"custom_components.vigie.{p.value}" for p in PLATFORMS] + [f"homeassistant.components.{p.value}" for p in PLATFORMS]
    code = f"import sys, custom_components.vigie; print([name for name in {names!r} if name not in sys.modules])"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True, timeout=120)
    assert out.stdout.strip() == "[]"
