"""The images the gateway computes between two measured radar images (ADR 0111): announced apart, relayed, never listed as measures."""

from __future__ import annotations

from typing import Any, Optional

import httpx
import pytest

from app.collectors.budget import QUOTAS, RADAR_COMPUTED_QUOTA
from app.collectors.meteofrance_radar import PNG_SIGNATURE, TRANSPARENT_PNG, MeteoFranceRadarCollector, parse_frames
from tests.conftest import World
from tests.helpers import Provider, SimClock
from tests.test_meteofrance_radar import FIRST, LAST, frames_payload

PNG = PNG_SIGNATURE + b"computed"
COMPUTED = {"step_seconds": 60, "max_gap_seconds": 900, "tile_path": "/v1/radar/france/computed/{start}/{end}/{epoch}/{z}/{x}/{y}.png"}
MIDDLE = FIRST + 120


def payload(computed: Any = COMPUTED, epochs: tuple[int, ...] = (FIRST, LAST), incomplete: tuple[int, ...] = ()) -> dict[str, Any]:
    return {**frames_payload(), "frames": [{"epoch": e, "complete": e not in incomplete} for e in epochs], "computed": computed}


def collector(answer: Optional[dict[str, Any]] = None, tile_status: int = 200) -> tuple[Provider, MeteoFranceRadarCollector]:
    def reply(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/frames"):
            return httpx.Response(200, json=answer or payload())
        return httpx.Response(tile_status, content=PNG, headers={"content-type": "image/png"})

    provider = Provider(answer=reply)
    return provider, MeteoFranceRadarCollector("http://gateway.test", http_client=provider.client())


@pytest.mark.parametrize(
    "raw",
    [None, "x", {}, {"step_seconds": 0, "max_gap_seconds": 900}, {"step_seconds": True, "max_gap_seconds": 900}, {"step_seconds": 900, "max_gap_seconds": 60}],
)
def test_a_gateway_that_computes_nothing_usable_still_gives_its_measures(raw: Any) -> None:
    frames = parse_frames(payload(raw))
    assert frames.epochs == (FIRST, LAST) and frames.computed is None and not frames.has_computed(FIRST, LAST, MIDDLE)


def test_only_between_two_complete_images_that_follow_each_other() -> None:
    frames = parse_frames(payload())
    assert frames.has_computed(FIRST, LAST, MIDDLE)
    for wrong in ((FIRST, LAST, FIRST), (FIRST, LAST, LAST), (FIRST, LAST, FIRST + 90), (LAST, FIRST, MIDDLE), (FIRST - 300, LAST, MIDDLE)):
        assert not frames.has_computed(*wrong)
    third = LAST + 300
    assert not parse_frames(payload(epochs=(FIRST, LAST, third))).has_computed(FIRST, third, MIDDLE)
    waiting = parse_frames(payload(epochs=(FIRST, LAST, third), incomplete=(LAST,)))  # the middle image is provisional: skipped
    assert waiting.has_computed(FIRST, third, MIDDLE) and not waiting.has_computed(FIRST, LAST, MIDDLE)
    far = FIRST + 1200
    assert not parse_frames(payload(epochs=(FIRST, far))).has_computed(FIRST, far, MIDDLE)


def test_the_list_says_how_to_ask_and_lists_measures_only(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(world.aggregator, "meteofrance_radar", collector()[1])
    body = world.client.get("/v1/radar/france").json()
    assert [f["epoch"] for f in body["frames"]] == [FIRST, LAST]
    said = body["computed"]
    assert (said["step_seconds"], said["max_gap_seconds"]) == (60, 900) and said["note"].startswith("Computed, not measured")
    assert said["tile_url_template"] == "/v1/radar/france/computed/{start}/{end}/{epoch}/{z}/{x}/{y}.png"
    monkeypatch.setattr(world.aggregator, "meteofrance_radar", collector(payload(None))[1])
    assert world.client.get("/v1/radar/france").json()["computed"] is None


def test_the_tiles_are_relayed_and_marked(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    provider, radar = collector()
    monkeypatch.setattr(world.aggregator, "meteofrance_radar", radar)
    base = f"/v1/radar/france/computed/{FIRST}/{LAST}"
    r = world.client.get(f"{base}/{MIDDLE}/8/129/88.png")
    assert r.status_code == 200 and r.content == PNG and r.headers["X-Radar-Computed"] == "1" and "immutable" in r.headers["Cache-Control"]
    asked = provider.requests[-1].url
    assert asked.path == f"{base}/{MIDDLE}/8/129/88.png" and asked.params["style"] == "smooth"
    assert len(radar._tiles) == 0  # they do not push the measured tiles out of the memory
    before = provider.count
    assert world.client.get(f"{base}/{MIDDLE}/8/0/0.png").content == TRANSPARENT_PNG
    for wrong in (f"{base}/{FIRST + 90}/8/129/88.png", f"{base}/{MIDDLE}/11/1/1.png", f"{base}/{MIDDLE}/3/8/1.png"):
        assert world.client.get(wrong).status_code == 404
    assert provider.count == before


def test_the_computed_tiles_never_use_up_the_budget_of_the_measured_ones(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    provider, radar = collector()
    monkeypatch.setattr(world.aggregator, "meteofrance_radar", radar)
    get = world.client.get
    url = f"/v1/radar/france/computed/{FIRST}/{LAST}/{MIDDLE}/8/129/88.png"
    asked = 0
    while get(url).status_code == 200:
        asked += 1
        assert asked < 5000, "the computed tiles have no ceiling"
    limit = RADAR_COMPUTED_QUOTA.limits[0].calls
    assert asked == limit * 0.9 and limit < QUOTAS["meteofrance_radar"].limits[0].calls
    assert get(url).status_code == 503 and provider.count == asked + 1  # refused here, not sent; the one more is the list of the images
    assert get(f"/v1/radar/france/tiles/{LAST}/8/129/88.png").status_code == 200
    sim_clock.advance(46)  # the list has expired: it is asked again, and the rain of a point reads it
    assert get("/v1/radar/france").json()["status"] == "ok"
    assert get(url).status_code == 503
    sim_clock.advance(15)
    assert get(url).status_code == 200


def test_a_missing_image_is_a_404_and_a_failing_gateway_a_503(world: World, sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"/v1/radar/france/computed/{FIRST}/{LAST}/{MIDDLE}/8/129/88.png"
    for status, expected in ((404, 404), (500, 503)):
        monkeypatch.setattr(world.aggregator, "meteofrance_radar", collector(tile_status=status)[1])
        assert world.client.get(url).status_code == expected
    monkeypatch.setattr(world.aggregator, "meteofrance_radar", None)
    assert world.client.get(url).status_code == 404
