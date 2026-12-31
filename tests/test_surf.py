"""The surf forecast (``app/collectors/surf.py``, ``app/services/surf.py``, ``GET /v1/surf/spots``, ``GET /v1/surf/overview``): real
answers of Open-Meteo for Hossegor and for three spots at once (``tests/fixtures/surf``), the rating of ours and its rules, the
routes, the corrected names. No network."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.attribution import CREDITS
from app.collectors.base import CollectorUnavailableError
from app.collectors.surf import FORECAST_DAYS, MARINE_MODEL, SurfForecastCollector, items_of, parse_swell, parse_wind
from app.collectors.weather import OpenMeteoCollector
from app.main import aggregator, app
from app.models.surf import SurfTide, SurfWind, Swell
from app.services import surf, tides
from tests.helpers import Provider, SimClock
from tools import build_spots

FIXTURES = Path(__file__).parent / "fixtures" / "surf"
SWELL = json.loads((FIXTURES / "mfwam-hossegor.json").read_text(encoding="utf-8"))
WIND = json.loads((FIXTURES / "wind-hossegor.json").read_text(encoding="utf-8"))
FIRST_HOUR = 1793145600  # 2026-10-28 00:00 UTC, the first hour of both answers
NOW = FIRST_HOUR + 10 * 3600 + 600  # 10:10 UTC

SPOT_FILE: dict[str, Any] = {
    "built_utc": "2026-10-28T22:00:00Z",
    "source": "test",
    "licence": "ODbL-1.0",
    "attribution": "© OpenStreetMap contributors",
    "derived": ["facing_deg", "place", "id"],
    "spots": [
        {
            "id": "hossegor-plage-centrale",
            "name": "Plage Centrale",
            "place": "Hossegor",
            "lat": 43.6644,
            "lon": -1.4432,
            "facing_deg": 280,
            "beach_surface": "sand",
            "bottom": None,
            "best_tide": None,
            "best_swell_from_deg": None,
            "osm": "way/1",
            "evidence": [{"osm": "node/2", "name": "Hossegor Surf Club", "kind": "school"}],
        }
    ],
}


@pytest.fixture
def spot_file(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(surf, "spot_file", lambda: SPOT_FILE)
    return SPOT_FILE


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch, spot_file: dict[str, Any]) -> TestClient:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    return TestClient(app)


# ------------------------------------------------------------------------------------------------------------- the answers


def test_the_swell_and_the_wind_are_read_as_given() -> None:
    swell = parse_swell(SWELL)
    assert len(swell["times"]) == 168 and swell["times"][0] == FIRST_HOUR
    assert swell["swell_wave_height"][0] == 2.2 and swell["swell_wave_direction"][0] == 294
    assert swell["secondary_swell_wave_height"][0] == 0.0  # what the model gave: no invented secondary swell, none removed
    assert (swell["model_lat"], swell["model_lon"]) == (43.625, pytest.approx(-1.4583282))
    wind = parse_wind(WIND)
    assert len(wind["times"]) == 168 and wind["wind_speed_10m"][0] == 6.4 and wind["wind_direction_10m"][0] == 43
    assert len(wind["sunrise"]) == len(wind["sunset"]) == 7 and wind["sunrise"][0] < wind["sunset"][0]


def test_an_answer_without_swell_or_wind_raises_and_a_gap_stays_unknown() -> None:
    with pytest.raises(ValueError):
        parse_swell({"hourly": {"time": [1, 2], "swell_wave_height": [None, None], "wave_height": [None, None]}})
    with pytest.raises(ValueError):
        parse_swell({"hourly": {"time": ["2026-10-28T00:00"]}})
    with pytest.raises(ValueError):
        parse_wind({"hourly": {"time": [1], "wind_speed_10m": [None]}})
    swell = parse_swell({"hourly": {"time": [1, 2], "swell_wave_height": [1.0]}})
    assert swell["swell_wave_height"] == [1.0, None] and swell["swell_wave_period"] == [None, None]


@pytest.mark.asyncio
async def test_the_collector_asks_mfwam_for_seven_days_once_per_lifetime_whatever_the_days() -> None:
    provider = Provider(answer=lambda request: httpx.Response(200, json=SWELL if "marine" in request.url.host else WIND))
    collector = SurfForecastCollector(http_client=provider.client())
    for _ in range(3):
        await collector.fetch_swell("hossegor", 43.6644, -1.4432)
        await collector.fetch_wind("hossegor", 43.6644, -1.4432)
    assert provider.count == 2  # one swell, one wind: the cache holds them, whatever was asked after
    swell_query = next(dict(r.url.params) for r in provider.requests if "marine" in r.url.host)
    wind_query = next(dict(r.url.params) for r in provider.requests if "marine" not in r.url.host)
    assert swell_query["models"] == MARINE_MODEL and swell_query["forecast_days"] == str(FORECAST_DAYS)
    assert swell_query["timeformat"] == "unixtime" and "secondary_swell_wave_height" in swell_query["hourly"]
    assert wind_query["daily"] == "sunrise,sunset" and "models" not in wind_query
    # Under the Open-Meteo rule each request weighs one call (10 and 5 variables, 7 days, one model).
    assert collector.call_weight(swell_query) == 1.0 and collector.call_weight(wind_query) == 1.0
    assert collector.SWELL_TTL_SECONDS == 3 * 3600 and collector.WIND_TTL_SECONDS == 3600


# ------------------------------------------------------------------------------------------------------------- the rules


def test_the_wind_relative_to_the_coast() -> None:
    facing = 280  # a beach of the Landes, facing west-north-west
    assert surf.wind_relative(100, facing) == "offshore"  # from the land
    assert surf.wind_relative(56, facing) == "offshore"  # 44 degrees off
    assert surf.wind_relative(280, facing) == "onshore"
    assert surf.wind_relative(10, facing) == "cross-shore"
    assert surf.wind_relative(None, facing) is None
    assert surf.angle_between(350, 10) == 20 and surf.angle_between(10, 350) == 20 and surf.angle_between(0, 180) == 180


def test_the_power_of_the_swell() -> None:
    assert surf.swell_power_kw_m(2.0, 10.0) == pytest.approx(19.6, abs=0.05)  # 0.49 x 4 x 10
    assert surf.swell_power_kw_m(None, 10.0) is None and surf.swell_power_kw_m(1.0, None) is None


def test_the_rating_gives_each_criterion_its_points_and_leaves_out_the_unknown() -> None:
    swell = Swell(height_m=1.6, period_s=12.0, from_deg=290)
    offshore = SurfWind(speed_kmh=15.0, gust_kmh=25.0, from_deg=100, relative="offshore")
    tide = SurfTide(height_m=0.4, trend="rising", stage="mid")
    rating = surf.rate(swell, 10.0, offshore, tide, None)
    assert rating is not None
    points = {c.name: c.points for c in rating.criteria}
    assert points == {"swell_height": 2, "swell_period": 2, "swell_direction": 2, "wind": 2, "tide": None}
    assert (rating.points, rating.out_of, rating.unknown) == (8, 8, ["tide"])
    # The spot's best tide, when someone gives it, is scored.
    assert {c.name: c.points for c in surf.rate(swell, 10.0, offshore, tide, "low").criteria}["tide"] == 0  # type: ignore[union-attr]
    assert {c.name: c.points for c in surf.rate(swell, 10.0, offshore, tide, "mid").criteria}["tide"] == 2  # type: ignore[union-attr]
    # Onshore and strong, small and short, sideways.
    poor = surf.rate(Swell(height_m=0.4, period_s=6.0), 75.0, SurfWind(speed_kmh=30.0, relative="onshore"), None, None)
    assert poor is not None and (poor.points, poor.out_of) == (0, 8)
    # The wind unknown: left out, said so; a light wind needs no direction.
    no_wind = surf.rate(swell, 10.0, SurfWind(), None, None)
    assert no_wind is not None and no_wind.out_of == 6 and no_wind.unknown == ["wind", "tide"]
    light = surf.rate(swell, 10.0, SurfWind(speed_kmh=5.0), None, None)
    assert light is not None and {c.name: c.points for c in light.criteria}["wind"] == 2
    # Without the height of the swell there is no rating at all.
    assert surf.rate(Swell(period_s=12.0), 10.0, offshore, None, None) is None
    # The bands, at their edges.
    assert surf._band(0.5, surf.SWELL_HEIGHT_BANDS) == 1 and surf._band(4.0, surf.SWELL_HEIGHT_BANDS) == 0
    assert surf._band(11.0, surf.SWELL_PERIOD_BANDS) == 2 and surf._band(60.0, surf.SWELL_ANGLE_BANDS) == 0
    assert set(surf.RULES) == {"swell_height", "swell_period", "swell_direction", "wind", "tide", "best_slot", "windows"}


@pytest.mark.parametrize(
    ("relative", "speed", "points", "limited"),
    [
        ("onshore", 29.9, 6, False),
        ("onshore", 30.0, 5, True),
        ("onshore", 39.9, 5, True),
        ("onshore", 40.0, 3, True),
        ("onshore", 73.0, 3, True),
        ("cross-shore", 29.9, 6, False),
        ("cross-shore", 30.0, 5, True),
        ("cross-shore", 40.0, 3, True),
        ("offshore", 34.9, 8, False),  # the wind the waves like, up to the limit it had
        ("offshore", 35.0, 5, True),
        ("offshore", 40.0, 3, True),
        (None, 34.9, 6, False),  # the direction is not known: not guessed to be a bad one
        (None, 35.0, 4, True),  # of 6: the wind itself is left out
        (None, 40.0, 2, True),
    ],
)
def test_a_strong_wind_limits_the_rating_of_a_perfect_swell(relative: Any, speed: float, points: int, limited: bool) -> None:
    rating = surf.rate(Swell(height_m=1.6, period_s=12.0), 10.0, SurfWind(speed_kmh=speed, relative=relative), None, None)
    assert rating is not None
    assert (rating.points, rating.limited_by) == (points, "wind" if limited else None)
    assert (sum(c.points or 0 for c in rating.criteria) > rating.points) is limited  # the criteria keep their own points


@pytest.mark.parametrize("best_tide", [None, "mid"])
@pytest.mark.parametrize("speed", [30.0, 40.0])
def test_a_limited_rating_is_the_most_points_under_the_limit(speed: float, best_tide: Optional[str]) -> None:
    limit = 0.75 if speed < 40 else 0.5
    tide = SurfTide(height_m=0.4, trend="rising", stage="mid")
    rating = surf.rate(Swell(height_m=1.6, period_s=12.0), 10.0, SurfWind(speed_kmh=speed, relative="onshore"), tide, best_tide)
    assert rating is not None and rating.limited_by == "wind" and rating.out_of == (8 if best_tide is None else 10)
    assert rating.points / rating.out_of < limit <= (rating.points + 1) / rating.out_of


def test_a_strong_wind_gives_no_point_and_takes_none_from_a_low_rating() -> None:
    low = surf.rate(Swell(height_m=0.7, period_s=9.0), 80.0, SurfWind(speed_kmh=60.0, relative="onshore"), None, None)
    assert low is not None and (low.points, low.limited_by) == (2, None)


def test_the_rule_of_the_wind_says_the_limits_of_the_code() -> None:
    text = surf.RULES["wind"]
    for number in (surf.STRONG_WIND_KMH, surf.OFFSHORE_MAX_KMH, surf.TOO_STRONG_WIND_KMH, 100 * surf.GOOD_SHARE, 100 * surf.WINDOW_MIN_SHARE):
        assert f"{number:g}" in text


def test_the_best_slot_and_the_windows_avoid_a_strong_wind(spot_file: dict[str, Any]) -> None:
    """The same swell all along: the hours of a storm are neither the best ones nor in a window."""
    spot = surf.find_spot("hossegor-plage-centrale")
    swell, air = parse_swell(SWELL), parse_wind(WIND)
    n = len(swell["times"])
    swell |= {"swell_wave_height": [1.6] * n, "swell_wave_period": [12.0] * n, "swell_wave_direction": [float(spot.facing_deg)] * n}
    storm = {t for t in air["times"] if t < NOW + 30 * 3600}
    air |= {
        "wind_speed_10m": [60.0 if t in storm else 15.0 for t in air["times"]],
        "wind_direction_10m": [float(spot.facing_deg)] * len(air["times"]),
    }
    forecast = surf.build_forecast(spot, swell, air, 3, NOW)
    assert forecast.best_slot is not None and forecast.best_slot.time_utc not in storm and forecast.best_slot.rating.points == 6
    assert forecast.windows and not storm & {t for w in forecast.windows for t in range(w.start_utc, w.end_utc + 1, 3600)}
    assert {h.rating.points for h in forecast.hours if h.rating and h.time_utc in storm} == {3}


# ------------------------------------------------------------------------------------------------------------- the forecast


@pytest.mark.parametrize("value", [-9999.0, 1e6])
def test_an_impossible_swell_or_wind_is_unknown_and_not_rated(value: float, spot_file: dict[str, Any]) -> None:
    spot = surf.find_spot("hossegor-plage-centrale")
    sea = {**SWELL, "hourly": {**SWELL["hourly"], **{n: [value] * len(SWELL["hourly"]["time"]) for n in ("swell_wave_height", "swell_wave_period", "swell_wave_direction")}}}
    air = {**WIND, "hourly": {**WIND["hourly"], "wind_gusts_10m": [value] * len(WIND["hourly"]["time"])}}
    first = surf.build_forecast(spot, parse_swell(sea), parse_wind(air), 1, NOW).hours[0]
    assert (first.swell.height_m, first.swell.period_s, first.swell.from_deg, first.swell_power_kw_m) == (None, None, None, None)
    assert first.rating is None and first.wind.gust_kmh is None
    assert first.waves.height_m is not None and first.wind.speed_kmh is not None  # the others are kept


def test_one_impossible_hour_leaves_the_others() -> None:
    heights = [*SWELL["hourly"]["wave_height"]]
    heights[3] = -9999.0
    read = parse_swell({**SWELL, "hourly": {**SWELL["hourly"], "wave_height": heights}})
    whole = parse_swell(SWELL)
    assert read["wave_height"][3] is None
    assert read["wave_height"][:3] + read["wave_height"][4:] == whole["wave_height"][:3] + whole["wave_height"][4:]


def test_a_swell_or_a_wind_in_another_unit_is_not_read() -> None:
    read = parse_swell({**SWELL, "hourly_units": {**SWELL["hourly_units"], "swell_wave_height": "ft"}})
    assert not any(h is not None for h in read["swell_wave_height"]) and any(h is not None for h in read["wave_height"])
    with pytest.raises(ValueError, match="no wind"):
        parse_wind({**WIND, "hourly_units": {**WIND["hourly_units"], "wind_speed_10m": "kn"}})


def test_the_forecast_of_hossegor(spot_file: dict[str, Any]) -> None:
    spot = surf.find_spot("hossegor-plage-centrale")
    forecast = surf.build_forecast(spot, parse_swell(SWELL), parse_wind(WIND), 3, NOW)
    assert len(forecast.hours) == 72
    first = forecast.hours[0]
    assert first.time_utc == FIRST_HOUR + 10 * 3600
    index = 10
    assert first.swell.height_m == SWELL["hourly"]["swell_wave_height"][index]
    assert first.swell.from_deg == SWELL["hourly"]["swell_wave_direction"][index]
    assert first.wind.speed_kmh == WIND["hourly"]["wind_speed_10m"][index]
    assert first.swell_angle_deg == round(surf.angle_between(first.swell.from_deg or 0, 280))
    assert first.wind.relative == surf.wind_relative(first.wind.from_deg, 280)
    # Daylight: between the sunrise and the sunset of the day, as Open-Meteo gave them.
    sunrise, sunset = WIND["daily"]["sunrise"][0], WIND["daily"]["sunset"][0]
    for hour in forecast.hours[:14]:
        assert hour.daylight is (sunrise <= hour.time_utc < sunset)
    # The tide is computed at the spot (EOT20): a range of a few metres on the Basque coast, rising then falling.
    tides_here = [h.tide for h in forecast.hours if h.tide is not None]
    assert len(tides_here) == 72
    heights = [t.height_m for t in tides_here]
    # The trend is that of the start of the hour, until the turn said beside it, which is the one of the tide of the spot.
    turns = {e.time_utc: e.kind for e in tides.tides_at(forecast.spot.lat, forecast.spot.lon, forecast.hours[0].time_utc, 4.0, 60, NOW).extremes}
    for hour in forecast.hours:
        assert hour.tide is not None and hour.tide.turns_utc is not None and 0 <= hour.tide.turns_utc - hour.time_utc < 8 * 3600
        assert turns[hour.tide.turns_utc] == ("high" if hour.tide.trend == "rising" else "low")
    assert any(h.tide is not None and h.tide.turns_utc is not None and h.tide.turns_utc < h.time_utc + 3600 for h in forecast.hours)
    assert 1.0 < max(heights) - min(heights) < 5.0
    assert {t.trend for t in tides_here} == {"rising", "falling"} and {t.stage for t in tides_here} == {"low", "mid", "high"}
    # The best slot is a daylight hour of the next 72 with no better one before it.
    slot = forecast.best_slot
    assert slot is not None
    chosen = next(h for h in forecast.hours if h.time_utc == slot.time_utc)
    assert chosen.daylight is True and chosen.rating is not None
    share = chosen.rating.points / chosen.rating.out_of
    for hour in forecast.hours:
        if hour.daylight and hour.rating and hour.rating.out_of >= 6:
            assert hour.rating.points / hour.rating.out_of <= share
            if hour.time_utc < slot.time_utc:
                assert hour.rating.points / hour.rating.out_of < share
    # Every block is credited, and what is ours is named.
    assert CREDITS["copernicus_mfwam"].text in forecast.attribution and CREDITS["osm_spots"].text in forecast.attribution
    assert CREDITS["fes2022b"].text in forecast.attribution and CREDITS["open_meteo"].text in forecast.attribution
    assert "hours.rating" in forecast.derived and "best_slot" in forecast.derived and "windows" in forecast.derived
    assert "hours.secondary_swell_power_kw_m" in forecast.derived and "hours.secondary_swell_angle_deg" in forecast.derived
    assert forecast.swell_cell == {"lat": 43.625, "lon": pytest.approx(-1.4583282)}
    assert "Not for safety" in forecast.disclaimer
    # Secondary swell power and angle are computed when the secondary swell is present.
    with_secondary = [h for h in forecast.hours if h.secondary_swell.height_m is not None and h.secondary_swell.period_s is not None]
    assert with_secondary
    for hour in with_secondary:
        assert hour.secondary_swell_power_kw_m == surf.swell_power_kw_m(hour.secondary_swell.height_m, hour.secondary_swell.period_s)
        if hour.secondary_swell.from_deg is not None:
            assert hour.secondary_swell_angle_deg == round(surf.angle_between(hour.secondary_swell.from_deg, spot.facing_deg))
    # Contiguous daylight session windows where the rating reaches at least half of what could be scored.
    assert forecast.windows
    by_time = {h.time_utc: h for h in forecast.hours}
    for w in forecast.windows:
        assert w.end_utc - w.start_utc == (w.hours - 1) * 3600
        assert w.start_utc <= w.best_time_utc <= w.end_utc
        for step in range(w.hours):
            h = by_time[w.start_utc + step * 3600]
            assert h.daylight is True and h.rating is not None and h.rating.out_of >= 6
            assert h.rating.points / h.rating.out_of >= 0.5
        best_h = by_time[w.best_time_utc]
        assert best_h.rating is not None and (w.points, w.out_of) == (best_h.rating.points, best_h.rating.out_of)


def test_without_the_wind_the_forecast_says_it_does_not_know(spot_file: dict[str, Any]) -> None:
    spot = surf.find_spot("hossegor-plage-centrale")
    forecast = surf.build_forecast(spot, parse_swell(SWELL), None, 1, NOW)
    assert len(forecast.hours) == 24
    assert all(h.wind.speed_kmh is None and h.wind.relative is None and h.daylight is None for h in forecast.hours)
    assert all(h.rating is not None and "wind" in h.rating.unknown for h in forecast.hours)
    assert forecast.best_slot is None and forecast.windows == []  # daylight unknown: no slot or window is offered


@pytest.mark.parametrize(("name", "index"), [("hossegor", 0), ("three-spots", 0), ("three-spots", 1), ("three-spots", 2)])
def test_an_hour_has_the_wind_and_the_gust_the_point_gives_it(spot_file: dict[str, Any], name: str, index: int) -> None:
    """The same answer of Open-Meteo read by the surf and by the hours of ``/v1/point`` (ADR 0080): the same hour has the same wind and
    the same gust. The surf used to show the gust of the hour before, up to 11.5 km/h away on these answers."""
    answers = [json.loads((FIXTURES / f"{kind}-{name}.json").read_text(encoding="utf-8")) for kind in ("mfwam", "wind")]
    swell, wind = (answer[index] if isinstance(answer, list) else answer for answer in answers)
    times = [datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M") for t in wind["hourly"]["time"]]
    as_point = {"utc_offset_seconds": 0, "hourly": {**wind["hourly"], "time": times, "temperature_2m": [10.0] * len(times)}}
    of_point = {h.time_utc: h for h in OpenMeteoCollector.parse_hourly(as_point)["hourly_all"]}
    read = parse_wind(wind)
    hours = surf.build_forecast(surf.find_spot("hossegor-plage-centrale"), parse_swell(swell), read, 7, read["times"][0]).hours
    assert len(hours) == 168
    compared = [h for h in hours if h.time_utc in of_point]
    assert len(compared) >= 72 and sum(h.wind.gust_kmh is not None for h in compared) >= 71
    assert [(h.time_utc, h.wind.speed_kmh, h.wind.gust_kmh) for h in compared] == [
        (h.time_utc, of_point[h.time_utc].wind_kmh, of_point[h.time_utc].wind_gust_kmh) for h in compared
    ]
    # The answer stops at the start of its last hour: the gust of that hour is not in it.
    assert hours[-1].wind.speed_kmh is not None and hours[-1].wind.gust_kmh is None


# ------------------------------------------------------------------------------------------------------------- the routes


def test_the_spots_route(client: TestClient) -> None:
    body = client.get("/v1/surf/spots").json()
    assert body["count"] == 1 and body["licence"] == "ODbL-1.0"
    assert body["spots"][0]["facing_deg"] == 280 and body["spots"][0]["bottom"] is None
    assert body["attribution"] == CREDITS["osm_spots"].text


def test_the_forecast_route(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aggregator.surf, "fetch_swell", AsyncMock(return_value=(parse_swell(SWELL), False)))
    monkeypatch.setattr(aggregator.surf, "fetch_wind", AsyncMock(return_value=(parse_wind(WIND), True)))
    response = client.get("/v1/surf/spots/hossegor-plage-centrale", params={"days": 2})
    assert response.status_code == 200
    body = response.json()
    assert len(body["hours"]) == 48 and body["stale"] is True and body["days"] == 2
    assert body["rules"]["wind"].startswith("under 10 km/h: 2")
    assert response.headers["cache-control"] == "public, max-age=600"
    assert body["windows"] and body["hours"][0]["secondary_swell_power_kw_m"] is not None
    # Optional tide and swell direction preferences score the tide and the swell direction against what was asked.
    custom = client.get(
        "/v1/surf/spots/hossegor-plage-centrale",
        params={"days": 1, "best_tide": "mid", "best_swell_from_deg": 110},
    )
    assert custom.status_code == 200
    custom_first = custom.json()["hours"][0]
    assert custom_first["rating"]["out_of"] == 10 and "tide" not in custom_first["rating"]["unknown"]
    by_name = {c["name"]: c for c in custom_first["rating"]["criteria"]}
    assert by_name["swell_direction"]["points"] == 0  # 293 deg vs 110 deg is ~180 deg off
    assert client.get("/v1/surf/spots/hossegor-plage-centrale", params={"best_tide": "spring"}).status_code == 422
    assert client.get("/v1/surf/spots/hossegor-plage-centrale", params={"best_swell_from_deg": 360}).status_code == 422
    assert client.get("/v1/surf/spots/nowhere").status_code == 404
    assert client.get("/v1/surf/spots/hossegor-plage-centrale", params={"days": 8}).status_code == 422
    monkeypatch.setattr(aggregator.surf, "fetch_swell", AsyncMock(side_effect=RuntimeError("down")))
    answer = client.get("/v1/surf/spots/hossegor-plage-centrale")
    assert answer.status_code == 503 and "no answer" in answer.json()["detail"]


def test_the_bundled_spot_file_is_sound() -> None:
    data = json.loads(surf.SPOTS_FILE.read_text(encoding="utf-8"))
    assert data["licence"] == "ODbL-1.0 / Licence Ouverte 2.0"
    assert "© OpenStreetMap contributors" in data["attribution"]
    assert "GIP Littoral" in data["attribution"] and "HOM_GEOL_NATURES_FOND_50" in data["attribution"]
    ids = [s["id"] for s in data["spots"]]
    assert len(ids) == len(set(ids)) >= 150
    bottoms = 0
    for spot in data["spots"]:
        assert 43.3 <= spot["lat"] <= 51.2 and -5.3 <= spot["lon"] <= 2.7, spot["id"]
        assert 0 <= spot["facing_deg"] < 360
        assert spot["open_water_sectors"] and 0 < spot["open_water_width_deg"] <= 360, spot["id"]
        for a, b in spot["open_water_sectors"]:
            assert 0 <= a < 360 and 0 <= b < 360
        assert spot["evidence"] and all(e["kind"] in ("spot", "school", "beach") for e in spot["evidence"])
        assert spot["bottom"] in (None, "sand", "rock", "gravel", "mixed", "mud")
        if spot["bottom"] is not None:
            bottoms += 1
        # Nothing no open source gives: unknown until someone gives it with a source.
        assert spot["best_tide"] is None and spot["best_swell_from_deg"] is None
        # A corrected name keeps OpenStreetMap's beside it.
        assert spot["osm_name"] is None or spot["osm_name"] != spot["name"]
    assert bottoms >= len(data["spots"]) // 2


def test_the_bundled_spots_route_credits_all_sources_and_keeps_calibration_ids() -> None:
    surf.spot_file.cache_clear()
    try:
        listed = surf.spots()
    finally:
        surf.spot_file.cache_clear()
    assert listed.count >= 150
    assert listed.attribution == surf.credit_text(*surf.SURF_SPOTS)
    by_id = {spot.id: spot for spot in listed.spots}
    cal = json.loads((Path(__file__).resolve().parents[1] / "app" / "data" / "surf-calibration.json").read_text(encoding="utf-8"))
    assert set(entry["spot_id"] for entry in cal["pairs"]) <= set(by_id)
    rochebonne = by_id["saint-malo-plage-de-rochebonne"]
    assert rochebonne.open_water_sectors and rochebonne.open_water_width_deg and rochebonne.open_water_width_deg < 120


def test_is_swell_sheltered_and_forecast_flag(spot_file: dict[str, Any]) -> None:
    assert surf.is_swell_sheltered(None, [[265, 275], [285, 0]]) is None
    assert surf.is_swell_sheltered(290, None) is None
    assert surf.is_swell_sheltered(290, []) is True
    sectors = [[265, 275], [285, 0]]
    assert surf.is_swell_sheltered(290, sectors) is False
    assert surf.is_swell_sheltered(0, sectors) is False
    assert surf.is_swell_sheltered(270, sectors) is False
    assert surf.is_swell_sheltered(280, sectors) is True  # island shadow between two sectors
    assert surf.is_swell_sheltered(90, sectors) is True

    base = surf.find_spot("hossegor-plage-centrale")
    # SWELL hour 0 has primary swell from 294 deg: inside [[280, 340]] (exposed), outside [[200, 280]] (sheltered).
    exposed = surf.build_forecast(base.model_copy(update={"open_water_sectors": [[280, 340]]}), parse_swell(SWELL), parse_wind(WIND), 1, NOW)
    sheltered = surf.build_forecast(base.model_copy(update={"open_water_sectors": [[200, 280]]}), parse_swell(SWELL), parse_wind(WIND), 1, NOW)
    assert "hours.swell_sheltered" in exposed.derived
    assert exposed.hours[0].swell_sheltered is False
    assert sheltered.hours[0].swell_sheltered is True


# ------------------------------------------------------------------------------------------------------------- corrected names


def test_a_name_openstreetmap_misspells_is_corrected_by_the_table_only() -> None:
    corrections = build_spots.load_corrections()
    spots = {s["osm"]: s for s in surf.spot_file()["spots"]}
    for osm, fix in corrections.items():
        assert fix["evidence"] and fix["name"] != fix["osm_name"]
        assert spots[osm]["name"] == fix["name"] and spots[osm]["osm_name"] == fix["osm_name"]
    marbella = spots["way/249245278"]
    assert (marbella["id"], marbella["name"]) == ("biarritz-plage-de-la-marbella", "Plage de la Marbella")
    assert build_spots.corrected("Plage de la Marbellla", "way/249245278", corrections) == (
        "Plage de la Marbella",
        "Plage de la Marbellla",
    )
    # OpenStreetMap fixed or renamed it: its own name wins, the correction is not applied.
    assert build_spots.corrected("Plage de Marbella", "way/249245278", corrections) == ("Plage de Marbella", None)
    assert build_spots.corrected("Plage Centrale", "way/1", corrections) == ("Plage Centrale", None)
    assert surf.find_spot("biarritz-plage-de-la-marbella").osm_name == "Plage de la Marbellla"


# ------------------------------------------------------------------------------------------------------------- every spot at once

BULK_SWELL = json.loads((FIXTURES / "mfwam-three-spots.json").read_text(encoding="utf-8"))
BULK_WIND = json.loads((FIXTURES / "wind-three-spots.json").read_text(encoding="utf-8"))
THREE = ("lacanau-ocean-plage-centrale", "soorts-hossegor-plage-sud-point-d-or", "biarritz-plage-de-la-marbella")
BULK_HOUR = 1793232000 + 9 * 3600  # 2026-10-29 09:00 UTC
BULK_NOW = BULK_HOUR + 300  # when the answers were recorded


@pytest.fixture
def three_spots(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """The three spots of the recorded answers, as the bundled file gives them (north to south, as asked)."""
    bundled = json.loads(surf.SPOTS_FILE.read_text(encoding="utf-8"))
    data = {**bundled, "spots": [s for s in bundled["spots"] if s["id"] in THREE]}
    monkeypatch.setattr(surf, "spot_file", lambda: data)
    monkeypatch.setattr(surf, "_overview_memo", None)
    return data


def bulk_parsed() -> tuple[dict[str, Any], dict[str, Any]]:
    swell = {spot: parse_swell(item) for spot, item in zip(THREE, items_of(BULK_SWELL, 3), strict=True) if item is not None}
    wind = {spot: parse_wind(item) for spot, item in zip(THREE, items_of(BULK_WIND, 3), strict=True) if item is not None}
    return swell, wind


def bulk_or_one(request: httpx.Request) -> httpx.Response:
    """The recorded answers: the three spots when three are asked, Hossegor's when one is."""
    marine = "marine" in request.url.host
    if "," in request.url.params["latitude"]:
        return httpx.Response(200, json=BULK_SWELL if marine else BULK_WIND)
    return httpx.Response(200, json=SWELL if marine else WIND)


def test_a_multi_location_answer_is_read_in_the_order_asked() -> None:
    items = items_of(BULK_SWELL, 3)
    assert [i["latitude"] for i in items if i is not None] == [45.041664, 43.625, 43.458336]
    # By ``location_id`` (absent on the first one), not by the place in the list.
    reordered = items_of(list(reversed(BULK_SWELL)), 3)
    assert [i["latitude"] for i in reordered if i is not None] == [45.041664, 43.625, 43.458336]
    assert items_of(SWELL, 1)[0] is SWELL  # one location: an object, not a list
    assert items_of(BULK_SWELL[:2], 3)[2] is None  # a location the answer lacks stays unknown


@pytest.mark.asyncio
async def test_every_spot_is_asked_in_one_request_and_a_spot_reads_it(three_spots: dict[str, Any], sim_clock: SimClock) -> None:
    provider = Provider(answer=bulk_or_one, latency_ticks=0)
    collector = SurfForecastCollector(http_client=provider.client())
    points = tuple((s["id"], s["lat"], s["lon"]) for s in three_spots["spots"])
    swell, stale = await collector.fetch_all("swell", points)
    wind, _ = await collector.fetch_all("wind", points)
    assert set(swell) == set(wind) == set(THREE) and not stale and provider.count == 2
    query = dict(provider.requests[0].url.params)
    assert query["latitude"].count(",") == 2 and query["models"] == MARINE_MODEL
    assert collector.call_weight(query) == 3.0  # Open-Meteo weighs one call per location
    assert swell[THREE[1]]["model_lat"] == 43.625 and wind[THREE[2]]["wind_speed_10m"][0] is not None
    # A spot's own forecast is read from them: nothing more is asked...
    hossegor = three_spots["spots"][1]
    assert (await collector.fetch_swell(hossegor["id"], hossegor["lat"], hossegor["lon"]))[0] is swell[THREE[1]]
    assert (await collector.fetch_wind(hossegor["id"], hossegor["lat"], hossegor["lon"]))[0] is wind[THREE[1]]
    assert provider.count == 2
    # ...until that wind is an hour old: the spot asks its own; the swell stays shared for 3 hours.
    sim_clock.advance(3601)
    await collector.fetch_swell(hossegor["id"], hossegor["lat"], hossegor["lon"])
    await collector.fetch_wind(hossegor["id"], hossegor["lat"], hossegor["lon"])
    assert provider.count == 3 and "marine" not in provider.requests[-1].url.host
    assert collector.OVERVIEW_WIND_TTL_SECONDS == collector.SWELL_TTL_SECONDS == 3 * 3600


@pytest.mark.asyncio
async def test_a_spot_the_answer_cannot_read_is_left_out_and_none_raises(three_spots: dict[str, Any]) -> None:
    blank = json.loads(json.dumps(BULK_SWELL))
    for name in ("swell_wave_height", "wave_height"):
        blank[0]["hourly"][name] = [None] * len(blank[0]["hourly"]["time"])
    provider = Provider(answer=lambda r: httpx.Response(200, json=blank), latency_ticks=0)
    points = tuple((s["id"], s["lat"], s["lon"]) for s in three_spots["spots"])
    swell, _ = await SurfForecastCollector(http_client=provider.client()).fetch_all("swell", points)
    assert set(swell) == set(THREE[1:])
    nothing = Provider(answer=lambda r: httpx.Response(200, json=[{"hourly": {"time": [1]}}]), latency_ticks=0)
    with pytest.raises(CollectorUnavailableError, match="no spot that could be read"):
        await SurfForecastCollector(http_client=nothing.client()).fetch_all("swell", points)


def test_the_overview_says_what_the_page_of_each_spot_says(three_spots: dict[str, Any]) -> None:
    swell, wind = bulk_parsed()
    overview = surf.build_overview(swell, wind, BULK_NOW)
    assert overview.count == 3 and [s.id for s in overview.spots] == list(THREE)
    assert overview.spots[2].name == "Plage de la Marbella" and overview.rules == surf.RULES
    for entry in overview.spots:
        page = surf.build_forecast(surf.find_spot(entry.id), swell[entry.id], wind[entry.id], 3, BULK_NOW)
        first = page.hours[0]
        assert entry.now is not None and entry.now.time_utc == first.time_utc == BULK_HOUR
        assert (entry.now.swell, entry.now.wind, entry.now.tide) == (first.swell, first.wind, first.tide)
        assert entry.now.daylight == first.daylight
        assert first.rating is not None and entry.now.rating is not None
        assert (entry.now.rating.points, entry.now.rating.out_of, entry.now.rating.unknown) == (
            first.rating.points,
            first.rating.out_of,
            first.rating.unknown,
        )
        assert page.best_slot is not None and entry.best_slot is not None
        assert (entry.best_slot.time_utc, entry.best_slot.points, entry.best_slot.out_of) == (
            page.best_slot.time_utc,
            page.best_slot.rating.points,
            page.best_slot.rating.out_of,
        )
    # Without the wind, the wind is unknown and the rating says so; no daylight is known, so no best slot.
    blind = surf.build_overview(swell, None, BULK_NOW).spots[0]
    assert blind.now is not None and blind.now.wind.speed_kmh is None and blind.now.rating is not None
    assert "wind" in blind.now.rating.unknown and blind.best_slot is None
    # A spot the wave model gave nothing for is listed, with nothing made up.
    partial = surf.build_overview({k: v for k, v in swell.items() if k != THREE[0]}, wind, BULK_NOW)
    assert partial.count == 3 and partial.spots[0].now is None and partial.spots[0].best_slot is None


def test_the_overview_route(three_spots: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    swell, wind = bulk_parsed()
    asked: list[tuple[str, tuple[str, ...]]] = []

    async def fetch_all(kind: str, points: tuple[tuple[str, float, float], ...]) -> tuple[dict[str, Any], bool]:
        asked.append((kind, tuple(p[0] for p in points)))
        return (swell, False) if kind == "swell" else (wind, True)

    builds: list[float] = []
    build = surf.build_overview

    def counted(*args: Any) -> Any:
        builds.append(args[2])
        return build(*args)

    monkeypatch.setattr(clock, "_wall", lambda: float(BULK_NOW))
    monkeypatch.setattr(aggregator.surf, "fetch_all", fetch_all)
    monkeypatch.setattr(surf, "build_overview", counted)
    client = TestClient(app)
    response = client.get("/v1/surf/overview")
    assert response.status_code == 200 and response.headers["cache-control"] == "public, max-age=600"
    body = response.json()
    assert body["count"] == 3 and body["stale"] is True and set(asked) == {("swell", THREE), ("wind", THREE)}
    assert body["spots"][1]["now"]["rating"]["out_of"] == 8 and body["spots"][1]["best_slot"]["points"] >= 0
    assert "spots.now.rating" in body["derived"] and body["disclaimer"].startswith("Not for safety")
    assert body["attribution"] == surf.credit_text(*surf.SURF)
    # The same answers in the same hour: worked out once.
    assert client.get("/v1/surf/overview").json() == body and len(builds) == 1

    async def down(kind: str, points: Any) -> Any:
        raise RuntimeError("down")

    monkeypatch.setattr(aggregator.surf, "fetch_all", down)
    failed = client.get("/v1/surf/overview")
    assert failed.status_code == 503 and "no answer" in failed.json()["detail"]
