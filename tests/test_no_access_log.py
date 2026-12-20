"""The API writes no line per request: a position asked never reaches the log of the server.

uvicorn writes, by default, one line per request with its query string: every ``GET /v1/point?lat=...&lon=...`` would be kept in the
journal of the container, and so would the line of a WebSocket that opens (``"WebSocket /v1/stream?..." [accepted]``, at INFO of
uvicorn's own log, which ``--no-access-log`` leaves on). The command of the image (``Dockerfile``) turns both off with
``--no-access-log --log-level warning`` and keeps the warnings and errors. The first tests run that very command, with a bare
application in its place (``tests/bare_asgi_app.py``), ask a position and read all that the server wrote. The last one reads what the
real application logs from WARNING up, what the image shows of it (ADR 0099).
"""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi.testclient import TestClient
from websockets.sync.client import connect

from app.main import aggregator, app
from tests.conftest import World

ROOT = Path(__file__).resolve().parents[1]
# A position that appears nowhere else in what the server writes.
LAT, LON = "45.13579", "6.24681"


def image_command() -> list[str]:
    """The ``CMD`` of the image (the one of ``HEALTHCHECK`` is indented, so it is not read)."""
    lines = [line for line in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines() if line.startswith("CMD ")]
    assert len(lines) == 1, lines
    return json.loads(lines[0][len("CMD ") :])


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def served_command(port: int) -> list[str]:
    """The command of the image, run by this Python, on the bare application, on a free local port: nothing else changes."""
    command = image_command()
    assert command[:2] == ["uvicorn", "app.main:app"], command
    args = ["tests.bare_asgi_app:app", *command[2:]]
    args[args.index("--host") + 1] = "127.0.0.1"
    args[args.index("--port") + 1] = str(port)
    return [sys.executable, "-m", "uvicorn", *args]


def get(url: str) -> int:
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code


def wait_until_listening(port: int, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        assert process.poll() is None, "the server stopped at its start"
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                return
        except OSError:
            time.sleep(0.1)
    raise AssertionError("the server did not listen within 30 s")


def test_the_image_runs_uvicorn_without_its_access_log() -> None:
    assert "--no-access-log" in image_command()


def test_a_position_asked_leaves_no_trace_and_an_error_is_still_written() -> None:
    port = free_port()
    env = {**os.environ, "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(
        served_command(port), cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    try:
        wait_until_listening(port, process)
        assert get(f"http://127.0.0.1:{port}/v1/point?lat={LAT}&lon={LON}") == 200
        assert get(f"http://127.0.0.1:{port}/fail?lat={LAT}&lon={LON}") == 500
        with connect(f"ws://127.0.0.1:{port}/v1/stream?lat={LAT}&lon={LON}", open_timeout=10) as stream:
            assert stream.recv(timeout=10) == "ok"
        time.sleep(0.5)  # what the server writes for the requests
    finally:
        process.terminate()
        written, _ = process.communicate(timeout=30)
    text = written.decode("utf-8", errors="replace")
    assert LAT not in text and LON not in text, f"a position asked is in what the server wrote:\n{text}"
    assert "/v1/point" not in text, f"a request is in what the server wrote:\n{text}"
    assert "/v1/stream" not in text, f"a WebSocket is in what the server wrote:\n{text}"
    assert "Exception in ASGI application" in text, f"the error of /fail is not written:\n{text}"


def test_the_application_logs_no_position_it_is_asked(
    world: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The real application, with its providers simulated: answers, refusals, a provider that fails with its URL (and so the
    position) in its error, and an error of a route. Nothing it logs from WARNING up, what the image writes, holds a position asked."""
    caplog.set_level(logging.WARNING)
    other_lat, other_lon = "45.24681", "6.13579"
    asked = [
        (f"/v1/point?lat={LAT}&lon={LON}", 200),
        (f"/v1/avalanches?lat={LAT}&lon={LON}", 200),
        (f"/v1/rain/soon?at={LAT},{LON}", 200),
        (f"/v1/point?lat=9{LAT}&lon={LON}", 422),
        (f"/v1/points?at={LAT},{LON}&at={LAT};{LON}", 422),
        (f"/v1/nowhere?lat={LAT}&lon={LON}", 404),
    ]
    for path, status in asked:
        assert world.client.get(path).status_code == status, path

    url = f"https://api.open-meteo.com/v1/forecast?latitude={other_lat}&longitude={other_lon}"
    request = httpx.Request("GET", url)
    failure = httpx.HTTPStatusError(
        f"Server error '503 Service Unavailable' for url '{url}'",
        request=request,
        response=httpx.Response(503, request=request),
    )
    monkeypatch.setattr(aggregator.open_meteo, "fetch_point", AsyncMock(side_effect=failure))
    world.client.get(f"/v1/point?lat={other_lat}&lon={other_lon}")

    monkeypatch.setattr(
        aggregator, "build_point_response", AsyncMock(side_effect=RuntimeError("a defect of the route"))
    )
    failing = TestClient(app, raise_server_exceptions=False)
    assert failing.get(f"/v1/point?lat={LAT}&lon={LON}").status_code == 500

    logged = caplog.text
    for value in (LAT, LON, other_lat, other_lon):
        assert value not in logged, f"a position asked is in what the application logged:\n{logged}"
