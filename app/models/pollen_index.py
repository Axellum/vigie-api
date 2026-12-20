"""Pydantic models of the pollen index of the French communes (Atmo France / AASQA, ``GET /v1/pollen-index``, ADR 0058)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.stale_answer import StaleAnswer

PollenIndexStatus = Literal["available", "outside_coverage", "unavailable"]
# Atmo France's words for the six levels of the index, in French as Atmo publishes them; the English words of the API are ours.
POLLEN_LEVEL_LABELS: dict[int, str] = {1: "very low", 2: "low", 3: "moderate", 4: "high", 5: "very high", 6: "extremely high"}


class PollenCommuneRef(BaseModel):
    code: str = Field(description="INSEE code of the commune whose index is given")
    name: str = Field(description="The commune's name as Atmo France writes it")
    distance_km: float = Field(description="From the position asked to the centre of the commune, calculated by Vigie")


class PollenTaxonLevel(BaseModel):
    """One taxon on one day: its level of the index and its modelled concentration."""

    level: Optional[int] = Field(default=None, ge=1, le=6, description="1 very low to 6 extremely high; null when Atmo gave none")
    grains_m3: Optional[float] = Field(default=None, ge=0, description="Modelled concentration (grains/m³); null when Atmo gave none")


class PollenIndexDay(BaseModel):
    """The pollen index of one day: the highest level of the six taxa, and each taxon."""

    date: str = Field(description="The day (YYYY-MM-DD)")
    level: int = Field(ge=1, le=6, description="The index of the day: the highest level of the six taxa (1 very low to 6 extremely high)")
    label: str = Field(description="`very low`, `low`, `moderate`, `high`, `very high` or `extremely high` (Vigie's English words for Atmo's levels)")
    alert: Optional[bool] = Field(default=None, description="Atmo's alert flag of the day, as published; null when not given")
    updated: Optional[str] = Field(default=None, description="When the association published it, as Atmo writes it (date_maj)")
    taxa: dict[str, PollenTaxonLevel] = Field(
        default_factory=dict, description="Per taxon: `alder`, `birch`, `olive`, `grass`, `mugwort`, `ragweed`"
    )


class PollenIndexResponse(StaleAnswer):
    """The pollen index of the commune of a position, from today: the day, the next day and, when the association gives it, the day after.

    When Atmo France cannot be read, its last answer is served up to 48 hours old, with ``stale`` and ``fetched_age_s``."""

    status: PollenIndexStatus
    lat: float
    lon: float
    commune: Optional[PollenCommuneRef] = None
    issuer: Optional[str] = Field(default=None, description="The regional association (AASQA) that published the index, as Atmo names it")
    days: list[PollenIndexDay] = Field(default_factory=list, description="From today (the day of Paris), at most three")
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie")
    note: Optional[str] = None
    attribution: str
