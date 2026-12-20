"""Every route that serves the hazards or the Kp says when they are stale, and the history does not see a stale hazard again.

#365 marked a hazard source or the Kp served stale in ``GET /v1/point`` and ``GET /v1/snapshot``. The other routes that serve them
said nothing: ``GET /v1/geojson/hazards`` (the map of the site and of the HA card), ``GET /v1/cap/alerts`` (each message sent "now",
``Actual``), ``GET /v1/events`` and the frame of the displays (``GET /v1/embedded/frame``: the Kp in ``HEAD``, the ``HAZ`` lines). And
the history wrote a stale hazard as seen again every minute (``hazards_history.updated_utc``). Each route now says so by a field
that is there only then:

- GeoJSON: ``stale`` and ``fetched_age_s`` in the properties of such a hazard, ``hazard_sources_stale`` in the metadata;
- CAP 1.2: ``status`` stays ``Actual`` (the standard has no status for old information), ``sent`` is the time of the answer the message
  repeats (the origination of the message), ``note`` says it is repeated, the ``stale`` and ``fetched_age_s`` parameters give its age;
- events: ``hazard_sources_stale``, as in ``global_status``;
- frame: a ``STALE|provider|fetched_age_s`` line per such source (a tag the decoders skip when they do not know it).

While every source answers, none of these is there: the tests below pin the keys and lines of a fresh answer.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from app import clock
from app.main import aggregator
from app.models.events import EventsResponse
from app.models.schemas import CircuitState, HazardAlert, HazardCategory, SeverityLevel
from app.services.embedded_frame import verify_embedded_frame_crc
from tests.conftest import World
from tests.helpers import SimClock, make_service
from tests.test_stale_hazards_and_kp_answers import failed_after_a_good_read, volcano_alert

VOLCANO_AGE_S = 7200
KP_AGE_S = 1800
STALE_VOLCANO = {"provider": "usgs_volcano_gvp", "fetched_age_s": VOLCANO_AGE_S}


async def _answer(value: Any) -> Any:
    return value


def volcano_stale_and_kp_stale(monkeypatch: pytest.MonkeyPatch) -> None:
    """The USGS volcanoes failed two hours after their last good read, SWPC half an hour after its own."""
    monkeypatch.setattr(aggregator.volcano, "fetch", lambda: _answer([volcano_alert()]))
    failed_after_a_good_read(aggregator.volcano, VOLCANO_AGE_S, monkeypatch)
    failed_after_a_good_read(aggregator.swpc, KP_AGE_S, monkeypatch)


def volcano_fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aggregator.volcano, "fetch", lambda: _answer([volcano_alert()]))


# ---------------------------------------------------------------------------------------------------------------- GeoJSON


def test_the_geojson_says_which_hazard_is_stale_and_which_source(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_stale_and_kp_stale(monkeypatch)
    body = world.client.get("/v1/geojson/hazards").json()
    (feature,) = [f for f in body["features"] if f["id"] == "usgs_volcano_311120"]
    assert feature["properties"]["stale"] is True and feature["properties"]["fetched_age_s"] == VOLCANO_AGE_S
    assert body["metadata"]["hazard_sources_stale"] == [STALE_VOLCANO]


GEOJSON_PROPERTIES = [
    "category", "severity", "title", "source", "sources", "timestamp_utc", "value_primary", "value_unit", "depth_km", "tsunami_warning",
    "tsunami_eta_minutes", "nearest_zone_id", "nearest_zone_name", "distance_to_zone_km", "bearing_deg", "bearing_cardinal",
    "has_forecast", "near_places", "derived", "attribution",
]  # fmt: skip


def test_a_fresh_geojson_reads_as_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_fresh(monkeypatch)
    body = world.client.get("/v1/geojson/hazards").json()
    assert list(body["metadata"]) == ["standard", "generated_utc", "count", "simulation_active", "attribution", "disclaimer"]
    assert [list(f["properties"]) for f in body["features"]] == [GEOJSON_PROPERTIES]


# ---------------------------------------------------------------------------------------------------------------- CAP 1.2


def test_a_cap_message_of_a_stale_source_is_sent_at_its_answer_and_says_it_repeats_it(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_stale_and_kp_stale(monkeypatch)
    body = world.client.get("/v1/cap/alerts").json()
    now = clock.wall()
    (alert,) = [a for a in body["alerts"] if a["identifier"] == "usgs_volcano_311120"]
    assert alert["status"] == "Actual" and alert["msgType"] == "Alert"  # a real event: CAP 1.2 has no status for old information
    sent = datetime.fromisoformat(alert["sent"]).timestamp()
    assert abs(sent - (now - VOLCANO_AGE_S)) <= 2  # the time of the answer the message repeats, not "now"
    assert alert["sent"] != body["generated_at"]
    assert "usgs_volcano_gvp" in alert["note"] and alert["sent"] in alert["note"]
    parameters = alert["info"][0]["parameters"]
    assert parameters["stale"] is True and parameters["fetched_age_s"] == VOLCANO_AGE_S


def test_a_fresh_cap_message_reads_as_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_fresh(monkeypatch)
    body = world.client.get("/v1/cap/alerts").json()
    (alert,) = body["alerts"]
    assert list(alert) == ["xmlns", "identifier", "sender", "sent", "status", "msgType", "scope", "info"]
    assert alert["sent"] == body["generated_at"].replace("+00:00", "-00:00")  # the same instant; CAP writes UTC as -00:00
    assert list(alert["info"][0]["parameters"]) == [
        "value_primary", "value_unit", "tsunami_warning", "tsunami_eta_minutes", "sources", "bearing_deg", "bearing_cardinal", "attribution",
    ]  # fmt: skip


# ---------------------------------------------------------------------------------------------------------------- events


def test_the_events_list_the_stale_hazard_sources(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_stale_and_kp_stale(monkeypatch)
    body = world.client.get("/v1/events").json()
    assert (body["hazard_sources_answered"], body["hazard_sources_total"]) == (8, 9)
    assert body["hazard_sources_stale"] == [STALE_VOLCANO]


def test_fresh_events_read_as_before(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_fresh(monkeypatch)
    body = world.client.get("/v1/events").json()
    assert list(body) == [name for name in EventsResponse.model_fields if name != "hazard_sources_stale"]


# ---------------------------------------------------------------------------------------------------------------- the frame


def test_the_frame_has_a_stale_line_for_the_kp_and_for_each_stale_hazard_source(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_stale_and_kp_stale(monkeypatch)
    frame = world.client.get("/v1/embedded/frame?device_type=waveshare-7b").text
    assert verify_embedded_frame_crc(frame)
    lines = frame.split("\n")
    assert [line for line in lines if line.startswith("STALE|")] == [f"STALE|noaa_swpc|{KP_AGE_S}", f"STALE|usgs_volcano_gvp|{VOLCANO_AGE_S}"]
    head = lines[0].split("|")
    assert len(head) == 13 and head[2] == "2.3"  # HEAD as the contract says: the Kp is still given, the STALE line says it is old
    tags = [line.split("|")[0] for line in lines if line]
    assert tags.index("STALE") > max(i for i, tag in enumerate(tags) if tag == "HAZ") and tags[-1] == "END"


def test_a_fresh_frame_has_no_stale_line(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    volcano_fresh(monkeypatch)
    frame = world.client.get("/v1/embedded/frame?device_type=waveshare-7b").text
    assert "STALE|" not in frame and any(line.startswith("HAZ|usgs_volcano_311120|") for line in frame.split("\n"))


# ---------------------------------------------------------------------------------------------------------------- the history


class Source:
    """A hazard source that answers the same list every time (fresh), or whose last answer is served stale (``age_s``)."""

    def __init__(self, provider_id: str, hazards: list[HazardAlert], age_s: Any = None) -> None:
        self.provider_id = provider_id
        self.hazards = hazards
        self.age_s = age_s
        self.consecutive_failures = 0 if age_s is None else 3
        self.circuit_state = CircuitState.CLOSED if age_s is None else CircuitState.OPEN

    async def fetch(self) -> list[HazardAlert]:
        return self.hazards

    def cached_age_s(self, cache_key: str = "global") -> Any:
        return self.age_s


def quake() -> HazardAlert:
    return HazardAlert(
        id="usgs_us7000test",
        category=HazardCategory.EARTHQUAKE,
        severity=SeverityLevel.ORANGE,
        title="M 6.5 - Crete, Greece",
        source="USGS",
        sources=["USGS"],
        timestamp_utc=1792334500,
        lat=35.15,
        lon=25.2,
        value_primary=6.5,
        value_unit="Mw",
    )


def test_a_stale_hazard_is_not_written_to_the_history_as_seen_again(tmp_path: Path, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    api = make_service(tmp_path / "history.db")
    sources = [Source("usgs_eq", [quake()]), Source("usgs_volcano_gvp", [volcano_alert()], age_s=VOLCANO_AGE_S)]
    monkeypatch.setattr(api, "hazard_collectors", lambda: sources)
    written: list[list[str]] = []
    monkeypatch.setattr(api.storage, "record_hazards", lambda hazards: written.append([h.id for h in hazards]) or 0)

    first = asyncio.run(api.collect_hazards_reading())
    assert sorted(h.id for h in first.hazards) == ["usgs_us7000test", "usgs_volcano_311120"]  # both listed
    assert dict(first.stale_hazards) == {"usgs_volcano_311120": first.stale[0]}
    sim_clock.advance(61)  # past HAZARD_RECORD_REFRESH_S: the same hazards are written again as seen now
    asyncio.run(api.collect_hazards_reading())
    assert written == [["usgs_us7000test"], ["usgs_us7000test"]]  # the stale volcano keeps the time of the last answer that listed it


def test_a_hazard_that_a_source_that_answered_also_lists_is_not_stale(tmp_path: Path, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    """The world feed of the EMSC answers and its regional feed is stale: an earthquake both list (the same id) is seen now."""
    api = make_service(tmp_path / "both.db")
    sources = [Source("emsc", [quake()]), Source("emsc_regional", [quake()], age_s=600)]
    monkeypatch.setattr(api, "hazard_collectors", lambda: sources)
    reading = asyncio.run(api.collect_hazards_reading())
    assert [s.provider for s in reading.stale] == ["emsc_regional"] and dict(reading.stale_hazards) == {}
