"""A height no sea has (a filler such as 9999 m) is left out, from the tide gauges and from the official tides."""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from app.collectors import coops_sea_level, coops_tides, kartverket_sea_level, kartverket_tides
from app.collectors import dmi_sea_level as dmi
from app.collectors import fmi_sea_level as fmi

FIXTURES = Path(__file__).parent / "fixtures"


def _json(path: str):  # type: ignore[no-untyped-def]
    return json.loads((FIXTURES / path).read_text(encoding="utf-8"))


def _levels(readings) -> list[float]:  # type: ignore[no-untyped-def]
    return [reading.level_m for reading in readings.values()]


@pytest.mark.parametrize("bad", ["9999", "-9999"])
def test_an_impossible_level_of_co_ops_is_left_out(bad: str) -> None:
    lines = (FIXTURES / "coops_sea_level" / "latest.csv").read_text(encoding="utf-8").splitlines()
    whole = coops_sea_level.parse_latest("\n".join(lines).encode(), {})
    fields = lines[1].split(",")
    fields[5] = bad
    readings = coops_sea_level.parse_latest("\n".join([lines[0], ",".join(fields), *lines[2:]]).encode(), {})
    assert len(readings) == len(whole) - 1 and all(abs(level) < 20 for level in _levels(readings))


def test_an_impossible_level_of_dmi_and_fmi_is_left_out() -> None:
    answers = {p: _json(f"dmi_sea_level/{p}.json") for p in dmi.PARAMETERS}
    for answer in answers.values():
        for feature in answer["features"][::2]:
            feature["properties"]["value"] = 999999
    levels = _levels(dmi.parse_observations(answers, dmi.parse_stations(_json("dmi_sea_level/stations.json"))))
    assert levels and all(abs(level) < 20 for level in levels)

    coverage = (FIXTURES / "fmi_sea_level" / "multipointcoverage.xml").read_text(encoding="utf-8")
    head, rest = coverage.split("doubleOrNilReasonTupleList>", 1)
    numbers, tail = rest.split("<", 1)
    values = numbers.split()
    values[-1] = "9999999"
    spoiled = f"{head}doubleOrNilReasonTupleList>{' '.join(values)}<{tail}"
    levels = _levels(fmi.parse_coverage(spoiled.encode()))
    assert levels and all(abs(level) < 20 for level in levels)


def test_an_impossible_level_of_kartverket_leaves_the_gauge_out() -> None:
    data = (FIXTURES / "kartverket_sea_level" / "stationdata.xml").read_bytes()
    levels = _levels(kartverket_sea_level.parse_stationdata(data.replace(b'value="88.5"', b'value="999900"')))
    assert levels and all(abs(level) < 20 for level in levels)


def test_an_impossible_height_of_the_official_tides_is_left_out() -> None:
    curve, hilo = copy.deepcopy(_json("coops_tides/predictions.json")), copy.deepcopy(_json("coops_tides/hilo.json"))
    curve["predictions"][3]["v"] = "9999"
    hilo["predictions"][0]["v"] = "9999"
    station = coops_tides.parse_stations(_json("coops_tides/stations.json"))[0]
    tide = coops_tides.parse_prediction(curve, hilo, station)
    assert max(height for _, height in tide.heights) < 20 and all(height < 20 for _, _, height in tide.extremes)
    assert len(tide.heights) == len(curve["predictions"]) - 1

    pre = (FIXTURES / "kartverket_tides" / "pre.xml").read_text(encoding="utf-8")
    tab = (FIXTURES / "kartverket_tides" / "tab.xml").read_text(encoding="utf-8")
    first = pre.split('<waterlevel value="', 1)[1].split('"', 1)[0]
    high = tab.split('<waterlevel value="', 1)[1].split('"', 1)[0]
    spoiled = kartverket_tides.parse_prediction(
        pre.replace(f'value="{first}"', 'value="999900"', 1).encode(), tab.replace(f'value="{high}"', 'value="999900"', 1).encode(), 60.39, 5.31
    )
    assert all(abs(height) < 20 for _, height in spoiled.heights) and all(abs(height) < 20 for _, _, height in spoiled.extremes)
