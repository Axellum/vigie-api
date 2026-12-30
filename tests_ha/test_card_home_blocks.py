"""Each block of the home page kept by the settings is drawn once, wherever it is moved, and a block taken away is not drawn
(2026-12-30: "Orage possible demain de 3 h à 10 h" was there twice on a wide card without now, its rain of the hour moved)."""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_season import HARNESS, text
from .test_card_sky_style import LORIENT, NOW

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

# Every block is replaced by its name, so that every set of blocks (63) can be tried in every order (720), narrow and wide: only
# where `pageHome` puts them is tried. Says the first ones drawn wrong, and how many were tried.
ALL = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const mark = (b) => () => '[' + b + ']';
  homeNow = mark('now'); gauges = mark('gauges'); skyBand = mark('sky_band'); rainTile = mark('rain_hour'); seasonPill = mark('season');
  hoursBlock = mark('hours'); daysBlock = mark('days'); nightRainLine = () => '';
  const mixes = (list) => (list.length < 2 ? [list] : list.flatMap((b, i) => mixes(list.filter((_, j) => j !== i)).map((rest) => [b, ...rest])));
  const orders = mixes(HOME_BLOCKS), wrong = [];
  let tried = 0;
  for (const width of [412, 1144]) {
    const c = makeContext('fr', true, width, __input.data, { type: 'custom:vigie-card', _pages: ['home'] });
    for (let set = 1; set < 2 ** HOME_BLOCKS.length; set++) {
      c.blocks = HOME_BLOCKS.filter((_, i) => set & (2 ** i));
      for (c.order of orders) {
        const drawn = [...pageHome(c).matchAll(/\\[(\\w+)\\]/g)].map((m) => m[1]).filter((b) => b !== 'gauges');
        const kept = c.order.filter((b) => c.blocks.includes(b));
        // Beside now on a wide card, the rain and the season follow it; everywhere else, the order asked.
        const beside = c.wide && kept.includes('now') ? ['rain_hour', 'season'] : [];
        const due = kept.flatMap((b) => (b === 'now' ? [b, ...beside.filter((x) => kept.includes(x))] : beside.includes(b) ? [] : [b]));
        const usual = c.order.every((b, i) => b === HOME_BLOCKS[i]) && c.wide; // the usual order of a wide card has its own rows
        tried++;
        if (usual ? [...drawn].sort().join() !== [...due].sort().join() : drawn.join() !== due.join()) wrong.push([width, c.order.join(' '), 'kept ' + kept.join(' '), 'drawn ' + drawn.join(' ')]);
      }
    }
  }
  return JSON.stringify({ tried, count: wrong.length, wrong: wrong.slice(0, 5) });
})()`, context));
"""
DATA = {"point": LORIENT, "forest_fire": None, "warnings": None, "earthquakes": None, "tides": None, "normals": None}


def test_every_set_of_blocks_in_every_order_is_drawn_once() -> None:
    result = subprocess.run(["node", "-e", ALL, str(CARD_FILE)], input=json.dumps({"now_ms": NOW * 1000, "data": DATA}), capture_output=True,
                            text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["tried"] == 2 * 63 * 720 and out["count"] == 0, out


@pytest.mark.parametrize("width", [412, 1144])
def test_a_storm_of_tomorrow_is_said_once(width: int) -> None:
    """The settings it was seen with, on the recorded answer of Lorient with a storm added tomorrow."""
    point = copy.deepcopy(LORIENT)
    hours = [h["time_utc"] for h in point["hourly"] if NOW + 18 * 3600 <= h["time_utc"] < NOW + 23 * 3600]
    point["storms"] = {"hours": [{"to_utc": t, "lightning_per_100km2": 2.0, "level": "possible"} for t in hours]}
    config = {"home_blocks": ["rain_hour", "hours", "days"], "home_order": ["now", "sky_band", "rain_hour", "season", "days", "hours"],
              "hours_style": "clouds", "days_style": "sky"}
    payload = {"lang": "fr", "width": width, "now_ms": NOW * 1000, "data": {**DATA, "point": point}, "config": config}
    result = subprocess.run(["node", str(HARNESS), str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    page = json.loads(result.stdout)["home"]
    assert len(re.findall("Orage (?:possible|probable) de", text(page))) == 1
    assert page.count('data-defil="h"') == page.count('data-defil="d"') == 1 and page.index('data-defil="d"') < page.index('data-defil="h"')
