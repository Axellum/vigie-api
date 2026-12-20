"""A hazard whose notice has ended is no longer served, and the age of a stale Kp is the age of its measurement.

A hazard source that fails after a good read serves its last answer, marked stale, up to a ceiling (6 h for the NWS alerts and the
tsunami messages, #365). Within that ceiling, an alert of that answer must still end when its own notice ends:

- an NWS alert ends at the later of its CAP ``expires`` and ``ends``, the rule ``GET /v1/vigilances`` already follows
  (``app.services.vigilance.is_active``). A Tornado Warning that expired 30 minutes after it was read was still served RED 5 h 30 later;
- a tsunami message ends at its CAP ``expires``, or three hours after it was sent when it has none (``ACTIVE_FOR_S``). That end was
  applied only when the list was read, so a stale answer kept the alert up to the 6 hours of the ceiling after the read;
- the Kp of NOAA SWPC is the value of a 3-hour interval that starts at its ``time_tag``. Its age was counted from the read of the file,
  so an interval read near its end and served stale 3 hours later was nearly 6 hours old. It is now counted from its ``time_tag``
  (never less than the age of the read), and its ceiling of 3 hours applies to that age.

The collectors are the real ones; the providers are ``httpx.MockTransport`` servers; the clock is simulated.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.collectors.base import parse_iso_utc
from app.collectors.disasters import NOAANWSCollector
from app.collectors.kept import KeptCodec
from app.collectors.space_weather import NOAASWPCCollector
from app.collectors.tsunami import TsunamiCollector
from app.models.schemas import HazardAlert, SpaceWeatherStatus
from app.models.vigilance import Vigilance
from app.services.aggregator import AggregatorService
from app.services.vigilance import is_active
from tests import storm_samples as S
from tests.helpers import SimClock, make_service
from tests.test_tsunami import PANAMA, TsunamiServer

TORNADO_ID = "urn:oid:2.49.0.1.840.0.tornado1"


class Service:
    """A provider: ``answer`` while ``up``, HTTP 503 while it is down; every request is counted."""

    def __init__(self, answer: Any) -> None:
        self.answer = answer
        self.up = True
        self.requests = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests += 1
        if not self.up:
            return httpx.Response(503, text="Service Unavailable")
        return self.answer(request) if callable(self.answer) else httpx.Response(200, json=self.answer)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def iso(epoch: float) -> str:
    from datetime import datetime, timezone

    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+00:00")


def tornado_warning(sent: float, expires: float, ends: Any = None) -> dict[str, Any]:
    """An NWS answer with one Tornado Warning (severity Extreme: RED), sent at ``sent``, its notice ending at ``expires`` / ``ends``."""
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "id": f"https://api.weather.gov/alerts/{TORNADO_ID}",
                "type": "Feature",
                "geometry": {"type": "Polygon", "coordinates": [[[-97.6, 35.4], [-97.4, 35.4], [-97.4, 35.6], [-97.6, 35.6], [-97.6, 35.4]]]},
                "properties": {
                    "id": TORNADO_ID,
                    "areaDesc": "Oklahoma, OK",
                    "sent": iso(sent),
                    "effective": iso(sent),
                    "onset": iso(sent),
                    "expires": iso(expires),
                    "ends": None if ends is None else iso(ends),
                    "status": "Actual",
                    "messageType": "Alert",
                    "severity": "Extreme",
                    "event": "Tornado Warning",
                    "senderName": "NWS Norman OK",
                    "headline": "Tornado Warning issued by NWS Norman OK",
                },
            }
        ],
    }


def nws_hazards(api: AggregatorService) -> tuple[list[tuple[str, str]], list[str]]:
    """The NWS hazards of a reading (id and severity) and the stale sources it lists."""
    reading = asyncio.run(api.collect_hazards_reading())
    return [(h.id, h.severity.value) for h in reading.hazards if h.source == "NOAA_NWS"], [s.provider for s in reading.stale]


# ---------------------------------------------------------------------------------------------------------------- the NWS


def test_an_nws_alert_served_stale_ends_when_its_notice_expires(tmp_path: Path, sim_clock: SimClock) -> None:
    read_at = sim_clock.time()
    nws = Service(tornado_warning(sent=read_at, expires=read_at + 30 * 60))
    collector = NOAANWSCollector(http_client=nws.client())
    api = make_service(tmp_path / "nws.db", noaa_nws=collector)

    assert nws_hazards(api) == ([("noaa_9.0.1.840.0.tornado1", "RED")], [])  # read fresh

    nws.up = False
    sim_clock.advance(20 * 60)  # the NWS fails 20 minutes later: its last answer is served, marked stale, the warning still in force
    assert nws_hazards(api) == ([("noaa_9.0.1.840.0.tornado1", "RED")], ["noaa_nws"])

    sim_clock.advance(10 * 60 + 1)  # one second past its expiry: the warning is over, even if the answer that carried it is served
    assert nws_hazards(api) == ([], ["noaa_nws"])
    memo = api._hazard_memo
    assert nws_hazards(api) == ([], ["noaa_nws"]) and api._hazard_memo is memo  # the same list without it: nothing fused again
    sim_clock.advance(5 * 3600)  # 5 h 30 after the read, still under the 6 h ceiling of the source
    assert nws_hazards(api) == ([], ["noaa_nws"])
    # ... as GET /v1/vigilances already says
    assert [v for v in collector.last_vigilances if is_active(v, sim_clock.time())] == []


def test_an_nws_alert_lasts_until_the_later_of_its_expiry_and_its_end(tmp_path: Path, sim_clock: SimClock) -> None:
    read_at = sim_clock.time()
    nws = Service(tornado_warning(sent=read_at, expires=read_at + 30 * 60, ends=read_at + 2 * 3600))
    api = make_service(tmp_path / "nws.db", noaa_nws=NOAANWSCollector(http_client=nws.client()))
    assert nws_hazards(api)[0] == [("noaa_9.0.1.840.0.tornado1", "RED")]

    nws.up = False
    sim_clock.advance(2 * 3600)  # past its expiry, at its end: still in force, as GET /v1/vigilances says
    assert nws_hazards(api) == ([("noaa_9.0.1.840.0.tornado1", "RED")], ["noaa_nws"])
    sim_clock.advance(1)
    assert nws_hazards(api) == ([], ["noaa_nws"])


def test_a_fresh_nws_answer_is_the_same_list_as_before(tmp_path: Path, sim_clock: SimClock) -> None:
    """While no alert has ended, the list served is the very list the collector read: nothing is copied, nothing changes."""
    read_at = sim_clock.time()
    nws = Service(tornado_warning(sent=read_at, expires=read_at + 30 * 60))
    collector = NOAANWSCollector(http_client=nws.client())
    api = make_service(tmp_path / "nws.db", noaa_nws=collector)
    first = asyncio.run(api.collect_hazards_reading()).hazards
    second = asyncio.run(api.collect_hazards_reading()).hazards
    assert [h.model_dump_json() for h in first] == [h.model_dump_json() for h in second]
    assert asyncio.run(collector.fetch()) is asyncio.run(collector.fetch())


def test_the_end_of_an_alert_is_kept_with_the_answer_for_a_restart(sim_clock: SimClock) -> None:
    """The copy of the last answer read back after a restart (ADR 0099) keeps the end of each alert: it still ends on time."""
    read_at = sim_clock.time()
    hazards = NOAANWSCollector.parse_alerts(tornado_warning(sent=read_at, expires=read_at + 1800, ends=read_at + 3600))
    assert [h.ends_utc for h in hazards] == [int(read_at) + 3600]
    codec = KeptCodec.of(list[HazardAlert], list[Vigilance])
    copy, _ = codec.decode(codec.encode(hazards, []))
    assert [(h.id, h.ends_utc, h.event_key) for h in copy] == [(h.id, h.ends_utc, h.event_key) for h in hazards]


# ---------------------------------------------------------------------------------------------------------------- the tsunamis


class DownableTsunamiServer(TsunamiServer):
    """tsunami.gov as recorded, until it is down (HTTP 503)."""

    up = True

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if not self.up:
            return httpx.Response(503, text="Service Unavailable")
        return super().__call__(request)


def tsunami_hazards(api: AggregatorService) -> tuple[list[str], list[str]]:
    reading = asyncio.run(api.collect_hazards_reading())
    return [h.title for h in reading.hazards if h.id.startswith("tsunami_")], [s.provider for s in reading.stale]


def test_a_tsunami_message_served_stale_ends_three_hours_after_it_was_sent(tmp_path: Path, sim_clock: SimClock) -> None:
    """The PTWC messages of the Panama earthquake carry no ``expires``: each one counts for three hours after it was sent."""
    sim_clock.EPOCH = S.at(PANAMA, "17:00")
    server = DownableTsunamiServer(sim_clock)
    collector = TsunamiCollector(http_client=httpx.AsyncClient(transport=httpx.MockTransport(server)))
    api = make_service(tmp_path / "tsunami.db", tsunami=collector)

    def at(label: str) -> tuple[list[str], list[str]]:
        sim_clock.now = S.at(PANAMA, label) - sim_clock.EPOCH
        return tsunami_hazards(api)

    assert at("18:55") == (["Tsunami 1-3 meters - PANAMA"], [])  # read fresh
    latest_sent = max(a.message.sent_utc or 0 for a in collector.last_state.events[0].alerts)
    assert S.at(PANAMA, "18:30") < latest_sent < S.at(PANAMA, "18:55")

    server.up = False
    assert at("20:00") == (["Tsunami 1-3 meters - PANAMA"], ["tsunami_warning_centers"])  # stale, the messages still in force
    sim_clock.now = latest_sent + 3 * 3600 - sim_clock.EPOCH
    assert tsunami_hazards(api) == (["Tsunami 1-3 meters - PANAMA"], ["tsunami_warning_centers"])  # its last second
    sim_clock.advance(1)
    assert tsunami_hazards(api) == ([], ["tsunami_warning_centers"])  # over, though the answer is 2 h 50 min old, under its 6 h
    assert at("23:59") == ([], ["tsunami_warning_centers"])  # 5 h 04 min after the read, still under the 6 h ceiling


# ---------------------------------------------------------------------------------------------------------------- the Kp


def kp_answer(time_tag: str, kp: float = 6.33) -> list[dict[str, Any]]:
    return [{"time_tag": "2026-10-19T21:00:00", "Kp": 2.0}, {"time_tag": time_tag, "Kp": kp}]


def test_the_age_of_a_stale_kp_is_counted_from_the_start_of_its_interval(tmp_path: Path, sim_clock: SimClock) -> None:
    interval = parse_iso_utc("2026-10-20T00:00:00")
    assert interval is not None
    sim_clock.EPOCH = interval + 3600  # the file is read one hour into the interval
    swpc = Service(kp_answer("2026-10-20T00:00:00"))
    collector = NOAASWPCCollector(http_client=swpc.client())
    api = make_service(tmp_path / "swpc.db", swpc=collector)

    first = asyncio.run(api.get_space_weather_safe())
    assert first.solar_kp == 6.3 and "stale" not in first.model_dump()  # fresh: as it always read

    swpc.up = False
    sim_clock.advance(600)  # 10 minutes after the read, 1 h 10 min after the start of its interval
    later = asyncio.run(api.get_space_weather_safe())
    assert later.solar_kp == 6.3 and later.stale is True
    assert later.fetched_age_s == 3600 + 600  # the age of the value, not of the read (600)

    sim_clock.now = 3 * 3600 - 3600  # the interval's last second
    assert asyncio.run(api.get_space_weather_safe()).fetched_age_s == 3 * 3600
    sim_clock.advance(1)  # a newer interval has started: the value is the one before, every value is unknown
    assert asyncio.run(api.get_space_weather_safe()) == SpaceWeatherStatus()


def test_a_kp_read_near_the_end_of_its_interval_is_not_served_stale_two_intervals_later(tmp_path: Path, sim_clock: SimClock) -> None:
    """The case of the review: the interval of 00:00 read at 02:55, SWPC down, three hours later: 5.92 h old, not 3 h."""
    interval = parse_iso_utc("2026-10-20T00:00:00")
    assert interval is not None
    sim_clock.EPOCH = interval + 2 * 3600 + 55 * 60
    swpc = Service(kp_answer("2026-10-20T00:00:00", kp=7.0))
    api = make_service(tmp_path / "swpc.db", swpc=NOAASWPCCollector(http_client=swpc.client()))
    assert asyncio.run(api.get_space_weather_safe()).solar_kp == 7.0

    swpc.up = False
    sim_clock.advance(3 * 3600)
    assert asyncio.run(api.get_space_weather_safe()) == SpaceWeatherStatus()


def test_a_kp_with_no_readable_time_keeps_the_age_of_its_read(tmp_path: Path, sim_clock: SimClock) -> None:
    """The header layout with no ``time_tag`` column, or a time in the future: the age is that of the read, as before."""
    swpc = Service([["Kp"], ["4.33"]])
    collector = NOAASWPCCollector(http_client=swpc.client())
    api = make_service(tmp_path / "swpc.db", swpc=collector)
    assert asyncio.run(api.get_space_weather_safe()).solar_kp == 4.3
    swpc.up = False
    sim_clock.advance(collector.ttl_seconds + 1)
    assert asyncio.run(api.get_space_weather_safe()).fetched_age_s == collector.ttl_seconds + 1


@pytest.mark.parametrize(
    ("payload", "measured"),
    [
        ([{"time_tag": "2026-10-20T03:00:00", "Kp": 6.33}], "2026-10-20T03:00:00"),
        ([["time_tag", "Kp", "a_running"], ["2026-10-20 03:00:00.000", "6.33", "80"]], "2026-10-20T03:00:00"),
        ([{"time_tag": "2026-10-20T03:00:00", "Kp": 6.33}, {"time_tag": "2026-10-20T06:00:00", "Kp": None}], "2026-10-20T03:00:00"),
        ([{"Kp": 6.33}], None),
    ],
)
def test_the_time_of_the_kp_is_that_of_the_row_it_was_read_from(payload: Any, measured: Any) -> None:
    status = NOAASWPCCollector.parse_kp_json(payload)
    assert status.solar_kp == 6.3
    assert status.measured_utc == (None if measured is None else parse_iso_utc(measured))
    assert "measured_utc" not in status.model_dump()  # not part of the answer: a fresh one reads as it always did
