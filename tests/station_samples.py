"""The recorded answers of the station networks of other countries (ADR 0065), keyed by host, for the tests of the live-feeds tool."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]


def _meteoswiss(request: httpx.Request) -> httpx.Response:
    name = "stations.csv" if request.url.path.endswith("_meta_stations.csv") else "current.csv"
    return httpx.Response(200, content=(FIXTURES / "meteoswiss_smn" / name).read_bytes())


def hosts() -> dict[str, Handler]:
    """What each network answers when nothing changed."""
    return {"data.geo.admin.ch": _meteoswiss}


def broken_hosts() -> dict[str, Handler]:
    """What each network answers when its format changed: a page of maintenance in place of its file."""
    return {"data.geo.admin.ch": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>")}


# The checks that must fail on broken_hosts().
BROKEN = {"meteoswiss_smn"}
