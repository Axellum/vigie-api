"""The wind of the beaches for the next three days is that of the weather of the place (ADR 0152): the same number as ``/v1/point``, on the page of a
beach, in the list of all of them and in the activities; and Open-Meteo's, as before, when Météo-France's hours are not there.

Zero network calls: the gateway, our instance and the surf's Open-Meteo are simulated (``World`` of ``test_gust_mean.py``, with lists of places).
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app import clock
from app.attribution import CREDITS
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector, in_france_box
from app.collectors.surf import SurfForecastCollector
from app.collectors.weather import SEAM_FADE_HOURS, OpenMeteoCollector
from app.models.schemas import DeviceType, HourlyWeatherPoint
from app.models.stations import StationMeasure
from app.services import activities, activities_overview, beach_wind, stations, surf
from app.services.aggregator import AggregatorService
from app.services.beach_wind import KEEP_S, RETRY_S, TTL_S, WindOfPlace, enabled, wind_of_place, with_wind_of_place
from app.services.geoindex import default_countries
from app.services.means_told import means_told
from tests import test_gust_mean as gusts
from tests import test_rain_mean_served as rain
from tests.helpers import Provider, SimClock, make_service
from tests.test_wind_direction_mean import FRENCH, MODELS, Wind, flat

H = 3600
HOUR = rain.NOW // H * H
SPOTS = surf.spot_file()["spots"]
#: Two beaches of one cell of 0.05 degrees, and one of another.
SPOT, PEER, FAR = "a", "b", "c"
PLACES = {SPOT: (43.66, -1.44), PEER: (43.67, -1.45), FAR: (48.36, -4.76)}
CREDIT = CREDITS["meteofrance_weather"].text


def storm(day: int, hour: int) -> tuple[float, float]:
    return 40.0 + hour, (200.0 + 24 * day + hour) % 360



class World(gusts.World):
    """Météo-France tells a storm, stronger to the north; the surf's Open-Meteo a wind of 10 km/h from the east, with gusts of 20."""

    def __init__(self, french: Wind = storm, **others: Wind) -> None:
        super().__init__(french, **others)
        self.gateway_down = False
        self.stale = False
        self.garbled = False  # our Open-Meteo answers something else than what was asked
        self.hole: Optional[int] = None  # an hour (UTC) without a wind at the gateway
        self.surf = Provider(answer=self._surf)

    def _each(self, request: httpx.Request, answer: Any) -> httpx.Response:
        params = dict(request.url.params)
        places = list(zip(params["latitude"].split(","), params["longitude"].split(","), strict=True))
        said = []
        for lat, lon in places:
            one = httpx.Request("GET", request.url.copy_with(params={"past_hours": "0", **params, "latitude": lat, "longitude": lon}))
            response = answer(one)
            if response.status_code != 200:
                return response
            said.append((float(lat), response.json()))
        return httpx.Response(200, json=said if len(said) > 1 else said[0])

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        if self.gateway_down:
            return httpx.Response(503)
        said = self._each(request, super()._gateway).json()
        listed = "," in request.url.params["latitude"]
        out = []
        for lat, payload in said if listed else [said]:
            hourly = payload.get("hourly", {})
            stronger = lat - 43
            for name, by in (("wind_speed_10m", stronger), ("wind_gusts_10m", 2 * stronger)):
                if name in hourly:
                    hourly[name] = [None if text == self._label_of_hole() else v + by for text, v in zip(hourly["time"], hourly[name], strict=True)]
            out.append(payload)
        headers = {"X-Cache-Status": "stale"} if self.stale else {}
        return httpx.Response(200, json=out if listed else out[0], headers=headers)

    def _label_of_hole(self) -> Optional[str]:
        return None if self.hole is None else rain.label(self.hole)

    def _open_meteo(self, request: httpx.Request) -> httpx.Response:
        if self.garbled and request.url.params.get("models") == MODELS:
            return httpx.Response(200, content=b"<html>")
        if request.url.params.get("models") != MODELS or "," not in request.url.params["latitude"]:
            return super()._open_meteo(request)
        answer = self._each(request, super()._open_meteo)
        return answer if answer.status_code != 200 else httpx.Response(200, json=[payload for _, payload in answer.json()])

    def _surf(self, request: httpx.Request) -> httpx.Response:
        first = rain.NOW // 86400 * 86400
        times = [first + i * H for i in range(168)]
        marine = "marine" in request.url.host
        values = {"wind_speed_10m": 10.0, "wind_direction_10m": 90.0, "wind_gusts_10m": 20.0}
        out = []
        for i, lat in enumerate(request.url.params["latitude"].split(",")):
            hourly: dict[str, Any] = {"time": times}
            for name in request.url.params["hourly"].split(","):
                hourly[name] = [270.0 if "direction" in name else 10.0 if "period" in name else 1.5] * 168 if marine else [values[name]] * 168
            daily = {"time": times[::24], "sunrise": [t + 6 * H for t in times[::24]], "sunset": [t + 18 * H for t in times[::24]]}
            out.append({"location_id": i, "latitude": float(lat), "longitude": -1.0, "hourly": hourly, "daily": daily})
        return httpx.Response(200, json=out if len(out) > 1 else out[0])

    def service(self, folder: Path) -> AggregatorService:
        return make_service(
            folder / f"{id(self)}.db",
            open_meteo=OpenMeteoCollector(http_client=self.open_meteo.client()),
            meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=self.gateway.client()),
            surf=SurfForecastCollector(http_client=self.surf.client()),
        )

    def lists(self) -> int:
        """The reads of the gateway for a list of places."""
        return sum("," in request.url.params["latitude"] for request in self.gateway.requests)


@pytest.fixture(autouse=True)
def beaches(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> SimClock:
    spots = [
        {"id": spot, "name": spot, "lat": lat, "lon": lon, "facing_deg": 280, "osm": f"way/{i}", "evidence": []}
        for i, (spot, (lat, lon)) in enumerate(PLACES.items())
    ]
    monkeypatch.setattr(surf, "spot_file", lambda: {"built_utc": "2026-10-28T22:00:00Z", "licence": "ODbL-1.0", "spots": spots})
    monkeypatch.setattr(surf, "_overview_memo", None)
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://world.test/v1/forecast")
    return sim_clock


@pytest.fixture(params=["", "VIGIE_WIND_DIRECTION_MEAN VIGIE_GUST_MEAN"], ids=["one model", "means"])
def with_means(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> bool:
    for name in request.param.split():
        monkeypatch.setenv(name, "1")
    return bool(request.param)


def told_by(hours: list[Any]) -> dict[int, tuple[Any, ...]]:
    """The wind of each hour from now on, whichever answer says it."""
    return {
        hour.time_utc: (hour.wind_kmh, hour.wind_deg, hour.wind_gust_kmh)
        if isinstance(hour, HourlyWeatherPoint)
        else (hour.wind.speed_kmh, hour.wind.from_deg, hour.wind.gust_kmh)
        for hour in hours
        if hour.time_utc >= HOUR
    }


async def page(service: AggregatorService, spot: str = SPOT, days: int = 7) -> Any:
    return await surf.forecast(service.surf, spot, days, clock.wall())


async def every_hour(service: AggregatorService) -> dict[str, tuple[dict[int, Any], dict[int, Any]]]:
    """The wind of each hour from now on, as the list and as the page of each beach read it."""
    points = tuple((spot, *place) for spot, place in PLACES.items())
    every, _ = await service.surf.fetch_all("wind", points)
    first = int(clock.wall()) // H * H

    def told(wind: dict[str, Any]) -> dict[int, Any]:
        row = {t: i for i, t in enumerate(wind["times"])}
        return {t: (wind["wind_speed_10m"][i], wind["wind_direction_10m"][i], surf.gust_of_hour(wind, row, t)) for t, i in row.items() if t >= first}

    return {point[0]: (told(every[point[0]]), told((await service.surf.fetch_wind(*point))[0])) for point in points}


def turned_on(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("VIGIE_WIND_DIRECTION_MEAN", "VIGIE_GUST_MEAN"):
        monkeypatch.setenv(name, "1")


def later(clock_: SimClock, monkeypatch: pytest.MonkeyPatch, seconds: float) -> None:
    """The time goes by, for the simulated servers too."""
    clock_.advance(seconds)
    monkeypatch.setattr(rain, "NOW", int(clock_.time()))


# ------------------------------------------------------------------------------------------------------------- the same number


@pytest.mark.parametrize("spot", [SPOT, PEER, FAR])
async def test_a_beach_and_the_weather_of_the_place_tell_the_same_wind(with_means: bool, spot: str, tmp_path: Path) -> None:
    service = World().service(tmp_path)
    beach = await page(service, spot)
    point = await service.build_point_response(*PLACES[spot], device_type=DeviceType.WEB, compact=False)
    weather, sea = told_by(point.hourly), told_by(beach.hours)
    assert len(weather) >= 72 and {t: sea[t] for t in weather} == weather
    assert min(speed for speed, _, _ in weather.values()) > 40
    assert CREDIT in beach.attribution and CREDITS["open_meteo"].text in beach.attribution
    for credit in ("wind_direction_of_several_models", "gusts_of_several_models"):
        assert (CREDITS[credit].text in beach.attribution) is with_means


async def test_the_list_and_the_activities_tell_that_of_the_page(with_means: bool, tmp_path: Path) -> None:
    service = World().service(tmp_path)
    pages = {spot: await page(service, spot, 3) for spot in PLACES}
    listed = await surf.overview(service.surf, clock.wall())
    assert {spot.id: spot.now.wind for spot in listed.spots} == {spot: of.hours[0].wind for spot, of in pages.items()}
    assert {spot.id: (spot.best_slot.time_utc, spot.best_slot.points) for spot in listed.spots} == {
        spot: (of.best_slot.time_utc, of.best_slot.rating.points) for spot, of in pages.items()
    }
    assert all(listed == alone for listed, alone in (await every_hour(service)).values())  # every hour, not the current one only
    one = await activities.forecast(service.surf, service.vigilances, SPOT, 2, clock.wall())
    all_of_them = await activities_overview.overview(service.surf, service.vigilances, clock.wall())
    assert one.attribution == pages[SPOT].attribution and CREDIT in listed.attribution and CREDIT in all_of_them.attribution


def test_every_beach_is_where_the_weather_is_that_of_france() -> None:
    """The weather asks the two other models for a place in France only, and the gateway for its box: no beach may be told otherwise."""
    countries = default_countries()
    assert len(SPOTS) > 100
    assert [s["id"] for s in SPOTS if not in_france_box(s["lat"], s["lon"]) or "FR" not in countries.countries_for_point(s["lat"], s["lon"])] == []


# ------------------------------------------------------------------------------------------------------------- the passage


def open_meteo(speed: float = 10.0, deg: float = 10.0, gust: float = 20.0, hours: int = 48) -> dict[str, Any]:
    wind = {"wind_speed_10m": [speed] * hours, "wind_direction_10m": [deg] * hours, "wind_gusts_10m": [gust] * hours}
    return {"times": [i * H for i in range(hours)], **wind, "sunrise": [6 * H], "sunset": [18 * H]}


def of_place(last: int, speed: float, deg: float, gust: float, first: int = 0) -> WindOfPlace:
    return WindOfPlace({t * H: (speed, deg, gust) for t in range(first, last + 1)}, last * H, CREDIT)


def test_after_the_last_hour_the_difference_fades_out() -> None:
    wind = open_meteo()
    before = json.dumps(wind)
    told = with_wind_of_place(wind, of_place(9, 40.0, 350.0, 80.0))
    assert told["wind_speed_10m"][:17] == [40.0] * 10 + [35.0, 30.0, 25.0, 20.0, 15.0] + [10.0] * 2
    assert told["wind_direction_10m"][9:16] == [350.0, 353.3, 356.7, 0.0, 3.3, 6.7, 10.0]  # through the north, the shorter way
    # The gust of an hour is at its end: that of the hour before the first one known stays Open-Meteo's.
    assert told["wind_gusts_10m"][:17] == [20.0] + [80.0] * 10 + [70.0, 60.0, 50.0, 40.0, 30.0] + [20.0]
    assert json.dumps(wind) == before and told["sunrise"] == [6 * H]
    assert SEAM_FADE_HOURS == 6


def test_the_passage_is_never_an_impossible_wind() -> None:
    calm = with_wind_of_place(open_meteo(speed=10.0, gust=12.0), of_place(9, 40.0, 0.0, 41.0))
    strong = with_wind_of_place(open_meteo(speed=30.0, gust=31.0), of_place(9, 1.0, 0.0, 2.0))
    falling = open_meteo(speed=30.0, gust=31.0)  # a gust of 60 at the last hour, that the next ones do not have
    falling["wind_gusts_10m"][10] = 60.0
    dropped = with_wind_of_place(falling, of_place(9, 40.0, 0.0, 41.0))
    assert dropped["wind_gusts_10m"][11] == dropped["wind_speed_10m"][10] == 38.3
    lull = open_meteo(speed=2.0)  # and a wind of 30 that falls at once
    lull["wind_speed_10m"][9] = 30.0
    for told in (calm, strong, dropped, with_wind_of_place(lull, of_place(9, 1.0, 0.0, 2.0))):
        for i in range(47):
            assert 0 <= told["wind_speed_10m"][i] and 0 <= told["wind_direction_10m"][i] < 360
            assert i < 10 or told["wind_gusts_10m"][i + 1] >= told["wind_speed_10m"][i]


def test_hours_that_open_meteo_does_not_have() -> None:
    wind = open_meteo(hours=12)
    wind["wind_speed_10m"][11] = wind["wind_direction_10m"][11] = wind["wind_gusts_10m"][11] = None
    told = with_wind_of_place(wind, of_place(9, 40.0, 350.0, 80.0))
    assert told["wind_speed_10m"][9:] == [40.0, 35.0, None] and told["wind_gusts_10m"][9:] == [80.0, 80.0, None]
    beyond = with_wind_of_place(wind, of_place(40, 40.0, 350.0, 80.0))
    assert beyond["wind_speed_10m"] == [40.0] * 12 and beyond["wind_gusts_10m"] == [20.0] + [80.0] * 11


def hour(t: int, **changes: Any) -> HourlyWeatherPoint:
    return HourlyWeatherPoint(time_utc=t * H, **({"wind_kmh": 30.0, "wind_deg": 200, "wind_gust_kmh": 50.0} | changes))


def test_the_hours_stop_at_the_first_one_that_lacks_something() -> None:
    now = 100 * H + 1800
    whole = [hour(t) for t in range(76, 200)]
    place = wind_of_place({"hourly_all": whole, "attribution": CREDIT}, now)
    assert place is not None and place.last == 171 * H and min(place.hours) == 76 * H  # 72 hours, as the weather tells them
    for name in ("wind_kmh", "wind_deg", "wind_gust_kmh"):
        short = wind_of_place({"hourly_all": [hour(t, **({name: None} if t == 103 else {})) for t in range(100, 200)]}, now)
        assert short is not None and sorted(short.hours) == [100 * H, 101 * H, 102 * H]
        assert wind_of_place({"hourly_all": [hour(t, **({name: None} if t == 100 else {})) for t in range(100, 200)]}, now) is None
    assert wind_of_place({}, now) is None


async def test_a_hole_in_the_hours_of_the_gateway(tmp_path: Path) -> None:
    world = World()
    world.hole = HOUR + 5 * H
    beach = told_by((await page(world.service(tmp_path))).hours)
    assert beach[HOUR + 3 * H][0] > 40 and beach[HOUR + 12 * H] == (10.0, 90, 20.0)
    assert beach[HOUR + 4 * H][0] > beach[HOUR + 6 * H][0] > beach[HOUR + 8 * H][0] > 10


# ------------------------------------------------------------------------------------------------------------- without Météo-France


@pytest.mark.parametrize("fault", ["gateway_down", "stale"])
async def test_without_the_gateway_the_wind_is_what_it_was(fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    setattr(world, fault, True)
    service = world.service(tmp_path)
    beach, listed = await page(service), await surf.overview(service.surf, clock.wall())
    with monkeypatch.context() as patch:
        patch.setenv("VIGIE_SURF_WIND_METEOFRANCE", "0")
        patch.setattr(surf, "_overview_memo", None)
        off = World().service(tmp_path)
        assert off.surf.near_wind is None
        before, listed_before = await page(off), await surf.overview(off.surf, clock.wall())
    assert beach == before and listed == listed_before
    assert set(told_by(beach.hours[:-1]).values()) == {(10.0, 90, 20.0)} and CREDIT not in beach.attribution


async def test_a_gateway_that_hangs_holds_no_page_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(beach_wind, "WAIT_S", 0.02)
    world, answers = World(), asyncio.Event()
    service = world.service(tmp_path)
    simulated = world.gateway

    async def slow(request: httpx.Request) -> httpx.Response:
        await answers.wait()
        return await simulated(request)

    service.meteofrance_weather._external_client = httpx.AsyncClient(transport=httpx.MockTransport(slow))
    beach, listed = await page(service), await surf.overview(service.surf, clock.wall())
    assert told_by(beach.hours)[HOUR] == (10.0, 90, 20.0) and listed.spots[0].now.wind.speed_kmh == 10.0
    answers.set()  # the reads went on: the next visitor has them, without another request
    for _ in range(200):
        await asyncio.sleep(0.002)
        if service.surf.near_wind._every and not service.surf.near_wind._late:
            break
    asked = simulated.count
    assert told_by((await page(service)).hours)[HOUR][0] > 40
    assert (await surf.overview(service.surf, clock.wall())).spots[0].now.wind.speed_kmh > 40
    assert simulated.count == asked


@pytest.mark.parametrize("fault", ["refuse_wind", "garbled"])
async def test_without_the_two_other_models_the_wind_stays_that_of_the_weather(fault: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    turned_on(monkeypatch)
    world = World()
    setattr(world, fault, True)
    service = world.service(tmp_path)
    beach, listed = await page(service), await surf.overview(service.surf, clock.wall())
    point = await service.build_point_response(*PLACES[SPOT], device_type=DeviceType.WEB, compact=False)
    weather, sea = told_by(point.hourly), told_by(beach.hours)
    assert {t: sea[t] for t in weather} == weather and listed.spots[0].now.wind == beach.hours[0].wind
    assert CREDITS["gusts_of_several_models"].text not in beach.attribution


@pytest.mark.parametrize("fault", ["refuse_wind", "garbled"])
async def test_the_two_other_models_silent_for_a_moment(fault: str, beaches: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """What they said last stands in, on the list as on the page, and they are asked again after five minutes, not after an hour."""
    turned_on(monkeypatch)
    world = World()
    service = world.service(tmp_path)
    first = await every_hour(service)
    without = World()
    without.refuse_wind = True
    alone = await every_hour(without.service(tmp_path))
    assert first[SPOT][0] != alone[SPOT][0]  # the two models do change what is told here
    later(beaches, monkeypatch, TTL_S + 1)
    setattr(world, fault, True)
    for spot, (listed, of_page) in (await every_hour(service)).items():
        assert listed == of_page
        the_day_after = range(rain.MIDNIGHT + 2 * 86400, rain.MIDNIGHT + 3 * 86400, H)
        assert [listed[t] for t in the_day_after] == [first[spot][0][t] for t in the_day_after] != [alone[spot][0][t] for t in the_day_after]
    asked = world.lists()
    setattr(world, fault, False)
    later(beaches, monkeypatch, RETRY_S + 1)
    await every_hour(service)
    assert world.lists() == asked + 1


async def test_what_the_two_other_models_said_is_forgotten_after_six_hours(beaches: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    turned_on(monkeypatch)
    world = World()
    service = world.service(tmp_path)
    points = tuple((spot, *place) for spot, place in PLACES.items())
    several = CREDITS["gusts_of_several_models"].text
    for hours, still in ((0, True), (5, True), (2, False)):
        world.refuse_wind = hours > 0
        later(beaches, monkeypatch, hours * H)
        listed, of_page = (await service.surf.near_wind.at_every(points))[SPOT], await service.surf.near_wind.at(*PLACES[SPOT])
        assert (several in listed.attribution, several in of_page.attribution) == (still, still)


async def test_after_midnight_the_list_and_the_page_tell_the_same_days(beaches: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The several models tell tomorrow and the days after it: at midnight these are other days."""
    turned_on(monkeypatch)
    service = World().service(tmp_path)
    later(beaches, monkeypatch, rain.MIDNIGHT + 86400 - 600 - beaches.time())
    before = await every_hour(service)
    later(beaches, monkeypatch, 1200)
    after = await every_hour(service)
    assert all(listed == of_page for listed, of_page in before.values())
    end = rain.MIDNIGHT + 86400 + 70 * H  # the page still reads the hours of ten to midnight, which end one hour sooner
    for spot, (listed, of_page) in after.items():
        told = {t: wind for t, wind in listed.items() if t < end}
        assert len(told) == 70 and told == {t: wind for t, wind in of_page.items() if t < end}
        assert any(wind != before[spot][0][t] for t, wind in told.items())


async def test_more_beaches_than_a_request_takes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    turned_on(monkeypatch)
    monkeypatch.setattr(beach_wind, "PLACES_A_REQUEST", 1)
    world = World()
    told = await every_hour(world.service(tmp_path))
    assert world.lists() == 0 and all(listed == of_page for listed, of_page in told.values())
    assert told[FAR][0][HOUR][0] > told[SPOT][0][HOUR][0] + 4


async def test_the_setting_puts_the_wind_back_and_asks_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert enabled({}) and enabled({"VIGIE_SURF_WIND_METEOFRANCE": "1"}) and not enabled({"VIGIE_SURF_WIND_METEOFRANCE": "0"})
    monkeypatch.setenv("VIGIE_SURF_WIND_METEOFRANCE", "off")
    world = World()
    service = world.service(tmp_path)
    beach = await page(service)
    await surf.overview(service.surf, clock.wall())
    assert set(told_by(beach.hours[:-1]).values()) == {(10.0, 90, 20.0)} and world.gateway.count == 0
    without_gateway = make_service(tmp_path / "none.db", surf=SurfForecastCollector(http_client=world.surf.client()))
    assert without_gateway.surf.near_wind is None


# ------------------------------------------------------------------------------------------------------------- how many reads


async def test_a_day_of_visitors_costs_each_server_one_read_an_hour(with_means: bool, beaches: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)
    surfing = 0
    for step in range(144):
        monkeypatch.setattr(rain, "NOW", int(beaches.time()))
        await asyncio.gather(*(surf.overview(service.surf, clock.wall()) for _ in range(20)))
        surfing = max(surfing, step)
        beaches.advance(600)
    assert 24 <= world.lists() <= 25 and world.reads() == (world.lists() if with_means else 0)  # every hour, and at midnight
    nodes = [request.url.params["latitude"].split(",") for request in world.gateway.requests]
    assert all(len(lats) == 2 for lats in nodes)  # one place for the two beaches of a cell
    assert surfing == 143 and sum("marine" not in r.url.host for r in world.surf.requests) <= 9  # the surf's own requests: as before


async def test_a_page_reads_the_entries_of_the_weather(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_WIND_DIRECTION_MEAN", "1")
    world = World()
    service = world.service(tmp_path)
    await service.build_point_response(*PLACES[SPOT], device_type=DeviceType.WEB, compact=False)
    asked, models = world.gateway.count, world.reads()
    await asyncio.gather(*(page(service, spot) for spot in (SPOT, PEER) for _ in range(5)))
    assert (world.gateway.count, world.reads()) == (asked, models)


async def test_a_list_that_only_reads_what_is_kept_asks_nothing(tmp_path: Path) -> None:
    world = World()
    service = world.service(tmp_path)
    points = tuple((spot, *place) for spot, place in PLACES.items())
    assert await service.surf.near_wind.at_every(points, cache_only=True) == {} and world.gateway.count == 0
    first = await service.surf.fetch_all("wind", points)
    kept = await service.surf.fetch_all("wind", points, cache_only=True)
    assert kept[0] is first[0] and world.lists() == 1  # the same object: the overviews are not worked out again


async def test_a_failure_keeps_the_last_list_for_three_hours_and_is_not_asked_at_once(beaches: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    world = World()
    service = world.service(tmp_path)

    async def now_told() -> float:
        return (await surf.overview(service.surf, clock.wall())).spots[0].now.wind.speed_kmh

    assert await now_told() > 40
    world.gateway_down = True
    beaches.advance(TTL_S + 1)
    assert await now_told() > 40
    asked = world.gateway.count
    beaches.advance(RETRY_S - 2)
    await now_told()
    assert world.gateway.count == asked
    beaches.advance(KEEP_S - TTL_S - RETRY_S + 2)
    assert await now_told() == 10.0
    world.gateway_down = False
    monkeypatch.setattr(rain, "NOW", int(beaches.time()) + 3600)
    beaches.advance(3600)
    assert await now_told() > 40


# ------------------------------------------------------------------------------------------------------------- what does not move


async def test_the_archive_keeps_the_wind_of_open_meteo(tmp_path: Path) -> None:
    service = World().service(tmp_path)
    kept: list[dict[str, Any]] = []
    service.surf.on_fetched = lambda kind, answers: kept.extend(answers.values()) if kind == "wind" else None
    await page(service)
    await surf.overview(service.surf, clock.wall())
    assert len(kept) == 1 + len(PLACES)
    assert all(set(wind["wind_speed_10m"]) == {10.0} and "of_place" not in wind for wind in kept)


async def test_the_reads_of_the_beaches_are_not_counted_among_the_answers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    turned_on(monkeypatch)
    noted: list[Any] = []
    monkeypatch.setattr(means_told, "note", lambda *said: noted.append(said))
    service = World().service(tmp_path)
    await page(service)
    await surf.overview(service.surf, clock.wall())
    assert noted == []
    await service.build_point_response(*PLACES[SPOT], device_type=DeviceType.WEB, compact=False)
    assert {said[0] for said in noted} >= {"wind_direction", "gusts"}


@pytest.mark.parametrize(("last", "model"), [(20, stations.WIND_OF_PLACE), (3, stations.WIND_MODEL)])
async def test_a_station_is_compared_with_the_wind_told_and_names_it(last: int, model: str) -> None:
    class Told:
        async def fetch_wind(self, *_: Any) -> tuple[dict[str, Any], bool]:
            return with_wind_of_place(open_meteo(), of_place(last, 40.0, 350.0, 80.0)), False

    measure = StationMeasure(measured_utc=10 * H, measured_at="", age_minutes=0, wind_speed_kmh=42.0, wind_gust_kmh=70.0)
    compared = await stations._compare_with_forecast(Told(), surf.find_spot(SPOT), measure)  # type: ignore[arg-type]
    assert compared.wind_model == model
    assert (compared.model_wind_speed_kmh, compared.model_wind_gust_kmh) == ((40.0, 80.0) if last == 20 else (10.0, 20.0))


def test_the_simulated_french_model_is_the_one_asked() -> None:
    assert FRENCH == beach_wind.MODELS and flat(1.0, 2.0)(0, 0) == (1.0, 2.0)
