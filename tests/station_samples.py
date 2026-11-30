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


def _geosphere(request: httpx.Request) -> httpx.Response:
    name = "metadata.json" if request.url.path.endswith("/metadata") else "current.json"
    return httpx.Response(200, content=(FIXTURES / "geosphere_tawes" / name).read_bytes())


def _dmi(request: httpx.Request) -> httpx.Response:
    if "/oceanObs/" in request.url.path:  # the tide gauges (ADR 0072)
        name = "stations.json" if request.url.path.endswith("/station/items") else f"{request.url.params['parameterId']}.json"
        return httpx.Response(200, content=(FIXTURES / "dmi_sea_level" / name).read_bytes())
    if request.url.path.endswith("/station/items"):
        name = "stations.json"
    else:
        name = f"{request.url.params['parameterId']}.json"
    return httpx.Response(200, content=(FIXTURES / "dmi_stations" / name).read_bytes())


def _fmi(request: httpx.Request) -> httpx.Response:
    if "mareograph" in request.url.params.get("storedquery_id", ""):  # the tide gauges (ADR 0072)
        return httpx.Response(200, content=(FIXTURES / "fmi_sea_level" / "multipointcoverage.xml").read_bytes())
    return httpx.Response(200, content=(FIXTURES / "fmi_stations" / "multipointcoverage.xml").read_bytes())


def _kartverket(request: httpx.Request) -> httpx.Response:  # the tide gauges of Norway (ADR 0072)
    if request.url.params.get("tide_request") == "locationdata":  # the tide prediction of a position (ADR 0073)
        name = "pre.xml" if request.url.params.get("datatype") == "pre" else "tab.xml"
        return httpx.Response(200, content=(FIXTURES / "kartverket_tides" / name).read_bytes())
    return httpx.Response(200, content=(FIXTURES / "kartverket_sea_level" / "stationdata.xml").read_bytes())


def _coops_sos(request: httpx.Request) -> httpx.Response:  # the tide gauges of the United States (ADR 0072)
    return httpx.Response(200, content=(FIXTURES / "coops_sea_level" / "latest.csv").read_bytes())


def _coops_api(request: httpx.Request) -> httpx.Response:
    """The names of the tide gauges (ADR 0072), and the prediction stations and the predictions of a station (ADR 0073)."""
    if request.url.path.endswith("/datagetter"):
        name = "predictions.json" if request.url.params.get("interval") == "6" else "hilo.json"
        return httpx.Response(200, content=(FIXTURES / "coops_tides" / name).read_bytes())
    if request.url.params.get("type") == "tidepredictions":
        return httpx.Response(200, content=(FIXTURES / "coops_tides" / "stations.json").read_bytes())
    return httpx.Response(200, content=(FIXTURES / "coops_sea_level" / "stations.json").read_bytes())


def _swob(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, content=(FIXTURES / "eccc_swob" / "swob-20261130T1000Z.json").read_bytes())


# A host that a network shares with another source: the network's answers are under this path only.
SHARED = {"opendata.dwd.de": (DWD_FOLDER, _dwd), "api.weather.gc.ca": ("/collections/swob-realtime/", _swob)}


def hosts(others: Mapping[str, Handler]) -> dict[str, Handler]:
    """What each network answers when nothing changed; on a host shared with ``others``, the rest of the host is theirs."""
    answers: dict[str, Handler] = {
        "data.geo.admin.ch": _meteoswiss,
        "dataset.api.hub.geosphere.at": _geosphere,
        "opendataapi.dmi.dk": _dmi,
        "opendata.fmi.fi": _fmi,
        "vannstand.kartverket.no": _kartverket,
        "opendap.co-ops.nos.noaa.gov": _coops_sos,
        "api.tidesandcurrents.noaa.gov": _coops_api,
    }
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
    def maintenance(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html><body>maintenance</body></html>")

    return {
        host: maintenance
        for host in (
            "data.geo.admin.ch",
            "dataset.api.hub.geosphere.at",
            "opendataapi.dmi.dk",
            "opendata.fmi.fi",
            "vannstand.kartverket.no",
            "opendap.co-ops.nos.noaa.gov",
            "api.tidesandcurrents.noaa.gov",
        )
    }


# The checks that must fail when the format changed: those of broken_hosts(), and the DWD's reports and ECCC's observations,
# whose hosts the test of a changed format already answers with a page of maintenance (for the warnings of the DWD and ECCC).
BROKEN = {
    "meteoswiss_smn",
    "dwd_stations",
    "geosphere_tawes",
    "dmi_stations",
    "fmi_stations",
    "eccc_swob",
    "dmi_sea_level",
    "fmi_sea_level",
    "kartverket_sea_level",
    "coops_sea_level",
    "kartverket_tides",
    "coops_tides",
}
