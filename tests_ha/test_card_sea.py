"""The Sea page of the card (sketch "Mer · sous-menu des plages" of 2026-11-27, without the flag of the beach, which no open source
gives): the beaches of its configuration as chips, the name, the tide and the water, six tiles, the verdicts of the activities
hour by hour, the tide of 24 hours and the next hours by 3 hours. Without a beach answer (the online demo, or while the spot of
``spot`` is asked), the page of before.

The beach is what ``vigie/card/beach`` answers for the Plage des Corsaires, made by the integration's own trimming from the real
answers recorded on 2026-11-27 at 17:11 UTC; the clock of the page is frozen just after. The page is drawn by Node outside a
browser, like the other pages.
"""

from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.api import TIDES_BACK
from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.weather_data import bathing_site, beach_activities, beach_forecast, beach_water

from .conftest import SPOT, recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

READ_UTC = 1_795_799_503  # 2026-11-27 17:11:43 UTC
NOW = READ_UTC + 17  # 18:12 in Biarritz
FORECAST = recorded(f"surfspot_{SPOT}_2026-11-27.json")
ACTIVITIES = recorded(f"activities_{SPOT}_2026-11-27.json")
BATHING = recorded(f"seaplaces_{SPOT}_2026-11-27.json")
POINT = recorded("point_biarritz_2026-11-22.json")
NEAR = {"id": SPOT, "name": "Plage des Corsaires", "place": "Biarritz", "distance_km": 1.2}
OTHER = "anglet-plage-des-cavaliers"
SPOTS = [NEAR, {"id": OTHER, "name": "Plage des Cavaliers", "place": "Anglet", "distance_km": 4.1}]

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
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, _beach: i.index || 0, ...(i.config || {}) };
  const data = { point: i.home, warnings: null, tides: i.tides || null, normals: null, spot: i.spot || null, activities: null };
  const c = makeContext(i.lang, true, i.width, data, config);
  c.beach = i.beach;
  c.beachError = i.error || null;
  c.spots = i.spots || null;
  c.squeeze = i.squeeze || 0;
  c.keptReady = !!i.keptReady;
  c.seaParts = !!i.seaParts;
  const page = pageSea(c);
  return JSON.stringify({ page, home: pageSeaHome(c), pages: availablePages(c, PAGE_IDS), beaches: beachesOf(config),
    levels: c.beachTilesAt ? [1, 2].map((level) => c.beachTilesAt(level)) : null,
    short: ['Plage des Corsaires', 'Plage de la Côte des Basques', 'Grande Plage', 'Plage Miramar', 'Plage d’Erretegia', 'Fistral Beach', 'Plage'].map(shortBeach),
    windows: i.lows ? i.lows.map((now) => baineWindow(i.extremes, now)) : null });
})()`, context));
"""


def beach(**spot: Any) -> dict[str, Any]:
    """What ``vigie/card/beach`` answers for the Plage des Corsaires (``spot``: fields of the spot changed)."""
    forecast = beach_forecast(copy.deepcopy(FORECAST), READ_UTC)
    assert forecast is not None
    forecast["spot"].update(spot)
    return {
        "language": "fr",
        "spot": {**NEAR, **forecast["spot"]},
        "forecast": forecast,
        "activities": beach_activities(copy.deepcopy(ACTIVITIES), READ_UTC),
        "water": beach_water(POINT),
        "bathing": bathing_site(BATHING, FORECAST["spot"]),
    }


def render(answer: Any, *, lang: str = "fr", width: int = 480, beaches: Any = (SPOT, OTHER), index: int = 0, error: str | None = None,
           spot: Any = None, squeeze: int = 0, now: int = NOW, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    config: dict[str, Any] = {"beaches": list(beaches)} if beaches is not None else {}
    result = subprocess.run(
        ["node", "-e", RUNNER, str(CARD_FILE)],
        input=json.dumps({"lang": lang, "width": width, "now_ms": now * 1000, "home": POINT, "beach": answer, "config": config,
                          "index": index, "error": error, "spot": spot, "spots": SPOTS, "squeeze": squeeze, **(extra or {})}),
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def test_the_page_of_a_beach_as_the_sketch_draws_it() -> None:
    out = render(beach())
    page, words = out["page"], text(out["page"])
    # The beaches as chips (their short names), the one shown first; its name, the tide, the coefficient and the water.
    assert page.count('data-beach="') == 2 and 'class="sch on" data-beach="0">Corsaires<' in page and ">Cavaliers<" in page
    assert "Plage des Corsaires La mer monte · pleine mer 18 h 25 · coef. 85 (estimé) eau 16°" in words
    # The six tiles: the sea, the swell and the wind of the hour; the baïnes (Biarritz faces the open Atlantic, on sand) from
    # three hours before the low water of 0 h 27; the class of the bathing site; the lifeguards of the GIP Littoral.
    assert "Vagues · peu agitée 1,2 m 12 s · du nord-ouest" in words
    assert "Houle › 1,1 m 9 s · du nord-ouest" in words  # the swell opens what the sea is made of
    assert "Vent de terre 3 km/h rafales 6 · du sud-est" in words
    assert "Baïnes dès 21 h 27 jusqu’à 3 h 27" in words and 'title="Courant des baïnes le plus fort de 21&nbsp;h&nbsp;27 à 3&nbsp;h&nbsp;27' in page
    assert "Qualité de l’eau Excellente classe sur 4 ans" in words and 'title="Les Corsaires, Anglet"' in page
    assert "Plage surveillée En saison pas tous les jours" in words
    assert len(re.findall(r'class="bt[ "]', page)) == 6 and "Coucher du soleil" not in words
    # The verdicts: the best slot of the good one, why the others are not, 24 hours each (the night dark), then the rules.
    assert "Activités dans les 24 h 18 h 0 h 6 h 12 h" in words
    assert "Surf Bon au mieux 9 h–18 h" in words and "Kite / wing Déconseillé Vent : trop faible" in words
    assert "Bateau Possible Vagues : modérées" in words and "Pêche à pied" not in words
    assert page.count("<i style=\"background:") == 3 * 24
    assert "Règles de Vigie" in words and "pas pour la" not in words
    # The tide of 24 hours with its high and low waters, the next hours by 3 hours, the credits.
    assert "Marée · 24 h" in words and "PM 18 h 25" in words and "BM 0 h 27" in words
    assert "Les prochaines heures toutes les 3 h" in words and "Vagues m" in words and "Période s" in words and "Vent km/h" in words
    for name in ("Open-Meteo", "Copernicus", "EOT20", "OpenStreetMap", "GIP Littoral", "Shom", "ministère de la Santé (data.gouv.fr)"):
        assert name in words.split("Données :")[1]


def coefficients_said(at: int, turns: list[dict[str, Any]], coefs: list[tuple[int, int]] | None) -> tuple[str | None, str | None]:
    """The coefficients in the head of the beach and in the tide of the place (the page of before) at ``at``, each from what its own
    answer keeps: six hours back in ``/v1/activities`` (the beach), the window the integration asks in ``/v1/tides`` (the place)."""

    def kept(back_h: int) -> list[dict[str, int]] | None:
        return None if coefs is None else [{"brest_high_water_utc": t, "value": value} for t, value in coefs if t >= at // 3600 * 3600 - back_h * 3600]

    answer = beach()
    answer["activities"]["tide"].update({"extremes": turns, "coefficients_estimated": kept(6)})
    back = int(TIDES_BACK.total_seconds() // 3600)
    out = render(answer, now=at, extra={"tides": {"extremes": turns, "coefficients_estimated": kept(back), "now": {"trend": "rising"}}})
    head = re.search(r'<div class="bh">(.*?)</span>', out["page"])
    assert head and "La mer monte" in text(out["home"])
    found = [re.search(r"coef\. (\d+) \(estimé\)", text(part)) for part in (head.group(1), out["home"])]
    return found[0] and found[0].group(1), found[1] and found[1].group(1)


def water(kind: str, at: int) -> dict[str, Any]:
    return {"kind": kind, "time_utc": at, "height_m": 0.0}


def test_the_coefficient_is_that_of_the_water_said_not_of_the_nearest_one() -> None:
    """At Hossegor on 2026-12-28 at 13:55, the high water of 8:00 (94) was nearer than that of 20:00 (84), which was the one said:
    « pleine mer 20 h · coef. 94 » in the app, whose rule and cases these are (vigie-web `SeaBoardTest`)."""
    turns = [water("high", NOW - 21_300), water("low", NOW - 1_200), water("high", NOW + 21_900), water("low", NOW + 42_960)]
    coefs = [(NOW - 19_900, 94), (NOW + 23_280, 84), (NOW + 67_680, 73)]
    assert coefficients_said(NOW, turns, coefs) == ("84", "84")
    # Before the low water: the tide that falls, from the high water of 8:00.
    assert coefficients_said(NOW - 3_600, turns, coefs) == ("94", "94")
    # The low water of the night falls from the high water of 20:00.
    assert coefficients_said(NOW + 42_000, turns, coefs) == ("84", "84")
    # Nothing without a coefficient, nor without a water said.
    assert coefficients_said(NOW, turns, []) == coefficients_said(NOW, turns, None) == coefficients_said(NOW, [], coefs) == (None, None)


def test_the_coefficient_of_a_low_water_long_after_the_high_water_of_brest() -> None:
    """Six and a half hours after its high water at Brest (Saint-Malo), a coefficient is gone from the answer of an older instance
    for the beach: none is said, never the next tide's (it was, up to 2026-12-29). That of the place has it, up to Dunkerque, whose low water comes after the next high water of Brest."""
    saint_malo = [water("high", NOW - 16_200), water("low", NOW + 9_000)]
    assert coefficients_said(NOW, saint_malo, [(NOW - 23_400, 94), (NOW + 21_300, 84)]) == (None, "94")
    dunkerque = [water("high", NOW - 21_600), water("low", NOW + 1_800)]
    assert coefficients_said(NOW, dunkerque, [(NOW - 50_400, 94), (NOW - 5_700, 84), (NOW + 39_000, 73)])[1] == "94"


def test_the_state_of_the_sea_is_the_scale_of_the_wmo_a_bound_taking_the_lower_state() -> None:
    """Code table 3700; the French names are those of Météo-France's marine guide (October 2022, page 33)."""
    scale = [(0.1, "calme", "calm"), (0.5, "belle", "smooth"), (1.25, "peu agitée", "slight"), (2.5, "agitée", "moderate"),
             (4.0, "forte", "rough"), (6.0, "très forte", "very rough"), (9.0, "grosse", "high"), (14.0, "très grosse", "very high"),
             (14.1, "énorme", "phenomenal")]
    runner = RUNNER.split("process.stdout.write")[0] + r"""
process.stdout.write(vm.runInContext(`JSON.stringify(__input.heights.map((m) => ['fr', 'en'].map((l) => TEXT[l]['sea_' + seaState(m)])))`, context));
"""

    def names(heights: list[float]) -> list[list[str]]:
        result = subprocess.run(["node", "-e", runner, str(CARD_FILE)], input=json.dumps({"now_ms": NOW * 1000, "heights": heights}),
                                capture_output=True, text=True, encoding="utf-8", check=False)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    words = [[fr, en] for _, fr, en in scale]
    assert names([height for height, _, _ in scale]) == words
    assert names([height + 0.01 for height, _, _ in scale[:-1]]) == words[1:]


def test_in_english_and_wide() -> None:
    out = render(beach(), lang="en", width=1144)
    page, words = out["page"], text(out["page"])
    assert 'class="duo"' in page and "Plage des Corsaires The tide is rising · high water 18:25 · coef. 85 (estimated) water 16°" in words
    assert "Waves · slight 1.2 m" in words and "Wind offshore 3 km/h gusts 6" in words and "Rip currents from 21:27 until 03:27" in words
    assert "Water quality Excellent class over 4 years" in words and "Lifeguarded beach In season not every day" in words
    assert "Surf Good best 09:00–18:00" in words and "Kite / wing Not advised Wind: too light" in words
    assert "Tide · 24 h" in words and "The next hours every 3 h" in words and "French Ministry of Health" in words


def ticks(page: str) -> list[str]:
    """The hours above the strips of the activities."""
    found = re.search(r'<span class="bticks">((?:<span[^>]*>[^<]*</span>)*)</span>', page)
    assert found, "no hours above the activities"
    return re.findall(r">([^<]*)</span>", found.group(1))


def test_the_hours_above_the_activities_fit_a_phone_in_english() -> None:
    # A quarter of the strip under 30 px has the hour alone: "13:00" went past the edge of a 340 px card on Linux (2026-11-27).
    assert ticks(render(beach(), lang="en", width=340)["page"]) == ["18", "00", "06", "12"]
    assert ticks(render(beach(), lang="en", width=360)["page"]) == ["18:00", "00:00", "06:00", "12:00"]
    assert ticks(render(beach(), lang="en", width=1144)["page"]) == ["18:00", "00:00", "06:00", "12:00"]
    assert ticks(render(beach(), lang="fr", width=340)["page"]) == ["18 h", "0 h", "6 h", "12 h"]


def test_the_second_beach_the_waiting_and_the_errors() -> None:
    assert 'class="sch on" data-beach="1"' in render(beach(), index=1)["page"]
    waiting = render(None, index=1)
    assert "Chargement…" in text(waiting["page"]) and ">Cavaliers<" in waiting["page"] and "Plage des Cavaliers" in text(waiting["page"])
    assert "Les données de Vigie ne répondent pas" in text(render(None, error="not_found")["page"])
    # An integration that does not answer `vigie/card/beach` (the online demo): the page of before.
    out = render(None, error="unknown_command")
    assert out["page"] == out["home"]


def test_without_beaches_the_spot_of_the_data_and_the_page_of_before_while_it_is_asked() -> None:
    out = render(beach(), beaches=None, spot={"id": SPOT, "name": "Plage des Corsaires", "distance_km": 1.2})
    assert "data-beach" not in out["page"] and 'class="bts"' in out["page"]
    out = render(None, beaches=None, spot={"id": SPOT, "name": "Plage des Corsaires", "distance_km": 1.2})
    assert out["page"] == out["home"]
    assert "sea" not in render(None, beaches=None)["pages"]  # no tide, no spot, no beach: no page
    assert "sea" in render(None)["pages"] and render(None, beaches=[SPOT] * 3 + [f"s{i}" for i in range(9)])["beaches"] == [SPOT] + [f"s{i}" for i in range(5)]


def test_what_is_not_given_is_not_drawn_and_the_sun_takes_the_tile_left() -> None:
    """Away from the coast of the baïnes, without a bathing site nor the water: no tile and no "eau" for them; the sun on the
    tile left (at 18:12, after sunset: the sunrise of tomorrow)."""
    answer = beach(lat=48.6, lifeguarded=None)
    answer["bathing"] = None
    answer["water"] = None
    words = text(render(answer)["page"])
    assert "Baïnes" not in words and "Qualité" not in words and "Surveillée" not in words and "eau 16°" not in words
    assert "Lever du soleil 8 h 15 coucher 17 h 32" in words
    assert "ministère de la Santé" not in words


def test_the_baines_window() -> None:
    """From three hours before to three hours after the next low water still to come, within 24 hours."""
    lows = [{"time_utc": 300_000, "kind": "low"}, {"time_utc": 100_000, "kind": "low"}, {"time_utc": 200_000, "kind": "high"}]
    out = render(beach(), extra={"extremes": lows, "lows": [0, 10_000, 95_000, 111_000, 250_000]})
    assert [(w or {}).get("from") for w in out["windows"]] == [None, 89_200, 89_200, None, 289_200]
    assert [(w or {}).get("now") for w in out["windows"]] == [None, False, True, None, False]


def test_the_short_names_of_the_chips() -> None:
    assert render(beach())["short"] == ["Corsaires", "Côte des Basques", "Grande Plage", "Miramar", "Erretegia", "Fistral Beach", "Plage"]


def test_a_phone_gives_back_what_the_page_is_over() -> None:
    """The card measures the page once drawn: 20 px over, the tide gives them back; 60 px over, the tide 24 px, the three rows of
    the activities 4 px each (two lines need 30 px), the cells of the table 4 px each and the gaps between the blocks the rest."""
    page = render(beach())["page"]
    assert ';height:34px"' in page and 'height="84"' in page and "height:20px;" in page and 'class="pile" style="gap:8px"' in page
    page = render(beach(), squeeze=20)["page"]
    assert ';height:34px"' in page and 'height="64"' in page and 'class="pile" style="gap:8px"' in page
    page = render(beach(), squeeze=60)["page"]
    assert ';height:30px"' in page and 'height="60"' in page and "height:16px;" in page and 'class="pile" style="gap:6px"' in page
    assert ';height:44px"' in render(beach(), width=1144, squeeze=60)["page"]  # a wide card does not need it
    assert page.count('style="padding-block:4px"') == 2  # the two tabs give back the last two pixels


def test_with_two_beaches_their_tabs_and_the_tiles_give_back_the_rest() -> None:
    """The row of the tabs of two beaches left a phone's card 10 px over once the tide, the rows, the cells and the gaps had
    given back all they can (2026-11-27): the tabs then give 2 px for each px of their padding (3 at most), and the two rows of
    tiles 4 px for each (2 at most)."""
    page = render(beach(), squeeze=80)["page"]
    assert 'class="pile" style="gap:6px"' in page and 'height="60"' in page
    assert page.count('style="padding-block:2px"') == 2 and page.count('style="padding-block:4px"') == 6
    alone = render(beach(), beaches=(SPOT,), squeeze=80)["page"]  # one beach: no tabs, the tiles give the rest
    assert 'class="schs"' not in alone and alone.count('style="padding-block:4px"') == 6


def test_the_star_of_the_beach_shown_is_in_its_tab() -> None:
    """The star that keeps a beach sits in the tab of the beach shown (sketch B, chosen on 2026-11-28), not in its head: beside
    the water it cut "Plage de la Côte des Basques" on a phone and on a wide card (the job "fit" of the online demo). With the
    star, a beach alone has its tab, which gives back its padding on a phone like the tabs of two beaches."""
    kept = render(beach(), extra={"keptReady": True})["page"]
    assert "data-keep" not in kept.split('<div class="bh">')[1]
    assert (f'<span class="schx"><button role="tab" aria-selected="true" class="sch on" data-beach="0">Corsaires</button>'
            f'<button class="bstar on" data-keep="{SPOT}" aria-pressed="true"') in kept
    assert kept.count('class="schx"') == 1 and kept.count("data-keep") == 1
    # the beach a sheet of the Map page opened without keeping it: an empty star in its tab
    temp = render(beach(), index=1, extra={"keptReady": True, "config": {"beaches": [SPOT], "_temp": OTHER}})["page"]
    assert re.search(rf'data-beach="1">[^<]+</button><button class="bstar" data-keep="{OTHER}" aria-pressed="false"', temp)
    alone = render(beach(), beaches=(SPOT,), squeeze=80, extra={"keptReady": True})["page"]
    assert alone.count('data-beach="') == 1 and alone.count("data-keep") == 1
    assert alone.count('style="padding-block:2px"') == 1 and alone.count('style="padding-block:4px"') == 6
    # an integration without the kept beaches: no star, and a beach alone without its tab, as before
    assert "data-keep" not in render(beach(), extra={"keptReady": False})["page"]


def test_the_shorter_words_of_the_tiles() -> None:
    """Drawn again when the card measures a word cut: first without the directions in words (the arrows keep them), then
    without the state of the sea either, and with the shorter names."""
    out = render(beach(), lang="en")
    first, second = out["levels"]
    assert 'data-level="0"' in out["page"] and "Waves · slight" in out["page"] and "from the north-west" in out["page"]
    assert 'data-level="1"' in first and "Waves · slight" in first and "from the north-west" not in first and "Water quality" in first
    assert 'data-level="2"' in second and "Waves · " not in second and ">Quality<" in second
    # The lifeguards and the class of the water, cut on a phone's card in English and at 720 px in French (2026-11-27).
    assert ">Lifeguarded beach<" in out["page"] and ">class over 4 years<" in out["page"] and ">not every day<" in out["page"]
    assert ">Lifeguards<" in second and ">over 4 years<" in second and ">some days<" in second
    assert ">Surveillance<" in render(beach())["levels"][1] and ">selon les jours<" in render(beach())["levels"][1]


def moved(value: Any, seconds: int) -> Any:
    """``value`` with every epoch (a key ending in ``_utc``) moved by ``seconds``, as the fake instance of the workflow replays it."""
    if isinstance(value, dict):
        return {k: v + seconds if k.endswith("_utc") and isinstance(v, int) else moved(v, seconds) for k, v in value.items()}
    if isinstance(value, list):
        return [moved(v, seconds) for v in value]
    return value


@pytest.mark.parametrize("seconds", [1380, -600])
def test_hours_off_the_hour_find_their_slot(seconds: int) -> None:
    """A replay moves the hours by the seconds the clock moved since the read: each is the slot of its nearest whole hour, so
    the 24 hours of the activities and the table of the next hours are drawn as with the hours of the API (2026-11-27 in CI:
    no table and grey hours)."""
    strips = lambda page: re.findall(r'<i style="background:([^"]+)"', page)  # noqa: E731
    cells = lambda page: text(page).split("Les prochaines heures")[1]  # noqa: E731
    page, shifted = render(beach())["page"], render(moved(beach(), seconds))["page"]
    assert strips(shifted) == strips(page) and len(set(strips(page))) > 1
    assert cells(shifted).split("Données")[0] == cells(page).split("Données")[0]


def test_what_the_sea_is_made_of_stands_in_for_the_activities_on_a_phone() -> None:
    """Sketch B "La mer décomposée" (2026-11-29), at the height of the activities so that the page does not scroll (owner's choice of
    the same day): the waves and the swell tiles open it, its head goes back. The primary and secondary swell and the wind sea of the
    hour, a round where each is an arrow from where it comes, as thick as it is high, and the likely highest wave (1.86 times the waves)."""
    page = render(beach())["page"]
    assert page.count("data-sea-parts") == 2 and "D’où viennent" not in text(page) and "Activités dans les 24 h" in text(page)
    out = render(beach(), extra={"seaParts": True})
    page, words = out["page"], text(out["page"])
    assert "Activités dans les 24 h" not in words and "D’où viennent les vagues Activités ›" in words
    assert "Houle 1,1 m de NO, toutes les 9 s" in words and "Houle longue 0,5 m de NO, toutes les 17 s" in words
    assert "Vagues du vent presque rien Trait blanc :" in words and "–" not in words  # its words say it, no dash
    assert "Trait blanc : la plage · une vague peut atteindre 2,3 m" in words
    # The two swells, each turned to where it comes from as in the round of the Surf tab; the wind sea is next to nothing.
    hour = next(h for h in beach()["forecast"]["hours"] if h["time_utc"] >= NOW - NOW % 3600)
    arrows = re.findall(r'<g class="onde" transform="rotate\(([\d.]+) 60 60\)"', page)
    assert [float(a) for a in arrows] == [hour["swell"]["from_deg"], hour["secondary_swell"]["from_deg"]]
    # The rows of the three activities (34 px each) are the height it fills; squeezed, it follows them.
    assert 'class="bparts" style="height:102px"' in page
    assert 'class="bparts" style="height:90px"' in render(beach(), squeeze=60, extra={"seaParts": True})["page"]


def test_what_the_sea_is_made_of_on_a_wide_card() -> None:
    wide = text(render(beach(), lang="en", width=1144)["page"])
    assert "Where the waves come from at 18:00" in wide and "Swell 1.1 m from the north-west, a wave every 9 s" in wide
    assert "Long swell 0.5 m from the north-west, every 17 s, from far away" in wide
    assert "White line: the beach. Thick arrow: high waves. A single wave can reach 2.3 m." in wide
    assert wide.index("Activities") < wide.index("Where the waves") < wide.index("Tide · 24 h") < wide.index("The next hours")
    assert "data-sea-parts" not in render(beach(), width=1144)["page"]


def test_the_parts_of_the_sea_with_a_wind_sea_and_without_the_secondary_swell() -> None:
    answer = beach()
    hour = next(h for h in answer["forecast"]["hours"] if h["time_utc"] >= NOW - NOW % 3600)
    hour["wind_wave_height_m"], hour["wind"]["from_deg"] = 0.6, 315
    page = render(answer, extra={"seaParts": True})["page"]
    assert "Vagues du vent 0,6 m de NO, vent d’ici" in text(page)
    # Side by side, and as thick as they are high.
    drawn = re.findall(r'class="onde".*?stroke-width="([\d.]+)".*?<path d="M(\d+) ', page)
    assert [x for _, x in drawn] == ["60", "45", "75"]
    assert float(drawn[0][0]) > float(drawn[2][0]) > float(drawn[1][0])  # 1.1 m, 0.6 m of wind sea, 0.5 m
    assert page.count('class="onde"') == 3 and page.count('stroke-dasharray="4 4"/>') == 1  # the wind sea dashed
    for h in answer["forecast"]["hours"]:
        h.pop("secondary_swell", None)
    page = render(answer, extra={"seaParts": True})["page"]
    # An older integration: no block, no tile that opens it, the activities stay.
    assert "D’où viennent" not in text(page) and "data-sea-parts" not in page and "Activités dans les 24 h" in text(page)
