"""A wind, a temperature or a pressure no station can measure is left out, in France and in the networks of the other countries."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from app.collectors import eccc_swob, meteoswiss_smn
from app.collectors.meteofrance_obs import parse_latest
from app.collectors.station_networks import kmh

FIXTURES = Path(__file__).parent / "fixtures"
FRANCE = {
    "geo_id_insee": "64024001", "lat": 43.468, "lon": -1.531, "validity_time": "2026-11-21T22:24:00Z",
    "ff": 8.0, "raf10": 12.0, "dd": 280.0, "t": 285.15, "u": 80.0, "pmer": 101320.0, "rr_per": 0.4,
}  # fmt: skip


def one(**changed: Any) -> Any:
    return parse_latest([{**FRANCE, **changed}]).get("64024001")


@pytest.mark.parametrize(
    ("field", "name", "values"),
    [
        ("raf10", "wind_gust_kmh", [1e6, 999.9]),
        ("dd", "wind_from_deg", [-9999.0, 1e6]),
        ("t", "air_temp_c", [1e6, 9999.0, 160.0]),
        ("pmer", "pressure_hpa", [1e7]),
        ("rr_per", "precip_6m_mm", [9999.0, -1.0]),
    ],
)
def test_an_impossible_value_of_a_french_station_is_unknown_and_the_wind_stays(field: str, name: str, values: list[float]) -> None:
    assert getattr(one(), name) is not None
    for value in values:
        read = one(**{field: value})
        assert getattr(read, name) is None and read.wind_speed_kmh == 28.8


def test_a_french_station_with_an_impossible_wind_is_left_out() -> None:
    assert one(ff=1e6) is None and one(ff=999.9) is None
    assert one(ff=80.0).wind_speed_kmh == 288.0  # a hurricane is kept


def test_every_foreign_network_holds_its_wind_to_the_same() -> None:
    assert kmh(9999.0) is None and kmh(9999.0, 3.6) is None and kmh(130.0, 3.6) is None
    assert (kmh(408.0), kmh(113.0, 3.6), kmh(0.0)) == (408.0, 406.8, 0.0)


def damaged(value: Any, names: tuple[str, ...], number: float) -> Any:
    """The answer with every number under one of ``names`` replaced."""
    if isinstance(value, dict):
        return {k: number if k in names and isinstance(v, (int, float)) else damaged(v, names, number) for k, v in value.items()}
    return [damaged(v, names, number) for v in value] if isinstance(value, list) else value


def test_the_recorded_answer_of_canada_with_an_impossible_wind() -> None:
    payload = json.loads(next((FIXTURES / "eccc_swob").glob("*.json")).read_text(encoding="utf-8"))
    assert eccc_swob.parse_records(payload)
    assert eccc_swob.parse_records(damaged(payload, (eccc_swob.SPEED,), 9999.0)) == {}
    gusts = eccc_swob.parse_records(damaged(payload, (eccc_swob.GUST,), 9999.0))
    assert gusts and all(r.wind_gust_kmh is None for r in gusts.values())


def test_the_recorded_answer_of_switzerland_with_an_impossible_air() -> None:
    folder = FIXTURES / "meteoswiss_smn"
    places = meteoswiss_smn.parse_stations(meteoswiss_smn._text((folder / "stations.csv").read_bytes()))
    head, *rows = meteoswiss_smn._text((folder / "current.csv").read_bytes()).splitlines()

    def read(column: str, value: str) -> Any:
        at = head.split(";").index(column)
        cells = [row.split(";") for row in rows if row]
        return meteoswiss_smn.parse_current("\n".join([head, *(";".join([*c[:at], value, *c[at + 1 :]]) for c in cells)]), places)

    for value in ("9999", "-9999"):
        assert all(r.air_temp_c is None for r in read("tre200s0", value).values())
        assert all(r.pressure_hpa is None for r in read("pp0qffs0", value).values())
        assert read("fu3010z0", value) == {}
    assert read("tre200s0", "-12.3") and all(r.air_temp_c == -12.3 for r in read("tre200s0", "-12.3").values())
