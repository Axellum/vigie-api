"""Tests for the official Météo-France vigilance collector (``DPVigilance/v1``) and configurable Open-Meteo URLs."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import httpx
import pytest

from app.collectors.marine import DEFAULT_OPEN_METEO_MARINE_URL, OpenMeteoMarineCollector
from app.collectors.meteofrance import (
    COASTAL_DEPARTMENTS,
    DEPARTMENTS,
    MAP_URL,
    TEXTS_URL,
    MeteoFranceVigilanceCollector,
    meteofrance_key_from_env,
    parse_vigilance,
)
from app.collectors.surf import SurfForecastCollector
from app.collectors.weather import DEFAULT_OPEN_METEO_FORECAST_URL, OpenMeteoCollector
from app.models.schemas import SeverityLevel
from app.models.vigilance import VigilancePhenomenon
from app.services.geoindex import default_geometries
from app.services.vigilance import FollowedPoint
from tests import vigilance_samples as samples
from tests.helpers import SimClock
from tests.test_national_sources import VALENCE_RIVER, flow, river
from tests.vigilance_upstream import Upstream, make_service

SAMPLE_KEY = "mf_secret_token_1234567890abcdef=="


@pytest.fixture()
def upstream() -> Upstream:
    return Upstream()


def _sample_map_payload(*, drome_flood_color: int = 1) -> dict:
    return {
        "product": {
            "warning_type": "vigilance",
            "update_time": "2026-10-20T06:00:00Z",
            "domain_id": "FRA",
            "global_max_color_id": 3,
            "periods": [
                {
                    "echeance": "J",
                    "begin_validity_time": "2026-10-20T06:00:00Z",
                    "end_validity_time": "2026-10-21T00:00:00Z",
                    "timelaps": {
                        "domain_ids": [
                            {
                                "domain_id": "FRA",
                                "max_color_id": 3,
                                "phenomenon_items": [
                                    {"phenomenon_id": "9", "phenomenon_max_color_id": 3, "timelaps_items": []}
                                ],
                            },
                            {
                                "domain_id": "64",
                                "max_color_id": 2,
                                "phenomenon_items": [
                                    {
                                        "phenomenon_id": "1",
                                        "phenomenon_max_color_id": 2,
                                        "timelaps_items": [
                                            {
                                                "begin_time": "2026-10-20T06:00:00Z",
                                                "end_time": "2026-10-20T12:00:00Z",
                                                "color_id": 1,
                                            },
                                            {
                                                "begin_time": "2026-10-20T12:00:00Z",
                                                "end_time": "2026-10-20T21:00:00Z",
                                                "color_id": 2,
                                            },
                                        ],
                                    }
                                ],
                            },
                            {
                                "domain_id": "6410",
                                "max_color_id": 3,
                                "phenomenon_items": [
                                    {
                                        "phenomenon_id": "9",
                                        "phenomenon_max_color_id": 3,
                                        "timelaps_items": [
                                            {
                                                "begin_time": "2026-10-20T14:00:00Z",
                                                "end_time": "2026-10-20T22:00:00Z",
                                                "color_id": 3,
                                            }
                                        ],
                                    }
                                ],
                            },
                            {
                                "domain_id": "26",
                                "max_color_id": max(2, drome_flood_color),
                                "phenomenon_items": [
                                    {
                                        "phenomenon_id": "3",
                                        "phenomenon_max_color_id": 2,
                                        "timelaps_items": [
                                            {
                                                "begin_time": "2026-10-20T06:00:00Z",
                                                "end_time": "2026-10-20T20:00:00Z",
                                                "color_id": 2,
                                            }
                                        ],
                                    },
                                    {
                                        "phenomenon_id": "4",
                                        "phenomenon_max_color_id": drome_flood_color,
                                        "timelaps_items": [],
                                    },
                                ],
                            },
                        ]
                    },
                }
            ],
        }
    }


def whole_map(payload: dict) -> dict:
    """``payload`` with every department and coast it leaves out, in green: the real map always tells them all."""
    for period in payload["product"]["periods"]:
        domains = period["timelaps"]["domain_ids"]
        told = {domain["domain_id"] for domain in domains}
        for domain in (*DEPARTMENTS, *(f"{department}10" for department in COASTAL_DEPARTMENTS)):
            if domain not in told:
                green = {"phenomenon_id": "1", "phenomenon_max_color_id": 1, "timelaps_items": []}
                domains.append({"domain_id": domain, "max_color_id": 1, "phenomenon_items": [green]})
    return payload


def _sample_texts_payload() -> dict:
    return {
        "product": {
            "update_time": "2026-10-20T06:00:00Z",
            "text_bloc_items": [
                {
                    "domain_id": "64",
                    "domain_name": "Pyrénées-Atlantiques",
                    "bloc_title": "Bulletin de suivi départemental : Pyrénées-Atlantiques (64)",
                    "bloc_items": [
                        {
                            "id": "DEP_SITUATION",
                            "text_items": [
                                {
                                    "term_items": [
                                        {
                                            "subdivision_text": [
                                                {
                                                    "underline_text": "",
                                                    "bold_text": "Qualification :",
                                                    "text": ["Forte houle d'ouest-nord-ouest sur la côte basque."],
                                                }
                                            ]
                                        }
                                    ]
                                }
                            ],
                        }
                    ],
                }
            ],
        }
    }


def test_open_meteo_urls_default_and_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VIGIE_OPEN_METEO_FORECAST_URL", raising=False)
    monkeypatch.delenv("VIGIE_OPEN_METEO_MARINE_URL", raising=False)
    assert OpenMeteoCollector().BASE_URL == DEFAULT_OPEN_METEO_FORECAST_URL
    assert OpenMeteoMarineCollector().BASE_URL == DEFAULT_OPEN_METEO_MARINE_URL
    surf = SurfForecastCollector()
    assert surf.FORECAST_URL == DEFAULT_OPEN_METEO_FORECAST_URL
    assert surf.MARINE_URL == DEFAULT_OPEN_METEO_MARINE_URL

    monkeypatch.setenv("VIGIE_OPEN_METEO_FORECAST_URL", "https://meteo.example.org/v1/meteofrance")
    monkeypatch.setenv("VIGIE_OPEN_METEO_MARINE_URL", "https://meteo.example.org/v1/marine")
    assert OpenMeteoCollector().BASE_URL == "https://meteo.example.org/v1/meteofrance"
    assert OpenMeteoMarineCollector().BASE_URL == "https://meteo.example.org/v1/marine"
    surf_custom = SurfForecastCollector()
    assert surf_custom.FORECAST_URL == "https://meteo.example.org/v1/meteofrance"
    assert surf_custom.MARINE_URL == "https://meteo.example.org/v1/marine"


def test_every_french_department_maps_to_a_bundled_nuts3_shape() -> None:
    geometries = default_geometries()
    assert len(DEPARTMENTS) == 96
    for dep_code, (nuts3, name) in DEPARTMENTS.items():
        assert geometries.has("NUTS3", nuts3), f"Missing NUTS3 shape for {dep_code} ({name}): {nuts3}"


def test_meteofrance_key_validation_and_redaction() -> None:
    assert meteofrance_key_from_env({}) == (None, None)
    assert meteofrance_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})[0] is None
    assert "short" not in (meteofrance_key_from_env({"VIGIE_METEOFRANCE_API_KEY": "short"})[1] or "")
    key, problem = meteofrance_key_from_env({"VIGIE_METEOFRANCE_API_KEY": SAMPLE_KEY})
    assert key == SAMPLE_KEY and problem is None
    collector = MeteoFranceVigilanceCollector(SAMPLE_KEY)
    assert SAMPLE_KEY not in collector.redact(f"401 for {SAMPLE_KEY}")


def test_parse_vigilance_maps_coastal_and_departmental_domains() -> None:
    status = parse_vigilance(_sample_map_payload(), _sample_texts_payload())
    assert status.updated_utc == 1_792_476_000
    assert len(status.vigilances) == 3
    coastal = status.vigilances[0]
    assert coastal.source == "meteofrance"
    assert coastal.level == SeverityLevel.ORANGE
    assert coastal.phenomenon == VigilancePhenomenon.COASTAL
    assert coastal.phenomenon_original == "Vagues-submersion"
    assert coastal.area.description == "Pyrénées-Atlantiques"
    assert [(g.scheme, g.value) for g in coastal.area.geocodes] == [("NUTS3", "FR615"), ("INSEE_DEP", "64")]
    assert "Forte houle" in (coastal.texts[0].description or "")
    assert any(p.name == "timelaps" and "Orange" in p.value for p in coastal.texts[0].parameters)


def _recorded(name: str) -> dict:
    """A map Météo-France published (its archive on data.gouv.fr), cut to one department and its coast."""
    return json.loads((Path(__file__).parent / "fixtures" / "meteofrance_vigilance" / name).read_text(encoding="utf-8"))


def _utc(text: str) -> int:
    return int(datetime.fromisoformat(f"{text}+00:00").timestamp())


def _hours_of(name: str, phenomenon_id: str) -> list[tuple[str, int, int]]:
    status = parse_vigilance(whole_map(_recorded(name)))
    return [
        (v.level.value, v.onset_utc, v.expires_utc)
        for v in status.vigilances
        if {"phenomenon_id": phenomenon_id}.items() <= {p.name: p.value for p in v.texts[0].parameters}.items()
    ]


def test_an_orange_of_tomorrow_does_not_start_today() -> None:
    """Seine-Maritime, 2026-11-18: rain-flood yellow today, orange tomorrow from 9:00 UTC. Today stays yellow."""
    assert _hours_of("yellow-then-orange-tomorrow.json", "2") == [
        ("ORANGE", _utc("2026-11-19T09:00:00"), _utc("2026-11-19T23:00:00")),
        ("YELLOW", _utc("2026-11-18T15:00:00"), _utc("2026-11-19T09:00:00")),
    ]


def test_an_orange_ends_when_the_yellow_that_follows_begins() -> None:
    """Gard, 2026-11-14: yellow, orange over the evening and the night, yellow again. The yellow is told once, from its first hour to its
    last one: the stronger one is in force meanwhile."""
    assert _hours_of("yellow-orange-yellow.json", "2") == [
        ("ORANGE", _utc("2026-11-14T19:00:00"), _utc("2026-11-15T03:00:00")),
        ("YELLOW", _utc("2026-11-14T11:00:00"), _utc("2026-11-15T05:00:00")),
    ]


def test_a_green_night_between_two_yellow_days_is_not_yellow() -> None:
    """Bouches-du-Rhône, 2026-12-27: wind yellow until midnight, green, yellow again tomorrow from noon (Paris time)."""
    name = "yellow-green-yellow.json"
    assert _hours_of(name, "1") == [
        ("YELLOW", _utc("2026-12-27T15:00:00"), _utc("2026-12-27T23:00:00")),
        ("YELLOW", _utc("2026-12-28T11:00:00"), _utc("2026-12-28T23:00:00")),
    ]
    ids = [v.id for v in parse_vigilance(whole_map(_recorded(name))).vigilances]
    assert ids == ["meteofrance:13:1:2026-12-27T15:00:20Z", "meteofrance:13:1:2026-12-27T15:00:20Z:yellow-2"]


def test_the_colours_of_one_phenomenon_have_their_own_ids() -> None:
    status = parse_vigilance(whole_map(_recorded("yellow-then-orange-tomorrow.json")))
    rain = [v for v in status.vigilances if v.phenomenon_original == "Pluie-inondation"]
    assert [v.id for v in rain] == [
        "meteofrance:76:2:2026-11-18T15:00:12Z",
        "meteofrance:76:2:2026-11-18T15:00:12Z:yellow",
    ]
    assert len({v.identifier for v in rain}) == 2
    slots = [next(p.value for p in v.texts[0].parameters if p.name == "timelaps") for v in rain]
    # Both have every slot of the phenomenon: the sensors of the Home Assistant integration read the whole day in one warning.
    assert slots[0] == slots[1] and slots[0].count("Jaune") == 2 and slots[0].count("Orange") == 1


def test_a_colour_without_its_slots_holds_for_its_period() -> None:
    """A phenomenon coloured for the day whose slots are missing, or say less than its colour: the colour is told for the whole day."""
    payload = whole_map(_recorded("yellow-then-orange-tomorrow.json"))
    tomorrow = payload["product"]["periods"][1]["timelaps"]["domain_ids"]
    item = next(i for d in tomorrow if d["domain_id"] == "76" for i in d["phenomenon_items"] if i["phenomenon_id"] == "2")
    for slots in ([], [slot for slot in item["timelaps_items"] if slot["color_id"] == 2]):
        item["timelaps_items"] = slots
        orange = next(v for v in parse_vigilance(payload).vigilances if v.level == SeverityLevel.ORANGE)
        assert (orange.onset_utc, orange.expires_utc) == (_utc("2026-11-18T23:00:00"), _utc("2026-11-19T23:00:00"))


@pytest.mark.asyncio
async def test_an_orange_of_tomorrow_is_pushed_once_and_at_once(upstream: Upstream, sim_clock: SimClock) -> None:
    """Rouen: yellow, then the map adds tomorrow's orange: one push, now. Nothing more when the orange begins, nor when it is told again."""
    sim_clock.advance(_utc("2026-11-18T15:01:00") - SimClock.EPOCH)
    recorded = whole_map(_recorded("yellow-then-orange-tomorrow.json"))
    yellow = json.loads(json.dumps(recorded))
    for domain in yellow["product"]["periods"][1]["timelaps"]["domain_ids"]:
        for item in domain["phenomenon_items"]:
            item["phenomenon_max_color_id"] = min(2, item["phenomenon_max_color_id"])
            for slot in item["timelaps_items"]:
                slot["color_id"] = min(2, slot["color_id"])
    maps = [yellow]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=maps[-1]) if str(request.url) == MAP_URL else httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        service = make_service(upstream, national=True)
        service.meteofrance = MeteoFranceVigilanceCollector(SAMPLE_KEY, http_client=client)
        rouen = FollowedPoint(key="rouen", lat=49.4431, lon=1.0993, label={}, audience="followers")
        assert await service.poll_changes([rouen]) == []
        maps.append(recorded)
        sim_clock.advance(181)
        [(_, change)] = await service.poll_changes([rouen])
        assert (change.change, change.previous_level, change.vigilance.level) == ("upgraded", SeverityLevel.YELLOW, SeverityLevel.ORANGE)
        assert change.vigilance.onset_utc == _utc("2026-11-19T09:00:00")
        sim_clock.advance(18 * 3600 + 60)  # 9:04 the next day: the yellow is over, the orange has begun
        served = (await service.for_point(rouen.lat, rouen.lon)).vigilances
        assert [v.level for v in served if v.phenomenon == VigilancePhenomenon.RAIN] == [SeverityLevel.ORANGE]
        assert await service.poll_changes([rouen]) == []


@pytest.mark.asyncio
async def test_vigilance_service_uses_meteofrance_for_france_and_deduplicates_crues(
    upstream: Upstream, sim_clock: SimClock
) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    upstream.vigicrues = flow(river("FR_VAL", "Rhône à Valence", 3, *VALENCE_RIVER))

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("apikey") == SAMPLE_KEY
        if str(request.url) == MAP_URL:
            return httpx.Response(200, json=whole_map(_sample_map_payload(drome_flood_color=2)))
        if str(request.url) == TEXTS_URL:
            return httpx.Response(200, json=_sample_texts_payload())
        return httpx.Response(404)

    mf_client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    mf_collector = MeteoFranceVigilanceCollector(SAMPLE_KEY, http_client=mf_client)
    service = make_service(upstream, national=True)
    service.meteofrance = mf_collector

    assert service._plan("FR") == ["meteofrance", "vigicrues"]

    # Biarritz (Pyrénées-Atlantiques, 64) matches both the coastal Vagues-submersion (6410) and the wind (64) warning.
    biarritz = await service.for_point(43.4832, -1.5586)
    assert [(v.source, v.level, v.phenomenon) for v in biarritz.vigilances] == [
        ("meteofrance", SeverityLevel.ORANGE, VigilancePhenomenon.COASTAL),
        ("meteofrance", SeverityLevel.YELLOW, VigilancePhenomenon.WIND),
    ]
    assert upstream.feed_requests == []  # MeteoAlarm was not asked for France

    # Valence (Drôme, 26): the yellow Crues warning is deduplicated because the Vigicrues section is ORANGE;
    # the yellow Orages warning stays.
    valence = await service.for_point(*samples.VALENCE)
    assert [(v.source, v.level, v.phenomenon) for v in valence.vigilances] == [
        ("vigicrues", SeverityLevel.ORANGE, VigilancePhenomenon.FLOOD),
        ("meteofrance", SeverityLevel.YELLOW, VigilancePhenomenon.THUNDERSTORM),
    ]
    await mf_client.aclose()


@pytest.mark.asyncio
async def test_when_meteofrance_is_unavailable_meteoalarm_stands_in(
    upstream: Upstream, sim_clock: SimClock
) -> None:
    sim_clock.advance(samples.NATIONAL_RECORDED_AT - SimClock.EPOCH)
    mf_client = httpx.AsyncClient(transport=httpx.MockTransport(lambda req: httpx.Response(503)))
    mf_collector = MeteoFranceVigilanceCollector(SAMPLE_KEY, http_client=mf_client)
    service = make_service(upstream, national=True)
    service.meteofrance = mf_collector

    response = await service.for_point(*samples.VALENCE)
    assert [(c.source, c.status) for c in response.coverage] == [
        ("meteofrance", "unavailable"),
        ("meteoalarm", "ok"),
        ("vigicrues", "ok"),
    ]
    assert any(v.source == "meteoalarm" for v in response.vigilances)
    assert upstream.feed_requests == ["france"]
    await mf_client.aclose()
