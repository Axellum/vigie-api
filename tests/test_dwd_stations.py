"""DWD (``dwd_stations``): the latest 10-minute wind of the German stations, read from recorded reports (ADR 0065)."""

from __future__ import annotations

import asyncio
import gzip
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.collectors import dwd_stations as dwd
from app.services import station_wind
from app.services.fires import parse_bbox
from tests.helpers import SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "dwd_stations"
LISTING = (FIXTURES / "listing.html").read_text(encoding="utf-8")
FIRST = "Z__C_EDZW_20261130090500_bda01%2Csynop_bufr_GER_999999_999999__MW_882.geojson.gz"
SECOND = "Z__C_EDZW_20261130092701_bda01%2Csynop_bufr_GER_999999_999999__MW_886.geojson.gz"
REPORTS = {
    FIRST: (FIXTURES / "report-20261130090500.geojson").read_bytes(),
    SECOND: (FIXTURES / "report-20261130092701.geojson").read_bytes(),
}
EMPTY = json.dumps({"type": "FeatureCollection", "features": []}).encode()


def utc(hour: int, minute: int) -> int:
    return int(datetime(2026, 11, 30, hour, minute, tzinfo=timezone.utc).timestamp())


def report(name: str) -> dict:
    return json.loads(REPORTS[name])


class Folder:
    """The DWD's report folder as recorded: its listing and the files (gzipped, as served), recording every request."""

    def __init__(self, listing: str = LISTING) -> None:
        self.listing = listing
        self.asked: Counter[str] = Counter()

    def answer(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        self.asked[url] += 1
        if url == dwd.FOLDER_URL:
            return httpx.Response(200, text=self.listing)
        name = url.removeprefix(dwd.FOLDER_URL)
        if name in self.listing:
            return httpx.Response(200, content=gzip.compress(REPORTS.get(name, EMPTY)))
        return httpx.Response(404)

    def collector(self) -> dwd.DwdStationsCollector:
        return dwd.DwdStationsCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(self.answer)))


def at(sim_clock: SimClock, epoch: float) -> None:
    sim_clock.advance(epoch - sim_clock.time())


def test_the_listing_gives_the_report_files_oldest_first() -> None:
    files = dwd.files_in_listing(LISTING)
    assert len(files) == 10
    assert files[0] == (utc(9, 45) - 2 * 86_400, "Z__C_EDZW_20261128094500_bda01%2Csynop_bufr_GER_999999_999999__MW_486.geojson.gz")
    assert files[-1][0] == utc(9, 43) + 1 and files[-1][1].endswith("__MW_888.geojson.gz")
    assert (utc(9, 5), FIRST) in files and dwd.files_in_listing("<html>nothing</html>") == []


def test_a_report_gives_the_10_minute_wind_as_measured() -> None:
    readings = dwd.parse_reports(report(FIRST))
    # five stations sent a 10-minute wind; "Oberharz am Brocken-Stieglitzecke" sent none and is left out
    assert sorted(readings) == ["DE-10015", "DE-10129", "DE-10381", "DE-10453", "DE-10961"]
    helgoland = readings["DE-10015"]
    assert (helgoland.name, helgoland.lat, helgoland.lon) == ("Helgoland", 54.17497, 7.89199)
    assert (helgoland.wind_speed_kmh, helgoland.wind_gust_kmh, helgoland.wind_from_deg) == (23.0, 32.8, 200)  # 6.4 and 9.1 m/s
    assert helgoland.measured_utc == utc(8, 50) and helgoland.alt_m is None and helgoland.air_temp_c is None
    dahlem = readings["DE-10381"]
    assert (dahlem.name, dahlem.wind_speed_kmh, dahlem.wind_gust_kmh) == ("Berlin-Dahlem(FU)", 10.8, None)  # no gust in its report
    assert dahlem.measured_utc == utc(9, 0) and dahlem.anemometer_m == 36.0  # its anemometer is 36 m above the ground
    assert readings["DE-10453"].anemometer_m == 27.0 and helgoland.anemometer_m == 10.0


def test_the_height_of_the_anemometer_is_read_as_sent() -> None:
    elements = {sid: dwd._elements(f["properties"]) for sid, f in zip(("helgoland", "brocken"), report(FIRST)["features"][:2], strict=True)}
    assert dwd.wind_of(elements["helgoland"]) == (6.4, 200.0, 9.1, 10.0)
    assert dwd.wind_of(elements["brocken"]) == (8.4, 320.0, 10.3, 27.0)  # the Brocken's anemometer is 27 m above the ground


def test_a_file_that_is_not_geojson_is_refused() -> None:
    with pytest.raises(ValueError, match="FeatureCollection"):
        dwd.parse_reports({"error": "maintenance"})


def test_each_file_is_read_once_and_the_newest_report_of_a_station_is_kept(sim_clock: SimClock) -> None:
    folder = Folder()
    collector = folder.collector()
    at(sim_clock, utc(9, 50))

    latest = asyncio.run(collector.fetch_latest())
    # the listing, then the nine files of the last 75 minutes (the file of 28 November is not read)
    assert folder.asked[dwd.FOLDER_URL] == 1 and sum(folder.asked.values()) == 10
    bremerhaven = latest.readings["DE-10129"]
    assert bremerhaven.measured_utc == utc(9, 0)  # 08:50 in the first file, 09:00 in the second: the newest is kept
    assert len(latest.readings) == 5

    sim_clock.advance(dwd.TEN_MINUTES_S + 1)
    folder.listing = LISTING.replace(FIRST, FIRST.replace("MW_882", "MW_889").replace("20261130090500", "20261130095500"))
    again = asyncio.run(collector.fetch_latest())
    # the listing again, and only the file it had not read
    assert folder.asked[dwd.FOLDER_URL] == 2 and sum(folder.asked.values()) == 12
    assert again.readings["DE-10015"].measured_utc == utc(8, 50)

    sim_clock.advance(2 * 3600)
    old = asyncio.run(collector.fetch_latest())
    assert old.readings == {}  # reports older than two hours are forgotten


def test_a_day_of_the_map_reads_the_listing_every_10_minutes(sim_clock: SimClock) -> None:
    """The site asks the whole world every 3 minutes: the listing is read once per 10 minutes, a file never twice."""
    folder = Folder()
    networks = [station_wind.Network(dwd.NETWORK, folder.collector())]
    world = parse_bbox("-180,-90,180,90")
    at(sim_clock, utc(9, 50))

    async def day() -> None:
        for _ in range(24 * 20):
            await station_wind.wind_map(networks, world, sim_clock.time())
            sim_clock.advance(180)

    asyncio.run(day())
    assert 100 <= folder.asked[dwd.FOLDER_URL] <= 145  # at most once per 10 minutes (every 12 minutes when asked every 3)
    assert max(folder.asked.values()) == folder.asked[dwd.FOLDER_URL]  # every file once
    assert sum(folder.asked.values()) <= 1000 * 0.9  # the ceiling of app/collectors/budget.py


def test_the_map_shows_the_german_stations_with_their_credit(sim_clock: SimClock) -> None:
    folder = Folder()
    networks = [station_wind.meteofrance(None), station_wind.Network(dwd.NETWORK, folder.collector())]
    north = parse_bbox("5,52,10,56")
    at(sim_clock, utc(9, 50))
    answer = asyncio.run(station_wind.wind_map(networks, north, sim_clock.time()))
    assert answer.status == "ok" and [s.id for s in answer.stations] == ["DE-10015", "DE-10129"]
    assert answer.stations[0].source == "dwd_stations" and answer.stations[0].age_minutes == 60
    assert answer.stations[0].anemometer_m == 10.0 and answer.stations[0].name == "Helgoland"
    assert answer.licence == "CC BY 4.0" and answer.attribution.startswith("Source: Deutscher Wetterdienst")
