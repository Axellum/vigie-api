"""The wind measured now by every ground station of a box (``GET /v1/stations/wind``), for a map: Météo-France's stations and
the networks of other countries (ADR 0065).

Météo-France's observations are the 6-minute package ``DPPaquetObs`` the coastal stations already read
(``app/collectors/meteofrance_obs.py``): one request every 6 minutes serves every box. The package gives each station's position;
its name and altitude come from ``app/data/meteofrance-station-names.json`` (``tools/build_station_names.py``). The other networks
(``app/collectors/station_networks.py``) are read the same way, one request for the whole network each time it publishes, and
give the name and altitude of their stations themselves. The networks are asked together; one that fails leaves the others
answering. Only stations with a wind reading at most ``MAX_AGE_S`` old are listed, strongest mean wind first, so that a map which
cannot show them all keeps the strongest.
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Optional

from app.attribution import credit_text
from app.collectors import station_registry
from app.collectors.meteofrance_obs import LatestStations
from app.collectors.station_networks import StationNetwork
from app.models.stations import StationNetworkStatus, StationWindMap, WindStation
from app.services.fires import SCALE, Box
from app.services.stations import MAX_AGE_S, MAX_AHEAD_S

NAMES_FILE = Path(__file__).resolve().parents[1] / "data" / "meteofrance-station-names.json"
DEFAULT_LIMIT = 3000
NOTE = (
    "Every ground station of the box whose latest wind observation is at most `max_age_hours` old, strongest mean wind first: "
    "Météo-France's (every 6 minutes) and those of the national services of other countries named in `networks` (every 10 "
    "minutes). The wind is measured where the station stands, at 10 m above the ground unless `anemometer_m` gives another "
    "height: a summit (`alt_m`), a high mast or a sheltered valley can differ much from the places around. `age_minutes` is "
    "calculated by Vigie. Not for safety."
)
METEOFRANCE = StationNetwork(source="meteofrance_obs", provider="Météo-France", country="FR", licence="Licence Ouverte 2.0")


@dataclass(frozen=True)
class Network:
    """A network as the map reads it: what it is, its collector (``None`` when this instance does not read it) and the credits
    that go with it (the network's own key first)."""

    info: StationNetwork
    collector: Optional[Any]
    credits: tuple[str, ...] = field(default=())

    @property
    def credit_keys(self) -> tuple[str, ...]:
        return self.credits or (self.info.source,)


def meteofrance(collector: Optional[Any]) -> Network:
    """Météo-France's network: its 6-minute package, credited with the file that names its stations."""
    return Network(METEOFRANCE, collector, ("meteofrance_obs", "meteofrance_station_names"))


def networks_of(meteofrance_obs: Optional[Any], read: Mapping[str, Any]) -> list[Network]:
    """Every network the map knows, Météo-France first: those this instance reads (``read``, by id) with their collector."""
    return [meteofrance(meteofrance_obs)] + [
        Network(factory.network, read.get(key)) for key, factory in station_registry.FACTORIES.items()
    ]


@lru_cache(maxsize=1)
def names() -> dict[str, tuple[Optional[str], Optional[int]]]:
    data: dict[str, Any] = json.loads(NAMES_FILE.read_text(encoding="utf-8"))
    return {sid: (row[0] or None, row[1]) for sid, row in data["stations"].items()}


def _inside(box: Box, lat: float, lon: float) -> bool:
    if not box.south <= lat <= box.north:
        return False
    value = round(lon * SCALE)
    return any(low <= value <= high for low, high in box.lon_ranges)


async def _latest(network: Network) -> Optional[LatestStations] | BaseException:
    """What a network answers: its stations, ``None`` when this instance does not read it, or the error it raised."""
    if network.collector is None:
        return None
    try:
        return await network.collector.fetch_latest()
    except Exception as exc:  # noqa: BLE001 - a failing network never fails the map: the others still answer
        return exc


def _rows(network: Network, latest: LatestStations, box: Box, now_unix: float) -> list[WindStation]:
    known = names() if network.info.source == METEOFRANCE.source else {}
    rows: list[WindStation] = []
    for sid, reading in latest.readings.items():
        if reading.lat is None or reading.lon is None or not _inside(box, reading.lat, reading.lon):
            continue
        if not -MAX_AHEAD_S <= now_unix - reading.measured_utc <= MAX_AGE_S:
            continue
        name, alt = known.get(sid, (reading.name, reading.alt_m))
        rows.append(
            WindStation(
                id=sid,
                source=network.info.source,
                name=name,
                alt_m=alt,
                anemometer_m=reading.anemometer_m,
                lat=reading.lat,
                lon=reading.lon,
                measured_utc=reading.measured_utc,
                age_minutes=max(0, int((now_unix - reading.measured_utc) // 60)),
                wind_speed_kmh=reading.wind_speed_kmh,
                wind_gust_kmh=reading.wind_gust_kmh,
                wind_from_deg=reading.wind_from_deg,
            )
        )
    return rows


async def wind_map(networks: Sequence[Network], box: Box, now_unix: float, limit: int = DEFAULT_LIMIT) -> StationWindMap:
    """The latest wind of the stations of ``box`` of every network, strongest first, at most ``limit`` of them."""
    answers = await asyncio.gather(*(_latest(network) for network in networks))
    rows: list[WindStation] = []
    states: list[tuple[Network, str, bool]] = []  # each network, its status and whether its answer is stale
    for network, answer in zip(networks, answers, strict=True):
        if answer is None:
            states.append((network, "not_configured", False))
        elif isinstance(answer, BaseException):
            states.append((network, "unavailable", False))
        else:
            states.append((network, "ok", answer.stale))
            rows.extend(_rows(network, answer, box, now_unix))
    rows.sort(key=lambda r: (-r.wind_speed_kmh, r.id))
    kept = rows[:limit]
    shown = Counter(r.source for r in kept)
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

    # The credits: the networks that have a station in the answer; else those that answered; else every network known.
    credited = [n for n in networks if shown[n.info.source]] or read or list(networks)
    keys = [key for network in credited for key in network.credit_keys]
    licences = list(dict.fromkeys(network.info.licence for network in credited))

    if read:
        status = "ok"
    elif any(state == "unavailable" for _, state, _ in states):
        status = "unavailable"
    else:
        status = "not_configured"
    return StationWindMap(
        status=status,  # type: ignore[arg-type]
        bbox=box.as_list(),
        count=len(kept),
        truncated=len(rows) > limit,
        measured_utc=max((r.measured_utc for r in kept), default=None),
        stale=any(stale for _, _, stale in states),
        max_age_hours=MAX_AGE_S / 3600,
        stations=kept,
        networks=statuses,
        note=NOTE,
        derived=["age_minutes", "measured_utc", "truncated"],
        licence="; ".join(licences),
        attribution=credit_text(*dict.fromkeys(keys)),
    )
