"""The units, the size of the text, the density and the animations of the card (the second part of the settings of 2026-12-22).

A figure is kept, coloured and compared in km/h and in °C whatever the unit it is written in, and without these settings the card is
drawn as before. What the browser measures (the larger text) is seen in the demo; here, the width the pages are laid in.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_day import answer, day, nowcast, quarters
from .test_card_forecast_style import same_ids
from .test_card_lieu import render as place
from .test_card_mountain import render as mountain
from .test_card_mountain import station
from .test_card_surf_plage import beach
from .test_card_surf_plage import render as sea

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

SOURCE = CARD_FILE.read_text(encoding="utf-8")
FRANCE = answer(rain_nowcast=nowcast())


def pages(**config: Any) -> dict[str, str]:
    out = day(FRANCE, config=config)
    return {k: re.sub(r"\bvi\d+", "vi", same_ids(out[k])) for k in ("home", "page")}


def text(page: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", page).replace("&nbsp;", " ").split())


def test_the_defaults_and_what_is_unknown_change_nothing() -> None:
    plain = pages()
    same = pages(wind_unit="kmh", temp_unit="c", density="normal", animations="auto", text_size="normal") == plain
    assert same
    same = pages(wind_unit="toString", temp_unit="k", density="dense", animations="some", text_size=3) == plain
    assert same


def colours(page: str) -> list[str]:
    return re.findall(r"#[0-9a-fA-F]{6}", page)


@pytest.mark.parametrize(("unit", "worth", "word"), [("kn", 1 / 1.852, "nd"), ("ms", 1 / 3.6, "m/s"), ("mph", 1 / 1.609344, "mph")])
def test_the_wind_is_written_in_its_unit_with_the_colours_of_its_km_h(unit: str, worth: float, word: str) -> None:
    plain, other = pages(), pages(wind_unit=unit)
    for k in plain:
        assert "km/h" in plain[k] and "km/h" not in other[k] and word in other[k], k
        assert colours(plain[k]) == colours(other[k]), k
    now = re.compile(r"(\d+) (?:km/h|nd|m/s|mph)")
    first = [int(now.search(text(p["home"])).group(1)) for p in (plain, other)]
    assert abs(first[1] - first[0] * worth) <= 1


def test_the_temperatures_are_written_in_f_with_the_colours_of_their_c() -> None:
    plain, other = pages(), pages(temp_unit="f")
    for k in plain:
        assert colours(plain[k]) == colours(other[k]), k
        a, b = ([float(v.replace("\u2212", "-").replace(",", ".")) for v in re.findall(r"(\u2212?\d+)\s*°", text(p[k]))] for p in (plain, other))
        assert len(a) == len(b) > 10
        assert all(abs(f - (c * 1.8 + 32)) <= 1.9 for c, f in zip(a, b, strict=True)), (k, a, b)


def every_page(units: dict[str, str]) -> dict[str, str]:
    """The pages besides Home and Day, and Day with its quarter hours, in the units given."""
    out = {f"place {k}": v for k, v in place("chamonix", config=units)["by_tab"].items()}
    out |= {f"mountain {t}": mountain(station(), tab=t, units=units)["page"] for t in ("snow", "area", "avalanches")}
    beaches = sea(beach(), config=units)
    out |= {f"sea {k}": beaches[k] for k in ("main", "windKmh", "surf", "plage", "later")}
    steps = quarters()
    for i, step in enumerate(steps["steps"]):
        step["wind_gust_kmh"] = 36.0 if i == 5 else 18.0
    out["quarters"] = day(answer(rain_nowcast=nowcast(), short_term=steps), config=units)["page"]
    return {k: text(v) for k, v in out.items()}


def test_every_page_writes_its_figures_in_the_units_with_their_name() -> None:
    plain, other = every_page({}), every_page({"wind_unit": "ms", "temp_unit": "f"})
    figure = r"(\u2212?\d+(?:,\d+)?)"
    value = lambda s: float(s.replace("\u2212", "-").replace(",", "."))  # noqa: E731
    seen = {"wind": 0, "temperature": 0}
    for k in plain:
        assert "km/h" not in other[k], k
        assert re.findall(r"(?<!0 )(?<!0)°C", other[k]) == [], k  # "0 °C" is the name of a level, not a figure
        speeds = [[value(v) for v in re.findall(rf"{figure} {unit}", page[k])] for page, unit in ((plain, "km/h"), (other, "m/s"))]
        assert len(speeds[0]) == len(speeds[1]), k
        assert all(abs(b - a / 3.6) <= 0.7 for a, b in zip(*speeds, strict=True)), (k, speeds)
        seen["wind"] += len(speeds[0])
        if k.startswith("mountain"):  # every degree of this page is a temperature (on the others, some are directions)
            degrees = [[value(v) for v in re.findall(rf"{figure}°", page[k])] for page in (plain, other)]
            assert len(degrees[0]) == len(degrees[1]), k
            assert all(abs(f - (c * 1.8 + 32)) <= 1.5 for c, f in zip(*degrees, strict=True)), (k, degrees)
            assert plain[k].count("m °C") == other[k].count("m °F") >= 2, k  # the names of the rows, the top and the foot
            seen["temperature"] += len(degrees[0])
    assert seen["wind"] > 10 and seen["temperature"] > 10, seen
    assert "rafales km/h 36 à" in plain["quarters"] and "rafales m/s 10 à" in other["quarters"]


def test_the_wind_tab_opens_in_knots_or_in_the_unit_of_the_card() -> None:
    assert "c.knots = this._knots ?? (c.spdUnit === 'kmh' || c.spdUnit === 'kn');" in SOURCE


@pytest.mark.parametrize("width", [300, 344, 360, 412, 480, 960])
def test_a_larger_text_never_leaves_a_block_less_than_it_needs(width: int) -> None:
    code = "\n".join(line for line in SOURCE.split("\n") if re.match(r"const (?:TEXT_|DENSITIES|unitOf|zoomOf|densityOf|padOf|clamp)", line))
    ask = f"[['normal','normal'],['large','normal'],['larger','normal'],['larger','airy']].map(([s, d]) => {{ const k = {{ text_size: s, density: d }}, z = zoomOf(k, {width}); return [z, Math.floor(({width} - 2) / z) - 2 * padOf(k, false)]; }})"
    run = subprocess.run(["node", "-p", f"{code}\nJSON.stringify({ask})"], capture_output=True, text=True, encoding="utf-8", check=True)
    got = json.loads(run.stdout)
    assert got[0][0] == 1 and all(1 <= z <= 1.3 for z, _ in got)
    assert all(room >= 255 for z, room in got if z > 1)
    if width >= 412:
        assert got[1][0] == 1.15 and (got[2][0] == 1.3 or width == 412)


def test_a_difference_is_not_shifted_and_a_scale_has_no_unit_left() -> None:
    assert "degGap = (v) => (degUnit === 'f' ? v * 1.8 : v);" in SOURCE
    # No page writes a speed or a temperature by hand: the units come from the context.
    drawn = SOURCE[SOURCE.index("// ------------------------------------------------------------------------------------------------------------------ blocks") :]
    code = "\n".join(line.split(" // ")[0] for line in drawn.split("\n") if not line.lstrip().startswith("//"))
    assert [line.strip()[:120] for line in code.split("\n") if "km/h" in line and "m.windUnit ||" not in line] == []


def test_the_density_changes_the_width_left_to_the_blocks() -> None:
    def strip(**config: Any) -> int:
        return max(int(float(w)) for w in re.findall(r"grid-template-columns:(\d+(?:\.\d+)?)px", day(FRANCE, config=config, width=960)["home"]))

    assert strip(density="airy") <= strip() <= strip(density="compact") and strip(density="airy") < strip(density="compact")


def test_nothing_moves_when_asked() -> None:
    assert ' anim"' in pages(sky_animation=True)["home"]
    assert ' anim"' not in pages(sky_animation=True, animations="none")["home"]
    assert SOURCE.count("prefers-reduced-motion: reduce)'") == 1  # one reading of the system, with the setting (`stillOf`)


def test_the_larger_text_undoes_itself_on_the_map() -> None:
    assert "const TEXT_SIZES = { normal: 1, large: 1.15, larger: 1.3 }" in SOURCE
    assert ".carte-zone{zoom:calc(1/var(--vc-zoom,1));" in SOURCE
