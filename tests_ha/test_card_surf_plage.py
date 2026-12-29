"""The Surf and Beach pages of the card (ADR 0084): the same beach as the Sea page, shown to the one who rides (the round, the sea
floor in section with the estimated breaking point, what the profile says, the hours and the days to come) and to the one who
walks (the sea in a word, the air, the sand left by the tide, the tiles, the tide of the day, the weather and the sea to come).

The beach is what ``vigie/card/beach`` answers for the Plage des Corsaires, made by the integration's own trimming from the real
answers recorded on 2026-11-27 (the air: the hours of Lorient of 2026-12-11, moved to the day of the beach), the sea floor from the
bundled survey. The clock is frozen at 18:12 in Biarritz. The pages are drawn by Node outside a browser, like the others.
"""

from __future__ import annotations

import copy
import datetime as dt
import gzip
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.weather_data import (
    bathing_site,
    beach_activities,
    beach_forecast,
    beach_outlook,
    beach_seabed,
    beach_water,
    beach_weather,
)

from .conftest import SPOT, recorded
from .test_card_season import text
from .test_card_temperature_colours import contrast, frost, over, rgb
from .test_card_towns import run

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

READ_UTC = 1_795_799_503  # 2026-11-27 17:11:43 UTC
NOW = READ_UTC + 17  # 18:12 in Biarritz
FORECAST = recorded(f"surfspot_{SPOT}_2026-11-27.json")
ACTIVITIES = recorded(f"activities_{SPOT}_2026-11-27.json")
BATHING = recorded(f"seaplaces_{SPOT}_2026-11-27.json")
POINT = recorded("point_biarritz_2026-11-22.json")
AIR = recorded("point_lorient_2026-12-11.json")
SEABED = recorded(f"seabed_{SPOT}_2026-12-15.json")
NEAR = {"id": SPOT, "name": "Plage des Corsaires", "place": "Biarritz", "distance_km": 1.2}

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
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, _beach: 0, beaches: [i.spot_id], ...(i.config || {}) };
  const data = { point: i.home, warnings: null, tides: null, normals: null, spot: null, activities: null };
  const c = makeContext(i.lang, i.dark !== false, i.width, data, config);
  c.beach = i.beach; c.beachError = i.error || null; c.spots = [i.near]; c.keptReady = false;
  const marine = (seaTab, extra = {}) => pageMarine({ ...c, seaTab, knots: true, ...extra });
  const grouped = marineConfig({ pages: ['home', 'sea', 'plage', 'surf', 'map'], start_page: 'surf' });
  return JSON.stringify({ grouped, main: marine('plage'), wind: marine('wind'), windKmh: marine('wind', { knots: false }),
    ride: marine('surf', { seaProfile: 1, seaCut: true }), gapSurf: marine('surf', { seaCut: true, seaGap: 0 }), later: marine('plage', { seaTime: hourFrom(c) + 3600 }),
    far: marine('plage', { seaTime: hourFrom(c) + 50 * 3600 }), last: marine('plage', { seaTime: hourFrom(c) + 71 * 3600 }),
    farWind: marine('wind', { seaTime: hourFrom(c) + 60 * 3600 }), farSurf: marine('surf', { seaTime: hourFrom(c) + 60 * 3600 }),
    lateWind: marine('wind', { seaTime: hourFrom(c) + 13 * 3600 }), lateSurf: marine('surf', { seaTime: hourFrom(c) + 13 * 3600 }),
    midSurf: marine('surf', { seaTime: hourFrom(c) + 35 * 3600 }),
    surf: pageSurf(c), plage: pagePlage(c), pages: availablePages(c, PAGE_IDS),
    breaks: i.floor_tests ? i.floor_tests.map(([tide, hs, said]) => { const f = seabedOf(c.beach); if (!f) return 'nofloor'; const shore = shoreOf(f, tide), b = breakAt(f, tide, hs); if (said) return surfCut(c, 480, f, { tide, hs, shore, brk: b }); return b.why === 'here' ? b.m : b.why; }) : null });
})()`, context));
"""


WIDTHS = r"""
const fs = require('fs'), vm = require('vm');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
context.__input = input;
process.stdout.write(vm.runInContext(`JSON.stringify(Object.fromEntries(Object.entries(__input.spots).flatMap(([id, spot]) => {
  const floor = seabedOf({ seabed: { profile: __input.profile, profiles: spot.profiles } });
  return floor ? [[id, __input.tides.map((tide) => sandWidth(floor, tide))]] : [];
})))`, context));
"""


def shifted_air() -> dict[str, Any]:
    """The hours and the days of Lorient moved onto the day of the beach, on the hour."""
    air = copy.deepcopy(AIR)
    delta = (READ_UTC // 3600) * 3600 - air["hourly"][0]["time_utc"]
    for hour in air["hourly"]:
        hour["time_utc"] += delta
    gap = (dt.date(2026, 11, 27) - dt.date.fromisoformat(air["daily"][0]["date"])).days
    for day in air["daily"]:
        day["date"] = (dt.date.fromisoformat(day["date"]) + dt.timedelta(days=gap)).isoformat()
    return air


def beach(*, seabed: Any = SEABED, air: bool = True) -> dict[str, Any]:
    forecast = beach_forecast(copy.deepcopy(FORECAST), READ_UTC)
    assert forecast is not None
    return {
        "language": "fr",
        "spot": {**NEAR, **forecast["spot"]},
        "forecast": forecast,
        "activities": beach_activities(copy.deepcopy(ACTIVITIES), READ_UTC),
        "water": beach_water(POINT),
        "bathing": bathing_site(BATHING, FORECAST["spot"]),
        "outlook": beach_outlook(FORECAST, READ_UTC),
        "weather": beach_weather(shifted_air(), READ_UTC) if air else None,
        "seabed": beach_seabed(seabed) if seabed else None,
    }


def render(answer: Any, *, lang: str = "fr", width: int = 480, error: str | None = None, floor_tests: Any = None, now: int = NOW,
           dark: bool = True, config: dict[str, Any] | None = None) -> dict[str, Any]:
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "home": POINT, "beach": answer, "error": error,
                          "spot_id": SPOT, "near": NEAR, "floor_tests": floor_tests, "dark": dark, "config": config}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_surf_page_gives_the_round_the_section_the_profile_and_what_comes() -> None:
    out = render(beach())
    page, words = out["surf"], text(out["surf"])
    assert "Plage des Corsaires La plage regarde vers NO · 296°" in words
    # The round, the note of the hour, the words on the swell and the wind against the shore.
    assert "Houle de NO" in words and "Vent de SE" in words and "sur 8" in words
    assert "Bon" in words and "Houle de face · 3°" in words and "Vent de terre" in words
    # The tiles of the hour, and the sea floor of the survey.
    assert "Houle 1,1 m · 9 s NO · 6 kW/m" in words and "Vent 3 km/h rafales 6 · de terre" in words
    assert "Marée +1,6 m montante · pleine mer 18 h 25" in words and "Fond Sable levé 2020-2022" in words
    # The section, with the breaking point worked out from the swell and the tide, and what the profile says.
    # The distances are from the edge of the water (70 m from the spot at this tide), the depths under the water of now.
    assert "La plage en coupe estimation" in words and "les vagues cassent bord de l’eau" in words
    assert "Les vagues cassent à environ 15 m du bord , dans 1,5 m d’eau. Hauteurs grossies 5 fois. Voir le détail ›" in words
    assert "Profils du fond" not in words and "spot" not in words
    assert "Pente du haut de plage 2,2 %" in words
    assert re.search(r"Trait de côte \(0 m IGN69\) à \d+ m du bord ", words) and re.search(r"Barre de sable 0,5 m Profondeur", words)
    assert "Profondeur à 300 m du bord 6,8 m" in words
    # The hours and the days to come: a bar an hour (the tide as a line), the best hour, then day by day.
    assert "Les prochaines heures houle, note de Vigie, marée" in words and "Meilleur : Sam 9 h" in words
    assert "Jour par jour" in words and "Auj." in words and "2,4 m · 12 s" in words and "meilleur 9 h · 8/8" in words
    # What the page does not claim, and the credit of the survey.
    assert "levé de 2020-2022" in words and "Le déferlement est une estimation." in words
    assert "Données :" in words and 'role="img"' in page


def test_a_rain_of_now_without_an_amount_is_not_followed_by_0_mm_an_hour() -> None:
    def words(code: int, mm: float) -> str:
        answer = beach()
        answer["weather"]["current"].update(weather_code=code, precipitation_mm=mm)
        return text(render(answer)["plage"])

    assert "Pluie faible · 11°" in words(61, 0.0) and "0 mm/h" not in words(61, 0.0)
    assert "0,1 mm/h" in words(61, 0.07)
    assert "0,6 mm/h" in words(61, 0.6) and "0 mm/h" in words(3, 0.0)


def test_the_beach_page_gives_the_sea_the_air_the_sand_and_what_comes() -> None:
    out = render(beach())
    page, words = out["plage"], text(out["plage"])
    assert "Plage des Corsaires Vendredi 27 novembre · 18 h 12 eau 16°" in words
    assert "Mer peu agitée · 1,2 m" in words and "vent de terre de 3 km/h" in words and "Couvert · 11° ressenti 9°" in words
    # The sand left by the tide, now and at the next high and low waters, from the survey.
    assert "31 m de sable maintenant" in words and "31 m à pleine mer 18 h 25" in words and "82 m à basse mer 0 h 27" in words
    assert "≈ 31 m de sable" in words and "pleine mer 1,7 m" in words and "basse mer −1,6 m" in words
    assert "l’écart n’est pas calculé" in words and "levé en 2020-2022" in words
    # The tiles: the baïnes, the lifeguards, the water, the sun, the UV, the rain.
    for tile in ("Baïnes dès 21 h 27 jusqu’à 3 h 27", "Plage surveillée En saison pas tous les jours", "Qualité de l’eau Excellente classe sur 4 ans",
                 "Lever du soleil 8 h 15 coucher 17 h 32", "UV 0 faible", "Pluie Sec cette heure"):
        assert tile in words, tile
    assert "Pêche à pied" not in words
    # The tide of the day, the hourly table and the days with the sea.
    assert "Marée · 24 h" not in words and "Marée · 24 h" not in text(out["main"])
    assert "class=\"mc-hours\"" in page and "Les jours qui viennent ciel, pluie, vent, mer" in words
    assert "Auj." in words and "1,6 m" in words and "2,4 m" in words and "2,1 m" in words
    assert "Météo-France" in words.split("Données :")[1] and "suivent la règle du site" in words and "sauveteurs" not in words
    assert page.count("<svg") >= 4


def test_the_days_of_the_beach_say_the_low_of_the_night_and_the_high_of_the_daylight() -> None:
    answer = shifted_air()
    for d in answer["daily"]:
        d |= {"night_low": {"temp_c": 3.0, "time_utc": READ_UTC, "whole": True}, "day_high": {"temp_c": 21.0, "time_utc": READ_UTC, "whole": True}}
    page = render({**beach(), "weather": beach_weather(answer, READ_UTC)})["plage"]
    temps = re.findall(r'<span class="pltmp"[^>]*>(.*?)</span><span class="t3">(.*?)</span>', page)
    assert len(temps) >= 2 and set(temps) == {("21°", "3°")}


def test_the_beach_page_says_the_chance_where_it_is_likelier_wet_than_dry() -> None:
    answer = beach()
    for hour in answer["weather"]["hourly"]:
        hour.update(precipitation_mm=0.0, precipitation_probability_pct=98)
    for day in answer["weather"]["daily"]:
        day.update(rain_mm=0.4, rain_probability_pct=97)
    words = text(render(answer)["plage"]).replace("\u00a0", " ")
    assert "Chance de pluie 98 % cette heure" in words and words.count("97 %") >= 4
    assert not re.search(r"\b[Ss]ec\b", words)


def test_in_english_and_wide() -> None:
    out = render(beach(), lang="en", width=1144)
    surf, plage = text(out["surf"]), text(out["plage"])
    assert 'class="duo"' in out["surf"] and 'class="duo"' in out["plage"]
    assert "The beach faces NW · 296°" in surf and "The waves break about 15 m from the edge , in 1.5 m of water." in surf and "Slope of the upper beach 2.2 %" in surf
    assert "Day by day" in surf and "best 09:00 · 8/8" in surf
    assert "slight sea · 1.2 m" in plage and "offshore wind of 3 km/h" in plage and "Overcast · 11° feels like 9°" in plage
    assert "31 m of sand now" in plage and "The days to come" in plage and "rip currents in orange" in text(out["main"])


def test_without_a_survey_or_an_air_the_pages_give_what_they_have_and_no_more() -> None:
    out = render(beach(seabed=None, air=False))
    surf, plage = text(out["surf"]), text(out["plage"])
    # No section and no sand width: a line says why; the swell, the wind and the hours are still there.
    assert "Pas de levé du fond pour cette plage" in surf and "cassent" not in surf and "Pente du haut de plage" not in surf
    assert "Houle 1,1 m · 9 s" in surf and "Les prochaines heures" in surf
    assert "de sable" not in plage and "Coupe" not in plage and "plage en coupe" not in plage
    # No air: no weather, no hours and no days of it; the sea, the tide and the tiles stay.
    assert "Mer peu agitée" in plage and "Marée +1,6 m" in plage and "Les heures qui viennent" not in plage and "Les jours qui viennent" not in plage
    assert "ressenti" not in plage


def test_a_survey_with_nothing_in_it_is_not_drawn_and_a_gap_stops_the_breaking_point() -> None:
    empty = copy.deepcopy(SEABED)
    empty["profiles"] = [[None] * len(row) for row in empty["profiles"]]
    out = render(beach(seabed=empty))
    assert "Pas de levé du fond pour cette plage" in text(out["surf"]) and "cassent" not in text(out["surf"])
    # A wave of 1.1 m at +1.6 m of tide breaks at 85 m ; a bigger one further out ; a sea next to flat, nowhere ; a wave of 6 m
    # breaks already where the survey ends.
    out = render(beach(), floor_tests=[[1.6, 1.1], [1.6, 2.4], [1.6, 0.05], [-1.5, 6]])
    assert out["breaks"] == [85, 115, "flat", "farther"]


def holed(start_m: int, stop_m: int) -> dict[str, Any]:
    """The survey without the values from ``start_m`` to ``stop_m`` (both left out), on its five profiles."""
    survey = copy.deepcopy(SEABED)
    first, step = survey["profile"]["from_m"], survey["profile"]["step_m"]
    for row in survey["profiles"]:
        for i in range((start_m - first) // step, (stop_m - first) // step + 1):
            row[i] = None
    return survey


def test_a_small_gap_of_the_survey_is_joined_and_said_not_surveyed() -> None:
    """A gap let the water down to the bottom of the drawing, a blue column in the sand (the owner, 2026-12-27). Up to 50 m between
    two values it is joined by a dashed line, and touched it says that it is not surveyed; the breaking point is still found."""
    out = render(beach(seabed=holed(205, 245)), floor_tests=[[1.6, 1.1]])
    assert out["breaks"] == [85]
    assert out["surf"].count("data-sea-gap=") == 1 and 'stroke-dasharray="4 4"/>' in out["surf"]
    assert "url(#h" not in out["surf"] and "Hachures" not in text(out["surf"])
    assert text(out["gapSurf"]).count("non mesuré") == text(out["surf"]).count("non mesuré") + 2  # the bubble, over the title, and the legend of the detail
    assert "Pointillé : fond non mesuré." in text(out["gapSurf"])


def test_a_wide_gap_of_the_survey_is_hatched_and_never_said_too_shallow() -> None:
    """« La houle ne trouve pas assez de fond pour déferler » was said of a sea floor nobody surveyed, and of a wave breaking
    farther out than the survey: three cases, three sentences."""
    out = render(beach(seabed=holed(205, 250)), floor_tests=[[1.6, 1.1], [-1.5, 6]])
    assert out["breaks"] == ["unknown", "farther"]
    words = text(out["surf"])
    assert "data-sea-gap=" not in out["surf"] and "url(#h" in out["surf"]
    assert "Où les vagues cassent : inconnu, le fond n’est pas mesuré. Hachures : fond non mesuré." in words
    assert "environ" not in words and "assez de fond" not in words
    high = beach()
    for hour in high["forecast"]["hours"]:
        hour["swell"]["height_m"] = 9
    assert re.search(r"Les vagues cassent plus au large que le fond mesuré, à plus de \d+0 m du bord\.", text(render(high)["surf"]))


def shifted(metres: float) -> dict[str, Any]:
    """The survey with its heights raised by ``metres``: nothing missing, the water on it or not."""
    survey = copy.deepcopy(SEABED)
    survey["profiles"] = [[None if v is None else round(v + metres * 10) for v in row] for row in survey["profiles"]]
    return survey


def test_a_survey_without_the_edge_of_the_water_is_not_said_unsurveyed() -> None:
    """Socoa and Grand Crohot start under the water, a beach at low tide may end above it: the sea floor is surveyed there, without
    a hatch, and "not surveyed" was false (review of 2026-12-27)."""
    out = render(beach(seabed=shifted(-10)), floor_tests=[[1.6, 1.1], [1.6, 5]])
    assert out["breaks"][0] == "nearer" and isinstance(out["breaks"][1], int)
    words = text(out["surf"])
    assert "Les vagues cassent plus près du bord que le fond mesuré." in words and "url(#h" not in out["surf"]
    assert "bord de l’eau" not in words and "NaN" not in out["surf"] + out["plage"]
    high = beach(seabed=shifted(-10))
    for hour in high["forecast"]["hours"]:
        hour["swell"]["height_m"] = 5
    assert "Les vagues cassent dans environ 6,4 m d’eau. Le bord de l’eau n’est pas mesuré." in text(render(high)["surf"])
    out = render(beach(seabed=shifted(10)), floor_tests=[[1.6, 1.1]])
    assert out["breaks"] == ["dry"] and "À cette marée, l’eau est plus loin que le fond mesuré." in text(out["surf"])


def test_the_edge_of_the_water_is_the_one_the_waves_reach() -> None:
    """From the spot, as the app: at Pontaillac "370 m from the edge" crossed a point of rock of 7 m.
    A survey that ends on land (Nauzan) said "the water is past the sea floor surveyed" over its water."""
    def raised(start_m: int, stop_m: int, height: int) -> dict[str, Any]:
        survey = copy.deepcopy(SEABED)
        for row in survey["profiles"]:
            row[(start_m + 100) // 5 : (stop_m + 100) // 5 + 1] = [height] * ((stop_m - start_m) // 5 + 1)
        return survey

    rock = text(render(beach(seabed=raised(150, 200, 70)))["surf"])  # +7 m from 150 to 200 m, past the water of the beach
    assert "Les vagues cassent plus au large que des rochers ou un banc hors de l’eau, dans environ" in rock and "du bord ," not in rock
    bar = text(render(beach(seabed=raised(150, 160, 20)))["surf"])  # 0.4 m out of the water: a bar, the edge stays at 70 m
    assert "Les vagues cassent à environ 90 m du bord" in bar
    # A rock off the beach (Miramar) and a hollow behind the dune (Petit Bec) leave the width of the sand as it is.
    def sand(survey: dict[str, Any]) -> str:
        found = re.search(r"(\d+) m de sable maintenant", text(render(beach(seabed=survey))["plage"]))
        assert found
        return found.group(1)

    assert sand(SEABED) == sand(raised(150, 200, 70)) == sand(raised(-100, -90, 0))
    # A wide gap before the water, then the bed under water and an end on land (La Palmyre): water is in the survey, never "past" it.
    holed = raised(450, 500, 70)
    for row in holed["profiles"]:
        row[(5 + 100) // 5 : (90 + 100) // 5 + 1] = [None] * 18
    assert render(beach(seabed=holed), floor_tests=[[1.6, 1.1]])["breaks"] == ["land"]
    ends = render(beach(seabed=raised(450, 500, 70)), floor_tests=[[1.6, 1.1]])
    assert ends["breaks"] == ["land"] and "bord de l’eau" in text(ends["surf"])
    assert "inconnu, ce profil finit hors de l’eau." in text(ends["surf"]) and "plus loin que" not in text(ends["surf"])


def test_the_sand_never_grows_with_the_tide_on_any_surveyed_beach() -> None:
    """At low tide the water is behind the rocks of Pontaillac: they were taken for the dune, with 27 m of sand at low tide for 31 m at
    high tide (review of 2026-12-27). No width is said there; the others keep theirs."""
    survey = json.loads(gzip.decompress((Path(__file__).parents[1] / "app" / "data" / "surf-seabed-profiles.json.gz").read_bytes()))
    tides = [i / 4 for i in range(-10, 11)]
    result = subprocess.run(
        ["node", "-e", WIDTHS, str(CARD_FILE)], input=json.dumps({"spots": survey["spots"], "profile": survey["profile"], "tides": tides}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    widths = json.loads(result.stdout)
    assert len(widths) == 140
    for spot, row in widths.items():
        said = [width for width in row if width is not None]
        assert said == sorted(said, reverse=True), spot
    pontaillac = dict(zip(tides, widths["royan-plage-de-pontaillac"], strict=True))
    assert pontaillac[-1] is None and pontaillac[0] > pontaillac[1] > pontaillac[2] > 0
    aix = dict(zip(tides, widths["ile-d-aix-plage-de-l-anse-de-la-croix"], strict=True))
    assert aix[-2] > aix[2] > 0 and aix[2.5] is None  # at the highest tides, the moat of the fort


def test_waves_that_break_past_the_survey_are_at_no_distance_across_rocks() -> None:
    """At Chaucre "more than 270 m from the edge" crossed 2.5 m of rock out of the water (review of 2026-12-27)."""
    def said(rock: bool) -> str:
        survey = copy.deepcopy(SEABED)
        if rock:
            for row in survey["profiles"]:
                row[(150 + 100) // 5 : (200 + 100) // 5 + 1] = [70] * 11
        data = beach(seabed=survey)
        for hour in data["forecast"]["hours"]:
            hour["swell"]["height_m"] = 9.0
        return text(render(data)["surf"])

    assert "Les vagues cassent plus au large que le fond mesuré, à plus de" in said(rock=False)
    assert "Les vagues cassent plus au large que le fond mesuré." in said(rock=True)


def test_a_wide_gap_of_the_survey_is_not_taken_for_rocks_at_a_low_tide() -> None:
    """No value counted as 0 m: under a tide of -1 m, a gap of the survey of Gatseau became "rocks out of the water"."""
    holed = copy.deepcopy(SEABED)
    # A slope of 2 %: at -2.3 m the water starts 215 m from the spot, the survey stops from 230 to 290 m, the waves break at 340 m.
    holed["profiles"] = [[None if 66 <= i <= 78 else 40 - i for i in range(121)] for _ in range(5)]
    for tide in (-2.3, -1.8):
        words = text(render(beach(seabed=holed), floor_tests=[[tide, 2.0, True]])["breaks"][0])
        assert "du bord" in words and "rochers" not in words, tide


def test_what_the_section_names_is_inside_it_when_the_water_is_far_out() -> None:
    """At low tide the edge of the water of Moliets was past the 260 m of the Beach tab, its name against the side with no mark; the
    waves of Montalivet broke past the 400 m of the Surf tab (review of 2026-12-27)."""
    flat = copy.deepcopy(SEABED)
    # From the dune a slope of 1.4 %: the water at +1.6 m is 300 m from the spot, a wave of 2.4 m breaks past 400 m.
    flat["profiles"] = [[round((8 - 0.0145 * (i * 5) - 0.6) * 10) for i in range(121)] for _ in range(5)]
    data = beach(seabed=flat)
    for hour in data["forecast"]["hours"]:
        hour["swell"]["height_m"] = 1.6
    out = render(data)
    for tab in ("surf", "plage"):
        svg = re.search(r'<svg class="cut" viewBox="0 0 ([\d.]+) .*?</svg>', out[tab])
        assert svg, tab
        width = float(svg.group(1))
        edge = re.search(r'<circle cx="([\d.]+)" cy="[\d.]+" r="4.5"', svg.group(0))
        assert edge and 0 < float(edge.group(1)) < width, tab
        if tab == "surf":
            waves = re.search(r'<path d="M([\d.]+) 21V[\d.]+" stroke="[^"]+" stroke-width="2" stroke-dasharray="4 3"', svg.group(0))
            assert waves and float(edge.group(1)) < float(waves.group(1)) < width


@pytest.mark.parametrize("width", [300, 480, 1144])
def test_the_heights_of_the_section_are_five_times_its_distances_at_every_width(width: int) -> None:
    """They were 21 times, a flat beach a cliff, and changed with the width of the card. Read from the sand drawn: 5 m of distance
    and the height between two values of the survey."""
    page = render(beach(), width=width)["surf"]
    sand = re.search(r'<path d="M([-\d.]+) \d+ L([^"]+?) L[-\d.]+ \d+ Z" fill="#e6cf9c"/>', page)
    assert sand
    points = [tuple(map(float, p.split())) for p in sand.group(2).split(" L")]
    heights = [v / 10 for v in SEABED["profiles"][2]]
    across = (points[-1][0] - points[0][0]) / 600
    up = (points[-1][1] - points[4][1]) / (heights[4] - heights[-1])
    assert up / across == pytest.approx(5, rel=0.01)


def test_the_detail_gives_the_distances_the_survey_and_the_five_profiles() -> None:
    out = render(beach())
    words = text(out["ride"])
    assert "Le détail distance depuis le bord de l’eau" in words and "100 m 200 m 300 m 400 m 0" in words
    assert "Les chiffres : la profondeur maintenant. Hauteurs grossies 5 fois, la même échelle pour toutes les plages." in words
    assert "Levé de 2020-2022 : le sable bouge. Shom - IGN, 2025 (Litto3D, Licence Ouverte 2.0, pas pour la navigation)." in words
    assert "Profils du fond levé 2020-2022" in words and "Fermer le détail ›" in words
    assert 'aria-expanded="true"' in out["ride"] and 'aria-expanded="false"' in out["surf"]


def test_the_tide_can_turn_during_the_selected_hour() -> None:
    data = beach()
    high = next(e for e in data["activities"]["tide"]["extremes"] if e["kind"] == "high" and e["time_utc"] > NOW)
    high["time_utc"] = NOW - 60
    out = render(data)
    assert "La mer descend · basse mer" in text(out["main"])
    assert "descendante · basse mer" in text(out["ride"])


def test_only_sea_is_in_the_page_bar_and_the_tabs_share_the_beach() -> None:
    out = render(beach())
    assert "sea" in out["pages"] and not {"surf", "plage"}.intersection(out["pages"])
    assert out["grouped"] == {"pages": ["home", "sea", "map"], "start_page": "sea"}
    for mode in ("main", "wind", "ride"):
        page = out[mode]
        assert page.count("data-marine-tab=") == 3 and page.count("data-marine-range") == 1
        assert "Pêche à pied" not in page and "NaN" not in page and "undefined" not in page
    assert out["main"].index('class="mc-scene"') < out["main"].index('class="mc-hours"')
    assert 'data-marine-hour="1" aria-pressed="true"' in out["later"]
    assert 'data-marine-profile="1" aria-pressed="true"' in out["ride"]
    assert "nd" in text(out["wind"]) and "km/h" in text(out["windKmh"])
    # The spread of the gusts is the difference of the two figures written, in either unit.
    for key, unit in (("wind", "nd"), ("windKmh", "km/h")):
        mean, gust, spread = (int(re.search(rf"{word} (\d+) {unit}", text(out[key])).group(1)) for word in ("Vent", "Rafales", "Écart des rafales"))
        assert spread == gust - mean
    assert 'data-marine-unit="1" aria-pressed="true"' in out["windKmh"]
    out = render(None, error="unknown_command")
    assert "Pas de plage à montrer ici" in text(out["surf"]) and "Pas de plage à montrer ici" in text(out["plage"])


def test_a_slot_that_is_over_is_not_shown_and_a_chosen_hour_is_judged_by_its_own_hour() -> None:
    data = beach()
    chosen = (NOW // 3600) * 3600 + 13 * 3600  # the hour the runner selects: the next morning
    for activity in data["activities"]["activities"]:
        if activity["id"] in ("surf", "boat"):
            # The best slot of the day is over at the chosen hour, and the verdict of that hour is not the global one.
            activity["verdict"], activity["best_slot"] = "good", {"start_utc": chosen - 10 * 3600, "end_utc": chosen - 2 * 3600}
            hour = next(h for h in activity["hours"] if h["time_utc"] == chosen)
            hour["verdict"], hour["reason"], hour["daylight"] = "possible", "sea_height.moderate", True
    words = text(render(data)["lateWind"])
    surf = words.split("Surf")[-1].split("Kite")[0]
    boat = words.split("Bateau")[-1].split("Règles")[0]
    assert "Possible" in surf and "Bon au mieux" not in surf
    assert "Possible" in boat and "Bon au mieux" not in boat
    # The hour under way keeps its slot: with no chosen hour the slot still under way is read.
    data = beach()
    now = (NOW // 3600) * 3600
    surf_now = next(a for a in data["activities"]["activities"] if a["id"] == "surf")
    surf_now["verdict"], surf_now["best_slot"] = "good", {"start_utc": now - 3600, "end_utc": now + 3 * 3600}
    assert "Bon au mieux jusqu’à" in text(render(data)["wind"]).split("Surf")[-1].split("Kite")[0]
    surf_now["best_slot"] = {"start_utc": now - 5 * 3600, "end_utc": now - 3600}
    assert "Bon au mieux" not in text(render(data)["wind"]).split("Surf")[-1].split("Kite")[0]


def test_a_chosen_hour_that_an_activity_does_not_judge_has_no_verdict() -> None:
    # The hour chosen is past the hours the activities judge: no verdict for it, never the global one (which is for now).
    data = beach()
    chosen = (NOW // 3600) * 3600 + 13 * 3600
    for activity in data["activities"]["activities"]:
        if activity["id"] in ("surf", "boat"):
            activity["verdict"] = "good"
            activity["hours"] = [h for h in activity["hours"] if h["time_utc"] != chosen]
    words = text(render(data)["lateWind"])
    surf = words.split("Surf")[-1].split("Kite")[0]
    boat = words.split("Bateau")[-1].split("Règles")[0]
    assert "Pas de verdict" in surf and "Bon" not in surf
    assert "Pas de verdict" in boat and "Bon" not in boat


def test_the_long_words_of_the_sea_page_wrap_between_words_not_inside_them() -> None:
    # `overflow-wrap: anywhere` let a narrow card cut a word that fits on a line of its own ("Seconda|ry swell" at 300 px in
    # English); `break-word` breaks a word only when it is wider than its line.
    css = CARD_FILE.read_text(encoding="utf-8")
    for rule in (".sfj span{", ".bpr.free b,.bpr.free small{"):
        body = css[css.index(rule) :].split("}", 1)[0]
        assert "overflow-wrap:break-word" in body and "anywhere" not in body, rule
    # And the names of the swell are at least their longest word wide: the value beside them took its whole width first and left
    # "Secondary" 60 px at 300 px, where `break-word` cut it all the same. Seen in Chromium at 300 px (the fit check of the demo
    # does not measure the Sea page that narrow yet).
    assert ".bpr.free{grid-template-columns:minmax(min-content,1fr) auto}" in css


def test_the_hours_and_the_days_to_come_start_now_whatever_the_hour_chosen() -> None:
    """The frieze of the hours and the days of the Surf tab start now, as the Beach tab and the app: an hour of tomorrow chosen
    (13 hours on) or of the day after (60 hours on) picks the measures of the page, not where what comes starts. They started at
    the hour chosen, and the days left today out."""
    out = render(beach())

    def what_comes(page: str) -> str:
        """The frieze and the days, up to the note (which reads the tide of the hour chosen)."""
        start = page.index("Les prochaines heures")
        return page[start:page.index('<div class="note">', start)]

    now = what_comes(out["ride"])  # the Surf tab at the hour of now
    for chosen in ("lateSurf", "farSurf"):
        assert what_comes(out[chosen]) == now, chosen
    assert text(now).split("Jour par jour")[1].strip().startswith("Auj.")


def test_the_years_of_the_survey_are_the_api_s() -> None:
    """The years of the survey of the sea floor come from the API's `survey`, not from the words of the card (« 2020-2022 »);
    without them the words say a survey with no years."""
    data = beach()
    data["seabed"]["survey"] = "2023 (April-May 2023)"
    out = render(data)
    surf, plage = text(out["ride"]), text(out["plage"])
    assert "Fond Sable levé 2023" in surf and "Profils du fond levé 2023" in surf and "Levé de 2023 : le sable bouge." in surf
    assert "Le fond est celui d’un levé de 2023 : une barre" in surf
    assert "La plage en coupe levé 2023" in plage and "Le sable est celui du profil levé en 2023. La marée" in plage
    assert "2020-2022" not in surf + plage
    del data["seabed"]["survey"]
    out = render(data)
    surf, plage = text(out["ride"]), text(out["plage"])
    assert "Fond Sable levé du fond" in surf and "Le sable bouge depuis le levé." in surf and "Le fond est celui d’un levé : une barre" in surf
    assert "Le sable est celui du profil levé. La marée" in plage and "2020-2022" not in surf + plage
    assert "Survey of 2020-2022: the sand moves." in text(render(beach(), lang="en")["ride"])


def test_without_a_survey_the_note_says_nothing_of_one() -> None:
    """No survey of the floor for a beach: the note of the Surf tab spoke of « un levé de 2020-2022 » and of the breaking point,
    neither of which the page has."""
    surf = text(render(beach(seabed=None))["surf"])
    assert "levé" not in surf.split("Pas de levé du fond pour cette plage")[1] and "déferlement" not in surf.lower()
    assert "note est calculée" not in surf and "Shom" not in surf


def test_a_survey_without_what_vigie_works_out_says_nothing_of_a_bar() -> None:
    """« Barre de sable : non repérée » is what Vigie found in the profiles (`derived`); without it, it is not said."""
    data = beach()
    del data["seabed"]["derived"]
    surf = text(render(data)["surf"])
    assert "Barre de sable" not in surf and "Pente du haut de plage" not in surf and "Profondeur à 300 m" in surf
    data["seabed"]["derived"] = {"profiles_with_bar": 0, "bar_amplitude_m": None, "bar_crest_m": None}
    assert "Barre de sable non repérée" in text(render(data)["surf"])


def test_the_credit_of_the_survey_is_the_one_its_licence_asks() -> None:
    """« Shom - IGN, 2025 », the survey (Litto3D), the licence and « not for navigation », on both tabs that draw the floor; the
    integration keeps the licence and the flag for it."""
    credit = "Shom - IGN, 2025 (Litto3D, Licence Ouverte 2.0, pas pour la navigation) · relayées par Vigie"
    out = render(beach())
    assert credit in text(out["surf"]) and credit in text(out["plage"])
    assert "Shom - IGN, 2025 (Litto3D, Licence Ouverte 2.0, not for navigation)" in text(render(beach(), lang="en")["surf"])



def test_the_years_of_the_survey_are_whole_years_of_four_digits() -> None:
    """A year, or two joined by -, / or –, each a whole number of four digits; anything else is no year (the words then say a
    survey without one). « 20201 » read as 2020 and « 2020/2022 » as 2020 alone (the review of #419)."""
    surveys = ["2020-2022 (September-October 2020)", "2020/2022", "2020 – 2022", "2025", "2022-2022", "20201", "12345 m",
               "2020-20221", "Survey of 2020", "", None, 2025]
    script = "return i.surveys.map((s) => surveyYears({ survey: s }));"
    assert run(script, {"surveys": surveys}) == ["2020-2022", "2020-2022", "2020-2022", "2025", "2022", None, None, None, None,
                                                 None, None, None]


def test_with_a_floor_but_no_tide_the_note_says_nothing_of_the_breaking_point() -> None:
    """The floor surveyed but the tide unknown: no section and no breaking point drawn, and the note said « Le déferlement est une
    estimation » all the same. It keeps the survey."""
    data = beach()
    data["activities"]["tide"]["extremes"] = []
    for hour in data["outlook"]:
        hour["tide_m"] = None
    surf = text(render(data)["surf"])
    assert "Coupe du fond" not in surf and "déferl" not in surf.lower()
    assert "Le fond est celui d’un levé de 2020-2022 : une barre de sable bouge en quelques jours après une tempête." in surf


def test_the_survey_is_not_for_navigation_unless_the_api_says_otherwise() -> None:
    """The API sets `not_for_navigation` (true by default): an answer without the flag is still not for navigation; only a flag
    set to false leaves the words out."""
    data = beach()
    del data["seabed"]["not_for_navigation"]
    assert "(Litto3D, Licence Ouverte 2.0, pas pour la navigation)" in text(render(data)["surf"])
    data["seabed"]["not_for_navigation"] = False
    surf = text(render(data)["surf"])
    assert "Shom - IGN, 2025 (Litto3D, Licence Ouverte 2.0) · relayées par Vigie" in surf and "navigation" not in surf


def test_a_survey_with_no_floor_to_draw_is_not_credited() -> None:
    """A survey whose profiles have nothing to draw: the pages draw no floor, and credit no survey."""
    data = beach()
    data["seabed"]["profiles"] = [[None] * len(row) for row in data["seabed"]["profiles"]]
    out = render(data)
    assert "Pas de levé du fond pour cette plage" in text(out["surf"])
    assert "Shom" not in text(out["surf"]) and "Shom" not in text(out["plage"])


def chosen_past_the_detail(data: dict[str, Any]) -> dict[str, Any]:
    """The hour of the outlook 35 hours on: past the detail of the hour, which the integration keeps 27 hours."""
    chosen = (NOW // 3600) * 3600 + 35 * 3600
    assert all(hour["time_utc"] < chosen for hour in data["forecast"]["hours"])
    return next(hour for hour in data["outlook"] if hour["time_utc"] == chosen)


def test_past_the_detail_of_the_hour_the_surf_tab_reads_the_swell_and_the_wind_of_the_outlook() -> None:
    """An hour chosen past the detail of the hour reads the swell, the wind and the sea in the outlook of the same answer, as the
    Beach and Wind tabs do: on the third day the tab said "swell height unknown" with the swell in the outlook (2026-12-21)."""
    data = beach()
    row = chosen_past_the_detail(data)
    assert (row["swell_m"], row["swell_s"], row["swell_deg"], row["swell_kw_m"]) == (2.06, 10.7, 304, 22.3)
    assert (row["wind_kmh"], row["gust_kmh"], row["wind_rel"]) == (4.4, 10.4, "cross-shore")
    words = text(render(data)["midSurf"])
    assert "Houle 2,1 m · 11 s NO · 22 kW/m" in words and "Vent 4 km/h rafales 10 · le long de la côte" in words
    assert "Les vagues cassent à environ" in words and "Hauteur de la houle inconnue" not in words
    assert "Le déferlement est une estimation." in words


def test_with_no_height_of_the_sea_at_all_the_note_says_nothing_of_the_breaking_point() -> None:
    """Neither the detail nor the outlook gives a height of the sea at the hour chosen: the section says so, and the note no longer
    speaks of a breaking point it does not draw."""
    data = beach()
    row = chosen_past_the_detail(data)
    row["swell_m"] = row["waves_m"] = None
    words = text(render(data)["midSurf"])
    assert "La plage en coupe" in words and "Hauteur de la houle inconnue : pas de déferlement estimé." in words
    assert "déferlement est une estimation" not in words
    assert "Le fond est celui d’un levé de 2020-2022 : une barre de sable bouge en quelques jours après une tempête." in words


DEMO = json.loads((CARD_FILE.parents[3] / "tests_ha" / "fixtures" / "card-demo" / "biarritz.json").read_text(encoding="utf-8"))


def long(**kw: Any) -> dict[str, Any]:
    """The beach of the online demo of 2026-12-15, whose outlook has the 72 hours (the recording above has 48), at the minute it was recorded."""
    return render(DEMO["beaches"][0], now=DEMO["recorded_utc"] + 17, **kw)


RIBBON = "Marée, houle et vent · 72 h"


def ribbon(page: str) -> tuple[float, float, str]:
    """The width of the SVG of the ribbon, the right-most x its tide curve reaches, and its markup."""
    svg = re.search(r'<svg viewBox="0 0 ([\d.]+) [\d.]+"[^>]*aria-label="[^"]* · 72 h">(.*?)</svg>', page, re.S)
    assert svg, "no ribbon"
    curve = re.search(r'<path d="(M[^"]+)" fill="none" stroke="[^"]+" stroke-width="2.4"', svg.group(2))
    assert curve
    numbers = [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", curve.group(1))]
    return float(svg.group(1)), max(numbers[0::2]), svg.group(2)


def cursor_x(markup: str) -> float:
    line = re.search(r'<line x1="([\d.]+)" x2="[\d.]+" y1="0" y2="[\d.]+" stroke="[^"]+" stroke-width="2.2"', markup)
    assert line, "no cursor"
    return float(line.group(1))


def pressed_column(page: str) -> tuple[int, list[int]]:
    hours = [int(h) for h in re.findall(r'data-marine-hour="(\d+)" aria-pressed', page)]
    picked = int(re.search(r'data-marine-hour="(\d+)" aria-pressed="true"', page).group(1))
    return picked, hours


def test_the_ribbon_of_72_hours_is_the_whole_width_and_the_one_cursor_of_the_three_tabs() -> None:
    for width in (300, 480, 720, 1144):
        svg_w, reach, _ = ribbon(long(width=width)["main"])
        assert reach <= svg_w + 0.05, (width, svg_w, reach)
        # The card keeps 2 px and its margins (28 px at most): the ribbon is not a half column.
        assert svg_w >= width - 60, (width, svg_w)
    out = long()
    for mode in ("main", "wind", "ride"):
        page = out[mode]
        # One native range over the ribbon, an hour a step, 72 hours (the Sea page used 24): the same hour for the three tabs.
        assert page.count('class="mc-rin"') == 1 and 'max="71"' in page and 'max="23"' not in page, mode
        assert page.count('data-marine-step=') == 2
        assert 'data-marine-hour="0">Maintenant<' in page
    assert "Marée · 24 h" not in text(out["main"]) and 'class="mc-time"' in out["main"]


def test_the_ribbon_draws_the_tide_the_swell_by_the_note_and_the_wind_at_their_own_hours() -> None:
    _, _, svg = ribbon(long(width=720)["main"])
    words = text(svg)
    # The tide: high and low waters with their hour, the coefficients, the hours of the baïnes in orange.
    assert words.count("PM ") >= 3 and words.count("BM ") >= 3 and "c.58" in words.replace(" ", "")
    assert svg.count('fill-opacity=".28"') >= 3 and "baïnes en orange" in words
    # The nights are bands; the days are named; the swell is a bar an hour in the colour of the note; the wind has its gusts dashed.
    assert svg.count('fill-opacity=".13"') >= 2 and "Ven" in words
    bars = re.findall(r'<rect x="[\d.]+" y="[\d.]+" width="[\d.]+" height="[\d.]+" rx="1.5" fill="(#[0-9a-fA-F]+)"', svg)
    assert len(bars) >= 60 and len(set(bars)) >= 2
    assert 'stroke-dasharray="3 3"' in svg and "Vent et rafales" in words and "Houle (m)" in words


def test_the_cursor_goes_to_the_chosen_hour_over_the_72_hours_and_the_tide_follows_it() -> None:
    out = long()
    now_x, far_x, last_x = (cursor_x(ribbon(out[k])[2]) for k in ("main", "far", "last"))
    width = ribbon(out["main"])[0]
    assert now_x < width * 0.05 and abs(far_x - width * 50.5 / 72) < 1.5 and last_x > width * 0.98
    far = out["far"]
    assert 'value="50"' in far and 'value="71"' in out["last"]
    # The dot of the tide at the cursor moves with it, and the word of the pill is the day and the hour.
    dots = [float(re.search(r'<circle cx="([\d.]+)" cy="[\d.]+" r="5" fill', ribbon(out[k])[2]).group(1)) for k in ("main", "far")]
    assert dots[0] < dots[1] and abs(dots[1] - far_x) < 0.1
    assert re.search(r"<output>\w{3}\.? \d+&nbsp;h", far) and "Marée · 24 h" not in text(far)


def test_the_hourly_table_is_centred_on_the_chosen_hour_and_stops_at_the_ends_of_the_72_hours() -> None:
    out = long()
    picked, hours = pressed_column(out["far"])
    assert picked == 50 and len(hours) == 5 and hours.index(picked) == 2 and hours == list(range(48, 53))
    picked, hours = pressed_column(out["last"])
    assert picked == 71 and hours == list(range(67, 72))
    picked, hours = pressed_column(out["main"])
    assert picked == 0 and hours == list(range(0, 5))
    wide = long(width=720)
    assert len(pressed_column(wide["far"])[1]) == 9 and pressed_column(wide["far"])[1].index(50) == 4
    # The tide is a row of the table, as before; the scene is above the ribbon, the ribbon above the table.
    far = out["far"]
    assert "Marée" in text(far.split('class="mc-hours"')[1])
    assert far.index('class="mc-scene"') < far.index('class="mc-time"') < far.index('class="mc-hours"')


def test_beyond_what_the_api_serves_for_an_hour_the_pages_leave_it_empty() -> None:
    # 60 hours on is past the 49 hours of the air and the 28 of the detailed forecast: nothing is made up for it.
    out = long()
    for mode in ("far", "farWind", "farSurf"):
        assert "NaN" not in out[mode] and "undefined" not in out[mode], mode
    assert "Pas de verdict" in text(out["farWind"]).split("Surf")[-1].split("Kite")[0]
    plage_far = text(out["far"].split('class="mc-hours"')[1])
    hours = out["far"].split('class="mc-hours"')[1].split("Infos plage")[0]
    assert "<span></span>" in hours and "–" not in plage_far.split("Infos plage")[0]  # empty cells, no dash


def test_the_ribbon_has_the_high_and_low_waters_and_the_coefficients_the_api_serves_on_the_third_day() -> None:
    # The integration kept the high and low waters of a day and a half: Thursday had none, and the coefficients 47 and 48 had no high
    # water to stand by. The ribbon now has those the API serves (56 hours), as the sketch chosen by the owner.
    words = text(ribbon(long(width=720)["main"])[2]).replace("\xa0", " ")
    assert "PM 21 h 13" in words and "BM 3 h 22" in words and "PM 9 h 33" in words
    assert "c.47" in words.replace(" ", "") and "c.48" in words.replace(" ", "")


def test_on_a_phone_the_english_hours_of_the_tide_keep_their_minutes() -> None:
    # "LW 02:00" for a low water at 02:29: the hour was cut, and it is as long as "LW 02:29".
    page = long(lang="en", width=400)["main"]
    names = re.findall(r">((?:HW|LW) [^<]+)<", page)
    assert "LW 02:29" in names and "HW 21:13" in names and not [n for n in names if n.endswith(":00")], names


def test_the_words_of_the_tide_touch_neither_each_other_nor_the_key_of_the_baines() -> None:
    # Each word's box at 0.55 em a character (Roboto bold is about that; Chromium showed the same, 2026-12-19): "HW 07:55", set at
    # the left edge, touched "HW 20:22" at 340 and 400 px, and the third day's "HW 09:33" fell under "rip currents in orange".
    def boxes(svg: str) -> list[tuple[str, float, float, float, float]]:
        out = []
        for x, y, anchor, size, words in re.findall(r'<text x="([\d.]+)" y="([\d.]+)" text-anchor="(\w+)" font-size="([\d.]+)"[^>]*>([^<]+)</text>', svg):
            if not re.match(r"(PM|BM|HW|LW) |baïnes|rip currents", words):
                continue
            wide = len(words.replace("&nbsp;", " ")) * float(size) * 0.55
            left = float(x) - (0 if anchor == "start" else wide if anchor == "end" else wide / 2)
            out.append((words, left, left + wide, float(y) - float(size), float(y)))
        return out

    for lang, width in (("en", 300), ("en", 340), ("en", 400), ("fr", 300), ("fr", 340), ("fr", 400)):
        for mode in ("main", "last"):
            found = boxes(ribbon(long(lang=lang, width=width)[mode])[2])
            assert any("orange" in b[0] for b in found), (lang, width)
            for i, a in enumerate(found):
                for b in found[i + 1 :]:
                    assert not (a[2] > b[1] and a[1] < b[2] and a[4] > b[3] and a[3] < b[4]), (lang, width, mode, a[0], b[0])


def test_the_first_words_of_the_ribbon_stand_past_the_cursor_at_the_first_hour() -> None:
    # The line of the cursor, at the first hour when the page opens, went over the first letter of "BM 14 h" and of the day.
    for lang, width in (("fr", 300), ("fr", 412), ("en", 340), ("fr", 720)):
        _, _, svg = ribbon(long(lang=lang, width=width)["main"])
        lefts = []
        for x, rest, words in re.findall(r'<text x="([\d.]+)"([^>]*)>([^<]+)</text>', svg):
            if 'text-anchor="middle"' in rest or 'text-anchor="end"' in rest:
                size = float(re.search(r'font-size="([\d.]+)"', rest).group(1))
                wide = len(words.replace("&nbsp;", " ")) * size * 0.55
                lefts.append((float(x) - (wide if "end" in rest else wide / 2), words))
            else:
                lefts.append((float(x), words))
        # The hours of the axis stand under the line.
        names = [(left, words) for left, words in lefts if not re.fullmatch(r"\d+(?:&nbsp;h|:00| h)?", words)]
        assert names and min(names)[0] >= cursor_x(svg) + 1.1, (lang, width, min(names))


def test_in_the_evening_the_name_of_the_day_gives_way_to_that_of_the_next_one() -> None:
    # At 22:27 the two names were written one over the other ("SaDim"); in the morning both have their place.
    def days(page: str) -> list[float]:
        return [float(x) for x in re.findall(r'<text x="([\d.]+)" y="11"', ribbon(page)[2])]

    for width in (300, 412, 720):
        morning = days(long(width=width)["main"])
        evening = days(render(DEMO["beaches"][0], now=DEMO["recorded_utc"] + 14 * 3600, width=width)["main"])
        assert morning[0] < 10 and len(morning) >= 3, (width, morning)
        assert evening[0] > 10 and evening[1] - evening[0] > 60, (width, evening)


def test_a_word_of_the_tide_set_past_the_cursor_does_not_take_the_place_of_the_next_one() -> None:
    # Its box was counted with the margin it no longer has: the low water after it was left out ("BM 23 h").
    beach = json.loads(json.dumps(DEMO["beaches"][0]))
    start = DEMO["recorded_utc"] // 3600 * 3600
    for lang, width, first_low, written in (("fr", 412, 1.5, 6), ("fr", 412, 3, 6), ("en", 400, 5.5, 5)):
        beach["activities"]["tide"]["extremes"] = [
            {"time_utc": start + int((first_low + k * 6.21) * 3600), "kind": "high" if k % 2 else "low", "height_m": 1.6 if k % 2 else -1.4}
            for k in range(11)
        ]
        words = text(ribbon(render(beach, now=DEMO["recorded_utc"] + 17, lang=lang, width=width)["main"])[2])
        assert words.count("BM " if lang == "fr" else "LW ") == written, (lang, width, first_low)


def test_the_hourly_table_has_an_odd_number_of_columns_at_every_width() -> None:
    # Centred on the chosen hour: 4 columns (from 340 to 380 px) put it off the middle.
    for width in (300, 360, 380, 400, 560, 640, 720):
        picked, hours = pressed_column(long(width=width)["far"])
        assert len(hours) % 2 == 1 and hours.index(picked) == len(hours) // 2, (width, hours)


def test_the_wind_chart_has_the_24_hours_around_the_chosen_hour() -> None:
    # The ribbon has the 72 hours; the chart under the rose keeps 24, the chosen hour among them (its dot is the big one).
    out = long()
    for mode in ("wind", "farWind"):
        chart = re.search(r'<svg role="img" aria-label="Vent / rafales[^"]*"[^>]*>(.*?)</svg>', out[mode], re.S)
        assert chart, mode
        dots = chart.group(1).count("<circle")
        assert 24 <= dots <= 48 and chart.group(1).count('r="5"') == 2, (mode, dots)


EDITOR = r"""
const fs = require('fs'), vm = require('vm');
const context = { console, HTMLElement: class {}, customElements: { get: () => undefined, define: () => {} },
  CustomEvent: class { constructor(type, init) { this.type = type; this.detail = init.detail; } } };
context.window = context;
vm.createContext(context);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), context, { filename: 'vigie-card.js' });
process.stdout.write(vm.runInContext(`(() => {
  const emitted = [];
  const editor = new VigieCardEditor();
  editor.dispatchEvent = (e) => emitted.push(e.detail.config);
  const shown = [];
  for (const start of ['surf', 'plage', 'sea', 'home']) {
    editor.setConfig({ name: 'Old', start_page: start, pages: ['home', 'sea', 'map'] });
    shown.push(editor._config.start_page);
    editor._fromForm({ name: 'New' });
  }
  editor.setConfig({ name: 'Old', start_page: 'surf' });
  editor._fromForm({ start_page: 'home' });
  const changed = emitted[emitted.length - 1].start_page;
  editor._fromForm({ name: 'Again' });
  return JSON.stringify({ starts: emitted.slice(0, 4).map((c) => c.start_page), shown, changed, after: emitted[emitted.length - 1].start_page });
})()`, context));
"""


def test_renaming_the_card_in_the_editor_keeps_the_opening_tab_it_was_saved_with() -> None:
    result = subprocess.run(["node", "-e", EDITOR, str(CARD_FILE)], capture_output=True, text=True, encoding="utf-8", check=False)
    assert result.returncode == 0, result.stderr
    out = json.loads(result.stdout)
    assert out["starts"] == ["surf", "plage", "sea", "home"]
    assert out["shown"] == ["sea", "sea", "sea", "home"]  # the form still offers the grouped page
    assert out["changed"] == "home" and out["after"] == "home"  # a page chosen in the form is not undone


# The text of the scene of the beach is white on its navy veil (`.mc-scene:before`: #06203b at 95 % at the left edge, 60 % at the
# middle) in both themes; its grounds here: the veil at 70 % (a third of the way across, where the air's temperature is on a
# phone's card) over the light end of each of its skies and over the sea.
SCENE_GROUNDS = [over(sky, "#06203b", 0.7) for sky in ("#ffdda3", "#bed3d9", "#90769a", "#40b7b2")]


def scene_temperatures(page: str) -> list[tuple[str, str]]:
    """The temperatures written in the scene of the beach: (their colour, their text)."""
    start = page.index('class="mc-scene"')
    scene = page[start : page.index("</div></div>", start)]
    return re.findall(r'<span style="color:(#[0-9a-fA-F]{6})">([^<]*)°</span>', scene)


def test_the_scene_of_the_beach_writes_its_temperatures_to_read_on_its_veil_in_both_themes() -> None:
    """The scene is dark in both themes. Its air and its feels-like took the colours of the card's theme: in the light one, made for
    a white card, they read at 1.7:1 on the veil (the review of 2026-12-20). They take the dark theme's, made to read on the veil."""
    dark, light = scene_temperatures(render(beach())["plage"]), scene_temperatures(render(beach(), dark=False)["plage"])
    assert len(dark) == 2 and light == dark
    for colour, _ in light:
        assert min(contrast(rgb(colour), g) for g in SCENE_GROUNDS) >= 4.5, colour


def test_a_temperature_is_frost_as_it_is_written() -> None:
    """No temperature has a decimal since 2026-12-22 (the owner's rules of writing): 0.4 °C is written "0°", frost, for the air as for
    its feels-like; 0.6 °C is written "1°" and is not."""
    for air, feels, frosty in ((0.4, 0.4, (True, True)), (-0.4, 0.6, (True, False)), (1.2, -0.6, (False, True))):
        answer = beach()
        answer["weather"]["current"].update(temp_c=air, feels_like_c=feels)
        found = scene_temperatures(render(answer, dark=False)["plage"])
        assert len(found) == 2 and found[0][1].endswith(str(round(abs(air))))
        assert tuple(frost(x[0]) for x in found) == frosty, (air, feels, found)


def test_a_high_water_has_the_coefficient_of_the_high_water_of_brest_it_comes_from() -> None:
    """Dunkerque is eight hours after Brest: nearer the next high water of Brest, but the wave is that of the one before (73 and 78 as
    served on 22 December 2026; the case of `TidePortsTest` in the app). Biarritz is twenty minutes before."""
    data, now = copy.deepcopy(DEMO["beaches"][0]), DEMO["recorded_utc"] + 17
    tide = data["activities"]["tide"]
    tide["extremes"] = [next(e for e in tide["extremes"] if e["kind"] == "high" and e["time_utc"] > now + 6 * 3600)]
    high = tide["extremes"][0]["time_utc"]

    def said(*coefficients: tuple[float, int]) -> list[str]:
        """The coefficients written on the ribbon, for high waters of Brest these hours from that of the beach."""
        tide["coefficients_estimated"] = [
            {"brest_high_water_utc": high + round(h * 3600), "value": value} for h, value in coefficients]
        return re.findall(r">c\.\s*(\d+)<", ribbon(render(data, now=now, width=720)["main"])[2])

    assert said((-8.1, 73), (4.38, 78)) == ["73"]  # Dunkerque
    assert said((-12.15, 73), (1 / 3, 78)) == ["78"]  # Biarritz
    assert said((-13, 73), (2, 78)) == []  # the one it comes from is not in the list
