"""The wind of the Sea page is one wherever it is written (ribbon, tiles, curve, tables, days, landscape): that of the forecast
of the sea, else that of the weather at the beach, the rule of the Android app (vigie-web#772). The forecast of the sea may give
a wind without its gusts, or no wind: the ribbon then drew none under a weather of 90 km/h. Drawn by Node outside a browser."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

T0 = 1_797_300_000
HOURS = 48

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(vm.runInContext(`(() => {
  const out = {};
  for (const tab of ['plage', 'surf', 'wind']) {
    const c = makeContext('en', true, 412, { point: { utc_offset_s: 0 } }, { type: 'custom:vigie-card', beaches: ['spot'], _beach: 0 });
    Object.assign(c, { now: __input.now, beach: __input.beach, seaTab: tab, seaTime: __input.at });
    out[tab] = pageMarine(c);
    if (tab === 'plage') { out.palette = { wind: c.P.vent, gust: c.P.orange }; out.land = c.land?.hour?.windKmh ?? null; }
  }
  return JSON.stringify(out);
})()`, context));
"""

Pair = tuple[float | None, float | None]


def page(sea: Any, air: Any, *, detailed: int = 24, picked: int = 0) -> dict[str, Any]:
    """The three tabs with ``sea(i)`` and ``air(i)`` as the wind and the gust of hour ``i``. The detail of the sea stops at
    ``detailed`` hours, as in the integration; its outlook has them all."""
    t = [T0 + i * 3600 for i in range(HOURS)]
    beach = {
        "spot": {"id": "spot", "name": "Plage", "lat": 44.0, "lon": -1.0, "facing_deg": 280},
        "forecast": {"hours": [
            {"time_utc": x, "wind": {"speed_kmh": sea(i)[0], "gust_kmh": sea(i)[1], "from_deg": 270}, "swell": {"height_m": 1.5}}
            for i, x in enumerate(t[:detailed])
        ]},
        "outlook": [
            {"time_utc": x, "swell_m": 1.5, "wind_kmh": sea(i)[0], "gust_kmh": sea(i)[1], "wind_deg": 270, "daylight": True}
            for i, x in enumerate(t)
        ],
        "weather": {"weather_attribution": "Météo-France", "current": {}, "daily": [], "hourly": [
            {"time_utc": x, "temp_c": 12, "weather_code": 3, "is_day": 1, "wind_kmh": air(i)[0], "wind_gust_kmh": air(i)[1]}
            for i, x in enumerate(t)
        ]},
    }
    done = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps({"now": T0 + 60, "at": t[picked], "beach": beach}),
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def line(drawn: dict[str, Any], which: str) -> list[tuple[float, float]]:
    """The points of the wind or of the gusts on the ribbon."""
    width = ' stroke-width="2.2"' if which == "wind" else ' stroke-dasharray="3 3"'
    found = re.search(rf'<path d="([^"]+)" fill="none" stroke="{re.escape(drawn["palette"][which])}"{width}', drawn["plage"])
    return [(float(x), float(y)) for x, y in re.findall(r"[ML]([\d.-]+) ([\d.-]+)", found[1])] if found else []


def curve(drawn: dict[str, Any], which: str) -> list[float]:
    """The heights of the wind or of the gusts on the curve of the Wind tab, an hour a dot."""
    colour = re.escape(drawn["palette"][which])
    return [float(y) for y in re.findall(rf'<circle cx="[\d.-]+" cy="([\d.-]+)" r="[\d.]+" fill="{colour}"/>', drawn["wind"].split('viewBox="0 0', 2)[-1])]


def text(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html).replace("&nbsp;", " "))


def row(html: str, name: str) -> list[str]:
    """The figures of a line of the table of the hours."""
    table = html[html.index('class="mc-hours"'):]
    names = [text(x).strip() for x in re.findall(r"<span>(.*?)</span>", table[: table.index("<button")])]
    at = next(i for i, x in enumerate(names) if x.startswith(name))
    return [text(re.findall(r"<span>(.*?)</span>", b.split("</b>", 1)[1])[at]).strip() if '<span class="mc-sky">' not in b else
            text(re.findall(r"<span>(.*?)</span>", re.sub(r'<span class="mc-sky">.*?</span>', "", b, flags=re.S).split("</b>", 1)[1])[at]).strip()
            for b in re.findall(r"<button.*?</button>", table, flags=re.S)]


STORM: Any = lambda i: (49, 90)  # noqa: E731


@pytest.mark.parametrize("picked", [0, 30])  # with the detail of the sea, and past it
@pytest.mark.parametrize("sea", [(36, None), (None, None)])
def test_the_weather_gives_the_wind_the_sea_does_not(sea: Pair, picked: int) -> None:
    drawn = page(lambda i: sea, STORM, picked=picked)
    wind = 36 if sea[0] else 49
    winds, gusts = line(drawn, "wind"), line(drawn, "gust")
    assert len(winds) == len(gusts) == HOURS
    # one scale for both: the heights over the foot of the row are as the speeds
    foot = (90 * winds[0][1] - wind * gusts[0][1]) / (90 - wind)
    assert (foot - winds[0][1]) / (foot - gusts[0][1]) == pytest.approx(wind / 90, abs=0.01)
    assert gusts[0][1] < winds[0][1]
    for tab in ("plage", "wind"):
        assert set(row(drawn[tab], "Wind")) == {str(wind)}
        assert set(row(drawn[tab], "Gusts")) == {"90"}
    assert f"Wind {wind} km/h gusts 90" in text(drawn["surf"])
    assert f"Wind {wind}–{wind}" in text(drawn["surf"])  # the days to come
    assert "no wind" not in text(drawn["wind"]).lower()
    assert "Gusts 90 km/h" in text(drawn["wind"])
    assert drawn["land"] == wind
    winds, gusts = curve(drawn, "wind"), curve(drawn, "gust")
    assert len(winds) == len(gusts) == 24 and max(gusts) < min(winds)
    assert (93 - winds[0]) / (93 - gusts[0]) == pytest.approx(wind / 90, abs=0.01)
    assert all("Météo-France" in text(drawn[tab]) for tab in ("plage", "surf", "wind"))  # its credit with it


@pytest.mark.parametrize("picked", [0, 7, 30])
def test_the_tiles_say_the_weather_of_the_hour_chosen(picked: int) -> None:
    drawn = page(lambda i: (None, None), lambda i: (20 + i, 50 + i), picked=picked)
    assert f"Wind {20 + picked} km/h gusts {50 + picked}" in text(drawn["surf"])
    assert f"Gusts {50 + picked} km/h" in text(drawn["wind"])
    assert str(50 + picked) in row(drawn["wind"], "Gusts")
    assert drawn["land"] == 20 + picked


def test_the_wind_of_the_sea_comes_first() -> None:
    drawn = page(lambda i: (36, 50), STORM)
    assert set(row(drawn["wind"], "Wind")) == {"36"} and set(row(drawn["wind"], "Gusts")) == {"50"}
    assert "Wind 36 km/h gusts 50" in text(drawn["surf"])
    assert "Météo-France" not in text(drawn["surf"]) + text(drawn["wind"])  # nothing of the weather there, nor its credit


@pytest.mark.parametrize(("sea", "air", "gust"), [
    ((36, None), (20, 30), None),  # a gust of the weather under the wind of the sea says nothing
    ((None, 30), (49, 90), "90"),  # nor one of the sea under the wind of the weather
    ((None, 60), (49, 90), "60"),
])
def test_a_gust_under_the_wind_said_beside_it_is_left_out(sea: Pair, air: Pair, gust: str | None) -> None:
    drawn = page(lambda i: sea, lambda i: air)
    if gust is None:
        assert line(drawn, "gust") == []
        assert "gusts" not in text(drawn["surf"]).lower().split("wind 36 km/h", 1)[1][:12]
    else:
        assert set(row(drawn["wind"], "Gusts")) == {gust}


def test_a_gust_of_a_single_hour_is_drawn_and_a_gap_stays_a_gap() -> None:
    drawn = page(lambda i: (36, 70 if i == 10 else None), lambda i: (None, None))
    dash = line(drawn, "gust")
    assert len(dash) == 2 and dash[0][1] == dash[1][1] and 0 < dash[1][0] - dash[0][0] < 12
    assert len(line(drawn, "wind")) == HOURS


def test_without_either_nothing_is_said() -> None:
    drawn = page(lambda i: (None, None), lambda i: (None, None))
    assert line(drawn, "wind") == line(drawn, "gust") == []
    assert drawn["land"] is None and "Wind –" not in text(drawn["surf"])
