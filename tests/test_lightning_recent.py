"""The flashes of the last hour for a map (ADR 0137): what is said when nothing is known, no request more, and nothing changed when it is off."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.main as main
from app.collectors import dwd_lightning as dl
from app.models.lightning import RecentLightning
from app.services import lightning_recent as lr
from app.services import lightning_shadow as ls
from app.services.shadow_files import ShadowFiles
from tests.helpers import SimClock
from tests.test_lightning_shadow import START, Layer, layer, play  # noqa: F401 (layer is a fixture)

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def pilot(layer: Layer, tmp_path: Path) -> ls.LightningShadowPilot:  # noqa: F811
    collector = lr.ServedDwdLightningCollector(layer.provider.client())
    return ls.LightningShadowPilot(collector, ShadowFiles(tmp_path / "lightning-shadow"), lr.LightningRecent())


async def said(pilot: ls.LightningShadowPilot) -> dict[str, Any]:
    assert pilot.recent is not None
    body = json.loads(await pilot.recent.answer())
    RecentLightning.model_validate(body)
    assert set(body) == set(RecentLightning.model_fields)
    # The rule of this route: a list only when the image is known and recent, and a reason whenever it is not.
    assert (body["flashes"] is None) == (body["status"] == "unknown") and (body["reason"] is None) == (body["status"] == "ok")
    assert "Deutscher Wetterdienst" in body["attribution"] and "modified EUMETSAT Meteosat product 20" in body["attribution"]
    return body


async def test_before_the_first_read_nothing_is_known(pilot: ls.LightningShadowPilot) -> None:
    body = await said(pilot)
    assert (body["status"], body["reason"], body["flashes"], body["image_utc"], body["delay_s"]) == ("unknown", "starting", None, None, None)


async def test_a_quiet_sky_that_was_read_is_an_empty_list(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    await pilot.check()
    body = await said(pilot)
    assert (body["status"], body["reason"], body["flashes"]) == ("ok", None, [])
    assert body["image_utc"] == START and body["delay_s"] == 30 and body["server_utc"] == START + 30


async def test_a_flash_has_its_age_and_its_place_under_the_cloud(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.flashes = [(1, START - 1800), (2, START - 120), (3, START - 4000)]
    await pilot.check()
    body = await said(pilot)
    assert body["columns"] == ["lon", "lat", "age_min", "radius_km"]
    # The frame of the fixture: 40.54725 N, 3.0402 E, 6.42 km, rounded up; brought back 8.9 km to the south and 3.1 km to the west.
    assert body["flashes"] == [[3.004, 40.467, 2.5, 7], [3.004, 40.467, 30.5, 7]]
    assert body["shift_km"] == {"south": 8.9, "west": 3.1}


async def test_the_ages_go_on_between_two_reads_and_a_flash_leaves_after_an_hour(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.flashes = [(1, START - 3500), (2, START - 120)]
    await pilot.check()
    assert [row[2] for row in (await said(pilot))["flashes"]] == [2.5, 58.8]
    layer.clock.advance(120)
    assert [row[2] for row in (await said(pilot))["flashes"]] == [4.5]


@pytest.mark.parametrize(("late", "status"), [(600, "ok"), (601, "late"), (1200, "late"), (1201, "unknown")])
async def test_an_old_image_is_late_then_unknown(layer: Layer, pilot: ls.LightningShadowPilot, late: int, status: str) -> None:  # noqa: F811
    layer.flashes = [(1, START - 1500)]
    layer.stuck_at = START + 30 - late
    await pilot.check()
    body = await said(pilot)
    assert (body["status"], body["reason"], body["delay_s"]) == (status, None if status == "ok" else "source_stopped", late)


async def test_an_image_dated_ahead_is_not_younger_than_its_read(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.stuck_at = START + 600
    await pilot.check()
    assert (await said(pilot))["delay_s"] == 0
    layer.clock.advance(601)
    body = await said(pilot)
    assert (body["status"], body["delay_s"], body["image_utc"]) == ("late", 601, START + 600)


async def test_a_clock_that_jumps_ahead_does_not_empty_the_hour(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.flashes = [(1, START - 120)]
    layer.stuck_at = START
    await pilot.check()
    layer.clock.advance(2 * 3600)
    await pilot.check()
    layer.clock.advance(-2 * 3600)
    assert [row[2] for row in (await said(pilot))["flashes"]] == [2.5]


async def test_a_source_that_fails_is_never_a_quiet_sky(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.failing = lambda: httpx.Response(503)
    await play(pilot, layer, 60)
    body = await said(pilot)
    assert (body["status"], body["reason"], body["flashes"]) == ("unknown", "source_unreachable", None)
    layer.failing = None
    await play(pilot, layer, 300)
    assert (await said(pilot))["flashes"] == []
    layer.failing = lambda: httpx.Response(503)
    seen = []
    for _ in range(12):
        await play(pilot, layer, 150)
        body = await said(pilot)
        seen.append((body["status"], body["reason"]))
    assert list(dict.fromkeys(seen)) == [("ok", None), ("late", "source_unreachable"), ("unknown", "source_unreachable")]


async def test_a_long_answer_that_is_still_being_read_says_so(layer: Layer, pilot: ls.LightningShadowPilot) -> None:  # noqa: F811
    layer.flashes = [(n, START - 3400 + 10 * n) for n in range(300)]
    layer.limit = 900
    await pilot.check()
    body = await said(pilot)
    assert (body["status"], body["reason"], body["flashes"]) == ("unknown", "catching_up", None)
    await play(pilot, layer, 240)
    assert (await said(pilot))["status"] == "ok"


async def test_a_disk_that_is_full_does_not_hide_what_was_read(
    layer: Layer, pilot: ls.LightningShadowPilot, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    def full(*_: Any, **__: Any) -> None:
        raise OSError("no space left")

    monkeypatch.setattr(pilot.files, "write", full)
    with pytest.raises(OSError):
        await pilot.check()
    assert (await said(pilot))["status"] == "ok"


async def test_no_request_is_made_for_an_answer_and_it_is_made_once_for_everyone(
    layer: Layer, pilot: ls.LightningShadowPilot, monkeypatch: pytest.MonkeyPatch  # noqa: F811
) -> None:
    made = []
    encoded = lr._encoded
    monkeypatch.setattr(lr, "_encoded", lambda *args: made.append(1) or encoded(*args))
    await pilot.check()
    assert layer.provider.count == 2 and pilot.recent is not None
    bodies = await asyncio.gather(*(pilot.recent.answer() for _ in range(50)))
    assert len(set(bodies)) == 1 and len(made) == 1
    layer.clock.advance(31)
    await pilot.recent.answer()
    assert len(made) == 2 and layer.provider.count == 2


async def test_the_reads_are_the_same_whether_it_is_served_or_not(layer: Layer, pilot: ls.LightningShadowPilot, tmp_path: Path) -> None:  # noqa: F811
    layer.flashes = [(n, START + 60 * n) for n in range(60)]
    start = layer.clock.now
    await play(pilot, layer, 3600)
    served = [str(request.url) for request in layer.provider.requests]
    layer.clock.now = start
    layer.provider.requests.clear()
    await play(ls.LightningShadowPilot(dl.DwdLightningCollector(layer.provider.client()), ShadowFiles(tmp_path / "other")), layer, 3600)
    assert len(served) == 24 and served == [str(request.url) for request in layer.provider.requests]


def test_one_flash_a_square_and_a_quarter_of_an_hour_the_newest() -> None:
    now = START // 900 * 900 + 899.0
    near = [dl.Flash(n, int(now) - 10 * n, 45.095 + 0.0001 * n, 3.0, 6.0) for n in range(5)]
    before = dl.Flash(9, int(now) - 900, 45.095, 3.0, 6.0)
    away = dl.Flash(10, int(now) - 5, 45.2, 3.0, 24.6)
    assert [(row[2], row[3]) for row in lr.thinned([before, *near, away], now)] == [(0.0, 6), (0.1, 25), (15.0, 6)]


# ------------------------------------------------------------------------------------------------ off, and on

SCRIPT = """
import hashlib, json, sys
from fastapi.testclient import TestClient
import app.main as main
client = TestClient(main.app)
out = {}
for path in ("/openapi.json", "/v1/lightning/recent", "/v1/lightning", "/v1/providers", "/dashboard"):
    answer = client.get(path)
    out[path] = [answer.status_code, sorted((k, v) for k, v in answer.headers.items() if k != "date"), hashlib.sha256(answer.content).hexdigest()]
out["served"] = main.lightning_shadow_pilot is not None and main.lightning_shadow_pilot.recent is not None
out["loaded"] = "app.services.lightning_recent" in sys.modules
print(json.dumps(out))
"""


def started(tmp_path: Path, **flags: str) -> dict[str, Any]:
    env = {key: value for key, value in os.environ.items() if not key.startswith("VIGIE_")}
    env.update(flags, VIGIE_DB_PATH=str(tmp_path / "vigie.db"), PYTHONPATH=str(ROOT))
    done = subprocess.run([sys.executable, "-c", SCRIPT], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120, check=True)
    return json.loads(done.stdout.splitlines()[-1])


def test_off_every_answer_is_the_same_to_the_byte(tmp_path: Path) -> None:
    never = started(tmp_path)
    assert never["/v1/lightning/recent"] == never["/v1/lightning"] and never["/v1/lightning/recent"][0] == 404  # an address like any other unknown one
    assert not never["served"] and not never["loaded"]
    off = started(tmp_path, VIGIE_LIGHTNING="0", VIGIE_LIGHTNING_SHADOW="1")  # an instance that reads in shadow
    alone = started(tmp_path, VIGIE_LIGHTNING="1")  # nothing reads the lightning: nothing is served
    for path in (key for key in never if key.startswith("/")):
        assert never[path] == off[path] == alone[path], path
    assert not off["served"] and not alone["served"]


def test_on_the_application_has_the_route(tmp_path: Path) -> None:
    on = started(tmp_path, VIGIE_LIGHTNING="1", VIGIE_LIGHTNING_SHADOW="1")
    assert on["served"] and on["/v1/lightning/recent"][0] == 200
    assert on["/openapi.json"] != started(tmp_path)["/openapi.json"]


def test_on_the_route_the_credit_and_the_source_are_public(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    monkeypatch.setattr(main.aggregator, "_attached", list(main.aggregator._attached))
    monkeypatch.setenv(ls.ENV_FLAG, "1")
    monkeypatch.setenv(lr.ENV_FLAG, "1")
    pilot = main._make_lightning_shadow_pilot()  # built, not started: nothing is read
    assert pilot is not None
    names = {row["provider_id"]: row["name"] for row in TestClient(main.app).get("/v1/providers").json()}
    assert "in shadow" not in names["dwd_lightning"]  # it is served
    application = FastAPI()
    main._add_lightning_route(application, pilot.recent)
    client = TestClient(application)
    answer = client.get("/v1/lightning/recent")
    assert answer.status_code == 200 and answer.headers["cache-control"] == "public, max-age=30"
    assert answer.json()["status"] == "unknown" and answer.json()["flashes"] is None
    assert "/v1/lightning/recent" in client.get("/openapi.json").json()["paths"]
