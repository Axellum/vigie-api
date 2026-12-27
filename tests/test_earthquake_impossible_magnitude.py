"""An earthquake whose magnitude cannot be true is left out: a filler such as 999 was a red alert for a "M 999.0"."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from app.collectors.seismic import EMSCCollector, USGSCollector

EMSC = json.loads((Path(__file__).parent / "fixtures" / "emsc" / "regional_day_2026-12-01.json").read_text(encoding="utf-8"))
USGS_FEATURE = {
    "id": "us7000abcd",
    "properties": {"mag": 5.2, "place": "10 km S of Somewhere", "time": 1_792_000_000_000, "magType": "mww"},
    "geometry": {"type": "Point", "coordinates": [25.4, 39.0, 12.0]},
}


@pytest.mark.parametrize("bad", [999.0, -999.0, float("nan"), float("inf")])
def test_emsc_leaves_out_an_impossible_magnitude_and_keeps_the_others(bad: float) -> None:
    payload: dict[str, Any] = copy.deepcopy(EMSC)
    payload["features"][0]["properties"]["mag"] = bad
    whole = EMSCCollector.parse_geojson(EMSC)
    alerts = EMSCCollector.parse_geojson(payload)
    assert [alert.id for alert in alerts] == [alert.id for alert in whole[1:]]


@pytest.mark.parametrize("bad", [999.0, -999.0, float("nan"), float("inf")])
def test_usgs_leaves_out_an_impossible_magnitude_and_keeps_the_others(bad: float) -> None:
    spoiled = copy.deepcopy(USGS_FEATURE)
    spoiled["id"] = "us7000bad"
    spoiled["properties"]["mag"] = bad  # type: ignore[index]
    alerts = USGSCollector.parse_geojson({"type": "FeatureCollection", "features": [spoiled, USGS_FEATURE]})
    assert [alert.value_primary for alert in alerts] == [5.2]


def test_the_greatest_and_the_smallest_earthquakes_are_kept() -> None:
    features = []
    for number, magnitude in enumerate((9.5, -1.2)):
        feature = copy.deepcopy(USGS_FEATURE)
        feature["id"] = f"us{number}"
        feature["properties"]["mag"] = magnitude  # type: ignore[index]
        features.append(feature)
    alerts = USGSCollector.parse_geojson({"type": "FeatureCollection", "features": features})
    assert sorted(alert.value_primary or 0.0 for alert in alerts) == [-1.2, 9.5]
