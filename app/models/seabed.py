"""The sea floor under a surf spot, as the sea-floor profiles file bundles it (ADR 0083 and 0084)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class SeabedAxis(BaseModel):
    from_m: int = Field(description="Where the first value is, in metres along the profile; negative is inland")
    to_m: int = Field(description="Where the last value is, in metres seaward of the spot")
    step_m: int = Field(description="Distance between two values")
    offsets_m: list[int] = Field(description="Where each profile runs along the beach, relative to the spot (metres; negative is to the left looking at the sea)")
    unit: str = Field(description="Unit of the values: `decimetre`, so 12 is 1.2 m")
    null: str = Field(description="What a `null` value means")


class SeabedDerived(BaseModel):
    """Worked out by Vigie from the profiles (medians over the profiles that have the value); `null` is not worked out."""

    shoreline_m: Optional[int] = Field(default=None, description="Where the profile goes down through 0 m IGN69")
    upper_slope_pct: Optional[float] = Field(default=None, description="Slope from 0 down to -3 m IGN69")
    distance_to_minus5_m: Optional[int] = Field(default=None, description="Where the profile reaches -5 m IGN69")
    profiles_with_bar: int = Field(description="Profiles where a bar of sand was found")
    bar_amplitude_m: Optional[float] = None
    bar_crest_m: Optional[int] = None
    profiles_with_step: int = Field(description="Profiles with a jump of 0.6 m or more in 5 m (a ledge, a rock or a wreck as much as a bar)")
    profiles_complete: int = Field(description="Profiles with at most a tenth of their values missing")
    missing_values: int


class SpotSeabed(BaseModel):
    spot_id: str
    status: Literal["ok", "not_surveyed"] = Field(
        description="`not_surveyed`: the spot is not in the survey that is bundled (Nouvelle-Aquitaine only); nothing else is filled in"
    )
    survey: Optional[str] = Field(default=None, description="When it was flown. A bar of sand moves in days after a storm: this is a photograph, not today")
    vertical_reference: Optional[str] = Field(default=None, description="The values are heights in IGN69, not above the tide model's mean level")
    profile: Optional[SeabedAxis] = None
    profiles: Optional[list[list[Optional[int]]]] = Field(
        default=None, description="One list of values per profile (heights in decimetres, `null` for no data, never filled in)"
    )
    derived: Optional[SeabedDerived] = None
    derived_note: Optional[str] = Field(default=None, description="How `derived` is worked out (ours)")
    not_for_navigation: bool = True
    licence: Optional[str] = None
    attribution: Optional[str] = None
