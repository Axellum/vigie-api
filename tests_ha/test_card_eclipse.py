"""The next solar eclipse in the card (API ADR 0061, sketches A and C chosen on 2026-11-29).

A: a line of the season (Alerts, and the home pill) the month before. C: an "Eclipse" view of the Place page until it is over,
the Sun drawn at the maximum. Both say the clouds of the hour of the maximum as the website does: the ten past years, the 51
scenarios of the ECMWF ensemble (from 14 days before), the hourly forecast (within 48 hours). The answers are the instance's for
Biarritz, read on 2026-11-29 (``fixtures/README.md``): the partial eclipse of 2027-08-02, 73 % of the Sun hidden. The integration's
part is tested here without Home Assistant running (its pure functions) and through the WebSocket; the pages are drawn by Node
outside a browser, like the other pages.
"""

from __future__ import annotations

import copy
import json
import shutil
import subprocess
from collections.abc import Callable
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker
from pytest_homeassistant_custom_component.typing import WebSocketGenerator

from custom_components.vigie.card import CARD_FILE
from custom_components.vigie.weather_data import eclipse_for_card, next_eclipse_id, with_local_offset

from .conftest import ECLIPSE, ECLIPSES, recorded, setup_entry
from .test_card_season import text
from .test_websocket import ask

LIST = recorded(ECLIPSES)
DETAIL = recorded(ECLIPSE)
RECORDED_UTC = 1_795_972_200  # 2026-11-29 17:10 UTC, just after the read
PARIS = ZoneInfo("Europe/Paris")
NOW_MS = RECORDED_UTC * 1000
JULY_20_MS = 1_816_084_800_000  # 2027-07-20 12:00 UTC: 13 days before, the ensemble reaches it
AUGUST_1_MS = 1_817_121_600_000  # 2027-08-01 12:00 UTC: the day before, the hourly forecast reaches it
AFTER_MS = 1_817_204_400_000  # 2027-08-02 11:00 UTC: an hour after the last contact

@pytest.fixture(autouse=True)
def _frozen(freezer: FrozenDateTimeFactory) -> None:
    freezer.move_to("2026-11-29T17:10:00+00:00")  # before Home Assistant starts: its tokens are dated then


node = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed here (it is in CI)")


def card_eclipse(**here: Any) -> dict[str, Any]:
    """What the integration gives the card for the recorded eclipse, the place's clocks in summer time (Home Assistant in
    Paris, the point at +1 h in November), with fields of ``here`` changed."""
    eclipse = with_local_offset(eclipse_for_card(DETAIL) or {}, PARIS, 3600, RECORDED_UTC)
    eclipse["here"].update(here)
    return eclipse


def ensemble(clear: int, cloudy: int) -> dict[str, Any]:
    """An ensemble of 51 members (the shape of the API's ``EclipseCloudOdds``), made for the tests: none was recorded yet."""
    past = DETAIL["here"]["clouds_past_years"]
    return {**past, "basis": "ensemble", "samples": 51, "clear_share": clear / 51, "cloudy_share": cloudy / 51, "years": None,
            "model": "ECMWF IFS ensemble, 51 members (Open-Meteo)"}  # fmt: skip


# ----------------------------------------------------------------------------------------------------- the integration's part
def test_the_next_eclipse_is_the_first_the_place_sees_that_is_not_over() -> None:
    assert next_eclipse_id(LIST, RECORDED_UTC) == "2027-08-02"  # 2026-08-12 is over; 2027-02-06 is not seen from Biarritz
    assert next_eclipse_id(LIST, AFTER_MS / 1000) == "2028-01-26"
    assert next_eclipse_id(LIST, 1_830_000_000) == "2028-01-26"  # 2027-12-28: the next one
    assert next_eclipse_id({**LIST, "eclipses": [e for e in LIST["eclipses"] if e["id"] != "2027-08-02"]}, RECORDED_UTC) == "2028-01-26"
    assert next_eclipse_id({**LIST, "eclipses": []}, RECORDED_UTC) is None
    assert next_eclipse_id({"detail": "Not Found"}, RECORDED_UTC) is None
    assert next_eclipse_id(None, RECORDED_UTC) is None


def test_the_card_gets_the_eclipse_without_its_frames_but_the_maximum() -> None:
    eclipse = eclipse_for_card(DETAIL)
    assert eclipse is not None and eclipse["id"] == "2027-08-02" and eclipse["kind"] == "total"
    here = eclipse["here"]
    assert "frames" not in here and here["frame_max"]["obscuration"] == here["obscuration"] == 0.7339
    assert here["clouds_past_years"]["years"] == "2016-2025" and here["clouds_ensemble"] is None
    assert eclipse["end_utc"] == DETAIL["here"]["contacts"][-1]["time_utc"]  # the last contact
    assert len(json.dumps(eclipse)) < len(json.dumps(DETAIL)) / 3
    assert eclipse_for_card({"detail": "Not Found"}) is None


def test_the_clocks_of_the_day_of_the_eclipse_come_from_home_assistant_when_it_is_the_place() -> None:
    eclipse = eclipse_for_card(DETAIL) or {}
    assert with_local_offset(eclipse, PARIS, 3600, RECORDED_UTC)["utc_offset_s"] == 7200  # winter now, summer then
    assert "utc_offset_s" not in with_local_offset(eclipse, PARIS, 32400, RECORDED_UTC)  # a place in another time zone
    assert "utc_offset_s" not in with_local_offset(eclipse, None, 3600, RECORDED_UTC)
    assert "utc_offset_s" not in with_local_offset({**eclipse, "utc_offset_s": 7200}, PARIS, None, RECORDED_UTC)


async def test_the_next_eclipse_goes_to_the_card_anywhere(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    no_stream: None,
) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    mock_instance(normals=recorded("normals_tokyo_2026-11-22.json"))  # outside France too
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["eclipse"]["id"] == "2027-08-02" and data["eclipse"]["utc_offset_s"] == 7200
    assert data["eclipse"]["here"]["frame_max"]["obscuration"] == 0.7339


async def test_without_home_assistant_in_the_place_time_zone_the_times_stay_utc(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    no_stream: None,
) -> None:
    await hass.config.async_set_time_zone("Asia/Tokyo")
    mock_instance()
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["eclipse"]["id"] == "2027-08-02" and "utc_offset_s" not in data["eclipse"]


async def test_an_instance_without_the_eclipses_gives_none(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, mock_instance: Callable[..., None], biarritz_entry: MockConfigEntry,
    aioclient_mock: AiohttpClientMocker, no_stream: None,
) -> None:
    mock_instance(eclipses={"detail": "Not Found"}, eclipses_status=404)
    await setup_entry(hass, biarritz_entry)
    data = (await ask(hass_ws_client, hass, {"type": "vigie/card/data"}))["result"]
    assert data["eclipse"] is None and data["point"] is not None
    assert not [call for call in aioclient_mock.mock_calls if call[1].path.startswith("/v1/sky/eclipses/")]


# ------------------------------------------------------------------------------------------------------------------ the card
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
  const data = { point: { utc_offset_s: 3600, weather_provider: 'Météo-France' }, warnings: null, earthquakes: null,
    normals: { status: 'available', month: 11 }, eclipse: i.eclipse };
  const c = makeContext(i.lang, true, i.width, data, config);
  c.place = null;
  c.placeView = 'eclipse';
  const place = pagePlace(c);
  return JSON.stringify({ items: seasonItems(c).map((it) => ({ id: it.id, tone: it.tone })), home: pageHome(c), alerts: pageAlerts(c),
    place, views: c.placeViews, pages: availablePages(c, PAGE_IDS) });
})()`, context));
"""


def render(eclipse: Any, now_ms: int = NOW_MS, *, lang: str = "fr", width: int = 412) -> dict[str, Any]:
    payload = {"lang": lang, "width": width, "now_ms": now_ms, "eclipse": eclipse}
    run = subprocess.run(["node", "-e", RUNNER, str(CARD_FILE)], input=json.dumps(payload), capture_output=True, text=True, encoding="utf-8", check=False)
    assert run.returncode == 0, run.stderr
    return json.loads(run.stdout)


@node
def test_months_before_the_place_page_has_the_view_and_the_season_says_nothing() -> None:
    out = render(card_eclipse())
    assert all(it["id"] != "eclipse" for it in out["items"])
    # The Risks tab (the old Alerts page) is always there, as that page was; the warnings are not read here.
    assert out["views"] == ["risks", "eclipse"] and "place" in out["pages"]
    page = text(out["place"])
    assert "Lundi 2 août 2027 Éclipse partielle ici · 73 % du Soleil caché Totale ailleurs sur sa bande" in page
    # The clocks of Biarritz in August (summer time), not the offset of the point in November.
    assert "Début 9 h 50 Soleil à 30° Maximum 10 h 54 Soleil à 41° Fin 12 h 04 Soleil à 53°" in page
    assert "Années passées · 2016-2025 24 % dégagé" in page
    assert "Prévision · scénarios ECMWF dès le 19 juillet" in page and "La prévision d’ensemble s’ajoutera 14 jours avant" in page
    assert "dégagé (≤ 25 %) entre les deux couvert (≥ 75 %)" in page
    assert "Ne jamais regarder le Soleil sans lunettes d’éclipse." in page
    assert "Données : Open-Meteo, Copernicus, NASA" in page
    assert "<svg" in out["place"] and "clip-path" in out["place"]  # the Sun drawn at the maximum


@node
def test_the_month_before_it_is_a_line_of_the_season_with_the_ensemble() -> None:
    out = render(card_eclipse(clouds_ensemble=ensemble(18, 20)), JULY_20_MS)
    assert {"id": "eclipse", "tone": "neutre"} in out["items"]
    assert "Éclipse lundi 2 août · 73 % · 18/51 dégagés" in text(out["home"])
    alerts = text(out["alerts"])
    assert "Éclipse lundi 2 août" in alerts
    assert "73 % du Soleil caché à 10 h 54 · de 9 h 50 à 12 h 04 · Soleil à 41°" in alerts
    assert "Années passées · 2016-2025 24 % dégagé" in alerts and "Prévision · 51 scénarios ECMWF 18/51 dégagés" in alerts
    assert "les scénarios se contredisent souvent" in alerts and "dès le" not in alerts
    assert "NASA" in alerts


@node
def test_the_day_before_the_hourly_forecast_says_its_cover() -> None:
    out = render(card_eclipse(clouds_ensemble=ensemble(30, 10), clouds={"time_utc": 1_817_197_200, "cloud_cover_pct": 35.0, "attribution": "Open-Meteo"}), AUGUST_1_MS)
    assert "Éclipse demain · 73 % · 35 % de nuages" in text(out["home"])
    alerts = text(out["alerts"])
    assert "Prévision heure par heure 35 % de nuages" in alerts and "se contredisent" not in alerts


@node
def test_once_it_is_over_nothing_is_left() -> None:
    out = render(card_eclipse(), AFTER_MS)
    # Nothing of the eclipse: the page is the Risks tab alone (the old Alerts page, always there, as that page was).
    assert all(it["id"] != "eclipse" for it in out["items"]) and out["views"] == ["risks"] and "Éclipse" not in text(out["place"])
    assert render(None)["views"] == ["risks"]
    assert render(card_eclipse(visible=False))["views"] == ["risks"]


@node
def test_without_the_clocks_of_the_place_the_times_are_utc() -> None:
    eclipse = card_eclipse()
    del eclipse["utc_offset_s"]
    page = text(render(eclipse)["place"])
    assert "Maximum 8 h 54 UTC" in page and "Début 7 h 50 UTC" in page


@node
def test_a_total_eclipse_says_its_totality() -> None:
    eclipse = card_eclipse(kind="total", central_duration_s=130.4, obscuration=1.0)
    page = text(render(eclipse)["place"])
    assert "Éclipse totale ici · 2 min 10 s de totalité" in page and "ailleurs" not in page
    assert "Éclipse totale lundi 2 août" in text(render(eclipse, JULY_20_MS)["home"])


@node
def test_a_sunrise_during_the_eclipse_replaces_its_beginning() -> None:
    eclipse = card_eclipse()
    eclipse["here"]["contacts"] = [c for c in eclipse["here"]["contacts"] if c["name"] != "partial_begin"]
    eclipse["here"]["sunrise_utc"] = eclipse["here"]["contacts"][0]["time_utc"] - 1800
    page = text(render(eclipse)["place"])
    assert "Début 10 h 24 lever" in page and "Le Soleil se lève éclipsé à 10 h 24" in page


@node
def test_in_english() -> None:
    page = text(render(card_eclipse(), lang="en")["place"])
    assert "Monday, August 2, 2027 Partial eclipse here · 73 % of the Sun hidden Total elsewhere along its path" in page
    assert "Peak 10:54 Sun at 41°" in page and "Past years · 2016-2025 24 % clear" in page
    assert "Forecast · ECMWF scenarios from July 19" in page


@node
@pytest.mark.parametrize("width", [300, 375, 480, 720])
def test_every_width_draws_the_view(width: int) -> None:
    page = render(copy.deepcopy(card_eclipse()), width=width)["place"]
    assert "Maximum" in text(page) and "24 % dégagé" in text(page)
