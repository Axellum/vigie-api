"""The tide computed from EOT20 (``app/services/tides.py``, ``GET /v1/tides``, ``GET /v1/tides/coast``; ADR 0015).

The prediction is checked against pyTMD's own (``tests/fixtures/tides/pytmd-reference.json``); the rest is arithmetic on curves worked
out by hand. Nothing here reads the network: the tide is computed from the files of ``app/data``.
"""

from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import clock
from app.attribution import CREDITS, TIDES_CALIBRATED, credit_text
from app.main import app
from app.services import tides
from app.services.tide_correction import Anomaly, Correction, stations
from app.services.tides import Extreme, NoTideHere, estimated_coefficients, find_extremes, mjd_from_unix

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "tides"
# 2026-10-28 12:00 UTC
NOW = 1793188800


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> TestClient:
    monkeypatch.setattr(clock, "_wall", lambda: float(NOW))
    return TestClient(app)


# ------------------------------------------------------------------------------------------------------------- the model


def test_the_prediction_is_pytmds_within_five_millimetres() -> None:
    reference = json.loads((FIXTURES / "pytmd-reference.json").read_text(encoding="utf-8"))
    model = tides.model()
    for series in reference["series"]:
        cell = model.nearest_cell(series["cell_lat"], series["cell_lon"])
        assert (round(cell.lat, 6), round(cell.lon, 6)) == (series["cell_lat"], series["cell_lon"])
        times = mjd_from_unix(series["start_utc"]) + np.arange(len(series["heights_mm"])) * reference["step_s"] / 86400.0
        ours = model.heights(cell.constants, times) * 1000.0
        assert np.abs(ours - np.array(series["heights_mm"])).max() < 5.0, series["name"]


def test_several_cells_at_once_give_the_same_heights_as_one_by_one() -> None:
    model = tides.model()
    times = mjd_from_unix(NOW) + np.arange(0, 1, 1 / 48)
    cells = [model.nearest_cell(48.38, -4.5), model.nearest_cell(43.48, -1.56)]
    together = model.heights(np.stack([cell.constants for cell in cells]), times)
    for row, cell in zip(together, cells, strict=True):
        assert np.allclose(row, model.heights(cell.constants, times))


def test_within_shared_oscillations_a_set_of_times_is_worked_out_once_then_forgotten(monkeypatch: pytest.MonkeyPatch) -> None:
    """An overview asks the same times for every spot: within the block they are worked out once (read-only), after it again."""
    model = tides.model()
    worked: list[int] = []
    inner = tides.TideModel._oscillations

    def counted(self: tides.TideModel, mjd: np.ndarray) -> np.ndarray:
        worked.append(len(mjd))
        return inner(self, mjd)

    monkeypatch.setattr(tides.TideModel, "_oscillations", counted)
    times = mjd_from_unix(NOW) + np.arange(0, 2, tides.MINUTE)
    alone = model.oscillations(times)
    brest, biarritz = model.nearest_cell(48.38, -4.5), model.nearest_cell(43.48, -1.56)
    with tides.shared_oscillations():
        first = model.oscillations(times)
        again = model.oscillations(times.copy())  # the same times, another array
        shorter = model.oscillations(times[:-1])
        heights = [model.heights(cell.constants, times) for cell in (brest, biarritz)]
    after = model.oscillations(times)
    assert worked == [len(times), len(times), len(times) - 1, len(times)]  # alone, first, shorter, after: "again" and the heights reuse
    assert again is first and np.array_equal(first, alone) and np.array_equal(shorter, alone[:-1])
    assert not first.flags.writeable and after.flags.writeable  # what is shared cannot be changed by one of the spots
    for row, cell in zip(heights, (brest, biarritz), strict=True):
        assert np.array_equal(row, model.heights(cell.constants, times))


def test_the_nearest_cell_is_within_the_radius_or_there_is_none() -> None:
    model = tides.model()
    brest = model.nearest_cell(48.3829, -4.4950)
    assert brest.distance_km < 2 and abs(brest.constants[model.constituents.index("m2")]) > 1.5  # Brest: M2 about 2 m
    with pytest.raises(NoTideHere):
        model.nearest_cell(48.85, 2.35)  # Paris
    tromso = model.nearest_cell(69.65, 18.96)  # Tromso: covered by FES2022b (up to 80 N)
    assert tromso.distance_km < 10
    with pytest.raises(NoTideHere):
        model.nearest_cell(85.0, 0.0)  # Arctic pole beyond 80 N


def test_a_cell_across_the_antimeridian_is_found() -> None:
    model = tides.model()
    east, west = model.nearest_cell(-16.8, 179.99), model.nearest_cell(-16.8, -179.99)  # Vanua Levu, Fiji
    assert east.distance_km < 10 and west.distance_km < 10
    assert abs(east.lat - west.lat) < 0.05 and abs(east.lon) > 179.9 and abs(west.lon) > 179.9


def test_no_cell_keeps_an_artefact_of_the_model() -> None:
    model = tides.model()
    constants = model.constants_at(np.arange(len(model.keys)))
    assert np.isfinite(constants).all()
    for name in ("s1", "t2"):  # constituents of a few centimetres in the sea: an amplitude beyond is the grid's, not the sea's
        assert np.abs(constants[:, model.constituents.index(name)]).max() <= 0.20
    # The largest M2 of the grid, 13.7 m, is in the delta of the Colorado (31.8 N, 114.8 W); the Bay of Fundy peaks at 10.7 m. In a basin closed to the sea it is the grid's: tests/test_tides_bundles.py holds
    # the places (Vannes against Port-Navalo, the Rance against Saint-Malo) and the rule that drops those cells.


# ------------------------------------------------------------------------------------------------------- extremes, coefficient


def _curve(step_minutes: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    times = np.arange(0.0, 2.0, step_minutes / 1440.0)
    return times, 2.0 * np.cos(2 * np.pi * (times - 0.25) / 0.5)  # high waters at 0.25, 0.75, 1.25 and 1.75 days


def test_the_extremes_of_a_sinusoid_alternate_at_the_right_times() -> None:
    times, heights = _curve(10.0)  # coarse on purpose: the parabola puts each extreme back on the curve
    extremes = find_extremes(times, heights)
    assert [extreme.kind for extreme in extremes] == ["high", "low"] * 3 + ["high"]
    highs = [extreme for extreme in extremes if extreme.kind == "high"]
    assert [round(extreme.mjd * 1440) for extreme in highs] == [360, 1080, 1800, 2520]
    assert all(abs(extreme.height_m - 2.0) < 1e-3 for extreme in highs)


def test_a_ripple_is_not_a_tide() -> None:
    times, heights = _curve()
    ripple = 0.006 * np.sin(2 * np.pi * times / (40 / 1440.0)) * (np.abs(times - 0.25) < 0.04)
    extremes = find_extremes(times, heights + ripple)
    assert [extreme.kind for extreme in extremes] == ["high", "low"] * 3 + ["high"]
    assert abs(extremes[0].height_m - 2.0) < 0.01


def test_an_extreme_between_two_samples_is_put_back_on_the_curve() -> None:
    # 10-minute samples, and high and low waters that fall 3 minutes after one: the parabola gives their minute and their height.
    minutes = np.arange(0.0, 2880.0, 10.0)
    extremes = find_extremes(minutes / 1440.0, 2.0 * np.cos(2 * np.pi * (minutes - 363.0) / 720.0))
    assert [extreme.mjd * 1440 for extreme in extremes] == pytest.approx([363.0 + 360.0 * n for n in range(7)], abs=0.05)
    # The sample itself is 0.7 mm under the high water.
    assert [abs(extreme.height_m) for extreme in extremes] == pytest.approx([2.0] * 7, abs=1e-5)


@pytest.mark.parametrize("side", [1.0, -1.0], ids=["the second", "the first"])
@pytest.mark.parametrize("sign", [1.0, -1.0], ids=["high", "low"])
def test_of_two_waters_a_ripple_apart_the_most_extreme_is_kept(side: float, sign: float) -> None:
    minutes = np.arange(-600.0, 601.0)
    ripple = 0.009 * np.sin(side * 2 * np.pi * minutes / 20.0) * (np.abs(minutes) < 20)
    heights = sign * (2.0 * np.cos(2 * np.pi * minutes / 720.0) + ripple)
    every = find_extremes(minutes / 1440.0, heights, 0.0)
    assert len(every) == 5  # two waters 1 cm apart, with a dip between them, and the two real tides around
    extremes = find_extremes(minutes / 1440.0, heights)
    assert [extreme.kind for extreme in extremes] == (["low", "high", "low"] if sign > 0 else ["high", "low", "high"])
    assert abs(extremes[1].height_m) == pytest.approx(np.abs(heights[500:700]).max(), abs=1e-4)
    assert extremes[1].mjd * side > 0


@pytest.mark.parametrize("place", [(48.38, -4.5), (42.0, -9.0)], ids=["a gauge", "a cell of the model"])
def test_the_tide_now_rises_until_the_next_high_water_and_falls_until_the_next_low_one(place: tuple[float, float]) -> None:
    trends = set()
    for hour in range(0, 13, 2):
        now = tides.tides_at(*place, NOW, 0.5, 60, NOW + hour * 3600).now
        assert now.next_high is not None and now.next_low is not None
        assert now.trend == ("rising" if now.next_high.time_utc < now.next_low.time_utc else "falling")
        trends.add(now.trend)
    assert trends == {"rising", "falling"}


@pytest.mark.parametrize("place", [(48.38, -4.5), (42.0, -9.0)], ids=["a gauge", "a cell of the model"])
def test_the_gap_measured_is_added_whatever_gives_the_constants(place: tuple[float, float]) -> None:
    gap = Correction(Anomaly(stations()[0], 1.0, measured_mjd=mjd_from_unix(NOW), anomaly_m=0.40, minutes=60), None)
    plain, corrected = (tides.tides_at(*place, NOW, 0.5, 60, NOW, correction) for correction in (None, gap))
    assert corrected.now.height_m == pytest.approx(plain.now.height_m + 0.40, abs=0.011)
    assert corrected.heights[0].height_m == pytest.approx(plain.heights[0].height_m + 0.40, abs=0.011)


def test_the_estimated_coefficient_is_the_range_over_six_metres_ten() -> None:
    extremes = [Extreme(0.0, "low", -3.0), Extreme(0.26, "high", 3.1), Extreme(0.52, "low", -2.9)]
    [(high, value)] = estimated_coefficients(extremes)
    assert high.kind == "high" and value == round(100 * (3.1 + 2.95) / 6.10)  # 99


# ---------------------------------------------------------------------------------------------------------------- the routes


def test_the_tide_at_biarritz(client: TestClient) -> None:
    response = client.get("/v1/tides", params={"lat": 43.4832, "lon": -1.5586, "days": 2, "interval_minutes": 60})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=300"
    body = response.json()
    assert body["model"] in ("FES2022b", "FES2022b + REFMAR") and body["cell"]["distance_km"] <= 30
    assert body["query"]["start_utc"] == NOW // 3600 * 3600
    assert len(body["heights"]) == 2 * 24 + 1
    kinds = [extreme["kind"] for extreme in body["extremes"]]
    assert len(kinds) >= 6 and all(a != b for a, b in zip(kinds, kinds[1:], strict=False))
    assert all(extreme["range_m"] is not None for extreme in body["extremes"])
    first, second = body["extremes"][:2]
    assert second["range_m"] == pytest.approx(abs(second["height_m"] - first["height_m"]), abs=0.011)
    now = body["now"]
    assert now["trend"] in ("rising", "falling") and now["next_high"]["time_utc"] > NOW and now["next_low"]["time_utc"] > NOW
    assert all(20 <= item["value"] <= 120 for item in body["coefficients_estimated"]) and body["coefficients_estimated"]
    assert CREDITS["fes2022b"].text in body["attribution"]
    assert "not for navigation" in body["disclaimer"].lower() and "bay" in body["limits"]
    assert {"heights", "extremes", "now", "coefficients_estimated", "correction"}.issubset(set(body["derived"]))
    assert body["coefficient_method"] == {"formula": body["coefficient_method"]["formula"], "unit_m": 6.10, "place": "Brest", "tide": "model"}
    assert "SHOM" in body["coefficient_note"] and "ADR 0018" in body["coefficient_note"]


def test_the_heights_rise_towards_the_next_high_water(client: TestClient) -> None:
    body = client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "days": 1, "interval_minutes": 10}).json()
    heights = {item["time_utc"]: item["height_m"] for item in body["heights"]}
    for extreme in body["extremes"]:
        nearest = min(heights, key=lambda moment: abs(moment - extreme["time_utc"]))
        assert abs(heights[nearest] - extreme["height_m"]) < 0.1


def test_a_start_and_its_errors(client: TestClient) -> None:
    expected = int(datetime(2030, 6, 1, 6, 30, tzinfo=timezone.utc).timestamp())
    body = client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "start": "2030-06-01T06:30", "days": 1}).json()
    assert body["query"]["start_utc"] == expected
    with_offset = client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "start": "2030-06-01T08:30+02:00"}).json()
    assert with_offset["query"]["start_utc"] == expected
    assert client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "start": "June 1st"}).status_code == 422
    assert client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "start": "2050-01-01"}).status_code == 422
    assert client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "days": 8}).status_code == 422
    assert client.get("/v1/tides", params={"lat": 48.38, "lon": -4.5, "interval_minutes": 7}).status_code == 422


def test_no_tide_inland(client: TestClient) -> None:
    response = client.get("/v1/tides", params={"lat": 48.85, "lon": 2.35})
    assert response.status_code == 404 and "within 30 km" in response.json()["detail"]


def test_the_tide_along_a_coast(client: TestClient) -> None:
    response = client.get("/v1/tides/coast", params={"bbox": "-5,43,0,48.5", "limit": 50})
    assert response.status_code == 200
    body = response.json()
    assert body["type"] == "FeatureCollection" and 0 < body["metadata"]["count"] <= 50
    for feature in body["features"]:
        lon, lat = feature["geometry"]["coordinates"]
        assert -5 <= lon <= 0 and 43 <= lat <= 48.5
        properties = feature["properties"]
        assert properties["trend"] in ("rising", "falling")
        assert properties["next_high"]["time_utc"] > NOW and properties["next_high"]["range_m"] is not None
    assert body["metadata"]["attribution"] == credit_text(*TIDES_CALIBRATED) and body["metadata"]["model"] == "FES2022b + REFMAR"


@pytest.mark.parametrize(
    ("bbox", "gauges"),
    [("-5,48,-4,48.6", True), ("-3,48.4,-1.4,49", True), ("-1.8,45.6,-0.9,46.4", True), ("-61.3,14.3,-60.7,14.9", False)],
)
def test_the_coast_and_the_point_tell_the_same_tide(client: TestClient, bbox: str, gauges: bool) -> None:
    """The map of the coast and ``GET /v1/tides`` at each of its points: the same height now and the same next high and low waters. Near a
    REFMAR gauge the point had the gauge's tide and the map the model's, up to a metre apart. Away from the gauges the point is
    interpolated between cells and the map is not: 2 cm."""
    body = client.get("/v1/tides/coast", params={"bbox": bbox, "limit": 1000}).json()
    covered = 0
    for feature in body["features"][:60]:
        there = feature["properties"]
        answer = tides.tides_at(there["lat"], there["lon"], NOW, 1, 60, body["metadata"]["generated_utc"])
        covered += "REFMAR" in answer.model
        place = (there["lat"], there["lon"])
        assert there["height_m"] == pytest.approx(answer.now.height_m, abs=0.021), place
        for name in ("next_high", "next_low"):
            of_point = getattr(answer.now, name)
            assert there[name]["time_utc"] == pytest.approx(of_point.time_utc, abs=120), (place, name)
            assert there[name]["height_m"] == pytest.approx(of_point.height_m, abs=0.021), (place, name)
    assert (covered > 0) is gauges and ("REFMAR" in body["metadata"]["model"]) is gauges


def test_the_coast_across_the_antimeridian_and_a_bad_box(client: TestClient) -> None:
    body = client.get("/v1/tides/coast", params={"bbox": "178,-20,-178,-15"}).json()
    assert body["features"] and all(abs(feature["geometry"]["coordinates"][0]) >= 178 for feature in body["features"])
    assert client.get("/v1/tides/coast", params={"bbox": "1,2,3"}).status_code == 422


def test_the_coast_is_thinned_to_the_limit(client: TestClient) -> None:
    body = client.get("/v1/tides/coast", params={"bbox": "-180,-66,180,66", "limit": 200}).json()
    assert body["metadata"]["count"] <= 200 and body["metadata"]["spacing_deg"] > 1


def test_the_tide_files_are_small_enough_for_the_image() -> None:
    sizes = sum(path.stat().st_size for path in (tides.CONSTANTS_FILE, tides.ARGUMENTS_FILE, tides.HARMONICS_FILE))
    assert sizes < 10_000_000
    assert math.isclose(tides.model().step_deg, 1.0 / 30.0)


def test_the_fes2022b_credit_carries_what_the_aviso_licence_asks_of_an_adapted_extract() -> None:
    """AVISO License Agreement (Issue 20): the credit, a link to the licence and the mention of the changes."""
    text = CREDITS["fes2022b"].text
    assert "doi.org/10.24400/527896/A01-2024.004" in text
    assert "https://www.aviso.altimetry.fr/fileadmin/documents/data/License_Aviso.pdf" in text
    assert "adapted by Vigie (cells and constituents selected or resampled, constants rounded)" in text
    assert text.endswith("Not for navigation")
