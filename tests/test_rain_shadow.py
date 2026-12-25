"""The learned rain worked out in shadow (ADR 0113): the calculation against SciPy and scikit-learn, the pilot, and that nobody sees it.

No test touches the network. The reference is one real moment (``tests/fixtures/rain_model``).
"""

from __future__ import annotations

import dataclasses
import io
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors.meteofrance_obs import MeteoFranceObsCollector, parse_ground, parse_latest
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import rain_model as rm
from app.services import rain_shadow as rs
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FRAMES = json.loads((FIXTURES / "meteofrance_radar" / "frames-2026-11-18.json").read_text(encoding="utf-8"))
KEY = "mf-obs-test-token-1234567890=="
EPOCH = int(SimClock.EPOCH) // 1800 * 1800 + 7200  # an image on the half hour, as in the learning


@pytest.fixture(scope="module")
def reference() -> dict[str, np.ndarray]:
    with np.load(FIXTURES / "rain_model" / "reference.npz", allow_pickle=False) as z:
        return {name: z[name] for name in z.files}


def points(reference: dict[str, np.ndarray]) -> rm.Points:
    return rm.Points(*(reference[name] for name in ("station", "lat", "lon", "alt_m")))


def ground(reference: dict[str, np.ndarray], **changed: np.ndarray) -> rm.Ground:
    measured = {field.name: reference[f"ground_{field.name}"].astype(np.float64) for field in dataclasses.fields(rm.Ground)}
    return rm.Ground(**{**measured, "station": reference["ground_station"], **changed})


def inputs(reference: dict[str, np.ndarray], measured: rm.Ground) -> np.ndarray:
    x = rm.inputs(points(reference), reference["radar"], np.ones(len(reference["station"]), bool), measured)
    assert x is not None
    return x


# ------------------------------------------------------------------------------------------------ the calculation


def test_the_inputs_and_the_chances_are_those_of_the_learning(reference: dict[str, np.ndarray]) -> None:
    x = inputs(reference, ground(reference))
    assert x.shape == (265, rm.INPUTS)
    np.testing.assert_array_equal(x[:, : rm.RADAR_INPUTS], reference["radar"])
    np.testing.assert_allclose(x[:, rm.RADAR_INPUTS :], reference["expected_inputs"], atol=1e-5)  # NaN at the same places too
    learned = np.concatenate([reference["radar"], reference["expected_inputs"]], axis=1)
    np.testing.assert_allclose(rm.probabilities(learned), reference["expected_chances"], atol=1e-6)
    # From the measures, the last digit of an input may fall on the other side of a branch: two chances of 1,060 move by 0.0001.
    np.testing.assert_allclose(rm.probabilities(x), reference["expected_chances"], atol=5e-4)
    assert reference["expected_chances"].max() > 0.9 > 0.1 > reference["expected_chances"].min()  # rain and no rain


def test_a_value_nobody_measured_goes_where_the_learning_sent_it(reference: dict[str, np.ndarray]) -> None:
    nothing = np.full(len(reference["ground_station"]), np.nan)
    x = inputs(reference, ground(reference, temp_c=nothing, humidity_pct=nothing, wind_ms=nothing))
    assert np.isnan(x[:, 52:56]).all()
    np.testing.assert_allclose(rm.probabilities(x), reference["expected_without_air"], atol=5e-4)
    assert np.abs(reference["expected_without_air"] - reference["expected_chances"]).max() > 0.1


def test_a_gauge_never_informs_its_own_point(reference: dict[str, np.ndarray]) -> None:
    at = 40
    mine = reference["ground_station"] == reference["station"][at]
    assert mine.sum() == 1
    told = ground(reference)
    wrong = ground(
        reference,
        rain_mm=np.where(mine, 9.0, told.rain_mm),
        temp_c=np.where(mine, 40.0, told.temp_c),
        humidity_pct=np.where(mine, 1.0, told.humidity_pct),
        wind_ms=np.where(mine, 50.0, told.wind_ms),
    )
    before, after = inputs(reference, told), inputs(reference, wrong)
    np.testing.assert_array_equal(after[at], before[at])
    assert (np.nan_to_num(after) != np.nan_to_num(before)).any(axis=1).sum() > 3  # its neighbours, them, heard of it


def test_a_twin_station_less_than_500_m_away_does_not_inform_the_point_either(reference: dict[str, np.ndarray]) -> None:
    told = ground(reference)
    at = 40
    mine = np.flatnonzero(told.station == reference["station"][at])[0]

    def with_twin(rain: float, km: float) -> rm.Ground:
        added = {name: np.append(getattr(told, name), getattr(told, name)[mine]) for name in ("lat", "lon", "alt_m", "temp_c", "humidity_pct", "wind_ms")}
        added["lat"][-1] += km / rm.KM_PER_DEG
        return rm.Ground(station=np.append(told.station, 99), rain_mm=np.column_stack([told.rain_mm, np.full(rm.SLOTS, rain)]), **added)

    around = slice(57, 62)  # the rain around the point; upstream, 3 km away already, the twin is a station as another
    np.testing.assert_array_equal(inputs(reference, with_twin(9.0, 0.3))[at, around], inputs(reference, told)[at, around])
    assert inputs(reference, with_twin(9.0, 0.8))[at, 57] > inputs(reference, told)[at, 57] + 1


def test_a_gauge_the_radar_does_not_see_whole_says_nothing_of_the_radar(reference: dict[str, np.ndarray]) -> None:
    seen = np.arange(len(reference["station"])) % 3 > 0
    wild = np.where(seen[:, None], reference["radar"], reference["radar"] + 5)
    kept = [rm.inputs(points(reference), radar, seen, ground(reference)) for radar in (reference["radar"], wild)]
    assert kept[0] is not None and kept[1] is not None
    np.testing.assert_array_equal(kept[1][seen, 62:65], kept[0][seen, 62:65])  # measured, seen above, and the two compared
    assert (kept[0][:, 63] != inputs(reference, ground(reference))[:, 63]).sum() > 100


def test_nothing_is_worked_out_without_enough_gauges(reference: dict[str, np.ndarray]) -> None:
    rain = reference["ground_rain_mm"].astype(np.float64)
    given = np.flatnonzero(np.isfinite(rain.sum(axis=0)))
    rain[3, given[rm.MIN_GAUGES - 1 :]] = np.nan  # one of the five rains is missing: the half hour is unknown
    x = rm.inputs(points(reference), reference["radar"], np.ones(len(reference["station"]), bool), ground(reference, rain_mm=rain))
    assert x is None


# ------------------------------------------------------------------------------------------------ the stations


def iso(epoch: int) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def package(reference: dict[str, np.ndarray], slot: int, image: int = EPOCH) -> list[dict[str, Any]]:
    """The package of the publication ``slot`` as the portal writes it; no station has an anemometer when the reference has none."""
    back = (image - slot) // 360 - 1

    def given(value: float, plus: float = 0.0) -> Optional[float]:
        return None if np.isnan(value) else float(value) + plus

    rows = []
    for i, number in enumerate(reference["ground_station"].tolist()):
        rows.append(
            {
                "geo_id_insee": f"{number:08d}",
                "validity_time": iso(slot),
                "lat": float(reference["ground_lat"][i]),
                "lon": float(reference["ground_lon"][i]),
                "rr_per": given(reference["ground_rain_mm"][back][i]) if 0 <= back < rm.SLOTS else 0.0,
                "t": given(reference["ground_temp_c"][i], 273.15),
                "u": given(reference["ground_humidity_pct"][i]),
                "ff": given(reference["ground_wind_ms"][i]),
            }
        )
    return rows


def test_every_station_is_read_with_or_without_an_anemometer(reference: dict[str, np.ndarray]) -> None:
    rows = package(reference, EPOCH - 360)
    readings = {r.station: r for r in parse_ground(rows)}
    assert len(readings) == len(rows)
    without_wind = [r for r in rows if r["ff"] is None]
    assert len(without_wind) > 50 and len(parse_latest(rows)) == len(rows) - len(without_wind)  # what the API shows did not change
    assert np.isnan(readings[int(without_wind[0]["geo_id_insee"])].wind_ms)

    odd = {**rows[0], "rr_per": -1, "u": 180, "t": 3, "ff": "x"}
    assert np.isnan(parse_ground([odd])[0][4:]).all()  # a value that is not one is unknown, never a number
    assert parse_ground([{**rows[0], "lat": None}, {**rows[0], "validity_time": "x"}, {**rows[0], "geo_id_insee": ""}]) == []


def stations_at(slot: int, rain: float = 0.0) -> list[dict[str, Any]]:
    """A package of the fewest stations that make one."""
    row = {"validity_time": iso(slot), "lat": 44.8, "lon": -0.6, "rr_per": rain}
    return [{**row, "geo_id_insee": f"{33000001 + i:08d}"} for i in range(rm.MIN_GAUGES)]


@pytest.mark.parametrize(("image", "newest"), [(EPOCH, EPOCH - 360), (EPOCH + 300, EPOCH - 360), (EPOCH + 600, EPOCH)])
def test_the_rains_used_ended_six_minutes_at_least_before_the_image(image: int, newest: int) -> None:
    memory = rs.StationMemory()
    for k in range(-2, 9):  # each publication carries its own rain: its rank
        rows = stations_at(EPOCH - 360 * k, k + 2)
        memory.keep(parse_ground([*rows, {**rows[0], "geo_id_insee": "97100001", "lat": 16.2, "lon": -61.5}]))
    found = memory.ground(image)
    assert found is not None and len(found.station) == rm.MIN_GAUGES and 97100001 not in found.station  # metropolitan France only
    first = (EPOCH - newest) // 360 + 2
    assert found.rain_mm[:, 0].tolist() == [first, first + 1, first + 2, first + 3, first + 4]


def test_a_package_that_did_not_come_leaves_the_image_unknown() -> None:
    memory = rs.StationMemory()
    for k in (1, 2, 4, 5, 6):
        memory.keep(parse_ground(stations_at(EPOCH - 360 * k)))
    memory.keep(parse_ground(stations_at(EPOCH - 360 * 3)[1:]))
    assert memory.ground(EPOCH) is None  # one station short of a package
    memory.keep(parse_ground(stations_at(EPOCH - 360 * 3)))
    assert memory.ground(EPOCH) is not None and memory.has(EPOCH - 360)
    memory.keep(parse_ground(stations_at(EPOCH + 7200)))
    assert not memory.has(EPOCH - 360)  # the last hour only


def test_a_station_whose_clock_is_ahead_does_not_erase_the_others(sim_clock: SimClock) -> None:
    sim_clock.now = EPOCH + 60 - SimClock.EPOCH
    memory = rs.StationMemory()
    for k in range(6, 0, -1):
        rows = stations_at(EPOCH - 360 * k)
        memory.keep(parse_ground([*rows, {**rows[0], "geo_id_insee": "34000001", "validity_time": iso(EPOCH + 86400 * 365)}]))
    found = memory.ground(EPOCH)
    assert found is not None and len(found.station) == rm.MIN_GAUGES and 34000001 not in found.station


async def test_a_station_one_publication_ahead_does_not_pass_for_the_next_package(scene: Scene) -> None:
    scene.ahead = True
    stored = await scene.play(EPOCH - 3600, EPOCH + 600)
    assert stored == list(range(EPOCH - 2100, EPOCH + 301, 300))


# ------------------------------------------------------------------------------------------------ the pilot


def gateway_file(reference: dict[str, np.ndarray], epoch: int, **changed: Any) -> bytes:
    body = io.BytesIO()
    given = {name: reference[name] for name in ("station", "lat", "lon")}
    seen = np.ones(len(reference["station"]), bool)
    np.savez_compressed(body, **{**given, "epoch": epoch, "inputs": reference["radar"], "seen": seen, **changed})
    return body.getvalue()


class Scene:
    """The gateway and the portal of Météo-France over an hour: an image every 5 minutes, listed 4 minutes after its end."""

    def __init__(self, clock: SimClock, reference: dict[str, np.ndarray], folder: Path) -> None:
        self.clock, self.reference = clock, reference
        self.inputs_status = 200
        self.seen = np.arange(len(reference["station"])) % 10 > 0  # one gauge in ten at the edge of the radar
        self.more: dict[str, np.ndarray] = {}  # what a newer gateway adds to its file
        self.asked_at: list[float] = []
        self.ahead = False  # whether a station of each package gives the hour of the next one
        self.portal_status: Callable[[int], int] = lambda slot: 200
        self.gateway, self.portal = Provider(answer=self._gateway), Provider(answer=self._portal)
        self.stations = MeteoFranceObsCollector(KEY, http_client=self.portal.client())
        self.files = rs.ShadowFiles(folder)
        self.pilot = rs.RainShadowPilot(
            MeteoFranceRadarCollector("http://gateway.test", http_client=self.gateway.client()), self.stations, self.files
        )

    def _newest(self) -> int:
        return int(self.clock.time() - 240) // 300 * 300

    def _gateway(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/radar/frames":
            frames = [{**FRAMES["frames"][0], "epoch": self._newest() - 300 * k, "time": iso(self._newest() - 300 * k)} for k in (1, 0)]
            return httpx.Response(200, json={**FRAMES, "frames": frames})
        assert request.url.path == "/v1/rain-model/inputs"
        return httpx.Response(self.inputs_status, content=gateway_file(self.reference, self._newest(), seen=self.seen, **self.more))

    def _portal(self, request: httpx.Request) -> httpx.Response:
        slot = int(datetime.fromisoformat(request.url.params["date"]).timestamp())
        self.asked_at.append(self.clock.time() - slot)
        status = self.portal_status(slot)
        rows = package(self.reference, slot) if status == 200 else []
        if rows and self.ahead:
            rows.append({**rows[0], "geo_id_insee": "34999999", "validity_time": iso(slot + 360)})
        return httpx.Response(status, json=rows)

    async def play(self, start: int, end: int) -> list[int]:
        """Turn the pilot every 30 seconds between two instants, and list the images it stored."""
        self.clock.now = start - SimClock.EPOCH
        while self.clock.time() < end:
            await self.pilot.check()
            self.clock.advance(rs.CHECK_EVERY_S)
        return sorted(int(path.stem) for path in self.files.directory.rglob("*.npz"))


@pytest.fixture
def scene(sim_clock: SimClock, reference: dict[str, np.ndarray], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Scene:
    alt = zip(reference["ground_station"].tolist(), reference["ground_alt_m"].tolist(), strict=True)
    known = {f"{n:08d}": (None, None if np.isnan(a) else a) for n, a in alt}
    known |= {f"{n:08d}": (None, a) for n, a in zip(reference["station"].tolist(), reference["alt_m"].tolist(), strict=True) if not np.isnan(a)}
    monkeypatch.setattr(rs, "names", lambda: known)
    return Scene(sim_clock, reference, tmp_path / "rain-shadow")


async def test_each_image_is_worked_out_once_the_last_half_hour_is_known(scene: Scene, reference: dict[str, np.ndarray]) -> None:
    stored = await scene.play(EPOCH - 1800, EPOCH + 600)
    # The first package read is the one of EPOCH - 2160: the fifth, of EPOCH - 720, serves the images from EPOCH - 360 on.
    assert stored == [EPOCH - 300, EPOCH, EPOCH + 300]
    slots = [request.url.params["date"] for request in scene.portal.requests]
    assert len(slots) == len(set(slots)) == 7  # one request a publication, 40 minutes
    assert min(scene.asked_at[1:]) >= 390  # and, after the one of the start, not before the package has filled up
    asked = [request.url.path for request in scene.gateway.requests].count("/v1/rain-model/inputs")
    assert asked == 9  # one a new image

    with np.load(scene.files.path(EPOCH), allow_pickle=False) as z:
        assert z["station"].tolist() == reference["station"].tolist() and z["seen"].tolist() == scene.seen.tolist()
        assert z["chances"].shape == (265, 4) and z["chances"].dtype == np.uint8 and int(z["gauges"]) == 247
        x = rm.inputs(points(reference), reference["radar"], scene.seen, ground(reference))
        assert x is not None
        expected = rm.probabilities(x)
        assert np.abs(expected - reference["expected_chances"]).max() > 0.02  # the gauges left out change something
        np.testing.assert_allclose(z["chances"] / rs.PROBABILITY_SCALE, expected, atol=0.01)
    assert not list(scene.files.directory.rglob("*.tmp"))


async def test_a_read_by_someone_else_is_not_asked_again(scene: Scene) -> None:
    scene.clock.now = EPOCH - SimClock.EPOCH + 400  # the package of EPOCH is out
    await scene.stations.fetch_latest()
    await scene.pilot.check()
    assert len(scene.portal.requests) == 1


async def test_a_portal_that_fails_is_asked_three_times_a_publication(scene: Scene) -> None:
    scene.portal_status = lambda slot: 500 if slot == EPOCH - 720 else 200
    stored = await scene.play(EPOCH - 3600, EPOCH + 1800)
    dates = [request.url.params["date"] for request in scene.portal.requests]
    assert dates.count(iso(EPOCH - 720)) == rs.TRIES_PER_SLOT == 3
    hole = [e for e in range(EPOCH - 1500, EPOCH + 1501, 300) if e not in stored]
    # Every image whose last half hour holds the missing package is left out, and the others are there.
    assert hole == [e for e in range(EPOCH - 1500, EPOCH + 1501, 300) if 0 <= e // 360 * 360 - 360 - (EPOCH - 720) <= 4 * 360]


async def test_a_package_three_minutes_late_is_still_read(scene: Scene) -> None:
    scene.portal_status = lambda slot: 404 if slot == EPOCH - 720 and scene.clock.time() < slot + 540 else 200
    stored = await scene.play(EPOCH - 3600, EPOCH + 600)
    assert stored == list(range(EPOCH - 2100, EPOCH + 301, 300))


async def test_a_gateway_that_does_not_work_it_out_gives_nothing(scene: Scene) -> None:
    scene.inputs_status = 404
    assert await scene.play(EPOCH - 1800, EPOCH + 600) == []


async def test_an_image_that_cannot_be_written_is_not_tried_again(scene: Scene, monkeypatch: pytest.MonkeyPatch) -> None:
    tried: list[int] = []

    def full(epoch: int, **_: Any) -> None:
        tried.append(epoch)
        raise OSError("disk full")

    monkeypatch.setattr(scene.files, "write", full)
    scene.clock.now = EPOCH - 1800 - SimClock.EPOCH
    while scene.clock.time() < EPOCH + 600:
        try:
            await scene.pilot.check()
        except OSError:
            pass
        scene.clock.advance(rs.CHECK_EVERY_S)
    assert tried == [EPOCH - 300, EPOCH, EPOCH + 300]


async def test_a_listener_that_fails_takes_nothing_from_the_stations(scene: Scene) -> None:
    def broken(_: Any) -> None:
        raise RuntimeError("boom")

    scene.stations.on_ground = broken
    scene.clock.now = EPOCH - SimClock.EPOCH + 400
    assert (await scene.stations.fetch_latest()).readings


@pytest.mark.parametrize(
    "changed",
    [
        lambda r: {"inputs": r["radar"][:, :51]},
        lambda r: {"inputs": np.where(np.arange(52) == 3, np.nan, r["radar"])},
        lambda r: {"seen": np.ones(3, bool)},
        lambda r: {"lat": r["lat"][:-1]},
    ],
)
def test_inputs_the_trees_do_not_know_are_refused(reference: dict[str, np.ndarray], changed: Callable[..., dict[str, Any]]) -> None:
    with pytest.raises(ValueError, match="unexpected inputs"):
        rs.parse_radar_inputs(gateway_file(reference, EPOCH, **changed(reference)))


def test_the_old_days_go_and_nothing_else(tmp_path: Path) -> None:
    files = rs.ShadowFiles(tmp_path, keep_days=30)
    for name in ("2026-10-01", "2026-11-20", "kept", "2026-12-23"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "a.npz").write_bytes(b"x")
    files.purge(datetime(2026, 12, 23, 12, tzinfo=timezone.utc).timestamp())
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2026-12-23", "kept"]
    files.purge(datetime(2026, 12, 20, tzinfo=timezone.utc).timestamp())
    assert (tmp_path / "2026-12-23" / "a.npz").exists()


# ------------------------------------------------------------------------------------------------ the application


def test_it_is_off_by_default_and_never_starts_without_its_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    assert main.rain_shadow_pilot is None  # VIGIE_RAIN_MODEL_SHADOW is not set in the tests
    assert not rs.enabled({}) and not rs.enabled({rs.ENV_FLAG: "0"}) and rs.enabled({rs.ENV_FLAG: " On "})
    monkeypatch.setenv(rs.ENV_FLAG, "1")
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", None)
    monkeypatch.setattr(main.aggregator, "meteofrance_obs", MeteoFranceObsCollector(KEY))
    assert main._make_rain_shadow_pilot() is None
    monkeypatch.setattr(main.aggregator, "meteofrance_radar", MeteoFranceRadarCollector("http://gateway.test"))
    pilot = main._make_rain_shadow_pilot()
    assert isinstance(pilot, rs.RainShadowPilot) and main.aggregator.meteofrance_obs.on_ground == pilot.memory.keep
    monkeypatch.setenv(rs.ENV_FLAG, "0")
    assert main._make_rain_shadow_pilot() is None


def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "rain_shadow_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]


async def test_the_loop_survives_a_failure_and_stops(scene: Scene, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture) -> None:
    import asyncio

    turns: list[int] = []

    async def failing() -> bool:
        turns.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(scene.pilot, "check", failing)
    monkeypatch.setattr(rs, "CHECK_EVERY_S", 0.0)
    scene.pilot.start()
    while len(turns) < 3:
        await asyncio.sleep(0)
    await scene.pilot.stop()
    assert sum("could not be worked out" in record.message for record in caplog.records) == 1  # said once
