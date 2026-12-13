"""The Moon over a place (``moon`` of ``/v1/point``): its passes, their times, the side it is lit from, and where the block is."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from itertools import pairwise
from pathlib import Path

import pytest

from app.collectors.weather import OpenMeteoCollector
from app.services.moon import moon_sky, passes
from tests import samples
from tests.helpers import forecast_provider, make_service

BIARRITZ = (43.4832, -1.5586)
NOUMEA = (-22.2758, 166.458)
LONGYEARBYEN = (78.2232, 15.6267)
PARIS_TIME = timezone(timedelta(hours=1))


def utc(*args: int, tz: timezone = timezone.utc) -> int:
    return int(datetime(*args, tzinfo=tz).timestamp())


def test_a_pass_agrees_with_an_independent_computation() -> None:
    # The pass of the evening of 2026-12-19 at Biarritz, also worked out by Meeus' short series of the Moon (Astronomical
    # Algorithms, ch. 47) for the sketches of the card: rise 13:46:57, highest 20:58:14 at 61.9 degrees, set 04:19:37 (Paris
    # time), 76 % lit. The transit (the meridian) comes a few minutes before the highest of a Moon that climbs north.
    (p,) = passes(*BIARRITZ, utc(2026, 12, 19, 19, 0), utc(2026, 12, 19, 20, 0))
    assert abs(p.rise_utc - utc(2026, 12, 19, 13, 46, 57, tz=PARIS_TIME)) <= 60
    assert abs(p.set_utc - utc(2026, 12, 20, 4, 19, 37, tz=PARIS_TIME)) <= 60
    assert abs(p.transit_utc - utc(2026, 12, 19, 20, 58, 14, tz=PARIS_TIME)) <= 6 * 60
    assert abs(p.altitude_deg - 61.9) <= 0.3
    assert abs(p.illuminated - 0.76) <= 0.01 and p.waxing


def test_passes_cross_days_and_some_days_have_no_rise_or_no_set() -> None:
    start, end = utc(2026, 12, 13, tz=PARIS_TIME), utc(2027, 1, 6, tz=PARIS_TIME)
    found = passes(*BIARRITZ, start, end)
    assert all(p.rise_utc < p.transit_utc < p.set_utc for p in found)
    assert all(a.set_utc < b.rise_utc for a, b in pairwise(found))
    # About 50 minutes later each day: 24 h 50 between two transits on average.
    gaps = [b.transit_utc - a.transit_utc for a, b in pairwise(found)]
    assert 24.6 * 3600 < sum(gaps) / len(gaps) < 25.1 * 3600
    days = [start + k * 86400 for k in range((end - start) // 86400)]
    no_set = [d for d in days if not any(d <= p.set_utc < d + 86400 for p in found)]
    no_rise = [d for d in days if not any(d <= p.rise_utc < d + 86400 for p in found)]
    # Paris time: no set on 2026-12-16 (the Moon set at 00:47 the next day), no rise on 2026-12-29 (it rose at 23:19 the day before).
    assert utc(2026, 12, 16, tz=PARIS_TIME) in no_set
    assert utc(2026, 12, 29, tz=PARIS_TIME) in no_rise
    # The full Moon of 2026-12-24 at its transit, the thinnest crescents around the new Moon of early January.
    assert max(p.illuminated for p in found) > 0.99


def test_the_lit_side_is_the_one_seen_from_the_place() -> None:
    # The same waxing Moon of 2026-12-19: lit on the right from France, on the left from New Caledonia.
    (north,) = passes(*BIARRITZ, utc(2026, 12, 19, 19, 0), utc(2026, 12, 19, 20, 0))
    (south,) = passes(*NOUMEA, utc(2026, 12, 19, 8, 0), utc(2026, 12, 19, 9, 0))
    assert north.waxing and south.waxing
    assert 45 <= north.bright_limb_deg <= 135
    assert 225 <= south.bright_limb_deg <= 315
    # A waning Moon seen from France: lit on the left.
    (waning,) = passes(*BIARRITZ, utc(2026, 12, 27, 3, 0), utc(2026, 12, 27, 4, 0))
    assert not waning.waxing and 225 <= waning.bright_limb_deg <= 315


def test_the_far_north_has_moons_that_never_set_or_never_rise() -> None:
    found = passes(*LONGYEARBYEN, utc(2026, 12, 1), utc(2027, 1, 1))
    assert found and all(p.altitude_deg > 0 for p in found)
    assert any(p.rise_utc is None and p.set_utc is None for p in found)  # up all along, around the full Moon of the polar night
    assert len(found) < 31  # the transits under the horizon are no passes


def test_the_sky_is_kept_for_the_day_and_spans_the_forecast() -> None:
    now = utc(2026, 12, 13, 6, 19)
    sky = moon_sky(*BIARRITZ, now)
    assert sky is moon_sky(BIARRITZ[0] + 0.001, BIARRITZ[1], now + 3600)  # the same place within a kilometre, the same day
    assert sky.passes[0].set_utc > utc(2026, 12, 12) and sky.passes[-1].rise_utc < utc(2026, 12, 28)
    assert sky.passes[-1].set_utc > utc(2026, 12, 13) + 14 * 86400


@pytest.mark.asyncio
async def test_the_moon_is_in_the_full_point_only(tmp_path: Path) -> None:
    provider = forecast_provider(samples.open_meteo_payload())
    service = make_service(tmp_path / "moon.db", open_meteo=OpenMeteoCollector(http_client=provider.client()))
    compact = await service.build_point_response(lat=45.0, lon=5.0, compact=True)
    full = await service.build_point_response(lat=45.0, lon=5.0, compact=False)
    assert compact.moon is None
    assert full.moon is not None and len(full.moon.passes) >= 14
    assert "moon" not in compact.model_dump(exclude_none=True)
