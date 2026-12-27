"""The lightning Meteosat saw in the last hour over France and around (ADR 0137)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field

LightningStatus = Literal["ok", "late", "unknown"]
LightningReason = Literal["starting", "catching_up", "source_unreachable", "source_stopped"]


class LightningArea(BaseModel):
    """The box that is read, in degrees. Outside it nothing is known."""

    south: float
    west: float
    north: float
    east: float


class LightningShift(BaseModel):
    """How far each flash was moved from the place the source gives, in km."""

    south: float
    west: float


class RecentLightning(BaseModel):
    """What the last image shows, and how old it is. ``flashes`` is null whenever that is not known."""

    status: LightningStatus = Field(
        ...,
        description="`ok`: the newest image is 10 minutes old at most. `late`: 10 to 20 minutes, the storm may have moved. `unknown`: no image, or one "
        "more than 20 minutes old: `flashes` is null, which never means that there is no lightning",
    )
    reason: Optional[LightningReason] = Field(
        None,
        description="why it is not `ok` (null when it is): `starting`, nothing was read yet; `catching_up`, a long answer is being read in several "
        "turns; `source_unreachable`, the last read failed; `source_stopped`, the source answers but its newest image is old",
    )
    server_utc: int = Field(..., description="when this answer was made (epoch s): the ages and the delay are counted from it")
    image_utc: Optional[int] = Field(None, description="the time of the newest image read (epoch s); null when none was")
    delay_s: Optional[int] = Field(None, description="how old that image is, in seconds (from its read when it is dated later than it); null when none was read")
    window_s: int = Field(..., description="how far back the flashes go, in seconds before `server_utc`")
    area: LightningArea
    shift_km: LightningShift = Field(
        ..., description="each flash is moved by this much from the place of the source: the satellite sees the top of the cloud from the south"
    )
    columns: list[str] = Field(..., description="what each number of a flash is")
    flashes: Optional[list[tuple[float, float, float, int]]] = Field(
        None,
        description="longitude, latitude, age in minutes, radius in km (no part of the flash is farther), the newest first. An empty list: the image was "
        "read and shows none in the area. At most one flash, the newest and with its own radius, for each square of about 3 km and each quarter of an hour",
    )
    derived: list[str] = Field(default_factory=lambda: ["status", "reason", "delay_s", "flashes"], description="what Vigie worked out, not the source")
    attribution: str
