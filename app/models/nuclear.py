"""Pydantic models of the notices of incidents in the French nuclear installations (``GET /v1/nuclear/notices``, ASNR, ADR 0079)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.stale_answer import StaleAge

NoticesStatus = Literal["available", "unavailable"]


class NuclearSiteRef(BaseModel):
    """The nuclear site a notice names, found by Vigie in its words."""

    id: str = Field(description="Vigie's identifier of the site (`cattenom`, `la-hague`…)")
    name: str = Field(description="The usual name of the site")
    lat: float = Field(description="WGS84 latitude of the site: one point, not its fence (`app/data/nuclear-sites.NOTICE.md`)")
    lon: float
    distance_km: Optional[float] = Field(default=None, description="From the asked position (`lat`, `lon`), when one was asked")


class NuclearNotice(BaseModel):
    """One notice of incident of the ASNR. `title`, `description`, `url` and `published_utc` are the ASNR's; `site` and `ines_level` are Vigie's."""

    id: str = Field(description="The ASNR's identifier of the item (`guid`)")
    title: str = Field(description="The ASNR's title, in French, as given")
    description: Optional[str] = Field(default=None, description="The ASNR's text, in French, as given (tags and entities removed)")
    url: str = Field(description="The notice on the ASNR's site")
    published_utc: Optional[int] = Field(
        default=None,
        description="When the ASNR published the notice (UTC epoch seconds): not the day of the event, which its text gives",
    )
    site: Optional[NuclearSiteRef] = Field(
        default=None,
        description="The site the title or the text names (`null`: it names none, or more than one: never placed at a guess)",
    )
    ines_level: Optional[int] = Field(
        default=None,
        ge=0,
        le=7,
        description=(
            "The level of the INES scale the text states (« au niveau 1 de l'échelle INES »). `null`: no level is stated "
            "(an event « non classé » or « hors échelle » too), which is not level 0; `0` is a level the text states"
        ),
    )
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie, not given by the ASNR (`site`, `ines_level`)")


class NuclearNotices(StaleAge):
    status: NoticesStatus = Field(description="`available`, or `unavailable` when the feed could not be read and no copy is kept")
    lat: Optional[float] = Field(default=None, description="The asked position")
    lon: Optional[float] = None
    radius_km: Optional[float] = Field(default=None, description="The radius asked around the position (given only with a position)")
    days: Optional[int] = Field(default=None, description="The age asked, in days")
    feed_published_utc: Optional[int] = Field(default=None, description="The date the ASNR gives the feed (UTC epoch seconds)")
    unplaced: Optional[int] = Field(
        default=None,
        description="With a position: how many notices of the period name no known site (or two) and are left out, since they cannot be placed",
    )
    notices: list[NuclearNotice] = Field(default_factory=list, description="Newest first")
    stale: bool = Field(default=False, description="A copy kept from an earlier read: the ASNR could not be read now")
    note: str
    attribution: str
