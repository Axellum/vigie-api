"""The ground stations of other countries' national weather services, read for the wind they measure now (ADR 0065).

``GET /v1/stations/wind`` lists the wind measured by Météo-France's stations (``meteofrance_obs``, every 6 minutes) and, beside
them, by the networks of other national services that publish their stations every 10 minutes or less under an open licence.
Each network is a collector of its own, whose provider id is also its credit key; each answers the same shape as the 6-minute
package of Météo-France (``StationReading``, with the station's name and altitude when its service gives them), so that the map
reads every network the same way.

What every network keeps:

- **One request for the whole network each time it publishes** (every 10 minutes), and the list of its stations (names,
  positions, altitudes) at most once a day when the observations do not carry them: never a request per station when the service
  offers one for all of them.
- **The service's own words**: a value the service did not send is ``None``, never a default; a station without a position is
  never placed; a station whose anemometer sent nothing is left out, as for Météo-France.
- **A station id that says its network**: the service's own code after the country (``CH-ABO``), so that no code of one network
  is mistaken for one of another (Météo-France keeps its 8-digit codes).
"""

from __future__ import annotations

from abc import abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional

from app.collectors.base import BaseCollector
from app.collectors.meteofrance_obs import MAX_AIR_C, MAX_PRESSURE_HPA, MAX_WIND_KMH, MIN_AIR_C, LatestStations

# A network publishes every 10 minutes: one read a publication.
TEN_MINUTES_S = 600
# The list of the stations of a network changes a few times a year: read once a day.
STATION_LIST_TTL_S = 86_400


@dataclass(frozen=True)
class StationNetwork:
    """What an answer says of a network: its credit key (also its provider id), its service, its country and its licence."""

    source: str
    provider: str
    country: str  # ISO 3166-1 alpha-2 of the country whose network it is
    licence: str


def temperature(celsius: Optional[float]) -> Optional[float]:
    """An air temperature (°C, to 0.1), or ``None`` for a missing one or one no station can measure."""
    return None if celsius is None or not MIN_AIR_C <= celsius <= MAX_AIR_C else round(celsius, 1)


def pressure(hpa: Optional[float]) -> Optional[float]:
    """A pressure at sea level (hPa, to 0.1), or ``None`` for a missing one or one no station can measure."""
    return None if hpa is None or not 800.0 < hpa <= MAX_PRESSURE_HPA else round(hpa, 1)


def station_id(country: str, native: str) -> str:
    """The id of a station of another country's network: the country, then the service's own code (``CH-ABO``)."""
    return f"{country}-{native.strip()}"


def kmh(value: Optional[float], factor: float = 1.0) -> Optional[float]:
    """A speed in km/h (``value * factor``, rounded to 0.1), or ``None`` for a missing one, a negative one or one over ``MAX_WIND_KMH``."""
    if value is None or not 0 <= value * factor <= MAX_WIND_KMH:
        return None
    return round(value * factor, 1)


def direction(degrees: Optional[float], speed_kmh: Optional[float]) -> Optional[int]:
    """The direction the wind blows from (0..359), or ``None`` when it is missing, out of range or the wind is calm."""
    if degrees is None or speed_kmh is None or speed_kmh == 0 or not 0 <= degrees <= 360:
        return None
    return int(round(degrees)) % 360


def position(lat: Optional[float], lon: Optional[float]) -> tuple[Optional[float], Optional[float]]:
    """A position as the service gives it (rounded to 5 decimals), or ``(None, None)`` when it is not a place."""
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None, None
    return round(lat, 5), round(lon, 5)


class StationNetworkCollector(BaseCollector[Any]):
    """A national network of ground stations: ``fetch_latest`` answers its latest observations as ``LatestStations``."""

    network: StationNetwork
    # One publication more: the map does not wait for the slowest of the networks. Each reading carries its time (``measured_utc``)
    # and leaves the map once it is too old, whatever this says (ADR 0112).
    refresh_behind_s = float(TEN_MINUTES_S)
    # What an instance must set to read a network that needs something (a key); ``None`` for a network that needs nothing.
    off_reason: Optional[str] = None

    @classmethod
    def configured(cls, env: Optional[Mapping[str, str]] = None) -> bool:
        """Whether this instance has what the network needs (a key): always, for a network that needs nothing."""
        return True

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> StationNetworkCollector:
        """The collector, with what the environment gives it."""
        return cls()

    @abstractmethod
    async def fetch_latest(self) -> LatestStations:
        """The latest observation of each station of the network that measured the wind, placed and named."""
