"""The tide gauges of other countries' national services, read for the sea level they measure now (ADR 0072).

``GET /v1/stations/sea-level`` lists the latest water level measured by the tide gauges of national services that publish them
under an open licence, every 10 minutes or less. Each network is a collector of its own, whose provider id is also its credit key;
each answers the same shape (``GaugeReading``): the measured level, in metres, against the reference the service measures it from,
and, when the service publishes it with its measures, its own predicted tide for the same time.

What every network keeps:

- **One request for the whole network each time it publishes**, and the list of its gauges (names, positions) at most once a
  day when the observations do not carry them: never a request per gauge when the service offers one for all of them.
- **The service's own words**: a value the service did not send is ``None``, never a default; a gauge without a position is
  never placed; a gauge that measured nothing is left out. Nothing is converted but the unit (to metres). The level is never
  moved from one reference to another: ``datum`` says the one the service used.
- **A gauge id that says its network**: the service's own code after the country (``DK-30336``).
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, NamedTuple, Optional

from app.collectors.base import BaseCollector

# A network publishes every 10 minutes: one read a publication.
TEN_MINUTES_S = 600
# The list of the gauges of a network changes a few times a year: read once a day.
GAUGE_LIST_TTL_S = 86_400


@dataclass(frozen=True)
class SeaLevelNetwork:
    """What an answer says of a network: its credit key (also its provider id), its service, its country, its licence and the
    reference of its levels."""

    source: str
    provider: str
    country: str  # ISO 3166-1 alpha-2 of the country whose network it is
    licence: str
    datum: str  # the reference the service measures the level from, as it names it


class GaugeReading(NamedTuple):
    """The latest measure of one tide gauge, as its service gave it."""

    gauge_id: str
    measured_utc: int
    level_m: float
    lat: float
    lon: float
    name: Optional[str] = None
    predicted_m: Optional[float] = None  # the service's own predicted tide for the same time and reference


class LatestGauges(NamedTuple):
    """The latest reading of each gauge of a network, and whether it comes from a cache that could not be refreshed."""

    readings: dict[str, GaugeReading]
    stale: bool = False


def gauge_id(country: str, native: str) -> str:
    """The id of a gauge: the country, then the service's own code (``DK-30336``)."""
    return f"{country}-{native.strip()}"


# Ours: the widest tide of the world is about 16 m, and a storm surge adds under 14 m. More, over or under the datum, is a filler.
MAX_LEVEL_M = 20.0


def metres(value: Optional[float], factor: float) -> Optional[float]:
    """A height in metres (``value * factor``, to the millimetre), or ``None`` for a missing one or one no sea has (``MAX_LEVEL_M``)."""
    if value is None or abs(value * factor) > MAX_LEVEL_M:
        return None
    return round(value * factor, 3)


def position(lat: Optional[float], lon: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    """A position as the service gives it (rounded to 5 decimals), or ``(None, None)`` when it is not a place."""
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    return round(lat, 5), round(lon, 5)


class SeaLevelNetworkCollector(BaseCollector[Any]):
    """A national network of tide gauges: ``fetch_latest`` answers the latest measure of each gauge as ``LatestGauges``."""

    network: SeaLevelNetwork

    @classmethod
    def configured(cls, env: Optional[Mapping[str, str]] = None) -> bool:
        """Whether this instance has what the network needs: always, for a network that needs nothing."""
        return True

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> SeaLevelNetworkCollector:
        """The collector, with what the environment gives it."""
        return cls()

    @abstractmethod
    async def fetch_latest(self) -> LatestGauges:
        """The latest measure of each gauge of the network, placed."""
