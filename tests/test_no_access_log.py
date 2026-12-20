"""The API writes no access line: a position asked never reaches the log of the server.

uvicorn writes, by default, one line per request with its query string: every ``GET /v1/point?lat=...&lon=...`` would be kept in the
journal of the container. The command of the image (``Dockerfile``) turns that line off with ``--no-access-log`` and keeps the errors.
This test runs that very command, with a bare application in its place (``tests/bare_asgi_app.py``), asks a position and reads all
that the server wrote.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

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
        time.sleep(0.5)  # what the server writes for the two requests
    finally:
        process.terminate()
        written, _ = process.communicate(timeout=30)
    text = written.decode("utf-8", errors="replace")
    assert LAT not in text and LON not in text, f"a position asked is in what the server wrote:\n{text}"
    assert "/v1/point" not in text, f"a request is in what the server wrote:\n{text}"
    assert "Exception in ASGI application" in text, f"the error of /fail is not written:\n{text}"
