"""The Mountain page of the card (sketch "Montagne · sous-menu des stations" of 2026-11-27, without the tiles of SkiRadar nor the
"open" pill): the stations of its configuration, a sentence, the tiles of the avalanches, the freezing level and the fresh snow,
the bulletin with its aspects, 24 hours at the top and at the base, the days at the top. Since sketch B of 2026-12-19 these are in three
tabs (Area, Avalanche, Altitude); the ribbon of 72 hours of the Area tab has its own file (``test_card_mountain_tabs.py``).

The weather of a station is the recorded answer of Chamonix moved to the altitudes asked (``payloads.station_point``: the API's
``elevation`` was not recorded yet); the bulletins are real ones, recorded on 2026-11-27. The page is drawn by Node outside a
browser, like the other pages.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .payloads import station_point
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

EVENING = 1_795_378_800  # 2026-11-22 20:20 UTC, a few minutes after the read of Chamonix
CHAMONIX = recorded("point_chamonix_2026-11-22.json")
STATIONS = [
    {"name": "Chamonix", "latitude": 45.92, "longitude": 6.87, "base_m": 1350, "top_m": 2400},
    {"name": "Gourette", "latitude": 42.96, "longitude": -0.335, "base_m": 1350, "top_m": 2400},
]

RUNNER = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(`Date.now = () => ${Number(input.now_ms)};`, context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`(() => {
  const i = __input;
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, _station: i.station || 0, ...(i.config || {}) };
  const c = makeContext(i.lang, true, i.width, { point: i.home, warnings: null, tides: null, normals: null }, config);
  c.mountain = i.mountain;
  c.mountainError = i.error || null;
  c.mtnTab = i.tab || null;
  c.mtnTime = i.time ?? null;
  c.mtnRunsAll = !!i.runs_all;
  const page = pageMountain(c);
  return JSON.stringify({ page, pages: availablePages(c, PAGE_IDS), stations: stationsOf(config), asks: stationsOf(config).map(stationAsk),
    icons: nav(c, ['home', 'mountain'], 'mountain', true), names: nav(c, ['home', 'mountain'], 'mountain', 'names'),
    narrow: c.mountainTilesNarrow ? c.mountainTilesNarrow() : null,
    view: c.mountainView ? c.mountainView.view(i.view ?? 0) : null, rows: c.mountainView ? c.mountainView.rows.length : 0 });
})()`, context));
"""


def station(avalanches: str | None = "avalanches_chamonix_2026-11-27.json", **kw: Any) -> dict[str, Any]:
    """What ``vigie/card/mountain`` answers for Chamonix, 1 350 to 2 400 m (the integration trims more; the page reads the same)."""
    return {
        "language": "fr",
        "top": station_point(CHAMONIX, 2400, -8.0, **kw),
        "base": station_point(CHAMONIX, 1350, -1.5, **kw),
        "avalanches": recorded(avalanches) if avalanches else None,
        "elevation_ignored": False,
    }


def render(mountain: Any, *, lang: str = "fr", width: int = 480, stations: Any = None, index: int = 0, error: str | None = None,
           tab: str | None = None, time: int | None = None, view: int | None = None, now: int = EVENING, runs_all: bool = False,
           units: dict[str, Any] | None = None) -> dict[str, Any]:
    config = {"stations": STATIONS if stations is None else stations, **(units or {})}
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "home": CHAMONIX, "mountain": mountain, "config": config,
                          "station": index, "error": error, "tab": tab, "time": time, "view": view, "runs_all": runs_all}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_page_is_there_only_with_a_station_that_can_be_read() -> None:
    """A position is enough: an altitude not typed, or out of bounds, is the one of the station's ski area (the integration's)."""
    assert "mountain" in render(station())["pages"]
    assert "mountain" not in render(station(), stations=[])["pages"]
    odd = [{"name": " No top ", "latitude": 45.9, "longitude": 6.8}, {"latitude": 95, "longitude": 6.8, "top_m": 2000},
           {"latitude": 45.9, "longitude": 6.8, "top_m": 12000, "ski_area": "ski-x-1"}, {"latitude": 45.9, "longitude": 6.8, "top_m": 2000, "base_m": "bas"},
           {"name": "No place", "top_m": 2000}]
    out = render(station(), stations=odd)
    assert out["stations"] == [
        {"at": 0, "name": "No top", "latitude": 45.9, "longitude": 6.8, "ski_area": None, "top_m": None, "base_m": None},
        {"at": 1, "name": None, "latitude": 45.9, "longitude": 6.8, "ski_area": "ski-x-1", "top_m": None, "base_m": None},
        {"at": 2, "name": None, "latitude": 45.9, "longitude": 6.8, "ski_area": None, "top_m": 2000, "base_m": None},
    ]
    # What the integration is asked: the altitudes typed, the area and the name (they give the altitudes missing, the runs and the landscape).
    assert out["asks"] == [{"lat": 45.9, "lon": 6.8, "name": "No top"}, {"lat": 45.9, "lon": 6.8, "ski_area": "ski-x-1"}, {"lat": 45.9, "lon": 6.8, "top_m": 2000}]
    assert render(station())["asks"][0] == {"lat": 45.92, "lon": 6.87, "top_m": 2400, "base_m": 1350, "name": "Chamonix"}
    assert len(render(station(), stations=[STATIONS[0]] * 9)["stations"]) == 6


def test_the_page_of_a_station_as_the_sketch_draws_it() -> None:
    """The head (the chips, the name, the altitudes, the sentence) and the three tabs, each with what the old single page had."""
    out = render(station())
    page, words = out["page"], text(out["page"])
    # The stations as chips, the one shown first; the three tabs, the Area one open; its name, its altitudes and the sentence.
    assert page.count('data-station="') == 2 and 'class="sch on" data-station="0"' in page
    assert page.count("data-mtn-tab=") == 3 and 'data-mtn-tab="domain" aria-pressed="true"' in page
    assert words.startswith("Chamonix Gourette Domaine Avalanche Altitude")
    assert "Chamonix 1 350 m – 2 400 m" in words
    assert "Neige en ce moment jusqu’au pied" in words  # it snows at 20:00 at the top (-5.6 °C) and at the base (0.9 °C)
    assert "Données : Météo-France" in words and "relayées par Vigie" in words
    # Altitude: the tiles (the danger of the bulletin, the freezing level now and where it goes, the next fresh snow), 24 hours at the
    # top and at the base, then the days at the top.
    alt = render(station(), tab="altitude")["page"]
    words = text(alt)
    assert 'data-mtn-tab="altitude" aria-pressed="true"' in alt and "data-mtn-range" not in alt
    assert "3 Avalanches marqué" in words
    # 1 500 m now, 10 m higher each hour: up to 2 170 m at the 68th hour, the last four (2 180 to 2 210 m) above a foot below 0 °C,
    # which the temperatures say is under the foot (``test_card_mountain_freezing_guard.py``)
    assert "Iso 0 1 500 m jusqu’à 2 170 m mercredi" in words
    assert "Neige fraîche 15 cm Aujourd’hui · chance 100 %" in words
    assert "24 h · en haut et en bas" in words and "en haut −6°" in words and "en bas 1°" in words
    assert "Neige ou pluie estimée d’après la température de l’heure." in words
    assert "7 jours · en haut" in words and words.count(" cm ") >= 4
    # Avalanche: the bulletin, its two altitudes, the aspects of its problems (all eight) on the rose, the problems, what comes next, the link.
    ava = render(station(), tab="avalanche")["page"]
    words = text(ava)
    assert "Bulletin d’avalanches Météo-France · Mont-Blanc" in words
    assert "3 au-dessus de 2 700 m 2 en dessous de 2 700 m" in words
    assert ava.count('stroke="var(--vc-carte)" stroke-width="1.5"') == 8 and ava.count('fill="#FFA24D" stroke="var(--vc-carte)"') == 8
    assert "Neige soufflée toutes les pentes" in words and "Avalanches de glissement toutes les pentes" in words
    assert "Ensuite : Indice de risque marqué" in words and "Le bulletin d’avalanche de Météo-France" in words
    assert "24 h · en haut" not in words and "7 jours" not in words and "data-mtn-range" not in ava


def test_rain_that_freezes_is_never_said_nor_drawn_as_snow() -> None:
    # The cold alone made snow of it, at 1 °C and under: freezing rain is rain whatever the cold (WMO 56, 57, 66, 67).
    def page(top: int, base: int) -> str:
        cold = station()
        for end, code in (("top", top), ("base", base)):
            for h in cold[end]["hourly"]:
                h.update(temp_c=-1.0, precipitation_mm=1.0, weather_code=code)
        return render(cold)["page"] + render(cold, tab="altitude")["page"]  # the 24 hours are in the tab of the altitudes

    def in_snow(html: str) -> dict[str, bool]:
        """Whether the bars of the ribbon, those of the 24 hours and the amounts of the table have the look of snow (dark theme)."""
        return {
            "ribbon": bool(re.search(r'<rect [^>]*fill="#FFFFFF"', html)),
            "24 hours": bool(re.search(r'<div class="mb"><i style="[^"]*#FFFFFF', html)),
            "table": '<b style="color:#F4F7FA">1' in html,
        }

    snow = page(73, 73)
    assert "Neige en ce moment jusqu’au pied" in text(snow)
    assert in_snow(snow) == {"ribbon": True, "24 hours": True, "table": True}
    for code in (56, 57, 66, 67):
        html = page(code, code)
        assert "Pluie en ce moment jusqu’en haut" in text(html) and "Neige en ce moment" not in text(html), code
        assert in_snow(html) == {"ribbon": False, "24 hours": False, "table": False}, code
    # freezing at the top over snow at the base: the rain is said, not that it goes up to the top
    mixed = text(page(66, 73))
    assert "Pluie en ce moment" in mixed and "jusqu’en haut" not in mixed


def test_a_bulletin_of_avalanche_report_in_english_with_its_aspects_and_trend() -> None:
    out = render(station("avalanches_stubai_2026-11-27.json"), lang="en", tab="avalanche")
    page, words = out["page"], text(out["page"])
    assert "Avalanche bulletin Avalanche.report" in words and "AT-07-14-03" not in words  # its area has a code, not a name
    assert "2 above 2,400 m 1 below 2,400 m" in words
    assert "Persistent weak layers aspects N, NE, E, W, NW, from 2,400 m to 2,900 m" in words
    assert "Wind slab aspects N, NE, E, W, NW, above 2,200 m" in words and "Trend: steady" in words
    assert page.count('fill="#FFD25C" stroke="var(--vc-carte)"') == 5  # N, NE, E, W, NW in the colour of level 2
    assert "Freezing level 1,500 m up to 2,170 m Wednesday" in text(render(station("avalanches_stubai_2026-11-27.json"), lang="en", tab="altitude")["page"])


def test_one_level_at_every_altitude() -> None:
    out = render(station("avalanches_gourette_2026-11-27.json"), tab="avalanche")
    words = text(out["page"])
    assert "Bulletin d’avalanches Météo-France · Aspe Ossau" in words and "2 à toutes les altitudes" in words
    # The problems in the card's words, their six aspects in French (SO, not SW) and on the rose.
    assert "Neige fraîche pentes N, NE, E, SE, S, SO" in words and "Neige mouillée pentes N, NE, E, SE, S, SO" in words
    assert out["page"].count('fill="#FFD25C" stroke="var(--vc-carte)"') == 6


@pytest.mark.parametrize(
    ("status", "said", "tile"),
    [
        ("confirmed_none", "Pas de bulletin d’avalanche en cours pour ce lieu", "pas de bulletin"),
        ("outside_coverage", "Aucun bulletin d’avalanche relayé par Vigie ne couvre ce lieu.", "non couvert"),
        ("unavailable", "Le bulletin d’avalanche ne répond pas pour le moment.", "indisponible"),
    ],
)
def test_without_a_bulletin_in_force_the_page_says_why(status: str, said: str, tile: str) -> None:
    answer = station(None)
    answer["avalanches"] = {"status": status, "covered_by": None, "bulletins": [], "attribution": None}
    words = text(render(answer)["page"])
    assert said in words and "Iso 0" in words
    assert tile in text(render(answer, tab="altitude")["page"])


def test_what_is_not_given_is_not_drawn() -> None:
    """No freezing level (an instance before it), no fresh snow, no bulletin: no tile for them, no empty box."""
    answer = station(None, freezing=False)
    for part in ("top", "base"):
        for day in answer[part]["daily"]:
            day.pop("snowfall_cm")
    words = text(render(answer, tab="altitude")["page"])
    assert "Iso 0" not in words and "Neige fraîche" not in words and "Avalanches" not in words and "Bulletin" not in words
    # the days without fresh snow: their legend alone, the wind the model's, 10 m above the ground (« max/min » closed up: the
    # legend with fresh snow fits a card of 340 px, 2026-12-21)
    assert "24 h · en haut et en bas" in words and "max/min · vent 10 m" in words
    # The Area tab: no summary without a bulletin nor snow, no freezing-level line, and the wind and the table of the hours.
    area = render(answer)["page"]
    assert "Iso 0" not in text(area) and 'class="mt mtav mtsum"' not in area and "data-mtn-range" in area and "Vent/raf." in text(area)


def test_an_instance_older_than_the_altitude_is_said() -> None:
    words = text(render({"language": "fr", "top": None, "base": None, "avalanches": None, "elevation_ignored": True})["page"])
    assert "L’instance Vigie ne donne pas encore la météo à l’altitude choisie" in words and "Iso 0" not in words


def test_the_second_station_and_the_waiting() -> None:
    out = render(station(), index=1)
    assert 'class="sch on" data-station="1"' in out["page"] and text(out["page"]).count("Gourette") == 2
    assert "Chargement…" in text(render(None)["page"]) and "Les données de Vigie ne répondent pas" in text(render(None, error="error")["page"])


def test_the_bar_of_icons_when_the_names_do_not_fit() -> None:
    icons = render(station())["icons"]
    assert 'aria-label="Montagne"' in icons and 'aria-label="Accueil"' in icons and "<span>" not in icons


def test_a_narrow_card_puts_the_avalanches_on_the_whole_width() -> None:
    page = render(station(), width=339, tab="altitude")["page"]
    assert 'class="mt mtav" style="grid-column:1 / -1"' in page and "grid-template-columns:repeat(2,minmax(0,1fr))" in page
    assert 'grid-column' not in render(station(), width=480, tab="altitude")["page"]


def test_the_fresh_snow_is_the_one_of_the_seven_days_shown() -> None:
    """Seen on a real Home Assistant: "21 cm Tuesday" in the tile, the Tuesday of the next week (11 days ahead), while the seven
    days under it showed none. The tile reads the days the page shows, with the threshold of their pills (what rounds to 1 cm)."""
    answer = station()
    for index, day in enumerate(answer["top"]["daily"]):
        day["snowfall_cm"] = 21.0 if index == 10 else 0.0
    words = text(render(answer, tab="altitude")["page"])
    assert "Neige fraîche 0 cm Rien sur 7 jours" in words and "21" not in words.split("Neige fraîche")[1].split("24 h")[0]
    answer["top"]["daily"][3]["snowfall_cm"] = 0.5  # shown "1 cm" in its day's pill: the tile says the same day
    words = text(render(answer, tab="altitude")["page"])
    assert "Neige fraîche 1 cm" in words and "chance" in words.split("Neige fraîche")[1].split("24 h")[0]


def test_the_tiles_drawn_again_on_two_rows_when_a_word_is_cut() -> None:
    """The card measures the tiles once drawn ("considerable" cut in English at 480 px): it draws them again, the avalanches on
    the whole width and the two others under them."""
    out = render(station(), lang="en", width=480, tab="altitude")
    assert "data-narrow" not in out["page"]
    assert 'data-narrow="1"' in out["narrow"] and 'class="mt mtav" style="grid-column:1 / -1"' in out["narrow"]
    assert "grid-template-columns:repeat(2,minmax(0,1fr))" in out["narrow"] and "considerable" in out["narrow"]


def test_a_wide_bar_drops_its_icons_before_its_names() -> None:
    names = render(station(), width=1144)["names"]
    assert "<span>Montagne</span>" in names and "<svg" not in names and "aria-label" not in names


def test_the_snow_on_the_ground_from_the_top_down_with_the_station_on_its_row() -> None:
    """Sketch B of 2026-11-29: one bar per level of the model, the measured depth in blue at its altitude, the sources under it."""
    page = text(render({**station(), "snow": recorded("snow_chamonix_2026-11-29.json")}, tab="altitude")["page"])
    assert "Neige au sol · du pied au sommet" in page
    words = page[page.index("Neige au sol") :]  # the station's altitudes are also in its title
    assert words.index("2 400 m") < words.index("1 850 m") < words.index("1 800 m") < words.index("1 350 m")
    assert "1,25 m" in words and "mesuré : 1,45 m" in words and "25 cm" in words
    assert "massif Mont-Blanc" in words and "la hauteur est interpolée" in words and "LA FLEGERE" in words
    assert page.index("Neige au sol") < page.index("24 h · en haut et en bas") and "Bulletin d’avalanches" not in page


def test_no_snow_block_without_an_answer_or_outside_the_massifs() -> None:
    for tab in ("domain", "altitude"):
        # The landscape says in three words that it shows none; no block, no bar.
        assert "Neige au sol" not in text(render(station(), tab=tab)["page"]).replace("Neige au sol inconnue", "")
        outside = {"status": "outside_coverage", "levels": [], "station": None, "attribution": "x"}
        assert "Neige au sol" not in text(render({**station(), "snow": outside}, tab=tab)["page"]).replace("Neige au sol inconnue", "")


def _snow_bars(depths: list[int]) -> tuple[list[float], str]:
    """The widths of the bars of the snow block for these depths (one level each, from the top down), and its words."""
    snow = recorded("snow_chamonix_2026-11-29.json")
    levels = [{"elevation_m": 2400 - 300 * i, "depth_cm": depth, "interpolated": False} for i, depth in enumerate(depths)]
    html = render({**station(), "snow": {**snow, "levels": levels, "station": None}}, tab="altitude")["page"]
    block = html[html.index("Neige au sol") : html.index("Une barre pleine") + 200]
    return [float(width) for width in re.findall(r'<rect x="[\d.]+" y="[\d.-]+" width="([\d.]+)"', block)], text(block)


def test_the_snow_bars_have_a_fixed_scale_of_two_metres() -> None:
    """Owner's choice of 2026-11-29: 11 cm must look small, not fill the bar as the deepest of the place."""
    little, words = _snow_bars([11, 8, 0])
    deep, _ = _snow_bars([150, 110, 0])
    assert len(little) == len(deep) == 2
    assert little[0] / deep[0] == pytest.approx(11 / 150, rel=0.02)
    assert "Une barre pleine = 2 m, un pointillé par mètre." in words
    # Deeper than 2 m: the scale goes to the next whole metre, the bars keep their order.
    deeper, words = _snow_bars([320, 250, 120])
    assert deeper[0] > deeper[1] > deeper[2] and "Une barre pleine = 4 m" in words


AREA = {"id": "ski-brevent-flegere-chamonix-e2ce", "name": "Brévent/Flégère (Chamonix)", "distance_km": 0.6, "foot_m": 1350, "top_m": 2400, "country": "FR"}


def test_a_station_without_altitudes_draws_those_of_its_ski_area_and_says_so() -> None:
    """Nothing typed but a position: the name, the altitudes and the credit come with the answer (its area)."""
    out = render({**station(), "area": AREA, "top_m": 2400, "base_m": 1350}, stations=[{"latitude": 45.92, "longitude": 6.87}])
    words = text(out["page"])
    assert "Brévent/Flégère (Chamonix) 1 350 m – 2 400 m" in words
    assert "Altitudes des remontées du domaine Brévent/Flégère (Chamonix)" in words
    assert "Données : Météo-France (AROME, ARPEGE, BRA), Open-Meteo, IGN, OpenStreetMap · relayées par Vigie" in words  # after the weather's
    assert "Neige en ce moment jusqu’au pied" in words  # the page as with the altitudes typed
    assert "en haut −6°" in text(render({**station(), "area": AREA, "top_m": 2400, "base_m": 1350}, stations=[{"latitude": 45.92, "longitude": 6.87}], tab="altitude")["page"])
    # Its own name kept; abroad the ground of the lifts is Copernicus'.
    out = render({**station(), "area": {**AREA, "country": "CH"}, "top_m": 2400, "base_m": 1350}, lang="en",
                 stations=[{"name": "Home slope", "latitude": 45.92, "longitude": 6.87}])
    words = text(out["page"])
    assert "Home slope 1,350 m – 2,400 m" in words and "Altitudes of the lifts of the Brévent/Flégère (Chamonix) area" in words
    # (Copernicus named for the ground of the lifts only: the air quality the credit of the weather carries is not drawn here)
    assert "Data: Météo-France (AROME, ARPEGE, BRA), Open-Meteo, OpenStreetMap, Copernicus · relayed by Vigie" in words and "IGN" not in words


def test_altitudes_typed_are_drawn_without_the_area() -> None:
    words = text(render({**station(), "area": None, "top_m": 2400, "base_m": 1350})["page"])
    assert "Chamonix 1 350 m – 2 400 m" in words and "remontées" not in words and "IGN" not in words


def test_a_station_whose_altitudes_nobody_gives_says_how_to_give_them() -> None:
    nothing = {"language": "fr", "top": None, "base": None, "avalanches": None, "snow": None, "elevation_ignored": False, "area": None,
               "top_m": None, "base_m": None}
    out = render(nothing, stations=[{"name": "coterets", "latitude": 42.889, "longitude": -0.114}])
    words = text(out["page"])
    assert words.startswith("coterets Aucun") and not re.search(r"\d m", words)
    assert "Aucun domaine skiable du même nom ni à cette position : choisissez-le, ou saisissez l’altitude du haut, dans l’éditeur de la carte." in words
    words = text(render(nothing, stations=[{"name": "coterets", "latitude": 42.889, "longitude": -0.114, "ski_area": "ski-gone-0000"}])["page"])
    assert "Le domaine skiable choisi n’est plus à moins de 30 km de cette position" in words
    # Before the answer: the station's name and "loading", no altitude.
    assert "Chargement" in text(render(None, stations=[{"name": "coterets", "latitude": 42.889, "longitude": -0.114}])["page"])


def test_a_dry_day_at_the_top_ends_where_rain_is_likely() -> None:
    """No amount in the 24 hours, and yet one chance in two or more in one of them (the rule of the sentence of the next twelve hours)."""

    def said(chances: dict[int, int]) -> str:
        data = station()
        for spot in (data["top"], data["base"]):
            for h in spot["hourly"]:
                h["precipitation_mm"], h["precipitation_probability_pct"] = 0.0, chances.get(h["time_utc"] // 3600 - EVENING // 3600)
        return text(render(data)["page"])

    assert "Sec pour 24 h" in said({}) and "Sec pour 24 h" in said({3: 49})
    assert "Sec jusqu’à demain 0 h" in said({3: 77}) and "Sec pour 24 h" not in said({3: 77})
    assert "Chance de pluie 90 %" in said({0: 90})
    assert "Sec jusqu’à demain 20 h" in said({23: 77})  # an hour gone by today: its day is said


def test_a_day_with_likely_rain_is_not_the_fine_day() -> None:
    data = station()
    for spot in (data["top"], data["base"]):
        for h in spot["hourly"]:
            h["precipitation_mm"], h["precipitation_probability_pct"] = 0.0, 90 if h["time_utc"] // 3600 == EVENING // 3600 else 0
        for d in spot["daily"]:
            d["code"] = 0
    words = text(render(data)["page"])
    assert "grand beau demain" in words and "grand beau aujourd’hui" not in words


def test_a_bulletin_past_its_end_is_no_longer_the_danger_of_now() -> None:
    # The integration keeps its last answer while the instance is silent: the bulletin of Chamonix, a 3, ends on 27 November at 17:00 UTC.
    end = 1_795_798_800
    kept = station()
    before = {tab: text(render(kept, tab=tab, now=end - 60)["page"]) for tab in ("domain", "avalanche", "altitude")}
    after = {tab: text(render(kept, tab=tab, now=end)["page"]) for tab in ("domain", "avalanche", "altitude")}
    assert "Marqué" in before["domain"] and "3 au-dessus de 2 700 m" in before["avalanche"] and "3 Avalanches marqué" in before["altitude"]
    for page in after.values():
        assert "arqué" not in page and "2 700" not in page and "hors saison" not in page
    for tab in ("domain", "avalanche"):
        assert "Le bulletin d’avalanche ne répond pas pour le moment." in after[tab]
    assert "Avalanches indisponible" in after["altitude"]
    # without an end that can be read: 26 hours after it begins (26 November, 15:00 UTC), as the API counts
    del kept["avalanches"]["bulletins"][0]["valid_until"]
    assert "Marqué" in text(render(kept, now=end - 60)["page"]) and "arqué" not in text(render(kept, now=end)["page"])


def test_the_strongest_bulletin_in_force_is_the_one_drawn() -> None:
    both = station()
    first = both["avalanches"]["bulletins"][0]
    following = {**first, "max_danger_level": 4, "danger_ratings": [{"level": 4, "valid_time_period": "all_day", "elevation": None}],
                 "valid_until": "2026-11-28T17:00:00Z"}
    both["avalanches"]["bulletins"].append(following)
    both["avalanches"]["max_danger_level"] = 4
    assert "Mont-Blanc · Fort" in text(render(both)["page"])
    assert "Mont-Blanc · Fort" in text(render(both, now=1_795_798_800)["page"])  # the first one over, the next one stays
