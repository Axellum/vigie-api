"""The notices of incidents in the French nuclear installations (``GET /v1/nuclear/notices``, ADR 0079), from the ASNR's feed.

Not a hazard, not a vigilance, never a notification: a notice at INES level 0 or 1 is not a danger to the public, and a real accident
goes through the prefecture and FR-Alert, not through this route. Nothing here enters ``/v1/geojson/hazards``, the frame or the Home
Assistant integration.
"""

from __future__ import annotations

from typing import Optional

from app import clock
from app.attribution import credit_text
from app.collectors.asnr_nuclear import AsnrNuclearNoticesCollector, NoticeFeed, RawNotice
from app.collectors.base import CollectorUnavailableError
from app.models.nuclear import NuclearNotice, NuclearNotices, NuclearSiteRef
from app.services.geodesy import haversine_km
from app.services.nuclear_sites import NuclearSite, find_site, ines_level

CREDIT = ("asnr_nuclear_notices",)
DEFAULT_RADIUS_KM = 100.0
MAX_RADIUS_KM = 500.0
MAX_DAYS = 3650
NOTE = (
    "Notices of incidents of the nuclear installations, as the ASNR publishes them. An incident at INES level 0 or 1 is not a danger "
    "to the public. This is not a warning and not a vigilance, and it never raises an alert: in case of a real accident the public is told "
    "by the prefecture and by FR-Alert. The site and the INES level are worked out by Vigie from the words of the notice (`derived`)."
)


def _ref(site: NuclearSite, distance_km: Optional[float]) -> NuclearSiteRef:
    return NuclearSiteRef(id=site.id, name=site.name, lat=site.lat, lon=site.lon, distance_km=distance_km)


def _notice(raw: RawNotice, site: Optional[NuclearSite], distance_km: Optional[float]) -> NuclearNotice:
    return NuclearNotice(
        id=raw.id,
        title=raw.title,
        description=raw.description,
        url=raw.url,
        published_utc=raw.published_utc,
        site=_ref(site, distance_km) if site is not None else None,
        ines_level=ines_level(raw.title, raw.description),
        derived=["site", "ines_level"],
    )


def build_response(
    feed: NoticeFeed,
    *,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius_km: Optional[float] = None,
    days: Optional[int] = None,
    stale: bool = False,
    fetched_age_s: Optional[int] = None,
) -> NuclearNotices:
    """The notices of the feed newest first, those of the last ``days`` days, and with a position those whose site is within ``radius_km``."""
    placed = lat is not None and lon is not None
    oldest = clock.wall() - days * 86_400 if days is not None else None
    notices: list[NuclearNotice] = []
    unplaced = 0
    for raw in sorted(feed.notices, key=lambda item: -(item.published_utc or 0)):
        if oldest is not None and (raw.published_utc is None or raw.published_utc < oldest):
            continue
        site = find_site(raw.title, raw.description)
        distance: Optional[float] = None
        if placed:
            if site is None:
                unplaced += 1
                continue
            distance = round(haversine_km(lat, lon, site.lat, site.lon), 1)  # type: ignore[arg-type]
            if distance > (radius_km if radius_km is not None else DEFAULT_RADIUS_KM):
                continue
        notices.append(_notice(raw, site, distance))
    return NuclearNotices(
        status="available",
        lat=lat,
        lon=lon,
        radius_km=(radius_km if radius_km is not None else DEFAULT_RADIUS_KM) if placed else None,
        days=days,
        feed_published_utc=feed.published_utc,
        unplaced=unplaced if placed else None,
        notices=notices,
        stale=stale,
        fetched_age_s=fetched_age_s,
        note=NOTE,
        attribution=credit_text(*CREDIT),
    )


async def query_notices(
    collector: AsnrNuclearNoticesCollector,
    *,
    lat: Optional[float] = None,
    lon: Optional[float] = None,
    radius_km: Optional[float] = None,
    days: Optional[int] = None,
) -> NuclearNotices:
    try:
        fetched = await collector.fetch_ex("feed")
    except CollectorUnavailableError:
        return NuclearNotices(
            status="unavailable",
            lat=lat,
            lon=lon,
            radius_km=radius_km,
            days=days,
            note="The ASNR's feed could not be read; try again later.",
            attribution=credit_text(*CREDIT),
        )
    return build_response(fetched.value, lat=lat, lon=lon, radius_km=radius_km, days=days, stale=fetched.stale, fetched_age_s=fetched.age_s)
