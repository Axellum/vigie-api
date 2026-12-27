"""Today's warmest hour against yesterday's, 8:00 to 20:00, and the hours of both days (``compared_with_yesterday`` of ``/v1/point``, ADR 0141)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.collectors.meteofrance_weather import HOURLY_ASKED_HOURS, MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.collectors.yesterday import ASKED_PAST_HOURS, compared_with_yesterday, with_day_temps
from app.models.schemas import DeviceType, HourlyWeatherPoint
from tests.helpers import Provider, SimClock, make_service
from tests.test_meteofrance_weather import VANNES, gateway_daily, gateway_now
from tests.test_named_models import AMSTERDAM
from tests.test_point_hourly import BASE_UTC, _local_iso, _open_meteo_hourly_payload, _open_meteo_router

H = 3600
OFFSET = 3600
MIDNIGHT = (BASE_UTC + OFFSET) // 86400 * 86400 - OFFSET  # of today, at the place


def _temps(yesterday: float, today: float, evening: float = 0.0) -> dict[int, float]:
    """0 deg C, but 15:00 of each day, and 22:00 of yesterday."""
    out = {MIDNIGHT + h * H: 0.0 for h in range(-24, 48)}
    out[MIDNIGHT - 9 * H], out[MIDNIGHT + 15 * H], out[MIDNIGHT - 2 * H] = yesterday, today, evening
    return out


def _bundle(temps: dict[int, float], offset: Optional[int] = OFFSET) -> dict[str, Any]:
    return {"utc_offset_s": offset, "day_temps": sorted(temps.items())}


@pytest.mark.parametrize(
    ("yesterday", "today", "difference", "notable"),
    [(11.2, 14.1, 2.9, True), (14.1, 8.0, -6.1, True), (11.2, 13.7, 2.5, True), (13.7, 11.2, -2.5, True), (11.0, 13.4, 2.4, False), (13.4, 11.0, -2.4, False), (12.0, 12.0, 0.0, False)],
)
def test_the_warmest_hours_are_compared(yesterday: float, today: float, difference: float, notable: bool) -> None:
    told = compared_with_yesterday(_bundle(_temps(yesterday, today)), MIDNIGHT + 7 * H)
    assert told is not None
    assert (told.yesterday_max_c, told.today_max_c, told.difference_c, told.notable) == (yesterday, today, difference, notable)
    assert told.until_utc == MIDNIGHT + 20 * H and told.date == _local_iso(MIDNIGHT, OFFSET)[:10]


def test_a_mild_evening_is_not_the_day_it_ends() -> None:
    told = compared_with_yesterday(_bundle(_temps(11.0, 14.0, evening=14.0)), MIDNIGHT + 7 * H)
    assert told is not None and told.yesterday_max_c == 11.0 and told.notable


@pytest.mark.parametrize("hour", [0, 7, 14, 19.99, 20, 23.99])
def test_it_says_the_same_until_midnight_and_when_to_stop_announcing_it(hour: float) -> None:
    told = compared_with_yesterday(_bundle(_temps(11.0, 15.0)), MIDNIGHT + hour * H)
    assert told is not None and told.difference_c == 4.0 and told.until_utc == MIDNIGHT + 20 * H


def test_the_24_hours_of_each_day_are_given_and_one_that_is_unknown_at_night_is_null() -> None:
    temps = _temps(11.0, 15.0, evening=9.0)
    del temps[MIDNIGHT + 23 * H], temps[MIDNIGHT - 24 * H]
    told = compared_with_yesterday(_bundle(temps), MIDNIGHT + 7 * H)
    assert told is not None and len(told.today_hours_c) == len(told.yesterday_hours_c) == 24
    assert (told.today_hours_c[0], told.today_hours_c[15], told.today_hours_c[23]) == (0.0, 15.0, None)
    assert (told.yesterday_hours_c[0], told.yesterday_hours_c[15], told.yesterday_hours_c[22]) == (None, 11.0, 9.0)


def test_nothing_is_told_when_an_hour_compared_or_the_time_zone_is_unknown() -> None:
    temps = _temps(11.0, 15.0)
    for lost in (-16, -4, 8, 20):  # the first and the last hour of each day
        assert compared_with_yesterday(_bundle({t: c for t, c in temps.items() if t != MIDNIGHT + lost * H}), MIDNIGHT) is None
    assert compared_with_yesterday(_bundle(temps, offset=None), MIDNIGHT) is None
    assert compared_with_yesterday({"utc_offset_s": OFFSET}, MIDNIGHT) is None
    assert compared_with_yesterday(None, MIDNIGHT) is None


def test_the_hours_asked_for_it_change_no_other_series() -> None:
    points = [HourlyWeatherPoint(time_utc=BASE_UTC + h * H, temp_c=float(h)) for h in range(-ASKED_PAST_HOURS, 72)]
    out = with_day_temps({"hourly_all": points, "elevation_m": 5.0}, BASE_UTC + 1800, 24)
    assert [p.time_utc for p in out["hourly_all"]] == [BASE_UTC + h * H for h in range(-24, 72)]
    assert out["day_temps"][0] == (BASE_UTC - 48 * H, -48.0) and out["day_temps"][-1] == (BASE_UTC + 29 * H, 29.0)
    assert out["elevation_m"] == 5.0
    old = with_day_temps({"hourly_all": points}, BASE_UTC + 1000 * H, 24)  # not an answer of now
    assert old["hourly_all"] == points and old["day_temps"] == []


def _payload(now_utc: int, past: int, ahead: int, yesterday: float, today: float) -> dict[str, Any]:
    payload = _open_meteo_hourly_payload(base_utc=now_utc, past_hours=past, forecast_hours=ahead, offset_s=OFFSET)
    warm = _temps(yesterday, today)
    payload["hourly"]["temperature_2m"] = [warm.get(now_utc + (i - past) * H, 0.0) for i in range(past + ahead)]
    return payload


def _service(tmp_path: Path, gateway_up: bool) -> tuple[Any, Provider, Provider]:
    french = {**gateway_daily(), "hourly": _payload(BASE_UTC, ASKED_PAST_HOURS, HOURLY_ASKED_HOURS, 8.0, 14.0)["hourly"]}

    def gateway_answer(request: httpx.Request) -> httpx.Response:
        if not gateway_up:
            return httpx.Response(503)
        return httpx.Response(200, json=gateway_now() if "current" in request.url.params else french)

    gateway = Provider(answer=gateway_answer)
    public = _open_meteo_router(_payload(BASE_UTC, ASKED_PAST_HOURS, 336, 9.0, 4.0))
    service = make_service(
        tmp_path / "yesterday.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    return service, gateway, public


@pytest.mark.parametrize(("gateway_up", "days"), [(True, (8.0, 14.0)), (False, (9.0, 4.0))])
async def test_a_point_compares_two_days_of_the_source_that_gives_its_hours(
    sim_clock: SimClock, tmp_path: Path, gateway_up: bool, days: tuple[float, float]
) -> None:
    service, gateway, public = _service(tmp_path, gateway_up)
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=False)
    told = point.compared_with_yesterday
    assert told is not None and (told.yesterday_max_c, told.today_max_c) == days
    assert None not in told.yesterday_hours_c + told.today_hours_c
    assert len(point.pressure_history) == 24 and point.hourly[0].time_utc == BASE_UTC and len(point.hourly) == 72
    assert "past_hours" in str(gateway.requests[0].url) + str(gateway.requests[-1].url)
    # Asked with the hours already asked for: the hourly part, and GFS's freezing level, which keeps its 24 hours.
    assert sorted(r.url.params["past_hours"] for r in public.with_param("past_hours")) == ["24", str(ASKED_PAST_HOURS)]


async def test_where_a_model_is_asked_by_its_name_both_days_are_its_own(sim_clock: SimClock, tmp_path: Path) -> None:
    """ICON-D2 in the Netherlands (its hours replace those of ``best_match``): never yesterday of the one and today of the other."""
    best, named = (_open_meteo_router(_payload(BASE_UTC, ASKED_PAST_HOURS, 336, *days)) for days in ((9.0, 4.0), (7.0, 13.0)))
    public = Provider(answer=lambda r: (named if r.url.params.get("models") == "icon_d2" else best).answer(r))
    service = make_service(tmp_path / "named.db", open_meteo=OpenMeteoCollector(http_client=public.client()))
    point = await service.build_point_response(*AMSTERDAM, device_type=DeviceType.WEB, compact=False)
    told = point.compared_with_yesterday
    assert told is not None and (told.yesterday_max_c, told.today_max_c) == (7.0, 13.0)


async def test_the_compact_answer_does_not_carry_it(sim_clock: SimClock, tmp_path: Path) -> None:
    service, _gateway, _public = _service(tmp_path, True)
    point = await service.build_point_response(*VANNES, device_type=DeviceType.WEB, compact=True)
    assert point.compared_with_yesterday is None and "compared_with_yesterday" not in point.model_dump()
