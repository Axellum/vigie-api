"""Every source of the API, each asked by the application itself while all of them answer the same thing that is not an answer.

Run in a process of its own by ``tests/test_every_source_unreadable_answer.py`` (``python -m tests.every_source <kind>``), because the
sources of an instance are chosen by its environment when ``app.main`` is imported: here every optional one is on, with made-up keys.
Nothing is sent: ``httpx.AsyncClient.send`` is replaced before the application is imported.

The routes come from the OpenAPI document and the sources from ``AggregatorService.get_all_collectors``, so a new source read by a route
is covered without a line here. One that no route reads at the places of ``PLACES`` is asked by ``_direct``; the test fails when a source
was never asked, which is what a new one that needs a line there gets.

Prints one JSON object: ``sources`` (their identifiers), ``asked`` (those that sent a request), ``kept`` (by source, the cache keys of the
answers taken for a good one), ``statuses`` (by route, the HTTP status) and ``answers`` (the JSON of the routes of ``READ``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
import tempfile
from pathlib import Path
from typing import Any

# What every source answers, with its HTTP status and its content type.
KINDS: dict[str, tuple[int, str, bytes]] = {
    "nothing": (200, "application/json", b""),
    "empty_object": (200, "application/json", b"{}"),
    "error_in_json": (200, "application/json", b'{"error": true, "reason": "internal error"}'),
    "empty_list": (200, "application/json", b"[]"),
    "null": (200, "application/json", b"null"),
    "a_page": (200, "text/html", b"<html><body>Down for maintenance</body></html>"),
    "empty_xml": (200, "application/xml", b'<?xml version="1.0"?><x/>'),
    "http_503": (503, "text/plain", b"Service Unavailable"),
    "timeout": (0, "", b""),
}

# Paris is asked of every route, the others of the routes that take a position (one source answers for each of them only).
PLACES = {
    "Paris": (48.85, 2.35),
    "Guadeloupe": (16.25, -61.55),
    "Fort-de-France": (14.6, -61.07),
    "Oslo": (59.9, 10.7),
    "Amsterdam": (52.37, 4.9),
    "Brest": (48.38, -4.49),
    "Boston": (42.35, -71.05),
    "Chamonix": (45.92, 6.87),
    "Davos": (46.8, 9.84),
    "Innsbruck": (47.27, 11.39),
}
PATH_VALUES = {"country": "FR", "spot_id": "hossegor"}
READ = ("/v1/point", "/v1/snapshot", "/v1/vigilances")


def _environment(folder: str) -> None:
    for name in [name for name in os.environ if name.startswith("VIGIE_")]:
        del os.environ[name]
    os.environ.update(
        VIGIE_DB_PATH=str(Path(folder) / "every-source.db"),
        VIGIE_KEPT_ANSWERS="0",
        VIGIE_SCHEDULER="0",
        VIGIE_METEOFRANCE_API_KEY="k" * 40,
        VIGIE_METEOFRANCE_OBS_API_KEY="k" * 40,
        VIGIE_KNMI_API_KEY="k" * 40,
        VIGIE_CANDHIS_API_KEY="k" * 40,
        VIGIE_METEO_GATEWAY_URL="http://gateway.test:8090",
        VIGIE_ENABLE_SMARTRAVELLER="1",
        VIGIE_WMO_SOURCES="all",
    )


def _query(operation: dict[str, Any], lat: float, lon: float) -> dict[str, str]:
    values = {"lat": str(lat), "lon": str(lon), "at": f"{lat},{lon}", "bbox": "-5,42,9,51", "country": "FR"}
    query: dict[str, str] = {}
    for parameter in operation.get("parameters", []):
        name, schema = parameter["name"], parameter.get("schema", {})
        if parameter["in"] != "query":
            continue
        if name in ("lat", "lon", "at"):
            query[name] = values[name]
        elif parameter.get("required"):
            query[name] = values.get(name) or str(schema.get("default") or (schema.get("enum") or ["1"])[0])
    return query


async def _direct(aggregator: Any) -> None:
    """The sources that no route reads while the others are down (an answer of another source leads to them)."""
    calls = [
        aggregator.eclipse_clouds.fetch_ensemble(48.85, 2.35, 1_790_000_000),
        aggregator.meteoalarm_cap.fetch_document("https://feeds.meteoalarm.org/api/v1/warnings/feeds-france/x"),
        aggregator.ndbc.fetch_latest(),
        aggregator.meteofrance_nivo.fetch_stations(),
        aggregator.meteofrance_snow_posts.fetch_readings(),
        aggregator.meteofrance_rain_nowcast.field(),
    ]
    await asyncio.gather(*calls, return_exceptions=True)


async def run(kind: str) -> dict[str, Any]:
    status, content_type, body = KINDS[kind]
    import httpx

    real_send = httpx.AsyncClient.send

    async def send(self: Any, request: Any, **kwargs: Any) -> Any:
        if isinstance(self._transport, httpx.ASGITransport):
            return await real_send(self, request, **kwargs)
        if kind == "timeout":
            raise httpx.ReadTimeout("simulated", request=request)
        return httpx.Response(status, headers={"content-type": content_type}, content=body, request=request)

    httpx.AsyncClient.send = send  # type: ignore[method-assign]

    from app.collectors import map_frames
    from app.collectors.base import BaseCollector

    for pacer in map_frames.PACERS.values():
        pacer.interval_s = 0.0
    kept: dict[str, list[str]] = {}
    asked: set[str] = set()
    record_success, get, upstream = BaseCollector._record_success, BaseCollector._get, BaseCollector._upstream

    def recorded(self: Any, elapsed_ms: float, cache_key: str, *args: Any, **kwargs: Any) -> Any:
        kept.setdefault(self.provider_id, []).append(cache_key)
        return record_success(self, elapsed_ms, cache_key, *args, **kwargs)

    async def counted(self: Any, *args: Any, **kwargs: Any) -> Any:
        asked.add(self.provider_id)
        return await get(self, *args, **kwargs)

    async def read(self: Any, *args: Any, **kwargs: Any) -> Any:
        asked.add(self.provider_id)
        return await upstream(self, *args, **kwargs)

    BaseCollector._upstream = read  # type: ignore[method-assign]
    BaseCollector._record_success = recorded  # type: ignore[method-assign]
    BaseCollector._get = counted  # type: ignore[method-assign]

    from app.main import aggregator, app

    statuses: dict[str, int] = {}
    answers: dict[str, Any] = {}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for path, operations in app.openapi()["paths"].items():
            operation = operations.get("get")
            if operation is None:
                continue
            url = path
            for parameter in operation.get("parameters", []):
                if parameter["in"] == "path":
                    url = url.replace("{" + parameter["name"] + "}", PATH_VALUES.get(parameter["name"], "x"))
            for place, (lat, lon) in PLACES.items():
                query = _query(operation, lat, lon)
                if place != "Paris" and not {"lat", "at"} & set(query):
                    break
                if path == "/v1/point":
                    query.update(compact="false", marine="true")
                elif path == "/v1/tides":
                    query.update(prediction="official", correct="true")
                response = await client.get(url, params=query)
                statuses[f"{path} {place}"] = response.status_code
                if path in READ:
                    answers[f"{path} {place}"] = response.json()
    await _direct(aggregator)
    return {
        "sources": sorted({c.provider_id for c in aggregator.get_all_collectors()}),
        "asked": sorted(asked),
        "kept": kept,
        "statuses": statuses,
        "answers": answers,
    }


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    with tempfile.TemporaryDirectory(prefix="vigie-every-source-", ignore_cleanup_errors=True) as directory:
        _environment(directory)
        print(json.dumps(asyncio.run(run(sys.argv[1]))))
