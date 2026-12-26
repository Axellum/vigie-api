"""One caller gets at most a share of the call budget of a provider asked place by place (``app/callers.py``, ``CallerShares``).

Zero network calls: every provider is simulated with ``httpx.MockTransport`` or mocked.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Optional
from unittest.mock import AsyncMock

import httpx
import pytest

from app import callers, metrics
from app.callers import caller_of, current_caller, for_everyone, reading_for
from app.collectors import base
from app.collectors.base import BaseCollector, CollectorUnavailableError, reading_ahead
from app.collectors.budget import (
    DEFAULT_CALLER_SHARE,
    QUOTAS,
    SHORT_WINDOW_SHARE,
    CallBudget,
    CallerShareError,
    CallerShares,
    Limit,
    Quota,
    caller_share_from_env,
)
from app.collectors.eclipse_clouds import EclipseCloudsCollector
from app.collectors.flood_air import OpenMeteoAirQualityCollector
from app.collectors.georisques import GeorisquesCollector
from app.collectors.marine import OpenMeteoMarineCollector
from app.collectors.meteo_gateway import MeteoGatewayRainCollector
from app.collectors.meteofrance_ensemble import MeteoFranceEnsembleCollector
from app.collectors.meteofrance_forests import MeteoFranceForestsCollector
from app.collectors.meteofrance_overseas import MeteoFranceOverseasCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.collectors.meteofrance_shortterm import MeteoFranceShortTermCollector
from app.collectors.meteofrance_station_daily import MeteoFranceStationDailyCollector
from app.collectors.radar_half_hour import RadarHalfHourCollector
from app.collectors.vigieau import VigiEauCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CircuitState
from app.services.place_risks import query_place_risks
from tests.conftest import World
from tests.helpers import Provider, SimClock, make_service
from tests.test_eclipses import odds_answer
from tests.test_place_risks import NIMES, _georisques
from tests.test_point_elevation import CHAMONIX, open_meteo_router
from tests.test_tides_official import BERGEN, NOW, CoopsApi, KartverketApi

DAY_S = 86_400
AQI_PAYLOAD = {"current": {"european_aqi": 31, "us_aqi": 42, "pm10": 14.0, "pm2_5": 8.0, "uv_index": 3.0, "dust": 1.0}}
ONE = caller_of("192.0.2.1")
OTHER = caller_of("192.0.2.2")
assert ONE is not None and OTHER is not None


def quota(*limits: tuple[int, float]) -> Quota:
    return Quota("test", tuple(Limit(window_s, calls) for window_s, calls in limits), "https://example.test/quota")


class _Places(BaseCollector[int]):
    """A provider asked place by place, one request of weight 1 a place."""

    reads_a_place = True
    read_weight = 1.0
    call_cost = 1.0

    own_instance = False

    def __init__(self, provider: Provider, calls: float = 10, share: float = 0.3) -> None:
        super().__init__(provider_id="caller_shares_test", name="Places", domain="weather", ttl_seconds=600, http_client=provider.client())
        self.budget = CallBudget(quota((DAY_S, calls)), fraction=1.0, caller_share=share)
        self.apart = CallBudget(quota((DAY_S, calls)), fraction=1.0, caller_share=share)

    @property
    def asks_own_instance(self) -> bool:
        return self.own_instance

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> int:
        if kwargs.get("apart"):
            await self._get(client, "https://provider.example.test/", budget=self.apart)
            return 2
        if kwargs.get("wait") is not None:
            await kwargs["wait"].wait()
        if kwargs.get("free"):
            return 0  # answered by our own instance: nothing is spent
        for _ in range(int(kwargs.get("requests", 1))):
            await self._get(client, "https://provider.example.test/")
            if kwargs.get("then") is not None:
                await kwargs["then"].wait()
        return 1


async def places(collector: BaseCollector[int], caller: Optional[bytes], *keys: str, **kwargs: Any) -> list[bool]:
    """Ask for each place one after the other; whether each one was answered."""
    served = []
    with reading_for(caller):
        for key in keys:
            try:
                await collector.fetch_ex(key, **kwargs)
                served.append(True)
            except CollectorUnavailableError:
                served.append(False)
    return served


def used(shares: Optional[CallerShares], caller: bytes) -> float:
    assert shares is not None
    use = shares._used.get(caller)
    return 0.0 if use is None else max(window.weight(0.0) for window in use.windows)


# ---------------------------------------------------------------------------------------------- the share of a caller


async def test_a_caller_past_its_share_is_refused_and_the_others_are_not(sim_clock: SimClock) -> None:
    provider = Provider({})
    collector = _Places(provider)  # 10 requests a day, 3 for one caller

    assert await places(collector, ONE, "a", "b", "c", "d", "e") == [True, True, True, False, False]
    assert await places(collector, OTHER, "d", "e") == [True, True]
    assert await places(collector, ONE, "d", "e") == [True, True]  # held by the cache now: it costs nothing to anyone
    assert provider.count == 5
    sim_clock.advance(DAY_S)
    assert await places(collector, ONE, "f") == [True]  # the day has slid


async def test_a_request_without_a_proxy_has_no_share(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    assert await places(collector, None, *"abcdefghijkl") == [True] * 10 + [False] * 2  # the whole budget, and nothing past it


async def test_a_refusal_is_the_caller_s_alone(sim_clock: SimClock) -> None:
    """Nothing is noted about the provider nor about the place, and the refusal is counted apart, without the caller."""

    def refusals(name: str) -> float:
        return metrics.REGISTRY.get_sample_value(name, {"provider": "caller_shares_test"}) or 0.0

    provider = Provider({})
    collector = _Places(provider)
    names = ("vigie_api_provider_caller_refusals_total", "vigie_api_provider_budget_refusals_total")
    before = [refusals(name) for name in names]
    await places(collector, ONE, "a", "b", "c", "d")

    assert [refusals(name) - held for name, held in zip(names, before, strict=True)] == [1, 0]
    assert collector.consecutive_failures == 0 and collector.circuit_state == CircuitState.CLOSED
    assert collector.get_health().quota.exhausted is False  # type: ignore[union-attr]
    assert "d" not in collector._inflight and provider.count == 3


async def test_past_its_share_a_caller_gets_the_expired_answer_marked_stale(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    await places(collector, ONE, "a", "b", "c")
    sim_clock.advance(601)
    with reading_for(ONE):
        assert (await collector.fetch_ex("a")).stale is True
    assert collector._cache["a"].read_failed_at is None  # the provider did not fail
    with reading_for(OTHER):
        assert (await collector.fetch_ex("a")).stale is False


async def test_the_answer_served_while_it_is_read_again_is_said_stale_when_it_is_not(sim_clock: SimClock) -> None:
    provider = Provider({})
    collector = _Places(provider)
    collector.refresh_behind_s = 3_600.0  # type: ignore[misc]
    await places(collector, ONE, "a", "b", "c")
    sim_clock.advance(601)
    with reading_for(ONE):
        assert (await collector.fetch_ex("a")).stale is True
    assert collector._inflight == {} and provider.count == 3
    with reading_for(OTHER):
        assert (await collector.fetch_ex("a")).stale is False  # read again behind this one
    await asyncio.gather(*collector._inflight.values())
    assert provider.count == 4


async def test_a_read_another_caller_started_is_waited_for(sim_clock: SimClock) -> None:
    provider = Provider({})
    collector = _Places(provider)
    await places(collector, ONE, "a", "b", "c")
    theirs = asyncio.create_task(places(collector, OTHER, "d"))
    await asyncio.sleep(0)
    assert await places(collector, ONE, "d") == [True]
    assert await theirs == [True] and provider.count == 4
    assert (used(collector.budget.callers, ONE), used(collector.budget.callers, OTHER)) == (3.0, 1.0)


async def test_a_burst_does_not_go_past_the_share(sim_clock: SimClock) -> None:
    provider = Provider({})
    collector = _Places(provider, calls=100, share=0.1)
    with reading_for(ONE):
        answers = await asyncio.gather(*(collector.fetch_ex(f"cell{i}") for i in range(60)), return_exceptions=True)
    assert provider.count == 10 == sum(not isinstance(answer, BaseException) for answer in answers)


async def test_a_burst_of_reads_of_several_requests_does_not_either(sim_clock: SimClock) -> None:
    """What a read has yet to ask stays reserved after its first request."""
    provider, then = Provider({}), asyncio.Event()
    collector = _Places(provider, calls=100, share=0.2)
    collector.read_weight = 5.0  # type: ignore[misc]
    first = [asyncio.create_task(places(collector, ONE, f"cell{i}", requests=5, then=then)) for i in range(4)]
    while provider.count < 4:
        await asyncio.sleep(0)
    assert await places(collector, ONE, "one more", requests=5) == [False]  # 4 requests counted, 16 to come
    then.set()
    assert await asyncio.gather(*first) == [[True]] * 4 and provider.count == 20
    assert await places(collector, OTHER, "elsewhere", requests=5) == [True]


async def test_a_request_in_a_budget_of_its_own_is_not_counted_in_the_share(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    assert await places(collector, ONE, "a", "b", "c", "d", apart=True) == [True] * 4
    assert used(collector.budget.callers, ONE) == 0.0 == used(collector.apart.callers, ONE)


async def test_every_request_of_a_read_is_counted_in_the_share(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    await places(collector, ONE, "a", requests=3)
    assert used(collector.budget.callers, ONE) == 3.0
    assert await places(collector, ONE, "b") == [False]


async def test_what_costs_nothing_is_not_counted(sim_clock: SimClock) -> None:
    """The reads our own instance answers, and the requests the budget of the provider refused."""
    collector = _Places(Provider({}))
    assert all(await places(collector, ONE, *(f"cell{i}" for i in range(50)), free=True))
    assert collector.budget.callers is not None and len(collector.budget.callers) == 0

    spent = _Places(Provider({}), calls=1)
    assert await places(spent, None, "a") == [True]
    assert await places(spent, ONE, "b") == [False]
    assert spent.budget.callers is not None and len(spent.budget.callers) == 0


async def test_past_its_share_a_caller_still_has_what_our_own_instance_answers(
    sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider = Provider({})
    collector = _Places(provider)
    collector.own_instance = True
    assert await places(collector, ONE, "a", "b", "c") == [True] * 3  # the public API, asked in the place of our instance
    assert await places(collector, ONE, "d", "e", free=True) == [True] * 2
    noted: list[str] = []
    monkeypatch.setattr(base, "note_refusal", lambda: noted.append("no-store"))
    assert await places(collector, ONE, "f") == [False]  # the public API again: the share is used up
    assert noted == ["no-store"]
    assert provider.count == 3 and collector.budget_refusals == 0
    assert collector.consecutive_failures == 0 and collector.circuit_state == CircuitState.CLOSED
    assert await places(collector, OTHER, "f") == [True]


async def test_who_joins_a_read_refused_on_its_way_asks_in_its_own_name(sim_clock: SimClock) -> None:
    provider, wait = Provider({}), asyncio.Event()
    collector = _Places(provider)
    collector.own_instance = True
    await places(collector, ONE, "a", "b", "c")
    refused = asyncio.create_task(places(collector, ONE, "d", wait=wait))
    await asyncio.sleep(0)
    joined = [asyncio.create_task(places(collector, caller, "d", wait=wait)) for caller in (OTHER, None, ONE)]
    await asyncio.sleep(0)
    assert len(collector._inflight) == 1
    wait.set()
    assert await refused == [False]
    assert [await task for task in joined[:2]] == [[True], [True]]
    assert await joined[2] == [True]  # the one past its share joins what the others read
    assert provider.count == 4 and used(collector.budget.callers, ONE) == 3.0


async def test_those_refused_on_their_way_do_not_ask_our_own_instance_one_after_the_other(sim_clock: SimClock) -> None:
    """It has just given no answer: asked again by each of them in turn, it would make the next caller wait behind them all."""
    provider, asked = Provider({}), 0

    class Counting(_Places):
        async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> int:
            nonlocal asked
            asked += 1
            return await super()._collect(client, **kwargs)

    collector = Counting(provider)
    collector.own_instance = True
    await places(collector, ONE, "a", "b", "c")
    asked = 0
    refused = [asyncio.create_task(places(collector, ONE, "d")) for _ in range(20)]
    other = asyncio.create_task(places(collector, OTHER, "d"))
    assert await asyncio.gather(*refused) == [[False]] * 20 and await other == [True]
    assert asked == 2 and provider.count == 4


async def test_a_refusal_on_its_way_leaves_the_entry_held_as_it_was(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    collector.own_instance = True
    await places(collector, ONE, "a", "b", "c")
    sim_clock.advance(601)
    with reading_for(ONE):
        assert (await collector.fetch_ex("a")).stale is True
    assert collector._cache["a"].read_failed_at is None


@pytest.mark.parametrize("name", ["forecast", "air", "sea"])
async def test_the_open_meteo_collectors_know_an_instance_of_our_own(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    kind = {"forecast": OpenMeteoCollector, "air": OpenMeteoAirQualityCollector, "sea": OpenMeteoMarineCollector}[name]
    assert kind().asks_own_instance is False
    monkeypatch.setattr(kind, "BASE_URL", "http://open-meteo.internal/v1/x")
    collector = kind()
    collector.BASE_URL = "http://open-meteo.internal/v1/x"
    assert collector.asks_own_instance is True


async def test_past_its_share_a_caller_has_the_weather_of_our_own_instance(sim_clock: SimClock, tmp_path: Path) -> None:
    """And when that instance fails, its refusal holds back neither the place, nor the hours, nor the freezing levels of the others."""
    own_answers, public = open_meteo_router(), open_meteo_router()
    down = False

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host != "open-meteo.internal":
            return public.answer(request)  # type: ignore[no-any-return, operator]
        if down:
            raise httpx.ConnectError("down", request=request)
        return own_answers.answer(request)  # type: ignore[no-any-return, operator]

    client = httpx.AsyncClient(transport=httpx.MockTransport(answer))
    weather = OpenMeteoCollector(http_client=client)
    weather.BASE_URL = "http://open-meteo.internal/v1/forecast"
    service = make_service(tmp_path / "own.db", open_meteo=weather)
    shares = weather.budget.callers
    assert shares is not None
    shares._add(ONE, 1_800.0, sim_clock.now)
    sim_clock.advance(7_200)
    with reading_for(ONE):
        served = (await service.build_points_response([CHAMONIX])).places[0]
    assert served.weather_provider == "Open-Meteo" and served.hourly
    assert used(shares, ONE) == 1_800.0

    down = True
    elsewhere = (CHAMONIX[0] + 2, CHAMONIX[1])
    with reading_for(ONE):
        refused = (await service.build_points_response([elsewhere])).places[0]
        assert await weather.fetch_freezing_levels(*elsewhere) == {}
    assert refused.weather_provider != "Open-Meteo"
    assert weather._freezing_failed_until == {} and weather._hourly_failed_until == {} and weather.consecutive_failures == 0
    with reading_for(OTHER):
        served = (await service.build_points_response([elsewhere])).places[0]
    assert served.weather_provider == "Open-Meteo" and served.hourly and used(shares, OTHER) > 0


async def test_what_is_read_for_everyone_or_ahead_is_in_nobody_s_share(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    with reading_for(ONE):
        with for_everyone():
            await collector.fetch_ex("a")
        with reading_ahead():
            await collector.fetch_ex("b")
        assert current_caller() == ONE
    assert used(collector.budget.callers, ONE) == 0.0


async def test_a_collector_that_serves_everyone_has_no_share(sim_clock: SimClock) -> None:
    collector = _Places(Provider({}))
    collector.reads_a_place = False  # type: ignore[misc]
    assert await places(collector, ONE, *"abcdefghij") == [True] * 10


# ---------------------------------------------------------------------------------------------- the bounds


def test_the_bounds_of_open_meteo() -> None:
    """9,000 a day, 4,500 an hour, 540 a minute: a fifth of the day and of the hour, 65 % of the minute."""
    budget = CallBudget(QUOTAS["open_meteo_hd"])
    assert budget.callers is not None
    assert budget.callers._bounds == pytest.approx([1_800, 900, 351])
    assert (DEFAULT_CALLER_SHARE, SHORT_WINDOW_SHARE) == (0.2, 0.65)
    larger = CallBudget(QUOTAS["open_meteo_hd"], caller_share=0.8).callers
    assert larger is not None and larger._bounds == pytest.approx([7_200, 3_600, 432])  # the minute is never given less than the rest


def test_a_caller_with_nothing_counted_is_never_refused() -> None:
    shares = CallerShares((Limit(DAY_S, 10),), 1.0, 0.1)
    read = shares.start(ONE, 5.0, 0.0)  # heavier than the share: else this caller would never be answered
    with pytest.raises(CallerShareError):
        shares.start(ONE, 0.1, 0.0)
    read.end()
    shares.start(ONE, 5.0, 0.0)


def test_a_window_with_nothing_left_in_it_refuses_nothing() -> None:
    shares = CallerShares((Limit(60, 8), Limit(DAY_S, 1_000)), 1.0, 0.5)  # 4 a minute, and a read that weighs 5
    for second in (0.0, 100.0):
        read = shares.start(ONE, 5.0, second)
        read.charge(5.0, second)
        read.end()
    with pytest.raises(CallerShareError):
        shares.start(ONE, 5.0, 120.0)


def test_a_read_under_way_is_not_counted_twice() -> None:
    shares = CallerShares((Limit(DAY_S, 10),), 1.0, 0.3)
    for _ in range(3):  # none has ended: what each one spent replaces what was reserved for it
        shares.start(ONE, 1.0, 0.0).charge(1.0, 0.0)
    with pytest.raises(CallerShareError):
        shares.start(ONE, 1.0, 0.0)


def test_the_callers_held_are_those_of_the_longest_window() -> None:
    shares = CallerShares((Limit(100, 1_000),), 1.0, 0.2)
    for second in range(1_000):
        read = shares.start(second.to_bytes(4, "big"), 1.0, float(second))
        read.charge(1.0, float(second))
        read.end()
    assert len(shares) == 100


def test_a_read_that_ends_gives_back_its_own_reservation_only() -> None:
    shares = CallerShares((Limit(100, 10),), 1.0, 1.0)
    reads = [shares.start(ONE, 4.0, 0.0) for _ in range(2)]
    shares.start_free_only(ONE).end()  # reserves nothing, and is not one of those counted
    reads[0].end()
    assert (shares._used[ONE].reading, shares._used[ONE].reserved) == (1, 4.0)
    with pytest.raises(CallerShareError):
        shares.start(ONE, 7.0, 0.0)
    reads[1].end()
    assert len(shares) == 0


def test_a_caller_whose_reads_overlapped_is_forgotten_like_the_others() -> None:
    """Weights such as 1.1 and 1.7, given back in any order, leave nothing reserved that would hold the caller, and those after it."""
    shares = CallerShares((Limit(100, 1_000),), 1.0, 0.2)
    for second in range(1_000):
        reads = [shares.start(second.to_bytes(4, "big"), 1.5, float(second)) for _ in range(6)]
        for read, weight in zip(reads, (1.1, 1.7, 1.0, 1.1, 1.7, 1.3), strict=True):
            read.charge(weight, float(second))
        assert shares._used[second.to_bytes(4, "big")].reading == 6
        for read in reads:
            read.end()
        assert shares._used[second.to_bytes(4, "big")].reserved == 0.0
    assert len(shares) == 100


@pytest.mark.parametrize(("raw", "expected"), [("", 0.2), ("0.5", 0.5), ("1", 1.0), ("0", 0.2), ("1.5", 0.2), ("-1", 0.2), ("abc", 0.2), ("nan", 0.2)])
def test_the_share_from_the_environment(monkeypatch: pytest.MonkeyPatch, raw: str, expected: float) -> None:
    monkeypatch.setenv("VIGIE_CALLER_SHARE", raw)
    assert caller_share_from_env() == expected
    shares = OpenMeteoAirQualityCollector(http_client=Provider({}).client()).budget.callers
    assert (shares is None) if expected == 1.0 else (shares is not None and shares.share == expected)


# The providers with a call budget that are asked the position (or the cell, the town, the station) of whoever asks: one caller has a
# share of it.
FOR_ITS_CALLER = {
    "open_meteo_hd",
    "open_meteo_aqi",
    "open_meteo_flood",
    "open_meteo_marine",
    "open_meteo_eclipse_clouds",
    "vigieau",
    "georisques",
    "coops_tides",
    "kartverket_tides",
    "meteofrance_piaf",
    "meteofrance_shortterm",
    "meteofrance_radar_nowcast",
    "meteofrance_overseas",
    "meteofrance_ensemble",
    "meteofrance_station_daily",
}
# Those asked a list, a map or a file that serves everyone, or the few places of a fixed list (stations, massifs, departments, spots);
# and MET Norway, the fallback of who has no share left: its only limit is of a second, over before the next request of anybody.
FOR_EVERYONE = {
    "candhis_tr", "coops_sea_level", "dmi_sea_level", "dmi_stations", "dwd_lightning", "dwd_rain_forecast", "dwd_stations", "eccc_alerts",
    "eccc_swob", "ecmwf_opendata", "eumetsat_cloud_mask", "fmi_sea_level", "fmi_stations", "geosphere_tawes", "geosphere_warnings", "kartverket_sea_level",
    "knmi_stations", "knmi_warnings", "met_norway_fallback", "meteofrance_bra", "meteofrance_buoys", "meteofrance_cloud_field",
    "meteofrance_forests", "meteofrance_lightning", "meteofrance_obs", "meteofrance_radar", "meteofrance_rain_field",
    "meteofrance_rain_nowcast", "meteofrance_uv", "meteofrance_vigilance", "meteofrance_vigilance_overseas", "meteofrance_wind_field",
    "meteoswiss_smn", "nasa_firms", "nasa_gibs_imerg", "noaa_gfs", "open_meteo_surf", "rainviewer_radar", "towns_weather", "travel_gb",
    "wmo_swic",
}  # fmt: skip


def test_every_budget_is_shared_between_callers_or_serves_everyone(tmp_path: Path) -> None:
    """A provider that gets a call budget is put in one list or the other, and its collector says the same (``reads_a_place``)."""
    assert FOR_ITS_CALLER | FOR_EVERYONE == set(QUOTAS) and not FOR_ITS_CALLER & FOR_EVERYONE
    gateway: list[BaseCollector[Any]] = [
        kind("http://gateway.example.test")
        for kind in (
            MeteoGatewayRainCollector,
            MeteoFranceShortTermCollector,
            RadarHalfHourCollector,
            MeteoFranceOverseasCollector,
            MeteoFranceEnsembleCollector,
            MeteoFranceStationDailyCollector,
            MeteoFranceRadarCollector,
            MeteoFranceForestsCollector,
        )
    ]
    collectors = [*make_service(tmp_path / "flags.db").get_all_collectors(), *gateway]
    with_budget = {c.provider_id: c for c in collectors if c.budget.quota is not None}
    assert set(with_budget) >= FOR_ITS_CALLER
    for provider_id, collector in with_budget.items():
        assert collector.reads_a_place is (provider_id in FOR_ITS_CALLER), provider_id
    of_open_meteo = [c for c in collectors if c.reads_a_place and c.provider_id.startswith("open_meteo")]
    assert len({id(c.budget.callers) for c in of_open_meteo}) == 1  # one quota, one share for all of them


async def test_a_read_of_several_requests_reserves_what_it_weighs(sim_clock: SimClock) -> None:
    """``read_weight`` of the collectors that ask more than once a place, or for several years at once, is what such a read weighs."""
    georisques = GeorisquesCollector(http_client=_georisques().client())
    clouds = EclipseCloudsCollector(http_client=Provider(answer=odds_answer).client())
    sim_clock.now = NOW - sim_clock.EPOCH
    kartverket, coops = KartverketApi().collector(), CoopsApi().collector()
    with reading_for(ONE):
        await query_place_risks(georisques, lat=NIMES[0], lon=NIMES[1])
        await clouds.fetch_climate(36.5, -6.3, 8, 2, 9, 2025)
        await kartverket.prediction(*BERGEN)
        stations = await coops.stations()
        assert used(coops.budget.callers, ONE) == 0.0  # the list of the stations is read for everyone
        await coops.prediction(next(station for station in stations if station.id == "8518750"))
    for collector, weight in ((georisques, 5.0), (clouds, 10.7143), (kartverket, 2.0), (coops, 2.0)):
        assert collector.budget.callers is not None
        use = collector.budget.callers._used[ONE]
        assert collector.read_weight == weight == max(window.weight(sim_clock.now) for window in use.windows)


async def test_the_drought_of_the_country_is_read_for_everyone(sim_clock: SimClock) -> None:
    drought = VigiEauCollector(http_client=Provider([]).client())
    with reading_for(ONE):
        await drought.fetch_departments()
        assert used(drought.budget.callers, ONE) == 0.0
        await drought.fetch_departments(date="2026-08-01")  # a date of one caller's choosing
    assert used(drought.budget.callers, ONE) == 1.0


# ---------------------------------------------------------------------------------------------- who the caller is


def test_a_caller_is_an_address_or_a_home_line() -> None:
    assert caller_of(None) is None and caller_of("") is None and caller_of(" , 192.0.2.1") is None
    assert caller_of("192.0.2.1") != caller_of("192.0.2.2")
    assert caller_of("192.0.2.1, 10.0.0.1") == caller_of(" 192.0.2.1 ")  # the first one, as the proxy of the project sets it
    assert caller_of("::ffff:192.0.2.1") == caller_of("192.0.2.1")
    assert caller_of("2001:db8:0:1200::1") == caller_of("2001:db8:0:12ff:ffff::9")  # one /56
    assert caller_of("2001:db8:0:1200::1") != caller_of("2001:db8:0:1300::1")
    assert caller_of("unknown") == caller_of("unknown") != caller_of("192.0.2.1")


def test_the_address_is_not_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    caller = caller_of("192.0.2.1")
    assert caller is not None and len(caller) == 16 and b"192" not in caller
    monkeypatch.setattr(callers, "_KEY", b"another start of the process")
    assert caller_of("192.0.2.1") != caller


# ---------------------------------------------------------------------------------------------- through the routes


def seen_by(mock: AsyncMock) -> set[Optional[bytes]]:
    """Make ``mock`` note the caller of each read; the set it fills."""
    seen: set[Optional[bytes]] = set()
    answer = mock.return_value

    async def noted(*_: Any, **__: Any) -> Any:
        seen.add(current_caller())
        return answer

    mock.side_effect = noted
    return seen


HERE = {"x-forwarded-for": "192.0.2.1"}


@pytest.mark.parametrize("path", ["/v1/point?lat=43.6&lon=3.9", "/v1/points?at=43.6,3.9", "/v1/pollens?lat=43.6&lon=3.9"])
def test_a_route_reads_a_place_for_its_caller(world: World, path: str) -> None:
    weather = seen_by(world.aggregator.open_meteo.fetch_point)  # type: ignore[arg-type]
    air = seen_by(world.aggregator.air_quality.fetch_air_quality)  # type: ignore[arg-type]
    assert world.client.get(path, headers=HERE).status_code == 200
    assert (weather | air) == {ONE}
    assert current_caller() is None


def test_the_screens_frame_reads_its_place_for_the_caller_and_the_zones_for_everyone(world: World) -> None:
    weather = seen_by(world.aggregator.open_meteo.fetch_point)  # type: ignore[arg-type]
    assert world.client.get("/v1/embedded/frame?lat=43.6&lon=3.9", headers=HERE).status_code == 200
    assert weather == {ONE, None}


def test_an_answer_its_share_reduced_is_for_no_cache(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    provider = _georisques()
    monkeypatch.setattr(world.aggregator, "georisques", GeorisquesCollector(http_client=provider.client()))
    monkeypatch.setattr(world.aggregator.georisques, "budget", CallBudget(quota((DAY_S, 5)), fraction=1.0, caller_share=0.5))

    def risks(lat: float, **headers: str) -> tuple[str, str]:
        answer = world.client.get("/v1/risks/place", params={"lat": lat, "lon": NIMES[1]}, headers=headers)
        assert answer.status_code == 200
        return answer.json()["status"], answer.headers["cache-control"]

    assert risks(NIMES[0], **HERE) == ("available", "public, max-age=86400")
    assert risks(NIMES[0] + 0.1, **HERE) == ("unavailable", "no-store")
    assert risks(NIMES[0] + 0.1) == ("unavailable", "public, max-age=300")  # the budget of the provider: the same for everyone
    assert risks(NIMES[0], **HERE) == ("available", "public, max-age=86400")  # held: nothing refused


def test_the_answer_kept_ready_is_read_for_everyone(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: set[Optional[bytes]] = set()
    real = world.aggregator.events

    async def noted(*args: Any, **kwargs: Any) -> Any:
        seen.add(current_caller())
        return await real(*args, **kwargs)

    monkeypatch.setattr(world.aggregator, "events", noted)
    assert world.client.get("/v1/events", headers=HERE).status_code == 200
    assert seen == {None}


@pytest.mark.parametrize(
    ("places", "weight"),
    [([(44.0 + i / 10, 4.0) for i in range(40)], 192), ([(51.6 + i % 8 / 5, 4.9 + i // 8 / 5) for i in range(40)], 344)],
    ids=["France", "the Netherlands, where a second model is asked by name"],
)
async def test_a_list_of_forty_new_places_fits_in_the_share_of_one_caller(
    sim_clock: SimClock, tmp_path: Path, places: list[tuple[float, float]], weight: int
) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "forty.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))
    with reading_for(ONE):
        answer = await service.build_points_response(places)
    assert all(place.weather_provider.startswith("Open-Meteo") and place.current is not None and place.hourly for place in answer.places)
    assert used(service.open_meteo.budget.callers, ONE) == pytest.approx(weight, abs=1)


async def test_past_its_share_a_caller_does_not_take_the_weather_of_the_others(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = open_meteo_router()
    service = make_service(tmp_path / "others.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))
    with reading_for(ONE):
        for start in range(4):
            await service.build_points_response([(44.0 + start * 4 + i / 10, 4.0) for i in range(40)])
    status = service.open_meteo.budget.status(0.0)
    assert status is not None and max(limit.used for limit in status.limits) <= 351 + 8  # 65 % of the minute, to within one read
    with reading_for(OTHER):
        answer = await service.build_points_response([CHAMONIX])
    assert answer.places[0].current is not None and answer.places[0].hourly
    assert service.open_meteo._freezing_failed_until == {} and service.open_meteo._hourly_failed_until == {}  # no place is held for it
