"""The collector of the forecasts nobody archives (tools/collect_served_forecasts.py), without the network."""

from __future__ import annotations

import gzip
import json
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import collect_served_forecasts as csf  # noqa: E402

CATALOGUE = """ID    ICAO NAME                 LAT    LON     ELEV
----- ---- -------------------- -----  ------- -----
07157 LFPG PARIS CH.D.GAULLE     49.01    2.32   108
01001 ENJA JAN MAYEN             70.56   -8.40    10
07999 ---- SOMEWHERE             45.30    5.30   250
74486 KJFK NEW YORK JOHN F.K.    40.39  -73.47     4
"""


def airport(key: str) -> dict:
    return {"key": key, "name": key, "group": "WORLD", "region": "x", "lat": 40.64, "lon": -73.78, "alt": 4.0,
            "tz": "UTC", "source": "iem"}  # fmt: skip


def station(key: str, lat: float, lon: float, alt: float) -> dict:
    return {"key": key, "name": key, "group": "FR", "region": "x", "lat": lat, "lon": lon, "alt": alt,
            "tz": "Europe/Paris", "source": "mf"}  # fmt: skip


def test_degrees_minutes() -> None:
    assert csf.degrees_minutes("49.01") == pytest.approx(49 + 1 / 60)
    assert csf.degrees_minutes("-8.40") == pytest.approx(-(8 + 40 / 60))
    assert csf.degrees_minutes("2.32") == pytest.approx(2 + 32 / 60)


def test_catalogue_is_read_by_its_columns() -> None:
    stations = csf.read_mosmix_catalogue(CATALOGUE)
    assert [s["id"] for s in stations] == ["07157", "01001", "07999", "74486"]
    assert stations[0]["icao"] == "LFPG" and stations[2]["icao"] == ""
    assert stations[0]["alt"] == 108.0


def test_mosmix_station_by_icao_then_by_distance() -> None:
    stations = csf.read_mosmix_catalogue(CATALOGUE)
    assert csf.mosmix_station(airport("JFK"), stations) == "74486"  # three letters of the IEM become KJFK
    assert csf.mosmix_station(airport("LFPG"), stations) == "07157"
    assert csf.mosmix_station(airport("ZZZZ"), stations) == ""
    # 45 deg 30 min, 5 deg 30 min: a station 1 km away and 30 m higher takes it; 200 m higher or 10 km away does not.
    assert csf.mosmix_station(station("a", 45.5, 5.513, 280.0), stations) == "07999"
    assert csf.mosmix_station(station("b", 45.5, 5.5, 450.0), stations) == ""
    assert csf.mosmix_station(station("c", 45.59, 5.5, 250.0), stations) == ""


def test_served_points_keep_every_airport_and_a_sample_of_stations() -> None:
    bench = [airport("JFK"), airport("LFPG")] + [station(f"{i:08d}", 45.0, 5.0, 100.0) for i in range(10)]
    chosen = csf.served_points(bench, csf.read_mosmix_catalogue(CATALOGUE), mf_stations=3)
    assert [p["key"] for p in chosen[:2]] == ["JFK", "LFPG"]
    assert len(chosen) == 5
    stations = [p["key"] for p in chosen[2:]]
    assert stations == sorted(stations, key=csf.spread_order)
    assert all("mosmix" in p for p in chosen)


def test_requests() -> None:
    point = {**airport("JFK"), "mosmix": "74486"}
    asked = csf.requests_of(point, "http://127.0.0.1:8082/")
    assert asked["vigie"] == "http://127.0.0.1:8082/v1/point?lat=40.6400&lon=-73.7800&compact=false&max_hazards=1"
    assert "elevation" not in asked["vigie"]
    assert asked["metno"].endswith("?lat=40.6400&lon=-73.7800&altitude=4")
    assert asked["mosmix"].endswith("/74486/kml/MOSMIX_L_LATEST_74486.kmz")
    assert csf.requests_of({**point, "mosmix": ""}, "x")["mosmix"] is None


VIGIE_BODY = json.dumps({"hourly": [{"time_utc": 0}], "daily": [{"date": "2026-12-22"}]}).encode()
METNO_BODY = json.dumps({"properties": {"timeseries": [{"time": "2026-12-22T00:00:00Z"}]}}).encode()
KMZ_BODY = b"PK\x03\x04kmz"


def fake_fetch(failing: set[str]):
    def fetch(url: str) -> bytes:
        if any(word in url for word in failing):
            raise urllib.error.HTTPError(url, 503, "busy", None, None)  # type: ignore[arg-type]
        if "/v1/point" in url:
            return VIGIE_BODY
        if "met.no" in url:
            return METNO_BODY
        return KMZ_BODY

    return fetch


def test_collect_writes_one_folder_per_run(tmp_path: Path) -> None:
    points = [{**airport("JFK"), "mosmix": "74486"}, {**station("01089001", 45.9, 5.3, 250.0), "mosmix": ""}]
    now = datetime(2026, 12, 22, 6, 10, tzinfo=timezone.utc)
    summary = csf.collect(
        points, tmp_path, "http://api", fake_fetch(set()), now, sleep=lambda s: None, log=lambda m: None
    )
    run = tmp_path / "2026-12-22" / "06Z"
    assert json.loads(gzip.decompress((run / "vigie" / "JFK.json.gz").read_bytes())) == json.loads(VIGIE_BODY)
    assert (run / "metno" / "01089001.json.gz").exists()
    assert (run / "mosmix" / "JFK.kmz").read_bytes() == KMZ_BODY
    assert not (run / "mosmix" / "01089001.kmz").exists()
    assert summary["counts"]["mosmix"] == {"asked": 1, "ok": 1, "failed": 0}
    assert json.loads((run / "run.json").read_text(encoding="utf-8"))["points"] == 2
    assert csf.healthy(summary)
    assert not list(tmp_path.rglob("*.part"))


def test_a_source_that_fails_is_retried_then_counted(tmp_path: Path) -> None:
    waits: list[float] = []
    points = [{**airport("JFK"), "mosmix": "74486"}]
    summary = csf.collect(
        points, tmp_path, "http://api", fake_fetch({"met.no"}), sleep=waits.append, log=lambda m: None
    )
    assert summary["counts"]["metno"] == {"asked": 1, "ok": 0, "failed": 1}
    assert summary["failures"] == [{"key": "JFK", "source": "metno", "reason": "HTTP 503"}]
    assert waits.count(5.0) == 1 and waits.count(10.0) == 1  # two retries after a 503
    assert not csf.healthy(summary)


def test_a_bad_body_is_not_kept() -> None:
    assert csf.check_body("vigie", b'{"daily": []}') == "no hourly or daily"
    assert csf.check_body("metno", b"<html>") == "not JSON"
    assert csf.check_body("mosmix", b"<html>") == "not a kmz"
    assert csf.check_body("vigie", VIGIE_BODY) == ""


def test_a_client_error_is_not_asked_again() -> None:
    calls: list[str] = []

    def fetch(url: str) -> bytes:
        calls.append(url)
        raise urllib.error.HTTPError(url, 404, "no", None, None)  # type: ignore[arg-type]

    body, reason = csf.fetch_with_retries(fetch, "u", sleep=lambda s: None)
    assert body is None and reason == "HTTP 404" and len(calls) == 1
