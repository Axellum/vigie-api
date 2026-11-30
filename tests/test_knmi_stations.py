"""KNMI (``knmi_stations``): the 10-minute wind of the Dutch stations, read from a recorded file of KNMI's Open Data API (ADR 0065).

The API needs a key: it goes in the ``Authorization`` header to the API only, never to the signed address of KNMI's storage that the
API hands out, and neither the key nor that address (its query carries a token and names the user of the key) is in an error, a
``last_error``, an answer or a log line.
"""

from __future__ import annotations

import asyncio
import io
import json
import logging
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

import h5py
import httpx
import pytest
from fastapi.testclient import TestClient

from app.collectors import knmi_stations as knmi
from app.collectors import station_registry
from app.collectors.base import CollectorUnavailableError
from app.main import aggregator, app
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "knmi_stations"
FILE = "KMDS__OPER_P___10M_OBS_L2_202611301110.nc"
CONTENT = (FIXTURES / FILE).read_bytes()
LISTING = json.loads((FIXTURES / "listing.json").read_text(encoding="utf-8"))
MEASURED = int(datetime(2026, 11, 30, 11, 10, tzinfo=timezone.utc).timestamp())
KEY = "made-up-knmi-key"  # not a real key (low entropy on purpose: the secret scan reads a key-like literal as a leak)
API_HOST = "api.dataplatform.knmi.nl"
STORAGE = "https://knmi-kdp-datasets-eu-west-1.s3.eu-west-1.amazonaws.com/10-minute-in-situ-meteorological-observations/1.0/"
SIGNED = "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Security-Token=made-up-token&X-Amz-Signature=made-up-signature&x-user=made-up-user"
HIDDEN = ("X-Amz", "made-up-token", "made-up-signature", "made-up-user", KEY)


def listing_of(name: str) -> dict[str, Any]:
    return {**LISTING, "files": [{**LISTING["files"][0], "filename": name}]}


class Api:
    """KNMI's Open Data API and its storage as recorded: the newest file is ``newest``; every request is kept."""

    def __init__(self, newest: str = FILE, storage: Callable[[httpx.Request], httpx.Response] | None = None) -> None:
        self.newest = newest
        self.storage = storage or (lambda request: httpx.Response(200, content=CONTENT))
        self.seen: list[httpx.Request] = []
        self.asked: Counter[str] = Counter()

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if request.url.host == API_HOST:
            if request.url.path.endswith("/files"):
                self.asked["listing"] += 1
                return httpx.Response(200, json=listing_of(self.newest))
            self.asked["url"] += 1
            name = request.url.path.split("/")[-2]
            return httpx.Response(200, json={"contentType": "application/x-netcdf", "temporaryDownloadUrl": STORAGE + name + SIGNED})
        self.asked["file"] += 1
        return self.storage(request)


def collector_with(handler: Callable[[httpx.Request], httpx.Response], key: str = KEY) -> knmi.KnmiStationsCollector:
    return knmi.KnmiStationsCollector(api_key=key, http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


# ------------------------------------------------------------------------------------------------------------------ the file


def test_the_file_gives_the_wind_of_every_station_with_its_name_and_elevation() -> None:
    readings = knmi.parse_file(CONTENT)
    assert len(readings) == 57  # 58 stations, one without a 10-minute mean
    saba = readings["NL-78871"]  # the Caribbean Netherlands
    assert (saba.name, saba.lat, saba.lon, saba.alt_m, saba.measured_utc) == ("Saba Airport", 17.6461, -63.2208, 31, MEASURED)
    assert (saba.wind_speed_kmh, saba.wind_gust_kmh, saba.wind_from_deg) == (33.3, 40.4, 103)
    platform = readings["NL-06205"]  # A12-CPP, in the North Sea: a wind, no direction
    assert (platform.name, platform.wind_speed_kmh, platform.wind_from_deg) == ("A12-CPP", 42.7, None)
    assert all(r.anemometer_m is None for r in readings.values())  # the file does not say it


def test_a_file_without_its_variables_or_that_is_not_netcdf_is_refused() -> None:
    buffer = io.BytesIO()
    with h5py.File(buffer, "w") as data:
        data["ff"] = [[1.0]]
    with pytest.raises(ValueError, match="lacks"):
        knmi.parse_file(buffer.getvalue())
    with pytest.raises(ValueError, match="NetCDF"):
        knmi.parse_file(b"<html><body>maintenance</body></html>")


def test_the_next_file_is_asked_once_it_is_in_the_api() -> None:
    assert knmi.seconds_to_next_file(MEASURED + 120) == 150  # 11:12 -> 11:14:30
    assert knmi.seconds_to_next_file(MEASURED + 260) == 60  # at least a minute


# ------------------------------------------------------------------------------------------------------------------ the collector


def test_the_key_goes_to_the_api_only_and_a_file_is_downloaded_once(sim_clock: SimClock) -> None:
    api = Api()
    collector = collector_with(api)
    first = asyncio.run(collector.fetch_latest())
    assert len(first.readings) == 57 and not first.stale
    assert [r.url.host for r in api.seen] == [API_HOST, API_HOST, "knmi-kdp-datasets-eu-west-1.s3.eu-west-1.amazonaws.com"]
    assert [r.headers.get("Authorization") for r in api.seen] == [KEY, KEY, None]
    params = api.seen[0].url.params
    assert (params["maxKeys"], params["orderBy"], params["sorting"]) == ("1", "created", "desc")
    sim_clock.advance(knmi.TEN_MINUTES_S + 1)
    again = asyncio.run(collector.fetch_latest())
    assert api.asked == Counter({"listing": 2, "url": 1, "file": 1}) and len(again.readings) == 57  # the same file: not again


def test_a_day_of_the_map_reads_each_new_file_once_far_under_1000_requests_an_hour(sim_clock: SimClock) -> None:
    api = Api()
    collector = collector_with(api)
    networks = [station_wind.Network(knmi.NETWORK, collector)]
    world = parse_bbox("-180,-90,180,90")
    per_hour: Counter[int] = Counter()

    async def day() -> None:
        for _ in range(24 * 20):
            api.newest = f"KMDS__OPER_P___10M_OBS_L2_{int(sim_clock.time()) // 600}.nc"  # a new file every 10 minutes
            before = len(api.seen)
            await station_wind.wind_map(networks, world, sim_clock.time())
            per_hour[int(sim_clock.time()) // 3600] += sum(1 for r in api.seen[before:] if r.url.host == API_HOST)
            sim_clock.advance(180)

    asyncio.run(day())
    assert api.asked["url"] == api.asked["file"] and 100 <= api.asked["file"] <= 145  # each new file once
    assert api.asked["listing"] <= 145 and max(per_hour.values()) <= 1000 * 0.9  # the quota of app/collectors/budget.py


def test_the_quota_is_1000_requests_an_hour() -> None:
    quota = collector_with(Api()).budget.status(0.0)
    assert quota is not None and [(limit.window_s, limit.limit, limit.budget) for limit in quota.limits] == [(3600, 1000.0, 900.0)]


def test_a_collector_without_a_key_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(knmi.KEY_ENV, raising=False)
    api = Api()
    collector = knmi.KnmiStationsCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(api)))
    with pytest.raises(CollectorUnavailableError, match=knmi.KEY_ENV):
        asyncio.run(collector.fetch_latest())
    assert api.seen == []


# ------------------------------------------------------------------------------------------------------------------ the secrets


def test_control_httpx_logs_the_signed_address_without_the_filter(caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch) -> None:
    """If this fails the next test proves nothing: httpx writes the address of each request, query included, at INFO level."""
    monkeypatch.setattr(logging.getLogger("httpx"), "filters", [])
    caplog.set_level(logging.INFO, logger="httpx")

    async def ask() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: httpx.Response(200))) as client:
            await client.get(STORAGE + FILE + SIGNED)

    asyncio.run(ask())
    assert "made-up-signature" in caplog.text


def test_the_signed_address_is_cut_from_the_log_lines(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO, logger="httpx")
    asyncio.run(collector_with(Api()).fetch_latest())
    assert FILE + "?REDACTED" in caplog.text
    assert not any(hidden in caplog.text for hidden in HIDDEN)


@pytest.mark.parametrize(
    "storage",
    [
        lambda request: httpx.Response(403, text=f"<Error>AccessDenied for {request.url}</Error>"),
        lambda request: httpx.Response(500, text=f"error for {request.url}"),
    ],
)
def test_a_download_that_fails_says_so_without_the_signed_address(storage: Any, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    collector = collector_with(Api(storage=storage))
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_latest())
    told = " ".join([str(raised.value), collector.last_error or "", caplog.text])
    assert FILE in (collector.last_error or "") and "HTTP" in (collector.last_error or "")
    assert not any(hidden in told for hidden in HIDDEN)


def test_a_download_that_cannot_connect_says_so_without_the_signed_address(caplog: pytest.LogCaptureFixture) -> None:
    def unreachable(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"All connection attempts failed for {request.url}", request=request)

    caplog.set_level(logging.INFO)
    collector = collector_with(Api(storage=unreachable))
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_latest())
    told = " ".join([str(raised.value), collector.last_error or "", caplog.text])
    assert "ConnectError" in (collector.last_error or "") and not any(hidden in told for hidden in HIDDEN)


def test_an_api_that_fails_never_shows_the_key(caplog: pytest.LogCaptureFixture) -> None:
    def refusing(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {request.url} with {request.headers.get('Authorization')}", request=request)

    caplog.set_level(logging.INFO)
    collector = collector_with(refusing)
    with pytest.raises(CollectorUnavailableError) as raised:
        asyncio.run(collector.fetch_latest())
    assert KEY not in str(raised.value) and KEY not in (collector.last_error or "") and KEY not in caplog.text


# ------------------------------------------------------------------------------------------------------------------ the instance


def test_without_a_key_the_network_is_off_and_health_says_why(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(knmi.KEY_ENV, raising=False)
    assert "knmi_stations" not in station_registry.networks_from_env({})
    assert knmi.KEY_ENV in station_registry.off_reason("knmi_stations", {})
    left_out = {station_registry.ENV: "dwd_stations", knmi.KEY_ENV: KEY}
    assert station_registry.ENV in station_registry.off_reason("knmi_stations", left_out)
    read = station_registry.networks_from_env({knmi.KEY_ENV: KEY})["knmi_stations"]
    assert isinstance(read, knmi.KnmiStationsCollector) and read.secrets == (KEY,)
    monkeypatch.setattr(aggregator, "station_networks", {})
    health = TestClient(app).get("/v1/health").json()
    off = {s["provider_id"]: s["reason"] for s in health["disabled_sources"]}
    assert knmi.KEY_ENV in off["knmi_stations"] and KEY not in json.dumps(health)


def test_the_map_shows_the_dutch_stations_with_their_credit(sim_clock: SimClock) -> None:
    collector = collector_with(Api())
    networks = [station_wind.meteofrance(None), station_wind.Network(knmi.NETWORK, collector)]
    sim_clock.advance(MEASURED + 300 - sim_clock.time())
    answer = asyncio.run(station_wind.wind_map(networks, parse_bbox("-70,10,8,56"), sim_clock.time()))
    assert answer.status == "ok" and "NL-78871" in [s.id for s in answer.stations]
    assert answer.licence == "CC BY 4.0" and answer.attribution.startswith("Source: KNMI")
