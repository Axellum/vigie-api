"""Which networks of other countries' tide gauges this instance reads (ADR 0072): every one by default.

``VIGIE_SEA_LEVEL_NETWORKS`` chooses them: unset or ``all`` reads every network of ``FACTORIES``; ``none`` (or ``0``) reads none; a
comma-separated list of their ids (``dmi_sea_level,...``) reads those. An id this table does not know is reported in the log and
ignored. A network that is not read says why in ``/v1/health`` (``disabled_sources``).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Optional

from app.collectors.coops_sea_level import CoopsSeaLevelCollector
from app.collectors.dmi_sea_level import DmiSeaLevelCollector
from app.collectors.fmi_sea_level import FmiSeaLevelCollector
from app.collectors.kartverket_sea_level import KartverketSeaLevelCollector
from app.collectors.sea_level_networks import SeaLevelNetworkCollector

log = logging.getLogger(__name__)

ENV = "VIGIE_SEA_LEVEL_NETWORKS"

# The networks, in the order their credits are written.
FACTORIES: dict[str, type[SeaLevelNetworkCollector]] = {
    "dmi_sea_level": DmiSeaLevelCollector,
    "fmi_sea_level": FmiSeaLevelCollector,
    "kartverket_sea_level": KartverketSeaLevelCollector,
    "coops_sea_level": CoopsSeaLevelCollector,
}
NAMES: dict[str, str] = {
    "dmi_sea_level": "DMI sea level of the tide gauges (oceanObs API)",
    "fmi_sea_level": "FMI sea level of the tide gauges (open data WFS)",
    "kartverket_sea_level": "Kartverket sea level of the permanent tide gauges (water level API)",
    "coops_sea_level": "NOAA CO-OPS sea level of the active tide gauges (IOOS SOS)",
}


def chosen_from_env(env: Optional[Mapping[str, str]] = None) -> list[str]:
    """The ids of the networks ``VIGIE_SEA_LEVEL_NETWORKS`` asks for, in the order of ``FACTORIES``."""
    raw = ((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    if raw in ("", "all"):
        return list(FACTORIES)
    if raw in ("none", "0", "off"):
        return []
    asked = {part.strip() for part in raw.split(",") if part.strip()}
    for unknown in sorted(asked - set(FACTORIES)):
        log.warning("%s names %r, which is not a network of tide gauges this API reads: ignored", ENV, unknown)
    return [key for key in FACTORIES if key in asked]


def networks_from_env(env: Optional[Mapping[str, str]] = None) -> dict[str, SeaLevelNetworkCollector]:
    """The networks chosen that this instance can read."""
    return {key: FACTORIES[key].from_env(env) for key in chosen_from_env(env) if FACTORIES[key].configured(env)}


def off_reason(key: str, env: Optional[Mapping[str, str]] = None) -> str:
    """Why a network is not read: it is not chosen."""
    return f"{key} is not in {ENV} (unset or 'all' reads every network)"
