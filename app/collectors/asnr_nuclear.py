"""The ASNR's notices of incidents in the French nuclear installations (ADR 0079).

The Autorité de sûreté nucléaire et de radioprotection (ASNR) publishes each notice of an incident (an « événement significatif » of an
installation, with its INES level when it has one) in an RSS 2.0 feed: https://reglementation-controle.asnr.fr/rss/avis-incidents-INB
(listed with the ASNR's other feeds in the dataset "Flux RSS de l'Autorité de sûreté nucléaire et de radioprotection" of data.gouv.fr,
Licence Ouverte 2.0, read on 2026-12-01). Read on 2026-12-01: 50 items (the last seven months), 44 kB, each with a French ``title``, a
``pubDate`` (when the ASNR published the notice, not the day of the event, which the text gives), a ``link``, a ``guid`` and a
``description`` of one to four sentences. **No category and no position**: the site and the INES level are worked out by Vigie from the
words (``app/services/nuclear_sites.py``), never read from the feed.

The answer carries ``Last-Modified`` (no ``ETag``) and ``cache-control: public, s-maxage=600``: the feed is asked with
``If-Modified-Since``, kept the ``s-maxage`` the server says (10 minutes, at least, at most an hour), and only when a client asks. The
answer of 2026-12-01 is recorded in ``tests/fixtures/asnr``.
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Optional

import httpx

from app import clock
from app.collectors.base import BaseCollector, CacheEntry, Collected, Fetched, http_date_to_epoch

PROVIDER_ID = "asnr_nuclear_notices"
FEED_URL = "https://reglementation-controle.asnr.fr/rss/avis-incidents-INB"
DEFAULT_TTL_S = 600  # what the server says (``s-maxage``), used when it says nothing readable
MIN_TTL_S = 600
MAX_TTL_S = 3600
MAX_ITEMS = 200  # the feed holds 50; far more is a mistake

_S_MAXAGE = re.compile(r"(?:^|[\s,])s-maxage=(\d+)", re.IGNORECASE)
_MAXAGE = re.compile(r"(?:^|[\s,])max-age=(\d+)", re.IGNORECASE)


@dataclass(frozen=True)
class RawNotice:
    """One item of the feed, in the ASNR's words (the title and the description with their tags and entities removed)."""

    id: str
    title: str
    description: Optional[str]
    url: str
    published_utc: Optional[int]


@dataclass(frozen=True)
class NoticeFeed:
    notices: tuple[RawNotice, ...]  # in the order of the feed, newest first
    published_utc: Optional[int]  # the ``pubDate`` of the channel


def plain(text: str) -> str:
    """The words of a text that may hold tags and entities: no tag, entities decoded, every run of spaces one space."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()


def _text(element: Optional[ET.Element]) -> Optional[str]:
    if element is None or element.text is None:
        return None
    value = plain(element.text)
    return value or None


def parse_feed(content: bytes) -> NoticeFeed:
    """The notices of the feed. An item with no title or no link is skipped; a feed with no channel raises."""
    root = ET.fromstring(content)
    channel = root.find("channel")
    if channel is None:
        raise ValueError("the ASNR feed has no channel")
    notices: list[RawNotice] = []
    for element in channel.findall("item")[:MAX_ITEMS]:
        title = _text(element.find("title"))
        url = _text(element.find("link"))
        if title is None or url is None:
            continue
        published = http_date_to_epoch(_text(element.find("pubDate")))
        notices.append(
            RawNotice(
                id=_text(element.find("guid")) or url,
                title=title,
                description=_text(element.find("description")),
                url=url,
                published_utc=int(published) if published is not None else None,
            )
        )
    channel_date = http_date_to_epoch(_text(channel.find("pubDate")))
    return NoticeFeed(tuple(notices), int(channel_date) if channel_date is not None else None)


def cache_lifetime_s(cache_control: Optional[str]) -> float:
    """How long the server says the feed stays valid (``s-maxage``, else ``max-age``), kept between 10 minutes and an hour."""
    if cache_control:
        for pattern in (_S_MAXAGE, _MAXAGE):
            match = pattern.search(cache_control)
            if match:
                return float(min(max(int(match.group(1)), MIN_TTL_S), MAX_TTL_S))
    return float(DEFAULT_TTL_S)


class AsnrNuclearNoticesCollector(BaseCollector[NoticeFeed]):
    """The feed of the notices of incidents, one conditional request every 10 minutes at most, only when a client asks."""

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id=PROVIDER_ID,
            name="ASNR notices of incidents in the nuclear installations",
            domain="nuclear",
            ttl_seconds=DEFAULT_TTL_S,
            timeout_seconds=20.0,
            http_client=http_client,
        )

    async def fetch_feed(self) -> Fetched[NoticeFeed]:
        """The feed, and whether it is the last answer served after a failure (``stale``)."""
        return await self.fetch_ex("feed")

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[NoticeFeed]:
        previous: Optional[CacheEntry[NoticeFeed]] = kwargs.get("previous")
        headers = {"Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.5"}
        if previous is not None and previous.validators and previous.validators.get("Last-Modified"):
            headers["If-Modified-Since"] = previous.validators["Last-Modified"]
        response = await self._get(client, FEED_URL, headers=headers)
        lifetime = cache_lifetime_s(response.headers.get("cache-control"))
        if response.status_code == 304:
            if previous is None:
                raise ValueError("the ASNR answered 304 Not Modified to a request that was not conditional")
            return Collected(previous.value, fresh_for_s=lifetime, validators=previous.validators)
        response.raise_for_status()
        content = response.content
        feed = await clock.run_blocking(lambda: parse_feed(content))
        if not feed.notices:
            raise ValueError("the ASNR feed has no item that can be read")
        validators = {"Last-Modified": response.headers["Last-Modified"]} if response.headers.get("Last-Modified") else None
        return Collected(feed, fresh_for_s=lifetime, validators=validators)
