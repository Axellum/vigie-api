"""The storm in the hours and the days of the home page, the same in the three styles (the owner, 2026-12-20: on one strip the
storm showed, on the drawn sky it did not; "storm A", the small bolt everywhere).

One rule: over the hours AROME covers (`storms`, France, ADR 0055), its level; past them, or where the answer has no `storms`
(outside France), an hour with a weather code 95 to 99 counts as "likely" (the owner, 2026-12-20: "yes, likely outside France");
no bolt when neither source gives one. A bolt at the top right of each stormy hour and after the name of each stormy day, in the
classic, clouds and drawn-sky styles; the drawn sky keeps its bolt in the cloud, one a day in the days.

The answer is the one recorded at Lorient on 2026-12-11 (08:15 local), where AROME saw no lightning and no hour has a code of
storm: the lightning and the codes are made up here. The home page is drawn by Node outside a browser (``card_render.cjs``).
"""

from __future__ import annotations

import copy
import re
from typing import Any

import pytest

from .test_card_forecast_style import strip
from .test_card_sky_style import LORIENT, home

BOLT = "M13 2 L4 14 H11 L10 22 L20 9 H13 Z"  # the bolt of the hours and of the days (`bolt`, `boltInline`)
CLOUD_BOLT = "<polygon points="  # the bolt in the cloud of the drawn sky (`boltAt`)
LIKELY = "#FFD25C"  # the yellow of a likely storm in the dark theme (`stormColour`)
STYLES = ("classic", "clouds", "sky")
# The hours of the answer from its first (07:00 to 08:00 UTC): 10:00 to 13:00 UTC today, 10:00 to 13:00 UTC tomorrow.
STORMY = [3, 4, 5, 27, 28, 29]


def with_lightning(point: dict[str, Any], hours: list[int], per_100km2: float = 2.0) -> dict[str, Any]:
    """AROME forecasts lightning, "likely", on the given hours of its block; no code of storm anywhere."""
    point = copy.deepcopy(point)
    for k in hours:
        point["storms"]["hours"][k].update(lightning_per_100km2=per_100km2, level="likely")
    assert not any(95 <= (v or 0) <= 99 for v in point["code_hourly"]["code"])
    return point


def with_codes(point: dict[str, Any], hours: list[int], *, arome: bool = False) -> dict[str, Any]:
    """A weather code 95 on the given hours; without `storms` (outside France) unless ``arome``."""
    point = copy.deepcopy(point)
    if not arome:
        del point["storms"]
    for k in hours:
        point["code_hourly"]["code"][k] = 95
    return point


def bolts(page: str) -> dict[str, int]:
    hours, days = strip(page, "h"), strip(page, "d")
    return {"hours": hours.count(BOLT), "days": days.count(BOLT), "cloud_hours": hours.count(CLOUD_BOLT), "cloud_days": days.count(CLOUD_BOLT)}


def test_without_lightning_or_a_code_of_storm_no_style_draws_a_bolt() -> None:
    for style in STYLES:
        found = bolts(home(LORIENT, {"forecast_style": style}))
        assert found["hours"] == found["days"] == 0, style
    sky = bolts(home(LORIENT, {"forecast_style": "sky"}))
    assert sky["cloud_hours"] == sky["cloud_days"] == 0


@pytest.mark.parametrize("source", ["arome", "code"])
def test_a_storm_puts_a_bolt_on_its_hours_and_its_days_in_the_three_styles(source: str) -> None:
    """AROME's lightning without a code of storm, or a code of storm without AROME: the same bolts. Six hours, two days (today and
    tomorrow); the drawn sky starts its days tomorrow, so one; its cloud bolt on each hour and once in the day."""
    point = with_lightning(LORIENT, STORMY) if source == "arome" else with_codes(LORIENT, STORMY)
    for style in STYLES:
        page = home(point, {"forecast_style": style})
        found = bolts(page)
        assert found["hours"] == 6, style
        assert found["days"] == (1 if style == "sky" else 2), style
        colours = re.findall(rf'<path d="{re.escape(BOLT)}" fill="([^"]+)"', strip(page, "h"))
        assert colours == [LIKELY] * 6, style  # a code of storm counts as likely, as AROME's level here
    sky = bolts(home(point, {"forecast_style": "sky"}))
    assert sky["cloud_hours"] == 6 and sky["cloud_days"] == 1


def test_arome_decides_on_its_hours_and_a_code_of_storm_counts_past_them() -> None:
    """AROME sees no lightning on its hours: a code of storm on them draws nothing. Past its last hour (about 47 hours), the code
    of the hour counts."""
    on_arome = with_codes(LORIENT, [3, 4], arome=True)
    beyond = with_codes(LORIENT, [50], arome=True)  # 09:00 to 10:00 UTC on 2026-12-13
    assert len(LORIENT["storms"]["hours"]) < 50
    for style in STYLES:
        quiet = bolts(home(on_arome, {"forecast_style": style}))
        assert quiet["hours"] == quiet["days"] == 0, style
        found = bolts(home(beyond, {"forecast_style": style}))
        assert found["hours"] == 1 and found["days"] == 1, style
    assert bolts(home(on_arome, {"forecast_style": "sky"}))["cloud_hours"] == 0  # nor the bolt in the cloud
