"""The lightning seen by Meteosat, read from the DWD in shadow (ADR 0064): how a row is read, the pilot, and that nobody sees it.

No test touches the network. The answers are real ones of 2026-12-22 and 23 (``tests/fixtures/dwd_lightning``).
"""

from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.collectors import dwd_lightning as dl
from app.collectors.base import CollectorUnavailableError
from app.collectors.meteofrance_obs import MeteoFranceObsCollector
from app.collectors.meteofrance_radar import MeteoFranceRadarCollector
from app.services import lightning_shadow as ls
from app.services.rain_shadow import RainShadowPilot
from app.services.shadow_files import ShadowFiles
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "dwd_lightning"
BOX = json.loads((FIXTURES / "box-20261222.geojson").read_text(encoding="utf-8"))
NEWEST = json.loads((FIXTURES / "newest.geojson").read_text(encoding="utf-8"))
START = int(SimClock.EPOCH) // 60 * 60


def at(text: str) -> int:
    return int(datetime.fromisoformat(text).replace(tzinfo=timezone.utc).timestamp())


# ------------------------------------------------------------------------------------------------ how a row is read


def test_a_flash_is_kept_once_for_each_of_its_times() -> None:
    flashes = dl.parse_flashes(BOX["features"])
    assert len(BOX["features"]) == 21 and len(flashes) == 12 and len({flash.flash_id for flash in flashes}) == 6
    # Four images show it: the one of 15:04 at 15:03:49, those of 15:06, 15:07 and 15:08 at 15:03:51. Two times, not four.
    times = [flash.time_utc for flash in flashes if flash.flash_id == 56813423]
    assert times[-2:] == [at("2026-12-22 15:03:49"), at("2026-12-22 15:03:51")] and times == sorted(set(times))
    assert [flash.time_utc for flash in flashes] == sorted(flash.time_utc for flash in flashes)


def test_the_place_is_the_middle_of_the_frame_whose_latitude_comes_first() -> None:
    row = BOX["features"][0]
    assert row["bbox"] == [40.4919, 3.0186, 40.6026, 3.0618]  # off Menorca: 40.5 N, 3.0 E
    flash = dl.parse_flash(row)
    assert flash is not None and flash.lat == pytest.approx(40.54725) and flash.lon == pytest.approx(3.0402)
    assert flash.radius_km == pytest.approx(6.42, abs=0.01)  # 12.3 km by 3.7 km
    swapped = {**row, "bbox": [3.0186, 40.4919, 3.0618, 40.6026]}
    assert dl.parse_flash(swapped) is None  # the day the server puts the longitude first, the source fails instead of moving the storms


@pytest.mark.parametrize(
    "change",
    [
        lambda row: row["properties"].pop("NORMALIZED_GROUP_TIME"),
        lambda row: row["properties"].update(NORMALIZED_GROUP_TIME=1.5),
        lambda row: row["properties"].update(GROUP_END_TIME="yesterday"),
        lambda row: row["properties"].update(FLASH_ID=None),
        lambda row: row.pop("bbox"),
        lambda row: row.update(bbox=[40.5, 3.0, None, 3.1]),
        lambda row: row.update(bbox=[40.6, 3.0, 40.5, 3.1]),
    ],
)
def test_a_row_that_cannot_be_read_is_left_out_not_guessed(change: Callable[[dict[str, Any]], Any]) -> None:
    row = copy.deepcopy(BOX["features"][0])
    change(row)
    assert dl.parse_flash(row) is None
    assert len(dl.parse_flashes([row, *BOX["features"][3:4]])) == 1
    with pytest.raises(ValueError, match="none of the 1 rows"):
        dl.parse_flashes([row])


# ------------------------------------------------------------------------------------------------ the reads


class Layer:
    """The DWD's layer: an image a minute, and a flash in the image that ends each ``every`` minutes."""

    def __init__(self, clock: SimClock) -> None:
        self.clock = clock
        self.flashes: list[tuple[int, int]] = []  # number, time
        self.stuck_at: int | None = None
        self.late: dict[int, tuple[int, int]] = {}  # a flash that only one image shows: that image, and when it came
        self.failing: Callable[[], httpx.Response] | None = None
        self.limit = dl.MAX_ROWS
        self.provider = Provider(answer=self._answer)

    def newest(self) -> int:
        return int(self.clock.time()) // 60 * 60 if self.stuck_at is None else self.stuck_at

    def rows(self, after: int, until: int) -> list[dict[str, Any]]:
        out = []
        for number, moment in self.flashes:
            for image in range(moment // 60 * 60 + 60, moment + 301, 60):
                only, came = self.late.get(number, (image, 0))
                if after < image <= until and image == only and self.clock.time() >= came:
                    row = copy.deepcopy(BOX["features"][0])
                    row["properties"] = {"FLASH_ID": number, "GROUP_END_TIME": dl._iso(image), "NORMALIZED_GROUP_TIME": 1 - (image - moment) / 300}
                    out.append(row)
        return sorted(out, key=lambda row: row["properties"]["GROUP_END_TIME"])

    def _answer(self, request: httpx.Request) -> httpx.Response:
        asked = request.url.params
        assert asked["typeNames"] == dl.LAYER and request.url.host == "maps.dwd.de"
        if self.failing is not None:
            return self.failing()
        if asked["count"] == "1":
            row = {"properties": {"GROUP_END_TIME": dl._iso(self.newest())}, "geometry": None}
            return httpx.Response(200, json={**NEWEST, "features": [row]})
        where = asked["cql_filter"]
        assert where.startswith("BBOX(GEOM,40.0,-8.0,53.0,12.0)")  # the latitude first: the other way round the server finds nothing
        after, until = (at(text.rstrip("Z")) for text in (where.split("> '")[1].split("'")[0], where.split("<= '")[1].split("'")[0]))
        rows = self.rows(after, until)
        return httpx.Response(200, json={**BOX, "features": rows[: self.limit], "numberMatched": len(rows)})


@pytest.fixture
def layer(sim_clock: SimClock) -> Layer:
    sim_clock.now = START - SimClock.EPOCH + 30
    return Layer(sim_clock)


@pytest.fixture
def pilot(layer: Layer, tmp_path: Path) -> ls.LightningShadowPilot:
    return ls.LightningShadowPilot(dl.DwdLightningCollector(layer.provider.client()), ShadowFiles(tmp_path / "lightning-shadow"))


async def play(pilot: ls.LightningShadowPilot, layer: Layer, seconds: int) -> list[Path]:
    end = layer.clock.time() + seconds
    while layer.clock.time() < end:
        try:
            await pilot.check()
        except CollectorUnavailableError:
            pass
        layer.clock.advance(ls.CHECK_EVERY_S)
    return sorted(pilot.files.directory.rglob("*.npz"))


def stored(files: list[Path]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for path in files:
        with np.load(path, allow_pickle=False) as z:
            assert len(z["flash"]) == len(z["time_utc"]) == len(z["lat"]) == len(z["lon"]) == len(z["radius_km"])
            out += zip(z["flash"].tolist(), z["time_utc"].tolist(), strict=True)
    return out


async def test_every_flash_is_stored_once_five_minutes_apart(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    layer.flashes = [(n, START - 3000 + 70 * n) for n in range(80)]
    files = await play(pilot, layer, 3600)
    assert len(files) == 12 and layer.provider.count == 24  # two requests every five minutes
    came = [flash for flash in layer.flashes if flash[1] // 60 * 60 + 60 <= layer.clock.time() - 300]
    assert len(came) > 60 and set(came) <= set(stored(files)) and len(stored(files)) == len(set(stored(files)))


async def test_a_quiet_sky_is_written_and_a_layer_that_stops_shows_in_its_time(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    layer.stuck_at = START - 7200
    files = await play(pilot, layer, 300)
    with np.load(files[0], allow_pickle=False) as z:
        assert len(files) == 1 and z["flash"].size == 0 and int(z["layer_utc"]) == START - 7200 and int(z["since_utc"]) == START + 30 - 3600


async def test_a_failure_leaves_no_file_and_the_next_read_goes_back(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    before = await play(pilot, layer, 600)
    layer.flashes = [(7, int(layer.clock.time()) + 400)]
    layer.failing = lambda: httpx.Response(503)
    asked = layer.provider.count
    assert await play(pilot, layer, 1800) == before  # what was read before is not written again as if it were new
    assert layer.provider.count - asked <= 15  # one request every two minutes at most
    layer.failing = None
    after = await play(pilot, layer, 300)
    assert len(after) == len(before) + 1 and stored(after) == layer.flashes


async def test_after_a_long_failure_the_next_read_goes_back_six_hours_at_most(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    await play(pilot, layer, 300)
    layer.clock.advance(10 * 3600)
    files = await play(pilot, layer, 30)
    with np.load(files[-1], allow_pickle=False) as z:
        assert int(files[-1].stem) - int(z["since_utc"]) == 6 * 3600


async def test_an_image_that_comes_late_is_read_too(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    layer.flashes = [(7, START - 200)]
    layer.late = {7: (START - 60, START + 200)}  # the images after it are already there when it comes
    files = await play(pilot, layer, 600)
    assert [stored([path]) for path in files] == [[], layer.flashes]


async def test_an_image_dated_in_the_future_is_refused_and_does_not_empty_the_reads_that_follow(
    layer: Layer, pilot: ls.LightningShadowPilot
) -> None:
    layer.flashes = [(n, START + 60 * n) for n in range(60)]
    before = await play(pilot, layer, 300)
    layer.stuck_at = START + 86400
    assert await play(pilot, layer, 600) == before  # nothing is known then, and nothing is written
    layer.stuck_at = None
    files = await play(pilot, layer, 900)
    assert len(files) > len(before) and set(layer.flashes[:20]) <= set(stored(files))


@pytest.mark.parametrize(
    "answer",
    [
        httpx.Response(200, content=(FIXTURES / "error.xml").read_bytes()),
        httpx.Response(200, json={"a": 1}),
        httpx.Response(200, json={"features": []}),  # no image at all: that says nothing of the sky
        httpx.Response(200, json={"features": [{"properties": {}}]}),
    ],
)
async def test_an_answer_that_is_not_the_layer_is_a_failure(layer: Layer, pilot: ls.LightningShadowPilot, answer: httpx.Response) -> None:
    layer.failing = lambda: answer
    with pytest.raises(CollectorUnavailableError):
        await pilot.check()
    assert not pilot.files.directory.exists() and pilot.collector.failures_total == 1


async def test_an_answer_the_server_cuts_is_read_in_several_turns(layer: Layer, pilot: ls.LightningShadowPilot) -> None:
    layer.flashes = [(n, START - 3400 + 10 * n) for n in range(300)]
    layer.limit = 900
    files = await play(pilot, layer, 1500)
    assert set(layer.flashes) == set(stored(files)) and len(stored(files)) == 300
    with np.load(files[0], allow_pickle=False) as z:
        assert not z["complete"] and int(z["layer_utc"]) < START - 1000  # it says how far it went
    with np.load(files[-1], allow_pickle=False) as z:
        assert z["complete"] and int(z["layer_utc"]) > START + 1000
    assert int(files[1].stem) - int(files[0].stem) == ls.CHECK_EVERY_S  # the rest at once


def test_the_last_image_of_an_answer_that_is_cut_is_read_again() -> None:
    rows = BOX["features"]
    images = sorted({at(row["properties"]["GROUP_END_TIME"].rstrip("Z")) for row in rows})
    cut = json.dumps({"features": rows, "numberMatched": len(rows) + 1}).encode()
    read = dl.parse_read(cut, START, START + 900)
    assert not read.complete and read.layer_utc == images[-2]
    one = [row for row in rows if at(row["properties"]["GROUP_END_TIME"].rstrip("Z")) == images[0]]
    alone = dl.parse_read(json.dumps({"features": one, "numberMatched": 99}).encode(), START, START + 900)
    assert not alone.complete and alone.layer_utc == images[0]  # it still goes forward
    whole = dl.parse_read(json.dumps({"features": rows, "numberMatched": len(rows)}).encode(), START, START + 900)
    assert whole.complete and whole.layer_utc == START + 900


# ------------------------------------------------------------------------------------------------ nobody sees it


def test_each_shadow_has_its_folder_next_to_the_database(layer: Layer, monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("VIGIE_DB_PATH", str(tmp_path / "vigie.db"))
    client = layer.provider.client()
    rain = RainShadowPilot(MeteoFranceRadarCollector("http://gateway.test", http_client=client), MeteoFranceObsCollector("k", http_client=client))
    assert rain.files.directory == tmp_path.resolve() / "rain-shadow"  # in service since 2026-12-23: a new name would lose what is there
    assert ls.LightningShadowPilot(dl.DwdLightningCollector(client)).files.directory == tmp_path.resolve() / "lightning-shadow"


def test_it_is_off_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    assert main.lightning_shadow_pilot is None  # VIGIE_LIGHTNING_SHADOW is not set in the tests
    assert not ls.enabled({}) and not ls.enabled({ls.ENV_FLAG: "0"}) and ls.enabled({ls.ENV_FLAG: " On "})
    monkeypatch.setenv(ls.ENV_FLAG, "0")
    assert main._make_lightning_shadow_pilot() is None
    assert "dwd_lightning" not in {collector.provider_id for collector in main.aggregator.get_all_collectors()}


def test_turned_on_it_is_in_the_metrics_and_in_no_public_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setenv(ls.ENV_FLAG, "1")
    pilot = main._make_lightning_shadow_pilot()  # built, not started: nothing is read
    assert isinstance(pilot, ls.LightningShadowPilot) and pilot.collector in main.aggregator.get_all_collectors()
    client = TestClient(main.app)
    for path in ("/v1/health", "/v1/providers", "/openapi.json"):
        answer = client.get(path)
        assert answer.status_code == 200 and "dwd_lightning" not in answer.text, path
    assert client.get("/v1/providers/dwd_lightning/history").status_code == 404
    assert 'provider="dwd_lightning"' in client.get("/internal/metrics").text


def test_the_application_starts_and_stops_it(monkeypatch: pytest.MonkeyPatch) -> None:
    said: list[str] = []

    class Pilot:
        def start(self) -> None:
            said.append("start")

        async def stop(self) -> None:
            said.append("stop")

    monkeypatch.setattr(main, "lightning_shadow_pilot", Pilot())
    with TestClient(main.app):
        assert said == ["start"]
    assert said == ["start", "stop"]


async def test_the_loop_survives_a_failure_and_stops(
    layer: Layer, pilot: ls.LightningShadowPilot, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    turns: list[int] = []

    async def failing() -> bool:
        turns.append(1)
        raise RuntimeError("boom")

    monkeypatch.setattr(pilot, "check", failing)
    monkeypatch.setattr(ls, "CHECK_EVERY_S", 0.0)
    pilot.start()
    while len(turns) < 3:
        await asyncio.sleep(0)
    await pilot.stop()
    assert sum("lightning, in shadow: not read" in record.message for record in caplog.records) == 1  # said once
