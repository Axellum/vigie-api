"""The daily check of what the instance serves (``tools/check_served_points.py``), played against a simulated instance.

The tool reaches the running instance and runs outside pytest (``.github/workflows/live-feeds.yml``). Here the instance is
simulated (``httpx.MockTransport``), so these tests check the judgement of the tool: data passes, a block absent by design is
never counted, an empty block with a healthy source fails, an empty block whose source is down does not, a time that stopped
moving fails, and a known defect neither fails nor stays listed once it is gone.
"""

from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

import httpx
import pytest

from app.collectors.meteofrance_radar import AREAS
from tools import check_served_points as tool

NOW = 1_797_748_000.0  # 2026-12-20 06:26:40 UTC
TODAY = datetime.fromtimestamp(NOW, timezone.utc).date()

PARIS = tool.Place("paris", "Paris", 48.85, 2.35, "FR")
TOKYO = tool.Place("tokyo", "Tokyo", 35.68, 139.75, "JP")
FORT_DE_FRANCE = tool.Place("fort-de-france", "Fort-de-France", 14.60, -61.07, "MQ")


def good_point() -> dict[str, Any]:
    """Every block a place of France gets, filled and on time."""
    hour0 = int(NOW) // 3600 * 3600
    return {
        "utc_offset_s": 3600,
        "current": {"temp_c": 9.3, "feels_like_c": 6.7, "humidity_pct": 90, "pressure_hpa": 988.0, "wind_kmh": 12.0},
        "daily": [
            {
                "date": (TODAY + timedelta(days=i)).isoformat(),
                "code": 3,
                "tmin": 4.0,
                "tmax": 9.0,
                "rain_mm": 1.0,
                "rain_probability_pct": 40,
                "wind_max": 30.0,
                "wind_deg": 200,
                "gust_max": 50.0,
            }
            for i in range(14)
        ],
        "hourly": [{"time_utc": hour0 + 3600 * i, **{k: 1 for k in tool.HOURLY_FIELDS}} for i in range(72)],
        "pressure_history": [{"time_utc": hour0 - 3600 * i, "pressure_hpa": 990.0} for i in range(24)],
        "medium_hourly": [{"time_utc": hour0 + 3600 * (72 + 3 * i)} for i in range(33)],
        "rain_nowcast": {"start_utc": hour0, "mm_per_step": [0.0, 0.1], "radar_timestamp_utc": int(NOW) - 600},
        "short_term": {"run_utc": int(NOW) - 5400, "steps": []},
        "probabilities": {"run_utc": int(NOW) - 7200},
        "storms": {"run_utc": int(NOW) - 12600},
        "air_quality": {"european_aqi": 20, "pm2_5_ugm3": 4.0, "pollens": {"current": {}}},
        "flood_risk": {"river_discharge_m3s": 120.0},
        "space_weather": {"solar_kp": 1.0},
        "fires_nearby": {"count_24h": 0},
        "drought": {"status": "confirmed_none"},
        "avalanche": None,
    }


def good_health(**unhealthy: bool) -> dict[str, Any]:
    ids = (
        "meteofrance_weather open_meteo_hd meteofrance_overseas meteofrance_piaf meteofrance_rain_nowcast meteofrance_radar "
        "meteofrance_radar_nowcast meteofrance_shortterm meteofrance_ensemble meteofrance_lightning open_meteo_aqi "
        "open_meteo_flood noaa_swpc nasa_firms vigieau meteofrance_bra"
    ).split()
    return {
        "status": "ok",
        "providers": [
            {
                "provider_id": i,
                "healthy": not unhealthy.get(i),
                "circuit_state": "OPEN" if unhealthy.get(i) else "CLOSED",
            }
            for i in ids
        ],
        "disabled_sources": [],
        "scheduler": {"last_run_utc": int(NOW) - 60},
        "towns_weather": {"generated_utc": int(NOW) - 1200},
        "vigilance_archive": {"last_write_utc": int(NOW) - 30},
        "surf_forecast_archive": {"last_write_utc": int(NOW) - 3600},
    }


def good_radar(area: str, age_s: int = 300) -> dict[str, Any]:
    latest = int(NOW) - age_s
    return {"area": area, "status": "ok", "latest_utc": latest, "frames": [{"epoch": latest - 300}, {"epoch": latest}]}


class Instance:
    """A simulated instance: the answers can be changed per place, per radar area and for the health."""

    def __init__(self) -> None:
        self.health = good_health()
        self.points: dict[tuple[float, float], dict[str, Any]] = {}
        self.radars = {area: good_radar(area) for area in AREAS}
        self.status: dict[str, list[int]] = {}
        self.requests: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        self.requests.append(path)
        queued = self.status.get(path)
        if queued:
            return httpx.Response(queued.pop(0), headers={"Retry-After": "1"})
        if path == "/v1/health":
            return httpx.Response(200, json=self.health)
        if path.startswith("/v1/radar/"):
            return httpx.Response(200, json=self.radars[path.rsplit("/", 1)[1]])
        if path == "/v1/point":
            key = (float(request.url.params["lat"]), float(request.url.params["lon"]))
            return httpx.Response(200, json=self.points.get(key, good_point()))
        return httpx.Response(404)


@pytest.fixture
def instance(monkeypatch: pytest.MonkeyPatch) -> Instance:
    monkeypatch.setattr(tool.time, "sleep", lambda s: None)
    return Instance()


def play(
    instance: Instance, places: list[tool.Place], known: Optional[dict[tuple[str, str], str]] = None
) -> tool.Report:
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tool, "KNOWN", known or {})
        client = httpx.Client(transport=httpx.MockTransport(instance.handler), base_url="https://vigie.test")
        return tool.run(client, places, spacing_s=0, now=lambda: NOW)


def outcome(report: tool.Report, check: str, place: str) -> tool.Outcome:
    return next(o for o in report.outcomes if o.check == check and o.place == place)


def test_a_place_with_every_block_passes(instance: Instance) -> None:
    report = play(instance, [PARIS])
    assert report.failures() == []
    assert outcome(report, "short_term", "paris").status == "ok"
    assert outcome(report, "radar.france", "server").status == "ok"
    # Avalanche: Paris has no massif, so it is never expected there.
    assert outcome(report, "avalanche", "paris").status == "n/a"


def test_blocks_outside_their_area_are_absent_by_design(instance: Instance) -> None:
    point = good_point()
    for key in ("short_term", "probabilities", "storms", "drought"):
        point[key] = None
    point["air_quality"]["pollens"] = None
    point["rain_nowcast"]["radar_timestamp_utc"] = None
    instance.points[(TOKYO.lat, TOKYO.lon)] = point
    report = play(instance, [TOKYO])
    assert report.failures() == []
    for check in ("short_term", "probabilities", "storms", "drought", "pollens", "radar"):
        assert outcome(report, check, "tokyo").status == "n/a", check


def test_an_empty_block_with_healthy_sources_fails(instance: Instance) -> None:
    point = good_point()
    for row in point["hourly"]:
        row["uv_index"] = None
        row["precipitation_probability_pct"] = None
    instance.points[(PARIS.lat, PARIS.lon)] = point
    report = play(instance, [PARIS])
    failed = outcome(report, "hourly.fields", "paris")
    assert failed.status == "EMPTY"
    assert "uv_index" in failed.detail and "precipitation_probability_pct" in failed.detail
    assert tool.summary_markdown(report, [PARIS]).count("**C**") >= 1


def test_an_empty_block_whose_source_is_down_is_reported_without_failing(instance: Instance) -> None:
    point = good_point()
    point["probabilities"] = None
    instance.points[(PARIS.lat, PARIS.lon)] = point
    instance.health = good_health(meteofrance_ensemble=True)
    report = play(instance, [PARIS])
    assert outcome(report, "probabilities", "paris").status == "source down"
    assert report.failures() == []


def test_a_radar_area_that_stopped_moving_fails_although_it_says_ok(instance: Instance) -> None:
    # The radar of France of 2026-12-14: `ok`, with images four days old.
    instance.radars["france"] = good_radar("france", age_s=4 * 86400)
    report = play(instance, [PARIS])
    assert outcome(report, "radar.france", "server").status == "FROZEN"
    assert [o.check for o in report.failures()] == ["radar.france"]


def test_old_times_in_a_point_fail(instance: Instance) -> None:
    point = good_point()
    point["rain_nowcast"]["radar_timestamp_utc"] = int(NOW) - 3 * 3600
    point["short_term"]["run_utc"] = int(NOW) - 2 * 86400
    start = TODAY - timedelta(days=3)
    point["daily"] = [dict(d, date=(start + timedelta(days=i)).isoformat()) for i, d in enumerate(point["daily"])]
    instance.points[(PARIS.lat, PARIS.lon)] = point
    report = play(instance, [PARIS])
    assert {o.check for o in report.failures()} == {"radar", "short_term", "daily"}
    assert all(o.status == "FROZEN" for o in report.failures())


def test_the_late_days_without_probability_are_told_apart_from_the_first_ones(instance: Instance) -> None:
    point = good_point()
    for day in point["daily"][9:]:
        day["rain_probability_pct"] = None
    instance.points[(PARIS.lat, PARIS.lon)] = point
    report = play(instance, [PARIS])
    assert outcome(report, "daily.rain_probability", "paris").status == "ok"
    assert outcome(report, "daily.rain_probability_late", "paris").status == "EMPTY"


def test_a_known_defect_does_not_fail_and_is_reported_gone_once_fixed(instance: Instance) -> None:
    point = good_point()
    point["current"]["feels_like_c"] = None
    instance.points[(FORT_DE_FRANCE.lat, FORT_DE_FRANCE.lon)] = point
    known = {
        ("current.feels_like", "fort-de-france"): "seen before",
        ("flood_risk", "fort-de-france"): "fixed since",
        ("daily.rain_probability_late", "*"): "everywhere",
    }
    report = play(instance, [FORT_DE_FRANCE], known)
    assert outcome(report, "current.feels_like", "fort-de-france").status == "known"
    assert report.failures() == []
    gone = {key for key, _ in report.gone}
    assert gone == {("flood_risk", "fort-de-france"), ("daily.rain_probability_late", "*")}


def test_a_refusal_of_the_rate_limit_is_waited_once(instance: Instance) -> None:
    instance.status["/v1/point"] = [429]
    report = play(instance, [PARIS])
    assert instance.requests.count("/v1/point") == 2
    assert report.unreachable() == []


def test_an_instance_that_does_not_answer_is_reported_but_does_not_fail(instance: Instance) -> None:
    instance.status["/v1/point"] = [503]
    report = play(instance, [PARIS])
    assert [o.check for o in report.unreachable()] == ["point"]
    assert report.failures() == []


def test_the_requests_stay_under_the_public_limit() -> None:
    # 10 `/v1/point` a minute and 120 an hour for one address (Caddyfile of vigie-web): 12 places spaced by 7 s.
    assert len(tool.PLACES) * 60 / tool.DEFAULT_SPACING_S / len(tool.PLACES) <= 10
    assert len(tool.PLACES) <= 120


def test_the_witness_places_fall_in_the_areas_of_the_audit() -> None:
    by_key: dict[str, tool.Place] = {p.key: p for p in tool.PLACES}

    def applies(check: str, key: str) -> bool:
        return next(c for c in tool.POINT_CHECKS if c.name == check).applies(by_key[key], NOW)

    assert (
        applies("short_term", "paris")
        and not applies("short_term", "london")
        and not applies("short_term", "fort-de-france")
    )
    assert applies("radar", "fort-de-france") and not applies("radar", "tokyo")
    assert applies("storms", "london") and not applies("storms", "oslo")
    assert applies("pollens", "reykjavik") and not applies("pollens", "tokyo")
    assert applies("drought", "fort-de-france") and not applies("drought", "rome")
    assert applies("avalanche", "chamonix") and not applies("avalanche", "paris")


def test_every_known_defect_names_a_check_and_a_place_of_the_list() -> None:
    names = {c.name for c in tool.POINT_CHECKS}
    places = {p.key for p in tool.PLACES} | {"*"}
    for check, place in tool.KNOWN:
        assert check in names and place in places, (check, place)


def test_no_avalanche_bulletin_is_expected_in_summer() -> None:
    summer = datetime(2026, 7, 14, tzinfo=timezone.utc).timestamp()
    winter = datetime(2027, 2, 1, tzinfo=timezone.utc).timestamp()
    assert not tool.in_avalanche_season(summer)
    assert tool.in_avalanche_season(winter)


def test_main_writes_the_summary_and_fails_on_a_new_defect(
    instance: Instance, monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    point = copy.deepcopy(good_point())
    point["flood_risk"] = None
    instance.points[(PARIS.lat, PARIS.lon)] = point
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr(tool, "KNOWN", {})
    real_client = httpx.Client

    def client(**kwargs: Any) -> httpx.Client:
        kwargs.pop("follow_redirects", None)
        return real_client(transport=httpx.MockTransport(instance.handler), **kwargs)

    monkeypatch.setattr(tool.httpx, "Client", client)
    monkeypatch.setattr(tool.time, "time", lambda: NOW)
    assert tool.main(["--only", "paris", "--spacing", "0"]) == 1
    text = summary.read_text(encoding="utf-8")
    assert "| Paris |" in text and "flood_risk" in text


def test_the_hours_of_a_series_kept_a_few_hours_are_not_a_defect(instance: Instance) -> None:
    # The series of a cell is kept 6 hours and served from the current hour: 71 hours in France on 2026-12-20.
    for hours, status in ((71, "ok"), (66, "ok"), (37, "EMPTY")):
        point = good_point()
        point["hourly"] = point["hourly"][:hours]
        instance.points[(PARIS.lat, PARIS.lon)] = point
        report = play(instance, [PARIS])
        assert outcome(report, "hourly.hours", "paris").status == status, hours
