"""The hours of a warning on the card: those of the level it names, never those of a lower one of the same phenomenon."""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOW = 1_795_014_300  # 2026-11-18 16:05 in Paris

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
class El { constructor() { this.style = {}; this.innerHTML = ''; } }
const context = { console, HTMLElement: El, customElements: { get: () => undefined, define: () => {} }, clearInterval() {}, setInterval() {} };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now)} * 1000;`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const c = makeContext('fr', true, 400, { warnings: { max_level: 'orange', vigilances: __input.vigilances } }, { type: 'custom:vigie-card' });
  Object.assign(c, { now: __input.now, offset: 3600 });
  const [g] = warningGroups(c);
  return JSON.stringify({ level: g.level, onset: g.onset, expires: g.expires, when: warningWhen(c, g), pill: warningPill(c, 14, 14, true), page: frieze(c, [g], 360) });
})()`, context));
"""


def groups(*vigilances: dict[str, Any]) -> dict[str, Any]:
    payload = json.dumps({"now": NOW, "vigilances": [{"phenomenon": "rain", **v} for v in vigilances]})
    done = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=payload, capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


YELLOW = {"level": "yellow", "onset": "2026-11-18T15:00:00+00:00", "expires": "2026-11-19T09:00:00+00:00"}
ORANGE = {"level": "orange", "onset": "2026-11-19T09:00:00+00:00", "expires": "2026-11-19T23:00:00+00:00"}


@pytest.mark.parametrize("order", [(YELLOW, ORANGE), (ORANGE, YELLOW)])
def test_an_orange_of_tomorrow_does_not_start_with_the_yellow_of_today(order: tuple[dict[str, Any], ...]) -> None:
    group = groups(*order)
    assert (group["level"], group["onset"], group["expires"]) == ("orange", 1_795_078_800, 1_795_129_200)
    for words in (group["when"], group["pill"], group["page"]):
        assert "dès demain 10" in words.replace("\u00a0", " ") and "jusqu" not in words


def test_two_stretches_of_one_level_are_one_group() -> None:
    group = groups({**ORANGE, "onset": YELLOW["onset"], "expires": "2026-11-18T20:00:00+00:00"}, ORANGE)
    assert (group["onset"], group["expires"]) == (1_795_014_000, 1_795_129_200)
