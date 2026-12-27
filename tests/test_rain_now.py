"""Whether it rains now, read on the latest radar image (ADR 0082), replayed on the shower of 2026-12-13 in the south-west of France.

That afternoon a shower crossed the south-west of France between 14:00 and 14:40 UTC. Météo-France's PIAF, published 15 to 19 minutes
after its time, gave the places under it a dry step of "now": `/v1/point` answered 14:17 UTC with twelve rates of 0 or nearly
(``PIAF_AT_1415``) and the weather code of the model, 3 (overcast), while the radar measured 0.5 to 8 mm/h.

``tests/fixtures/radar_rain_now`` holds what the gateway gave that day: its list of images up to 14:15 UTC (the latest one at
14:17) and four tiles (zoom 9, x 254, y 186) of the images ending at 14:00, 14:05, 14:10 and 14:15 UTC, read through
`GET /v1/radar/france/tiles/...` of the public instance. ``PLACE`` is a point of that tile under the shower; the rates of PIAF are
those `/v1/point` gave under the shower at 14:17 UTC. No test touches the network.

The brief showers of 2026-12-20 (ADR 0100) are replayed with what was kept of them, the classes the radar measured and whether the
forecast's step of now was wet, and with tiles drawn here (``drawn_tile``), never with tiles of the place where they fell.
"""

from __future__ import annotations

import asyncio
import json
import math
import struct
import zlib
from pathlib import Path
from typing import Any

import httpx
import pytest

from app.attribution import credit_text
from app.collectors.meteo_gateway import MeteoGatewayRainCollector
from app.collectors.meteofrance_radar import LegendClass, MeteoFranceRadarCollector, parse_frames
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import CurrentWeather
from app.services import rain_now as rain_now_module
from app.services.aggregator import _with_measured_rain, rain_nowcast_of
from app.services.rain_now import (
    AT_POINT_MM_H,
    FAR_MM_H,
    FAR_RADIUS_M,
    FORECAST_NOW_MM_H,
    MAX_AGE_S,
    NEAR_MM_H,
    RainNow,
    _pixel,
    forecast_step_now,
    measured_area_of,
    measured_rain_now,
    tile_rates,
    weather_code_now,
)
from app.services.rain_soon import build_rain_soon, read_steps
from tests.conftest import World
from tests.helpers import Provider, SimClock, forecast_provider, make_service
from tests.test_meteo_gateway import gateway_answer as piaf_answer

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "radar_rain_now"
FRAMES = json.loads((FIXTURES / "frames-2026-12-13T1415Z.json").read_text(encoding="utf-8"))
IMAGES = {1797170400: "14:00", 1797170700: "14:05", 1797171000: "14:10", 1797171300: "14:15"}
READ_AT = 1797171422  # 14:17:02 UTC, when `/v1/point` answered
PLACE = (43.70, -1.15)  # under the shower, in the south-west of France
PIAF_AT_1415 = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.24, 0.0, 0.0, 0.0, 0.0, 0.0]  # from 14:15 UTC, as `/v1/point` gave them
LEGEND = parse_frames(FRAMES).legend


def tile_bytes(epoch: int) -> bytes:
    return (FIXTURES / f"{epoch}-9-254-186.png").read_bytes()


def gateway(until: int = READ_AT, tile_status: int = 200) -> Provider:
    """The gateway of that day as it answered at ``until``: the images ended by then, the recorded tiles, nothing else."""

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/v1/radar/frames":
            frames = [f for f in FRAMES["frames"] if f["epoch"] <= until]
            return httpx.Response(200, json={**FRAMES, "frames": frames})
        for epoch in IMAGES:
            if path == f"/v1/radar/tiles/{epoch}/9/254/186.png" and tile_status == 200:
                return httpx.Response(200, content=tile_bytes(epoch), headers={"content-type": "image/png"})
        return httpx.Response(404, json={"detail": "Not Found"})

    return Provider(answer=answer)


def radar(provider: Provider) -> MeteoFranceRadarCollector:
    return MeteoFranceRadarCollector("http://gateway.test", http_client=provider.client())


def at(sim_clock: SimClock, epoch: float) -> float:
    sim_clock.now = epoch - SimClock.EPOCH
    return epoch


# ------------------------------------------------------------------------------------------------ the tiles


def test_a_recorded_tile_is_read_as_the_classes_of_the_legend() -> None:
    width, rows, rates = tile_rates(tile_bytes(1797171300), LEGEND)
    assert width == 256 and len(rows) == 256
    assert rates == [0.0, 0.1, 0.5, 1.0, 2.0, 4.0, 8.0, 16.0, 32.0, 64.0]  # the transparent index, then the nine classes
    assert max(max(row) for row in rows) >= 3  # the shower is in it


def _png_with_filter(png: bytes, kind: int) -> bytes:
    """The same image written again with every row filtered by ``kind`` (PNG specification, section 9)."""
    width, rows, _ = tile_rates(png, LEGEND)
    out = bytearray()
    previous = bytes(width)
    for row in rows:
        line = bytearray()
        for i, value in enumerate(row):
            a = row[i - 1] if i else 0
            b = previous[i]
            c = previous[i - 1] if i else 0
            if kind == 1:
                predicted = a
            elif kind == 2:
                predicted = b
            elif kind == 3:
                predicted = (a + b) // 2
            else:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                predicted = a if pa <= pb and pa <= pc else b if pb <= pc else c
            line.append((value - predicted) & 0xFF)
        out += bytes([kind]) + line
        previous = row

    chunks, pos = [], 8
    while pos < len(png):
        (length,) = struct.unpack(">I", png[pos : pos + 4])
        name = png[pos + 4 : pos + 8]
        if name == b"IDAT":
            body = zlib.compress(bytes(out))
            chunk = struct.pack(">I", len(body)) + b"IDAT" + body + struct.pack(">I", zlib.crc32(b"IDAT" + body) & 0xFFFFFFFF)
            if not any(c[4:8] == b"IDAT" for c in chunks):
                chunks.append(chunk)
        else:
            chunks.append(png[pos : pos + 12 + length])
        pos += 12 + length
    return png[:8] + b"".join(chunks)


@pytest.mark.parametrize("kind", [1, 2, 3, 4])
def test_each_filter_of_png_gives_the_same_classes(kind: int) -> None:
    png = tile_bytes(1797171300)
    assert tile_rates(_png_with_filter(png, kind), LEGEND)[1] == tile_rates(png, LEGEND)[1]


def test_a_tile_that_is_not_the_gateways_drawing_is_refused() -> None:
    with pytest.raises(ValueError):
        tile_rates(b"not a png", LEGEND)
    other_colours = [LegendClass(c.min_mm_h, "#000001", c.alpha) for c in LEGEND]
    with pytest.raises(ValueError):
        tile_rates(tile_bytes(1797171300), other_colours)


# ------------------------------------------------------------------------------------------------ the radar at a place


@pytest.mark.parametrize(
    ("image", "at_mm_h", "near_mm_h", "far_mm_h", "wet"),
    [
        (1797170400, 0.0, 0.0, 0.5, False),  # 14:00: nothing within 1 km, the edge of the shower within 5 km
        (1797170700, 0.0, 0.1, 2.0, False),  # 14:05: the lightest class within 1 km, not rain here yet; 2 mm/h within 5 km
        (1797171000, 0.0, 0.1, 4.0, False),  # 14:10: the same, 4 mm/h within 5 km
        (1797171300, 0.5, 1.0, 4.0, True),  # 14:15: 0.5 mm/h on the place itself, 1 mm/h close by
    ],
)
async def test_the_shower_replayed_image_by_image(
    sim_clock: SimClock, image: int, at_mm_h: float, near_mm_h: float, far_mm_h: float, wet: bool
) -> None:
    now = at(sim_clock, image + 120)  # the image is published about two minutes after its end
    reading = await measured_rain_now(radar(gateway(until=image)), *PLACE, now)
    assert reading == RainNow(image_utc=image, at_mm_h=at_mm_h, near_mm_h=near_mm_h, far_mm_h=far_mm_h)
    assert reading.wet is wet
    # That day PIAF said dry at every step of now: the shower close by is not rain here before the radar measures it (ADR 0100).
    assert reading.wet_with(0.0) is wet


async def test_no_image_of_the_last_quarter_of_an_hour_is_unknown_never_dry(sim_clock: SimClock) -> None:
    now = at(sim_clock, 1797171300 + MAX_AGE_S + 1)
    assert await measured_rain_now(radar(gateway()), *PLACE, now) is None


async def test_a_latest_image_whose_tile_is_gone_gives_way_to_the_one_before(sim_clock: SimClock) -> None:
    provider = gateway()
    real = provider.answer
    assert real is not None

    def without_the_latest_tile(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/v1/radar/tiles/1797171300/"):
            return httpx.Response(404)
        return real(request)

    provider.answer = without_the_latest_tile
    reading = await measured_rain_now(radar(provider), *PLACE, at(sim_clock, READ_AT))
    assert reading == RainNow(image_utc=1797171000, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=4.0)


def test_rain_is_the_first_class_on_the_place_or_the_second_within_1_km() -> None:
    assert RainNow(0, at_mm_h=0.1, near_mm_h=0.1).wet  # the lightest class on the place
    assert RainNow(0, at_mm_h=0.0, near_mm_h=0.5).wet  # 0.5 mm/h within 1 km: the drops drift, the place is anywhere in its cell
    assert not RainNow(0, at_mm_h=0.0, near_mm_h=0.1).wet  # the edge of a shower close by
    assert RainNow(0, 0.0, 0.0).dry_around and not RainNow(0, 0.0, 0.1).dry_around


async def test_a_gateway_down_or_absent_is_unknown(sim_clock: SimClock) -> None:
    now = at(sim_clock, READ_AT)
    down = Provider(answer=lambda request: httpx.Response(503))
    assert await measured_rain_now(radar(down), *PLACE, now) is None
    assert await measured_rain_now(None, *PLACE, now) is None


def test_the_radar_is_read_only_where_the_rain_of_the_next_minutes_is_meteo_frances() -> None:
    assert measured_area_of(*PLACE) == "france"
    assert measured_area_of(14.6, -61.07) == "antilles"  # Martinique
    assert measured_area_of(-21.1, 55.5) is None  # La Réunion: a radar, but no rain of the next minutes read there
    assert measured_area_of(59.91, 10.75) is None  # Oslo


# ------------------------------------------------------------------------------------------------ the weather code of now


def test_the_weather_code_of_now_follows_the_radar() -> None:
    wet = RainNow(image_utc=0, at_mm_h=0.5, near_mm_h=1.0)
    heavy = RainNow(image_utc=0, at_mm_h=8.0, near_mm_h=16.0)
    dry = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0)
    edge = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.1)  # the lightest class within 1 km: neither rain here nor dry
    assert weather_code_now(3, wet, 13.6) == 61  # the shower of 14:15: overcast becomes slight rain
    assert weather_code_now(2, heavy, 13.6) == 65
    assert weather_code_now(3, RainNow(0, 4.0, 4.0), 13.6) == 63
    assert weather_code_now(3, wet, 0.0) == 71  # snow under 0.5 deg C
    assert [weather_code_now(3, wet, temp) for temp in (0.4, 0.5, None)] == [71, 61, 61]  # rain from 0.5, or with no temperature
    assert weather_code_now(95, wet, 13.6) == 95  # the model's thunderstorm is kept
    assert weather_code_now(53, wet, 13.6) == 53  # and its drizzle
    assert weather_code_now(61, dry, 13.6) == 3  # rain of the model with nothing measured around: overcast
    assert weather_code_now(81, dry, 13.6) == 3
    assert weather_code_now(61, edge, 13.6) == 61  # something measured close by: the model's rain is left
    assert weather_code_now(53, dry, 13.6) == 53  # drizzle is too fine for the radar: left
    assert weather_code_now(71, dry, -2.0) == 71  # snow is left
    assert weather_code_now(None, wet, 13.6) is None  # an unknown code stays unknown
    assert weather_code_now(3, None, 13.6) == 3  # no radar: the model's


def test_the_current_weather_of_14_17_says_rain_and_keeps_the_models_code() -> None:
    current = CurrentWeather(temp_c=13.6, weather_code=3, rain_1h_mm=0.0)
    rain_now = RainNow(image_utc=1797171300, at_mm_h=0.5, near_mm_h=1.0)
    changed = _with_measured_rain(current, rain_now)
    assert changed.weather_code == 61 and changed.model_weather_code == 3
    assert changed.temp_c == 13.6 and changed.rain_1h_mm == 0.0  # the rest is the provider's
    unchanged = _with_measured_rain(current, RainNow(image_utc=1797171300, at_mm_h=0.0, near_mm_h=0.0))
    assert unchanged is current and unchanged.model_weather_code is None


# ------------------------------------------------------------------------------------------------ rain_nowcast of /v1/point


def _piaf_bundle() -> dict[str, Any]:
    return {
        "rain_next_60m": [0.0, 0.0, 0.02, 0.0],
        "rain_next_60m_start_utc": 1797171300,
        "rain_rate_5m_mm_h": PIAF_AT_1415,
        "attribution": "PIAF",
    }


def test_rain_nowcast_of_14_17_says_it_rains_from_the_radar() -> None:
    rain_now = RainNow(image_utc=1797171300, at_mm_h=0.5, near_mm_h=1.0)
    before = rain_nowcast_of(_piaf_bundle(), {}, None, READ_AT)
    assert before.wet_now is False and before.wet_now_source == "forecast"  # what the point said that day
    assert before.rain_expected_60m is False

    block = rain_nowcast_of(_piaf_bundle(), {}, rain_now, READ_AT)
    assert block.wet_now is True and block.wet_now_source == "radar"
    assert (block.radar_utc, block.radar_mm_h, block.radar_near_mm_h) == (1797171300, 0.5, 1.0)
    assert block.rain_expected_60m is True  # rain now is rain within the hour
    assert block.rate_5m_mm_h == PIAF_AT_1415 and block.mm_per_step == [0.0, 0.0, 0.02, 0.0]  # the forecast is untouched
    assert block.attribution is not None and credit_text("meteofrance_radar") in block.attribution and "PIAF" in block.attribution


def test_a_dry_radar_leaves_the_forecast_of_the_hour_as_it_is() -> None:
    dry = RainNow(image_utc=1797171300, at_mm_h=0.0, near_mm_h=0.0)
    wet_bundle = {**_piaf_bundle(), "rain_next_60m": [0.3, 0.3, 0.3, 0.3], "rain_rate_5m_mm_h": [1.2] * 12}
    block = rain_nowcast_of(wet_bundle, {}, dry, READ_AT)
    assert block.wet_now is False and block.wet_now_source == "radar"
    assert block.rain_expected_60m is True  # the forecast still has rain in the hour


def test_without_steps_nor_radar_wet_now_is_unknown() -> None:
    block = rain_nowcast_of({"rain_next_60m": [0.0] * 4, "rain_next_60m_start_utc": 1797171300}, {}, None, READ_AT)
    assert block.wet_now is None and block.wet_now_source is None  # 15-minute amounts alone do not say it


async def test_the_point_reads_the_radar_of_its_place(sim_clock: SimClock, tmp_path: Path) -> None:
    at(sim_clock, READ_AT)
    provider = gateway()
    service = make_service(tmp_path / "rain-now.db", meteofrance_radar=radar(provider))
    rain = (await service.build_point_response(*PLACE)).rain_nowcast
    assert rain.wet_now is True and rain.wet_now_source == "radar"
    assert (rain.radar_utc, rain.radar_mm_h, rain.radar_near_mm_h, rain.radar_far_mm_h) == (1797171300, 0.5, 1.0, 4.0)
    assert rain.rain_expected_60m is True  # no weather provider answered: the radar alone says it
    assert "/v1/radar/tiles/1797171300/9/254/186.png" in [r.url.path for r in provider.requests]


# ------------------------------------------------------------------------------------------------ /v1/rain/soon


def _piaf(rates: list[float], start: int) -> MeteoGatewayRainCollector:
    # The gateway answers the slices by their end: the first one here ends at the start of the steps.
    return MeteoGatewayRainCollector(
        "http://gateway.test", http_client=Provider(answer=lambda r: httpx.Response(200, json=piaf_answer(start, [0.0] + rates))).client()
    )


async def test_the_rain_soon_of_14_17_says_it_rains_now(sim_clock: SimClock) -> None:
    now = at(sim_clock, READ_AT)
    without = (await build_rain_soon([PLACE], now, _piaf(PIAF_AT_1415, 1797171300), None)).places[0]
    assert without.wet_now is False and without.wet_now_source == "forecast"  # the miss of that day
    assert without.rain_starts_utc is None

    answer = await build_rain_soon([PLACE], now, _piaf(PIAF_AT_1415, 1797171300), None, radar(gateway()))
    place = answer.places[0]
    assert place.status == "ok" and place.source == "meteofrance_piaf"
    assert place.wet_now is True and place.wet_now_source == "radar"
    assert place.rain_starts_utc == 1797171300  # the rain has begun: the current step
    assert place.rain_ends_utc is None  # rain PIAF has not seen: its end is not known
    assert (place.radar_utc, place.radar_mm_h, place.radar_near_mm_h, place.radar_far_mm_h) == (1797171300, 0.5, 1.0, 4.0)
    assert place.rate_5m_mm_h == PIAF_AT_1415  # the steps stay the forecast's
    assert (answer.radar_wet_at_mm_h, answer.radar_wet_near_mm_h, answer.radar_near_m) == (AT_POINT_MM_H, NEAR_MM_H, 1000)
    assert answer.attribution is not None and credit_text("meteofrance_radar") in answer.attribution


def test_the_radar_takes_the_place_of_the_forecasts_step_of_now() -> None:
    start = 1797171300
    # Rain measured that the forecast has a step later: the forecast saw it, a little late; its end is the forecast's.
    late = read_steps(start, [0.0, 1.5, 1.5, 0.0] + [0.0] * 8, start + 60, measured=True)
    assert (late.wet_now, late.rain_starts_utc, late.rain_ends_utc) == (True, start, start + 900)
    # The forecast's step of now is wet, the radar measures nothing: not rain now; the rain to come starts at the next step.
    early = read_steps(start, [1.5, 1.5, 0.0] + [0.0] * 9, start + 60, measured=False)
    assert (early.wet_now, early.rain_starts_utc, early.rain_ends_utc) == (False, start + 300, start + 600)
    # Steps that start after now (the radar of the Antilles): rain measured now starts at the current 5 minutes.
    ahead = read_steps(start + 300, [0.0] * 6, start + 60, measured=True)
    assert (ahead.wet_now, ahead.rain_starts_utc, ahead.rain_ends_utc) == (True, start, None)


def test_the_route_says_how_the_radar_is_read(world: World) -> None:
    body = world.client.get("/v1/rain/soon", params=[("at", "59.9139,10.7522")]).json()
    assert (body["radar_wet_at_mm_h"], body["radar_wet_near_mm_h"], body["radar_near_m"]) == (0.1, 0.5, 1000)
    assert (body["radar_wet_far_mm_h"], body["radar_far_m"], body["forecast_wet_now_mm_h"]) == (0.5, 5000, 0.1)
    assert body["places"][0]["wet_now_source"] is None
    assert "radar_far_mm_h" in body["derived"]


# ------------------------------------------------------------------------------------------------ a shower close by (ADR 0100)

PIAF_WET = 0.24  # a wet step of now: the lightest rate PIAF gave under the shower of 2026-12-13 (``PIAF_AT_1415``)


@pytest.mark.parametrize(
    ("image", "at_mm_h", "near_mm_h", "far_mm_h", "forecast_wet", "measured", "now"),
    [
        # The brief showers of 2026-12-20 (Paris time), read 3 min 30 s after the end of each image as Home Assistant reads it:
        # the classes the radar measured, and whether the forecast's step of now was wet (as the Tab5 showed it).
        ("08:40", 0.0, 0.0, 0.5, True, False, True),  # the shower of 08:45 starts 5 km away: rain now 5 minutes earlier
        ("08:45", 0.0, 0.1, 8.0, True, False, True),
        ("08:50", 0.0, 1.0, 4.0, False, True, True),  # measured close by: rain whatever the forecast says
        ("09:15", 0.0, 0.0, 0.0, True, False, False),  # the forecast alone, nothing measured within 5 km: not rain now
        ("09:20", 0.0, 0.1, 4.0, True, False, True),  # the shower of 09:25, 5 minutes earlier
        ("09:50", 0.0, 0.0, 1.0, False, False, False),  # a shower 5 km away the forecast does not put here: not yet
        ("09:55", 2.0, 2.0, 4.0, False, True, True),
        ("10:55", 0.0, 0.0, 4.0, True, False, True),  # the shower of 11:00: shown at 10:58, not 11:03
        ("11:00", 8.0, 8.0, 8.0, False, True, True),
    ],
)
def test_the_brief_showers_of_2026_12_20(
    image: str, at_mm_h: float, near_mm_h: float, far_mm_h: float, forecast_wet: bool, measured: bool, now: bool
) -> None:
    reading = RainNow(image_utc=0, at_mm_h=at_mm_h, near_mm_h=near_mm_h, far_mm_h=far_mm_h)
    assert reading.wet is measured  # ADR 0082 alone
    assert reading.wet_with(PIAF_WET if forecast_wet else 0.0) is now


def test_a_shower_close_by_is_rain_now_only_where_the_forecast_puts_rain_now() -> None:
    assert (FORECAST_NOW_MM_H, FAR_MM_H, FAR_RADIUS_M) == (0.1, 0.5, 5000.0)
    close_by = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=0.5)
    assert close_by.wet_with(0.1) and not close_by.wet_with(0.09)
    assert not close_by.wet_with(None)  # no step of now
    assert not RainNow(0, 0.0, 0.0, far_mm_h=0.1).wet_with(3.0)  # the lightest class within 5 km is not a shower
    assert not RainNow(0, 0.0, 0.0, far_mm_h=None).wet_with(3.0)  # the wider disc could not be read
    assert RainNow(0, 0.1, 0.1, far_mm_h=None).wet_with(None)  # rain measured on the place needs no forecast
    start = 1797171300
    assert forecast_step_now(start, [0.0, 0.36], start + 299) == 0.0
    assert forecast_step_now(start, [0.0, 0.36], start + 300) == 0.36
    assert forecast_step_now(start, [0.0, 0.36], start + 600) is None  # after the last step
    assert forecast_step_now(start, [0.0, 0.36], start - 1) is None  # before the first
    assert forecast_step_now(None, [0.0], start) is None and forecast_step_now(start, None, start) is None


def test_the_weather_code_of_a_shower_close_by_is_the_forecasts_rain() -> None:
    close_by = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=4.0)
    assert weather_code_now(3, close_by, 13.6, 0.36) == 61  # overcast becomes rain at the rate of the forecast's step
    assert weather_code_now(3, close_by, 13.6, 3.0) == 63
    assert weather_code_now(3, close_by, 0.0, 0.36) == 71
    assert weather_code_now(61, close_by, 13.6, 0.36) == 61  # rain of the model with rain now: not overcast
    assert weather_code_now(81, close_by, 13.6, 3.0) == 81
    assert weather_code_now(61, close_by, 13.6, 0.0) == 3  # the forecast dry, nothing within 1 km: overcast, as before
    assert weather_code_now(3, close_by, 13.6, 0.0) == 3
    assert weather_code_now(3, close_by, 13.6) == 3  # no step of now


def _piaf_bundle_of(rates: list[float], start: int) -> dict[str, Any]:
    return {"rain_next_60m": [0.0] * 4, "rain_next_60m_start_utc": start, "rain_rate_5m_mm_h": rates, "attribution": "PIAF"}


def test_rain_nowcast_says_it_rains_with_a_shower_close_by_and_the_forecasts_step_of_now() -> None:
    start, close_by = 1797171300, RainNow(image_utc=1797171300, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=2.0)
    read_at = start + 210  # 3 min 30 s after the end of the image
    block = rain_nowcast_of(_piaf_bundle_of([0.36] + [0.0] * 11, start), {}, close_by, read_at)
    assert block.wet_now is True and block.wet_now_source == "radar"
    assert (block.radar_mm_h, block.radar_near_mm_h, block.radar_far_mm_h) == (0.0, 0.0, 2.0)
    assert block.rain_expected_60m is True
    dry = rain_nowcast_of(_piaf_bundle_of([0.0] + [0.36] * 11, start), {}, close_by, read_at)
    assert dry.wet_now is False and dry.wet_now_source == "radar"  # the forecast's rain comes later: not now

    current = CurrentWeather(temp_c=8.0, weather_code=3)
    changed = _with_measured_rain(current, close_by, 0.36)
    assert changed.weather_code == 61 and changed.model_weather_code == 3
    assert _with_measured_rain(current, close_by, 0.0) is current


def drawn_tile(cells: dict[tuple[int, int], float]) -> bytes:
    """A tile of the gateway drawn here: transparent but for ``cells`` (pixel of the tile: the lowest rate of a class of ``LEGEND``)."""
    index = {c.min_mm_h: i + 1 for i, c in enumerate(LEGEND)}
    palette = bytes(3) + b"".join(bytes.fromhex(c.color.lstrip("#")) for c in LEGEND)
    return _png(palette, bytes([0]) + bytes([255] * len(LEGEND)), {xy: index[rate] for xy, rate in cells.items()})


def off_legend_tile() -> bytes:
    """A tile that is not a drawing of the gateway: one opaque pixel of a colour of no class of ``LEGEND``."""
    return _png(bytes(3) + bytes.fromhex("123456"), bytes([0, 255]), {(10, 10): 1})


def broken_tile(how: str) -> bytes:
    """A tile of the gateway broken on the way: its image data not zlib (``data``), or cut short in its header chunk (``cut``)."""
    whole = drawn_tile({})
    if how == "cut":
        return whole[:21]  # the signature (8 bytes), the length and kind of the header chunk (8), then 5 of its 13 bytes
    return _png(bytes(3), bytes([0]), {}, compressed=b"not zlib at all")


def _png(palette: bytes, alpha: bytes, cells: dict[tuple[int, int], int], compressed: bytes | None = None) -> bytes:
    raw = bytearray()
    for y in range(256):
        raw.append(0)
        raw += bytes(cells.get((x, y), 0) for x in range(256))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", 256, 256, 8, 3, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"PLTE", palette)
        + chunk(b"tRNS", alpha)
        + chunk(b"IDAT", zlib.compress(bytes(raw)) if compressed is None else compressed)
        + chunk(b"IEND", b"")
    )


def drawn_gateway(
    image: int, tiles: dict[tuple[int, int], bytes], failing: frozenset[tuple[int, int]] = frozenset(), area: str = "france"
) -> Provider:
    """The gateway with the images of that day up to ``image`` and, for ``image``, the tiles drawn here (zoom 9) of ``area``; 503
    for ``failing``, 404 for any other."""
    routes = "/v1/radar" if area == "france" else f"/v1/radar/{area}"

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == f"{routes}/frames":
            return httpx.Response(200, json={**FRAMES, "frames": [f for f in FRAMES["frames"] if f["epoch"] <= image]})
        for (tx, ty), png in tiles.items():
            if path == f"{routes}/tiles/{image}/9/{tx}/{ty}.png":
                return httpx.Response(200, content=png, headers={"content-type": "image/png"})
        for tx, ty in failing:
            if path == f"{routes}/tiles/{image}/9/{tx}/{ty}.png":
                return httpx.Response(503)
        return httpx.Response(404, json={"detail": "Not Found"})

    return Provider(answer=answer)


CLERMONT_FERRAND = (45.78, 3.08)


def beside_the_east_edge_of_its_tile(lat: float, lon: float, metres: float) -> tuple[float, float]:
    """The place on the latitude of ``(lat, lon)`` that is ``metres`` west of the east edge of the tile of ``(lat, lon)`` at zoom 9.
    At 1.5 km the disc of 5 km reaches the next tile to the east, the disc of 1 km does not (Clermont-Ferrand lies more than 20 km
    from the edges of its own tile, and its latitude more than 5 km from the north and south ones)."""
    x, _ = _pixel(lat, lon, 9)
    per_pixel = 156543.03392 * math.cos(math.radians(lat)) / 2**9
    edge = (int(x) // 256 + 1) * 256  # the east edge of the tile, in pixels of the whole map at zoom 9
    return lat, (edge - metres / per_pixel) / (256 * 2**9) * 360.0 - 180.0  # back from pixels to a longitude (Web Mercator)


def shower_at(lat: float, lon: float, east_m: float, rate: float) -> tuple[tuple[int, int], dict[tuple[int, int], float]]:
    """The tile of a place and a shower of ``rate`` (3 x 3 pixels) ``east_m`` metres east of it."""
    x, y = _pixel(lat, lon, 9)
    metres = 156543.03392 * math.cos(math.radians(lat)) / 2**9
    sx = int(x + east_m / metres)
    cells = {(sx % 256 + dx, int(y) % 256 + dy): rate for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
    return (int(x) // 256, int(y) // 256), cells


async def test_the_rain_soon_says_it_rains_with_a_shower_3_km_away_and_the_forecasts_step_of_now(sim_clock: SimClock) -> None:
    image = 1797171300
    tile, cells = shower_at(*PLACE, east_m=3000, rate=2.0)
    now = at(sim_clock, image + 210)
    gateway_of_the_shower = drawn_gateway(image, {tile: drawn_tile(cells)})
    rates = [0.36, 0.48] + [0.0] * 10  # PIAF puts a light rain on the place now, then nothing above 0.7 mm/h
    answer = await build_rain_soon([PLACE], now, _piaf(rates, image), None, radar(gateway_of_the_shower))
    place = answer.places[0]
    assert place.wet_now is True and place.wet_now_source == "radar"
    assert (place.radar_mm_h, place.radar_near_mm_h, place.radar_far_mm_h) == (0.0, 0.0, 2.0)
    assert place.rain_starts_utc == image
    assert place.rain_ends_utc == image + 300  # the forecast has seen this rain: its end is the forecast's

    dry_now = await build_rain_soon([PLACE], now, _piaf([0.0] * 12, image), None, radar(gateway_of_the_shower))
    assert dry_now.places[0].wet_now is False and dry_now.places[0].radar_far_mm_h == 2.0

    far_away = drawn_gateway(image, {tile: drawn_tile(shower_at(*PLACE, east_m=6000, rate=2.0)[1])})
    beyond = await build_rain_soon([PLACE], now, _piaf(rates, image), None, radar(far_away))
    assert beyond.places[0].wet_now is False and beyond.places[0].radar_far_mm_h == 0.0  # 6 km away: not close by


@pytest.mark.parametrize(
    "beside_is", ["missing", "failing", "not a drawing of the gateway", "its data broken", "cut short", "slow"]
)
async def test_a_tile_only_the_wider_disc_needs_never_costs_the_reading_of_the_place(
    sim_clock: SimClock, monkeypatch: pytest.MonkeyPatch, beside_is: str
) -> None:
    image = 1797171300
    place = beside_the_east_edge_of_its_tile(*CLERMONT_FERRAND, metres=1500)
    tile, cells = shower_at(*place, east_m=0, rate=0.5)
    beside = (tile[0] + 1, tile[1])
    tiles = {tile: drawn_tile(cells)}
    if beside_is == "not a drawing of the gateway":
        tiles[beside] = off_legend_tile()
    elif beside_is == "its data broken":
        tiles[beside] = broken_tile("data")
    elif beside_is == "cut short":
        tiles[beside] = broken_tile("cut")
    elif beside_is == "slow":
        tiles[beside] = drawn_tile({})
    provider = drawn_gateway(image, tiles, failing=frozenset({beside}) if beside_is == "failing" else frozenset())
    collector = radar(provider)
    if beside_is == "slow":  # the gateway takes far longer than the whole reading may for the tile beside
        real = collector.tile

        async def slow(epoch: int, z: int, x: int, y: int, area: str = "france") -> bytes | None:
            if (x, y) == beside:
                await asyncio.sleep(30)
            return await real(epoch, z, x, y, area)

        monkeypatch.setattr(collector, "tile", slow)
        monkeypatch.setattr(rain_now_module, "FAR_WAIT_S", 0.05, raising=False)
    reading = await measured_rain_now(collector, *place, at(sim_clock, image + 210))
    assert reading == RainNow(image_utc=image, at_mm_h=0.5, near_mm_h=0.5, far_mm_h=None)
    assert reading.wet  # measured on the place (ADR 0082): the wider disc is not needed
    if beside_is != "slow":
        assert f"/v1/radar/tiles/{image}/9/{beside[0]}/{beside[1]}.png" in [r.url.path for r in provider.requests]


async def test_in_the_antilles_the_disc_of_5_km_is_not_read(sim_clock: SimClock) -> None:
    """In Martinique and Guadeloupe the steps are the radar extended by Vigie, not PIAF: "it rains now" stays the radar's alone."""
    image = 1797171300
    place = (14.70, -61.0)  # Martinique, within its tile by more than 5 km
    tile, cells = shower_at(*place, east_m=3000, rate=2.0)
    provider = drawn_gateway(image, {tile: drawn_tile(cells)}, area="antilles")
    reading = await measured_rain_now(radar(provider), *place, at(sim_clock, image + 210))
    assert reading == RainNow(image_utc=image, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=None)
    assert not reading.wet_with(3.0)
    tiles_asked = [r.url.path for r in provider.requests if "/tiles/" in r.url.path]
    assert tiles_asked == [f"/v1/radar/antilles/tiles/{image}/9/{tile[0]}/{tile[1]}.png"]  # the tiles of 1 km only


async def test_rain_measured_on_the_place_that_the_forecast_has_lightly_keeps_its_end_unknown(sim_clock: SimClock) -> None:
    """The rule of ADR 0082 stands when the radar measures rain on the place: rain the forecast has neither now nor at the next step
    above 0.7 mm/h has no known end, even when the forecast's step of now is at least 0.1 mm/h."""
    image = 1797171300
    tile, cells = shower_at(*PLACE, east_m=0, rate=0.5)
    now = at(sim_clock, image + 210)
    answer = await build_rain_soon(
        [PLACE], now, _piaf([0.36] + [0.0] * 11, image), None, radar(drawn_gateway(image, {tile: drawn_tile(cells)}))
    )
    place = answer.places[0]
    assert place.wet_now is True and place.radar_mm_h == 0.5
    assert place.rain_starts_utc == image and place.rain_ends_utc is None


async def test_the_point_says_rain_now_with_a_shower_close_by_and_keeps_the_models_rain(sim_clock: SimClock, tmp_path: Path) -> None:
    image = 1797171300
    paris = (48.8566, 2.3522)
    at(sim_clock, image + 210)
    tile, cells = shower_at(*paris, east_m=3000, rate=2.0)
    service = make_service(
        tmp_path / "close-by.db",
        open_meteo=OpenMeteoCollector(http_client=forecast_provider().client()),
        meteo_gateway=_piaf([0.36] + [0.0] * 11, image),
        meteofrance_radar=radar(drawn_gateway(image, {tile: drawn_tile(cells)})),
    )
    point = await service.build_point_response(*paris)
    rain = point.rain_nowcast
    assert rain.wet_now is True and rain.wet_now_source == "radar"
    assert (rain.radar_mm_h, rain.radar_near_mm_h, rain.radar_far_mm_h) == (0.0, 0.0, 2.0)
    assert point.current is not None
    assert point.current.weather_code == 61 and point.current.model_weather_code is None  # the model's rain, not overcast


# ------------------------------------------------------------------------------------------------ the intensity of the rain (ADR 0101)

# The classes of the radar (the lowest rate of each, mm/h) and the intensity each one gives the model's rain: 0 slight, 1 moderate,
# 2 heavy (``rain_now.MODERATE_FROM_MM_H`` and ``rain_now.HEAVY_FROM_MM_H``).
LEVEL_OF_CLASS = [(0.1, 0), (0.5, 0), (1.0, 0), (2.0, 1), (4.0, 1), (8.0, 2), (16.0, 2), (32.0, 2), (64.0, 2)]


def test_the_heavy_shower_of_2026_12_20_is_heavy_rain_not_the_models_slight_rain() -> None:
    """2026-12-20, 16:45 (Paris time): the radar measured the class of 16 to 32 mm/h on a place, the forecast's step of now gave 0 to
    2 mm/h, and the model said slight rain (61). The Home Assistant card wrote "light rain" under a heavy thundery shower."""
    storm = RainNow(image_utc=0, at_mm_h=16.0, near_mm_h=16.0, far_mm_h=16.0)
    for step in (None, 0.0, 2.0):
        assert weather_code_now(61, storm, 9.0, step) == 65


def test_the_bounds_of_the_intensity() -> None:
    """The owner's choice of 2026-12-20: the bounds of the WMO (2.5 and 7.6 mm/h) set on the edges of the classes of the radar."""
    assert (rain_now_module.MODERATE_FROM_MM_H, rain_now_module.HEAVY_FROM_MM_H) == (2.0, 8.0)
    # A code without precipitation turned into rain takes the same bounds, at the rate measured or the forecast's step of now.
    assert weather_code_now(3, RainNow(image_utc=0, at_mm_h=1.0, near_mm_h=1.0), 13.6) == 61
    assert weather_code_now(3, RainNow(image_utc=0, at_mm_h=2.0, near_mm_h=2.0), 13.6) == 63
    assert weather_code_now(3, RainNow(image_utc=0, at_mm_h=8.0, near_mm_h=8.0), 13.6) == 65
    close_by = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=4.0)
    assert [weather_code_now(3, close_by, 13.6, step) for step in (1.99, 2.0, 7.99, 8.0)] == [61, 63, 63, 65]


@pytest.mark.parametrize(("rate", "level"), LEVEL_OF_CLASS)
def test_the_radar_sets_the_intensity_of_the_models_rain_and_keeps_its_family(rate: float, level: int) -> None:
    on_the_place = RainNow(image_utc=0, at_mm_h=rate, near_mm_h=rate, far_mm_h=rate)
    for family in ((61, 63, 65), (80, 81, 82)):
        for model in family:
            assert weather_code_now(model, on_the_place, 13.6) == family[level], (model, rate)
            assert weather_code_now(model, on_the_place, -2.0) == family[level]  # the model knows rain from snow: its family is kept
    if rate >= NEAR_MM_H:  # measured within 1 km, not in the pixel of the place: the strongest class of the disc
        within_1_km = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=rate, far_mm_h=rate)
        assert weather_code_now(65, within_1_km, 13.6) == (61, 63, 65)[level]
        assert weather_code_now(80, within_1_km, 13.6) == (80, 81, 82)[level]


def test_the_rate_is_the_strongest_class_within_1_km_the_place_included() -> None:
    """The drops measured some hundreds of metres up drift with the wind, and a place lies anywhere in its 500 m cell (ADR 0082): the
    intensity is the strongest class within 1 km, the pixel of the place included, whether that pixel is wet or dry."""
    trace_here_heavy_close_by = RainNow(image_utc=0, at_mm_h=0.1, near_mm_h=16.0, far_mm_h=16.0)
    assert weather_code_now(65, trace_here_heavy_close_by, 13.6) == 65
    assert weather_code_now(61, trace_here_heavy_close_by, 13.6) == 65
    assert weather_code_now(82, trace_here_heavy_close_by, 13.6) == 82
    assert weather_code_now(3, trace_here_heavy_close_by, 13.6) == 65  # a code without precipitation takes the same rate
    light_here_moderate_close_by = RainNow(image_utc=0, at_mm_h=0.5, near_mm_h=4.0, far_mm_h=4.0)
    assert weather_code_now(65, light_here_moderate_close_by, 13.6) == 63
    # The lightest class alone within 1 km is not rain measured (ADR 0082): the model's code is kept, the bound does not move.
    assert weather_code_now(65, RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=16.0), 13.6) == 65
    assert weather_code_now(61, RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=16.0), 13.6, 2.0) == 61  # nor with P2


@pytest.mark.parametrize("model", [61, 63, 65, 80, 81, 82])
def test_rain_now_from_the_forecast_and_a_shower_close_by_alone_keeps_the_models_intensity(model: int) -> None:
    """Nothing measured on the place nor within 1 km: the rain of now is the forecast's step (ADR 0100), the radar's classes 5 km
    away are not the place's. The model's code is kept as it is."""
    close_by = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=16.0)
    assert close_by.wet_with(2.0) and not close_by.wet
    assert weather_code_now(model, close_by, 13.6, 2.0) == model
    assert weather_code_now(model, close_by, 13.6, 0.36) == model
    edge = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.1, far_mm_h=16.0)  # the lightest class within 1 km: not rain on the place
    assert weather_code_now(model, edge, 13.6, 2.0) == model
    assert weather_code_now(model, edge, 13.6, 0.0) == model


@pytest.mark.parametrize("model", [56, 57, 66, 67, 71, 73, 75, 77, 85, 86, 95, 96, 99])
def test_thunderstorms_snow_and_freezing_rain_stay_the_models(model: int) -> None:
    for rate, _ in LEVEL_OF_CLASS:
        assert weather_code_now(model, RainNow(image_utc=0, at_mm_h=rate, near_mm_h=rate, far_mm_h=rate), 13.6) == model
        assert weather_code_now(model, RainNow(image_utc=0, at_mm_h=rate, near_mm_h=rate, far_mm_h=rate), -2.0) == model


@pytest.mark.parametrize(("rate", "level"), LEVEL_OF_CLASS)
def test_drizzle_under_a_moderate_or_heavy_rain_measured_is_rain(rate: float, level: int) -> None:
    """The radar cannot tell drizzle from a slight rain: under a slight rate the model's drizzle is kept. A moderate or heavy rate is
    not drizzle: it is rain at that intensity."""
    on_the_place = RainNow(image_utc=0, at_mm_h=rate, near_mm_h=rate, far_mm_h=rate)
    for model in (51, 53, 55):
        assert weather_code_now(model, on_the_place, 13.6) == (model if level == 0 else (61, 63, 65)[level])


def test_the_rest_of_the_rule_of_now_is_unchanged() -> None:
    dry = RainNow(image_utc=0, at_mm_h=0.0, near_mm_h=0.0, far_mm_h=0.0)
    heavy = RainNow(image_utc=0, at_mm_h=16.0, near_mm_h=16.0, far_mm_h=16.0)
    assert weather_code_now(65, dry, 13.6) == 3 and weather_code_now(82, dry, 13.6) == 3  # nothing measured around: overcast
    assert weather_code_now(65, None, 13.6) == 65  # no radar: the model's
    assert weather_code_now(None, heavy, 13.6) is None  # an unknown code stays unknown
    assert weather_code_now(3, heavy, 13.6) == 65 and weather_code_now(3, heavy, 0.0) == 75  # no precipitation: as before


def test_the_current_weather_takes_the_intensity_and_keeps_the_models_code() -> None:
    current = CurrentWeather(temp_c=9.0, weather_code=61, rain_1h_mm=0.4)
    changed = _with_measured_rain(current, RainNow(image_utc=1797171300, at_mm_h=16.0, near_mm_h=16.0, far_mm_h=16.0), 0.0)
    assert changed.weather_code == 65 and changed.model_weather_code == 61
    assert changed.temp_c == 9.0 and changed.rain_1h_mm == 0.4  # the rest is the provider's
    same = _with_measured_rain(current, RainNow(image_utc=1797171300, at_mm_h=0.5, near_mm_h=1.0, far_mm_h=1.0), 0.0)
    assert same is current and same.model_weather_code is None  # a slight rain measured: the model's slight rain


async def test_the_point_says_heavy_rain_under_a_heavy_shower_the_model_has_as_slight(sim_clock: SimClock, tmp_path: Path) -> None:
    image = 1797171300
    at(sim_clock, image + 210)
    tile, cells = shower_at(*CLERMONT_FERRAND, east_m=0, rate=16.0)
    service = make_service(
        tmp_path / "heavy.db",
        open_meteo=OpenMeteoCollector(http_client=forecast_provider().client()),
        meteo_gateway=_piaf([2.0] + [0.0] * 11, image),
        meteofrance_radar=radar(drawn_gateway(image, {tile: drawn_tile(cells)})),
    )
    point = await service.build_point_response(*CLERMONT_FERRAND)
    rain = point.rain_nowcast
    assert rain.wet_now is True and rain.wet_now_source == "radar" and rain.radar_mm_h == 16.0
    assert point.current is not None
    assert point.current.weather_code == 65 and point.current.model_weather_code == 61
