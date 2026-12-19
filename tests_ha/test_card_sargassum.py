"""The gases of the stranded sargassum in the card (API ADR 0060, sketches A and B chosen on 2026-11-29).

A: a line of the season (Alerts, and the home pill when it is the strongest) from "medium" in a commune within 10 km, with the
nearest communes. B: a "Sargassum" view of the Place page, every commune of the bulletin with a dot per sensor. The answer is
Madininair's bulletin of 2026-11-28 worked out for Le Robert (``fixtures/README.md``); the pages are drawn by Node outside a
browser, like the other pages.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from typing import Any

import pytest

from custom_components.vigie.card import CARD_FILE

from .conftest import recorded
from .test_card_season import text

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")

NOON_MS = 1_796_040_000_000  # 2026-11-30 12:00 UTC, the day after the bulletin
GASES = recorded("sargassumgases_le-robert_2026-11-28.json")
MARTINIQUE = {"status": "available", "month": 11}  # the normals say the place is in France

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
  const config = { type: 'custom:vigie-card', _pages: PAGE_IDS };
  const data = { point: { utc_offset_s: -14400, weather_provider: 'Météo-France' }, warnings: null, earthquakes: null, normals: i.normals,
    sargassum_gases: i.gases };
  const c = makeContext(i.lang, true, i.width, data, config);
  c.place = i.place || null;
  c.placeView = i.view || null;
  const place = pagePlace(c);
  return JSON.stringify({ items: seasonItems(c).map((it) => ({ id: it.id, tone: it.tone })), home: pageHome(c), alerts: pageAlerts(c),
    place, views: c.placeViews, pages: availablePages(c, PAGE_IDS) });
})()`, context));
"""


def render(gases: Any = GASES, *, lang: str = "fr", width: int = 412, view: str | None = None) -> dict[str, Any]:
    payload = {"lang": lang, "width": width, "now_ms": NOON_MS, "normals": MARTINIQUE, "gases": gases, "view": view}
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


def with_levels(levels: dict[str, int]) -> dict[str, Any]:
    """The Le Robert answer with the H2S level of some sites changed (by the first word of their name)."""
    answer = copy.deepcopy(GASES)
    for site in answer["sites"]:
        first = site["name"].split(" - ")[0]
        if first in levels:
            site["h2s"]["level"] = levels[first]
    return answer


def test_a_medium_bulletin_near_the_place_is_a_line_of_the_season() -> None:
    assert GASES["highest_level"] == 3 and len(GASES["sites"]) == 16
    out = render()
    assert {"id": "sargassum", "tone": "jaune"} in out["items"]
    alerts = text(out["alerts"])
    assert "Sargasses H2S moyen" in alerts
    assert "moyenne des 24 h publiée samedi 28 novembre à midi" in alerts
    # The communes within 10 km, the nearest first: three sensors of six at Le Robert, the highest value of each commune.
    assert "Le Robert 3 capteurs sur 6 · moyen 0,43 ppm" in alerts
    assert "La Trinité très faible < 0,03 ppm" in alerts
    assert "Le François 1 capteur sur 4 · moyen 0,29 ppm" in alerts
    assert "Le Vauclin" not in alerts  # 17 km: on the Place page, not in the season
    assert "pas une prévision des échouements" in alerts and "Madininair" in alerts


def test_under_medium_or_far_away_the_season_says_nothing() -> None:
    calm = with_levels({"Pontalery Nord": 1, "Four à Chaux": 2, "Baie Cayol": 1, "Frégate EST 2": 2})
    assert all(it["id"] != "sargassum" for it in render(calm)["items"])
    far = copy.deepcopy(GASES)
    for site in far["sites"]:
        site["commune"]["distance_km"] += 10
    assert all(it["id"] != "sargassum" for it in render(far)["items"])
    for status in ("outside_coverage", "unavailable"):
        assert all(it["id"] != "sargassum" for it in render({**GASES, "status": status, "sites": []})["items"])
    assert all(it["id"] != "sargassum" for it in render(None)["items"])


def test_a_high_level_is_orange_and_leads_the_home_pill() -> None:
    out = render(with_levels({"Four à Chaux": 4}))
    assert out["items"][0] == {"id": "sargassum", "tone": "orange"}
    assert "Sargasses · H2S élevé" in text(out["home"])


def test_the_place_page_has_a_sargassum_view_with_every_commune() -> None:
    out = render(view="sargassum")
    # The line of the season (the old Alerts page, now the Risks tab) comes first, the gases after the Climate tab's place.
    assert out["views"] == ["risks", "sargassum"] and "place" in out["pages"]
    page = text(out["place"])
    assert "Gaz des sargasses échouées samedi 28 novembre, midi" in page
    order = [page.index(name) for name in ("Le Robert", "La Trinité", "Le François", "Le Marigot", "Le Vauclin", "Le Diamant", "Sainte-Anne")]
    assert order == sorted(order)
    assert "Pontalery Nord, Four à Chaux, Baie Cayol" in page and "Pointe Faula" in page
    assert "Le Vauclin 17 km 0,46 ppm" in page  # a narrow card: the value in the colour of the level, without its word
    assert "Le Vauclin 17 km moyen 0,46 ppm" in text(render(width=480, view="sargassum")["place"])
    assert page.count("ppm") == 7  # a value per commune (seven communes in the bulletin)
    assert "Données : Madininair" in page


def test_without_the_bulletin_the_place_page_is_as_before() -> None:
    # The Risks tab alone (the old Alerts page, always there, as that page was), no view of the sargassum.
    out = render(None)
    assert out["views"] == ["risks"] and "Sargasses" not in text(out["place"])


def test_in_english() -> None:
    out = render(lang="en", view="sargassum")
    assert "Sargassum H2S medium" in text(out["alerts"])
    assert "Le Robert 3 sensors of 6 · medium 0.43 ppm" in text(out["alerts"])
    assert "Gases of the stranded sargassum" in text(out["place"])
    # The same line of the season is the Risks tab (the old Alerts page).
    assert "Le Robert 3 sensors of 6 · medium 0.43 ppm" in text(render(lang="en", view="risks")["place"])
