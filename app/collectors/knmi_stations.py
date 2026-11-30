"""KNMI (Royal Netherlands Meteorological Institute): the latest 10-minute wind of the automatic weather stations of the Netherlands
and the Caribbean Netherlands (ADR 0065).

The dataset ``10-minute-in-situ-meteorological-observations`` is under **CC BY 4.0**
(https://dataplatform.knmi.nl/dataset/10-minute-in-situ-meteorological-observations-1-0, read 2026-11-30). It is read through
KNMI's Open Data API, which needs a key: a registered key has "1000 requests/hour", the anonymous one is shared by everyone
(https://developer.dataplatform.knmi.nl/open-data-api, read 2026-11-30). The key is read from ``VIGIE_KNMI_API_KEY``, sent in the
``Authorization`` header to the API only (never to the address of the file it hands out), and redacted from every error; without
it the network is off and ``/v1/health`` says why. The address of the file is a signed address of KNMI's storage, valid a short
while, whose query carries a token and names the user of the key: it is never put in an error, and its query is cut from the log
lines of ``httpx`` (which logs the address of each request at INFO level). The key, that redaction and that filter are those of
KNMI's warnings (``app/collectors/knmi.py``): one key, one quota (``knmi-open-data``).

One file every 10 minutes holds every station (``KMDS__OPER_P___10M_OBS_L2_<YYYYMMDDHHMM>.nc``, NetCDF-4, about 160 KB, in the API
about 3 minutes 40 seconds after the end of the 10 minutes on 2026-11-30). Each look asks the name of the newest file, then, when it
is new, the address to download it and the file: three requests every 10 minutes.

The variables, as the file describes them (``long_name``, units m/s and degrees):

- ``ff`` "Wind Speed at 10 m Mean with MD" -> ``wind_speed_kmh`` (a station without it is left out);
- ``gff`` "Wind Gust at 10 m Maximum with MD" -> ``wind_gust_kmh``;
- ``dd`` "Wind Direction Mean with MD" -> ``wind_from_deg``;
- ``stationname``, ``lat``, ``lon``, ``height`` ("Station elevation above mean sea level"), ``station`` (the WMO id) and ``time``
  ("the end of the 10-minute measurement interval", seconds since 1950-01-01).

``NaN`` is a value the station did not send.
"""

from __future__ import annotations

import io
import math
from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import Collected, CollectorUnavailableError
from app.collectors.knmi import KEY_ENV, install_log_filter, knmi_key_from_env, redact_signed
from app.collectors.meteofrance_obs import LatestStations, Readings, StationReading
from app.collectors.station_networks import (
    TEN_MINUTES_S,
    StationNetwork,
    StationNetworkCollector,
    direction,
    kmh,
    position,
    station_id,
)

FILES_URL = "https://api.dataplatform.knmi.nl/open-data/v1/datasets/10-minute-in-situ-meteorological-observations/versions/1.0/files"
NETWORK = StationNetwork(source="knmi_stations", provider="KNMI (Royal Netherlands Meteorological Institute)", country="NL", licence="CC BY 4.0")
OFF_REASON = f"no KNMI key: set {KEY_ENV} (a registered key of KNMI's Open Data API, https://developer.dataplatform.knmi.nl)"
# The file of xx:x0 is in the API about 3 minutes 40 seconds later (2026-11-30): asked again from xx:x4:30.
PUBLISHED_AT_S = 4 * 60 + 30
MAX_FILE_BYTES = 4_000_000
EPOCH_1950 = int(datetime(1950, 1, 1, tzinfo=timezone.utc).timestamp())


def _text(value: Any) -> Optional[str]:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    text = str(value).strip() if value is not None else ""
    return text or None


def _number(value: Any) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) else number


def parse_file(content: bytes) -> Readings:
    """The stations of one 10-minute file that measured a mean wind, keyed ``NL-<WMO id>``."""
    import h5py  # read only here: the rest of the API never needs it

    try:
        opened = h5py.File(io.BytesIO(content), "r")
    except OSError:
        raise ValueError("KNMI 10-minute file is not NetCDF-4 (HDF5)") from None
    with opened as data:
        missing = [name for name in ("ff", "gff", "dd", "station", "stationname", "lat", "lon", "height", "time") if name not in data]
        if missing:
            raise ValueError(f"KNMI 10-minute file lacks the variables {missing}")
        times = [_number(t) for t in data["time"][()]]
        stations = [_text(s) for s in data["station"][()]]
        names = [_text(s) for s in data["stationname"][()]]
        lats, lons, heights = data["lat"][()], data["lon"][()], data["height"][()]
        means, gusts, degrees = data["ff"][()], data["gff"][()], data["dd"][()]
    if len(times) != 1 or times[0] is None:
        raise ValueError("KNMI 10-minute file has not one time")
    measured = EPOCH_1950 + int(times[0])
    readings: Readings = {}
    for index, code in enumerate(stations):
        speed = kmh(_number(means[index][0]), 3.6)
        lat, lon = position(_number(lats[index]), _number(lons[index]))
        if not code or speed is None or lat is None or lon is None:
            continue
        height = _number(heights[index])
        sid = station_id(NETWORK.country, code)
        readings[sid] = StationReading(
            station_id=sid,
            measured_utc=measured,
            wind_speed_kmh=speed,
            wind_gust_kmh=kmh(_number(gusts[index][0]), 3.6),
            wind_from_deg=direction(_number(degrees[index][0]), speed),
            air_temp_c=None,
            humidity_pct=None,
            pressure_hpa=None,
            precip_6m_mm=None,
            lat=lat,
            lon=lon,
            name=names[index],
            alt_m=None if height is None else int(round(height)),
        )
    return readings


def seconds_to_next_file(now_unix: float) -> float:
    """Seconds until the next ``xx:x4:30``, when the next 10-minute file is in the API (at least a minute)."""
    return max(60.0, (PUBLISHED_AT_S - now_unix % TEN_MINUTES_S) % TEN_MINUTES_S)


class KnmiStationsCollector(StationNetworkCollector):
    """The latest 10-minute wind of KNMI's stations: the newest file of the dataset, downloaded once."""

    network = NETWORK
    off_reason = OFF_REASON

    def __init__(self, api_key: Optional[str] = None, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=NETWORK.source,
            name="KNMI 10-minute in-situ observations (Open Data API)",
            domain="weather",
            ttl_seconds=TEN_MINUTES_S,
            timeout_seconds=30.0,
            http_client=http_client,
        )
        self._key = api_key if api_key is not None else knmi_key_from_env()
        self.secrets = (self._key or "",)
        self._last: Optional[tuple[str, Readings]] = None  # the file read last, and what it held
        install_log_filter()

    def redact(self, text: str) -> str:
        return redact_signed(super().redact(text))

    @classmethod
    def configured(cls, env: Optional[Mapping[str, str]] = None) -> bool:
        """Whether this instance has a key to read the network with."""
        return knmi_key_from_env(env) is not None

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> KnmiStationsCollector:
        return cls(api_key=knmi_key_from_env(env))

    async def fetch_latest(self) -> LatestStations:
        if not self._key:
            raise CollectorUnavailableError(OFF_REASON)
        res = await self.fetch_ex(cache_key="latest")
        return LatestStations(readings=res.value, stale=res.stale)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Any:
        headers = {"Authorization": self._key or ""}
        listing = await self._get(client, FILES_URL, params={"maxKeys": "1", "orderBy": "created", "sorting": "desc"}, headers=headers)
        listing.raise_for_status()
        files = listing.json().get("files") if isinstance(listing.json(), dict) else None
        if not isinstance(files, list) or not files or not isinstance(files[0], dict) or not files[0].get("filename"):
            raise ValueError("the KNMI dataset lists no file")
        name = str(files[0]["filename"])
        if self._last is not None and self._last[0] == name:
            readings = self._last[1]  # no new file yet: nothing is downloaded again
        else:
            link = await self._get(client, f"{FILES_URL}/{name}/url", headers=headers)
            link.raise_for_status()
            address = link.json().get("temporaryDownloadUrl") if isinstance(link.json(), dict) else None
            if not isinstance(address, str) or not address.startswith("https://"):
                raise ValueError("the KNMI API gave no address to download the file")
            try:  # a signed address of its own: the key is not sent there, and the address is never in an error
                resp = await self._get_capped(client, address, max_bytes=MAX_FILE_BYTES)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                raise ValueError(f"KNMI file {name} could not be downloaded (HTTP {exc.response.status_code})") from None
            except (httpx.HTTPError, ValueError) as exc:
                problem = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
                raise ValueError(f"KNMI file {name} could not be downloaded ({problem})") from None
            readings = parse_file(resp.content)
            self._last = (name, readings)
        return Collected(dict(readings), fresh_for_s=seconds_to_next_file(clock.wall()))
