"""The hours of ``GET /v1/point`` in France and in the overseas territories: UV index, rain probability, pressure history.

The Météo-France models (AROME, ARPEGE, AROME-OM) give no UV index and no rain probability, and AROME-OM no hour before now and
nothing after +37 h. Open-Meteo's hourly part, which the point already asks for in France (``include_hourly``), gives them: its values
complete the hours of the models where these have none (``with_uv_and_rain_probability``), and in the overseas territories its past
pressure and its 3-hourly hours complete ``pressure_history`` and ``medium_hourly``.

The answers are those recorded on 2026-12-18 at Paris and Fort-de-France (``tests/fixtures/point_hourly_blocks/README.md``); the
AROME-OM steps are built in the shape of the gateway's. No test touches the network.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import pytest

from app import clock as app_clock
from app.attribution import OPEN_METEO_WEATHER, credit_text
from app.collectors.meteofrance_overseas import MeteoFranceOverseasCollector
from app.collectors.meteofrance_weather import MeteoFranceWeatherCollector
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DeviceType, HourlyWeatherPoint
from tests.helpers import Provider, SimClock, make_service

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "point_hourly_blocks"
RECORDED_AT = datetime(2026, 12, 18, 12, 12, tzinfo=timezone.utc).timestamp()
NOW_HOUR = int(RECORDED_AT) // 3600 * 3600
PARIS = (48.85, 2.35)
FORT_DE_FRANCE = (14.6, -61.05)
OVERSEAS_OFFSET_S = -4 * 3600
OVERSEAS_STEPS = 37  # the hours of AROME-OM at Fort-de-France on 2026-12-18: from the current hour to +36 h


def _recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def _open_meteo_hours(place: str, key: str = "hourly_all") -> dict[int, HourlyWeatherPoint]:
    """The hours the collector reads from the recorded hourly part (``hourly_all``, or ``medium_hours`` beyond +72 h): what the point
    is expected to take over, hour by hour."""
    kept = OpenMeteoCollector.keep_rain_beyond(OpenMeteoCollector.parse_hourly(_recorded(f"{place}_open_meteo_hourly")))
    return {p.time_utc: p for p in kept[key]}


class OpenMeteoAnswers(Provider):
    """Open-Meteo's recorded daily and hourly parts at a place; while ``fail_hourly`` is set, the hourly part answers 503."""

    def __init__(self, place: str, fail_hourly: bool = False) -> None:
        self.fail_hourly = fail_hourly
        self.hourly, self.daily = _recorded(f"{place}_open_meteo_hourly"), _recorded(f"{place}_open_meteo_daily")
        super().__init__(answer=self.respond)

    def respond(self, request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if "past_hours" in params:
            return httpx.Response(503) if self.fail_hourly else httpx.Response(200, json=self.hourly)
        if "daily" in params:
            return httpx.Response(200, json=self.daily)
        return httpx.Response(503)  # the "now" part: a point served by the models does not ask for it


def _open_meteo(place: str, *, fail_hourly: bool = False) -> OpenMeteoAnswers:
    return OpenMeteoAnswers(place, fail_hourly)


def _series(provider: Provider) -> list[httpx.Request]:
    """The requests of the hourly part itself, without GFS's freezing levels read with it (ADR 0103)."""
    return [r for r in provider.with_param("past_hours") if r.url.params.get("models") != OpenMeteoCollector.FREEZING_MODEL]


def _levels(provider: Provider) -> list[httpx.Request]:
    """The requests of GFS's freezing levels, made with each read of the hourly part (ADR 0103)."""
    return [r for r in provider.requests if r.url.params.get("models") == OpenMeteoCollector.FREEZING_MODEL]


def _gateway_of_paris() -> Provider:
    now, daily = _recorded("paris_gateway_now"), _recorded("paris_gateway_daily")

    def answer(request: httpx.Request) -> httpx.Response:
        if "current" not in request.url.params:
            return httpx.Response(200, json=daily)
        local = datetime.fromtimestamp(app_clock.wall() // 900 * 900 + now["utc_offset_seconds"], tz=timezone.utc)
        return httpx.Response(200, json={**now, "current": {**now["current"], "time": local.strftime("%Y-%m-%dT%H:%M")}})

    return Provider(answer=answer)


def _iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _gateway_overseas() -> Provider:
    """AROME-OM as the gateway answers it at the time of the request: the hour that ends at each step, from the current hour on, no
    hour before it."""
    return Provider(answer=lambda request: httpx.Response(200, json=_overseas_answer(int(app_clock.wall()) // 3600 * 3600)))


def _overseas_answer(now_hour: int) -> dict[str, Any]:
    steps = [
        {
            "time": _iso(now_hour + 3600 * k),
            "temperature_c": 27.0 + (k % 5) * 0.2,
            "humidity_pct": 75.0,
            "wind_kmh": 18.0,
            "wind_direction_deg": 80.0,
            "gust_kmh": 30.0,
            "pressure_hpa": 1013.4,
            "cloud_cover_pct": 40.0,
            "precip_mm": 0.0,
        }
        for k in range(OVERSEAS_STEPS)
    ]
    body = {
        "source_model": "meteofrance-arome-om",
        "attribution": "x",
        "window": "guadeloupe-martinique",
        "utc_offset_s": OVERSEAS_OFFSET_S,
        "run": _iso(now_hour - 3600 * 6),
        "nearest_node": {"lat": 14.6, "lon": -61.075},
        "steps": steps,
    }
    return body


def _count(hours: list[HourlyWeatherPoint], field: str) -> str:
    return f"{sum(getattr(h, field) is not None for h in hours)}/{len(hours)}"


@pytest.fixture()
def recorded_clock(sim_clock: SimClock) -> SimClock:
    """The simulated clock at the instant of the recording: the hours of the answers are then the hours of the point."""
    sim_clock.EPOCH = RECORDED_AT
    return sim_clock


# ------------------------------------------------------------------------------------------------ France (Paris)


@pytest.mark.asyncio
async def test_paris_hours_have_the_uv_index_and_the_rain_probability_of_open_meteo(recorded_clock: SimClock, tmp_path: Path) -> None:
    gateway, public = _gateway_of_paris(), _open_meteo("paris")
    service = make_service(
        tmp_path / "paris.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    point = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)

    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    hours = point.hourly
    assert hours is not None and len(hours) >= 70
    # Before the correction: uv_index 0/72 and precipitation_probability_pct 0/72 (the models have none).
    assert _count(hours, "uv_index") == f"{len(hours)}/{len(hours)}", _count(hours, "uv_index")
    assert _count(hours, "precipitation_probability_pct") == f"{len(hours)}/{len(hours)}", _count(hours, "precipitation_probability_pct")

    # Open-Meteo's own values, hour by hour: nothing is worked out, nothing is spread over a neighbour.
    expected = _open_meteo_hours("paris")
    assert [(h.time_utc, h.uv_index, h.precipitation_probability_pct) for h in hours] == [
        (h.time_utc, expected[h.time_utc].uv_index, expected[h.time_utc].precipitation_probability_pct) for h in hours
    ]
    # The temperature of each hour is the gateway's up to 48 hours ahead, then Open-Meteo's from the 54th on, with six hours to pass
    # from one to the other (ADR 0028, amendment of 2026-12-25); the wind stays the gateway's to the end.
    gateway_hours = {
        p.time_utc: p for p in OpenMeteoCollector.parse_hourly(_recorded("paris_gateway_daily"), extra_hour=True)["hourly_all"]
    }
    assert [h.time_utc for h in hours] == [NOW_HOUR + 3600 * k for k in range(len(hours))]
    own, other = ([source[h.time_utc].temp_c for h in hours] for source in (gateway_hours, expected))
    temps = [h.temp_c for h in hours]
    assert temps[:49] == own[:49]
    assert temps[49:54] == [round(own[48 + k] + (other[48 + k] - own[48 + k]) * k / 6, 1) for k in range(1, 6)]
    assert temps[54:] == other[54:]
    assert own[54:] != other[54:]  # the two answers differ there: the assertion above tells them apart
    assert all(h.wind_kmh == gateway_hours[h.time_utc].wind_kmh for h in hours)
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")


@pytest.mark.asyncio
async def test_paris_costs_the_same_requests_with_or_without_the_correction(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The hourly part of Open-Meteo was already asked, GFS's freezing levels with it: reading its UV index and rain probability costs
    nothing."""
    gateway, public = _gateway_of_paris(), _open_meteo("paris")
    service = make_service(
        tmp_path / "paris-cost.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
    assert gateway.count == 2
    # The daily part, the hourly part, and GFS's freezing levels read with it.
    assert len(public.requests) == 3 and len(_series(public)) == 1 and len(_levels(public)) == 1


def test_the_hours_of_the_models_keep_their_own_values_and_gain_only_what_they_lack() -> None:
    from app.collectors.meteofrance_weather import with_uv_and_rain_probability

    own = [
        HourlyWeatherPoint(time_utc=0, temp_c=10.0, uv_index=0.0, precipitation_probability_pct=None),
        HourlyWeatherPoint(time_utc=3600, temp_c=11.0),
        HourlyWeatherPoint(time_utc=7200, temp_c=12.0),
    ]
    public = {
        "hourly_all": [
            HourlyWeatherPoint(time_utc=0, temp_c=99.0, uv_index=5.0, precipitation_probability_pct=30),
            HourlyWeatherPoint(time_utc=3600, temp_c=99.0, uv_index=None, precipitation_probability_pct=60),
            # no hour at 7200: nothing is asked of a neighbour
            HourlyWeatherPoint(time_utc=10800, temp_c=99.0, uv_index=7.0, precipitation_probability_pct=90),
        ]
    }
    bundle = {"hourly_all": own, "attribution": "base"}
    out = with_uv_and_rain_probability(bundle, public)
    assert out is not None
    got = {h.time_utc: (h.temp_c, h.uv_index, h.precipitation_probability_pct) for h in out["hourly_all"]}
    assert got == {0: (10.0, 0.0, 30), 3600: (11.0, None, 60), 7200: (12.0, None, None)}  # no hour added at 10800
    assert credit_text(*OPEN_METEO_WEATHER) in out["attribution"]


def test_nothing_is_added_and_no_credit_when_open_meteo_has_nothing_to_give() -> None:
    from app.collectors.meteofrance_weather import with_uv_and_rain_probability

    bundle = {"hourly_all": [HourlyWeatherPoint(time_utc=0, temp_c=10.0)], "attribution": "base"}
    for public in (None, {}, {"hourly_all": []}, {"hourly_all": [HourlyWeatherPoint(time_utc=0, temp_c=1.0)]}):
        assert with_uv_and_rain_probability(bundle, public) is bundle
    assert with_uv_and_rain_probability(None, {"hourly_all": []}) is None


# ------------------------------------------------------------------------------------------------ overseas (Fort-de-France)


def _overseas_service(tmp_path: Path, gateway: Provider, public: Provider) -> Any:
    return make_service(
        tmp_path / "fdf.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_overseas=MeteoFranceOverseasCollector("http://gateway.test", http_client=gateway.client()),
    )


@pytest.mark.asyncio
async def test_fort_de_france_hours_pressure_history_and_medium_hours_come_from_open_meteo(
    recorded_clock: SimClock, tmp_path: Path
) -> None:
    public = _open_meteo("fort_de_france")
    service = _overseas_service(tmp_path, _gateway_overseas(), public)
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)

    assert point.weather_provider == "Météo-France (AROME Outre-mer)"
    hours = point.hourly
    assert hours is not None and len(hours) == OVERSEAS_STEPS
    # Before the correction: uv_index 0/37, precipitation_probability_pct 0/37, pressure_history null, medium_hourly null.
    assert _count(hours, "uv_index") == f"{OVERSEAS_STEPS}/{OVERSEAS_STEPS}", _count(hours, "uv_index")
    assert _count(hours, "precipitation_probability_pct") == f"{OVERSEAS_STEPS}/{OVERSEAS_STEPS}"
    expected = _open_meteo_hours("fort_de_france")
    assert [(h.time_utc, h.uv_index, h.precipitation_probability_pct) for h in hours] == [
        (h.time_utc, expected[h.time_utc].uv_index, expected[h.time_utc].precipitation_probability_pct) for h in hours
    ]
    assert all(h.temp_c is not None and h.pressure_hpa == 1013.4 for h in hours)  # the model's hours are the model's

    # The 24 hours before the current one, Open-Meteo's mean sea-level pressure: AROME-OM gives no hour before now.
    history = point.pressure_history
    assert history is not None
    assert [(p.time_utc, p.pressure_hpa) for p in history] == [
        (t, expected[t].pressure_hpa) for t in range(NOW_HOUR - 24 * 3600, NOW_HOUR, 3600) if expected[t].pressure_hpa is not None
    ]
    assert len(history) == 24

    # Three-hourly hours from where the hourly ones stop, up to the 7th day, Open-Meteo's.
    medium = point.medium_hourly
    assert medium is not None and len(medium) > 20
    assert all(m.time_utc > hours[-1].time_utc and m.time_utc <= NOW_HOUR + 168 * 3600 and (m.time_utc // 3600) % 3 == 0 for m in medium)
    expected_medium = _open_meteo_hours("fort_de_france", "medium_hours")
    assert all(m.time_utc in expected_medium and m.temp_c == expected_medium[m.time_utc].temp_c for m in medium)
    assert credit_text(*OPEN_METEO_WEATHER) in (point.weather_attribution or "")

    # Left unknown: no source asked gives the apparent temperature of now (Open-Meteo's is a forecast of another model's hour,
    # and Vigie does not work it out).
    assert point.current is not None and point.current.feels_like_c is None


@pytest.mark.asyncio
async def test_a_failing_hourly_part_leaves_the_overseas_hours_as_the_model_gave_them(recorded_clock: SimClock, tmp_path: Path) -> None:
    service = _overseas_service(tmp_path, _gateway_overseas(), _open_meteo("fort_de_france", fail_hourly=True))
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME Outre-mer)"
    assert point.hourly is not None and len(point.hourly) == OVERSEAS_STEPS
    assert all(h.uv_index is None and h.precipitation_probability_pct is None for h in point.hourly)
    assert point.pressure_history is None and point.medium_hourly is None


@pytest.mark.asyncio
async def test_the_overseas_hourly_part_is_asked_once_and_only_for_the_full_point(recorded_clock: SimClock, tmp_path: Path) -> None:
    """One more request for a full point of the overseas territories (kept 6 hours per cell), none for the compact one."""
    compact = _open_meteo("fort_de_france")
    await _overseas_service(tmp_path, _gateway_overseas(), compact).build_point_response(*FORT_DE_FRANCE, compact=True)
    assert len(compact.with_param("past_hours")) == 0

    full = _open_meteo("fort_de_france")
    service = _overseas_service(tmp_path, _gateway_overseas(), full)
    for _ in range(2):
        await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    # The hourly part once (cached) with GFS's freezing levels, the daily part once.
    assert len(_series(full)) == 1 and len(_levels(full)) == 1 and len(full.requests) == 3


# ------------------------------------------------------------------------------------------------ an expired hourly part


@pytest.mark.asyncio
async def test_an_expired_overseas_hourly_part_that_cannot_be_read_again_is_left_out(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The hourly part is kept 6 hours per cell. Asked again past that and failing, it used to be served from its expired entry without
    a word: the UV index, the rain probability, the past pressure and the 3-hourly hours of a series hours old, as if fresh (failure
    injected at +21,601 s). They are now left out, as when it fails cold, the point served by the model as before. The failure is kept
    for the delay of the collector's circuit (ADR 0094: before, it was asked again at each full point), and the values come back at the
    first full point after that delay once the part answers."""
    gateway, public = _gateway_overseas(), _open_meteo("fort_de_france")
    service = _overseas_service(tmp_path, gateway, public)
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.pressure_history is not None and point.medium_hourly is not None  # read fresh

    recorded_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    public.fail_hourly = True
    asked = [len(_series(public))]
    gateway_asked = []
    for _ in range(2):  # the first full point after the 6 hours, then a second one
        point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
        assert point.weather_provider == "Météo-France (AROME Outre-mer)"
        assert point.hourly is not None and len(point.hourly) == OVERSEAS_STEPS
        assert all(h.uv_index is None and h.precipitation_probability_pct is None for h in point.hourly)
        assert point.pressure_history is None and point.medium_hourly is None
        asked.append(len(_series(public)))
        gateway_asked.append(gateway.count)
    assert asked[0] < asked[1] == asked[2]  # asked once: the second full point, within the delay, does not ask it again (ADR 0094)
    assert gateway_asked[0] == gateway_asked[1]  # while the model's answer of the cell is read once (kept 15 minutes)

    public.fail_hourly = False
    recorded_clock.advance(service.open_meteo.recovery_timeout_seconds)
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert len(_series(public)) == asked[2] + 1
    assert point.hourly is not None and _count(point.hourly, "uv_index") == f"{OVERSEAS_STEPS}/{OVERSEAS_STEPS}"
    assert point.pressure_history is not None and point.medium_hourly is not None


@pytest.mark.asyncio
async def test_paris_leaves_out_an_expired_hourly_part_that_cannot_be_read_again(recorded_clock: SimClock, tmp_path: Path) -> None:
    """The same in France: past its 6 hours and failing, the hourly part gives the hours of the models nothing (UV index, rain
    probability, freezing level), rather than the values of an expired series served as fresh."""
    gateway, public = _gateway_of_paris(), _open_meteo("paris")
    service = make_service(
        tmp_path / "paris-expired.db",
        open_meteo=OpenMeteoCollector(http_client=public.client()),
        meteofrance_weather=MeteoFranceWeatherCollector("http://gateway.test", http_client=gateway.client()),
    )
    point = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
    assert point.hourly is not None and all(h.uv_index is not None for h in point.hourly)

    recorded_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    public.fail_hourly = True
    point = await service.build_point_response(*PARIS, device_type=DeviceType.WEB, compact=False)
    assert point.weather_provider == "Météo-France (AROME, ARPEGE)"
    assert point.hourly
    assert all(h.uv_index is None and h.precipitation_probability_pct is None and h.freezing_level_m is None for h in point.hourly)


@pytest.mark.asyncio
async def test_the_answer_held_for_a_late_instance_of_our_own_still_completes_the_hours(
    recorded_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The limit of the rule above: while our own Open-Meteo instance is late, the hourly part it gave stands in up to
    ``KEPT_ANSWER_GRACE_S`` past its 6 hours, as every part does (ADR 0039); the public API is not asked. Only an expired series kept
    for a read that failed, of whatever age, is left out."""
    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "http://open-meteo.internal:8081/v1/forecast")
    recorded = _open_meteo("fort_de_france")
    late = {"now": False}

    def own_instance(request: httpx.Request) -> httpx.Response:
        if late["now"] and "past_hours" in request.url.params:
            raise httpx.ReadTimeout("slow", request=request)
        return recorded.respond(request)

    own = Provider(answer=own_instance)
    service = _overseas_service(tmp_path, _gateway_overseas(), own)
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.pressure_history is not None and point.medium_hourly is not None

    recorded_clock.advance(OpenMeteoCollector.HOURLY_TTL_SECONDS + 1)
    late["now"] = True
    point = await service.build_point_response(*FORT_DE_FRANCE, device_type=DeviceType.WEB, compact=False)
    assert point.hourly is not None and _count(point.hourly, "uv_index") == f"{OVERSEAS_STEPS}/{OVERSEAS_STEPS}"
    assert point.pressure_history is not None and point.medium_hourly is not None
    assert {request.url.host for request in own.requests} == {"open-meteo.internal"}
