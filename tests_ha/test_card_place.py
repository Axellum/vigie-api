"""The Place page of the card (sketch D "page Lieu" of 2026-11-29, then "A, synthèse + onglets" of 2026-12-19): its Water & Soil tab
(the main river station, its 48 hours, the groundwater) and its Risks tab (the official warnings, then what Géorisques knows of the
place). France only. The Summary, the tabs and the old pages that became tabs are in ``test_card_lieu.py``.

The answers are those of Nîmes (``fixtures/README.md``), trimmed by the integration as ``vigie/card/place`` gives them; the page
is drawn by Node outside a browser, like the other pages.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.weather_data import place_risks, water_levels

from .conftest import recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOON_MS = 1_795_953_600_000  # 2026-11-29 12:00 UTC, the time of the readings of the main station
PLACE = {"risks": place_risks(recorded("risks_nimes_2026-11-29.json")), "water": water_levels(recorded("water_nimes_2026-11-29.json"))}
FRANCE = {"status": "available", "month": 11}  # the normals say the place is in France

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
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS, ...(i.config || {}) };
  const data = { point: { utc_offset_s: 3600, weather_provider: i.provider || null }, warnings: i.warnings || null, normals: i.normals || null };
  const c = makeContext(i.lang, true, i.width, data, config);
  c.place = i.place;
  c.placeView = i.view || null;
  c.placeAvailable = i.available !== false;
  const page = pagePlace(c);
  return JSON.stringify({ page, views: c.placeViews, pages: availablePages(c, PAGE_IDS),
    wanted: placeWanted(config, data), icon: nav(c, ['home', 'place'], 'place', true) });
})()`, context));
"""


def render(lang: str = "fr", width: int = 412, view: str | None = None, place: Any = PLACE, **kw: Any) -> dict[str, Any]:
    payload = {"lang": lang, "width": width, "now_ms": NOON_MS, "place": place, "view": view, "normals": FRANCE, **kw}
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def test_the_water_tab_has_the_main_station_and_the_groundwater() -> None:
    out = render(view="water")
    # The Summary opens the page; the water and the risks of the place are the next tabs.
    assert out["views"] == ["summary", "water", "risks"] and "place" in out["pages"] and out["wanted"] is True
    words = text(out["page"])
    # The tabs and the hint to swipe.
    assert "Synthèse" in words and "Eau & Sols" in words and "Risques" in words and "glisser" in words
    # The nearest station that measures a flow, its height, its flow and how it went over the 48 hours (1.16 to 1.00 m).
    assert "Le Vieux Vistre à Bernis" in words and "9,3 km" in words
    assert "1,00 m" in words and "8,95 m³/s" in words and "baisse depuis avant-hier" in words
    assert "avant-hier" in words and "hier" in words and "maintenant" in words
    # Its flow against the median of its Novembers (2.33 m³/s), a rule of the card.
    assert "Débit au-dessus de la normale de novembre (2,3 m³/s)" in words
    # The groundwater: where its level stands among the same season since 1981, and when it was measured.
    assert "Nappe" in words and "Très haute pour la saison" in words and "6,9 m sous le sol" in words
    assert "Nîmes Courbessac, relevé du 3 nov." in words and "92 % des relevés de cette saison depuis 1981 étaient plus bas" in words
    # Each tab credits what it says: the water tab Hub'Eau, the risks tab Géorisques.
    assert "Hub'Eau (OFB, BRGM)" in words and "Géorisques" not in words and "relayées par Vigie" in words
    assert "Géorisques (BRGM)" in text(render(view="risks")["page"])


def test_the_risks_tab_lists_the_place_first_then_the_commune() -> None:
    words = text(render(view="risks")["page"])
    assert "Naturels" in words and "Technologiques" in words
    # The clays: moderate at the position, strong in the commune; the seismic zone and the radon class with their words.
    assert "Argiles (retrait-gonflement)" in words and "moyen ici, fort dans la commune" in words
    assert "faible (zone 2)" in words and "faible (classe 1)" in words
    # At the position before the commune: the flood before the forest fire.
    assert words.index("Inondation") < words.index("Feux de forêt")
    assert "Feux de forêt dans la commune" in words.replace(" ", " ")
    # The classified installations: in the commune, 92 within 5 km, none Seveso.
    assert "Installations classées" in words and "92 à moins de 5 km, aucune Seveso" in words
    assert "Avalanche" not in words  # a risk Géorisques does not name for the place is not listed
    assert "Le rapport complet sur Géorisques" in words


def test_the_page_in_english_and_on_a_wide_card() -> None:
    water = render(lang="en", width=1000, view="water")
    words = text(water["page"])
    assert "falling for two days" in words and "Very high for the season" in words and "6.9 m below ground" in words
    assert 'class="duo"' in water["page"]  # the river beside the groundwater
    risks = text(render(lang="en", width=1000, view="risks")["page"])
    assert "Clays (shrink-swell)" in risks and "medium here, high in the commune" in risks and "low (zone 2)" in risks


def test_the_water_and_the_risks_of_the_place_are_shown_only_in_france_with_something_to_show() -> None:
    # The page itself is always there with its Risks tab, the old Alerts page, as that page was (the warnings are not read here):
    # the water and the risks of Géorisques are not.
    def bare(out: dict[str, Any]) -> bool:
        return out["views"] == ["risks"] and "Eau & Sols" not in text(out["page"]) and "Géorisques" not in text(out["page"])

    assert bare(render(normals=None, view="risks"))  # outside France
    assert render(normals=None, provider="Météo-France AROME")["wanted"] is True
    assert bare(render(place=None, view="risks"))  # not read yet
    assert bare(render(available=False, view="risks"))  # an integration older than the page
    outside = {"risks": {"status": "outside_coverage", "natural": [], "technological": []}, "water": {"status": "outside_coverage", "rivers": []}}
    assert bare(render(place=outside, view="risks"))
    # Risks alone: one view, no hint to swipe.
    # (the Summary and the Risks tab: the Summary says the risks of the place)
    alone = render(place={"risks": PLACE["risks"], "water": {"status": "available", "rivers": [], "main": None, "groundwater": None}}, view="risks")
    assert alone["views"] == ["summary", "risks"] and "Eau & Sols" not in text(alone["page"])


def test_the_page_has_its_own_icon_in_the_bar() -> None:
    icon = render()["icon"]
    assert 'data-go="place"' in icon and "M8.5 16" in icon  # the house with water, not the house of the home page
