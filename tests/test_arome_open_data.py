"""The second way to AROME when the portal fails: the GRIB2 packages of data.gouv.fr read by ranges of bytes (ADR 0070).

The GRIB2 fixtures are real messages of the packages (run of 2026-11-30 03 UTC, ``SP1`` and ``SP2``, first group of steps) cut to a
small box with their CCSDS packing kept (``tests/fixtures/arome_open_data``); the store is simulated, nothing here touches the network.
"""

from __future__ import annotations

import functools
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

import eccodes
import httpx
import numpy as np
import pytest

from app.collectors import arome_open_data as aod
from app.collectors import meteofrance_cloud_field as cf
from app.collectors import meteofrance_rain_field as rf
from app.collectors import meteofrance_wind_field as wf
from app.collectors.budget import BudgetExhaustedError
from app.collectors.grib import DECODE_LOCK
from app.collectors.map_frames import RunMissingError
from tests.helpers import Provider, SimClock, decode_png_rgba

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "arome_open_data"
SAMPLE_KEY = "D" * 40
FIXTURE_RUN = datetime(2026, 11, 30, 3, tzinfo=timezone.utc)
RUN = datetime(2026, 11, 29, 9, tzinfo=timezone.utc)
STORE = "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt/"


def fixture(name: str) -> bytes:
    return (FIXTURES / f"arome-{name}-2026113003.grib2").read_bytes()


def restamp(raw: bytes, run: datetime, start: int, end: int, scale: Optional[float] = None) -> bytes:
    """A copy of a real message of the packages with the run and the steps asked (its values times ``scale`` when given)."""
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(raw)
        try:
            eccodes.codes_set(handle, "dataDate", int(run.strftime("%Y%m%d")))
            eccodes.codes_set(handle, "dataTime", int(run.strftime("%H%M")))
            eccodes.codes_set(handle, "startStep", start)
            eccodes.codes_set(handle, "endStep", end)
            if scale is not None:
                eccodes.codes_set_values(handle, np.asarray(eccodes.codes_get_values(handle)) * scale)
            return bytes(eccodes.codes_get_message(handle))
        finally:
            eccodes.codes_release(handle)


@functools.lru_cache(maxsize=64)
def package_file(run: datetime, package: str, first: int, last: int) -> bytes:
    """A file of the packages for the steps ``first`` to ``last``: per step a field no map reads, then the ones they read (the total
    precipitation grows by the first hour's total each hour, so that every hour has the same rain)."""
    parts: list[bytes] = []
    for step in range(first, last + 1):
        parts.append(restamp(fixture("sp1-2t-1h"), run, step, step))
        if package == "SP1":
            parts.append(restamp(fixture("sp1-10u-1h"), run, step, step))
            parts.append(restamp(fixture("sp1-10v-1h"), run, step, step))
            if step >= 1:
                parts.append(restamp(fixture("sp1-tp-0-1h"), run, 0, step, scale=float(step)))
        elif step >= 1:
            for layer in ("lcc", "mcc", "hcc"):
                parts.append(restamp(fixture(f"sp2-{layer}-1h"), run, step, step))
    return b"".join(parts)


class Store:
    """The object store of the packages: files by address, answered by ranges of bytes only."""

    def __init__(self, runs: tuple[datetime, ...] = (RUN,), ignore_range: bool = False, failing: bool = False) -> None:
        self.runs = runs
        self.ignore_range = ignore_range
        self.failing = failing
        self.asked: list[tuple[str, int, int]] = []  # (file, first byte, last byte)

    def body(self, name: str) -> Optional[bytes]:
        match = re.fullmatch(r"arome__0025__(SP[12])__(\d\d)H(\d\d)H__(.+)\.grib2", name)
        if match is None:
            return None
        package, first, last, stamp = match.groups()
        run = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if run not in self.runs:
            return None
        return package_file(run, package, int(first), int(last))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        assert url.startswith(STORE) and "apikey" not in request.headers
        name = url.rsplit("/", 1)[-1]
        first, last = (int(n) for n in re.fullmatch(r"bytes=(\d+)-(\d+)", request.headers["Range"]).groups())  # type: ignore[union-attr]
        self.asked.append((name, first, last))
        if self.failing:
            return httpx.Response(503, text="slow down")
        body = self.body(name)
        if body is None:
            return httpx.Response(404, text="NoSuchKey")
        if self.ignore_range:
            return httpx.Response(200, content=body)
        if first >= len(body):
            return httpx.Response(416)
        last = min(last, len(body) - 1)
        return httpx.Response(206, content=body[first : last + 1], headers={"Content-Range": f"bytes {first}-{last}/{len(body)}"})


def at(text: str) -> float:
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp()


# ============================================================================
# Files, headers, switch
# ============================================================================


def test_the_file_of_a_step_is_the_one_of_its_group() -> None:
    assert [aod.group_of(step) for step in (0, 6, 7, 12, 13, 48, 49, 51)] == [
        "00H06H", "00H06H", "07H12H", "07H12H", "13H18H", "43H48H", "49H51H", "49H51H"
    ]  # fmt: skip
    with pytest.raises(ValueError):
        aod.group_of(52)
    assert aod.package_url(RUN, "SP2", 7) == (
        "https://meteofrance-pnt.s3.rbx.io.cloud.ovh.net/pnt/2026-11-29T09:00:00Z/arome/0025/SP2/"
        "arome__0025__SP2__07H12H__2026-11-29T09:00:00Z.grib2"
    )


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("sp1-10u-1h", (0, 2, 2, 103, 10.0, 1, 1)),
        ("sp1-10v-1h", (0, 2, 3, 103, 10.0, 1, 1)),
        ("sp1-tp-0-1h", (0, 1, 52, 1, None, 0, 1)),
        ("sp1-tp-0-2h", (0, 1, 52, 1, None, 0, 2)),
        ("sp2-lcc-1h", (0, 6, 3, 1, None, 1, 1)),
        ("sp2-mcc-1h", (0, 6, 4, 1, None, 1, 1)),
        ("sp2-hcc-1h", (0, 6, 5, 1, None, 1, 1)),
    ],
)
def test_the_header_of_a_real_message_says_its_run_field_and_steps(name: str, key: aod.Key) -> None:
    raw = fixture(name)
    header = aod.read_header(raw[: aod.HEADER_BYTES])
    assert header.length == len(raw) and header.run == FIXTURE_RUN and header.key == key


def test_the_parameters_of_the_maps_are_the_keys_of_their_messages() -> None:
    assert aod.key_of(aod.WIND_U, 1, 1) == aod.read_header(fixture("sp1-10u-1h")).key
    assert aod.key_of(aod.TOTAL_PRECIPITATION, 0, 2) == aod.read_header(fixture("sp1-tp-0-2h")).key
    assert aod.key_of(aod.HIGH_CLOUDS, 1, 1) == aod.read_header(fixture("sp2-hcc-1h")).key


def test_what_is_not_the_start_of_a_message_is_refused() -> None:
    with pytest.raises(ValueError, match="not the start"):
        aod.read_header(b"<html>NoSuchKey</html>")
    with pytest.raises(aod.SectionFourFurther):
        aod.read_header(fixture("sp1-10u-1h")[:60])  # section 4 not read yet


def test_the_switch() -> None:
    assert aod.second_way_on({}) and aod.second_way_on({"VIGIE_AROME_OPEN_DATA": "1"})
    assert not aod.second_way_on({"VIGIE_AROME_OPEN_DATA": "0"}) and not aod.second_way_on({"VIGIE_AROME_OPEN_DATA": "off"})


# ============================================================================
# The reader
# ============================================================================


async def test_a_message_is_found_by_walking_the_file_once_and_read_whole(sim_clock: SimClock) -> None:
    store = Store()
    client = Provider(answer=store).client()
    packages = aod.AromePackages()
    tally = aod.Tally()
    data = await packages.message(client, RUN, aod.WIND_V, 2, 2, tally)
    assert aod.read_header(data).key == aod.key_of(aod.WIND_V, 2, 2) and data == restamp(fixture("sp1-10v-1h"), RUN, 2, 2)
    # step 0: 2t, 10u, 10v; step 1: 2t, 10u, 10v, tp; step 2: 2t, 10u, 10v: 10 headers, then the message
    assert len(store.asked) == 11 and tally.requests == 11 == packages.requests and tally.bytes == packages.bytes
    # what the walk passed is known: no header read again
    again = await packages.message(client, RUN, aod.TOTAL_PRECIPITATION, 0, 1, tally)
    assert aod.read_header(again).key == aod.key_of(aod.TOTAL_PRECIPITATION, 0, 1) and len(store.asked) == 12
    # further on, the walk goes on from where it stopped (tp of step 2, 2t and 10u of step 3); not counted for the map this time
    await packages.message(client, RUN, aod.WIND_U, 3, 3)
    assert len(store.asked) == 12 + 3 + 1 and tally.requests == 12 and packages.requests == 16


async def test_a_step_of_another_group_is_in_another_file(sim_clock: SimClock) -> None:
    store = Store()
    packages = aod.AromePackages()
    data = await packages.message(Provider(answer=store).client(), RUN, aod.TOTAL_PRECIPITATION, 0, 7)
    assert aod.read_header(data).key == aod.key_of(aod.TOTAL_PRECIPITATION, 0, 7)
    assert {name for name, _first, _last in store.asked} == {"arome__0025__SP1__07H12H__2026-11-29T09:00:00Z.grib2"}


async def test_a_file_that_does_not_hold_the_message_is_walked_to_its_end_once(sim_clock: SimClock) -> None:
    store = Store()
    client = Provider(answer=store).client()
    packages = aod.AromePackages()
    with pytest.raises(ValueError, match="not in"):
        await packages.message(client, RUN, aod.LOW_CLOUDS, 0, 0)  # the clouds begin at +1 h
    walked = len(store.asked)
    assert walked == 1 + 6 * 4  # step 0: 2t only; steps 1 to 6: 2t and the three layers
    with pytest.raises(ValueError, match="not in"):
        await packages.message(client, RUN, aod.LOW_CLOUDS, 0, 0)
    assert len(store.asked) == walked


async def test_a_run_the_store_has_not_is_a_missing_run(sim_clock: SimClock) -> None:
    packages = aod.AromePackages()
    with pytest.raises(RunMissingError):
        await packages.message(Provider(answer=Store()).client(), RUN + timedelta(hours=3), aod.WIND_U, 1, 1)


async def test_a_store_that_does_not_answer_ranges_is_not_read_whole(sim_clock: SimClock) -> None:
    packages = aod.AromePackages()
    with pytest.raises(ValueError, match="more than"):
        await packages.message(Provider(answer=Store(ignore_range=True)).client(), RUN, aod.WIND_U, 1, 1)


async def test_a_file_of_another_run_is_refused(sim_clock: SimClock) -> None:
    store = Store(runs=(RUN,))
    original = store.body
    store.body = lambda name: original(name.replace("2026-11-29T12:00:00Z", "2026-11-29T09:00:00Z"))  # type: ignore[method-assign]
    store.runs = (RUN, RUN + timedelta(hours=3))
    with pytest.raises(ValueError, match="holds the run"):
        await aod.AromePackages().message(Provider(answer=store).client(), RUN + timedelta(hours=3), aod.WIND_U, 1, 1)


async def test_a_store_in_error_raises_the_error_of_httpx(sim_clock: SimClock) -> None:
    with pytest.raises(httpx.HTTPStatusError):
        await aod.AromePackages().message(Provider(answer=Store(failing=True)).client(), RUN, aod.WIND_U, 1, 1)


# ============================================================================
# The hour of rain from two totals
# ============================================================================


def test_the_rain_of_an_hour_is_the_difference_of_two_totals() -> None:
    first = rf.decode_accumulated_hour(fixture("sp1-tp-0-1h"), None)
    second = rf.decode_accumulated_hour(fixture("sp1-tp-0-2h"), fixture("sp1-tp-0-1h"))
    assert first.valid == FIXTURE_RUN + timedelta(hours=1) and second.valid == FIXTURE_RUN + timedelta(hours=2)
    assert first.shape == second.shape == (61, 101) and (second.north, second.west, second.step_lon) == (49.0, -5.5, 0.025)
    total_1 = rf.decode_accumulated_hour(fixture("sp1-tp-0-1h"), None).values
    with DECODE_LOCK:
        handle = eccodes.codes_new_from_message(fixture("sp1-tp-0-2h"))
        total_2 = np.asarray(eccodes.codes_get_values(handle)).reshape(61, 101)
        eccodes.codes_release(handle)
    assert np.allclose(second.values, np.maximum(total_2 - total_1, 0.0), atol=1e-4)
    assert float(second.values.min()) >= 0.0 and np.isfinite(second.values).all()


def test_totals_that_are_not_one_hour_apart_are_refused() -> None:
    with pytest.raises(ValueError, match="needs the one"):
        rf.decode_accumulated_hour(fixture("sp1-tp-0-2h"), None)
    with pytest.raises(ValueError, match="one hour apart"):
        rf.decode_accumulated_hour(fixture("sp1-tp-0-2h"), restamp(fixture("sp1-tp-0-1h"), RUN, 0, 1))
    with pytest.raises(ValueError, match="not total precipitation"):
        rf.decode_accumulated_hour(fixture("sp1-10u-1h"), None)


# ============================================================================
# The maps when the portal fails
# ============================================================================


def portal_down(asked: list[str]):  # type: ignore[no-untyped-def]
    """The portal answers 500 to everything (and the requests to it are written down); the store answers the packages."""
    store = Store()

    def answer(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(STORE):
            return store(request)
        asked.append(str(request.url))
        return httpx.Response(500, text="Internal Server Error")

    return store, answer


def at_1610(sim_clock: SimClock) -> None:
    sim_clock.now = at("2026-11-29T16:10:00") - SimClock.EPOCH  # AROME of 09 UTC is in the store, 12 UTC is not


async def test_the_clouds_come_from_the_packages_when_the_portal_fails(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    store, answer = portal_down(portal)
    second_way = aod.SecondWay(aod.AromePackages())
    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=second_way)
    assert await c.field() is not None
    await c.settle()
    sim_clock.advance(61)
    got = await c.field()
    assert got is not None and got.value.complete
    level = got.value.levels[0]
    # 12 UTC is not in the store: the run of 09 UTC, every step it has in the 48 hours (09 + 51 h)
    assert level.run == RUN and [f.valid for f in level.frames] == [RUN + timedelta(hours=h) for h in range(7, 52)]
    assert len(portal) == 1  # asked once (the first frame), then left aside for HOLD_S
    pixels = decode_png_rgba(level.frames[0].png)
    layers = [cf.decode_cloud(restamp(fixture(f"sp2-{name}-1h"), RUN, 7, 7), name) for name in ("lcc", "mcc", "hcc")]
    expected = cf.make_cloud_image(cf.LEVELS[0], *layers)
    assert (pixels == decode_png_rgba(expected.png)).all()
    health = c.get_health()
    use = health.second_source
    assert use is not None and use.frames == 45 and use.portal_failures == 1  # the run of 12 UTC; 09 UTC went to the packages
    assert use.requests == len(store.asked) and use.bytes > 0 and use.last_used_utc is not None
    assert use.last_portal_error is not None and "500" in use.last_portal_error and SAMPLE_KEY not in use.last_portal_error
    assert health.healthy and health.last_error is None
    # the history of the source (ADR 0069) sees the failure of the portal; the circuit breaker does not (the map is served)
    assert c.failures_total == 1 and c.consecutive_failures == 0 and c.outages_total == 0
    assert c.last_failure_error is not None and "500" in c.last_failure_error and SAMPLE_KEY not in c.last_failure_error


async def test_a_failure_made_up_for_is_counted_once_and_a_budget_used_up_is_not(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    _store, answer = portal_down(portal)
    second_way = aod.SecondWay(aod.AromePackages())
    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=second_way)
    client = Provider(answer=answer).client()
    level = cf.LEVELS[0]
    await c.make_frame(client, level, RUN, RUN + timedelta(hours=8))
    await c.make_frame(client, level, RUN, RUN + timedelta(hours=9))  # the portal left aside: not asked, nothing counted
    assert c.failures_total == 1 and c.consecutive_failures == 0 and second_way.frames == 2

    async def used_up() -> object:
        raise BudgetExhaustedError("budget used up")

    async def from_packages() -> object:
        return "frame"

    budget = aod.SecondWay(aod.AromePackages())
    noted: list[str] = []
    assert await budget.make(used_up, from_packages, str, noted.append) == "frame"
    assert noted == [] and budget.portal_failures == 1  # a refusal for the budget is not a failure of the source (ADR 0069)


async def test_the_portal_is_asked_again_after_the_hold(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    _store, answer = portal_down(portal)
    second_way = aod.SecondWay(aod.AromePackages())
    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=second_way)
    client = Provider(answer=answer).client()
    level = cf.LEVELS[0]
    await c.make_frame(client, level, RUN, RUN + timedelta(hours=8))
    await c.make_frame(client, level, RUN, RUN + timedelta(hours=9))
    assert len(portal) == 1
    sim_clock.advance(aod.HOLD_S + 1)
    await c.make_frame(client, level, RUN, RUN + timedelta(hours=10))
    assert len(portal) == 2 and second_way.frames == 3


async def test_a_run_the_portal_has_not_does_not_send_the_map_to_the_packages(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    store = Store()

    def answer(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(STORE):
            return store(request)
        return httpx.Response(404, text="no such coverage")

    second_way = aod.SecondWay(aod.AromePackages())
    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=second_way)
    with pytest.raises(RunMissingError):
        await c.make_frame(Provider(answer=answer).client(), cf.LEVELS[0], RUN, RUN + timedelta(hours=8))
    assert store.asked == [] and second_way.frames == 0 and second_way.portal_failures == 0


async def test_when_the_packages_fail_too_the_error_of_the_portal_is_raised(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    failing_store = Store(failing=True)

    def answer(request: httpx.Request) -> httpx.Response:
        if str(request.url).startswith(STORE):
            return failing_store(request)
        return httpx.Response(502, text="Bad Gateway")

    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=aod.SecondWay(aod.AromePackages()))
    with pytest.raises(httpx.HTTPStatusError, match="502"):
        await c.make_frame(Provider(answer=answer).client(), cf.LEVELS[0], RUN, RUN + timedelta(hours=8))


async def test_the_rain_of_france_comes_from_the_packages_and_arpege_does_not(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    store, answer = portal_down(portal)
    c = rf.MeteoFranceRainFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=aod.SecondWay(aod.AromePackages()))
    client = Provider(answer=answer).client()
    france = next(level for level in rf.LEVELS if level.id == "france")
    frame = await c.make_frame(client, france, RUN, RUN + timedelta(hours=8))
    # the hour ending at +8 h: the total to +8 h less the one to +7 h, both in the file of 07 to 12 h
    total, before = (restamp(fixture("sp1-tp-0-1h"), RUN, 0, step, scale=float(step)) for step in (8, 7))
    hour = rf.decode_accumulated_hour(total, before)
    assert frame.png == rf.make_rain_image(france, hour).png
    # every hour of the store has the rain of the first hour of the fixture (to the packing's precision)
    assert np.allclose(hour.values, rf.decode_accumulated_hour(fixture("sp1-tp-0-1h"), None).values, atol=0.02)
    # the next hour reads one total: the one to +8 h is kept from the frame before
    asked = len(store.asked)
    await c.make_frame(client, france, RUN, RUN + timedelta(hours=9))
    assert [last - first + 1 for _name, first, last in store.asked[asked:]] == [aod.HEADER_BYTES] * 4 + [len(restamp(fixture("sp1-tp-0-1h"), RUN, 0, 9, scale=9.0))]
    europe = next(level for level in rf.LEVELS if level.id == "europe")
    with pytest.raises(httpx.HTTPStatusError):
        await c.make_frame(client, europe, RUN - timedelta(hours=3), RUN + timedelta(hours=9))


async def test_the_wind_of_france_comes_from_the_packages(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    _store, answer = portal_down(portal)
    second_way = aod.SecondWay(aod.AromePackages())
    c = wf.MeteoFranceWindFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client(), second_way=second_way)
    france = next(level for level in wf.LEVELS if level.id == "france")
    frame = await c.make_frame(Provider(answer=answer).client(), france, RUN, RUN + timedelta(hours=8))
    u = wf.decode_component(restamp(fixture("sp1-10u-1h"), RUN, 8, 8))
    v = wf.decode_component(restamp(fixture("sp1-10v-1h"), RUN, 8, 8))
    assert frame.png == wf.make_image(france, u, v).png and frame.run == RUN and frame.valid == RUN + timedelta(hours=8)
    assert second_way.frames == 1 and len(portal) == 1


async def test_without_a_second_way_the_map_is_the_portal_only(sim_clock: SimClock) -> None:
    at_1610(sim_clock)
    portal: list[str] = []
    store, answer = portal_down(portal)
    c = cf.MeteoFranceCloudFieldCollector(SAMPLE_KEY, http_client=Provider(answer=answer).client())
    with pytest.raises(httpx.HTTPStatusError):
        await c.make_frame(Provider(answer=answer).client(), cf.LEVELS[0], RUN, RUN + timedelta(hours=8))
    assert store.asked == [] and c.get_health().second_source is None


def test_the_three_maps_share_one_reader_and_the_switch_takes_it_away(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from tests.helpers import make_service

    monkeypatch.setenv("VIGIE_METEOFRANCE_API_KEY", SAMPLE_KEY)
    monkeypatch.delenv("VIGIE_AROME_OPEN_DATA", raising=False)
    for name in ("VIGIE_WIND_FIELD", "VIGIE_RAIN_FIELD", "VIGIE_CLOUD_FIELD"):
        monkeypatch.delenv(name, raising=False)
    service = make_service(tmp_path / "on.db")
    maps = (service.meteofrance_wind_field, service.meteofrance_rain_field, service.meteofrance_cloud_field)
    ways = [m.second_way for m in maps]
    assert all(isinstance(way, aod.SecondWay) for way in ways) and len({id(way) for way in ways}) == 3
    assert len({id(way.packages) for way in ways}) == 1  # type: ignore[union-attr]
    health = maps[2].get_health()
    assert health.second_source is not None and health.second_source.frames == 0 and "data.gouv.fr" in health.second_source.source

    monkeypatch.setenv("VIGIE_AROME_OPEN_DATA", "0")
    service = make_service(tmp_path / "off.db")
    assert service.meteofrance_cloud_field.second_way is None and service.meteofrance_cloud_field.get_health().second_source is None
