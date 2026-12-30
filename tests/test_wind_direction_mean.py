"""The direction of the wind of the next three days in France as the mean of three models (ADR 0133), off by default.

Zero network calls: the gateway and Open-Meteo are simulated with ``httpx.MockTransport`` (``World`` of ``test_rain_mean_served.py``).
"""

from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

import httpx
import pytest

from app.attribution import CREDITS
from app.models.schemas import DeviceType
from app.services.wind_direction_mean import (
    WORLD,
    enabled,
    mean_direction,
    parse_winds,
    turn,
    wind_direction_params,
    wind_of,
)
from tests import test_rain_mean_served as rain
from tests.helpers import SimClock
from tests.test_rain_mean_served import LYON, TURIN, date, label, point_of
from tests.test_temperature_mean_served import set_time

CREDIT = CREDITS["wind_direction_of_several_models"].text
FRENCH = "meteofrance_seamless"
Wind = Callable[[int, int], tuple[float, float]]  # (days after today, local hour) -> km/h, degrees
MODELS = wind_direction_params(*LYON)["models"]


def flat(speed: float, deg: float) -> Wind:
    return lambda _day, _hour: (speed, deg)


SOUTH, EAST = flat(20.0, 180.0), flat(30.0, 90.0)


class World(rain.World):
    """Dry, with a wind for each model; the gusts are twice the speed."""

    def __init__(self, french: Wind = SOUTH, best: Wind = EAST, **others: Wind) -> None:
        super().__init__()
        self.french, self.best_wind = french, best
        self.others_wind = {"ecmwf_ifs": flat(20.0, 210.0), "dwd_icon_eu": flat(20.0, 240.0)} | others
        self.refuse_wind = False
        self.no_hour: set[tuple[str, int, int]] = set()  # (model, day, hour)

    def _said(self, model: str, of: Wind, labels: list[str]) -> tuple[list[Optional[float]], list[Optional[float]]]:
        speeds: list[Optional[float]] = []
        degrees: list[Optional[float]] = []
        for text in labels:
            t = int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()) - rain.OFFSET - rain.MIDNIGHT
            speed, deg = of(t // 86400, t % 86400 // 3600)
            missing = (model, t // 86400, t % 86400 // 3600) in self.no_hour
            speeds.append(speed)
            degrees.append(None if missing else deg)
        return speeds, degrees

    def _with(self, answer: httpx.Response, model: str, of: Wind) -> httpx.Response:
        payload = answer.json()
        if "hourly" in payload:
            speeds, degrees = self._said(model, of, payload["hourly"]["time"])
            payload["hourly"] |= {"wind_speed_10m": speeds, "wind_direction_10m": degrees, "wind_gusts_10m": [2 * (s or 0.0) for s in speeds]}
        return httpx.Response(answer.status_code, json=payload)

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        return self._with(super()._gateway(request), FRENCH, self.french)

    def _open_meteo(self, request: httpx.Request) -> httpx.Response:
        if request.url.params.get("models") == MODELS:
            return httpx.Response(503) if self.refuse_wind else httpx.Response(200, json=self.winds(int(request.url.params["forecast_days"])))
        answer = super()._open_meteo(request)
        return answer if "models" in request.url.params else self._with(answer, "best_match", self.best_wind)

    def winds(self, days: int = 5) -> dict[str, Any]:
        labels = [label(t) for t in range(rain.MIDNIGHT, rain.MIDNIGHT + days * 86400, 3600)]
        hourly: dict[str, Any] = {"time": labels}
        for model in WORLD:
            hourly[f"wind_speed_10m_{model}"], hourly[f"wind_direction_10m_{model}"] = self._said(model, self.others_wind[model], labels)
        return {"utc_offset_seconds": rain.OFFSET, "hourly": hourly}

    def reads(self) -> int:
        return sum(request.url.params.get("models") == MODELS for request in self.open_meteo.requests)


@pytest.fixture()
def switched_on(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.setenv("VIGIE_WIND_DIRECTION_MEAN", "1")
    return sim_clock


async def as_before(world: World, folder: Path, monkeypatch: pytest.MonkeyPatch, **asked: Any) -> dict[str, Any]:
    """What the same world gives with the mean switched off."""
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_WIND_DIRECTION_MEAN", "0")
        return said(await point_of(world, folder, **asked))


def said(point: Any) -> dict[str, Any]:
    """The answer without ``server_utc``, the second of the real clock it is built at."""
    return {key: value for key, value in point.model_dump().items() if key != "server_utc"}


def directions(point: Any) -> dict[int, Optional[int]]:
    """By the hour (hours after the midnight of today), in the hours and in the steps of three hours."""
    hours = [*point.hourly, *point.medium_hourly]
    return {(hour.time_utc - rain.MIDNIGHT) // 3600: hour.wind_deg for hour in hours}


def test_the_mean_of_winds() -> None:
    def mean(*winds: tuple[float, float]) -> Optional[float]:
        return mean_direction([wind_of(*wind) for wind in winds])

    assert mean((20, 180), (20, 210), (20, 240)) == pytest.approx(210)
    assert mean((20, 350), (20, 0), (20, 10)) % 360 == pytest.approx(0, abs=1e-6)  # through the north
    assert mean((40, 180), (10, 270), (10, 270)) == pytest.approx(206.565, abs=0.01)  # the strong one counts for more
    assert mean((5, 0), (5, 180), (5, 90)) is None  # two opposite: a third of the speed is left
    assert mean((0, 0), (0, 0), (0, 0)) is None  # no wind
    assert [turn(350, 10), turn(10, 350), turn(90, 90)] == [20, -20, 0]


async def test_off_by_default_the_answer_is_the_same_byte_for_byte(
    sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Against the service with the two functions of the mean out of the way, at the same place and at the same time."""
    assert not enabled({}) and not enabled({"VIGIE_WIND_DIRECTION_MEAN": "0"}) and enabled({"VIGIE_WIND_DIRECTION_MEAN": "1"})
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    monkeypatch.delenv("VIGIE_WIND_DIRECTION_MEAN", raising=False)
    world = World(french=lambda day, hour: (10.0 + hour, (day * 90 + hour * 7) % 360))
    service = world.service(tmp_path)
    assert service.winds_of_models is None and not service.meteofrance_weather.with_later_hours
    off = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
    asked = [str(request.url) for request in (*world.gateway.requests, *world.open_meteo.requests)]
    assert world.reads() == 0 and CREDIT not in off.weather_attribution

    async def nothing(self: Any, lat: float, lon: float) -> None:
        return None

    monkeypatch.setattr("app.services.aggregator.AggregatorService._winds_of_models", nothing)
    monkeypatch.setattr("app.services.aggregator.with_mean_direction", None)
    again = World(french=world.french)
    without = await point_of(again, tmp_path)
    assert without.model_dump_json(exclude={"server_utc"}) == off.model_dump_json(exclude={"server_utc"})
    assert sorted(asked) == sorted(str(request.url) for request in (*again.gateway.requests, *again.open_meteo.requests))


async def test_the_three_days_are_the_mean_and_nothing_else_moves(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    before = await as_before(world, tmp_path, monkeypatch)
    point = await point_of(world, tmp_path)
    told = directions(point)
    assert {deg for h, deg in told.items() if h < 24} == {180}  # today
    assert [told[h] for h in range(24, 31)] == [185, 190, 195, 200, 205, 210, 210]
    assert {deg for h, deg in told.items() if 29 <= h < 96} == {210}
    # Back to the direction served there (90): it had been turned by 120 degrees at the last hour before.
    after_three = {h: deg for h, deg in told.items() if h >= 96}
    assert after_three and all(deg == (90 + 120 * (6 - (h - 95)) / 6 if h < 101 else 90) for h, deg in after_three.items())
    assert any(h < 101 for h in after_three)
    assert [day.wind_deg for day in point.daily[1:4]] == [207, 210, 210]
    assert CREDIT in point.weather_attribution
    # Everything but these directions and the credit is what it was: the speed and the gusts of the hours and of the days too.
    after = said(point)
    for key in ("hourly", "medium_hourly"):
        assert [{**hour, "wind_deg": 0} for hour in after[key]] == [{**hour, "wind_deg": 0} for hour in before[key]]
    for n, (old, new) in enumerate(zip(before["daily"], after["daily"], strict=True)):
        assert new == ({**old, "wind_deg": new["wind_deg"]} if n in (1, 2, 3) else old)
    moved = {"hourly", "medium_hourly", "daily", "weather_attribution"}
    assert {k: v for k, v in after.items() if k not in moved} == {k: v for k, v in before.items() if k not in moved}


async def test_the_passage_turns_by_the_shorter_way(switched_on: SimClock, tmp_path: Path) -> None:
    north = {model: flat(20.0, 20.0) for model in WORLD}
    told = directions(await point_of(World(french=flat(20.0, 350.0), **north), tmp_path))
    assert [turn(350, told[h]) for h in range(24, 30)] == pytest.approx([20 * k / 6 for k in range(1, 7)], abs=1)


@pytest.mark.parametrize("light", [2.0, 25.0])
async def test_where_the_models_are_opposite_the_french_direction_stays(switched_on: SimClock, tmp_path: Path, light: float) -> None:
    """At any speed, and after 72 hours too: the mean of a wind of the south and one of the north says nothing."""
    world = World(french=flat(light, 180.0), ecmwf_ifs=flat(light, 0.0), dwd_icon_eu=flat(light, 90.0))
    point = await point_of(world, tmp_path)
    assert {deg for h, deg in directions(point).items() if 24 <= h < 96} == {180}
    assert [day.wind_deg for day in point.daily[1:4]] == [180, 180, 180]


async def test_an_hour_without_wind_keeps_the_french_direction(switched_on: SimClock, tmp_path: Path) -> None:
    calm = flat(0.0, 0.0)
    told = directions(await point_of(World(french=flat(0.0, 123.0), ecmwf_ifs=calm, dwd_icon_eu=calm), tmp_path))
    assert {deg for h, deg in told.items() if 24 <= h < 72} == {123}


def a_hole(model: str, day: int, hour: int) -> Callable[[World], None]:
    return lambda world: world.no_hour.add((model, day, hour))


@pytest.mark.parametrize(
    "fail",
    [
        lambda world: setattr(world, "refuse_wind", True),
        *(a_hole(model, day, 13) for model in WORLD for day in (1, 3)),
        a_hole(FRENCH, 2, 5),
        a_hole(FRENCH, 3, 23),
    ],
    ids=["the instance", *(f"{model}, day {day}" for model in WORLD for day in (1, 3)), "the French, day 2", "the French, last hour"],
)
async def test_a_model_that_is_missing_leaves_what_was_served(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail: Callable[[World], None]
) -> None:
    world = World()
    fail(world)
    before = await as_before(world, tmp_path, monkeypatch)
    after = said(await point_of(world, tmp_path))
    assert world.reads() >= 1 and after == before


@pytest.mark.parametrize(
    ("local", "offset"),
    [("2026-10-16T00:40", 7200), ("2026-10-16T23:30", 7200), ("2026-12-26T00:40", 3600), ("2026-12-26T23:30", 3600), ("2026-07-01T12:10", 7200)],
)
async def test_the_three_days_are_local_ones_at_any_hour_and_in_any_season(
    switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, local: str, offset: int
) -> None:
    if local < "2026-10":
        monkeypatch.setattr(SimClock, "EPOCH", SimClock.EPOCH - 200 * 86400)
    set_time(switched_on, monkeypatch, local, offset)
    point = await point_of(World(), tmp_path)
    told = directions(point)
    assert [day.date for day in point.daily[1:4]] == [date(1), date(2), date(3)]
    assert [day.wind_deg for day in point.daily[1:4]] == [207, 210, 210]
    assert {deg for h, deg in told.items() if 0 <= h < 24} == {180} and {deg for h, deg in told.items() if 29 <= h < 96} == {210}


async def test_an_answer_read_before_midnight_still_does_after_it(switched_on: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    for local in ("2026-12-26T23:40", "2026-12-27T00:20"):
        set_time(switched_on, monkeypatch, local, 3600)
        point = await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        assert [day.wind_deg for day in point.daily[1:4]] == [207, 210, 210]
    assert world.reads() == 1


async def test_a_compact_answer_has_the_same_days(switched_on: SimClock, tmp_path: Path) -> None:
    full, compact = await point_of(World(), tmp_path), await point_of(World(), tmp_path, compact=True)
    assert [day.wind_deg for day in compact.daily[1:4]] == [day.wind_deg for day in full.daily[1:4]] == [207, 210, 210]


async def test_a_strong_wind_counts_for_more_in_the_hours_and_in_the_days(switched_on: SimClock, tmp_path: Path) -> None:
    """Three models agree on the west in the afternoon, a strong wind; a light one of the south in the morning, but for a stronger ICON."""

    def wind(light: float, morning: float) -> Wind:
        return lambda _day, hour: (light, morning) if hour < 12 else (40.0, 270.0)

    world = World(french=wind(4.0, 180.0), ecmwf_ifs=wind(4.0, 180.0), dwd_icon_eu=wind(12.0, 240.0))
    point = await point_of(world, tmp_path)
    told = directions(point)
    assert (told[48 + 8], told[48 + 15]) == (217, 270)  # 199 without the speeds
    assert point.daily[2].wind_deg == 266  # 244 without the speeds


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
    monkeypatch.setenv("VIGIE_WIND_DIRECTION_MEAN", "1")
    world = World()
    await point_of(world, tmp_path)
    assert world.reads() == 0


async def test_one_read_an_hour_for_a_cell_and_the_hours_of_several_places_say_the_same(switched_on: SimClock, tmp_path: Path) -> None:
    world = World()
    service = world.service(tmp_path)
    for _ in range(3):
        await service.build_point_response(*LYON, device_type=DeviceType.WEB, compact=False)
        places = await service.build_points_response([LYON], hours=72)
    assert world.reads() == 1
    assert {h.wind_deg for h in places.places[0].hourly if rain.MIDNIGHT + 30 * 3600 <= h.time_utc < rain.MIDNIGHT + 96 * 3600} == {210}
    # Another place of the same cell, and the node that is asked.
    await service.build_point_response(45.77, 4.86, device_type=DeviceType.WEB, compact=False)
    assert world.reads() == 1
    asked = next(request.url.params for request in world.open_meteo.requests if request.url.params.get("models") == MODELS)
    assert dict(asked) == wind_direction_params(45.75, 4.85)


def test_a_cell_kept_is_small() -> None:
    """2,048 cells at most (``RAIN_CHANCE_MAX_CELLS``): six megabytes, not sixty."""
    kept = parse_winds(World().winds(), 0.0)
    assert sum(sys.getsizeof(part) for parts in (*kept.winds.values(), kept.gusts.values()) for part in parts) < 4500


@pytest.mark.parametrize(
    "spoil",
    [
        lambda answer: [],
        lambda answer: {**answer, "utc_offset_seconds": None},
        lambda answer: {**answer, "hourly": {"time": answer["hourly"]["time"]}},
        lambda answer: {**answer, "hourly": {**answer["hourly"], "time": answer["hourly"]["time"][:5] + answer["hourly"]["time"][6:]}},
    ],
    ids=["a list", "no offset", "no wind", "a missing hour"],
)
def test_an_answer_that_cannot_be_used_is_refused(spoil: Callable[[dict[str, Any]], Any]) -> None:
    good = World().winds()
    day = range(rain.MIDNIGHT, rain.MIDNIGHT + 86400, 3600)
    assert parse_winds(good, 0.0).of("ecmwf_ifs", day) == [pytest.approx(wind_of(20.0, 210.0), abs=1e-4)] * 24
    with pytest.raises(ValueError):
        parse_winds(spoil(good), 0.0)
    for variable, wrong in (("wind_speed_10m", 900.0), ("wind_speed_10m", -1.0), ("wind_direction_10m", 400.0), ("wind_direction_10m", True)):
        bad = World().winds()
        bad["hourly"][f"{variable}_ecmwf_ifs"][3] = wrong
        assert parse_winds(bad, 0.0).of("ecmwf_ifs", day) is None
