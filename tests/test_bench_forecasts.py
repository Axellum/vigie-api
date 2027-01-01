"""The forecast bench (``tools/bench_forecasts.py``): the parts that are pure.

Nothing here touches the network. What is checked is the arithmetic the report rests on: the weight of a request, the hours of a
local day, the folding of the hours, the reading of an answer, the rule of Vigie, the scores and the cross-validated corrections.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import numpy as np
import pytest

from tools import bench_forecasts as bench

UTC = timezone.utc

PARIS = bench.Point(
    "75114001",
    "Paris-Montsouris",
    "FR",
    "North-east",
    48.8217,
    2.3378,
    75.0,
    "Europe/Paris",
    "mf",
    "75",  # vie-privee-ok
)
MADRID = bench.Point(
    "LEMD",
    "Madrid-Barajas",
    "EUROPE",
    "South",
    40.4667,
    -3.5556,
    609.0,
    "Europe/Madrid",
    "iem",  # vie-privee-ok
)


def test_requests_cover_every_requested_day_once() -> None:
    parts = bench.chunks()
    assert parts[0][0] == bench.request_first_day()
    assert parts[-1][1] == bench.request_last_day()
    for (_, end), (start, _) in zip(parts, parts[1:], strict=False):
        assert start == end + timedelta(days=1)


def test_weight_multiplies_variables_models_and_days() -> None:
    params = {
        "hourly": ",".join(bench.hourly_names(("temperature_2m", "precipitation"), (1, 2))),  # 4 variables
        "models": "best_match,gfs_seamless,icon_seamless,ukmo_seamless,gem_seamless",  # 5 models: 20 variables
        "start_date": "2026-01-01",
        "end_date": "2026-01-28",  # 28 days
    }
    assert bench.request_weight(params) == pytest.approx(2.0 * 2.0)


def test_meteo_france_is_asked_only_in_its_box_and_gusts_only_at_its_stations() -> None:
    assert "meteofrance_seamless" in bench.point_models(PARIS)
    assert "meteofrance_seamless" not in bench.point_models(MADRID)
    kinds = [label.split(":")[1] for label, _ in bench.requests_for(PARIS)]
    assert kinds.count("gust") == len(bench.chunks())
    assert all(label.split(":")[1] == "main" for label, _ in bench.requests_for(MADRID))
    assert "cloud_cover" in bench.requests_for(MADRID)[0][1]["hourly"]
    assert "cloud_cover" not in bench.requests_for(PARIS)[0][1]["hourly"]


def test_vigie_serves_meteo_france_up_to_day_three_in_france_then_best_match() -> None:
    assert [bench.vigie_model(PARIS, lead, "t") for lead in bench.LEADS] == [
        "meteofrance_seamless",
        "meteofrance_seamless",
        "meteofrance_seamless",
        "best_match",
    ]
    assert bench.vigie_model(PARIS, 1, "gust") == "best_match"
    assert {bench.vigie_model(MADRID, lead, "t") for lead in bench.LEADS} == {"best_match"}


def test_a_local_day_takes_the_hours_that_end_in_it_with_summer_and_winter_time() -> None:
    origin = datetime.combine(bench.request_first_day(), datetime.min.time(), tzinfo=UTC)
    winter = date(2026, 1, 15)
    i, j = bench.day_slice("Europe/Paris", winter)
    assert j - i == 24
    assert origin + timedelta(hours=i) == datetime(2026, 1, 15, 0, tzinfo=UTC)  # the hour 23 to 00 UTC ends in the day
    assert origin + timedelta(hours=j - 1) == datetime(2026, 1, 15, 23, tzinfo=UTC)
    spring = date(2026, 3, 29)  # the clocks go forward: a 23-hour day
    i, j = bench.day_slice("Europe/Paris", spring)
    assert j - i == 23


def test_fold_needs_every_hour_for_a_sum_and_most_hours_for_an_extreme() -> None:
    hours = np.arange(24, dtype=float)
    assert bench.fold(hours, "max") == 23.0
    assert bench.fold(hours, "sum") == float(hours.sum())
    one_missing = hours.copy()
    one_missing[5] = np.nan
    assert math.isnan(bench.fold(one_missing, "sum"))
    assert bench.fold(one_missing, "min") == 0.0
    many_missing = hours.copy()
    many_missing[:5] = np.nan
    assert math.isnan(bench.fold(many_missing, "max"))


def test_daily_from_hourly_uses_hourly_extremes_when_there_are() -> None:
    days = [date(2026, 1, 15)]
    axis = bench.hour_axis()
    t = np.full(len(axis), 5.0)
    tmax = t + 1.0
    tmin = t - 1.0
    daily = bench.daily_from_hourly({"t": t, "tmax": tmax, "tmin": tmin}, "Europe/Paris", days)
    assert daily["tx"][0] == 6.0 and daily["tn"][0] == 4.0
    daily = bench.daily_from_hourly({"t": t}, "Europe/Paris", days)
    assert daily["tx"][0] == 5.0 and daily["tn"][0] == 5.0


def test_answer_with_several_models_is_read_by_suffix() -> None:
    payload = {
        "hourly": {
            "time": ["2026-01-01T00:00", "2026-01-01T01:00"],
            "temperature_2m_previous_day1_best_match": [1.0, None],
            "temperature_2m_previous_day1_ecmwf_aifs025_single": [2.0, 3.0],
            "wind_speed_10m_previous_day3_gfs_seamless": [4.0, 5.0],
        }
    }
    parsed = bench.parse_answer(payload, ["best_match", "ecmwf_aifs025_single", "gfs_seamless"])
    t0 = datetime(2026, 1, 1, 0, tzinfo=UTC)
    assert parsed[("best_match", "temperature_2m", 1)] == {t0: 1.0}
    assert parsed[("ecmwf_aifs025_single", "temperature_2m", 1)][t0] == 2.0
    assert parsed[("gfs_seamless", "wind_speed_10m", 3)][t0 + timedelta(hours=1)] == 5.0


def test_ledger_waits_for_the_oldest_calls_to_leave_the_window(tmp_path) -> None:
    ledger = bench.Ledger(tmp_path / "ledger.jsonl", minute_cap=100, hour_cap=1000, day_cap=1500)
    now = 1_000_000.0
    ledger.book(900, "a", now=now - 7200)
    ledger.book(500, "b", now=now - 100)
    with pytest.raises(bench.BudgetReached) as reached:
        ledger.check(200, now=now)  # day: 1400 + 200 > 1500; the first call leaves the 24 hours in 79,200 s
    assert reached.value.wait_s == pytest.approx(86400 - 7200 + 1, abs=1)
    ledger.check(50, now=now)
    again = bench.Ledger(tmp_path / "ledger.jsonl")
    assert again.total() == 1400


def test_sky_cover_is_the_largest_layer() -> None:
    assert bench.sky_oktas(["FEW", "BKN", "M", ""]) == 6.0
    assert bench.sky_oktas(["CLR"]) == 0.0
    assert math.isnan(bench.sky_oktas(["M", ""]))


def test_rain_scores_count_hits_misses_and_false_alarms() -> None:
    f = np.array([0.0, 2.0, 3.0, 0.5, np.nan])
    o = np.array([0.0, 1.5, 0.0, 4.0, 9.0])
    s = bench.rain_scores(f, o)
    assert (s["hits"], s["misses"], s["false_alarms"], s["n"]) == (1, 1, 1, 4)
    assert s["pod"] == 0.5 and s["far"] == 0.5 and s["csi"] == pytest.approx(1 / 3)
    assert s["brier"] == pytest.approx(0.5)


def test_paired_difference_uses_only_common_pairs() -> None:
    a = np.array([[1.0, 2.0, np.nan], [1.0, 1.0, 1.0]])
    b = np.array([[0.0, 1.0, 5.0], [np.nan, 1.0, 0.0]])
    d = bench.paired_difference(a, b, bench.block_resamples(3, n_boot=50, block=1))
    # common pairs: (0,0) 1-0, (0,1) 2-1, (1,1) 1-1, (1,2) 1-0 -> (5 - 2) / 4
    assert d["n"] == 4 and d["diff"] == pytest.approx(0.75)
    assert d["low"] <= d["diff"] <= d["high"]


def test_cross_validated_line_never_sees_the_station_nor_the_half_year_it_predicts() -> None:
    rng = np.random.default_rng(0)
    n = 4000
    x = rng.normal(size=n)
    folds = np.arange(n) % bench.CV_STATION_FOLDS
    half = (np.arange(n) >= n // 2).astype(int)
    y = 2.0 * x + 1.0
    pred = bench.cross_validated(x[:, None], y, folds, half)
    assert np.allclose(pred, y, atol=1e-2)
    # A target that only one station and one half has cannot be learned for that station and half.
    y2 = np.where((folds == 0) & (half == 0), 100.0, 0.0)
    pred2 = bench.cross_validated(x[:, None], y2, folds, half)
    assert np.all(np.abs(pred2[(folds == 0) & (half == 0)]) < 50)


def test_station_folds_are_stable() -> None:
    assert bench.station_fold("75114001") == bench.station_fold("75114001")
    assert 0 <= bench.station_fold("LEMD") < bench.CV_STATION_FOLDS


def test_france_regions_put_the_mountain_first() -> None:
    assert bench.france_region(45.9, 6.9, 1042) == "Mountain"
    assert bench.france_region(48.8, 2.3, 75) == "North-west"
    assert bench.france_region(43.3, 5.4, 10) == "South-east"


class _Client:
    """Answers with what the list says, in order: an exception is raised, anything else is a good answer."""

    def __init__(self, answers) -> None:
        self.answers = list(answers)
        self.asked = 0

    def get(self, url, params):
        answer = self.answers[self.asked]
        self.asked += 1
        if isinstance(answer, Exception):
            raise answer
        return httpx.Response(200, text="{}")


def _fake_requests(monkeypatch, count: int) -> list[SimpleNamespace]:
    monkeypatch.setattr(bench.time, "sleep", lambda _seconds: None)
    monkeypatch.setattr(bench, "GROUPS", ("g",))
    monkeypatch.setattr(bench, "requests_for", lambda _p: [(f"r{i}", {"n": str(i)}) for i in range(count)])
    monkeypatch.setattr(bench, "request_weight", lambda _params: 1.0)
    monkeypatch.setattr(bench, "forecast_cache_path", lambda cache, params: cache / f"{params['n']}.gz")
    return [SimpleNamespace(key="k", group="g")]


def test_a_request_without_an_answer_is_logged_and_the_run_goes_on(tmp_path, monkeypatch) -> None:
    points = _fake_requests(monkeypatch, 3)
    lines: list[str] = []
    client = _Client([None, httpx.ReadTimeout("slow"), None])
    ledger = bench.Ledger(tmp_path / "ledger.jsonl")
    assert bench.fetch_forecasts(tmp_path, points, ledger, client, lines.append) == "done"
    assert [(tmp_path / f"{i}.gz").exists() for i in range(3)] == [True, False, True]
    assert "skip: no answer for r1: ReadTimeout" in lines
    assert ledger.total() == 3.0


def test_a_run_stops_when_nothing_answers_any_more(tmp_path, monkeypatch) -> None:
    points = _fake_requests(monkeypatch, 9)
    slow = httpx.ConnectError("down")
    client = _Client([slow, slow, None, slow, slow, slow, None, None, None])
    ledger = bench.Ledger(tmp_path / "ledger.jsonl")
    assert bench.fetch_forecasts(tmp_path, points, ledger, client, lambda _line: None) == "network"
    assert client.asked == 6


def test_share_of_models_is_counted_station_by_station() -> None:
    points = [
        bench.Point(f"0{i}", f"S{i}", "FR", "North-west", 48.0, 1.0, 100.0, "Europe/Paris", "mf", "01")
        for i in range(3)
    ]
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(20)]
    shape = (len(bench.COMPETITORS), len(points), len(days), len(bench.LEADS))
    forecast = {q: np.full(shape, np.nan) for q in (*bench.DAILY, *bench.HOURLY)}
    observed = {q: np.full(shape[1:3], np.nan) for q in bench.DAILY}
    hourly = {q: np.full(shape, np.nan) for q in bench.HOURLY}
    # The first station is always wet, the others always dry, and every model says so.
    observed["rr"][:] = 0.0
    observed["rr"][0] = 5.0
    forecast["rr"][:] = observed["rr"][None, :, :, None]
    data = bench.Dataset(points, days, forecast, observed, hourly, hourly)
    rows = [r for r in bench.score(data, lambda _line: None)["brier"] if r["competitor"] == "share_of_models"]
    whole = [r for r in rows if r["scope"] == "FR"]
    assert [r["lead"] for r in whole] == list(bench.LEADS)
    assert all(r["n"] == 60 and r["brier"] == 0.0 for r in whole)
