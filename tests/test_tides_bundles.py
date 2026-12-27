"""The data of the tide bundles (ADR 0105, "Corrections of 21/12"): not the formula, the places and the numbers it gives there.

``tests/test_tides.py`` holds the formula to pyTMD's. These tests hold what the bundled files say at places where the answer is known:
the high and low waters read on REFMAR, the neighbouring port, the basin next to the open sea. Nothing here reads the network.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Optional

import numpy as np
import pytest

from app.services import tides
from app.services.geodesy import haversine_km
from app.services.tides import mjd_from_unix
from tools import build_refmar_harmonics as tool

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "tides"
# 2026-12-21 00:00 UTC, three days, and a "now" within them.
START = 1797811200
NOW = 1797854400

CANCALE = (48.6711, -1.8507)
SAINT_MALO = (48.6481, -2.0262)
VANNES = (47.6514, -2.7575)
PORT_NAVALO = (47.548, -2.918)
LYVET = (48.4894, -2.0026)
KEROU = (47.7678, -3.5635)  # the beach of Le Kerou, open coast, 2.4 km from the gauge of the Laita at Le Pouldu
POULDU_PORT = (47.7711, -3.5317)  # the port of the Laita, at the gauge


def _extremes(place: tuple[float, float], days: float = 3.0) -> tides.TidesResponse:
    return tides.tides_at(place[0], place[1], START, days, 60, NOW)


def _range(answer: tides.TidesResponse) -> float:
    heights = [extreme.height_m for extreme in answer.extremes]
    return max(heights) - min(heights)


def _lows(answer: tides.TidesResponse) -> list[tides.Extreme]:
    return [extreme for extreme in answer.extremes if extreme.kind == "low"]


# ----------------------------------------------------------------------------------------------------------------- the gauges


def test_cancale_has_the_low_water_of_saint_malo_not_that_of_a_gauge_that_dries_out() -> None:
    cancale, saint_malo = _lows(_extremes(CANCALE)), _lows(_extremes(SAINT_MALO))
    assert len(cancale) == len(saint_malo) >= 5
    for here, there in zip(cancale, saint_malo, strict=True):
        assert abs(here.time_utc - there.time_utc) <= 15 * 60
        assert abs(here.height_m - there.height_m) <= 0.30


def test_the_gauges_of_cancale_le_pouldu_and_mimizan_are_not_bundled() -> None:
    ids = {station.station_id for station in tides.harmonic_stations()}
    assert not {"6438", "165", "6144"} & ids  # Cancale, Le Pouldu, Mimizan
    assert tides.harmonic_station_for(*CANCALE).station_id == "410"  # Saint-Malo, 13 km away on the same sea


def test_an_open_coast_place_near_le_pouldu_does_not_take_the_gauge_of_the_laita() -> None:
    assert tides.harmonic_station_for(*KEROU) is None
    answer = _extremes(KEROU)
    assert answer.model == "FES2022b"
    port = _extremes(POULDU_PORT)
    # What the Laita gauge gave there: low waters held at -0.75 m, a range of 2.5 m for the 3.8 m of the sea.
    assert _range(port) > 3.3 and _range(answer) > 3.3


def test_every_gauge_of_an_estuary_or_a_river_applies_within_a_river_mouth_only() -> None:
    bundle = json.loads(gzip.decompress(tides.HARMONICS_FILE.read_bytes()).decode("utf-8"))
    narrowed = [item for item in bundle["stations"].values() if item["confinement"] != "open_coast" and item["source"] == "s1"]
    assert len(narrowed) >= 10
    assert all(item["radius_km"] <= tool.ESTUARY_GAUGE_RADIUS_KM for item in narrowed), [i["name"] for i in narrowed if i["radius_km"] > 1]


def test_the_bundled_gauges_pass_their_own_review() -> None:
    bundle = json.loads(gzip.decompress(tides.HARMONICS_FILE.read_bytes()).decode("utf-8"))
    model = tides.model()
    for sid, item in bundle["stations"].items():
        keep, radius, reason = tool.review_station(item, model)
        assert keep and radius == item["radius_km"], (sid, item["name"], reason)


def _station(sid: str) -> dict:
    bundle = json.loads(gzip.decompress(tides.HARMONICS_FILE.read_bytes()).decode("utf-8"))
    return json.loads(json.dumps(bundle["stations"][sid]))


def test_the_review_drops_a_gauge_whose_low_waters_sit_on_a_floor() -> None:
    """A gauge that dries out, rebuilt from Saint-Malo: the low waters of the month are held at one level (the fit of a truncated record)."""
    model = tides.model()
    station = _station("410")
    names = tuple(station["constituents"])
    mjd = 61310.0 + np.arange(0.0, 59.0, 10.0 / 1440.0)
    truncated = np.maximum(model.harmonic_heights(model.constituent_indices(names), np.array([complex(*station["constituents"][n]) for n in names]), mjd), -2.5)
    # Refit the truncated curve on the same constituents (least squares, what the build does).
    osc = model.oscillations(mjd)[:, model.constituent_indices(names)]
    design = np.concatenate([osc.real, -osc.imag], axis=1)
    solution = np.linalg.lstsq(design, truncated, rcond=None)[0]
    station["constituents"] = {n: [float(solution[i]), float(solution[len(names) + i])] for i, n in enumerate(names)}
    keep, _, reason = tool.review_station(station, model)
    assert not keep and "floor" in reason
    assert tool.review_station(_station("410"), model)[0]


def test_the_review_drops_an_open_coast_gauge_whose_range_is_not_the_seas() -> None:
    model = tides.model()
    station = _station("410")
    station["constituents"] = {name: [value * 0.6 for value in pair] for name, pair in station["constituents"].items()}
    keep, _, reason = tool.review_station(station, model)
    assert not keep and "range" in reason


def test_a_record_with_a_flat_floor_is_told_from_a_natural_one() -> None:
    spring_neap = np.linspace(-2.0, -3.5, 60)  # the low waters of a month, from the neaps to the springs: no floor
    assert not tool.has_flat_floor(spring_neap)
    assert tool.has_flat_floor(np.maximum(spring_neap, -2.6))  # held at -2.6 whenever the tide would go lower
    assert not tool.has_flat_floor(np.full(60, -0.1))  # a micro-tidal sea is flat, but nothing is held


def test_a_station_name_is_a_name() -> None:
    assert tides.readable_station_name("CIBOURE_VIGICRUES") == "Ciboure"
    assert tides.readable_station_name("LES_SABLES_D_OLONNE") == "Les Sables d'Olonne"
    assert tides.readable_station_name("SAINT-GILLES-CROIX-DE-VIE") == "Saint-Gilles-Croix-de-Vie"
    assert tides.readable_station_name("LE_HAVRE_HAROPA_RO") == "Le Havre"
    answer = tides.tides_at(43.3892, -1.6627, START, 1.0, 60, NOW)
    assert answer.calibration is not None and answer.calibration.station_name == "Ciboure"


def test_brest_is_served_by_its_own_gauge() -> None:
    answer = _extremes((48.3829, -4.495))
    assert answer.model == "FES2022b + REFMAR"
    assert answer.calibration is not None and answer.calibration.station_id == "3"


# ----------------------------------------------------------------------------------- the times of the gauges, read on REFMAR


@pytest.mark.parametrize("name", ["Brest", "Saint-Malo"])
def test_the_times_of_high_and_low_water_are_those_read_on_refmar(name: str) -> None:
    """Not pyTMD (the formula) but the sea: the extremes read on the records of REFMAR a few days before, every one of them."""
    reference = json.loads((FIXTURES / "refmar-extremes-2026-12.json").read_text(encoding="utf-8"))["stations"][name]
    start = reference["extremes"][0][0] - 3 * 3600
    answer = tides.tides_at(reference["lat"], reference["lon"], start, 6.0, 60, start)
    gaps = []
    for time_utc, kind, _height in reference["extremes"]:
        nearest = min((e for e in answer.extremes if e.kind == kind), key=lambda e: abs(e.time_utc - time_utc))
        gaps.append((nearest.time_utc - time_utc) / 60.0)
    assert len(gaps) >= 20
    assert float(np.median(np.abs(gaps))) <= 10.0
    assert float(np.percentile(np.abs(gaps), 90)) <= 25.0
    # A sign error on the phases would put every gap on the same side by hours, never within ten minutes.


# ---------------------------------------------------------------------------------------------- the model between two cells


def _cells_within(lat: float, lon: float, km: float) -> list[tuple[float, int]]:
    model = tides.model()
    found = []
    row0, col0 = round((lat + 90.0) * 30.0), round((lon % 360.0) * 30.0)
    for row in range(row0 - 30, row0 + 31):
        for col in range(col0 - 40, col0 + 41):
            position = int(np.searchsorted(model.keys, row * model.columns + col))
            if position < len(model.keys) and model.keys[position] == row * model.columns + col:
                cell_lat, cell_lon = model.cell_position(int(model.keys[position]))
                distance = haversine_km(lat, lon, cell_lat, cell_lon)
                if distance <= km:
                    found.append((distance, position))
    return sorted(found)


def test_between_cells_the_constants_are_interpolated_and_the_nearer_cell_weighs_more() -> None:
    model = tides.model()
    lat, lon = 48.64, -1.51  # the bay of Mont-Saint-Michel: six cells within 5 km, from 3 to 5 m of M2
    cells = _cells_within(lat, lon, tides.IDW_RADIUS_KM)[: tides.IDW_MAX_CELLS]
    assert len(cells) >= 3
    m2 = model.constituents.index("m2")
    values = np.array([model.constants_at(position)[m2] for _, position in cells])
    blended = model.nearest_cells_idw(lat, lon).constants[m2]
    nearest, farthest = values[0], values[-1]
    assert abs(nearest - farthest) > 0.02  # the cells differ, or the test says nothing
    assert abs(blended - nearest) > 1e-6  # interpolated, not the nearest cell's
    # ADR 0105: the weight of a cell is 1 / max(distance, 0.25 km) squared, so the nearer cell weighs more.
    weights = np.array([1.0 / max(distance, 0.25) ** 2 for distance, _ in cells])
    assert abs(blended - np.sum(weights * values) / weights.sum()) < 1e-6
    assert abs(blended - nearest) < abs(blended - farthest)


# ------------------------------------------------------------------------------------------- the basins closed to the open sea


def _month_range(place: tuple[float, float]) -> float:
    """The range of the tide at a place over a lunar month (springs and neaps), whatever the day it starts."""
    mjd = 61310.0 + np.arange(0.0, 29.5, 10.0 / 1440.0)
    heights, _cell, _station = tides.heights_at_point(tides.model(), place[0], place[1], mjd)
    return float(np.ptp(heights))


def test_vannes_in_the_gulf_does_not_amplify_the_tide_of_port_navalo_at_its_mouth() -> None:
    """Not the range of three given days (it falls on one side or the other of Port-Navalo's with the start day), but M2 and the
    month: FES2022b gave 3.0 m of M2 in the gulf for 1.63 m at the mouth, and 7.1 m of range over three days."""
    model = tides.model()
    m2 = model.constituents.index("m2")
    inside = abs(model.nearest_cells_idw(*VANNES).constants[m2])
    mouth = abs(model.nearest_cells_idw(*PORT_NAVALO).constants[m2])
    assert inside <= 1.05 * mouth
    assert _month_range(VANNES) <= 1.05 * _month_range(PORT_NAVALO)
    assert _range(_extremes(VANNES)) < 4.6  # three days: 4.31 m; the old model gave 4.0 m


def test_the_oceanic_coast_near_mimizan_has_the_range_of_the_coast_around_it() -> None:
    """The gauge of Mimizan sits in the Courant: it gave a range of 0.75 and a low water of -0.99 m (-1.52 m at sea) to 11 places,
    three surf spots of the open coast among them. The spots now take the sea model, and the range of the coast agrees along it."""
    coast = (_month_range((43.3953, -1.6817)) + _month_range((44.62, -1.26))) / 2.0  # Socoa and Cap Ferret, the sea on either side
    for spot in ((44.2185, -1.2968), (44.2149, -1.2977), (44.2053, -1.2993)):  # Plage Nord, La Garluche, Plage Sud
        assert tides.harmonic_station_for(*spot) is None
        assert abs(_month_range(spot) / coast - 1.0) <= 0.05
        assert min(h.height_m for h in _extremes(spot, days=1.0).heights) < -1.3


def test_the_rance_does_not_amplify_the_tide_of_saint_malo() -> None:
    assert _range(_extremes(LYVET)) < 1.15 * _range(_extremes(SAINT_MALO))  # FES2022b alone: 13.85 m for 9.3 m


def test_no_cell_of_the_closed_basins_is_kept_with_its_amplified_tide() -> None:
    model = tides.model()
    m2 = model.constituents.index("m2")
    gulf = _cells_within(47.6, -2.8, 12.0) + _cells_within(47.55, -2.9, 12.0)
    assert gulf and max(abs(model.constants_at(position)[m2]) for _, position in gulf) < 2.3  # the gulf's cells gave 3.0 m
    rance = _cells_within(48.567, -2.0, 12.0)
    assert rance and max(abs(model.constants_at(position)[m2]) for _, position in rance) < 4.2  # the cell of the Rance gave 5.82 m


def test_the_rule_of_the_closed_basin_cuts_the_gulf_and_keeps_the_funnel(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "BASIN_BOX", (-90.0, 90.0, -180.0, 180.0))  # the grid here is a toy one, anywhere
    lat = np.linspace(46.0, 49.0, 120)
    valid = np.zeros((120, 400), dtype=bool)
    valid[:, :250] = True  # the open sea, land to the east of column 249
    valid[58:62, 250:270] = True  # a gulf: a channel four cells wide, twenty long, into the land
    amplitude = np.zeros((120, 400))
    amplitude[:, :250] = 1.6
    amplitude[58:62, 260:270] = 3.0  # inside, twice the sea beside it
    amplitude[58:62, 250:260] = 2.1  # the ramp from its mouth: 1.3 times the sea
    amplitude[0:20, 240:250] = 1.9  # a coast where the tide is 1.2 times that of the sea beside it: real, stays
    basin = tool.closed_basin_cells(amplitude, valid, lat)
    assert basin[58:62, 260:270].all()  # beyond the factor: dropped
    assert basin[58:62, 257:260].all()  # the ramp next to them, 1.3 times the sea: dropped with them (three cells)
    assert not basin[58:62, 250:257].any()  # the rest of the ramp stays
    assert not basin[0:20, :].any()  # ...the coast of 1.2 and the open sea are not
    assert not basin[:, :245].any()


# ------------------------------------------------------------------------ a gauge across a cape or an island (ADR 0105, 2026-12-27)


@pytest.mark.parametrize(
    ("place", "before", "after"),
    [
        ((48.087, -4.492), "AUDIERNE", None),  # Pors Lanvers, bay of Douarnenez: Audierne is across Cap Sizun, 8 km away
        ((45.731, -1.240), "PONT_SEUDRE_VIGICRUES", None),  # La Bouverie, ocean side of La Tremblade: the gauge is inside the Seudre
        ((45.841, -1.250), "PONT_SEUDRE_VIGICRUES", "LA_COTINIERE_VIGICRUES"),  # ocean side of Oleron: the next gauge is on that coast
        ((45.891, -1.196), "LA_COTINIERE_VIGICRUES", "PONT_SEUDRE_VIGICRUES"),  # inner side of Oleron: the other way round
        ((48.013, -4.536), "AUDIERNE", "AUDIERNE"),  # its own bay keeps its gauge
        ((48.36, -4.55), "BREST", "BREST"),
        (CANCALE, "SAINT-MALO", "SAINT-MALO"),
    ],
)
def test_a_gauge_does_not_apply_in_another_water(
    place: tuple[float, float], before: str, after: Optional[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    served = tides.harmonic_station_for(*place)
    assert (served and served.name) == after
    monkeypatch.setattr(tides, "OTHER_WATER_SHARE", math.inf)  # the distance alone, as it was
    nearest = tides.harmonic_station_for(*place)
    assert nearest is not None and nearest.name == before


def test_the_model_is_closer_than_a_gauge_of_another_water() -> None:
    """What the limit rests on: one gauge taken for the tide of another within 45 km, against the model there. Past the limit the model is
    closer, but between Brest and Le Conquet, where the model is not as good."""
    model = tides.model()
    moments = mjd_from_unix(1_798_372_800) + np.arange(0, 30 * 24 * 3) / 72.0
    gauges = [g for g in tides.harmonic_stations() if g.radius_km >= 2.0]

    def centred(heights: np.ndarray) -> np.ndarray:
        return heights - heights.mean()

    sea = {g.name: centred(model.harmonic_heights(model.constituent_indices(g.constituents), g.constants, moments)) for g in gauges}
    of_model = {g.name: centred(model.heights(model.nearest_cells_idw(g.lat, g.lon).constants, moments)) for g in gauges}
    past, gauge_closer = 0, set()
    for used in gauges:
        for there in gauges:
            if used is there or haversine_km(used.lat, used.lon, there.lat, there.lon) > 45.0:
                continue
            if tides._in_the_water_of(used, model.nearest_cells_idw(there.lat, there.lon).constants):
                continue
            past += 1
            if np.std(sea[used.name] - sea[there.name]) < np.std(of_model[there.name] - sea[there.name]):
                gauge_closer.add((used.name, there.name))
    assert past >= 20
    assert gauge_closer <= {("BREST", "LE_CONQUET"), ("LE_CONQUET", "BREST")}, (past, gauge_closer)
