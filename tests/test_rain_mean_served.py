"""The rain of tomorrow to the fifth day in France told by several models (ADR 0125), off by default.

Zero network calls: the gateway and Open-Meteo are simulated with ``httpx.MockTransport``.
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.rain_chance import RAIN_CHANCE_MODEL
from app.collectors.rain_mean import SERVED_LATER, WORLD, enabled, parse_rain_mean, rain_mean_params, three_hours
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType
from app.services.aggregator import AggregatorService
from tests.helpers import Provider, SimClock, make_service

LYON, TURIN = (45.76, 4.84), (45.07, 7.69)  # Turin is in the box of the gateway, not in France
OFFSET = 7200  # October
NOW = int(SimClock.EPOCH)  # 2026-10-14, 19:46 in Lyon
MIDNIGHT = (NOW + OFFSET) // 86400 * 86400 - OFFSET
CREDIT = CREDITS["rain_of_several_models"].text
Rain = Callable[[int, int], float]  # (days after today, local hour the rain starts in) -> mm


def dry(_day: int, _hour: int) -> float:
    return 0.0


def label(t: int) -> str:
    return datetime.fromtimestamp(t + OFFSET, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M")


def date(day: int) -> str:
    return (datetime.fromtimestamp(MIDNIGHT + OFFSET, tz=timezone.utc) + timedelta(days=day)).date().isoformat()


def amounts(rain: Rain, labels: range) -> list[float]:
    """The amounts as Open-Meteo gives them: a label has the rain of the hour before it."""
    return [rain((t - 3600 - MIDNIGHT) // 86400, (t - 3600 - MIDNIGHT) % 86400 // 3600) for t in labels]


def codes(rain: list[float], dry_code: int = 2) -> list[int]:
    return [61 if mm else dry_code for mm in rain]


def block(rain: Rain, labels: range) -> dict[str, Any]:
    mm = amounts(rain, labels)
    return {
        "time": [label(t) for t in labels],
        "temperature_2m": [11.0] * len(mm),
        "precipitation": mm,
        "weather_code": codes(mm),
        "cloud_cover": [60] * len(mm),
    }


def days_of(rain: Rain, count: int, snow_on: Optional[int] = None) -> dict[str, Any]:
    # Open-Meteo adds the 24 labels of the day up: from 23:00 the day before to 23:00.
    totals = [round(rain(day - 1, 23) + sum(rain(day, hour) for hour in range(23)), 2) for day in range(count)]
    return {
        "time": [date(day) for day in range(count)],
        "weather_code": [61 if total else 2 for total in totals],
        "temperature_2m_max": [14.0] * count,
        "temperature_2m_min": [8.0] * count,
        "precipitation_sum": totals,
        "wind_speed_10m_max": [20.0] * count,
        "snowfall_sum": [2.0 if day == snow_on else 0.0 for day in range(count)],
    }


class World:
    """What each model says, and the two servers that give it."""

    def __init__(self, served: Rain = dry, best: Rain = dry, **others: Rain) -> None:
        self.served, self.best, self.others = served, best, others
        self.refuse_mean = False
        self.share: Optional[int] = 69  # of ECMWF's members with rain, at every hour
        self.snow_on: Optional[int] = None
        self.holes: set[tuple[str, int]] = set()  # (model, day)
        self.frozen: set[tuple[str, int, int]] = set()  # (model, day, hour)
        self.thunder: set[tuple[int, int]] = set()  # (day, hour) of the served models
        self.drizzle: set[tuple[int, int]] = set()  # (day, hour) of the served models: a code of drizzle, whatever the amount
        self.gateway = Provider(answer=self._gateway)
        self.open_meteo = Provider(answer=self._open_meteo)

    def _with_thunder(self, payload: dict[str, Any], labels: range, name: str = "weather_code") -> None:
        for i, t in enumerate(labels):
            hour = ((t - 3600 - MIDNIGHT) // 86400, (t - 3600 - MIDNIGHT) % 86400 // 3600)
            if hour in self.thunder:
                payload[name][i] = 95
            elif hour in self.drizzle:
                payload[name][i] = 51

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "current" in params:
            current = {"time": label(NOW), "temperature_2m": 11.0, "weather_code": 2, "precipitation": 0.0}
            return httpx.Response(200, json={"utc_offset_seconds": OFFSET, "current": current})
        hour = NOW // 3600 * 3600
        labels = range(hour - int(params["past_hours"]) * 3600, hour + int(params["forecast_hours"]) * 3600, 3600)
        hourly = block(self.served, labels)
        self._with_thunder(hourly, labels)
        return httpx.Response(200, json={"utc_offset_seconds": OFFSET, "daily": days_of(self.served, 4, self.snow_on), "hourly": hourly})

    def _open_meteo(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("models") == rain_mean_params(*LYON)["models"]:
            return httpx.Response(503) if self.refuse_mean else httpx.Response(200, json=self.mean_answer(int(params["forecast_days"])))
        if params.get("models") == RAIN_CHANCE_MODEL and self.share is not None:
            labels = range(MIDNIGHT, MIDNIGHT + 8 * 86400, 3600)
            hourly = {"time": [label(t) for t in labels], "precipitation_probability": [self.share] * len(labels)}
            daily = {"time": [date(day) for day in range(8)], "precipitation_probability_max": [self.share] * 8}
            return httpx.Response(200, json={"utc_offset_seconds": OFFSET, "hourly": hourly, "daily": daily})
        if "models" in params:
            return httpx.Response(503)
        if "past_hours" in params:
            hour = NOW // 3600 * 3600
            labels = range(hour - 24 * 3600, hour + 336 * 3600, 3600)
            hourly = block(self.best, labels)
            self._with_thunder(hourly, labels)
            return httpx.Response(200, json={"utc_offset_seconds": OFFSET, "hourly": hourly})
        if "daily" in params:
            labels = range(MIDNIGHT, MIDNIGHT + 10 * 86400, 3600)
            hourly = block(self.best, labels)
            self._with_thunder(hourly, labels)
            answer = {"utc_offset_seconds": OFFSET, "daily": days_of(self.best, 10, self.snow_on), "hourly": hourly}
            return httpx.Response(200, json=answer)
        return httpx.Response(200, json={"utc_offset_seconds": OFFSET, "current": {"time": label(NOW), "temperature_2m": 11.0}})

    def mean_answer(self, days: int = 8) -> dict[str, Any]:
        labels = range(MIDNIGHT, MIDNIGHT + days * 86400, 3600)
        hourly: dict[str, Any] = {"time": [label(t) for t in labels]}
        for model in (SERVED_LATER, *WORLD):
            mm: list[Optional[float]] = list(amounts(self.best if model == SERVED_LATER else self.others.get(model, dry), labels))
            snow = [0.0] * len(mm)
            for i, t in enumerate(labels):
                day, hour = (t - 3600 - MIDNIGHT) // 86400, (t - 3600 - MIDNIGHT) % 86400 // 3600
                if (model, day) in self.holes and hour == 13:
                    mm[i] = None
                if (model, day, hour) in self.frozen:
                    snow[i] = 0.7
            hourly[f"precipitation_{model}"] = mm
            hourly[f"snowfall_{model}"] = snow
            hourly[f"cloud_cover_{model}"] = [60] * len(mm)
            hourly[f"weather_code_{model}"] = codes([value or 0.0 for value in mm])
        self._with_thunder(hourly, labels, f"weather_code_{SERVED_LATER}")
        return {"utc_offset_seconds": OFFSET, "hourly": hourly}

    def mean_reads(self) -> int:
        return sum("ncep_gfs013" in request.url.params.get("models", "") for request in self.open_meteo.requests)

    def service(self, folder: Path) -> AggregatorService:
        return make_service(
            folder / f"{id(self)}.db",
            open_meteo=OpenMeteoCollector(http_client=self.open_meteo.client()),
            meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=self.gateway.client()),
        )


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "1")
    return sim_clock


async def point_of(world: World, folder: Path, place: tuple[float, float] = LYON, compact: bool = False) -> Any:
    return await world.service(folder).build_point_response(*place, device_type=DeviceType.WEB, compact=compact)


def hours_of(point: Any, day: int, series: str = "rain_hourly", values: str = "mm_per_step") -> list[Any]:
    part = getattr(point, series)
    first = (MIDNIGHT + day * 86400 - part.start_utc) // 3600
    return getattr(part, values)[first : first + 24]


def at(*wet: tuple[int, int, float]) -> Rain:
    """Rain in some hours: (day, hour, mm)."""
    return lambda day, hour: sum(mm for d, h, mm in wet if (d, h) == (day, hour))


# ------------------------------------------------------------------------------------------------ the rule for three hours


@pytest.mark.parametrize(
    ("served", "others", "expected"),
    [
        ([0.3, 0.0, 0.0], [[0, 0, 0]] * 3, [0.0, 0.0, 0.0]),  # a small rain only one model sees
        ([0.0, 0.0, 0.0], [[0, 0, 0]] * 3, None),  # dry for all
        ([0.0, 6.0, 1.0], [[0, 0, 0]] * 3, None),  # a strong one it alone sees: kept, with its amount
        ([0.1, 0.1, 0.0], [[0.6, 0.6, 0.6]] * 3, None),  # the others see more: the served amount stays
        ([0.0, 0.0, 0.0], [[0.0, 2.0, 0.4]] * 3, [0.0, 1.8, 0.0]),  # none in the served one: the mean, in its wet hour
        ([0.0, 0.0, 0.0], [[0.8, 4.0, 0.4]] * 3, [0.7, 3.2, 0.0]),  # the water of the driest hour goes to the two others
        ([0.0, 0.0, 0.0], [[0.2, 0.2, 0.2]] * 3, [0.2, 0.1, 0.2]),  # no hour stands out: shared, and nothing lost
        ([0.0, 0.1, 0.0], [[0.1, 0.1, 0.1]] * 3, [0.0, 0.0, 0.0]),  # under the threshold of the mean
    ],
)
def test_the_rain_of_three_hours(served: list[float], others: list[list[float]], expected: Optional[list[float]]) -> None:
    assert three_hours(served, [served, *others]) == expected


def test_the_three_hours_keep_the_water_of_the_mean() -> None:
    for a in range(0, 30, 3):
        for b in range(0, 30, 7):
            models = [[0.0, 0.0, 0.0], [a / 10, b / 10, 0.5], [0.3, a / 10, b / 10]]
            told = three_hours(models[0], models)
            mean = sum(map(sum, models)) / 3
            assert told is None or (min(told) >= 0 and sum(told) == pytest.approx(mean if mean >= 0.395 else 0.0, abs=0.0501))


# ------------------------------------------------------------------------------------------------ what is served

SMALL = at((1, 10, 0.3), (2, 4, 0.2))
STRONG = at((1, 16, 6.0), (0, 22, 0.3))


async def test_off_by_default_nothing_is_asked_nor_changed(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert not enabled({}) and not enabled({"VIGIE_RAIN_MEAN": "0"}) and enabled({"VIGIE_RAIN_MEAN": "1"})
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    world = World(served=SMALL)
    point = await point_of(world, tmp_path)
    assert world.mean_reads() == 0
    assert {request.url.params.get("forecast_hours") for request in world.gateway.requests} == {None, "98"}
    assert point.daily[1].rain_mm == 0.3 and hours_of(point, 1)[10] == 0.3 and CREDIT not in point.weather_attribution


async def test_a_small_rain_of_one_model_goes_a_strong_one_stays(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(served=lambda day, hour: SMALL(day, hour) + STRONG(day, hour))
    point = await point_of(world, tmp_path)
    rain = hours_of(point, 1)
    assert rain[10] == 0.0 and rain[16] == 6.0 and point.daily[1].rain_mm == 6.0 and point.daily[1].code == 61
    assert hours_of(point, 1, "code_hourly", "code")[10] == 2  # 60 % of clouds, no rain
    assert (point.daily[2].rain_mm, point.daily[2].code) == (0.0, 2)
    # Today is left alone, small rains and all.
    assert point.daily[0].rain_mm == 0.3 and any(hour.precipitation_mm == 0.3 for hour in point.hourly[:6])
    assert CREDIT in point.weather_attribution


async def test_a_rain_only_the_others_see_is_added_with_its_code(switched_on: SimClock, tmp_path: Path) -> None:
    seen = at((1, 7, 4.0))
    point = await point_of(World(ecmwf_ifs=seen, ncep_gfs013=seen, dwd_icon_eu=seen), tmp_path)
    assert hours_of(point, 1)[6:9] == [0.0, 3.0, 0.0] and point.daily[1].rain_mm == 3.0
    assert hours_of(point, 1, "code_hourly", "code")[6:9] == [2, 63, 2]
    assert point.daily[1].code == 2  # before 8:00: the hour says it, not the day (ADR 0127)
    hour = next(hour for hour in point.hourly if hour.time_utc == MIDNIGHT + 86400 + 7 * 3600)
    assert (hour.precipitation_mm, hour.weather_code) == (3.0, 63)


def patchy(seed: int) -> Rain:
    return lambda day, hour: round(((day * 24 + hour) * seed * 7919 % 97) / 60, 2) if (day * 24 + hour) * seed % 5 == 0 else 0.0


async def test_every_day_adds_up_to_its_hours_and_a_compact_answer_says_the_same(switched_on: SimClock, tmp_path: Path) -> None:
    def make() -> World:
        return World(served=patchy(3), best=patchy(7), ecmwf_ifs=patchy(11), ncep_gfs013=patchy(13), dwd_icon_eu=patchy(17))

    full, compact = await point_of(make(), tmp_path), await point_of(make(), tmp_path, compact=True)
    codes_of_rain = {51, 61, 63, 65}
    for day in range(1, 6):
        rain, codes_ = hours_of(full, day), hours_of(full, day, "code_hourly", "code")
        assert None not in rain and full.daily[day].rain_mm == pytest.approx(sum(rain), abs=0.0501), day
        assert [code in codes_of_rain for code in codes_] == [mm > 0 for mm in rain], day  # never a rain code on a dry hour, nor the reverse
        assert full.daily[day].code == max(codes_)
    assert [(day.date, day.rain_mm, day.code) for day in compact.daily] == [
        (day.date, day.rain_mm, day.code) for day in full.daily[: len(compact.daily)]
    ]
    for hour in full.medium_hourly or []:
        day, step = divmod((hour.time_utc - MIDNIGHT) // 3600, 24)
        if day <= 5:
            assert (hour.precipitation_mm, hour.weather_code) == (hours_of(full, day)[step], hours_of(full, day, "code_hourly", "code")[step])


async def test_the_days_after_the_fifth_and_everything_but_the_rain_stay(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def make() -> World:
        return World(served=patchy(3), best=patchy(7), ecmwf_ifs=patchy(11), ncep_gfs013=patchy(13), dwd_icon_eu=patchy(17))

    told = await point_of(make(), tmp_path)
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "0")
    before = await point_of(make(), tmp_path)
    assert told.daily != before.daily and told.daily[0] == before.daily[0] and told.daily[6:] == before.daily[6:]
    end = (MIDNIGHT + 6 * 86400 - told.rain_hourly.start_utc) // 3600
    tomorrow = (MIDNIGHT + 86400 - told.rain_hourly.start_utc) // 3600
    for series, values in (("rain_hourly", "mm_per_step"), ("code_hourly", "code")):
        a, b = getattr(getattr(told, series), values), getattr(getattr(before, series), values)
        assert len(a) == len(b) and a[:tomorrow] == b[:tomorrow] and a[end:] == b[end:] and a != b
    same = {"precipitation_mm": None, "weather_code": None}
    assert [hour.model_copy(update=same) for hour in told.hourly] == [hour.model_copy(update=same) for hour in before.hourly]
    day_same = {"rain_mm": None, "code": None, "night_rain": None}
    assert [day.model_copy(update=day_same) for day in told.daily] == [day.model_copy(update=day_same) for day in before.daily]
    assert (told.temp_hourly, told.sky_hourly, told.rain_nowcast, told.current) == (
        before.temp_hourly,
        before.sky_hourly,
        before.rain_nowcast,
        before.current,
    )


@pytest.mark.parametrize("small", [(2, 4, 0.3), (1, 10, 0.3), (5, 9, 0.3), None], ids=str)
@pytest.mark.parametrize("day", [1, 2, 3, 4])
async def test_a_rain_of_the_last_hour_is_counted_once_in_its_day(
    switched_on: SimClock, tmp_path: Path, day: int, small: Optional[tuple[int, int, float]]
) -> None:
    """The source counts it in the next day: neither lost nor counted twice, whichever of the two days changes."""
    late = at((day, 23, 6.0))
    seen = at((day, 23, 6.0), *([small] if small else []))
    point = await point_of(World(served=seen, best=seen, ecmwf_ifs=late, ncep_gfs013=late, dwd_icon_eu=late), tmp_path)
    assert [d.rain_mm for d in point.daily[1:6]] == [6.0 if n == day else 0.0 for n in range(1, 6)]
    assert {d.code for d in point.daily[1:6]} == {2}  # a rain of the night is not the weather of the day (ADR 0127)


async def test_a_day_that_is_not_judged_adds_up_too(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(served=at((1, 23, 6.0)))
    world.holes = {("dwd_icon_eu", 1), ("dwd_icon_eu", 2)}
    point = await point_of(world, tmp_path)
    assert [day.rain_mm for day in point.daily[1:4]] == [6.0, 0.0, 0.0]


async def test_the_third_day_is_that_of_four_models_with_meteo_france(switched_on: SimClock, tmp_path: Path) -> None:
    """0.4 mm of the mean of four is 1.6 mm of one; past the 72 hours the hours were ``best_match``'s."""
    world = World(served=at((3, 3, 1.6), (3, 22, 1.6), (2, 22, 1.5)), best=at((3, 22, 9.0)))
    point = await point_of(world, tmp_path)
    rain = hours_of(point, 3)
    assert (rain[3], rain[22], point.daily[3].rain_mm) == (1.6, 1.6, 3.2)
    assert point.daily[2].rain_mm == 0.0  # a mean of 0.375
    assert len(point.hourly) == 72


async def test_the_hours_told_by_the_quarter_are_left_alone_past_midnight(switched_on: SimClock, tmp_path: Path) -> None:
    """At 19:46, six hours go to 1:46: the first three hours of tomorrow stay, the next ones do not."""
    point = await point_of(World(served=at((1, 2, 0.3), (1, 4, 0.3))), tmp_path)
    assert (hours_of(point, 1)[2], hours_of(point, 1)[4], point.daily[1].rain_mm) == (0.3, 0.0, 0.3)


async def test_a_rain_taken_away_on_the_fifth_day_leaves_the_clouds_of_its_hour(switched_on: SimClock, tmp_path: Path) -> None:
    point = await point_of(World(best=at((4, 9, 0.3), (5, 9, 0.3))), tmp_path)
    for day in (4, 5):
        assert hours_of(point, day, "code_hourly", "code")[9] == 2 and point.daily[day].code == 2


async def test_a_drizzle_without_an_amount_is_not_told(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    world.drizzle = {(2, 14), (4, 14)}  # a day of the hours of Météo-France, a day of the later ones
    point = await point_of(world, tmp_path)
    for day in (2, 4):
        assert hours_of(point, day)[14] == 0.0 and hours_of(point, day, "code_hourly", "code")[14] == 2
        assert point.daily[day].code == 2


async def test_the_third_day_is_whole_just_after_midnight(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The days read before midnight are kept up to an hour: the last hour of what is then the third day must be in them."""
    late, both = at((4, 23, 6.0)), at((4, 23, 6.0), (4, 9, 0.3))
    service = World(served=both, best=both, ecmwf_ifs=late, ncep_gfs013=late, dwd_icon_eu=late).service(tmp_path)
    now = MIDNIGHT + 86400 - 600
    switched_on.advance(now - NOW)
    for later in (0, 1200, 2100, 600):  # 23:50, 0:10, 0:45, 0:55
        switched_on.advance(later)
        now += later
        monkeypatch.setattr(sys.modules[__name__], "NOW", now)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        assert {day.date: day.rain_mm for day in point.daily if day.date in (date(4), date(5))} == {date(4): 6.0, date(5): 0.0}


async def test_the_snow_of_the_cell_is_not_told_at_a_lower_altitude(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(best=at((4, 9, 3.0)), ecmwf_ifs=at((4, 9, 3.0)), ncep_gfs013=at((4, 9, 3.0)))
    plain = world.mean_answer

    def snowing(days: int = 8) -> dict[str, Any]:
        answer = plain(days)
        name = f"weather_code_{SERVED_LATER}"
        answer["hourly"][name] = [73 if code == 61 else code for code in answer["hourly"][name]]
        return answer

    monkeypatch.setattr(world, "mean_answer", snowing)
    point = await world.service(tmp_path).build_point_response(*LYON, device_type=DeviceType.WEB, compact=False, elevation_m=300)
    assert world.mean_reads() == 1
    assert hours_of(point, 4, "code_hourly", "code")[9] == 61 and point.daily[4].code == 61


async def test_a_later_day_with_snow_is_left_as_it_was(switched_on: SimClock, tmp_path: Path) -> None:
    """The hours the mean reads are those of the cell, not of the altitude asked: the total stays the source's, from 23:00 to 23:00."""
    world = World(best=at((3, 23, 1.0), (4, 9, 0.3), (5, 9, 0.3)))
    world.snow_on = 4
    point = await point_of(world, tmp_path)
    assert [point.daily[day].rain_mm for day in (4, 5)] == [1.3, 0.0]
    assert [hours_of(point, day)[9] for day in (4, 5)] == [0.3, 0.0]


async def test_the_sky_the_wind_and_the_temperature_do_not_change(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The hours read after the 72 of Météo-France are for the rain alone: ``best_match`` keeps telling the rest."""

    def other_weather(world: World) -> World:
        def answer(request: httpx.Request) -> httpx.Response:
            response = world._open_meteo(request)
            if "past_hours" not in request.url.params or response.status_code != 200:
                return response
            payload = response.json()
            count = len(payload["hourly"]["time"])
            payload["hourly"].update(cloud_cover=[10] * count, cloud_cover_low=[10] * count, temperature_2m=[5.0] * count, wind_speed_10m=[8.0] * count)
            return httpx.Response(200, json=payload)

        world.open_meteo = Provider(answer=answer)
        return world

    on = await point_of(other_weather(World()), tmp_path)
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "0")
    off = await point_of(other_weather(World()), tmp_path)
    assert on.temp_hourly is not None and {11.0, 5.0} <= set(on.temp_hourly.temp_c)
    for name in ("hourly", "medium_hourly", "temp_hourly", "sky_hourly"):
        assert getattr(on, name) == getattr(off, name), name


def test_the_clouds_are_those_of_the_start_of_the_hour() -> None:
    answer = World().mean_answer()
    times = answer["hourly"]["time"]
    answer["hourly"][f"cloud_cover_{SERVED_LATER}"] = [i % 101 for i in range(len(times))]
    forecast = parse_rain_mean(answer, 0.0)
    start = MIDNIGHT + (4 * 24 + 9) * 3600
    assert forecast is not None and forecast.clouds_of(range(start, start + 3600, 3600)) == [times.index(label(start)) % 101]


# ------------------------------------------------------------------------------------------------ what is left as it was


def without_mean(world: World) -> None:
    world.refuse_mean = True


def with_likely_rain(world: World) -> None:
    world.share = 70


def with_an_unknown_share(world: World) -> None:
    world.share = None


def without_a_model(world: World) -> None:
    world.holes = {("dwd_icon_eu", 1)}


def with_a_day_of_snow(world: World) -> None:
    world.snow_on = 1


def with_snow_in_a_model(world: World) -> None:
    world.frozen = {("ncep_gfs013", 1, 9)}


def with_thunder(world: World) -> None:
    world.thunder = {(1, 11)}


@pytest.mark.parametrize("change", [without_mean, with_likely_rain, with_an_unknown_share, without_a_model, with_a_day_of_snow, with_snow_in_a_model, with_thunder])
async def test_the_served_rain_stays_when_it_cannot_be_judged(
    switched_on: SimClock, tmp_path: Path, change: Callable[[World], None]
) -> None:
    world = World(served=SMALL)
    change(world)
    point = await point_of(world, tmp_path)
    assert world.mean_reads() == 1
    assert point.daily[1].rain_mm == 0.3 and hours_of(point, 1)[10] == 0.3
    if change is without_mean:
        assert CREDIT not in point.weather_attribution
    if change in (without_mean, with_likely_rain, with_an_unknown_share):
        assert point.daily[2].rain_mm == 0.2
    else:  # the other days are judged
        assert point.daily[2].rain_mm == 0.0


async def test_a_missing_model_leaves_the_later_days_to_best_match(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(best=at((4, 9, 0.3), (5, 9, 0.3)))
    world.holes = {("ncep_gfs013", 4), ("dwd_icon_eu", 5)}  # the DWD's model is not in the mean of these days
    point = await point_of(world, tmp_path)
    assert [point.daily[day].rain_mm for day in (4, 5)] == [0.3, 0.0]


async def test_a_place_out_of_france_keeps_its_rain(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(served=SMALL)
    point = await point_of(world, tmp_path, TURIN)
    assert point.daily[1].rain_mm == 0.3 and world.mean_reads() == 0


async def test_without_an_instance_of_our_own_it_stays_off(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The public API is never asked."""
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL", raising=False)
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "1")
    world = World(served=SMALL)
    point = await point_of(world, tmp_path)
    assert point.daily[1].rain_mm == 0.3 and world.mean_reads() == 0


async def test_one_read_an_hour_for_a_cell(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(served=SMALL)
    service = world.service(tmp_path)
    for _ in range(3):
        await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        await service.build_points_response([LYON], hours=72)
    assert world.mean_reads() == 1
    asked = next(request.url.params for request in world.open_meteo.requests if "ncep_gfs013" in request.url.params.get("models", ""))
    assert dict(asked) == rain_mean_params(45.75, 4.85)
    switched_on.advance(3601)
    await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
    assert world.mean_reads() == 2


@pytest.mark.parametrize(
    "spoil",
    [
        lambda answer: [],
        lambda answer: {**answer, "utc_offset_seconds": None},
        lambda answer: {**answer, "hourly": {"time": answer["hourly"]["time"]}},
        lambda answer: {**answer, "hourly": {**answer["hourly"], "time": answer["hourly"]["time"][:5] + answer["hourly"]["time"][6:]}},
    ],
    ids=["a list", "no offset", "no rain", "a missing hour"],
)
def test_an_answer_that_cannot_be_used_is_refused(spoil: Callable[[dict[str, Any]], Any]) -> None:
    good = World().mean_answer()
    assert parse_rain_mean(good, 0.0).of("ecmwf_ifs", range(MIDNIGHT, MIDNIGHT + 86400, 3600)) == [0.0] * 24
    with pytest.raises(ValueError):
        parse_rain_mean(spoil(good), 0.0)


@pytest.mark.parametrize("compact", [False, True])
async def test_the_code_of_every_day_is_that_of_its_daytime(switched_on: SimClock, tmp_path: Path, compact: bool) -> None:
    """A rain all the models see at 3:00, then the same at 13:00, for the days of the mean and those of Open-Meteo after them (ADR 0127)."""
    for hour, rainy in ((3, False), (13, True)):
        rain = at(*((day, hour, 4.0) for day in range(1, 9)))
        point = await point_of(World(served=rain, best=rain, **dict.fromkeys(WORLD, rain)), tmp_path, compact=compact)
        days = point.daily[1:9]
        assert days and all(day.rain_mm == 4.0 for day in days)
        assert {day.code >= 51 for day in days} == {rainy}


@pytest.mark.parametrize("mean", ["1", "0"])
async def test_a_day_said_dry_has_one_code_without_rain_in_every_answer(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mean: str
) -> None:
    """ADR 0127: 0.2 mm and less than one chance in two. Its code is that of its other hours, in the days of Météo-France and in the later ones."""
    monkeypatch.setenv("VIGIE_RAIN_MEAN", mean)
    seen = at(*((day, 14, 0.2) for day in (1, 2, 4, 7)))
    for share, expected in ((49, False), (50, True)):
        def make(share: int = share) -> World:
            world = World(served=seen, best=seen, ecmwf_ifs=seen, ncep_gfs013=seen, dwd_icon_eu=seen)
            world.share = share
            return world

        full, compact = await point_of(make(), tmp_path), await point_of(make(), tmp_path, compact=True)
        several = (await make().service(tmp_path).build_points_response([LYON], hours=72, days=14)).places[0]
        for day in (1, 2, 4, 7):
            told = [answer.daily[day] for answer in (full, compact, several) if len(answer.daily) > day]
            assert len({(d.date, d.rain_mm, d.rain_probability_pct, d.code) for d in told}) == 1 and told[0].rain_probability_pct == share
            assert told[0].rain_mm == 0.2 or mean == "1"  # the mean may take so little away
            assert (told[0].code >= 51) == (expected and told[0].rain_mm == 0.2)
            assert told[0].code >= 51 or told[0].code == 2


async def test_the_code_of_a_dry_day_follows_the_hours_the_mean_changes(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Nine small rains under an overcast sky go: the day is overcast as its hours, not nearly clear as the other ones were."""

    plain = block

    def drawn(rain: Rain, labels: range) -> dict[str, Any]:
        mm = amounts(rain, labels)
        return {**plain(rain, labels), "weather_code": [61 if x else 1 for x in mm], "cloud_cover": [100 if x else 30 for x in mm]}

    monkeypatch.setitem(globals(), "block", drawn)
    small = at(*((1, hour, 0.2) for hour in (8, 9, 10, 11, 13, 15, 16, 17, 18, 19)))
    others = at((1, 13, 1.0))
    world = World(served=small, best=small, ecmwf_ifs=others, ncep_gfs013=others, dwd_icon_eu=others)
    world.share = 40
    for compact in (False, True):
        day = (await point_of(world, tmp_path, compact=compact)).daily[1]
        assert day.rain_mm < 0.5 and day.code == 3
