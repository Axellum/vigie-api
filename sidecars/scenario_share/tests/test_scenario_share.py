"""The program beside the API, without its archive: the points, the daytime, the file. Zero network calls.

python -m pytest sidecars/scenario_share/tests
"""

from __future__ import annotations

import asyncio
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import scenario_share as program  # noqa: E402

ENDS_H = np.concatenate([np.arange(1, 91), np.arange(93, 145, 3), np.arange(150, 361, 6)])  # the steps of a run of ECMWF's ensemble
WINTER, SUMMER = datetime(2026, 12, 31, tzinfo=timezone.utc), datetime(2027, 7, 1, tzinfo=timezone.utc)


def steps_ending(first_h: int, last_h: int) -> np.ndarray:
    return (ENDS_H >= first_h) & (ENDS_H <= last_h)


def test_the_points_are_those_of_france() -> None:
    lat, lon = program.grid()
    assert len(lat) == 157257  # the size of Open-Meteo's file, read on 2026-12-31
    inside = program.in_france(lat, lon)
    assert int(inside.sum()) == 8417
    for name, place, near in (("Lille", (50.63, 3.06), True), ("Brest", (48.39, -4.49), True), ("Ajaccio", (41.93, 8.74), True), ("Menton", (43.77, 7.5), True), ("London", (51.5, 0.0), False), ("Madrid", (40.4, -3.7), False)):  # fmt: skip
        km = 111.2 * np.hypot(lat[inside] - place[0], (lon[inside] - place[1]) * np.cos(np.radians(place[0])))
        assert (km.min() <= 9) is np.bool_(near), name
    rows = program.rows_of(np.nonzero(inside)[0])
    assert sum(end - first for first, end in rows) == 8417 and all(end > first for first, end in rows)


@pytest.mark.parametrize(("run", "first_h"), [(WINTER, 7), (SUMMER, 6)])  # 8:00 in Paris is 7:00 UTC in winter, 6:00 in summer
def test_the_daytime_is_that_of_paris(run: datetime, first_h: int) -> None:
    """Far ahead a step has six hours: only its part in the daytime counts."""
    rain = np.zeros((1, 51, len(ENDS_H)), np.float32)
    day = 10
    step = steps_ending(day * 24 + 12, day * 24 + 12)  # the six hours that end at 12:00 UTC, of which first_h to 12 are in the daytime
    assert step.sum() == 1
    in_daytime = 12 - first_h
    rain[:, :20, step] = 6 / in_daytime + 0.01
    rain[:, 20:, step] = 6 / in_daytime - 0.01
    share = program.share_of(rain, ENDS_H, run)
    assert share.shape == (10, 1)
    assert share[day - 4, 0] == np.float32(20 / 51) and np.delete(share[:, 0], day - 4).max() == 0


def test_one_millimetre_sharp_is_rain_however_it_is_spread() -> None:
    rain = np.zeros((1, 51, len(ENDS_H)), np.float32)
    rain[..., steps_ending(10 * 24 + 12, 10 * 24 + 18)] = 0.5  # 5 of 6 hours of the first, 6 of 6 of the second: 0.92 mm
    assert program.share_of(rain, ENDS_H, WINTER)[6, 0] == 0
    rain[..., steps_ending(10 * 24 + 12, 10 * 24 + 12)] = 0.6
    assert program.share_of(rain, ENDS_H, WINTER)[6, 0] == 1


def test_a_scenario_unknown_makes_the_day_unknown() -> None:
    rain = np.zeros((2, 51, len(ENDS_H)), np.float32)
    rain[1, 7, steps_ending(5 * 24 + 12, 5 * 24 + 12)] = np.nan
    share = program.share_of(rain, ENDS_H, WINTER)
    assert np.isnan(share[1, 1]) and np.isnan(share).sum() == 1
    short = ENDS_H <= 200  # a run cut short tells the days it has
    assert np.isnan(program.share_of(rain[..., short], ENDS_H[short], WINTER)[:, 0]).tolist() == [False] * 4 + [True] * 6


def content(run: str) -> dict[str, Any]:
    return {"run": np.array(run), "lat": np.zeros(1), "lon": np.zeros(1), "days": np.arange(4, 14), "share": np.zeros((10, 1))}


def test_the_run_of_today_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    today = datetime.now(timezone.utc).date().isoformat()
    answers: list[Any] = [program.NotPublishedError(), ValueError("unexpected shape"), content(today)]
    asked = []

    async def read(run: datetime, client: httpx.AsyncClient) -> Any:
        asked.append(run)
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, SimpleNamespace(bytes=1, requests=1)

    monkeypatch.setattr(program, "read", read)
    program.write(tmp_path, content("2026-01-01"))
    for code, held in ((2, "2026-01-01"), (1, "2026-01-01"), (0, today), (0, today)):  # a failure leaves the file as it was
        assert asyncio.run(program.main(tmp_path)) == code
        assert program.run_held(tmp_path) == held
    assert len(asked) == 3 and [path.name for path in tmp_path.iterdir()] == [program.FILE]
    assert "unexpected shape" in capsys.readouterr().out


def test_a_broken_file_is_made_again(tmp_path: Path) -> None:
    assert program.run_held(tmp_path) is None
    (tmp_path / program.FILE).write_bytes(b"half a file")
    assert program.run_held(tmp_path) is None


def test_the_archive_gives_the_range_asked_for_or_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def no_wait(_seconds: float) -> None: ...

    monkeypatch.setattr(program.asyncio, "sleep", no_wait)

    def ask(answer: Any, first: int = 0, end: int = 4) -> tuple[bytes, int]:
        async def go() -> tuple[bytes, int]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
                archive = program.Archive(client)
                return await archive._cat_file(path="http://archive.test/f", start=first, end=end), archive.requests

        return asyncio.run(go())

    seen: list[str] = []

    def third_time(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers["Range"])
        return httpx.Response(503) if len(seen) < 3 else httpx.Response(206, content=b"abcd")

    assert ask(third_time) == (b"abcd", 3) and set(seen) == {"bytes=0-3"}
    with pytest.raises(program.NotPublishedError):
        ask(lambda _request: httpx.Response(404))
    for answer in (httpx.Response(200, content=b"abcd"), httpx.Response(206, content=b"abc"), httpx.Response(500)):
        with pytest.raises(OSError):
            ask(lambda _request, answer=answer: answer)
    with pytest.raises(OSError, match="more than"):
        ask(lambda _request: httpx.Response(206), 0, program.MAX_BYTES + 1)
