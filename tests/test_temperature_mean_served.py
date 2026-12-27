"""The temperature of two of the next days in France as the mean of four models (ADR 0129), off by default.

Zero network calls: the gateway and Open-Meteo are simulated with ``httpx.MockTransport`` (``World`` of ``test_rain_mean_served.py``).
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.models.schemas import DeviceType
from app.services import temperature_mean as tm
from app.services.daily_minimum import FRENCH
from app.services.temperature_mean_served import (
    WORLD,
    days_of,
    enabled,
    parse_temperature_mean,
    temperature_mean_params,
)
from tests import test_rain_mean_served as rain
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, TURIN, date, hours_of, label, point_of

CREDIT = CREDITS["temperature_of_several_models"].text
Temperature = Callable[[int, int], float]  # (days after today, local hour) -> degrees
MODELS = temperature_mean_params(*LYON)["models"]


def flat(c: float) -> Temperature:
    return lambda _day, _hour: c


TEN, ELEVEN = flat(10.0), flat(11.0)


class World(rain.World):
    """Dry, with a temperature for each model."""

    def __init__(self, french: Temperature = TEN, best: Temperature = ELEVEN, **others: Temperature) -> None:
        super().__init__()
        self.french, self.best_c = french, best
        self.others_c = {model: others.get(model, flat(14.0)) for model in WORLD}
        self.refuse_temperature = False
        self.no_hour: set[tuple[str, int, int]] = set()  # (model, day, hour)
        self.height: Optional[float] = 200.0  # of the cell, for the models of the mean
        self.gateway_height: Optional[float] = 200.0

    def _said(self, model: str, of: Temperature, labels: list[str]) -> list[Optional[float]]:
        out: list[Optional[float]] = []
        for text in labels:
            t = self._time(text)
            day, hour = (t - rain.MIDNIGHT) // 86400, (t - rain.MIDNIGHT) % 86400 // 3600
            out.append(None if (model, day, hour) in self.no_hour else of(day, hour))
        return out

    @staticmethod
    def _time(text: str) -> int:
        return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()) - rain.OFFSET

    def _with(self, answer: httpx.Response, model: str, of: Temperature, height: Optional[float]) -> httpx.Response:
        payload = answer.json()
        if "hourly" in payload:
            said = self._said(model, of, payload["hourly"]["time"])
            payload["hourly"] |= {"temperature_2m": said, "apparent_temperature": [None if c is None else c - 2 for c in said]}
            payload["hourly"]["dew_point_2m"] = [None if c is None else c - 1 for c in said]
        if height is not None:
            payload["elevation"] = height
        return httpx.Response(answer.status_code, json=payload)

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        return self._with(super()._gateway(request), FRENCH, self.french, self.gateway_height)

    def _open_meteo(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == MODELS:
            return httpx.Response(503) if self.refuse_temperature else httpx.Response(200, json=self.temperatures())
        answer = super()._open_meteo(request)
        return answer if "models" in request.url.params else self._with(answer, "best_match", self.best_c, 200.0)

    def temperatures(self) -> dict[str, Any]:
        labels = [label(t) for t in range(rain.MIDNIGHT, rain.MIDNIGHT + 5 * 86400, 3600)]
        hourly: dict[str, Any] = {"time": labels}
        for model in WORLD:
            hourly[f"temperature_2m_{model}"] = self._said(model, self.others_c[model], labels)
        return {"utc_offset_seconds": rain.OFFSET, "elevation": self.height, "hourly": hourly}

    def reads(self) -> int:
        return sum(request.url.params.get("models") == MODELS for request in self.open_meteo.requests)


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN", "1")
    return sim_clock


def curve(point: Any, day: int) -> list[Any]:
    return hours_of(point, day, "temp_hourly", "temp_c")


def shown(point: Any) -> dict[str, Any]:
    """Everything about the temperature, and its credit."""
    said = point.model_dump()
    return {key: said[key] for key in ("daily", "hourly", "medium_hourly", "temp_hourly", "weather_attribution")}


async def as_before(world: World, folder: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """What the same world gives with the mean switched off."""
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_TEMPERATURE_MEAN", "0")
        return shown(await point_of(world, folder))


def test_the_models_are_the_first_four_of_the_mean_in_shadow() -> None:
    assert (FRENCH, *WORLD) == tm.MODELS[: tm.AT_LEAST] and tm.BRITISH not in WORLD


async def test_off_by_default_nothing_is_asked_nor_changed(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not enabled({}) and not enabled({"VIGIE_TEMPERATURE_MEAN": "0"}) and enabled({"VIGIE_TEMPERATURE_MEAN": "1"})
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    world = World()
    point = await point_of(world, tmp_path)
    assert world.reads() == 0 and CREDIT not in point.weather_attribution
    assert curve(point, 2)[12] == 10.0


async def test_the_two_days_are_the_mean_and_tomorrow_is_not(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World(ecmwf_ifs=flat(12.0), ncep_gfs013=flat(16.0), dwd_icon_eu=lambda _day, hour: 14.0 if hour < 15 else 18.0)
    before = await as_before(world, tmp_path, monkeypatch)
    point = await point_of(world, tmp_path)
    # (10 + 12 + 16 + 14) / 4 = 13, then 14 from 15:00 on.
    assert curve(point, 2) == [10.5, 11.0, 11.5, 12.0, 12.5, *[13.0] * 10, *[14.0] * 9]
    assert curve(point, 3) == [13.0] * 15 + [14.0] * 9
    # Back to ``best_match`` (11) in six hours.
    assert curve(point, 4) == [13.5, 13.0, 12.5, 12.0, 11.5, *[11.0] * 19]
    assert point.temp_hourly.seams_utc == [rain.MIDNIGHT + 2 * 86400 - 3600, rain.MIDNIGHT + 4 * 86400 - 3600]
    assert [(day.tmin, day.tmax) for day in point.daily[2:4]] == [(10.5, 14.0), (13.0, 14.0)]
    assert CREDIT in point.weather_attribution
    # Today, tomorrow, the later days and everything but the temperature stay.
    after = shown(point)
    assert [after["daily"][n] for n in (0, 1, 5, 6)] == [before["daily"][n] for n in (0, 1, 5, 6)]
    warmth = dict.fromkeys(("tmin", "tmax", "night_low", "day_high"), 0)
    for n in (2, 3, 4):
        assert {**after["daily"][n], **warmth} == {**before["daily"][n], **warmth}
    warm = {"temp_c": 0, "feels_like_c": 0, "dew_point_c": 0}
    for old, new in zip(before["hourly"], after["hourly"], strict=True):
        assert (new == old) if new["time_utc"] < rain.MIDNIGHT + 2 * 86400 else ({**new, **warm} == {**old, **warm})


async def test_the_hours_and_the_curve_say_the_same(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(french=lambda day, hour: 5.0 + day + hour / 4, best=lambda day, hour: 3.0 + day + hour / 3)
    point = await point_of(world, tmp_path)
    told = {point.temp_hourly.start_utc + 3600 * i: c for i, c in enumerate(point.temp_hourly.temp_c)}
    for hour in point.hourly:
        assert hour.temp_c == told[hour.time_utc]
        assert hour.dew_point_c <= hour.temp_c and hour.feels_like_c == pytest.approx(hour.temp_c - 2, abs=0.11)
    steps = [h for h in point.medium_hourly if h.time_utc < rain.MIDNIGHT + 4 * 86400]
    assert steps and all(hour.temp_c == told[hour.time_utc] for hour in steps)
    for n in (2, 3):
        assert (point.daily[n].tmin, point.daily[n].tmax) == (min(curve(point, n)), max(curve(point, n)))


async def test_a_compact_answer_has_the_same_days(switched_on: SimClock, tmp_path: Path) -> None:
    world = World(french=lambda day, hour: 5.0 + day + hour / 4, best=lambda day, hour: 3.0 + day + hour / 3)
    full, compact = await point_of(world, tmp_path), await point_of(world, tmp_path, compact=True)
    assert [(day.tmin, day.tmax) for day in full.daily[2:4]] == [(day.tmin, day.tmax) for day in compact.daily[2:4]]


async def test_a_colder_mean_takes_the_dew_point_down(switched_on: SimClock, tmp_path: Path) -> None:
    point = await point_of(World(**{model: flat(2.0) for model in WORLD}), tmp_path)
    noon = next(hour for hour in point.hourly if hour.time_utc == rain.MIDNIGHT + 2 * 86400 + 12 * 3600)
    assert (noon.temp_c, noon.dew_point_c) == (4.0, 4.0)


async def test_the_models_are_brought_to_the_height_of_the_place(switched_on: SimClock, tmp_path: Path) -> None:
    """The cell is 400 m above the place: 2.6 °C more there. The French model is already at its height."""
    world = World()
    world.height = 600.0
    assert curve(await point_of(world, tmp_path), 2)[12] == pytest.approx((10 + 3 * 16.6) / 4, abs=0.051)


async def test_above_500_metres_too(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    world.height = world.gateway_height = 1200.0
    point = await point_of(world, tmp_path)
    assert curve(point, 2)[12] == curve(point, 3)[12] == 13.0


def a_hole(model: str, day: int, hour: int) -> Callable[[World], None]:
    return lambda world: world.no_hour.add((model, day, hour))


@pytest.mark.parametrize(
    "fail",
    [
        lambda world: setattr(world, "refuse_temperature", True),
        lambda world: setattr(world, "height", None),
        lambda world: setattr(world, "gateway_height", None),
        *(a_hole(model, 2, 13) for model in WORLD),
        *(a_hole(model, 3, 23) for model in WORLD),
        a_hole(FRENCH, 3, 23),
    ],
    ids=["the instance", "the height of the cell", "that of the place", *(f"{m}, day {d}" for d in (2, 3) for m in WORLD), "the French"],
)
async def test_a_source_that_fails_leaves_what_was_served(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: Callable[[World], None]
) -> None:
    world = World(best=lambda day, hour: 11.0 + hour / 10)
    fail(world)
    before = await as_before(world, tmp_path, monkeypatch)
    after = shown(await point_of(world, tmp_path))
    assert world.reads() >= 1 and after == before
    assert None not in after["temp_hourly"]["temp_c"][:100]


def set_time(clock: SimClock, patch: pytest.MonkeyPatch, local: str, offset: int = 7200) -> None:
    """The clock and what the two servers say, moved forward to a local time."""
    now = int(datetime.fromisoformat(local).replace(tzinfo=timezone.utc).timestamp()) - offset
    clock.advance(now - SimClock.EPOCH - clock.now)
    patch.setattr(rain, "OFFSET", offset)
    patch.setattr(rain, "NOW", now)
    patch.setattr(rain, "MIDNIGHT", (now + offset) // 86400 * 86400 - offset)


async def test_an_instance_that_stops_answering_keeps_the_mean_six_hours_then_gives_way(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    world = World()
    service = world.service(tmp_path)
    said = []
    for local in ("08:10", "13:50", "14:30"):
        set_time(switched_on, monkeypatch, f"2026-10-15T{local}")
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        said.append((curve(point, 3)[12], CREDIT in point.weather_attribution))
        assert None not in curve(point, 2) + curve(point, 3)
        world.refuse_temperature = True
    assert said == [(13.0, True), (13.0, True), (11.0, False)]


@pytest.mark.parametrize("compact", [False, True])
@pytest.mark.parametrize(
    ("local", "offset"),
    [("2026-10-16T00:40", 7200), ("2026-10-16T06:10", 7200), ("2026-10-16T23:30", 7200), ("2026-12-26T00:40", 3600), ("2026-12-26T23:30", 3600)],
)
async def test_the_two_days_are_local_ones_at_any_hour(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, offset: int, compact: bool
) -> None:
    set_time(switched_on, monkeypatch, local, offset)
    point = await point_of(World(best=flat(10.0)), tmp_path, compact=compact)
    assert [day.date for day in point.daily[2:4]] == [date(2), date(3)]
    assert [(day.tmin, day.tmax) for day in point.daily[2:4]] == [(10.5, 13.0), (13.0, 13.0)]
    if not compact:
        assert curve(point, 1) == [10.0] * 24 and curve(point, 2)[5:] == [13.0] * 19 and curve(point, 3) == [13.0] * 24
        assert curve(point, 4) == [12.5, 12.0, 11.5, 11.0, 10.5, *[10.0] * 19]


async def test_an_answer_read_before_midnight_still_does_after_it(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    for local in ("2026-12-26T23:40", "2026-12-27T00:20"):
        set_time(switched_on, monkeypatch, local, 3600)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        assert curve(point, 2)[5:] == [13.0] * 19 and curve(point, 3) == [13.0] * 24
    assert world.reads() == 1


async def test_the_day_after_the_two_follows_its_hours(switched_on: SimClock, tmp_path: Path) -> None:
    """``best_match`` alone sees the cold come at the end of the third day: its first hours are moved, and so is the lowest of the day."""
    world = World(best=lambda day, hour: 1.0 + hour / 8 if (day, hour) >= (3, 18) else 11.0)
    point = await point_of(world, tmp_path)
    hours = curve(point, 4)
    assert hours[0] > 5 and (point.daily[4].tmin, point.daily[4].tmax) == (min(hours), max(hours))


@pytest.mark.parametrize(
    ("today", "dates"),
    [
        ("2026-09-28", []),
        ("2026-09-29", ["2026-10-01", "2026-10-02"]),
        ("2027-04-27", ["2027-04-29", "2027-04-30"]),
        ("2027-04-28", []),  # the second day is 1 May: neither of the two
        ("2026-12-30", ["2027-01-01", "2027-01-02"]),
    ],
)
def test_the_season(today: str, dates: list[str]) -> None:
    noon = datetime.fromisoformat(f"{today}T12:00").replace(tzinfo=timezone.utc).timestamp()
    assert list(days_of(noon, 7200)) == dates


async def test_out_of_the_season_nothing_is_asked(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.services.temperature_mean_served.MONTHS", frozenset({7}))
    world = World()
    point = await point_of(world, tmp_path)
    assert world.reads() == 0 and curve(point, 2)[12] == 10.0


async def test_out_of_france_nothing_is_asked(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    point = await point_of(world, tmp_path, TURIN)
    assert world.reads() == 0 and CREDIT not in point.weather_attribution


async def test_an_altitude_that_is_asked_keeps_one_model(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    point = await world.service(tmp_path).build_point_response(*LYON, device_type=DeviceType.WEB, compact=False, elevation_m=900)
    assert world.reads() == 0 and CREDIT not in point.weather_attribution


async def test_without_an_instance_of_our_own_it_stays_off(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The public API is never asked."""
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL", raising=False)
    monkeypatch.setenv("VIGIE_TEMPERATURE_MEAN", "1")
    world = World()
    await point_of(world, tmp_path)
    assert world.reads() == 0


async def test_with_the_rain_of_several_models_each_keeps_its_own(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_RAIN_MEAN", "1")
    world = World()
    world.served = world.best = rain.at((2, 10, 0.3))  # a small rain no other model has
    point = await point_of(world, tmp_path)
    assert curve(point, 2)[12] == 13.0 and point.daily[2].rain_mm == 0.0
    assert CREDIT in point.weather_attribution and rain.CREDIT in point.weather_attribution


async def test_one_read_an_hour_for_a_cell(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    service = world.service(tmp_path)
    for _ in range(3):
        await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        await service.build_points_response([LYON], hours=72)
    assert world.reads() == 1
    # Another place of the same cell, and the node that is asked.
    await service.build_point_response(45.77, 4.86, device_type=DeviceType.WEB, compact=False)
    assert world.reads() == 1
    asked = next(request.url.params for request in world.open_meteo.requests if request.url.params.get("models") == MODELS)
    assert dict(asked) == temperature_mean_params(45.75, 4.85)


@pytest.mark.parametrize(
    "spoil",
    [
        lambda answer: [],
        lambda answer: {**answer, "utc_offset_seconds": None},
        lambda answer: {**answer, "elevation": None},
        lambda answer: {**answer, "hourly": {"time": answer["hourly"]["time"]}},
        lambda answer: {**answer, "hourly": {**answer["hourly"], "time": answer["hourly"]["time"][:5] + answer["hourly"]["time"][6:]}},
    ],
    ids=["a list", "no offset", "no height", "no temperature", "a missing hour"],
)
def test_an_answer_that_cannot_be_used_is_refused(spoil: Callable[[dict[str, Any]], Any]) -> None:
    good = World().temperatures()
    day = range(rain.MIDNIGHT, rain.MIDNIGHT + 86400, 3600)
    assert parse_temperature_mean(good, 0.0).of("ecmwf_ifs", day) == [14.0] * 24
    with pytest.raises(ValueError):
        parse_temperature_mean(spoil(good), 0.0)
    good["hourly"]["temperature_2m_ecmwf_ifs"][3] = 900.0  # not a temperature
    assert parse_temperature_mean(good, 0.0).of("ecmwf_ifs", day) is None
