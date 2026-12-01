"""The health threats for travellers: what the ECDC publishes, the CDC's travel notices, and the agency that is linked only.

The ECDC is read by ``app/collectors/health.py`` and the CDC by ``app/collectors/health_cdc.py`` (behind their caches: nothing
here sends a request). Neither feed names a country, so **the countries of an item are ours**: an item names a country when its
title (for the ECDC, or its summary) contains the country's English name (``NameMatcher``: the names of
``app/data/countries.geojson.gz``, and the few other names of ``ALIASES``), which is listed in the item's ``derived``. A country
can be named for another reason than a threat there ("cases imported from Kenya"): an item is shown with the country, never as a
level of the country.

The CDC is relayed by its title, its own level, its date and its link, never by its text (ADR 0014 keeps each agency's words, and
the CDC's page of terms leaves open that some material of a third party is not in the public domain: ``SOURCES.md``). Its level
is the CDC's own scale of 1 to 4: it is not put next to the ministries' levels, nor compared with them.

The two agencies are independent: one that does not answer leaves the other's items in the answer, and has its own ``state``.

The WHO is linked, not read (``AGENCIES``: why, in one sentence).
"""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from typing import Any, Optional

from app import clock
from app.attribution import CREDITS
from app.collectors.base import BaseCollector, CollectorUnavailableError
from app.collectors.health import ECDCHealthCollector, HealthFeed, plain
from app.collectors.health_cdc import CDCNoticesCollector, NoticesFeed
from app.commercial import COMMERCIAL_USE
from app.models.travel import HealthAgency, HealthItem, TravelFeedState, TravelHealth
from app.services.geoindex import CountryIndex

WAIT_S = 8.0

NOTICE = (
    "Publications of public health agencies about communicable disease threats, relayed as they publish them: the ECDC's in its "
    "words, the CDC's travel notices by their title, level, date and link only. The countries an item names are matched by Vigie "
    "on their names, not stated by the agency. Ask a doctor or a travel clinic before you travel."
)

# Other names of a country than the one of ``countries.geojson.gz`` (Natural Earth), as the agencies write them. Ours: a name is
# added here when a feed was seen to use it.
ALIASES: dict[str, str] = {
    "DRC": "CD",
    "Côte d'Ivoire": "CI",
    "Cabo Verde": "CV",
    "Czechia": "CZ",
    "Türkiye": "TR",
    "Côte d’Ivoire": "CI",  # the CDC writes the apostrophe typographically
    "Timor-Leste": "TL",
    "United States": "US",
    "USA": "US",
    "UK": "GB",
    "Viet Nam": "VN",
    "Russian Federation": "RU",
    "Republic of Korea": "KR",
}


class NameMatcher:
    """Finds the countries named in a text: the longest name first, a whole word, with its capitals ("Niger" is not in "Nigeria")."""

    def __init__(self, names: dict[str, str]) -> None:
        self._codes = names
        ordered = sorted(names, key=len, reverse=True)
        self._pattern = re.compile(r"(?<![\w-])(" + "|".join(re.escape(name) for name in ordered) + r")(?![\w-])") if ordered else None

    @classmethod
    def for_countries(cls, countries: CountryIndex) -> "NameMatcher":
        names = {countries.name(code): code for code in countries.countries() if countries.name(code) != code}
        names.update(ALIASES)
        return cls(names)

    def countries(self, text: str) -> list[str]:
        if self._pattern is None:
            return []
        return sorted({self._codes[match.group(1)] for match in self._pattern.finditer(text)})


@dataclass(frozen=True)
class AgencyInfo:
    id: str
    name: str
    url: str
    read: bool
    why_not_read: Optional[str] = None
    licence: Optional[str] = None


AGENCIES: tuple[AgencyInfo, ...] = (
    AgencyInfo(
        "ecdc",
        "European Centre for Disease Prevention and Control (ECDC)",
        "https://www.ecdc.europa.eu/en/publications-and-data/monitoring/weekly-threats-reports",
        True,
        licence="CC BY 4.0",
    ),
    AgencyInfo(
        "who",
        "World Health Organization (WHO), Disease Outbreak News",
        "https://www.who.int/emergencies/disease-outbreak-news",
        False,
        why_not_read=(
            "Its terms allow extracts of its website for research or private study, not for a commercial use; it is linked, not read."
        ),
    ),
    AgencyInfo(
        "cdc",
        "U.S. Centers for Disease Control and Prevention (CDC), Travel Health Notices",
        "https://wwwnc.cdc.gov/travel/notices",
        True,
        licence=(
            "Public domain for most of its pages, with exceptions that a notice does not mark: only the title, level, date and "
            "link are relayed, never the text"
        ),
    ),
)


class HealthService:
    """The ECDC's publications and the CDC's travel notices, with the countries they name (ours), and the agency linked only."""

    def __init__(self, ecdc: ECDCHealthCollector, countries: CountryIndex, cdc: CDCNoticesCollector) -> None:
        self.ecdc = ecdc
        self.cdc = cdc
        self.matcher = NameMatcher.for_countries(countries)
        self._matched: dict[str, tuple[int, tuple[HealthItem, ...]]] = {}

    async def _read(self, collector: BaseCollector[Any], wait_s: Optional[float]) -> tuple[TravelFeedState, Any]:
        try:
            pending = collector.fetch_ex("feed")
            fetched = await (asyncio.wait_for(pending, wait_s) if wait_s is not None else pending)
        except asyncio.TimeoutError:
            return "loading", None
        except CollectorUnavailableError:
            return "unavailable", None
        if not isinstance(fetched.value, (HealthFeed, NoticesFeed)):
            return "unavailable", None
        return ("stale" if fetched.stale else "ok"), fetched.value

    async def refresh(self) -> None:
        """Keep the ECDC and the CDC fresh (the scheduler calls it with the ministries)."""
        await asyncio.gather(self._read(self.ecdc, None), self._read(self.cdc, None))

    def _with_countries(self, agency: str, feed: HealthFeed | NoticesFeed) -> tuple[HealthItem, ...]:
        """The items of ``feed`` with the countries they name (worked out once per feed read).

        The ECDC's items are searched in their title and their summary; the CDC's in their title only (its text is never read).
        """
        cached = self._matched.get(agency)
        if cached is not None and cached[0] == id(feed):
            return cached[1]
        items = tuple(
            item.model_copy(
                update={
                    "countries": self.matcher.countries(" ".join((item.title, plain(item.summary.content) if item.summary else ""))),
                    "derived": [*item.derived, "countries"],
                }
            )
            for item in feed.items
        )
        self._matched[agency] = (id(feed), items)
        return items

    def _agencies(self, read: dict[str, tuple[TravelFeedState, Optional[int]]]) -> list[HealthAgency]:
        listed: list[HealthAgency] = []
        for info in AGENCIES:
            credit = CREDITS.get(f"health_{info.id}")
            use = COMMERCIAL_USE.get(f"health_{info.id}")
            state, count = read.get(info.id, (None, None))
            listed.append(
                HealthAgency(
                    id=info.id,
                    name=info.name,
                    url=info.url,
                    read=info.read,
                    why_not_read=info.why_not_read,
                    licence=info.licence,
                    commercial_use=use.status if use else None,
                    state=state if info.read else None,
                    items=count if info.read else None,
                    attribution=credit.text if credit else None,
                )
            )
        return listed

    async def answer(self, country: Optional[str] = None, wait_s: Optional[float] = WAIT_S) -> TravelHealth:
        """``GET /v1/travel/health`` (every item), or the items that name ``country`` (in ``GET /v1/travel/{country}``)."""
        (ecdc_state, ecdc_feed), (cdc_state, cdc_feed) = await asyncio.gather(
            self._read(self.ecdc, wait_s), self._read(self.cdc, wait_s)
        )
        ecdc_items = list(self._with_countries("ecdc", ecdc_feed)) if ecdc_feed is not None else []
        cdc_items = list(self._with_countries("cdc", cdc_feed)) if cdc_feed is not None else []
        items = sorted(ecdc_items + cdc_items, key=lambda item: -(item.published_utc or 0))
        if country is not None:
            items = [item for item in items if country in (item.countries or [])]
        credit = CREDITS.get("health_ecdc")
        return TravelHealth(
            generated_utc=int(clock.wall()),
            country=country,
            agencies=self._agencies(
                {
                    "ecdc": (ecdc_state, len(ecdc_items) if ecdc_feed is not None else None),
                    "cdc": (cdc_state, len(cdc_items) if cdc_feed is not None else None),
                }
            ),
            items=items,
            notice=NOTICE,
            attribution=credit.text if credit is not None and ecdc_feed is not None else None,
        )
