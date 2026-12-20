"""Pydantic models of the gases of the stranded sargassum in Martinique (Madininair, ``GET /v1/sargassum/gases``, ADR 0060)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.models.stale_answer import StaleAnswer

SargassumGasesStatus = Literal["available", "outside_coverage", "unavailable"]
# Vigie's English words for Madininair's five levels ("Très faible", "Faible", "Moyen", "Elevé", "Très élevé").
SARGASSUM_LEVEL_LABELS: dict[int, str] = {1: "very low", 2: "low", 3: "medium", 4: "high", 5: "very high"}


class SargassumGas(BaseModel):
    """One gas at one site: the mean of the 24 hours before the bulletin, and its level on Madininair's scale."""

    ppm: Optional[float] = Field(default=None, ge=0, description="Mean concentration of the 24 hours (ppm); null when the site gave none")
    shown: Optional[str] = Field(default=None, description='The value as Madininair shows it (for example "<0.03" under the detection limit)')
    level: Optional[int] = Field(default=None, ge=1, le=5, description="1 very low to 5 very high, Madininair's scale; null when none")
    label: Optional[str] = Field(default=None, description="`very low`, `low`, `medium`, `high` or `very high` (Vigie's English words)")
    intensity: Optional[str] = Field(default=None, description="Madininair's word for the level, in French as published")
    uptime_pct: Optional[int] = Field(default=None, ge=0, le=100, description="Share of the 24 hours the sensor worked, as published")


class SargassumCommune(BaseModel):
    code: Optional[str] = Field(default=None, description="INSEE code of the commune of the site, as Madininair gives it")
    name: Optional[str] = Field(default=None, description="The commune's name as Madininair writes it")
    distance_km: Optional[float] = Field(
        default=None, description="From the position asked to the centre of the commune (the API gives no position for the sites), calculated by Vigie"
    )


class SargassumSiteReading(BaseModel):
    id: int = Field(description="Madininair's number of the site")
    name: str = Field(description="The site as Madininair names it (place - commune)")
    network: Optional[str] = Field(default=None, description="`fixe` or `complementaire`, Madininair's network of the site")
    commune: SargassumCommune
    h2s: Optional[SargassumGas] = Field(default=None, description="Hydrogen sulphide, the gas of the rotting sargassum")
    nh3: Optional[SargassumGas] = Field(default=None, description="Ammonia")


class SargassumGasesResponse(StaleAnswer):
    """The daily bulletin of the gases of the stranded sargassum in Martinique, the sites nearest the position first.

    When Madininair cannot be read, its last answer is served up to 48 hours old, with ``stale`` and ``fetched_age_s``."""

    status: SargassumGasesStatus
    lat: float
    lon: float
    date: Optional[str] = Field(default=None, description="The day of the bulletin (YYYY-MM-DD, in Martinique); published at noon there")
    highest_level: Optional[int] = Field(default=None, ge=1, le=5, description="The highest H2S level of the sites of the bulletin")
    highest_label: Optional[str] = None
    sites: list[SargassumSiteReading] = Field(default_factory=list, description="The sites of the bulletin, nearest commune centre first")
    derived: list[str] = Field(default_factory=list, description="The fields worked out by Vigie")
    note: Optional[str] = None
    attribution: str
