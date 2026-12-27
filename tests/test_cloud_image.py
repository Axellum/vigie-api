"""The clouds Meteosat sees now, put in the sky of now and of the next hours (ADR 0134).

No test touches the network. ``tests/fixtures/eumetsat_cloud_mask`` holds the image of 2026-11-05 at 12:00 UTC, as EUMETView gave it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
import pytest

import app.main as main
from app.collectors import eumetsat_cloud_mask as em
from app.collectors.meteofrance_obs import MeteoFranceObsCollector, VisibilityReading
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather, DeviceType, HourlyWeatherPoint, RainNowcast
from app.services import aggregator as aggregator_module
from app.services import cloud_image as ci
from app.services import cloud_image_shadow as shadow
from app.services import measured_fog
from app.services.aggregator import AggregatorService
from app.services.rain_now import RainNow
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock, make_service
from tests.test_points_elevation import lapse_router

ROOT = Path(__file__).resolve().parents[1]
PNG = (Path(__file__).resolve().parent / "fixtures" / "eumetsat_cloud_mask" / "20261105T1200Z.png").read_bytes()
HOUR = 3600
DRY_STEPS = RainNowcast(mm_per_step=[0.0] * 4, rain_expected_60m=False)
NOW = int(SimClock.EPOCH) // 86400 * 86400 + 12 * HOUR + 1200  # by day: twenty past noon UTC
FIRST = NOW - 1200
MIDNIGHT = FIRST - 12 * HOUR
PARIS, TOULOUSE, BRUSSELS = (48.8566, 2.3522), (43.6045, 1.444), (50.8503, 4.3517)  # vie-privee-ok: the centres of three cities
DRY = RainNow(image_utc=NOW, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=0.0)


def mask(share: float = 0.0, image_utc: int = NOW - 1800) -> em.CloudMask:
    """A sky with this part of the cells under clouds, the same everywhere."""
    cells = np.zeros((em.ROWS, em.COLUMNS), np.uint8)
    cells[:, : round(em.COLUMNS * share)] = em.CLOUD
    return em.CloudMask(image_utc, cells)


def seen(metres: int, lat: float = 48.8, lon: float = 2.4, at: int = NOW, station: str = "75000001") -> VisibilityReading:
    return VisibilityReading(station, at, lat, lon, metres, 80.0, 0.0, at)


def hour(ahead: int, cover: Optional[int], code: Optional[int], mm: Optional[float] = 0.0, low: Optional[int] = None) -> HourlyWeatherPoint:
    return HourlyWeatherPoint(time_utc=FIRST + HOUR * ahead, cloud_cover_pct=cover, weather_code=code, precipitation_mm=mm, cloud_low_pct=low)


def answer_of(png: bytes = PNG, said: str = "2026-11-05T12:00:00.000Z", status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=png, headers={"Warning": f"99 Nearest value used: time={said}  (msg_fes:clm)"} if said else {})


# ------------------------------------------------------------------------------------------------ the image


def test_the_recorded_image_is_read_by_its_colours() -> None:
    cells = em.cells_of(PNG)
    assert cells.shape == (360, 410) and set(np.unique(cells)) == {em.CLEAR, em.CLOUD}
    assert int((cells == em.CLOUD).sum()) == 94146


@pytest.mark.parametrize("wrong", [b"<?xml version='1.0'?><ServiceExceptionReport/>", b"", PNG[:4000], PNG.replace(b"\xff\xff\xff", b"\xfe\xff\xff").replace(b"\x00\xc0\x00", b"\x01\xc0\x00")])
def test_what_is_not_the_image_is_refused(wrong: bytes) -> None:
    with pytest.raises(ValueError):
        em.cells_of(wrong)


def test_an_image_without_a_cloud_is_refused() -> None:
    with pytest.raises(ValueError, match="empty"):
        em.cells_of(PNG.replace(b"\xff\xff\xff", b"\x00\xc0\x00", 1))


def test_a_colour_that_is_not_known_is_unknown_not_clear() -> None:
    cells = em.cells_of(PNG.replace(b"\x00\x00\xff\x00\xc0\x00", b"\x00\x00\xfe\x00\xc0\x00"))
    assert (cells == em.UNKNOWN).sum() == 6842  # the sea, whose blue has changed


async def test_the_time_is_the_one_the_answer_says(sim_clock: SimClock) -> None:
    sim_clock.now = 1793880000 + 1200 - SimClock.EPOCH  # 2026-11-05 12:00 UTC, and twenty minutes
    provider = Provider(answer=lambda request: answer_of())
    collector = em.EumetsatCloudMaskCollector(provider.client())
    assert (await collector.near(1793880900)).image_utc == 1793880000  # the image asked is not there: the one before was given
    asked = provider.query()
    assert asked["time"] == "2026-11-05T12:15:00Z" and asked["bbox"] == "40.8,-6.0,51.6,10.4" and asked["layers"] == "msg_fes:clm"
    for said in ("", "2027-11-05T12:00:00.000Z"):  # no time, or a time to come
        with pytest.raises(Exception):  # noqa: B017 - the collector gives its own error
            await em.EumetsatCloudMaskCollector(Provider(answer=lambda request, said=said: answer_of(said=said)).client()).near(1793880900)


def test_the_share_is_the_one_within_10_km() -> None:
    sky = mask()
    y, x = int((em.NORTH - PARIS[0]) / em.LAT_STEP), int((PARIS[1] - em.WEST) / em.LON_STEP)
    sky.cells[y - 2 : y + 3, x - 2 : x + 3] = em.CLOUD  # 16.7 km by 14.6 km
    assert ci.share_of(sky, *PARIS) == pytest.approx(100 * 25 / 32, abs=12)
    assert ci.share_of(sky, *TOULOUSE) == 0.0
    sky.cells[y, x + 1] = em.UNKNOWN
    assert ci.share_of(sky, *PARIS) is None
    assert ci.share_of(sky, 40.85, 3.0) is None  # at the edge


# ------------------------------------------------------------------------------------------------ the sky of an answer


def test_the_weight_of_the_image_fades_to_nothing_at_four_hours() -> None:
    assert [round(ci.weight_at(h * HOUR), 3) for h in (0, 0.5, 1, 1.5, 2, 3, 3.5, 4, 9)] == [1.0, 0.9, 0.8, 0.725, 0.65, 0.35, 0.175, 0.0, 0.0]
    assert ci.weight_at(4 * HOUR - 60) < 0.01  # no step at the end


def test_the_clouds_and_the_code_change_together_and_the_later_hours_stay() -> None:
    hours = [hour(-1, 100, 3), *(hour(h, 100, 3, low=90) for h in range(6))]
    out = ci.hours_with(hours, 0.0, NOW)
    assert [h.cloud_cover_pct for h in out] == [100, 0, 13, 30, 55, 88, 100]  # weights 1, 0.867, 0.7, 0.45 and 0.117 at 0, 40, 100, 160 and 220 minutes
    assert [h.weather_code for h in out] == [3, 0, 1, 2, 3, 3, 3]  # the code of an hour is the sky at its end
    assert [h.cloud_low_pct for h in out] == [None, 0, 13, 30, 55, 88, 90]  # no level covers more than the whole sky
    assert hours[1].cloud_cover_pct == 100 and out[6] is hours[6] and out[0] is hours[0]


def test_clouds_the_forecast_lacks_fade_with_the_cover() -> None:
    out = ci.hours_with([hour(h, 0, 0, low=0) for h in range(6)], 100.0, NOW)
    assert [h.cloud_cover_pct for h in out] == [100, 87, 70, 45, 12, 0] and [h.weather_code for h in out] == [3, 2, 1, 0, 0, 0]
    assert [h.cloud_low_pct for h in out] == [100, 87, 70, 45, 12, 0]  # the only level this forecast gives


@pytest.mark.parametrize("wet", [{"code": 61}, {"code": 95}, {"code": 45}, {"code": None}, {"code": 3, "mm": 0.1}])
def test_an_hour_of_rain_or_fog_and_the_cover_at_its_end_stay(wet: dict[str, Any]) -> None:
    hours = [hour(0, 100, 3), hour(1, 100, **wet), hour(2, 100, 3), hour(3, 100, 3)]
    out = ci.hours_with(hours, 0.0, NOW)
    assert out[1] == hours[1]  # neither its clouds nor its code: never a clear sky under a shower
    assert out[2].cloud_cover_pct == 100 and out[0].cloud_cover_pct == 0
    assert out[0].weather_code == 3  # the sky at the end of this hour is the one the rain comes with


def test_the_clouds_the_image_adds_are_in_a_level() -> None:
    def levels(cover: int, low: int, mid: int, high: int, share: float) -> tuple[Optional[int], ...]:
        sky = HourlyWeatherPoint(time_utc=FIRST, cloud_cover_pct=cover, weather_code=3, precipitation_mm=0.0, cloud_low_pct=low, cloud_mid_pct=mid, cloud_high_pct=high)
        out = ci.hours_with([sky], share, NOW)[0]
        return out.cloud_low_pct, out.cloud_mid_pct, out.cloud_high_pct

    assert levels(0, 0, 0, 0, 100.0) == (0, 100, 0)  # the height is not known: the middle one
    assert levels(40, 40, 0, 0, 60.0) == (40, 20, 0) and levels(5, 5, 0, 0, 90.0) == (5, 85, 0)  # no low cloud is made up
    assert levels(100, 60, 20, 10, 95.0) == (60, 20, 10) and levels(100, 60, 20, 10, 30.0) == (30, 20, 10)
    assert levels(50, 30, 10, 0, 51.0) == (30, 11, 0)  # a point more of cover is a point more of cloud, not a jump
    assert ci.hours_with([hour(0, 0, 0)], 100.0, NOW)[0].cloud_mid_pct is None  # a model without levels gets none


def test_an_unknown_cover_stays_unknown() -> None:
    assert ci.hours_with([hour(0, None, 3), hour(1, None, 3)], 0.0, NOW) == [hour(0, None, 3), hour(1, None, 3)]


@pytest.mark.parametrize(("code", "share", "told"), [(3, 0.0, 0), (0, 100.0, 3), (3, 30.0, 1), (0, 79.0, 2), (3, 80.0, 3), (61, 0.0, 61), (45, 0.0, 45), (95, 0.0, 95), (None, 0.0, None)])
def test_the_code_of_now(code: Optional[int], share: float, told: Optional[int]) -> None:
    out = ci.current_with(CurrentWeather(weather_code=code), share)
    assert out.weather_code == told and out.model_weather_code is None


def test_a_code_the_radar_set_stays() -> None:
    told = CurrentWeather(weather_code=3, model_weather_code=61)
    assert ci.current_with(told, 0.0) is told


def test_dry_is_only_said_when_the_radar_and_the_next_minutes_are_known() -> None:
    assert ci.dry_around(DRY_STEPS, DRY) and not ci.dry_around(DRY_STEPS, None)
    assert not ci.dry_around(RainNowcast(), DRY)  # no step was read: not known is not dry
    assert ci.dry_around(RainNowcast(mm_per_step=[0.0, 0.0]), DRY)  # the radar's half hour, which says nothing of the hour
    assert not ci.dry_around(RainNowcast(mm_per_step=[0.0, 0.01]), DRY)
    assert not ci.dry_around(RainNowcast(rain_expected_60m=True), DRY) and not ci.dry_around(RainNowcast(wet_now=True), DRY)
    assert not ci.dry_around(DRY_STEPS, RainNow(image_utc=NOW, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=0.1))


# ------------------------------------------------------------------------------------------------ what leaves the answer as it is


def test_an_old_image_is_not_used() -> None:
    mist = ci.Mist([seen(20000)])
    for age, used in ((0, True), (34 * 60, True), (50 * 60, True), (50 * 60 + 1, False), (6 * HOUR, False), (-600, False)):
        assert (ci.share_at(mask(1.0, NOW - age), mist, *PARIS, NOW) is not None) == used
    assert ci.share_at(None, mist, *PARIS, NOW) is None


def test_mist_at_the_nearest_station_and_a_visibility_that_is_not_known() -> None:
    def share(*readings: VisibilityReading, but: str = "") -> Optional[float]:
        return ci.share_at(mask(), ci.Mist(readings), *PARIS, NOW, but)

    near, far = seen(4000), seen(4000, lat=43.6, lon=1.4)
    assert share() is None  # nothing is known: what is served stays
    assert share(near) is None and share(seen(5000)) == 0.0
    assert share(far) == 0.0  # mist more than 20 km away is not the mist of the place
    assert share(near, seen(9000, lat=48.857, lon=2.352, station="75000002")) == 0.0  # the nearest one decides
    assert share(near, far, but="75000001") == 0.0
    assert share(seen(9000, at=NOW - 31 * 60)) is None  # too old


def test_by_night_the_image_adds_clouds_but_does_not_clear_an_overcast_sky() -> None:
    def keeps(share: float, cover: Optional[int], now: int = MIDNIGHT, code: Optional[int] = None) -> bool:
        hours = [HourlyWeatherPoint(time_utc=now // HOUR * HOUR + HOUR * i, cloud_cover_pct=c, weather_code=3) for i, c in enumerate((cover, 0))]
        return ci.night_keeps_overcast(*PARIS, now, share, hours, CurrentWeather(weather_code=code))

    assert keeps(0.0, 100) and keeps(79.0, 80)
    assert not keeps(80.0, 100)  # overcast for both: the image says how much
    assert not keeps(0.0, 79) and not keeps(100.0, 0) and not keeps(0.0, 0)
    assert not keeps(0.0, 100, NOW)  # by day the image is the better one
    assert keeps(0.0, None, code=3) and not keeps(0.0, None, code=2) and not keeps(0.0, 79, code=3)  # the weather of now, without a cover
    assert ci.night_keeps_overcast(*PARIS, MIDNIGHT, 0.0, [], CurrentWeather(weather_code=3)) and not ci.night_keeps_overcast(*PARIS, MIDNIGHT, 0.0, [], None)


def test_the_night_starts_when_the_sun_is_down() -> None:
    sky = [HourlyWeatherPoint(time_utc=MIDNIGHT + HOUR * h, cloud_cover_pct=100, weather_code=3) for h in range(24)]
    kept = [minute for minute in range(0, 1440, 10) if ci.night_keeps_overcast(*PARIS, MIDNIGHT + 60 * minute, 0.0, sky, None)]
    day = [minute for minute in range(0, 1440, 10) if minute not in kept]
    assert day == list(range(day[0], day[-1] + 10, 10))  # one day, between two nights
    assert 6 * 60 <= day[0] <= 6 * 60 + 20 and 17 * 60 <= day[-1] <= 17 * 60 + 20  # 14 October in Paris: 8:08 to 19:06, two hours ahead of UTC


# ------------------------------------------------------------------------------------------------ one reading for everyone


class View:
    """EUMETView: an image every 15 minutes, there 18 minutes after its time, and never twice the same."""

    def __init__(self, clock: SimClock) -> None:
        self.clock, self.down, self.stuck, self.missing = clock, False, False, set[int]()
        self.provider = Provider(answer=self.answer)

    def answer(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(200, content=b"<?xml version='1.0'?><ServiceExceptionReport/>")
        asked = em.parse_iso_utc(request.url.params["time"])
        assert asked is not None
        there = min(asked, int(self.clock.time() - 1080) // 900 * 900)
        while there in self.missing:
            there -= 900
        response = answer_of(said=em.datetime.fromtimestamp(there, tz=em.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"))
        response.extensions["turn"] = there
        return response


def reader_of(view: View, monkeypatch: pytest.MonkeyPatch) -> ci.CloudImageReader:
    turn = [0]

    def cells(png: bytes) -> np.ndarray:
        out = em_cells(png)
        if not view.stuck:
            turn[0] += 1
        out[0, turn[0] % em.COLUMNS] ^= 1
        return out

    em_cells = em.cells_of
    monkeypatch.setattr(em, "cells_of", cells)

    async def visibility(collector: Any) -> Any:
        return (seen(20000, at=int(view.clock.time())),), False

    monkeypatch.setattr(measured_fog, "read_visibility", visibility)
    stations = MeteoFranceObsCollector("key", Provider(payload={}).client())
    return ci.CloudImageReader(em.EumetsatCloudMaskCollector(view.provider.client()), stations)


async def run(reader: ci.CloudImageReader, clock: SimClock, seconds: int) -> list[int]:
    """Turns the reader every 30 seconds, as its loop does, and gives the ages of the image held."""
    ages = []
    for _ in range(seconds // 30):
        try:
            await reader.check()
        except Exception:  # noqa: BLE001 - the loop says it and goes on
            pass
        ages.append(0 if reader.mask is None else int(clock.time()) - reader.mask.image_utc)
        clock.advance(30)
    return ages


async def test_a_day_costs_one_request_every_15_minutes(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    view = View(sim_clock)
    ages = await run(reader_of(view, monkeypatch), sim_clock, 86400)
    assert view.provider.count in (96, 97) and max(ages) <= 35 * 60


async def test_a_day_of_failures_stays_under_the_ceiling(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    view = View(sim_clock)
    view.down = True
    reader = reader_of(view, monkeypatch)
    await run(reader, sim_clock, 86400)
    assert reader.mask is None and view.provider.count <= 290


async def test_an_image_that_is_missing_or_stuck_ages_until_it_is_not_used(sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    view = View(sim_clock)
    reader = reader_of(view, monkeypatch)
    await run(reader, sim_clock, HOUR)
    assert reader.mask is not None and reader.share(*PARIS, sim_clock.time()) is not None
    held = reader.mask.image_utc
    view.missing = {held + 900}
    ages = await run(reader, sim_clock, 1800)
    assert max(ages) <= ci.MAX_AGE_S and reader.mask.image_utc > held  # one image missing changes nothing
    view.stuck = True  # new times on the same image
    held = reader.mask.image_utc
    await run(reader, sim_clock, 2 * HOUR)
    assert reader.mask.image_utc == held and reader.share(*PARIS, sim_clock.time()) is None


# ------------------------------------------------------------------------------------------------ the answers


class Held(ci.CloudImageReader):
    def __init__(self, sky: Optional[em.CloudMask], *readings: VisibilityReading) -> None:
        self.mask, self.mist = sky, ci.Mist(readings)


service_rain: dict[str, Any] = {}


@pytest.fixture
def service(sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AggregatorService:
    sim_clock.now = NOW - SimClock.EPOCH
    service_rain["next"] = [0.0] * 4

    async def dry(*_: Any) -> RainNow:
        return DRY

    monkeypatch.setattr(aggregator_module, "measured_rain_now", dry)
    monkeypatch.setattr(aggregator_module.time, "time", lambda: float(NOW))
    built = make_service(tmp_path / "clouds.db", open_meteo=OpenMeteoCollector(http_client=lapse_router().client()))
    real = built.fetch_weather_with_fallback

    async def dry_hours(*args: Any, **more: Any) -> Any:
        """The recorded forecast with an overcast and dry sky, dated from now."""
        bundle, fallback = await real(*args, **more)
        out = {**bundle, "current": bundle["current"].model_copy(update={"weather_code": 3})}
        out["rain_next_60m"] = service_rain["next"]
        if out.get("hourly_all"):
            update = {"weather_code": 3, "cloud_cover_pct": 100, "cloud_low_pct": 100, "precipitation_mm": 0.0}
            out["hourly_all"] = [h.model_copy(update={**update, "time_utc": FIRST + HOUR * i}) for i, h in enumerate(out["hourly_all"])]
        return out, fallback

    monkeypatch.setattr(built, "fetch_weather_with_fallback", dry_hours)
    return built


async def answers(service: AggregatorService, place: tuple[float, float] = PARIS) -> list[str]:
    full = await service.build_point_response(*place, device_type=DeviceType.WEB, compact=False)
    compact = await service.build_point_response(*place)
    points = await service.build_points_response([place, place], elevations=[None, 50])
    return [full.model_dump_json(), compact.model_dump_json(), points.model_dump_json()]


async def test_the_point_and_the_points_say_the_same_clear_sky_and_name_eumetsat(service: AggregatorService) -> None:
    service.cloud_image = Held(mask(0.0), seen(20000))
    full = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
    compact = await service.build_point_response(*PARIS)
    places = await service.build_points_response([PARIS, PARIS], elevations=[None, 50])
    plain, high = places.places
    assert full.current is not None and compact.current is not None and high.current is not None and plain.current is not None
    assert {(c.weather_code, c.model_weather_code) for c in (full.current, compact.current, high.current)} == {(0, None)}
    assert full.hourly is not None and [h.cloud_cover_pct for h in full.hourly[:6]] == [0, 13, 30, 55, 88, 100]
    assert [h.weather_code for h in full.hourly[:4]] == [0, 1, 2, 3]
    assert [h.weather_code for h in high.hourly[:4]] == [0, 1, 2, 3]
    assert full.sky_hourly is not None and full.sky_hourly.cloud_low_pct[:4] == [0, 13, 30, 55]
    assert full.code_hourly is not None and full.code_hourly.code[:4] == [0, 1, 2, 3]
    assert plain.current.weather_code == 3 and [h.weather_code for h in plain.hourly[:3]] == [3, 3, 3]  # no radar there: as before
    for credit in (full.weather_attribution, compact.weather_attribution, places.attribution):
        assert credit is not None and "Contains modified EUMETSAT Meteosat Cloud Mask 2026" in credit


async def test_without_a_usable_image_the_answers_are_the_same_to_the_byte(service: AggregatorService, monkeypatch: pytest.MonkeyPatch) -> None:
    for rain in ([0.0, 0.0, 0.0, 0.4], None):  # rain announced within the hour, or nothing known of it
        service_rain["next"], service.cloud_image = rain, None
        plain = await answers(service)
        service.cloud_image = Held(mask(0.0), seen(20000))
        assert await answers(service) == plain
    service_rain["next"], service.cloud_image = [0.0] * 4, None
    before = await answers(service)
    clear, good = mask(0.0), seen(20000)
    for held in (Held(None, good), Held(mask(0.0, NOW - 51 * 60), good), Held(clear), Held(clear, seen(800)), Held(mask(1.0), good)):
        service.cloud_image = held
        assert await answers(service) == before  # the last one is overcast as the forecast is: nothing changes, so nobody is named
    service.cloud_image = Held(clear, good)
    assert await answers(service) != before

    async def shower(*_: Any) -> RainNow:
        return RainNow(image_utc=NOW, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=0.1)

    monkeypatch.setattr(aggregator_module, "measured_rain_now", shower)
    under = await service.build_point_response(*PARIS)
    assert under.current is not None and under.current.weather_code == 3  # a shower a kilometre away: never a clear sky


async def test_the_rain_the_radar_sees_is_in_the_hour_in_progress_too(service: AggregatorService, monkeypatch: pytest.MonkeyPatch) -> None:
    """A dry forecast under a wet radar: the hour in progress is told as ``current`` is, the next ones stay (ADR 0127)."""

    async def wet(*_: Any) -> RainNow:
        return RainNow(image_utc=NOW, at_mm_h=2.0, near_mm_h=2.0, far_mm_h=2.0)

    monkeypatch.setattr(aggregator_module, "measured_rain_now", wet)
    full = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
    [high] = (await service.build_points_response([PARIS], elevations=[50])).places
    assert full.current is not None and full.current.weather_code == 63 and high.current is not None and high.current.weather_code == 63
    assert full.hourly is not None and [h.weather_code for h in full.hourly[:3]] == [63, 3, 3]
    assert full.code_hourly is not None and full.code_hourly.code[:3] == [63, 3, 3]
    assert [h.weather_code for h in high.hourly[:3]] == [63, 3, 3]


async def test_by_night_an_overcast_forecast_is_served_to_the_byte(service: AggregatorService, monkeypatch: pytest.MonkeyPatch) -> None:
    before = await answers(service)
    service.cloud_image = Held(mask(0.0), seen(20000))
    assert await answers(service) != before
    monkeypatch.setattr(ci, "sun_and_moon", lambda *_: (-0.1, 0.0, 0.0))
    assert await answers(service) == before  # and EUMETSAT is not named


async def test_the_country_not_the_box_decides(service: AggregatorService) -> None:
    before = await answers(service, BRUSSELS)
    service.cloud_image = Held(mask(0.0), seen(20000))
    assert await answers(service, BRUSSELS) == before


async def test_the_bundle_the_caches_share_is_not_changed(service: AggregatorService) -> None:
    bundle: dict[str, Any] = {"hourly_all": [hour(h, 100, 3) for h in range(4)], "attribution": "a"}
    kept = {**bundle, "hourly_all": list(bundle["hourly_all"])}
    service.cloud_image = Held(mask(0.0), seen(20000))
    out, _ = service._with_cloud_image(*PARIS, NOW, bundle, None, DRY_STEPS, DRY)
    assert out is not bundle and bundle == kept
    for now in (CurrentWeather(weather_code=51), CurrentWeather(weather_code=45), CurrentWeather(weather_code=3, model_weather_code=61)):
        assert service._with_cloud_image(*PARIS, NOW, bundle, now, DRY_STEPS, DRY)[0] is bundle  # no clear hour under a drizzle of now
    for hours in ([hour(0, 100, 61, 2.0), hour(1, 100, 3)], [hour(1, 100, 3)]):  # an hour of rain in progress, or not known
        wet, sky = {**bundle, "hourly_all": hours}, CurrentWeather(weather_code=3)
        assert service._with_cloud_image(*PARIS, NOW, wet, sky, DRY_STEPS, DRY) == (wet, sky)


async def test_eumetsat_is_not_named_for_hours_the_answer_does_not_give(service: AggregatorService) -> None:
    bundle: dict[str, Any] = {"hourly_all": [hour(h, 100, 3) for h in range(4)], "attribution": "a"}
    sky, most = CurrentWeather(weather_code=3), mask(1.0)
    most.cells[:, ::8] = em.CLEAR  # still overcast, a little less than the forecast
    service.cloud_image = Held(most, seen(20000))

    def named(bundle: dict[str, Any], served: Optional[int]) -> bool:
        out, now = service._with_cloud_image(*PARIS, NOW, bundle, sky, DRY_STEPS, DRY, served)
        assert now is sky
        return "EUMETSAT" in out["attribution"]

    assert named(bundle, None) and named(bundle, 1) and not named(bundle, 0)
    later: dict[str, Any] = {**bundle, "hourly_all": [hour(0, None, 3), hour(1, 100, 3)]}  # only the second hour can change
    assert named(later, 2) and not named({**later, "hourly_all": [hour(0, None, 3), hour(1, None, 3), hour(2, 100, 3)]}, 2)


# ------------------------------------------------------------------------------------------------ the light of the drawn sky


def lit(ahead: int, cover: Optional[int], wm2: Optional[float], code: int = 3, mm: float = 0.0) -> HourlyWeatherPoint:
    return hour(ahead, cover, code, mm).model_copy(update={"shortwave_wm2": wm2})


def test_a_clear_sky_gives_the_light_of_the_sun_of_the_day() -> None:
    noon = 1782043200  # 2026-06-21 12:00 UTC
    assert ci.clear_sky_wm2(*PARIS, noon) == pytest.approx(925, abs=15)
    assert ci.clear_sky_wm2(*PARIS, noon - 12 * HOUR) == 0.0
    assert ci.clear_sky_wm2(*PARIS, noon + 183 * 24 * HOUR) == pytest.approx(255, abs=20)  # in December
    assert ci.clear_sky_wm2(0.0, -120.0, noon) == 0.0  # by night there


def test_clouds_that_are_added_take_the_light_away_and_fade_with_the_image() -> None:
    clear = [ci.clear_sky_wm2(*PARIS, FIRST + HOUR * h) for h in range(6)]
    light = ci.light_with(*PARIS, [lit(h, 0, clear[h]) for h in range(6)], 100.0, FIRST)
    parts = [light.get(FIRST + HOUR * h, clear[h]) / clear[h] for h in range(3)]
    assert parts == pytest.approx([1 - 0.6 * 0.9, 1 - 0.6 * 0.725, 1 - 0.6 * 0.5], abs=0.01)
    assert all(time_utc < FIRST + 4 * HOUR for time_utc in light)


def test_a_sky_that_is_cleared_gets_the_light_of_a_clear_one() -> None:
    clear = ci.clear_sky_wm2(*PARIS, FIRST)
    light = ci.light_with(*PARIS, [lit(0, 100, 0.2 * clear), lit(1, 100, 0.2 * clear)], 0.0, FIRST)
    assert light[FIRST] / clear == pytest.approx(0.9 + 0.1 * 0.2, abs=0.01)


def test_the_light_never_goes_up_where_the_image_has_the_clouds_of_the_forecast() -> None:
    clear = ci.clear_sky_wm2(*PARIS, FIRST)
    assert ci.light_with(*PARIS, [lit(0, 100, 0.1 * clear), lit(1, 100, 0.1 * clear)], 100.0, FIRST) == {}  # a thick cloud stays dark
    assert ci.light_with(*PARIS, [lit(0, 100, clear), lit(1, 100, clear)], 100.0, FIRST)[FIRST] < 0.5 * clear


def test_the_clouds_of_an_hour_are_those_of_its_start_and_its_end() -> None:
    for covers, goes_up in (((0, 100), True), ((100, 0), True), ((0, 70), False)):  # 50, 50 and 35 % over the hour, 40 % in the image
        assert (FIRST in ci.light_with(*PARIS, [lit(0, covers[0], 50.0), lit(1, covers[1], 50.0)], 40.0, FIRST)) is goes_up


def test_the_light_is_left_alone_where_the_clouds_are() -> None:
    assert ci.light_with(*PARIS, [lit(0, 0, None), lit(1, 0, None)], 100.0, FIRST) == {}  # not known stays not known
    assert set(ci.light_with(*PARIS, [lit(0, 0, 300.0), lit(1, 0, 300.0, 61, 1.0), lit(2, 0, 300.0)], 100.0, FIRST)) == {FIRST}  # the rain, and the hour after it
    assert ci.light_with(*PARIS, [lit(0, 0, 0.0), lit(1, 0, 0.0)], 100.0, MIDNIGHT) == {}


async def test_only_the_series_of_the_drawn_sky_has_the_light_of_the_image(service: AggregatorService, monkeypatch: pytest.MonkeyPatch) -> None:
    real = service.fetch_weather_with_fallback

    async def sunny(*args: Any, **more: Any) -> Any:
        bundle, fallback = await real(*args, **more)
        if bundle.get("hourly_all"):
            update = {"weather_code": 0, "cloud_cover_pct": 0, "cloud_low_pct": 0, "shortwave_wm2": 300.0}
            bundle = {**bundle, "hourly_all": [h.model_copy(update=update) for h in bundle["hourly_all"]]}
        return {**bundle, "current": bundle["current"].model_copy(update={"weather_code": 0})}, fallback

    monkeypatch.setattr(service, "fetch_weather_with_fallback", sunny)

    async def read() -> tuple[Any, Any]:
        full = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
        return full, await service.build_points_response([PARIS], elevations=[50])

    before, before_places = await read()
    service.cloud_image = Held(mask(1.0), seen(20000))
    after, after_places = await read()
    assert after.current.weather_code == 3 and after.sky_hourly.cloud_mid_pct[0] == 100
    was, now = before.sky_hourly.shortwave_wm2, after.sky_hourly.shortwave_wm2
    assert was[:6] == [300] * 6 and now[0] < 240 and all(v < 300 for v in now[:3]) and now[5:] == was[5:]
    for name in ("shortwave_wm2", "uv_index"):
        assert [getattr(h, name) for h in after.hourly] == [getattr(h, name) for h in before.hourly]
    assert [h.shortwave_wm2 for h in after_places.places[0].hourly] == [h.shortwave_wm2 for h in before_places.places[0].hourly]
    assert after.daily == before.daily


async def test_eumetsat_is_named_for_the_light_alone(service: AggregatorService) -> None:
    bundle: dict[str, Any] = {"hourly_all": [lit(h, 100, 900.0) for h in range(4)], "attribution": "a"}
    sky = CurrentWeather(weather_code=3)
    service.cloud_image = Held(mask(1.0), seen(20000))
    out, now = service._with_cloud_image(*PARIS, NOW, bundle, sky, DRY_STEPS, DRY)
    assert now is sky and out["hourly_all"] == bundle["hourly_all"] and FIRST in out["sky_light"] and "EUMETSAT" in out["attribution"]
    assert "sky_light" not in bundle and service._with_cloud_image(*PARIS, NOW, bundle, sky, DRY_STEPS, DRY, 24)[0] is bundle  # `/v1/points` has no drawn sky


# ------------------------------------------------------------------------------------------------ the shadow, and the switches


def gateway_answer(request: httpx.Request) -> httpx.Response:
    midnight = NOW // 86400 * 86400
    assert request.url.params["timeformat"] == "iso8601"
    times = [em.datetime.fromtimestamp(midnight + HOUR * i, tz=em.timezone.utc).strftime("%Y-%m-%dT%H:%M") for i in range(48)]
    one = {"utc_offset_seconds": 0, "hourly": {"time": times, "cloud_cover": [100] * 48, "weather_code": [3] * 48, "precipitation": [0.0] * 48}}
    return httpx.Response(200, json=[one] * len(request.url.params["latitude"].split(",")))


async def test_the_shadow_writes_what_is_served_beside_what_would_be(sim_clock: SimClock, tmp_path: Path) -> None:
    sim_clock.now = FIRST + 30 - SimClock.EPOCH
    provider = Provider(answer=gateway_answer)
    files = ShadowFiles(tmp_path, 400)
    held = Held(mask(0.0, FIRST - 1800), seen(20000, at=FIRST), seen(900, lat=43.6, lon=1.4, at=FIRST, station="31000001"))
    pilot = shadow.CloudImageShadow(MeteoFranceWeatherCollector("http://gateway.test", http_client=provider.client()), held, files)
    assert await pilot.check() and not await pilot.check()
    assert provider.count == 3 and provider.query(0)["models"] == "meteofrance_seamless"
    with np.load(files.path(FIRST), allow_pickle=False) as z:
        used = np.isfinite(z["share"])
        assert len(used) == 117 and used.sum() + z["in_mist"].sum() == 117 and z["in_mist"].any()
        assert z["image_utc"] == FIRST - 1800 and bool(z["visibility_known"])
        assert (z["served_cover"] == 100).all() and (z["served_code"] == 3).all()
        assert z["image_cover"][used].tolist() == [[0, 20, 35, 65, 100]] * int(used.sum())
        assert z["image_code"][used].tolist() == [[1, 1, 2, 3, 3]] * int(used.sum()) and (z["image_code_now"][used] == 0).all()
        assert (z["image_cover"][~used] == 100).all() and (z["image_code_now"][~used] == 3).all() and not z["kept_overcast"].any()
    assert files.path(FIRST).stat().st_size < 12_000
    again = shadow.CloudImageShadow(pilot.french, held, files)
    assert not await again.check() and provider.count == 3  # already written before a restart
    sim_clock.now = FIRST + HOUR + 16 * 60 - SimClock.EPOCH
    assert not await pilot.check()  # too late for that hour


async def test_the_shadow_of_a_night_keeps_what_the_image_saw_beside_what_is_served(sim_clock: SimClock, tmp_path: Path) -> None:
    turn = FIRST + 9 * HOUR
    sim_clock.now = turn + 30 - SimClock.EPOCH
    held = Held(mask(0.0, turn - 1800), seen(20000, at=turn))
    pilot = shadow.CloudImageShadow(MeteoFranceWeatherCollector("http://gateway.test", http_client=Provider(answer=gateway_answer).client()), held, ShadowFiles(tmp_path, 400))
    assert await pilot.check()
    with np.load(pilot.files.path(turn), allow_pickle=False) as z:
        assert z["kept_overcast"].all() and (z["share"] == 0).all()
        assert (z["image_cover"] == 100).all() and (z["image_code_now"] == 3).all()


async def test_the_shadow_waits_for_the_first_image_after_a_start_then_says_there_was_none(sim_clock: SimClock, tmp_path: Path) -> None:
    provider = Provider(answer=gateway_answer)
    french = MeteoFranceWeatherCollector("http://gateway.test", http_client=provider.client())
    held, files = Held(None), ShadowFiles(tmp_path, 400)
    pilot = shadow.CloudImageShadow(french, held, files)
    sim_clock.now = FIRST + 30 - SimClock.EPOCH
    assert not await pilot.check() and provider.count == 0
    sim_clock.now = FIRST + 90 - SimClock.EPOCH
    held.mask, held.mist = mask(0.0, FIRST - 1800), ci.Mist([seen(20000, at=FIRST)])
    assert await pilot.check()
    held.mask, sim_clock.now = None, FIRST + HOUR + shadow.WAIT_S - 30 - SimClock.EPOCH
    assert not await pilot.check()
    sim_clock.advance(30)
    assert await pilot.check()
    with np.load(files.path(FIRST + HOUR), allow_pickle=False) as z:
        assert z["image_utc"] == 0 and np.isnan(z["share"]).all()


def test_the_stations_are_public_ones_in_the_image() -> None:
    places = shadow.stations()
    assert len(set(places.station.tolist())) == len(places.station) == 117
    assert all(ci.share_of(mask(), float(lat), float(lon)) == 0.0 for lat, lon in zip(places.lat, places.lon, strict=True))


def test_off_by_default_and_the_switches(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = "import sys, app.main as m; assert m.cloud_image_reader is None and m.aggregator.cloud_image is None; assert 'app.services.cloud_image_shadow' not in sys.modules"
    subprocess.run([sys.executable, "-c", asked], check=True, cwd=ROOT, timeout=120)
    client = Provider(payload={}).client()
    parts: dict[str, Any] = {
        "meteofrance_weather": MeteoFranceWeatherCollector("http://gateway.test", http_client=client),
        "meteofrance_obs": MeteoFranceObsCollector("key", client),
        "meteofrance_radar": MeteoFranceRadarCollector("http://gateway.test", http_client=client),
    }
    monkeypatch.setattr(main.aggregator, "cloud_image", None)
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    for name, part in parts.items():
        monkeypatch.setattr(main.aggregator, name, part)
    monkeypatch.setenv(ci.ENV_FLAG, "0")
    assert main._make_cloud_image() == (None, None)
    monkeypatch.setenv(shadow.ENV_FLAG, "1")
    reader, pilot = main._make_cloud_image()
    assert reader is not None and pilot is not None and main.aggregator.cloud_image is None  # in shadow, no answer reads it
    assert "eumetsat_cloud_mask" not in {c.provider_id for c in main.aggregator.get_listed_collectors()}
    monkeypatch.setenv(shadow.ENV_FLAG, "0")
    monkeypatch.setenv(ci.ENV_FLAG, "1")
    reader, pilot = main._make_cloud_image()
    assert pilot is None and main.aggregator.cloud_image is reader is not None
    assert "eumetsat_cloud_mask" in {c.provider_id for c in main.aggregator.get_listed_collectors()}
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", None)
    assert main._make_cloud_image() == (None, None)  # mist could not be told
