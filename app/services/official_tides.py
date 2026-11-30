"""Which official tide prediction answers a point of ``GET /v1/tides``, if any (ADR 0073).

- **Norway**: Kartverket, for a point inside ``NORWAY_BOXES`` (ours: where Kartverket is asked; Kartverket itself says whether the
  position is in one of its tidal zones, ``Position outside area`` otherwise).
- **United States**: NOAA CO-OPS, at its harmonic prediction station nearest to the point, when it is within ``COOPS_RADIUS_KM``
  (ours: a station further away can be in another harbour or bay, whose tide comes earlier or later).
- Anywhere else, or when the service does not cover the point, fails or does not hold the window asked: the model of ADR 0015, and
  ``prediction.reason`` says why.
"""

from __future__ import annotations

from typing import Literal, NamedTuple, Optional

from app.collectors.official_tides import NotCovered, OfficialTide
from app.services.geodesy import haversine_km

# (south, north, west, east): the mainland coast of Norway and Svalbard. A box of ours that decides only whether Kartverket is asked.
NORWAY_BOXES = ((57.5, 71.5, 4.0, 31.5), (74.0, 81.0, 10.0, 35.0))
# A CO-OPS harmonic station further than this from the point is not used (ours, a setting: not a property of the predictions).
COOPS_RADIUS_KM = 10.0

Reason = Literal["not_asked", "outside_coverage", "outside_window", "unavailable"]


class Resolved(NamedTuple):
    """The official prediction for a point, or why there is none (``source``: the service that was asked, if one was)."""

    tide: Optional[OfficialTide]
    reason: Optional[Reason]
    source: Optional[str] = None
    detail: Optional[str] = None  # the service's own words when it said why (``Position outside area``)


NOT_ASKED = Resolved(None, "not_asked")


def in_norway(lat: float, lon: float) -> bool:
    return any(south <= lat <= north and west <= lon <= east for south, north, west, east in NORWAY_BOXES)


def _answered(answer: object, source: str) -> Resolved:
    if isinstance(answer, OfficialTide):
        return Resolved(answer, None, source)
    if isinstance(answer, NotCovered):
        return Resolved(None, "outside_coverage", source, answer.reason)
    return Resolved(None, "unavailable", source)


async def resolve(kartverket: Optional[object], coops: Optional[object], lat: float, lon: float) -> Resolved:
    """The official prediction that answers ``lat, lon``: Kartverket in Norway, CO-OPS near one of its harmonic stations."""
    if kartverket is not None and in_norway(lat, lon):
        try:
            return _answered(await kartverket.prediction(lat, lon), "kartverket_tides")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001 - a failing service never fails the tide: the model answers
            return Resolved(None, "unavailable", "kartverket_tides")
    if coops is not None:
        try:
            stations = await coops.stations()  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return Resolved(None, "unavailable", "coops_tides")
        nearest = min(stations, key=lambda s: haversine_km(lat, lon, s.lat, s.lon), default=None)
        if nearest is not None and haversine_km(lat, lon, nearest.lat, nearest.lon) <= COOPS_RADIUS_KM:
            try:
                return _answered(await coops.prediction(nearest), "coops_tides")  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001
                return Resolved(None, "unavailable", "coops_tides")
    return Resolved(None, "outside_coverage")
