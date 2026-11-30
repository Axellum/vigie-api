"""The recorded answers of the station networks of other countries (ADR 0065), keyed by host, for the tests of the live-feeds tool."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable, Mapping
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parent / "fixtures"
Handler = Callable[[httpx.Request], httpx.Response]

DWD_FOLDER = "/weather/weather_reports/synoptic/germany/geojson/"
DWD_REPORTS = {
    "Z__C_EDZW_20261130090500_bda01%2Csynop_bufr_GER_999999_999999__MW_882.geojson.gz": "report-20261130090500.geojson",
    "Z__C_EDZW_20261130092701_bda01%2Csynop_bufr_GER_999999_999999__MW_886.geojson.gz": "report-20261130092701.geojson",
}
EMPTY_REPORT = json.dumps({"type": "FeatureCollection", "features": []}).encode()


def _meteoswiss(request: httpx.Request) -> httpx.Response:
    name = "stations.csv" if request.url.path.endswith("_meta_stations.csv") else "current.csv"
    return httpx.Response(200, content=(FIXTURES / "meteoswiss_smn" / name).read_bytes())


def _dwd(request: httpx.Request) -> httpx.Response:
    """The recorded listing; the two recorded reports, gzipped as served, and an empty report for the other files listed."""
    name = request.url.raw_path.decode().split("/")[-1]
    if not name:
        return httpx.Response(200, content=(FIXTURES / "dwd_stations" / "listing.html").read_bytes())
    recorded = DWD_REPORTS.get(name)
    body = (FIXTURES / "dwd_stations" / recorded).read_bytes() if recorded else EMPTY_REPORT
    return httpx.Response(200, content=gzip.compress(body))


# A host that a network shares with another source: the network's answers are under this path only.
SHARED = {"opendata.dwd.de": (DWD_FOLDER, _dwd)}


def hosts(others: Mapping[str, Handler]) -> dict[str, Handler]:
    """What each network answers when nothing changed; on a host shared with ``others``, the rest of the host is theirs."""
    answers: dict[str, Handler] = {"data.geo.admin.ch": _meteoswiss}
    for host, (prefix, mine) in SHARED.items():
        theirs = others.get(host)

        def shared(request: httpx.Request, prefix: str = prefix, mine: Handler = mine, theirs: Handler | None = theirs) -> httpx.Response:
            if request.url.path.startswith(prefix) or theirs is None:
                return mine(request)
            return theirs(request)

        answers[host] = shared
    return answers


def broken_hosts() -> dict[str, Handler]:
    """What each network answers when its format changed: a page of maintenance in place of its file."""
    return {"data.geo.admin.ch": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>")}


# The checks that must fail when the format changed: those of broken_hosts(), and the DWD's reports, whose host the test of a
# changed format already answers with a page of maintenance (for the DWD's warnings).
BROKEN = {"meteoswiss_smn", "dwd_stations"}
