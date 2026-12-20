"""The gases of the stranded sargassum in Martinique, measured by Madininair, ADR 0060.

When the sargassum seaweed strands and rots on the shore it gives off hydrogen sulphide (H2S) and ammonia (NH3). Madininair, the approved
air quality association of Martinique, measures both gases at the sites of its sargassum network on the coast (16 fixed sites on 2026-11-29,
on the Atlantic coast and in the south) and publishes every day, at noon in Martinique, the mean of the last 24 hours of each site with its
level on Madininair's scale ("Très faible" to "Très élevé") and the share of the time the sensor worked.

It is read on Madininair's public API (``api-madininair.fr/api``, no key): ``/mesures_sargasses/bulletin/public?date_jour=YYYY-MM-DD``, the
bulletin of the day, about 7.5 kB of JSON. The bulletin of a day is published at noon in Martinique; before that the day asked answers an
empty list and the bulletin of the day before is read. The data are under the Licence Ouverte 2.0 (Etalab) with the source "Madininair –
Observatoire de la qualité de l'air en Martinique" (``madininair.fr/Conditions-d-utilisation-api`` and the description of the API, read on
2026-11-29). The API gives no position for the sites: the commune of each site (its INSEE code) is given.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, Collected, Fetched

PROVIDER_ID = "madininair_sargassum"
BULLETIN_URL = "https://api-madininair.fr/api/mesures_sargasses/bulletin/public"
GASES = ("H2S", "NH3")
# Madininair's words for its five levels (accents and case vary: "Elevé"), and the rank Vigie gives them.
LEVELS: dict[str, int] = {"tres faible": 1, "faible": 2, "moyen": 3, "eleve": 4, "tres eleve": 5}
# Martinique keeps UTC-4 all the year.
MARTINIQUE_OFFSET = timedelta(hours=-4)
# About 7.5 kB on 2026-11-28 (16 sites, two gases): the cap keeps a wrong answer out of the memory.
MAX_BYTES = 2_000_000


@dataclass(frozen=True)
class GasReading:
    ppm: Optional[float]  # the mean of the 24 hours, ``None`` when the site gave none
    shown: Optional[str]  # the value as Madininair shows it ("<0.03" under its detection limit), ``None`` when none
    level: Optional[int]  # 1 to 5 on Madininair's scale, ``None`` when it gave none
    intensity: Optional[str]  # Madininair's word for the level, as published
    uptime_pct: Optional[int]  # the share of the 24 hours the sensor worked


@dataclass(frozen=True)
class SargassumSite:
    site_id: int
    name: str
    network: Optional[str]  # "fixe" or "complementaire", as published
    commune_code: Optional[str]  # INSEE code of the commune of the site
    commune_name: Optional[str]
    gases: dict[str, GasReading]  # "H2S", "NH3"


@dataclass(frozen=True)
class SargassumBulletin:
    date: str  # YYYY-MM-DD, the day of the bulletin (in Martinique)
    sites: tuple[SargassumSite, ...]


def martinique_day(epoch_s: float) -> str:
    """The day in Martinique (YYYY-MM-DD) at an instant."""
    return (datetime.fromtimestamp(epoch_s, tz=UTC) + MARTINIQUE_OFFSET).strftime("%Y-%m-%d")


def level_of(word: Optional[str]) -> Optional[int]:
    """The rank of one of Madininair's level words, or ``None`` when there is none; ``ValueError`` on a word Vigie does not know."""
    if word is None or not str(word).strip():
        return None
    plain = unicodedata.normalize("NFKD", str(word)).encode("ascii", "ignore").decode().strip().lower()
    if plain not in LEVELS:
        raise ValueError(f"an unknown level of Madininair: {word}")
    return LEVELS[plain]


def _number(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    number = float(value)
    if number < 0:
        raise ValueError("a gas concentration is negative")
    return number


def _shown(value: Any) -> Optional[str]:
    if value is None or isinstance(value, bool) or (isinstance(value, str) and not value.strip()):
        return None
    return str(value).strip()


def _uptime(value: Any) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    share = round(float(value))
    if not 0 <= share <= 100:
        raise ValueError(f"a share of working time is out of 0 to 100: {value}")
    return share


def parse_bulletin(content: bytes, day: str) -> Optional[SargassumBulletin]:
    """The sites of the bulletin of ``day``, or ``None`` when Madininair has none for it (an empty list). A row of another day, of an unknown gas
    or without a site is skipped; ``ValueError`` when the answer is not a list of rows or when no row of it can be read."""
    rows = json.loads(content)
    if not isinstance(rows, list):
        raise ValueError("the sargassum bulletin is not a list")
    if not rows:
        return None
    sites: dict[int, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("a row of the sargassum bulletin is not an object")
        gas = str(row.get("polluant") or "").strip().upper()
        site_id = row.get("id_site")
        if gas not in GASES or site_id is None or str(row.get("date") or "")[:10] != day:
            continue
        site = sites.setdefault(
            int(site_id),
            {
                "name": str(row.get("site") or "").strip(),
                "network": (str(row.get("reseau")).strip() or None) if row.get("reseau") else None,
                "code": (str(row.get("insee_com")).strip() or None) if row.get("insee_com") else None,
                "commune": (str(row.get("nom_com")).strip() or None) if row.get("nom_com") else None,
                "gases": {},
            },
        )
        intensity = _shown(row.get("intensite"))
        site["gases"][gas] = GasReading(
            ppm=_number(row.get("moy24h")),
            shown=_shown(row.get("valeur")),
            level=level_of(intensity),
            intensity=intensity,
            uptime_pct=_uptime(row.get("tauxfonct")),
        )
    if not sites:
        raise ValueError("the sargassum bulletin has no row that can be read")
    return SargassumBulletin(
        date=day,
        sites=tuple(
            SargassumSite(
                site_id=site_id,
                name=value["name"],
                network=value["network"],
                commune_code=value["code"],
                commune_name=value["commune"],
                gases=value["gases"],
            )
            for site_id, value in sorted(sites.items())
        ),
    )


class MadininairSargassumCollector(BaseCollector[Optional[SargassumBulletin]]):
    """The newest daily bulletin of the gases of the stranded sargassum in Martinique (Madininair)."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="Madininair sargassum gases of Martinique (H2S, NH3, daily bulletin)",
            domain="air",
            # One bulletin a day, at noon in Martinique: asked at most every 30 minutes, so the new one is seen within half an hour.
            ttl_seconds=1800,
            failure_threshold=3,
            recovery_timeout_seconds=600,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def _read_day(self, client: httpx.AsyncClient, day: str) -> Optional[SargassumBulletin]:
        url = str(httpx.URL(BULLETIN_URL, params={"date_jour": day}))
        response = await self._get_capped(client, url, max_bytes=MAX_BYTES)
        response.raise_for_status()
        return parse_bulletin(response.content, day)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Optional[SargassumBulletin]]:
        now = clock.wall()
        bulletin = await self._read_day(client, martinique_day(now))
        if bulletin is None:
            # Before noon in Martinique the bulletin of the day is not out: the one of the day before is the newest.
            bulletin = await self._read_day(client, martinique_day(now - 86400))
        return Collected(bulletin)

    async def fetch_bulletin(self) -> Fetched[Optional[SargassumBulletin]]:
        """The newest bulletin, and whether it is the last answer served after a failure (``stale``)."""
        return await self.fetch_ex("martinique")
