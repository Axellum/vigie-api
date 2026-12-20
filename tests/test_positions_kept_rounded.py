"""What leaves the API or stays in it is kept to 0.01°, about 1 km (ADR 0102): the position Géorisques is given, the zones and the
watched points written down, the positions a connection of ``/v1/stream`` follows. Each route is sent a point finer than that, and
what goes out or is kept is read back. The answers are still worked out at the position asked."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from app.collectors.georisques import GeorisquesCollector
from app.kept_position import kept_degree
from app.services.place_risks import query_place_risks
from tests.conftest import World
from tests.helpers import Provider

FIXTURES = Path(__file__).parent / "fixtures" / "georisques"
# Public places, never a person's: the town hall of Nîmes and the summit of the Etna, given to the metre.
NIMES = (43.836712, 4.360148)
ETNA = (37.751005, 14.993989)


def _load(name: str) -> object:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def _georisques() -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        files = {
            "resultats_rapport_risque": "rapport_nimes.json",
            "rga": "rga_nimes.json",
            "radon": "radon_30189.json",
            "zonage_sismique": "zonage_sismique_30189.json",
            "installations_classees": "icpe_nimes_5km.json",
        }
        return httpx.Response(200, json=_load(files[name]))

    return Provider(answer=answer)


def _positions_sent(provider: Provider) -> set[str]:
    return {request.url.params["latlon"] for request in provider.requests if "latlon" in request.url.params}


def test_a_degree_is_kept_to_two_decimals_and_never_written_minus_zero() -> None:
    assert kept_degree(43.836712) == 43.84 and kept_degree(-1.444781) == -1.44
    assert repr(kept_degree(-0.004)) == "0.0"


@pytest.mark.asyncio
async def test_georisques_is_given_the_position_to_a_kilometre_by_default() -> None:
    provider = _georisques()
    answer = await query_place_risks(GeorisquesCollector(http_client=provider.client()), lat=NIMES[0], lon=NIMES[1])
    assert answer.status == "available" and answer.precision == "km"
    assert _positions_sent(provider) == {"4.3600,43.8400"}  # the report, the clays and the classified installations alike
    assert answer.report_url is not None and "lat=43.8400" in answer.report_url and "lon=4.3600" in answer.report_url
    assert (answer.lat, answer.lon) == NIMES  # the answer still names the position asked


@pytest.mark.asyncio
async def test_georisques_is_given_the_address_only_when_it_is_asked_for() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    answer = await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1], precision="address")
    assert answer.precision == "address" and _positions_sent(provider) == {"4.3601,43.8367"}


@pytest.mark.asyncio
async def test_two_places_of_the_same_kilometre_are_one_reading() -> None:
    provider = _georisques()
    collector = GeorisquesCollector(http_client=provider.client())
    await query_place_risks(collector, lat=NIMES[0], lon=NIMES[1])
    before = len(provider.requests)
    await query_place_risks(collector, lat=NIMES[0] + 0.003, lon=NIMES[1] - 0.003)
    assert len(provider.requests) == before


def test_the_route_says_which_precision_served_and_refuses_another(world: World) -> None:
    barcelona = world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404})  # outside: Géorisques is not asked
    assert barcelona.status_code == 200 and barcelona.json()["precision"] == "km"
    asked = world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404, "precision": "address"})
    assert asked.json()["precision"] == "address"
    assert world.client.get("/v1/risks/place", params={"lat": 41.385064, "lon": 2.173404, "precision": "street"}).status_code == 422


def test_a_zone_is_written_down_to_a_kilometre(world: World) -> None:
    zone = {"id": "z_kept", "name": "Nîmes", "lat": NIMES[0], "lon": NIMES[1], "utc_offset_s": 3600, "alert_radius_km": 50.0}
    created = world.client.post("/v1/zones", json=zone)
    assert created.status_code == 200 and (created.json()["lat"], created.json()["lon"]) == (43.84, 4.36)
    [kept] = [z for z in world.client.get("/v1/zones").json() if z["id"] == "z_kept"]
    assert (kept["lat"], kept["lon"]) == (43.84, 4.36)


def test_a_watched_point_is_written_down_to_a_kilometre(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_ENABLE_WATCHED_POINTS_WRITE", "1")
    body = {"id": "etna", "name": "Etna", "kind": "volcano", "lat": ETNA[0], "lon": ETNA[1], "radius_km": 30.0}
    created = world.client.post("/v1/watched-points", json=body)
    assert created.status_code == 200 and (created.json()["lat"], created.json()["lon"]) == (37.75, 14.99)
    [kept] = [p for p in world.client.get("/v1/watched-points").json() if p["id"] == "etna"]
    assert (kept["lat"], kept["lon"]) == (37.75, 14.99)


def test_a_connection_of_the_stream_keeps_a_followed_position_to_a_kilometre(world: World) -> None:
    from app.main import ws_hub

    with world.client.websocket_connect("/v1/stream") as socket:
        assert socket.receive_json()["event"] == "initial_snapshot"
        socket.send_json({"action": "follow", "lat": 0.123456, "lon": -150.123456})  # a point at sea: no source is asked
        message = socket.receive_json()
        assert message["event"] == "vigilance_state" and message["point"] == {"lat": 0.12, "lon": -150.12}
        assert ws_hub.followed_points() == {(0.12, -150.12)}
