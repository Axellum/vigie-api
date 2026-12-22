"""The units, the size of the text, the density and the animations of the card (the second part of the settings of 2026-12-22).

A figure is kept, coloured and compared in km/h and in °C whatever the unit it is written in, and without these settings the card is
drawn as before. What the browser measures (the larger text) is seen in the demo; here, the width the pages are laid in.
"""

from __future__ import annotations

import re
import shutil
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .test_card_day import answer, day, nowcast
from .test_card_forecast_style import same_ids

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
