"""Which networks of other countries' stations this instance reads (ADR 0065): every one by default.

``VIGIE_STATION_NETWORKS`` chooses them: unset or ``all`` reads every network of ``FACTORIES``; ``none`` (or ``0``) reads none; a
comma-separated list of their ids (``meteoswiss_smn,...``) reads those. An id this table does not know is reported in the log and
ignored. A network that needs something of the instance (KNMI's needs a key) is read only when it has it. A network that is not
read says why in ``/v1/health`` (``disabled_sources``).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Optional

from app.collectors.dmi_stations import DmiStationsCollector
from app.collectors.dwd_stations import DwdStationsCollector
from app.collectors.eccc_swob import EcccSwobCollector
from app.collectors.fmi_stations import FmiStationsCollector
from app.collectors.geosphere_stations import GeoSphereTawesCollector
from app.collectors.knmi_stations import KnmiStationsCollector
from app.collectors.meteoswiss_smn import MeteoSwissSmnCollector
from app.collectors.station_networks import StationNetworkCollector

log = logging.getLogger(__name__)

ENV = "VIGIE_STATION_NETWORKS"

# The networks, in the order their credits are written; each is built from the environment (``from_env``) and says what it is
# (``network``).
FACTORIES: dict[str, type[StationNetworkCollector]] = {
    "meteoswiss_smn": MeteoSwissSmnCollector,
    "dwd_stations": DwdStationsCollector,
    "geosphere_tawes": GeoSphereTawesCollector,
    "dmi_stations": DmiStationsCollector,
    "fmi_stations": FmiStationsCollector,
    "eccc_swob": EcccSwobCollector,
    "knmi_stations": KnmiStationsCollector,
}
NAMES: dict[str, str] = {
    "meteoswiss_smn": "MeteoSwiss SwissMetNet 10-minute observations",
    "dwd_stations": "DWD 10-minute station reports (opendata.dwd.de)",
    "geosphere_tawes": "GeoSphere Austria TAWES 10-minute observations (Data Hub)",
    "dmi_stations": "DMI 10-minute station observations (metObs API)",
    "fmi_stations": "FMI 10-minute station observations (open data WFS)",
    "eccc_swob": "ECCC SWOB surface weather observations (MSC GeoMet OGC API)",
    "knmi_stations": "KNMI 10-minute in-situ observations (Open Data API)",
}


def chosen_from_env(env: Optional[Mapping[str, str]] = None) -> list[str]:
    """The ids of the networks ``VIGIE_STATION_NETWORKS`` asks for, in the order of ``FACTORIES``."""
    raw = ((env if env is not None else os.environ).get(ENV) or "").strip().lower()
    if raw in ("", "all"):
        return list(FACTORIES)
    if raw in ("none", "0", "off"):
        return []
    asked = {part.strip() for part in raw.split(",") if part.strip()}
    for unknown in sorted(asked - set(FACTORIES)):
        log.warning("%s names %r, which is not a network of stations this API reads: ignored", ENV, unknown)
    return [key for key in FACTORIES if key in asked]


def networks_from_env(env: Optional[Mapping[str, str]] = None) -> dict[str, StationNetworkCollector]:
    """The networks chosen that this instance can read (those that need a key have it)."""
    return {key: FACTORIES[key].from_env(env) for key in chosen_from_env(env) if FACTORIES[key].configured(env)}


def off_reason(key: str, env: Optional[Mapping[str, str]] = None) -> str:
    """Why a network is not read: it needs what the instance has not set, or it is not chosen."""
    factory = FACTORIES[key]
    if key in chosen_from_env(env) and not factory.configured(env):
        return factory.off_reason or f"{key} is not configured on this instance"
    return f"{key} is not in {ENV} (unset or 'all' reads every network)"
