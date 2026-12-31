"""How far the scenarios agree with the icon of a day (ADR 0151): the file, the levels, the days that say nothing. Zero network calls."""

from __future__ import annotations

import io
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pytest

from app import clock
from app.attribution import CREDITS
from app.collectors.weather import OpenMeteoCollector
from app.models.schemas import DailyForecast, DeviceType
from app.services.icon_certainty import (
    CHECK_EVERY_S,
    ENV_FILE,
    MAX_AGE_S,
    ScenarioShareFile,
    file_from_env,
    level,
    parse_share,
    with_icon_certainty,
)
from tests import samples
from tests.helpers import SimClock, make_service
from tests.test_point_hourly import _open_meteo_hourly_payload, _open_meteo_router

LYON = (45.75, 4.85)
RUN = date(2026, 12, 31)
NOW = datetime(2026, 12, 31, 9, tzinfo=timezone.utc).timestamp()


def content(share: Any = 0.5, run: date = RUN, **changed: Any) -> dict[str, Any]:
    whole = {
        "run": np.array(run.isoformat()),
        "lat": np.array([LYON[0], 48.85], "f4"),
        "lon": np.array([LYON[1], 2.35], "f4"),
        "days": np.arange(4, 14, dtype="i2"),
        "share": share if isinstance(share, np.ndarray) else np.full((10, 2), share, "f4"),
    }
    return whole | changed


def packed(**arrays: Any) -> bytes:
    out = io.BytesIO()
    np.savez_compressed(out, **arrays)
    return out.getvalue()


def days_from(start: date, code: Optional[int] = 61, n: int = 14) -> list[DailyForecast]:
    return [DailyForecast(date=(start + timedelta(days=i)).isoformat(), code=code) for i in range(n)]


def levels(days: list[Any]) -> list[Optional[str]]:
    return [day.icon_certainty for day in days]


@pytest.mark.parametrize(
    ("scenarios", "code", "expected"),
    [(20, 61, "low"), (21, 61, "medium"), (38, 61, "medium"), (39, 61, "high"), (12, 3, "high"), (13, 3, "medium"), (30, 3, "medium"), (31, 3, "low"), (51, 71, "high"), (51, 45, "low")],
)
def test_the_level_is_the_agreement_with_the_icon(scenarios: int, code: int, expected: str) -> None:
    assert level(float(np.float32(scenarios / 51)), code) == expected


def test_only_the_fourth_to_the_thirteenth_day_are_told() -> None:
    told = with_icon_certainty(days_from(RUN), parse_share(packed(**content(0.1))), *LYON, 3600, NOW)
    assert levels(told) == [None] * 4 + ["low"] * 10


def test_after_midnight_the_days_follow_the_date_and_not_the_run() -> None:
    share = np.tile(np.linspace(0.0, 0.9, 10, dtype="f4")[:, None], 2)
    now = datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc).timestamp()  # 0:30 on the first of January in France
    told = with_icon_certainty(days_from(RUN + timedelta(days=1)), parse_share(packed(**content(share=share))), *LYON, 3600, now)
    # The fourth day is the fifth of the run (0.1); the last one is not in the file yet.
    assert levels(told) == [None] * 4 + ["low"] * 3 + ["medium"] * 4 + ["high"] * 2 + [None]


def test_what_is_not_known_is_not_told() -> None:
    shares = parse_share(packed(**content()))
    unknown = parse_share(packed(**content(float("nan"))))
    days = days_from(RUN)
    nothing = [None] * 14
    assert levels(with_icon_certainty(days, None, *LYON, 3600, NOW)) == nothing
    assert levels(with_icon_certainty(days, unknown, *LYON, 3600, NOW)) == nothing
    assert levels(with_icon_certainty(days, shares, *LYON, None, NOW)) == nothing
    assert levels(with_icon_certainty(days, shares, LYON[0] + 0.1, LYON[1], 3600, NOW)) == nothing  # 11 km from the nearest point
    assert levels(with_icon_certainty(days_from(RUN, code=None), shares, *LYON, 3600, NOW)) == nothing
    assert levels(with_icon_certainty(days, shares, *LYON, 3600, shares.run_utc - 1)) == nothing
    assert "icon_certainty" not in days[5].model_dump(mode="json")


def test_an_old_run_says_nothing() -> None:
    shares = parse_share(packed(**content()))
    for age, told in ((MAX_AGE_S, True), (MAX_AGE_S + 1, False)):
        now = shares.run_utc + age
        start = datetime.fromtimestamp(now, tz=timezone.utc).date()
        assert any(levels(with_icon_certainty(days_from(start), shares, *LYON, 0, now))) is told


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"not a file",
        packed(run=np.array("2026-12-31")),
        packed(**content(run=RUN) | {"run": np.array("yesterday")}),
        packed(**content(share=1.5)),
        packed(**content(share=np.zeros((9, 2), "f4"))),
        packed(**content(days=np.array([4, 5, 6, 7, 8, 9, 10, 11, 12, 14], "i2"))),
        packed(**content(share=np.full((10, 2), "wet"))),
        packed(**content(days=np.array(4))),
        packed(**content(share=np.array(0.5, "f4"))),
        packed(**content(lat=np.array([np.nan, 1.0], "f4"))),
        packed(**content(lat=np.array([{"an": "object"}, 1], object))),
    ],
)
def test_a_file_that_is_not_ours_is_refused(data: bytes) -> None:
    with pytest.raises(ValueError):
        parse_share(data)


async def test_the_file_is_read_again_when_it_changes_and_kept_when_it_breaks(sim_clock: SimClock, tmp_path: Path) -> None:
    path = tmp_path / "scenario-share.npz"
    held = ScenarioShareFile(path)
    assert await held.current() is None
    path.write_bytes(packed(**content(0.1)))
    assert await held.current() is None  # looked at a moment ago
    sim_clock.advance(CHECK_EVERY_S)
    first = await held.current()
    assert first is not None and first.run == RUN
    for broken in (lambda: path.write_bytes(b"half a file"), path.unlink):
        broken()
        sim_clock.advance(CHECK_EVERY_S)
        assert await held.current() is first
    path.write_bytes(packed(**content(0.1, run=RUN + timedelta(days=1))))
    os.utime(path, (1, 1))  # an older date than before is a change too
    sim_clock.advance(CHECK_EVERY_S)
    again = await held.current()
    assert again is not None and again.run == RUN + timedelta(days=1)


def test_the_setting() -> None:
    assert file_from_env({}) is None and file_from_env({ENV_FILE: "  "}) is None
    assert file_from_env({ENV_FILE: "/scenarios/scenario-share.npz"}) == Path("/scenarios/scenario-share.npz")


@pytest.mark.parametrize(("on", "compact", "france"), [(True, False, True), (True, True, True), (True, False, False), (False, False, True)])
async def test_the_answer_says_it_in_france_only_and_not_in_a_compact_one(
    on: bool, compact: bool, france: bool, sim_clock: SimClock, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = LYON if france else (46.2, 6.15)  # Geneva, nine kilometres from the points of France
    sample = samples.open_meteo_payload()
    offset = sample["utc_offset_seconds"]
    today = datetime.fromtimestamp(clock.wall() + offset, tz=timezone.utc).date()
    sample["daily"]["time"] = [(today + timedelta(days=n)).isoformat() for n in range(len(sample["daily"]["time"]))]
    monkeypatch.setattr(samples, "open_meteo_payload", lambda: sample)
    path = tmp_path / "scenario-share.npz"
    run = datetime.fromtimestamp(clock.wall(), tz=timezone.utc).date()
    path.write_bytes(packed(**content(0.5, run=run, lat=np.array([place[0]] * 2, "f4"), lon=np.array([place[1]] * 2, "f4"))))
    if on:
        monkeypatch.setenv(ENV_FILE, str(path))
    payload = _open_meteo_hourly_payload(forecast_hours=336, offset_s=offset)
    service = make_service(tmp_path / "certainty.db", open_meteo=OpenMeteoCollector(http_client=_open_meteo_router(payload).client()))
    point = await service.build_point_response(*place, device_type=DeviceType.WEB, compact=compact)
    days = point.model_dump(mode="json")["daily"]
    assert len(days) >= 5
    credit = CREDITS["icon_certainty"].text
    if on and france and not compact:
        assert [day.get("icon_certainty") for day in days[:4]] == [None] * 4
        assert {day["icon_certainty"] for day in days[4:] if day["code"] is not None} == {"medium"}
        assert credit in (point.weather_attribution or "")
    else:
        assert not any("icon_certainty" in day for day in days)
        assert credit not in (point.weather_attribution or "")
