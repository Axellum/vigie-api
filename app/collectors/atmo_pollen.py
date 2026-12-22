"""The pollen index of the French communes, from Atmo France and the regional air quality associations (AASQA), ADR 0058.

Atmo France gathers the pollen index the AASQA publish every day for each commune of metropolitan France and Corsica: a level from 1 to 6 for
each of six taxa (alder, birch, olive, grasses, mugwort, ragweed) and their maximum, for the day, the next day and, when the association gives
it, the day after; with the modelled concentration of each taxon (grains/m³). It is read on the open WFS of Atmo Data
(``data.atmo-france.org/geoserver/ind_pol``, layer ``ind_national_pol``; GetCapabilities: no fee, no access constraint, no account), the whole
country at once, without the shapes: one CSV of about 75,000 rows, 1 MB compressed, 4 s (read on 2026-11-29; a request per point, by shape,
takes 20 s). The API of Atmo Data (``admindata.atmo-france.org``) needs an account and is not used.

The dataset is under the ODbL (data.gouv.fr, "Indice pollen", Atmo France); the credit is "Atmo France / AASQA". The associations publish
around 11:00 to 15:00 UTC (``date_maj``), not all at the same time: the file is asked every hour.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, Collected, Fetched

PROVIDER_ID = "atmo_pollen"
WFS_URL = "https://data.atmo-france.org/geoserver/ind_pol/ows"
LAYER = "ind_pol:ind_national_pol"
# Six taxa: the key of Vigie and the suffix of Atmo's columns (``code_<suffix>`` the level, ``conc_<suffix>`` the concentration).
TAXA: tuple[tuple[str, str], ...] = (
    ("alder", "aul"),
    ("birch", "boul"),
    ("olive", "oliv"),
    ("grass", "gram"),
    ("mugwort", "arm"),
    ("ragweed", "ambr"),
)
COLUMNS = (
    "code_zone",
    "lib_zone",
    "date_ech",
    "date_maj",
    "code_qual",
    "alerte",
    "source",
    *(f"code_{suffix}" for _key, suffix in TAXA),
    *(f"conc_{suffix}" for _key, suffix in TAXA),
)
# About 1 MB compressed and 9 MB once decoded on 2026-11-29 (three days of 34,806 communes): the cap keeps a wrong answer out of the memory.
MAX_BYTES = 40_000_000


@dataclass(frozen=True)
class PollenTaxon:
    level: Optional[int]  # 1 to 6, ``None`` when Atmo gave none
    grains_m3: Optional[float]  # modelled concentration, ``None`` when Atmo gave none


@dataclass(frozen=True)
class PollenDay:
    date: str  # YYYY-MM-DD, the day the index is for
    level: int  # 1 to 6, the highest level of the taxa (Atmo's ``code_qual``)
    alert: Optional[bool]
    updated: Optional[str]  # when the association published it (Atmo's ``date_maj``, as written)
    taxa: dict[str, PollenTaxon] = field(default_factory=dict)


@dataclass(frozen=True)
class PollenCommune:
    code: str  # INSEE code of the commune
    name: str
    issuer: Optional[str]  # the association that published it, as Atmo names it
    days: tuple[PollenDay, ...]


def _level(value: str) -> Optional[int]:
    value = value.strip()
    if not value:
        return None
    level = round(float(value))
    if not 1 <= level <= 6:
        raise ValueError(f"a pollen level is out of the scale 1 to 6: {value}")
    return level


def _concentration(value: str) -> Optional[float]:
    value = value.strip()
    if not value:
        return None
    grains = float(value)
    if grains < 0:
        raise ValueError("a pollen concentration is negative")
    return grains


def parse_pollen_csv(content: bytes) -> dict[str, PollenCommune]:
    """The communes of the national file, each with its days sorted. A row without a commune, a day or an overall level is skipped (the level of a
    commune is never filled in); ``ValueError`` when a column is missing or when no row can be read."""
    reader = csv.DictReader(io.StringIO(content.decode("utf-8-sig")))
    missing = [name for name in COLUMNS if name not in (reader.fieldnames or [])]
    if missing:
        raise ValueError(f"the pollen file has no column {', '.join(missing)}")
    rows: dict[str, dict[str, Any]] = {}
    for row in reader:
        code, day = row["code_zone"].strip(), row["date_ech"].strip()[:10]
        level = _level(row["code_qual"])
        if not code or len(day) != 10 or level is None:
            continue
        commune = rows.setdefault(code, {"name": row["lib_zone"].strip(), "issuer": row["source"].strip() or None, "days": {}})
        alert = row["alerte"].strip().lower()
        commune["days"][day] = PollenDay(
            date=day,
            level=level,
            alert=True if alert == "true" else False if alert == "false" else None,
            updated=row["date_maj"].strip() or None,
            taxa={key: PollenTaxon(_level(row[f"code_{suffix}"]), _concentration(row[f"conc_{suffix}"])) for key, suffix in TAXA},
        )
    if not rows:
        raise ValueError("the pollen file has no row that can be read")
    return {
        code: PollenCommune(code=code, name=value["name"], issuer=value["issuer"], days=tuple(value["days"][d] for d in sorted(value["days"])))
        for code, value in rows.items()
    }


def wfs_params(today: str) -> dict[str, str]:
    """The query of the whole country from ``today`` (YYYY-MM-DD), without the shapes."""
    return {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": LAYER,
        "outputFormat": "csv",
        "propertyName": ",".join(COLUMNS),
        "CQL_FILTER": f"date_ech>='{today}'",
    }


class AtmoPollenCollector(BaseCollector[dict[str, PollenCommune]]):
    """The pollen index of every commune of metropolitan France and Corsica, from today (Atmo France / AASQA)."""

    # Published once a day, and the service takes 5 to over 30 s to answer: nobody waits for it once it has answered (ADR 0112).
    refresh_behind_s = 3 * 3600.0

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Atmo France pollen index of the communes (AASQA, Atmo Data WFS)",
            domain="air",
            # Published once a day by each association, between about 11:00 and 15:00 UTC: asked every hour.
            ttl_seconds=3600,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=60.0,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[dict[str, PollenCommune]]:
        # From the day of UTC: in the last hour or two of a day of Paris it brings one day too many, which the service leaves out.
        today = datetime.fromtimestamp(clock.wall(), tz=UTC).strftime("%Y-%m-%d")
        url = str(httpx.URL(WFS_URL, params=wfs_params(today)))
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES)
        response.raise_for_status()
        if response.content.lstrip()[:1] == b"<":
            # GeoServer answers a refused query with an XML exception report and a 200.
            raise ValueError("the pollen WFS answered an exception report")
        value = await clock.run_blocking(parse_pollen_csv, response.content)
        return Collected(value)

    async def fetch_communes(self) -> Fetched[dict[str, PollenCommune]]:
        """The index of every commune, and whether it is the last answer served after a failure (``stale``)."""
        return await self.fetch_ex("france")
