"""The same fact told twice is the same number: the answers of the API compared with each other, on the recorded answers of the sources.

- The weather of a place: ``/v1/point`` complete, compact, and ``/v1/points``; its days against its hours. Three
  recorded places (Paris through the gateway of Météo-France, Brest and Amsterdam through Open-Meteo), plus Fort-de-France for the answers compared with each other (its AROME-OM hours are built, not recorded, so its days are not compared with them).
- The surf of a spot: ``/v1/surf/overview`` against the page of the spot; its tide against ``/v1/tides``.

Known, and written here so that a change is seen:

- with Open-Meteo the rain of a day runs from 23:00 to 23:00 (ADR 0125): it is compared with the hours at Paris only;
- Open-Meteo's own minimum and maximum of a day are up to 0.3 away from its own hours in these recordings, before any code of Vigie; why is
  not established (``OPEN_METEO_DAY_C``);
- the compact ``/v1/point`` reads no hour, so in France the day after tomorrow keeps the minimum and maximum of the French models where the
  complete answer has those of the hours it serves (ADR 0028, ``KNOWN_COMPACT_GAPS``: 6.0 against 8.1 at Paris);
- the best slot looks at the hours up to 72 after now, the 72nd included, which the overview and a page of 3 days do not hold: a page of 4
  days or more could tell another one (never on these recordings). A page of 1 or 2 days looks at its own days only.

No network.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.collectors.surf import parse_swell, parse_wind
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType
from app.services import surf, tides
from app.services.aggregator import AggregatorService
from tests import test_point_hourly_blocks as recorded_points
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures"
HOUR = 3600
OPEN_METEO_DAY_C = 0.35


def _epoch(*when: int) -> float:
    return datetime(*when, tzinfo=timezone.utc).timestamp()  # type: ignore[misc]


PLACES: dict[str, tuple[float, float, float]] = {
    "paris": (*recorded_points.PARIS, recorded_points.RECORDED_AT),
    "fort_de_france": (*recorded_points.FORT_DE_FRANCE, recorded_points.RECORDED_AT),
    "amsterdam": (52.35, 4.9, _epoch(2026, 11, 30, 10, 47)),
    "brest": (48.4, -4.5, _epoch(2026, 12, 25, 13, 39)),
}
RECORDED_PARTS: dict[str, dict[str, str]] = {
    "amsterdam": {part: f"open_meteo_icon_d2/best_match_{part}" for part in ("now", "daily", "hourly")},
    # Its current conditions were not recorded: those of Amsterdam stand in, dated of its own clock (``NOW_AT``: the weather of weeks ago is
    # refused). Nothing here compares them with its hours.
    "brest": {"now": "open_meteo_icon_d2/best_match_now", **{part: f"open_meteo_rain_chance/best_match_{part}" for part in ("daily", "hourly")}},
}
NOW_AT = {"brest": "2026-12-25T14:30"}


def _json(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _open_meteo(parts: dict[str, str], now_at: Optional[str] = None) -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("models") == OpenMeteoCollector.FREEZING_MODEL:
            return httpx.Response(503)
        part = "hourly" if "past_hours" in params else "daily" if "daily" in params else "now"
        if part not in parts:
            return httpx.Response(503)
        payload = _json(parts[part])
        if part == "now" and now_at:
            payload["current"]["time"] = now_at
        return httpx.Response(200, json=payload)

    return Provider(answer=answer)


def _service(place: str, tmp_path: Path) -> AggregatorService:
    if place == "paris":
        return make_service(
            tmp_path / "paris.db",
            open_meteo=OpenMeteoCollector(http_client=recorded_points._open_meteo("paris").client()),
            meteofrance_weather=recorded_points.MeteoFranceWeatherCollector(
                "http://gateway.test", http_client=recorded_points._gateway_of_paris().client()
            ),
        )
    if place == "fort_de_france":
        return recorded_points._overseas_service(tmp_path, recorded_points._gateway_overseas(), recorded_points._open_meteo(place))
    return make_service(tmp_path / f"{place}.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo(RECORDED_PARTS[place], NOW_AT.get(place)).client()))


async def _point(service: AggregatorService, place: str, compact: bool = False) -> dict[str, Any]:
    lat, lon, _ = PLACES[place]
    return (await service.build_point_response(lat, lon, device_type=DeviceType.WEB, compact=compact)).model_dump()


def _told_otherwise(one: Any, other: Any, path: str = "") -> list[str]:
    """Where both answers know a value and the values differ. What only one of them tells is not a contradiction."""
    if one is None or other is None:
        return []
    if isinstance(one, dict) and isinstance(other, dict):
        return [line for key in one.keys() & other.keys() for line in _told_otherwise(one[key], other[key], f"{path}.{key}")]
    if isinstance(one, list) and isinstance(other, list):
        return [line for i, (a, b) in enumerate(zip(one, other, strict=False)) for line in _told_otherwise(a, b, f"{path}[{i}]")]
    return [] if one == other else [f"{path}: {one!r} / {other!r}"]


WEATHER = ("weather_provider", "utc_offset_s", "current", "rain_nowcast", "daily", "hourly", "medium_hourly")
KNOWN_COMPACT_GAPS: dict[str, list[str]] = {"paris": ["daily[2].tmin: 8.1 / 6.0"]}


# ------------------------------------------------------------------------------------------------ the weather of a place


@pytest.mark.asyncio
@pytest.mark.parametrize("place", PLACES)
async def test_the_answers_about_a_place_never_contradict_each_other(place: str, sim_clock: SimClock, tmp_path: Path) -> None:
    lat, lon, sim_clock.EPOCH = PLACES[place]
    service = _service(place, tmp_path)
    full = await _point(service, place)
    compact = await _point(service, place, compact=True)
    several = (await service.build_points_response([(lat, lon)], hours=72, days=14, medium_range=True)).model_dump()["places"][0]
    assert full["hourly"] and len(full["daily"]) == 14 and len(compact["daily"]) == 5
    assert len(several["hourly"]) == len(full["hourly"]) and len(several["daily"]) == 14
    for answer in (full, compact, several):  # what is compared is there
        assert None not in [answer["current"][name] for name in ("temp_c", "wind_kmh", "weather_code")]
        assert all(None not in [day[name] for name in ("code", "tmin", "tmax", "rain_mm")] for day in answer["daily"][:5])
    in_compact = [line for name in WEATHER for line in _told_otherwise(full[name], compact.get(name), name)]
    assert sorted(in_compact) == KNOWN_COMPACT_GAPS.get(place, [])
    for name in WEATHER:
        assert _told_otherwise(full[name], several[name], name) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("place", ["paris", "amsterdam", "brest"])
async def test_a_day_is_the_day_of_its_hours(place: str, sim_clock: SimClock, tmp_path: Path) -> None:
    """The whole local days that the 72 hours cover."""
    sim_clock.EPOCH = PLACES[place][2]
    point = await _point(_service(place, tmp_path), place)
    shift = timedelta(seconds=point["utc_offset_s"])
    hours_of: dict[str, list[dict[str, Any]]] = {}
    for hour in point["hourly"]:
        local = datetime.fromtimestamp(hour["time_utc"], tz=timezone.utc) + shift
        hours_of.setdefault(local.date().isoformat(), []).append(hour)
    whole = [day for day in point["daily"] if len(hours_of.get(day["date"], [])) == 24]
    assert len(whole) == 2
    for day in whole:
        hours = hours_of[day["date"]]

        def of(name: str, hours: list[dict[str, Any]] = hours, date: str = day["date"]) -> list[Any]:
            values = [hour[name] for hour in hours]
            assert None not in values, (date, name)
            return values

        told = {name: day[name] for name in ("wind_max", "gust_max", "uv_max", "rain_probability_pct")}
        assert told == {
            "wind_max": max(of("wind_kmh")),
            "gust_max": max(of("wind_gust_kmh")),
            "uv_max": max(of("uv_index")),
            "rain_probability_pct": max(of("precipitation_probability_pct")),
        }, day["date"]
        apart = 0.0 if place == "paris" else OPEN_METEO_DAY_C
        assert day["tmin"] == pytest.approx(min(of("temp_c")), abs=apart + 1e-6), day["date"]
        assert day["tmax"] == pytest.approx(max(of("temp_c")), abs=apart + 1e-6), day["date"]
        if place == "paris":
            assert day["rain_mm"] == pytest.approx(sum(of("precipitation_mm")), abs=0.051), day["date"]


# ------------------------------------------------------------------------------------------------ the surf of a spot

SPOTS = ("lacanau-ocean-plage-centrale", "soorts-hossegor-plage-sud-point-d-or", "fouras-grande-plage")


@pytest.mark.parametrize("hours_later", [0, 7, 13, 30])
def test_a_spot_is_the_same_in_the_overview_and_on_its_page(hours_later: int, monkeypatch: pytest.MonkeyPatch) -> None:
    """The three recorded answers, each given to a spot of the list (which one does not matter: both answers read the same)."""
    swell = dict(zip(SPOTS, map(parse_swell, _json("surf/mfwam-three-spots")), strict=True))
    wind = dict(zip(SPOTS, map(parse_wind, _json("surf/wind-three-spots")), strict=True))
    listed = [spot for spot in surf.spot_file()["spots"] if spot["id"] in SPOTS]
    assert len(listed) == 3
    monkeypatch.setattr(surf, "spot_file", lambda: {"spots": listed})
    now = wind[SPOTS[0]]["times"][0] + hours_later * HOUR + 1200
    for short in surf.build_overview(swell, wind, now).spots:
        spot = surf.find_spot(short.id)
        pages = {days: surf.build_forecast(spot, swell[spot.id], wind[spot.id], days, now) for days in (1, 3, 7)}
        assert short.now == surf._now(pages[3].hours[0])
        for days, page in pages.items():
            assert page.hours[: 24 * min(days, 3)] == pages[3].hours[: 24 * min(days, 3)]
        for days in (surf.OVERVIEW_DAYS, 7):
            slot = pages[days].best_slot
            told: Optional[tuple[int, int, int]] = slot and (slot.time_utc, slot.rating.points, slot.rating.out_of)
            assert told == (short.best_slot and (short.best_slot.time_utc, short.best_slot.points, short.best_slot.out_of))
        first = pages[1].hours[0].time_utc
        heights = {h.time_utc: h.height_m for h in tides.tides_at(spot.lat, spot.lon, first, 1, 60, now).heights}
        compared = [h for h in pages[1].hours if h.tide is not None]
        assert len(compared) == 24
        assert all(h.tide is not None and h.tide.height_m == pytest.approx(heights[h.time_utc], abs=0.011) for h in compared)
