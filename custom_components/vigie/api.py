"""The client of a Vigie API instance: one call per route it reads, no state."""

from __future__ import annotations

import random
import re
import time
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .const import (
    CUT_RETRY_MIN_S,
    EARTHQUAKES_TIMEOUT_S,
    HEALTH_TIMEOUT_S,
    IMAGE_MAX_BYTES,
    IMAGE_PIECE_BYTES,
    IMAGE_TIMEOUT_S,
    PLACE_TIMEOUT_S,
    POINT_DEVICE_TYPE,
    POINTS_TIMEOUT_S,
    PREALERT_TIMEOUT_S,
    RETRY_AFTER_MAX_S,
    RETRY_AFTER_MIN_S,
    SKI_PISTES_TIMEOUT_S,
    SKI_SNOW_SUMMARY_TIMEOUT_S,
    STREAM_HEARTBEAT_S,
    TOWNS_WEATHER_TIMEOUT_S,
    VIGILANCES_TIMEOUT_S,
    WEATHER_TIMEOUT_S,
)

HEALTH_PATH = "/v1/health"
VIGILANCES_PATH = "/v1/vigilances"
STREAM_PATH = "/v1/stream"
EARTHQUAKES_PATH = "/v1/earthquakes"
PREALERT_PATH = "/v1/experimental/prealert"
# The weather of the place and what the dashboard card shows (only when the option "Weather and card" is ticked).
POINT_PATH = "/v1/point"
# The rain of now, read again between two reads of the weather (ADR 0063 and 0082 of the API).
RAIN_SOON_PATH = "/v1/rain/soon"
TIDES_PATH = "/v1/tides"
# The window asked: two days ahead, as the instance gives without being asked, and the hours before now. The answer has the
# coefficients of its window alone, and that of the tide under way is the one of a high water of Brest up to fifteen hours ago
# (before a low water at Dunkerque); a longer fall is allowed for.
TIDES_BACK = timedelta(hours=18)
TIDES_AHEAD = timedelta(days=2)
TIDE_FIELD_PATH = "/v1/tides/field"
TIDE_FIELD_GRID_PATH = "/v1/tides/field/grid"
NORMALS_PATH = "/v1/climate/normals"
STATION_WIND_PATH = "/v1/stations/wind"
# The weather of the towns of the card's Map page, 40 places a request (ADR 0047 of the API).
POINTS_PATH = "/v1/points"
# The same weather, "now" only, for a fixed list of towns read before anyone asks, in one answer (ADR 0052 and 0089 of the API).
TOWNS_WEATHER_PATH = "/v1/towns/weather"
# The weather layers of the card's Map page: the forecast wind of the hour (three grids as images) and the buoys' measures.
WIND_FIELD_PATH = "/v1/wind/field"
SEA_BUOYS_PATH = "/v1/sea/buoys"
RADAR_PATH = "/v1/radar"
SPOTS_PATH = "/v1/surf/spots"
ACTIVITIES_PATH = "/v1/activities"
FOREST_FIRE_PATH = "/v1/forest-fire"
POLLEN_INDEX_PATH = "/v1/pollen-index"
SOIL_MOISTURE_PATH = "/v1/soil-moisture"
# What the nearest Météo-France station measured yesterday (the Normal? page of the card).
CLIMATE_RECENT_PATH = "/v1/climate/recent"
# The gases of the stranded sargassum (Madininair, Martinique; API ADR 0060).
SARGASSUM_GASES_PATH = "/v1/sargassum/gases"
# The solar eclipses of NASA's catalogue and what a place sees of each; one of them, with its clouds (API ADR 0061).
ECLIPSES_PATH = "/v1/sky/eclipses"
ECLIPSE_ID = re.compile(r"\d{4}-\d{2}-\d{2}")
# The stations of the card's Mountain page: their avalanche bulletin.
AVALANCHES_PATH = "/v1/avalanches"
# The snow on the ground of a station of the Mountain page, from its base to its top (ADR 0053).
SNOW_DEPTH_PATH = "/v1/snow/depth"
# The ski areas near a station of the Mountain page: the lowest and the highest end of their lifts, its altitudes when none is typed.
SKI_AREAS_PATH = "/v1/ski/areas"
# Every ski area in short, its lifts and the lowest and the highest end of them among it: the size of the ski areas of the Map page.
SKI_SNOW_SUMMARY_PATH = "/v1/ski/snow-summary"
# The high and low waters of the next two days at every beach of France, one answer for all: the tide of the pills of the Map page.
BEACH_TIDES_PATH = "/v1/beaches/tides"
# The runs of a ski area, their heights and the way their slope faces (ADR 0109): `SKI_PISTES_PATH/{area_id}`.
SKI_PISTES_PATH = "/v1/ski/pistes"
# The beaches of the card's Sea page: the monitored bathing sites near a spot (its forecast is `SPOTS_PATH/{spot_id}`).
SEA_PLACES_PATH = "/v1/sea/places"
BASEMAP_PATH = "/data/basemap"  # the website's, beside the API on the public server (vigie-web `docs/basemap.md`)
TIDE_PORTS_PATH = "/data/tide-ports.json"  # the website's too: ten ports, their gauges and two weeks of coefficients at once
# The card's Map page: every spot at once, its verdicts (the best of the next 24 hours) and the figures of the hour.
ACTIVITIES_OVERVIEW_PATH = "/v1/activities/overview"
SURF_OVERVIEW_PATH = "/v1/surf/overview"
# The card's Place page (ADR 0057): the known risks of the place, and the rivers and groundwater near it.
RISKS_PATH = "/v1/risks/place"
WATER_PATH = "/v1/water/levels"

# Decimals of the position sent to the API: about one metre. The stream rounds a followed point to four.
POSITION_DECIMALS = 5
PNG_SIGNATURE = bytes.fromhex("89504e470d0a1a0a")
VTID_SIGNATURE = b"VTID"


class VigieError(Exception):
    """Base class of the errors of the client."""

    retry_after_s: float | None = None  # the seconds the instance asked to wait (``Retry-After``), when it did


class VigieConnectionError(VigieError):
    """The instance could not be reached (refused, timed out, DNS)."""


class VigieResponseError(VigieError):
    """The instance answered, but not with what a Vigie API says."""


class VigieRateLimitedError(VigieResponseError):
    """The instance (or the server in front of it) asks to wait: HTTP 429, with the seconds of its ``Retry-After`` if it said."""

    def __init__(self, message: str, retry_after_s: float | None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class VigieNotFoundError(VigieResponseError):
    """The instance answered 404: for a place, nothing of that kind there (no tide inland), or a route it does not have."""


def seconds_asked(value: str | None) -> float | None:
    """The seconds of a ``Retry-After`` given in seconds; ``None`` for a date or nothing."""
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None


def later(seconds: float) -> float:
    """``seconds`` and up to a quarter more, at random: the installations the same outage turned down do not come back together."""
    return seconds * (1 + random.random() * 0.25)


def update_wait_s(err: VigieError) -> float | None:
    """The seconds to the next read of a coordinator after ``err``: what the instance asked, and a second more, or the client would
    still hold that read back. Even when it is shorter than the interval: a warning pushed meanwhile was held back too, and must not
    wait for the next round. ``None`` when nothing was asked: the interval."""
    return None if err.retry_after_s is None else max(RETRY_AFTER_MIN_S, err.retry_after_s + 1)


class CutRetry:
    """When a coordinator reads again after a failure: as long as the instance asked (``update_wait_s``), or, when it did not answer
    (no answer, too late, or an error 5xx that asks for no delay), sooner than the interval at first (``CUT_RETRY_MIN_S``, then twice as
    long each time, each installation at its own moment)."""

    def __init__(self) -> None:
        self._cuts = 0

    def answered(self) -> None:
        """An answer came: the next cut starts again from the shortest wait."""
        self._cuts = 0

    def wait_s(self, err: VigieError, interval: timedelta | None) -> float | None:
        """The seconds to the next read after ``err``; ``None``: the interval."""
        asked = update_wait_s(err)
        if asked is not None or interval is None or not isinstance(err, VigieConnectionError):
            return asked
        wait = later(CUT_RETRY_MIN_S * 2 ** min(self._cuts, 10))
        self._cuts += 1
        return wait if wait < interval.total_seconds() else None


def normalize_url(raw: str) -> str:
    """The address of an instance as it is stored: a scheme, a host, an optional path prefix, no trailing slash.

    ``vigie.local:8080`` becomes ``http://vigie.local:8080``. Raises ``ValueError`` for anything that is not an
    http(s) address with a host, and for an address that carries credentials, a query or a fragment.
    """
    text = raw.strip()
    if not text:
        raise ValueError("empty address")
    if "://" not in text:
        text = f"http://{text}"
    try:
        url = URL(text)
    except ValueError as err:
        raise ValueError("not an address") from err
    if url.scheme not in ("http", "https") or not url.host:
        raise ValueError("not an http(s) address")
    if url.user or url.password or url.raw_query_string or url.raw_fragment:
        raise ValueError("credentials, query and fragment are not accepted")
    return str(url).rstrip("/")


class VigieClient:
    """Reads a Vigie API instance with the session of Home Assistant."""

    def __init__(self, session: aiohttp.ClientSession, base_url: str) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        # By route, the moment (monotonic) before which the instance asked not to be asked again, and the error it answered with.
        self._not_before: dict[str, tuple[float, type[VigieError]]] = {}

    @property
    def base_url(self) -> str:
        """The address of the instance, without a trailing slash."""
        return self._base_url

    def _check_wait(self, path: str) -> None:
        """Raise, without asking, while the instance asked to wait for this route. The other routes are asked as usual: the wait of the
        weather of the towns must not hold back the warnings."""
        held = self._not_before.get(path)
        if held is None:
            return
        until, kind = held
        left = until - time.monotonic()
        if left > 0:
            message = f"{path}: the instance asked to wait"
            err = VigieRateLimitedError(message, left) if kind is VigieRateLimitedError else kind(message)
            err.retry_after_s = left
            raise err
        del self._not_before[path]

    def _refused(self, path: str, response: aiohttp.ClientResponse) -> None:
        """Raise when the instance (or the server in front of it) asks to come back later: a 429, or a 503 with a ``Retry-After``."""
        if response.status not in (429, 503):
            return
        wait = seconds_asked(response.headers.get("Retry-After"))
        if wait is not None:
            wait = later(min(wait, RETRY_AFTER_MAX_S))
            now = time.monotonic()
            self._not_before = {route: held for route, held in self._not_before.items() if held[0] > now}
            self._not_before[path] = (now + wait, VigieRateLimitedError if response.status == 429 else VigieConnectionError)
        if response.status == 429:
            raise VigieRateLimitedError(f"{path}: HTTP 429: asked too often", wait)
        if wait is not None:
            err = VigieConnectionError(f"{path}: HTTP 503")
            err.retry_after_s = wait
            raise err

    async def _get_json(self, path: str, params: dict[str, str] | list[tuple[str, str]] | None, timeout_s: float) -> Any:
        return (await self._get_tagged(path, params, timeout_s, None))[0]

    async def _get_tagged(
        self, path: str, params: dict[str, str] | list[tuple[str, str]] | None, timeout_s: float, etag: str | None
    ) -> tuple[Any, str | None]:
        """The JSON of a route and its ``ETag``. With ``etag``, it is sent back in ``If-None-Match``: a 304 (the answer held is still
        the current one) gives ``(None, etag)``."""
        self._check_wait(path)
        url = f"{self._base_url}{path}"
        headers = {"If-None-Match": etag} if etag else None
        try:
            timeout = aiohttp.ClientTimeout(total=timeout_s)
            async with self._session.get(url, params=params, headers=headers, timeout=timeout) as response:
                if response.status == 304 and etag:
                    return None, response.headers.get("ETag") or etag
                if response.status == 404:
                    raise VigieNotFoundError(f"{path}: HTTP 404: nothing there, or the instance is too old for this route")
                self._refused(path, response)
                if 400 <= response.status < 500:
                    raise VigieResponseError(f"{path}: HTTP {response.status}: this is not a Vigie API, or it is too old for this route")
                response.raise_for_status()
                return await response.json(content_type=None), response.headers.get("ETag")
        except VigieError:
            raise
        except aiohttp.ClientResponseError as err:
            raise VigieConnectionError(f"{path}: HTTP {err.status}") from err
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise VigieConnectionError(f"{path}: {type(err).__name__}: {err}") from err
        except ValueError as err:  # the body is not JSON
            raise VigieResponseError(f"{path}: the answer is not JSON") from err

    async def health(self) -> dict[str, Any]:
        """``GET /v1/health``. Raises ``VigieResponseError`` when the answer does not look like a Vigie API's."""
        payload = await self._get_json(HEALTH_PATH, None, HEALTH_TIMEOUT_S)
        if not isinstance(payload, dict) or not isinstance(payload.get("status"), str) or not isinstance(payload.get("version"), str):
            raise VigieResponseError("/v1/health: this does not look like a Vigie API")
        return payload

    async def vigilances(self, lat: float, lon: float, river_radius_km: float) -> Any:
        """``GET /v1/vigilances`` for a point: the raw JSON (the caller parses it)."""
        params = {
            "lat": f"{lat:.{POSITION_DECIMALS}f}",
            "lon": f"{lon:.{POSITION_DECIMALS}f}",
            "river_radius_km": f"{river_radius_km:g}",
        }
        return await self._get_json(VIGILANCES_PATH, params, VIGILANCES_TIMEOUT_S)

    async def earthquakes(self, lat: float, lon: float, radius_km: float, min_magnitude: float, hours: float) -> Any:
        """``GET /v1/earthquakes`` around a point: the raw JSON (the caller parses it). No weather is asked of the instance."""
        params = {
            "lat": f"{lat:.{POSITION_DECIMALS}f}",
            "lon": f"{lon:.{POSITION_DECIMALS}f}",
            "radius_km": f"{radius_km:g}",
            "min_magnitude": f"{min_magnitude:g}",
            "hours": f"{hours:g}",
        }
        return await self._get_json(EARTHQUAKES_PATH, params, EARTHQUAKES_TIMEOUT_S)

    async def prealert(self, lat: float, lon: float) -> Any:
        """``GET /v1/experimental/prealert`` for a point (experimental, unofficial): the raw JSON (the caller parses it).

        An instance that does not run the pre-alert answers 404, and a point outside Turkey 422: both raise ``VigieResponseError``.
        """
        params = {"lat": f"{lat:.{POSITION_DECIMALS}f}", "lon": f"{lon:.{POSITION_DECIMALS}f}"}
        return await self._get_json(PREALERT_PATH, params, PREALERT_TIMEOUT_S)

    def _position(self, lat: float, lon: float) -> dict[str, str]:
        return {"lat": f"{lat:.{POSITION_DECIMALS}f}", "lon": f"{lon:.{POSITION_DECIMALS}f}"}

    async def point(self, lat: float, lon: float, *, elevation_m: int | None = None, marine: bool = True) -> Any:
        """``GET /v1/point``, the full answer (not the compact one of the screens): the raw JSON.

        ``marine``: with the sea (the place of the entry); a station of the mountain asks without it. ``elevation_m``: the weather
        at that altitude instead of the one of the model's cell (an instance older than this parameter ignores it, and says so by
        leaving ``coordinates.elevation_m`` out)."""
        params = {**self._position(lat, lon), "compact": "false", "marine": "true" if marine else "false", "device_type": POINT_DEVICE_TYPE}
        if elevation_m is not None:
            params["elevation"] = str(elevation_m)
        return await self._get_json(POINT_PATH, params, WEATHER_TIMEOUT_S)

    async def rain_soon(self, lat: float, lon: float) -> Any:
        """``GET /v1/rain/soon`` for the place alone: the raw JSON. Read between two reads of the weather for the rain of now
        (``weather_data.with_rain_of_now``): the same sources and caches as `rain_nowcast` of ``/v1/point`` on the instance, and
        no weather provider asked."""
        at = f"{lat:.{POSITION_DECIMALS}f},{lon:.{POSITION_DECIMALS}f}"
        return await self._get_json(RAIN_SOON_PATH, {"at": at}, WEATHER_TIMEOUT_S)

    async def points(self, places: list[tuple[float, float]], *, hours: int, days: int) -> Any:
        """``GET /v1/points``: the weather of 1 to 40 places at once, in the order given (its ADR 0047)."""
        params = [("at", f"{lat:.4f},{lon:.4f}") for lat, lon in places] + [("hours", str(hours)), ("days", str(days))]
        return await self._get_json(POINTS_PATH, params, POINTS_TIMEOUT_S)

    async def towns_weather(self, etag: str | None = None) -> tuple[Any, str | None]:
        """``GET /v1/towns/weather``: the weather "now" of the API's list of towns, one answer for all (ADR 0052 of the API), and its
        ``ETag``. With the ``ETag`` of the answer held, ``(None, etag)`` while it has not changed (a 304, no body)."""
        return await self._get_tagged(TOWNS_WEATHER_PATH, None, TOWNS_WEATHER_TIMEOUT_S, etag)

    async def tides(self, lat: float, lon: float) -> Any:
        """``GET /v1/tides`` at a point, from ``TIDES_BACK`` before the hour under way to ``TIDES_AHEAD`` after it. Inland the instance
        answers 404 (``VigieNotFoundError``)."""
        start = datetime.fromtimestamp(time.time() // 3600 * 3600, tz=UTC) - TIDES_BACK
        window = {"start": start.strftime("%Y-%m-%dT%H:%M"), "days": str((TIDES_BACK + TIDES_AHEAD) / timedelta(days=1))}
        return await self._get_json(TIDES_PATH, {**self._position(lat, lon), **window}, WEATHER_TIMEOUT_S)

    async def tide_field(self) -> Any:
        """``GET /v1/tides/field``: metadata and astronomical arguments for the open-ocean tide grid (ADR 0104)."""
        return await self._get_json(TIDE_FIELD_PATH, None, WEATHER_TIMEOUT_S)

    async def tide_field_grid(self, bbox: str, version: str | None = None) -> bytes:
        """``GET /v1/tides/field/grid``: raw ``vtid-1`` binary harmonic grid slice for a bounding box."""
        params: dict[str, str] = {"bbox": bbox}
        if version is not None:
            params["v"] = version
        return await self._get_binary(TIDE_FIELD_GRID_PATH, params, VTID_SIGNATURE, "a vtid-1 grid")

    async def tide_ports(self) -> Any:
        """``GET /data/tide-ports.json``: the high and low waters of ten ports of France, what their gauges measure on top and two
        weeks of coefficients, which the website puts together from this API (some twenty reads of ``/v1/tides``: one here). An API
        without the website answers 404."""
        return await self._get_json(TIDE_PORTS_PATH, None, WEATHER_TIMEOUT_S)

    async def climate_normals(self, lat: float, lon: float) -> Any:
        """``GET /v1/climate/normals`` of the month at a point (France and its overseas territories; elsewhere `outside_coverage`)."""
        return await self._get_json(NORMALS_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def station_wind(self, west: float, south: float, east: float, north: float, *, limit: int | None = None) -> Any:
        """``GET /v1/stations/wind`` of a box: the wind measured now by the Météo-France stations in it (the strongest
        ``limit`` of them; the instance's default without it)."""
        params = {"bbox": f"{west:.3f},{south:.3f},{east:.3f},{north:.3f}"}
        if limit is not None:
            params["limit"] = str(limit)
        return await self._get_json(STATION_WIND_PATH, params, WEATHER_TIMEOUT_S)

    async def sea_buoys(self) -> Any:
        """``GET /v1/sea/buoys``: the last measures of the offshore buoys (waves, sea, wind)."""
        return await self._get_json(SEA_BUOYS_PATH, None, WEATHER_TIMEOUT_S)

    async def wind_field(self) -> Any:
        """``GET /v1/wind/field``: the grids of the forecast wind of the hour, each an image (the instance's ADR 0038)."""
        return await self._get_json(WIND_FIELD_PATH, None, WEATHER_TIMEOUT_S)

    async def wind_field_image(self, level: str, stamp: str) -> bytes:
        """One image of ``wind_field`` (``/v1/wind/field/{level}/{stamp}.png``), its bytes as sent: a PNG or an error."""
        return await self._get_png(f"{WIND_FIELD_PATH}/{quote(level, safe='')}/{quote(stamp, safe='')}.png")

    async def radar(self, area: str) -> Any:
        """``GET /v1/radar/{area}``: the last images the radars measured over an area, every 5 minutes, and their legend."""
        return await self._get_json(f"{RADAR_PATH}/{quote(area, safe='')}", None, WEATHER_TIMEOUT_S)

    async def radar_tile(self, area: str, epoch: int, z: int, x: int, y: int) -> bytes:
        """One 256 px tile of an image of ``radar`` (``/v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png``)."""
        return await self._get_png(f"{RADAR_PATH}/{quote(area, safe='')}/tiles/{int(epoch)}/{int(z)}/{int(x)}/{int(y)}.png")

    async def _get_png(self, path: str) -> bytes:
        """An image of the instance, its bytes as sent: a PNG or an error."""
        return await self._get_binary(path, None, PNG_SIGNATURE, "a PNG image")

    async def _get_binary(
        self, path: str, params: dict[str, str] | None, signature: bytes, expected: str
    ) -> bytes:
        """A binary payload of the instance, bounded and verified by its leading magic bytes."""
        self._check_wait(path)
        headers = {"Accept": "application/octet-stream"} if signature == VTID_SIGNATURE else None
        try:
            async with self._session.get(
                f"{self._base_url}{path}",
                params=params,
                headers=headers,
                timeout=aiohttp.ClientTimeout(total=IMAGE_TIMEOUT_S),
            ) as response:
                if response.status == 404:
                    raise VigieNotFoundError(f"{path}: HTTP 404: nothing there, or the instance is too old for this route")
                self._refused(path, response)
                if 400 <= response.status < 500:
                    raise VigieResponseError(f"{path}: HTTP {response.status}")
                response.raise_for_status()
                # Every piece until the end: read(n) gives only the pieces already there, a part of the body over a network.
                body = bytearray()
                async for piece in response.content.iter_chunked(IMAGE_PIECE_BYTES):
                    body += piece
                    if len(body) > IMAGE_MAX_BYTES:
                        break
        except VigieError:
            raise
        except aiohttp.ClientResponseError as err:
            raise VigieConnectionError(f"{path}: HTTP {err.status}") from err
        except (aiohttp.ClientError, TimeoutError, OSError) as err:
            raise VigieConnectionError(f"{path}: {type(err).__name__}: {err}") from err
        if len(body) > IMAGE_MAX_BYTES or not body.startswith(signature):
            raise VigieResponseError(f"{path}: the answer is not {expected}")
        return bytes(body)

    async def surf_spots(self) -> Any:
        """``GET /v1/surf/spots``: the spots of the instance (the card offers the nearest ones)."""
        return await self._get_json(SPOTS_PATH, None, WEATHER_TIMEOUT_S)

    async def activities(self, spot_id: str) -> Any:
        """``GET /v1/activities/{spot_id}``: the verdicts of a spot, hour by hour, with its tide and the coastal warnings."""
        return await self._get_json(f"{ACTIVITIES_PATH}/{quote(spot_id, safe='')}", None, WEATHER_TIMEOUT_S)

    async def surf_forecast(self, spot_id: str) -> Any:
        """``GET /v1/surf/spots/{spot_id}?days=2``: the forecast of a spot hour by hour (waves, swell, wind and how it blows to the
        shore, tide, the rating of ours), and the spot's facing, bottom and lifeguards. Three days: the Surf page draws 72 hours."""
        return await self._get_json(f"{SPOTS_PATH}/{quote(spot_id, safe='')}", {"days": "3"}, WEATHER_TIMEOUT_S)

    async def surf_seabed(self, spot_id: str) -> Any:
        """``GET /v1/surf/spots/{spot_id}/seabed``: the sea floor under a spot, five profiles read in a survey of 2020-2022 (an
        instance older than this route answers 404, and a spot outside the survey ``not_surveyed``)."""
        return await self._get_json(f"{SPOTS_PATH}/{quote(spot_id, safe='')}/seabed", None, WEATHER_TIMEOUT_S)

    async def bathing_sites(self, lat: float, lon: float, radius_km: float) -> Any:
        """``GET /v1/sea/places?type=bathing`` around a point: the monitored bathing sites, nearest first, with the class of their
        water over four years (the French coast; an instance older than this route answers 404)."""
        params = {"type": "bathing", "near_lat": f"{lat:.{POSITION_DECIMALS}f}", "near_lon": f"{lon:.{POSITION_DECIMALS}f}", "radius_km": f"{radius_km:g}", "limit": "20"}
        return await self._get_json(SEA_PLACES_PATH, params, WEATHER_TIMEOUT_S)

    async def activities_overview(self) -> Any:
        """``GET /v1/activities/overview``: every spot's four activities in short (the best verdict of the next 24 hours, the
        verdict of the hour, the best slot), with the official coastal warnings."""
        return await self._get_json(ACTIVITIES_OVERVIEW_PATH, None, WEATHER_TIMEOUT_S)

    async def surf_overview(self) -> Any:
        """``GET /v1/surf/overview``: every spot's hour under way (swell, wind, tide) and its best slot of the next three days."""
        return await self._get_json(SURF_OVERVIEW_PATH, None, WEATHER_TIMEOUT_S)

    async def sea_places(self, offset: int, limit: int) -> Any:
        """``GET /v1/sea/places``, one page of the whole catalogue (ports, slipways, anchorages, dive and bathing sites of the
        French coast), by kind and name (an instance older than this route answers 404)."""
        return await self._get_json(SEA_PLACES_PATH, {"limit": str(limit), "offset": str(offset)}, WEATHER_TIMEOUT_S)

    async def basemap_style(self, theme: str) -> Any:
        """``GET /data/basemap/{theme}.json``: the style of the website's maps (``dark`` or ``light``), OpenFreeMap's with Vigie's
        own tiles at low zooms when the website has them (vigie-web ``docs/basemap.md``). An API without the website answers
        404."""
        return await self._get_json(f"{BASEMAP_PATH}/{quote(theme, safe='')}.json", None, WEATHER_TIMEOUT_S)

    async def forest_fire(self, lat: float, lon: float) -> Any:
        """``GET /v1/forest-fire``: the forest fire danger of the department of a point (Météo-France, June to September).

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(FOREST_FIRE_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def pollen_index(self, lat: float, lon: float) -> Any:
        """``GET /v1/pollen-index``: the pollen index of the commune of a point (Atmo France, metropolitan France and Corsica).

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(POLLEN_INDEX_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def soil_moisture(self, lat: float, lon: float) -> Any:
        """``GET /v1/soil-moisture``: the moisture of the soil at the cell of a point (Météo-France SIM2, metropolitan France).

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(SOIL_MOISTURE_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def climate_recent(self, lat: float, lon: float) -> Any:
        """``GET /v1/climate/recent?days=1``: the last day the nearest Météo-France station measured (France and its overseas territories).

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(CLIMATE_RECENT_PATH, {**self._position(lat, lon), "days": "1"}, WEATHER_TIMEOUT_S)
    async def sargassum_gases(self, lat: float, lon: float) -> Any:
        """``GET /v1/sargassum/gases``: the gases of the stranded sargassum near a point (Madininair, Martinique).

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(SARGASSUM_GASES_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def eclipses(self, lat: float, lon: float) -> Any:
        """``GET /v1/sky/eclipses``: the solar eclipses of this year and the nine next, and what the point sees of each.

        An instance older than this route answers 404 (``VigieNotFoundError``)."""
        return await self._get_json(ECLIPSES_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def eclipse(self, eclipse_id: str, lat: float, lon: float) -> Any:
        """``GET /v1/sky/eclipses/{date}``: one eclipse seen from the point, its contacts, the disc and the clouds of its maximum.

        ``eclipse_id`` is the date of the eclipse (``YYYY-MM-DD``) as the list gives it; anything else is refused here."""
        if not ECLIPSE_ID.fullmatch(eclipse_id):
            raise VigieResponseError(f"Not an eclipse date: {eclipse_id!r}")
        return await self._get_json(f"{ECLIPSES_PATH}/{eclipse_id}", self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def avalanches(self, lat: float, lon: float) -> Any:
        """``GET /v1/avalanches`` at a point: the official bulletins in force there (an instance older than this route answers 404)."""
        return await self._get_json(AVALANCHES_PATH, self._position(lat, lon), WEATHER_TIMEOUT_S)

    async def snow_depth(self, lat: float, lon: float, base_m: int, top_m: int) -> Any:
        """``GET /v1/snow/depth``: the snow on the ground from the base to the top of a station (Météo-France's snow model of the
        massif, and the nearest snow station that measured). An instance older than this route answers 404."""
        params = {**self._position(lat, lon), "base_m": str(base_m), "top_m": str(top_m)}
        return await self._get_json(SNOW_DEPTH_PATH, params, WEATHER_TIMEOUT_S)

    async def ski_areas(self, lat: float, lon: float, radius_km: float, limit: int) -> Any:
        """``GET /v1/ski/areas`` around a point: the ski areas within ``radius_km`` of it, nearest first, each with the lowest and the
        highest end of its lifts (``foot_m``, ``top_m``). An instance older than this route answers 404."""
        params = {
            "near_lat": f"{lat:.{POSITION_DECIMALS}f}",
            "near_lon": f"{lon:.{POSITION_DECIMALS}f}",
            "radius_km": f"{radius_km:g}",
            "limit": str(limit),
        }
        return await self._get_json(SKI_AREAS_PATH, params, WEATHER_TIMEOUT_S)

    async def ski_snow_summary(self) -> Any:
        """``GET /v1/ski/snow-summary``: every ski area of ``GET /v1/ski/areas`` in short, one answer for all, with its lifts
        (``lifts``), the lowest and the highest end of them (``foot_m``, ``top_m``) and the snow there. An instance older than
        this route answers 404."""
        return await self._get_json(SKI_SNOW_SUMMARY_PATH, None, SKI_SNOW_SUMMARY_TIMEOUT_S)

    async def beach_tides(self) -> Any:
        """``GET /v1/beaches/tides``: the high and low waters at every beach of France, the beaches of one gauge sharing their curve. An
        instance older than this route answers 404."""
        return await self._get_json(BEACH_TIDES_PATH, None, SKI_SNOW_SUMMARY_TIMEOUT_S)

    async def ski_pistes(self, area_id: str) -> Any:
        """``GET /v1/ski/pistes/{area_id}``: the runs of a ski area, each with its highest and lowest point and the way its slope faces
        (``status`` ``outside_coverage`` for an area the instance has no runs of). An instance older than this route answers 404."""
        return await self._get_json(f"{SKI_PISTES_PATH}/{quote(area_id, safe='')}", None, SKI_PISTES_TIMEOUT_S)

    async def place_risks(self, lat: float, lon: float) -> Any:
        """``GET /v1/risks/place``: the known risks of a place in France (Géorisques). An instance older than this route answers 404."""
        return await self._get_json(RISKS_PATH, self._position(lat, lon), PLACE_TIMEOUT_S)

    async def water_levels(self, lat: float, lon: float) -> Any:
        """``GET /v1/water/levels``: the rivers and groundwater near a place in France (Hub'Eau). An instance older than this
        route answers 404."""
        return await self._get_json(WATER_PATH, self._position(lat, lon), PLACE_TIMEOUT_S)

    def stream_url(self) -> str:
        """The WebSocket address of the push stream."""
        url = URL(self._base_url)
        scheme = "wss" if url.scheme == "https" else "ws"
        return str(url.with_scheme(scheme).with_path(f"{url.path.rstrip('/')}{STREAM_PATH}"))

    def connect_stream(self) -> Any:
        """Open the push stream (an async context manager): the caller follows its point on it."""
        return self._session.ws_connect(self.stream_url(), heartbeat=STREAM_HEARTBEAT_S)
