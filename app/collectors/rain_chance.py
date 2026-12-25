"""The chance of rain of a point in France: the European ensemble's, asked by its name (ADR 0119).

``precipitation_probability`` of Open-Meteo is the share of the members of one ensemble with at least 0.1 mm in the hour. Asked without
a model (``best_match``), our own instance answered with the 51 members of ECMWF for most of France and with the 31 members of NOAA's
GEFS along the Atlantic coast and in the south (13 of 92 stations of Météo-France, Brest and Biarritz among the towns), where the two
were compared: with as much rain found one to five days ahead, 47 % of the American alarms were false and 40 % of the European ones (the
figures, their limits and the method are in the ADR). Its values also stopped after about ten days, where ECMWF's cover the fourteen.

So inside the box where the Météo-France models give the weather, the chance of the days and of the hours is asked of ``ecmwf_ifs025`` in
one small request per cell, kept in an entry of its own (``RainChanceReader``) and set on the parts of ``best_match`` each time they are
read. Nothing else of them changes. Only our own instance is asked, never the public API: an install without one keeps ``best_match``'s
chance, and so does an hour or a day ECMWF has no value for.
"""

from __future__ import annotations

import asyncio
import logging
from collections import OrderedDict
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from app import clock
from app.collectors.grid import coord_str
from app.collectors.meteo_gateway import in_piaf_box
from app.collectors.open_meteo_hosts import get_for_a_shadow
from app.models.schemas import DailyForecast, HourlyWeatherPoint

if TYPE_CHECKING:
    from app.collectors.weather import OpenMeteoCollector

log = logging.getLogger("vigie.collectors")

# The key under which Open-Meteo gives the chance computed from ECMWF's ensemble (the values of this model alone, not an ensemble API).
RAIN_CHANCE_MODEL = "ecmwf_ifs025"
# ECMWF runs every 6 hours; read as often as the days of the forecast, so that a new run is not waited for longer than they are.
RAIN_CHANCE_TTL_S = 3600.0
# A chance that could not be read again still stands for this long (as long as the hours of the forecast are kept), rather than giving
# way to another ensemble's for a few minutes.
RAIN_CHANCE_KEEP_S = 6 * 3600.0
# A failed read is not made again before this delay in its cell.
RAIN_CHANCE_RETRY_S = 300.0
# The most a caller waits for the chance, the queue of the instance included: the weather is not held up for this one value. The read goes
# on without the caller, for the next one. The instance is slow in the minutes after it rewrites a large model (``open_meteo_hosts.py``).
RAIN_CHANCE_WAIT_S = 1.0
# The cells kept, about 2 kB each: the 600 read ahead and those the visitors ask.
RAIN_CHANCE_MAX_CELLS = 2048
_WARN_EVERY_S = 3600.0
_UNKNOWN = 255


@dataclass(frozen=True)
class RainChance:
    """The chance of rain of a cell (%), by the start of the hour (UTC epoch) and by local day; a missing value is unknown."""

    read_at: float
    first_hour: int = 0
    hours: bytes = b""  # one per hour from ``first_hour``; ``_UNKNOWN`` where there is none
    days: Mapping[str, int] = field(default_factory=dict)

    def of_hour(self, start_utc: int) -> Optional[int]:
        index, rest = divmod(start_utc - self.first_hour, 3600)
        if rest or not 0 <= index < len(self.hours):
            return None
        return None if self.hours[index] == _UNKNOWN else self.hours[index]


def rain_chance_params(lat: float, lon: float, forecast_days: int, past_hours: int) -> dict[str, str]:
    """The request of the chance alone. No altitude: it is not corrected for it, and every altitude asked at a place gets the same one."""
    return {
        "latitude": coord_str(lat),
        "longitude": coord_str(lon),
        "timezone": "auto",
        "models": RAIN_CHANCE_MODEL,
        "daily": "precipitation_probability_max",
        "hourly": "precipitation_probability",
        "forecast_days": str(forecast_days),
        "forecast_hours": str(forecast_days * 24),
        "past_hours": str(past_hours),
    }


def _percent(value: Any) -> Optional[int]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return int(round(min(100.0, max(0.0, value))))


def parse_rain_chance(payload: Any, read_at: float) -> RainChance:
    """An answer of ``rain_chance_params``. Raises ``ValueError`` when it has no chance at all.

    The value of an hour is for the hour that ends at its label (Open-Meteo's "preceding hour"): it is kept under the start of that hour,
    as ``precipitation_probability_pct`` is served (ADR 0080)."""
    if not isinstance(payload, dict) or not isinstance(payload.get("utc_offset_seconds"), (int, float)):
        raise ValueError("no answer of Open-Meteo")
    offset = int(payload["utc_offset_seconds"])

    def series(block: str, variable: str) -> list[tuple[str, int]]:
        found = payload.get(block)
        times, values = (found.get("time"), found.get(variable)) if isinstance(found, dict) else (None, None)
        if not isinstance(times, list) or not isinstance(values, list):
            return []
        return [(str(time), pct) for time, pct in zip(times, map(_percent, values), strict=False) if pct is not None]

    by_start = {
        int(datetime.fromisoformat(time).replace(tzinfo=timezone.utc).timestamp()) - offset - 3600: pct
        for time, pct in series("hourly", "precipitation_probability")
    }
    days = dict(series("daily", "precipitation_probability_max"))
    if not by_start or not days:
        raise ValueError(f"no chance of rain of {RAIN_CHANCE_MODEL}")
    first = min(by_start)
    if max(by_start) - first > 40 * 86_400:
        raise ValueError("hours of the chance of rain out of any forecast")
    hours = bytes(by_start.get(start, _UNKNOWN) for start in range(first, max(by_start) + 3600, 3600))
    return RainChance(read_at=read_at, first_hour=first, hours=hours, days=days)


def with_rain_chance_of_days(daily: dict[str, Any], chance: Optional[RainChance]) -> dict[str, Any]:
    """The "daily" part (or a bundle) with the chance of each day ``chance`` has; the part itself when there is nothing to set."""
    if chance is None:
        return daily
    days = [
        day.model_copy(update={"rain_probability_pct": chance.days[day.date]})
        if isinstance(day, DailyForecast) and day.date in chance.days
        else day
        for day in daily.get("daily_10d") or []
    ]
    return {**daily, "daily_10d": days}


def with_rain_chance_of_hours(hourly: dict[str, Any], chance: Optional[RainChance]) -> dict[str, Any]:
    """The hourly part with the chance of each hour ``chance`` has; the part itself when there is nothing to set."""
    if chance is None:
        return hourly

    def of(point: Any) -> Any:
        pct = chance.of_hour(point.time_utc) if isinstance(point, HourlyWeatherPoint) else None
        return point if pct is None else point.model_copy(update={"precipitation_probability_pct": pct})

    return {**hourly, **{key: [of(point) for point in hourly.get(key) or []] for key in ("hourly_all", "medium_hours")}}


class RainChanceReader:
    """ECMWF's chance of rain by cell of the forecast grid, read on our own instance and kept (see the head of the file).

    Apart from the cache and the circuit of the collector: a read that fails counts for neither, and does not set the instance aside."""

    def __init__(self, collector: "OpenMeteoCollector", forecast_days: int, past_hours: int) -> None:
        self._collector = collector
        self._forecast_days = forecast_days
        self._past_hours = past_hours
        self._kept: OrderedDict[tuple[float, float], RainChance] = OrderedDict()
        self._failed_until: dict[tuple[float, float], float] = {}
        self._reading: dict[tuple[float, float], asyncio.Task[None]] = {}
        self._warned_until = float("-inf")

    async def at(self, lat: float, lon: float) -> Optional[RainChance]:
        """The chance of the cell ``lat, lon`` (a node of the grid), or ``None`` where it stays ``best_match``'s. Never raises, and never
        takes longer than ``RAIN_CHANCE_WAIT_S``."""
        if not self._collector.self_hosted or not in_piaf_box(lat, lon):
            return None
        cell = (lat, lon)
        kept = self._kept.get(cell)
        now = clock.monotonic()
        if (kept is None or now - kept.read_at >= RAIN_CHANCE_TTL_S) and now >= self._failed_until.get(cell, now):
            reading = self._reading.get(cell)
            if reading is None:
                reading = self._reading[cell] = asyncio.create_task(self._read(cell))
            await asyncio.wait({reading}, timeout=RAIN_CHANCE_WAIT_S)
            kept = self._kept.get(cell)
        if kept is None or clock.monotonic() - kept.read_at >= RAIN_CHANCE_KEEP_S:
            return None
        return kept

    async def _read(self, cell: tuple[float, float]) -> None:
        """One read of a cell, shared by its callers and made to the end without them; its failure is kept, never raised."""
        try:
            params = rain_chance_params(*cell, self._forecast_days, self._past_hours)
            client = self._collector._http_client()
            response = await get_for_a_shadow(self._collector, client, self._collector.BASE_URL, params)
            self._kept[cell] = parse_rain_chance(response.json(), clock.monotonic())
        except Exception as exc:
            now = clock.monotonic()
            self._failed_until = {key: until for key, until in self._failed_until.items() if until > now}
            self._failed_until[cell] = now + RAIN_CHANCE_RETRY_S
            if now >= self._warned_until:  # once an hour at most: an instance that does not have the model fails in every cell
                self._warned_until = now + _WARN_EVERY_S
                # The type alone for an error of the network: its text has the address and the place asked.
                why = str(exc) if type(exc) is ValueError else type(exc).__name__
                log.warning("open_meteo: the European chance of rain could not be read (%s)", why)
        else:
            self._failed_until.pop(cell, None)
            self._kept.move_to_end(cell)
            while len(self._kept) > RAIN_CHANCE_MAX_CELLS:
                self._kept.popitem(last=False)
        finally:
            self._reading.pop(cell, None)
