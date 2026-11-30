"""The sea level measured now by every tide gauge of a box (``GET /v1/stations/sea-level``), for a map: the tide gauges of other
countries' national services (ADR 0072).

Each network (``app/collectors/sea_level_networks.py``) is read once each time it publishes, for the whole network, and gives the
name and position of its gauges itself. The networks are asked together; one that fails leaves the others answering. Only gauges
with a measure at most ``MAX_AGE_S`` old are listed. The level and the predicted tide are the service's own; the age of a measure and
the surge (the level minus the predicted tide) are calculated here.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Optional

from app.attribution import credit_text
from app.collectors import sea_level_registry
from app.collectors.sea_level_networks import LatestGauges, SeaLevelNetwork
from app.models.sea_level import SeaLevelGauge, SeaLevelMap
from app.models.stations import StationNetworkStatus
from app.services.fires import SCALE, Box
from app.services.stations import MAX_AGE_S, MAX_AHEAD_S

NOTE = (
    "Every tide gauge of the box whose latest measure is at most `max_age_hours` old, as the national service that runs it "
    "publishes it (every 10 minutes or less): the water level against the reference the service names in `datum`, the "
    "service's own predicted tide when it publishes one with its measures, and the difference of the two (`surge_m`). Levels "
    "against different references cannot be compared; a "
    "gauge in a harbour or a fjord measures its own water, which can differ from the open sea. `age_minutes` is calculated by "
    "Vigie, and so is `surge_m`. Not for navigation, not for safety."
)


@dataclass(frozen=True)
class Network:
    """A network as the map reads it: what it is, and its collector (``None`` when this instance does not read it)."""

    info: SeaLevelNetwork
    collector: Optional[Any]


def networks_of(read: Mapping[str, Any]) -> list[Network]:
    """Every network the map knows: those this instance reads (``read``, by id) with their collector."""
    return [Network(factory.network, read.get(key)) for key, factory in sea_level_registry.FACTORIES.items()]


def _inside(box: Box, lat: float, lon: float) -> bool:
    if not box.south <= lat <= box.north:
        return False
    value = round(lon * SCALE)
    return any(low <= value <= high for low, high in box.lon_ranges)


async def _latest(network: Network) -> Optional[LatestGauges] | BaseException:
    """What a network answers: its gauges, ``None`` when this instance does not read it, or the error it raised."""
    if network.collector is None:
        return None
    try:
        return await network.collector.fetch_latest()
    except Exception as exc:  # noqa: BLE001 - a failing network never fails the map: the others still answer
        return exc


def _rows(network: Network, latest: LatestGauges, box: Box, now_unix: float) -> list[SeaLevelGauge]:
    rows: list[SeaLevelGauge] = []
    for gid, reading in latest.readings.items():
        if not _inside(box, reading.lat, reading.lon):
            continue
        if not -MAX_AHEAD_S <= now_unix - reading.measured_utc <= MAX_AGE_S:
            continue
        rows.append(
            SeaLevelGauge(
                id=gid,
                source=network.info.source,
                name=reading.name,
                lat=reading.lat,
                lon=reading.lon,
                measured_utc=reading.measured_utc,
                age_minutes=max(0, int((now_unix - reading.measured_utc) // 60)),
                level_m=reading.level_m,
                datum=network.info.datum,
                predicted_m=reading.predicted_m,
                surge_m=None if reading.predicted_m is None else round(reading.level_m - reading.predicted_m, 3),
            )
        )
    return rows


async def sea_level_map(networks: Sequence[Network], box: Box, now_unix: float) -> SeaLevelMap:
    """The latest measure of the tide gauges of ``box`` of every network."""
    answers = await asyncio.gather(*(_latest(network) for network in networks))
    rows: list[SeaLevelGauge] = []
    states: list[tuple[Network, str, bool]] = []  # each network, its status and whether its answer is stale
    for network, answer in zip(networks, answers, strict=True):
        if answer is None:
            states.append((network, "not_configured", False))
        elif isinstance(answer, BaseException):
            states.append((network, "unavailable", False))
        else:
            states.append((network, "ok", answer.stale))
            rows.extend(_rows(network, answer, box, now_unix))
    rows.sort(key=lambda r: (r.source, r.id))
    shown = Counter(r.source for r in rows)
    statuses = [
        StationNetworkStatus(
            source=network.info.source,
            provider=network.info.provider,
            country=network.info.country,
            status=status,  # type: ignore[arg-type]
            count=shown[network.info.source],
            stale=stale,
        )
        for network, status, stale in states
    ]
    read = [network for network, status, _ in states if status == "ok"]

    # The credits: the networks that have a gauge in the answer; else those that answered; else every network known.
    credited = [n for n in networks if shown[n.info.source]] or read or list(networks)
    licences = list(dict.fromkeys(network.info.licence for network in credited))

    if read:
        status = "ok"
    elif any(state == "unavailable" for _, state, _ in states):
        status = "unavailable"
    else:
        status = "not_configured"
    return SeaLevelMap(
        status=status,  # type: ignore[arg-type]
        bbox=box.as_list(),
        count=len(rows),
        measured_utc=max((r.measured_utc for r in rows), default=None),
        stale=any(stale for _, _, stale in states),
        max_age_hours=MAX_AGE_S / 3600,
        gauges=rows,
        networks=statuses,
        note=NOTE,
        derived=["age_minutes", "measured_utc", "surge_m"],
        licence="; ".join(licences),
        attribution=credit_text(*(network.info.source for network in credited)),
    )
