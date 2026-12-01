"""The CDC's Travel Health Notices, for the travel pages: the title, the level, the date and the link, and nothing else.

The U.S. Centers for Disease Control and Prevention (CDC) list their travel notices in one RSS feed,
``https://wwwnc.cdc.gov/travel/rss/notices.xml`` (the 25 latest, about 22 kB, 5 kB compressed). An item has a ``title``
("Level 2 - Chikungunya in Honduras"), a ``description`` (a sentence or two), a ``link``, a ``pubDate`` and a ``guid``.

**What is relayed, and what is not.** The CDC's "Use of Agency Materials" page says that most of the information on its
websites is in the public domain, with exceptions (material of contractors, grantees or third parties) that a notice does not
mark; it asks for an attribution, a disclaimer of endorsement, no change to the substance and a link to the agency's page
(read on 2026-12-01, ``SOURCES.md``). So this collector keeps **only the facts of the notice: its title as given, its level
(1 to 4, read from the title's own ``Level N`` prefix), its date and its link**. It never reads, keeps or relays the
``description``: that is where a text of a third party could be, and nothing in the feed says it is not. The item has no summary
in the models, and a test (``tests/test_travel_health_cdc.py``) fails if any word of a description reaches an answer.

The feed names no country (no ``category``): the countries a title names are matched by Vigie on their names
(``app/services/health.py``, exactly like the ECDC's items), listed in ``derived``, never stated by the CDC.

**Cache.** The feed answers no ``ETag`` and no ``Last-Modified`` (``Cache-Control: no-cache``, recorded on 2026-12-01), and an
``If-Modified-Since`` request got the whole body again: nothing can be asked conditionally today. The collector keeps a validator
if the server one day gives it and then asks conditionally (a ``304`` keeps the items). The CDC adds a few notices a month (the
25 latest span 18 months; six were dated in the four weeks before 2026-12-01): six hours of delay is the trade-off, 4 requests
and about 20 kB on the wire a day. The answer of 2026-12-01 is recorded in
``tests/fixtures/health``.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app import clock
from app.attribution import credit_text
from app.collectors.base import BaseCollector, CacheEntry, Collected, http_date_to_epoch
from app.models.travel import HealthItem

CDC_FEED = "https://wwwnc.cdc.gov/travel/rss/notices.xml"
TTL_S = 6 * 3600
MAX_ITEMS = 100  # the feed holds 25 items; more is a mistake

# The CDC's own words for each level of a travel notice, as its notices page (https://wwwnc.cdc.gov/travel/notices) gives them,
# read on 2026-12-01. They are the CDC's, untouched.
LEVEL_WORDS: dict[int, str] = {
    1: "Practice Usual Precautions",
    2: "Practice Enhanced Precautions",
    3: "Reconsider Nonessential Travel",
    4: "Avoid All Travel",
}

_LEVEL = re.compile(r"^\s*Level\s+([1-4])\b\s*[-–—:]")


@dataclass(frozen=True)
class NoticesFeed:
    """The notices of the feed, newest first."""

    items: tuple[HealthItem, ...]


def _text(element: Optional[ET.Element]) -> Optional[str]:
    if element is None or element.text is None:
        return None
    value = element.text.strip()
    return value or None


def level_of(title: str) -> Optional[int]:
    """The level a title states ("Level 2 - ..." is 2); ``None`` when it does not start with one: never guessed."""
    match = _LEVEL.match(title)
    return int(match.group(1)) if match else None


def parse_cdc(content: bytes) -> tuple[HealthItem, ...]:
    """The notices of the feed. Only ``title``, ``link`` and ``pubDate`` of an item are read: never its ``description``.

    An item with no title or no ``http(s)`` link is skipped; a feed with no channel raises.
    """
    root = ET.fromstring(content)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("the CDC feed has no channel")
    attribution = credit_text("health_cdc")
    items: list[HealthItem] = []
    for element in channel.findall("item")[:MAX_ITEMS]:
        title = _text(element.find("title"))
        url = _text(element.find("link"))
        if title is None or url is None or not url.startswith(("https://", "http://")):
            continue
        published = http_date_to_epoch(_text(element.find("pubDate")))
        level = level_of(title)
        items.append(
            HealthItem(
                source="cdc",
                kind="travel_notice",
                title=title,
                url=url,
                summary=None,
                published_utc=int(published) if published is not None else None,
                level=level,
                level_text=LEVEL_WORDS[level] if level is not None else None,
                derived=["level"] if level is not None else [],
                attribution=attribution,
            )
        )
    items.sort(key=lambda item: -(item.published_utc or 0))
    return tuple(items)


class CDCNoticesCollector(BaseCollector[NoticesFeed]):
    """The CDC's Travel Health Notices: one request every six hours (conditional if the server ever gives a validator)."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="health_cdc",
            name="CDC Travel Health Notices",
            domain="health",
            ttl_seconds=TTL_S,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def fetch_feed(self) -> NoticesFeed:
        return await self.fetch("feed")

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[NoticesFeed]:
        previous: Optional[CacheEntry[NoticesFeed]] = kwargs.get("previous")
        old = (previous.validators or {}) if previous is not None else {}
        headers = {}
        if old.get("ETag"):
            headers["If-None-Match"] = old["ETag"]
        if old.get("Last-Modified"):
            headers["If-Modified-Since"] = old["Last-Modified"]
        resp = await self._get(client, CDC_FEED, headers=headers)
        if resp.status_code == 304:
            if previous is None:
                raise ValueError("the CDC answered 304 Not Modified to a request that was not conditional")
            return Collected(previous.value, validators=old or None)
        resp.raise_for_status()
        content = resp.content
        items = await clock.run_blocking(lambda: parse_cdc(content))
        if not items:
            raise ValueError("the CDC feed has no notice that can be read")
        validators = {name: resp.headers[name] for name in ("ETag", "Last-Modified") if resp.headers.get(name)}
        return Collected(NoticesFeed(items), validators=validators or None)
