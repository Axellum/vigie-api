"""The French nuclear sites and what Vigie reads in an ASNR notice of incident (ADR 0079): the site it names and the INES level it states.

Both are **worked out by Vigie** from the words of the notice, never stated by the ASNR as a field (its feed has no category and no position):

- ``find_site``: a site is found when the text names it (its name or one of its aliases, with or without accents and capitals, as
  « centrale nucléaire de Cattenom », « site de Cadarache », « réacteur n° 1 et 2 de la centrale nucléaire de Chinon B »). A text that names
  no known site, or two different ones, has none: it is never placed at a guess.
- ``ines_level``: the number of « niveau N de l'échelle INES » when the text states one. A text with no level, an event « non classé » or
  « hors échelle », or two different levels, gives ``None``: level 0 is a level the text states, not the absence of one.

The table is ``app/data/nuclear-sites.json`` (``tools/build_nuclear_sites.py``): positions from EDF's open data (Licence Ouverte 2.0) and
from Wikidata (CC0), see ``app/data/nuclear-sites.NOTICE.md``.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Optional

DATA = Path(__file__).resolve().parents[1] / "data" / "nuclear-sites.json"
INES_MAX = 7


@dataclass(frozen=True)
class NuclearSite:
    id: str
    name: str
    lat: float
    lon: float
    aliases: tuple[str, ...]
    position_source: str


def normalize(text: str) -> str:
    """Lower case, without accents, every run of anything but letters and digits made one space (an apostrophe, a hyphen, « n° »)."""
    stripped = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return " " + re.sub(r"[^a-z0-9]+", " ", stripped.casefold()).strip() + " "


@lru_cache(maxsize=1)
def sites() -> tuple[NuclearSite, ...]:
    document = json.loads(DATA.read_text(encoding="utf-8"))
    return tuple(
        NuclearSite(
            id=row["id"],
            name=row["name"],
            lat=float(row["lat"]),
            lon=float(row["lon"]),
            aliases=tuple(row["aliases"]),
            position_source=row["position_source"],
        )
        for row in document["sites"]
    )


@lru_cache(maxsize=1)
def _aliases() -> tuple[tuple[str, NuclearSite], ...]:
    return tuple((normalize(alias), site) for site in sites() for alias in site.aliases)


def site_by_id(site_id: str) -> Optional[NuclearSite]:
    return next((site for site in sites() if site.id == site_id), None)


def find_site(*texts: Optional[str]) -> Optional[NuclearSite]:
    """The one site the texts name, or ``None`` when they name none or more than one (never a guess)."""
    haystack = normalize(" . ".join(text for text in texts if text))
    found = {site.id: site for alias, site in _aliases() if alias in haystack}
    return next(iter(found.values())) if len(found) == 1 else None


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_LEVEL = re.compile(r"\bniveau\s+([0-9])\b")


def ines_level(*texts: Optional[str]) -> Optional[int]:
    """The INES level the texts state (« au niveau 1 de l'échelle INES »), else ``None``.

    Only a sentence that names INES is read, so a « niveau » of something else (a water level, an alert level) is not taken. Two
    different levels in the texts (an event first rated 0, then 1) are not resolved here: ``None``."""
    levels: set[int] = set()
    for text in texts:
        if not text:
            continue
        for sentence in _SENTENCE.split(text):
            normalized = normalize(sentence)
            if " ines " not in normalized:
                continue
            levels.update(int(n) for n in _LEVEL.findall(normalized.strip()) if int(n) <= INES_MAX)
    return next(iter(levels)) if len(levels) == 1 else None
