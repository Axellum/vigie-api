"""The Joint Typhoon Warning Center collector: the storms outside the NHC's basins, their forecast, and what is asked of the server.

The data is the JTWC's own, recorded (``tests/fixtures/jtwc``, README there): the feed of 2026-12-01 with no storm, the feed of
2026-10-28 (Super Typhoon In-fa in the western North Pacific, Tropical Cyclone Arnab in the north Indian Ocean, and an eastern Pacific
storm that is not read) with the two warning texts, and the southern hemisphere feed of 2025-02-26 with the texts of Alfred, Honde and
Bianca. Where a test changes a recording (a warning number, the longitudes), it says so. Nothing touches the network: the server is an
``httpx.MockTransport``.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterator, Optional

import httpx
import pytest
from shapely.geometry import shape

from app.collectors import nhc
from app.collectors.base import CollectorUnavailableError
from app.collectors.disasters import GDACSCollector
from app.collectors.jtwc import (
    RSS_URL,
    JTWCCollector,
    hazard_of,
    parse_feed,
    parse_warning_text,
)
from app.main import aggregator
from app.models.schemas import HazardCategory, SeverityLevel
from app.services.forecasts import storm_forecast
from app.services.geodesy import deduplicate_hazards
from tests.conftest import World
from tests.helpers import SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures"
JTWC = FIXTURES / "jtwc"
NO_STORM = (JTWC / "jtwc_2026-12-01_no_storm.rss").read_bytes()
NWPAC_NIO = (JTWC / "jtwc_2026-10-28_nwpac_nio.rss").read_bytes()
SOUTHERN = (JTWC / "jtwc_2025-02-26_southern_hemisphere.rss").read_bytes()
GDACS_TC = json.loads((FIXTURES / "gdacs" / "geteventlist_TC_2026-10-20_to_2026-11-10.json").read_text(encoding="utf-8"))


def utc(text: str) -> int:
    return int(datetime.fromisoformat(text.replace("Z", "+00:00")).replace(tzinfo=timezone.utc).timestamp())


def text_of(name: str) -> str:
    return (JTWC / name).read_text(encoding="ascii")


def storms_of(feed_bytes: bytes, texts: dict[str, str]) -> dict[str, Any]:
    """The storms of a recorded feed whose text is given (by file name), read by the parser."""
    feed = parse_feed(feed_bytes)
    out = {}
    for entry in feed.entries:
        name = entry.text_url.rsplit("/", 1)[-1]
        if name in texts:
            storm = parse_warning_text(texts[name], entry, feed.reference_utc)
            out[storm.name] = storm
    return out


IN_FA = lambda: storms_of(NWPAC_NIO, {"wp3026web.txt": text_of("wp3026web.txt")})["In-fa"]  # noqa: E731


# ------------------------------------------------------------------------------------------------ the feed


def test_the_feed_with_no_storm_is_an_empty_list_not_an_error() -> None:
    feed = parse_feed(NO_STORM)
    assert (feed.entries, feed.unreadable, feed.ignored) == ((), 0, 0)
    assert feed.reference_utc == utc("2026-12-01T07:46:02Z")  # the build time of the feed places the ddhhmm times


def test_the_feed_of_the_north_pacific_and_the_indian_ocean_gives_its_two_storms_and_ignores_the_eastern_pacific() -> None:
    feed = parse_feed(NWPAC_NIO)
    assert [(e.heading, e.number, e.basin, e.warning, e.final, e.season) for e in feed.entries] == [
        ("Tropical Cyclone 02B (Arnab)", 2, "B", 10, True, 2026),
        ("Super Typhoon 30W (In-fa)", 30, "W", 20, False, 2026),
    ]
    assert [e.text_url for e in feed.entries] == [
        "https://www.metoc.navy.mil/jtwc/products/io0226web.txt",
        "https://www.metoc.navy.mil/jtwc/products/wp3026web.txt",
    ]
    assert feed.ignored == 1 and feed.unreadable == 0  # Tropical Storm 22E (Vance) is the NHC's: counted, not read, never asked for


def test_the_southern_hemisphere_feed_gives_its_five_storms_and_not_the_formation_alerts() -> None:
    """The item also holds two Tropical Cyclone Formation Alerts (97S, 95S): they are not warnings and have no text of the kind."""
    feed = parse_feed(SOUTHERN)
    assert [(e.number, e.basin, e.name, e.warning) for e in feed.entries] == [
        (23, "S", "Honde", 2),
        (18, "P", "Alfred", 11),
        (21, "P", "Seru", 5),
        (22, "S", "Garance", 3),
        (20, "S", "Bianca", 7),
    ]
    assert feed.unreadable == 0 and "sh9725" not in b"".join(e.text_url.encode() for e in feed.entries).decode()


def test_a_document_that_is_not_the_feed_is_refused() -> None:
    for content in (b"<html>maintenance</html>", b'{"storms": []}', b"<rss><nothing/></rss>", b"<Error><Code>AccessDenied</Code></Error>"):
        with pytest.raises(ValueError):
            parse_feed(content)
    with pytest.raises(ValueError, match="larger"):
        parse_feed(b"<rss>" + b"x" * (600 * 1024))


def test_a_link_that_is_not_a_warning_text_of_the_jtwc_is_not_followed() -> None:
    """The addresses come from the feed: only an https address of the JTWC's own server, in its products folder, with the name of a warning."""
    good = NWPAC_NIO.decode()
    for bad in (
        "https://evil.example/jtwc/products/wp3026web.txt",
        "http://www.metoc.navy.mil/jtwc/products/wp3026web.txt",
        "https://www.metoc.navy.mil/other/wp3026web.txt",
        "https://www.metoc.navy.mil/jtwc/products/wp3026.gif",
        "https://www.metoc.navy.mil/jtwc/products/ep2226web.txt",
    ):
        feed = parse_feed(good.replace("https://www.metoc.navy.mil/jtwc/products/wp3026web.txt", bad).encode())
        assert [e.name for e in feed.entries] == ["Arnab"], bad
        assert feed.unreadable == 1  # the storm is counted as one that could not be read


# ------------------------------------------------------------------------------------------------ the warning texts


def test_the_warning_of_super_typhoon_in_fa_gives_its_position_wind_and_forecast() -> None:
    storm = IN_FA()
    assert (storm.id, storm.classification, storm.designation, storm.name, storm.basin, storm.warning) == (
        "w302026",
        "Super Typhoon",
        "30W",
        "In-fa",
        "W",
        "020",
    )
    assert storm.title == "Super Typhoon 30W (In-fa)"
    assert (storm.lat, storm.lon, storm.intensity_kt, storm.gust_kt) == (15.1, 158.9, 130.0, 160.0)
    assert (storm.movement_dir_deg, storm.movement_speed_kt) == (280.0, 10.0)
    assert storm.issued_utc == utc("2026-10-28T09:00:00Z") and storm.position_utc == utc("2026-10-28T06:00:00Z")  # the position is 3 hours older
    assert storm.advisory_url == "https://www.metoc.navy.mil/jtwc/products/wp3026web.txt" and not storm.final
    forecast = storm.forecast
    assert forecast is not None and (forecast.advisory, forecast.issued_utc, forecast.cones, forecast.watches_warnings) == ("020", storm.issued_utc, (), ())
    assert [p.tau_h for p in forecast.points] == [0, 12, 24, 36, 48, 60, 72, 96, 120]
    assert [(p.wind_kt, p.gust_kt) for p in forecast.points[:3]] == [(130.0, 160.0), (135.0, 165.0), (135.0, 165.0)]
    assert forecast.points[0].valid_utc == storm.position_utc
    assert [b.valid_utc - a.valid_utc for a, b in zip(forecast.points, forecast.points[1:], strict=False)][:3] == [12 * 3600] * 3
    assert forecast.points[1].geometry == {"type": "Point", "coordinates": [156.3, 15.5]}
    assert all(p.pressure_hpa is None for p in forecast.points[1:])  # the text gives a pressure at the warning position only


def test_the_pressure_of_the_warning_position_is_read_when_the_text_gives_it() -> None:
    alfred = storms_of(SOUTHERN, {"sh1825web.txt": text_of("sh1825web.txt")})["Alfred"]
    assert alfred.forecast is not None
    assert alfred.forecast.points[0].pressure_hpa == 969.0  # "MINIMUM CENTRAL PRESSURE AT 261200Z IS 969 MB"
    assert [p.pressure_hpa for p in alfred.forecast.points[1:]] == [None] * 7
    wp = IN_FA()
    assert wp.forecast is not None and wp.forecast.points[0].pressure_hpa is not None  # the text of In-fa gives one too


def test_the_forecast_times_cross_a_month_end() -> None:
    """Alfred's warning of 26 February: its forecast positions at 72, 96 and 120 hours are on 1, 2 and 3 March 2025 (``011200Z``...)."""
    alfred = storms_of(SOUTHERN, {"sh1825web.txt": text_of("sh1825web.txt")})["Alfred"]
    assert alfred.forecast is not None
    times = {p.tau_h: datetime.fromtimestamp(p.valid_utc, tz=timezone.utc).strftime("%Y-%m-%d %H:%M") for p in alfred.forecast.points}
    assert times[0] == "2025-02-26 12:00" and times[48] == "2025-02-28 12:00"
    assert (times[72], times[96], times[120]) == ("2025-03-01 12:00", "2025-03-02 12:00", "2025-03-03 12:00")
    assert (alfred.lat, alfred.lon, alfred.intensity_kt, alfred.basin, alfred.id) == (-15.5, 155.4, 85.0, "P", "p182025")


def test_a_southern_storm_has_a_negative_latitude_and_a_north_indian_one_its_own_basin_letter() -> None:
    honde = storms_of(SOUTHERN, {"sh2325web.txt": text_of("sh2325web.txt")})["Honde"]
    assert (honde.lat, honde.lon, honde.intensity_kt, honde.basin, honde.id) == (-23.4, 38.8, 50.0, "S", "s232025")
    arnab = storms_of(NWPAC_NIO, {"io0226web.txt": text_of("io0226web.txt")})["Arnab"]
    assert (arnab.lat, arnab.lon, arnab.intensity_kt, arnab.basin, arnab.id, arnab.final) == (16.4, 81.8, 55.0, "B", "b022026", True)


def test_what_the_text_says_of_the_stage_is_kept_in_its_words_and_a_forecast_with_no_radii_is_read() -> None:
    bianca = storms_of(SOUTHERN, {"sh2025web.txt": text_of("sh2025web.txt")})["Bianca"]
    assert bianca.forecast is not None
    assert [(p.tau_h, p.wind_kt, p.stage) for p in bianca.forecast.points] == [
        (0, 45.0, None),
        (12, 35.0, "DISSIPATING AS A SIGNIFICANT TROPICAL CYCLONE OVER WATER"),
        (24, 25.0, "DISSIPATED AS A SIGNIFICANT TROPICAL CYCLONE OVER WATER"),
    ]
    arnab = storms_of(NWPAC_NIO, {"io0226web.txt": text_of("io0226web.txt")})["Arnab"]
    assert arnab.forecast is not None and "OVER LAND" in (arnab.forecast.points[1].stage or "")


@pytest.mark.parametrize(
    ("replace", "message"),
    [
        (("WARNING POSITION:", "SOMETHING ELSE:"), "no warning position"),
        (("SUBJ/SUPER TYPHOON 30W (IN-FA)", "SUBJ/SUPER TYPHOON 30B (IN-FA)"), "basin B is not one of the product WTPN"),
        (("WTPN31 PGTW 280900", "WTPN31 KNES 280900"), "not a JTWC"),
        (("15.1N 158.9E", "95.1N 158.9E"), "outside the globe"),
        (("PGTW 280900", "PGTW 999999"), "no warning position or no issue time"),
    ],
)
def test_a_text_that_is_not_a_warning_or_has_no_position_is_refused(replace: tuple[str, str], message: str) -> None:
    feed = parse_feed(NWPAC_NIO)
    entry = next(e for e in feed.entries if e.number == 30)
    text = text_of("wp3026web.txt")
    assert replace[0] in text
    with pytest.raises(ValueError, match=message):
        parse_warning_text(text.replace(*replace), entry, feed.reference_utc)


def test_a_formation_alert_or_a_page_is_not_a_warning() -> None:
    entry = parse_feed(NWPAC_NIO).entries[0]
    for content in ("<html>maintenance</html>", "WTPN21 PGTW 280900\nSUBJ/TROPICAL CYCLONE FORMATION ALERT (INVEST 94W)//\nRMKS/\n", ""):
        with pytest.raises(ValueError):
            parse_warning_text(content, entry, utc("2026-10-28T10:00:00Z"))


# ------------------------------------------------------------------------------------------------ the hazard


def test_the_hazard_is_the_storm_at_its_position_with_the_wind_in_kmh_and_the_nhcs_levels() -> None:
    hazard = hazard_of(IN_FA())
    assert (hazard.id, hazard.category, hazard.source, hazard.sources) == ("jtwc_w302026", HazardCategory.HURRICANE, "JTWC", ["JTWC"])
    assert hazard.title == "Super Typhoon 30W (In-fa)" and (hazard.lat, hazard.lon) == (15.1, 158.9)
    assert (hazard.value_primary, hazard.value_unit, hazard.severity) == (240.8, "km/h", SeverityLevel.RED)  # 130 kt x 1.852
    assert hazard.timestamp_utc == utc("2026-10-28T09:00:00Z") and hazard.event_key == "cyclone:in-fa:2026"
    assert hazard.tsunami_warning is False


@pytest.mark.parametrize(
    ("kt", "level"),
    [(None, SeverityLevel.GREEN), (25, SeverityLevel.GREEN), (33, SeverityLevel.GREEN), (34, SeverityLevel.YELLOW), (63, SeverityLevel.YELLOW), (64, SeverityLevel.ORANGE),
     (95, SeverityLevel.ORANGE), (96, SeverityLevel.RED), (130, SeverityLevel.RED)],
)
def test_the_levels_are_the_nhcs_table_of_the_wind(kt: Optional[float], level: SeverityLevel) -> None:
    """The same table as the NHC's storms (>= 96 kt red, 64 to 95 orange, 34 to 63 yellow, less green): the function is the NHC's."""
    from dataclasses import replace

    storm = replace(IN_FA(), intensity_kt=kt)
    assert hazard_of(storm).severity == nhc.level_of(kt) == level
    assert (hazard_of(storm).value_primary is None) == (kt is None)


def test_the_five_real_warnings_have_their_levels_from_the_wind() -> None:
    """Honde 50 kt, Alfred 85 kt, Bianca 45 kt, Arnab 55 kt, In-fa 130 kt."""
    storms = {
        **storms_of(SOUTHERN, {n: text_of(n) for n in ("sh1825web.txt", "sh2325web.txt", "sh2025web.txt")}),
        **storms_of(NWPAC_NIO, {n: text_of(n) for n in ("wp3026web.txt", "io0226web.txt")}),
    }
    assert {name: (s.intensity_kt, hazard_of(s).severity.value) for name, s in storms.items()} == {
        "Honde": (50.0, "YELLOW"),
        "Alfred": (85.0, "ORANGE"),
        "Bianca": (45.0, "YELLOW"),
        "In-fa": (130.0, "RED"),
        "Arnab": (55.0, "YELLOW"),
    }


# ------------------------------------------------------------------------------------------------ the forecast


def test_the_forecast_is_a_track_and_the_positions_and_never_a_cone() -> None:
    storm = IN_FA()
    forecast = storm_forecast(hazard_of(storm), storm, source="JTWC", credit="jtwc", centre="the Joint Typhoon Warning Center")
    kinds: dict[str, int] = {}
    for feature in forecast.features:
        kinds[feature.properties["kind"]] = kinds.get(feature.properties["kind"], 0) + 1
    assert kinds == {"track": 1, "position": 9}  # no cone, no watches or warnings: the JTWC's text has none of either
    assert (forecast.kind, forecast.source, forecast.advisory, forecast.issued_utc) == ("tropical_cyclone", "JTWC", "020", storm.issued_utc)
    assert forecast.advisory_url == "https://www.metoc.navy.mil/jtwc/products/wp3026web.txt"
    assert "Joint Typhoon Warning Center" in (forecast.attribution or "") and "not the WMO" in (forecast.attribution or "")
    track = next(f for f in forecast.features if f.properties["kind"] == "track")
    positions = [f for f in forecast.features if f.properties["kind"] == "position"]
    assert track.geometry is not None and track.geometry["type"] == "LineString"
    assert track.geometry["coordinates"] == [p.geometry["coordinates"] for p in positions if p.geometry]  # through the positions, in order
    first = positions[0].properties
    assert (first["tau_h"], first["wind_kt"], first["wind_kmh"], first["gust_kt"]) == (0, 130.0, 240.8, 160.0)
    assert forecast.bbox == [138.1, 15.1, 158.9, 22.1]  # the positions of the forecast: 15.1 N 158.9 E at the start, 22.1 N 138.1 E at 120 hours
    assert len(json.dumps(forecast.model_dump())) < 8_000  # a few kilobytes: far from the 200 kB the site allows


def test_a_storm_across_the_date_line_is_cut_in_two_like_the_nhcs() -> None:
    """The longitudes of In-fa's real warning moved 30 degrees east by hand (158.9 E becomes 171.1 W...): its track then crosses 180."""

    def moved(match: re.Match[str]) -> str:
        lon = float(match.group(2)) + 30.0
        return f"{match.group(1)}{lon:.1f}E" if lon <= 180.0 else f"{match.group(1)}{360.0 - lon:.1f}W"

    text = re.sub(r"(\d{2}\.\dN )(\d{3}\.\d)E", moved, text_of("wp3026web.txt"))
    assert "W\n" in text and "171.1W" in text
    feed = parse_feed(NWPAC_NIO)
    storm = parse_warning_text(text, next(e for e in feed.entries if e.number == 30), feed.reference_utc)
    assert (storm.lat, storm.lon) == (15.1, -171.1)  # the hazard is a point: longitude within -180 and 180
    forecast = storm_forecast(hazard_of(storm), storm, source="JTWC", credit="jtwc")
    track = next(f for f in forecast.features if f.properties["kind"] == "track").geometry
    assert track is not None and track["type"] == "MultiLineString" and len(track["coordinates"]) == 2
    lons = [lon for part in track["coordinates"] for lon, _ in part]
    assert all(-180.0 <= lon <= 180.0 for lon in lons)
    pieces = sorted(track["coordinates"], key=lambda part: part[0][0])  # the west of the line (negative longitudes) and its east
    west, east = pieces
    assert all(lon < 0 for lon, _ in west) and all(lon > 0 for lon, _ in east)  # one piece on each side of 180
    assert west[0][0] == -171.1 and min(lon for lon, _ in west) >= -180.0 and abs(west[-1][0]) == 180.0 and abs(east[0][0]) == 180.0
    assert shape(track).is_valid
    assert all(-180.0 <= f.geometry["coordinates"][0] <= 180.0 for f in forecast.features if f.properties["kind"] == "position" and f.geometry)


# ------------------------------------------------------------------------------------------------ the collector


class Server:
    """The JTWC server as the collector sees it: the feed (with an ETag), the texts, and a count of what was asked."""

    def __init__(self, feed: bytes = NWPAC_NIO) -> None:
        self.feed = feed
        self.texts: dict[str, bytes] = {n.name: n.read_bytes() for n in JTWC.glob("*web.txt")}
        self.missing: set[str] = set()
        self.requests: list[tuple[str, str]] = []  # (file name, "200" / "304" / "403")
        self.headers: list[dict[str, str]] = []

    @property
    def etag(self) -> str:
        return '"' + hashlib.md5(self.feed).hexdigest() + '"'  # noqa: S324

    def __call__(self, request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        self.headers.append(dict(request.headers))
        if request.url.path == "/jtwc/rss/jtwc.rss":
            if request.headers.get("If-None-Match") == self.etag:
                self.requests.append((name, "304"))
                return httpx.Response(304, headers={"ETag": self.etag})
            self.requests.append((name, "200"))
            return httpx.Response(200, content=self.feed, headers={"ETag": self.etag, "Last-Modified": "Wed, 28 Oct 2026 10:12:02 GMT"})
        if name in self.texts and name not in self.missing:
            self.requests.append((name, "200"))
            return httpx.Response(200, content=self.texts[name])
        self.requests.append((name, "403"))
        return httpx.Response(403, text="<Error><Code>AccessDenied</Code></Error>")

    def count(self, name: str, status: Optional[str] = None) -> int:
        return sum(1 for n, s in self.requests if n == name and (status is None or s == status))


def collector_for(server: Callable[[httpx.Request], httpx.Response]) -> JTWCCollector:
    return JTWCCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))


@pytest.mark.asyncio
async def test_the_collector_reads_the_feed_and_each_text_once_and_then_only_asks_if_it_changed(sim_clock: SimClock) -> None:
    server = Server()
    collector = collector_for(server)
    hazards = await collector.fetch()
    assert sorted((h.id, h.severity.value) for h in hazards) == [("jtwc_b022026", "YELLOW"), ("jtwc_w302026", "RED")]
    assert collector.storm_for("jtwc_w302026") is not None and collector.storm_for("nhc_al092026") is None and collector.storm_for("x") is None
    assert (server.count("jtwc.rss"), server.count("wp3026web.txt"), server.count("io0226web.txt")) == (1, 1, 1)
    assert server.count("ep2226web.txt") == 0  # the eastern Pacific storm of the feed is the NHC's: its text is never asked for
    assert "If-None-Match" not in server.headers[0] and "user-agent" in server.headers[0] and server.headers[0]["host"] == "www.metoc.navy.mil"

    sim_clock.advance(599)
    await collector.fetch()  # inside the 600 s of the cache: no request at all
    assert len(server.requests) == 3

    sim_clock.advance(2)
    again = await collector.fetch()
    assert sorted(h.id for h in again) == ["jtwc_b022026", "jtwc_w302026"]
    assert server.requests[-1] == ("jtwc.rss", "304")  # the feed did not change: a conditional request answered with no body
    assert server.headers[-1]["if-none-match"] == server.etag
    assert (server.count("wp3026web.txt"), server.count("io0226web.txt")) == (1, 1)  # a warning never changes: its text is not asked for again
    assert all(s.forecast is not None for s in collector.last_state.storms)


@pytest.mark.asyncio
async def test_a_new_warning_brings_one_new_text_and_the_old_one_is_forgotten(sim_clock: SimClock) -> None:
    """The feed and the text of In-fa with the warning number changed by hand (20 becomes 21), the way the NHC test changes an advisory."""
    server = Server()
    collector = collector_for(server)
    await collector.fetch()
    server.feed = NWPAC_NIO.replace(b"Super Typhoon  30W (In-fa) Warning #20", b"Super Typhoon  30W (In-fa) Warning #21")
    server.texts["wp3026web.txt"] = server.texts["wp3026web.txt"].replace(b"WARNING NR 020", b"WARNING NR 021")
    sim_clock.advance(601)
    hazards = await collector.fetch()
    assert server.requests[-2] == ("jtwc.rss", "200") and server.count("wp3026web.txt") == 2 and server.count("io0226web.txt") == 1
    assert sorted(h.id for h in hazards) == ["jtwc_b022026", "jtwc_w302026"]  # the same hazard id: it is the same storm
    assert collector.storm_for("jtwc_w302026").warning == "021"  # type: ignore[union-attr]
    assert sorted(w for _, w in collector._texts) == [10, 21]  # the text of warning 20 was forgotten


@pytest.mark.asyncio
async def test_a_storm_that_leaves_the_feed_takes_its_hazard_with_it(sim_clock: SimClock) -> None:
    server = Server()
    collector = collector_for(server)
    await collector.fetch()
    server.feed = NO_STORM
    sim_clock.advance(601)
    assert await collector.fetch() == []
    assert collector.last_state.storms == () and collector._texts == {}


@pytest.mark.asyncio
async def test_a_feed_with_no_storm_is_a_healthy_empty_answer(sim_clock: SimClock) -> None:
    server = Server(NO_STORM)
    collector = collector_for(server)
    assert await collector.fetch() == []
    assert collector.get_health().consecutive_failures == 0 and server.count("jtwc.rss") == 1


@pytest.mark.asyncio
async def test_the_southern_storms_whose_text_is_not_there_are_not_hazards_and_are_asked_for_again_in_ten_minutes(sim_clock: SimClock) -> None:
    """The archive holds no text for Seru and Garance: the server answers 403 to them, as the JTWC's does for a file that is not there."""
    server = Server(SOUTHERN)
    collector = collector_for(server)
    hazards = await collector.fetch()
    assert sorted(h.id for h in hazards) == ["jtwc_p182025", "jtwc_s202025", "jtwc_s232025"]  # Alfred, Bianca, Honde: no position is made up for the others
    assert collector.last_state.texts_failed == 2
    assert server.count("sh2125web.txt") == server.count("sh2225web.txt") == 1

    # The feed has not changed (a 304), but the missing texts must not wait for the next warning, hours away: they are asked for again at
    # the next refresh, ten minutes later, and not before (the cache holds the feed for 600 s).
    server.texts["sh2125web.txt"] = server.texts["sh1825web.txt"].replace(b"18P (ALFRED)", b"21P (SERU)").replace(b"WARNING NR 011", b"WARNING NR 005")
    sim_clock.advance(599)
    await collector.fetch()
    assert server.count("sh2125web.txt") == 1 and server.count("jtwc.rss") == 1
    sim_clock.advance(2)
    again = await collector.fetch()
    assert (server.count("sh2125web.txt"), server.count("sh2225web.txt")) == (2, 2)
    assert server.count("jtwc.rss", "200") == 1 and server.count("jtwc.rss", "304") == 1  # the feed itself was not read again
    assert "jtwc_p212025" in {h.id for h in again}  # the storm whose text came back is a hazard now
    assert collector.last_state.texts_failed == 1


@pytest.mark.asyncio
async def test_a_text_older_than_the_feed_says_is_not_kept(sim_clock: SimClock) -> None:
    """A copy of the file that is late (warning 9, the feed says 10) is not shown and not remembered as the warning 10."""
    server = Server()
    server.texts["io0226web.txt"] = server.texts["io0226web.txt"].replace(b"WARNING NR 010", b"WARNING NR 009")
    collector = collector_for(server)
    hazards = await collector.fetch()
    assert [h.id for h in hazards] == ["jtwc_w302026"] and collector.last_state.texts_failed == 1
    server.texts["io0226web.txt"] = (JTWC / "io0226web.txt").read_bytes()
    sim_clock.advance(1_202)  # the ten minutes of the retry are over, and the cache of the feed too
    assert sorted(h.id for h in await collector.fetch()) == ["jtwc_b022026", "jtwc_w302026"]


@pytest.mark.asyncio
async def test_a_text_that_is_not_a_warning_is_a_missing_position_not_a_failure_of_the_source(sim_clock: SimClock) -> None:
    server = Server()
    server.texts["wp3026web.txt"] = b"<html>maintenance</html>"
    collector = collector_for(server)
    hazards = await collector.fetch()
    assert [h.id for h in hazards] == ["jtwc_b022026"] and collector.last_state.texts_failed == 1
    assert collector.get_health().consecutive_failures == 0


@pytest.mark.asyncio
async def test_a_feed_that_is_not_the_feed_is_a_failure_of_the_source(sim_clock: SimClock) -> None:
    server = Server(b"<html>maintenance</html>")
    collector = collector_for(server)
    with pytest.raises(CollectorUnavailableError):
        await collector.fetch()


@pytest.mark.asyncio
async def test_the_feed_is_asked_at_its_own_address_and_a_304_to_a_request_that_was_not_conditional_is_a_failure(sim_clock: SimClock) -> None:
    seen: list[str] = []

    def always_304(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        return httpx.Response(304)

    with pytest.raises(CollectorUnavailableError):
        await collector_for(always_304).fetch()
    assert seen == [RSS_URL] == ["https://www.metoc.navy.mil/jtwc/rss/jtwc.rss"]


# ------------------------------------------------------------------------------------------------ one event once


def gdacs_storm(name: str) -> Any:
    """The GDACS hazard of a storm of the recorded answer (``IN-FA-26``...), read by the collector's own parser; ``iscurrent`` is set
    to ``true``, which is what the record said while the storm lasted (it was read after it ended)."""
    payload = json.loads(json.dumps(GDACS_TC))
    payload["features"] = [f for f in payload["features"] if f["properties"]["eventname"] == name]
    for feature in payload["features"]:
        feature["properties"]["iscurrent"] = "true"
    parsed = GDACSCollector.parse_geojson(payload)
    assert len(parsed) == 1, name
    return parsed[0]


def test_the_same_storm_from_gdacs_and_the_jtwc_is_one_hazard_the_jtwcs() -> None:
    """GDACS's own record of In-fa (``IN-FA-26``, source JTWC, last position 29.4 N 141.5 E, 240.7 km/h, level Green) and the JTWC's warning 20."""
    gdacs, jtwc = gdacs_storm("IN-FA-26"), hazard_of(IN_FA())
    assert gdacs.event_key == jtwc.event_key == "cyclone:in-fa:2026"
    assert (gdacs.lat, gdacs.lon) == (29.4, 141.5) and abs(gdacs.lat - jtwc.lat) > 10  # GDACS places the storm at its last position
    merged = deduplicate_hazards([gdacs, jtwc])
    assert len(merged) == 1
    storm = merged[0]
    assert storm.id == "jtwc_w302026"  # the id the forecast route answers to
    assert sorted(storm.sources) == ["GDACS", "JTWC"] and storm.category == HazardCategory.HURRICANE
    assert (storm.lat, storm.lon, storm.title, storm.timestamp_utc) == (15.1, 158.9, "Super Typhoon 30W (In-fa)", utc("2026-10-28T09:00:00Z"))
    assert (storm.severity, storm.value_primary) == (SeverityLevel.RED, 240.8)  # the storm of now, by the JTWC's wind, not GDACS's level of the whole event
    assert deduplicate_hazards([jtwc, gdacs])[0].id == "jtwc_w302026"  # whatever the order


def test_the_level_of_now_wins_over_the_peak_gdacs_remembers() -> None:
    """Arnab: GDACS says Red (222 km/h at its peak, 2026-10-26 to 28); the warning of the 28th, 55 kt, is yellow."""
    gdacs = gdacs_storm("ARNAB-26")
    assert gdacs.severity == SeverityLevel.RED and gdacs.event_key == "cyclone:arnab:2026"
    arnab = hazard_of(storms_of(NWPAC_NIO, {"io0226web.txt": text_of("io0226web.txt")})["Arnab"])
    [merged] = deduplicate_hazards([gdacs, arnab])
    assert (merged.id, merged.severity, merged.value_primary) == ("jtwc_b022026", SeverityLevel.YELLOW, 101.9)


def test_two_storms_with_other_names_are_two_hazards_even_when_close() -> None:
    other = gdacs_storm("CEMPAKA-26")
    assert len(deduplicate_hazards([other, hazard_of(IN_FA())])) == 2


def test_a_season_year_in_gdacs_is_not_the_calendar_year_the_jtwc_hazard_is_keyed_with() -> None:
    """Read in the GDACS record of 2026-10-20 to 11-10: AGUEDA-27 (source RSMC, from 2026-10-20) carries the year of its southern *season*,
    where the storms GDACS takes from the JTWC carry the calendar year (IN-FA-26). A JTWC storm GDACS took from an RSMC is then two
    hazards: ADR 0077 says so (not solved: the key has one year)."""
    agueda = gdacs_storm("AGUEDA-27")
    assert agueda.event_key == "cyclone:agueda:2027"
    assert hazard_of(IN_FA()).event_key != agueda.event_key


# ------------------------------------------------------------------------------------------------ through the HTTP API


@pytest.fixture()
def typhoons(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    """Super Typhoon In-fa and Tropical Cyclone Arnab are active (the feed of 2026-10-28)."""
    server = Server()
    monkeypatch.setattr(aggregator, "jtwc", collector_for(server))
    world.jtwc_server = server  # type: ignore[attr-defined]
    yield world


def test_a_typhoon_is_a_point_with_the_usual_fields_and_says_it_has_a_forecast(typhoons: World) -> None:
    body = typhoons.client.get("/v1/geojson/hazards").json()
    features = {feature["id"]: feature for feature in body["features"]}
    assert set(features) == {"jtwc_w302026", "jtwc_b022026"}
    storm = features["jtwc_w302026"]
    assert storm["geometry"] == {"type": "Point", "coordinates": [158.9, 15.1]}
    props = storm["properties"]
    assert (props["category"], props["severity"], props["title"], props["source"]) == ("HURRICANE", "RED", "Super Typhoon 30W (In-fa)", "JTWC")
    assert (props["value_primary"], props["value_unit"], props["has_forecast"]) == (240.8, "km/h", True)
    assert "Joint Typhoon Warning Center" in props["attribution"] and "not the WMO" in props["attribution"]


def test_the_forecast_route_answers_for_a_typhoon_and_a_missing_one_is_a_404(typhoons: World) -> None:
    forecast = typhoons.client.get("/v1/geojson/hazards/jtwc_w302026/forecast")
    assert forecast.status_code == 200
    body = forecast.json()
    kinds = sorted(f["properties"]["kind"] for f in body["features"])
    assert kinds == ["position"] * 9 + ["track"] and body["source"] == "JTWC" and body["advisory"] == "020"
    assert body["advisory_url"] == "https://www.metoc.navy.mil/jtwc/products/wp3026web.txt" and "Joint Typhoon" in body["attribution"]
    assert typhoons.client.get("/v1/geojson/hazards/jtwc_w992026/forecast").status_code == 404


def test_a_typhoon_whose_text_could_not_be_read_is_not_a_hazard(typhoons: World) -> None:
    typhoons.jtwc_server.missing.add("wp3026web.txt")  # type: ignore[attr-defined]
    body = typhoons.client.get("/v1/geojson/hazards").json()
    assert [f["id"] for f in body["features"]] == ["jtwc_b022026"]


def test_the_frame_of_the_displays_carries_them_in_its_unchanged_format(typhoons: World) -> None:
    """The HAZ line keeps its 12 fields (docs/embedded-frame.md): a typhoon is a line like the others, and the CRC holds."""
    from app.services.embedded_frame import verify_embedded_frame_crc

    frame = typhoons.client.get("/v1/embedded/frame").text
    assert verify_embedded_frame_crc(frame)
    lines = {line.split("|")[1]: line.split("|") for line in frame.splitlines() if line.startswith("HAZ|")}
    assert set(lines) == {"jtwc_w302026", "jtwc_b022026"}
    assert all(len(fields) == 12 and len(fields[1]) <= 28 for fields in lines.values())


def test_the_collector_is_in_the_health_of_the_api_and_the_hazard_sources(typhoons: World) -> None:
    ids = {p["provider_id"] for p in typhoons.client.get("/v1/providers").json()}
    assert "jtwc_storms" in ids
    assert aggregator.jtwc in aggregator.hazard_collectors()
    assert aggregator.hazards_with_forecast() == set()  # nothing read yet in this process: the ids come from the last answers
    typhoons.client.get("/v1/geojson/hazards")
    assert aggregator.hazards_with_forecast() == {"jtwc_w302026", "jtwc_b022026"}


def test_a_typhoon_is_an_event_of_the_cyclone_family_like_an_nhc_storm(typhoons: World) -> None:
    events = typhoons.client.get("/v1/events").json()["events"]
    [event] = [e for e in events if e["category"] == "HURRICANE" and e["hazards"][0]["id"] == "jtwc_w302026"]
    assert (event["kind"], event["family"], event["level"], event["impact"], event["sources"]) == ("hazard", "cyclone", "RED", 90, ["JTWC"])
    assert event["title"] == "Super Typhoon 30W (In-fa)" and "Joint Typhoon Warning Center" in event["attribution"]


def test_a_watched_point_near_a_typhoon_is_told_and_a_silent_jtwc_is_named(typhoons: World, watched_points_write_on: None, monkeypatch: pytest.MonkeyPatch) -> None:
    from unittest.mock import AsyncMock

    response = typhoons.client.post("/v1/watched-points", json={"name": "Atoll", "kind": "place", "lat": 15.0, "lon": 158.5, "radius_km": 100.0})
    assert response.status_code == 200
    [atoll] = typhoons.client.get("/v1/watched-points/status").json()["points"]
    assert atoll["state"] == "events" and [e["id"] for e in atoll["events"]] == ["jtwc_w302026"]
    assert atoll["unreachable_sources"] == []
    monkeypatch.setattr(aggregator.jtwc, "fetch", AsyncMock(side_effect=RuntimeError("JTWC is down")))
    [again] = typhoons.client.get("/v1/watched-points/status").json()["points"]
    assert again["unreachable_sources"] == ["jtwc_storms"]  # a point is never "quiet" while a hazard source of the world is silent
