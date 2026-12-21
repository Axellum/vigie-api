"""Downhill ski pistes and lifts for pilot French ski areas (``GET /v1/ski/pistes``, ``GET /v1/ski/pistes/{area_id}``)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class SkiPisteIndexItem(BaseModel):
    id: str
    name: str
    country: str = Field(description="ISO 3166-1 code (`FR`)")
    lat: float
    lon: float
    bbox: list[float] = Field(description="west, south, east, north")
    foot_m: Optional[int] = None
    top_m: Optional[int] = None
    piste_count: int
    lift_count: int
    gzip_bytes: int


class SkiPisteIndexResponse(BaseModel):
    status: Literal["ok"] = "ok"
    osm_data_utc: str
    ign_read_utc: str
    dem_source: str
    count: int
    total_gzip_bytes: int
    areas: list[SkiPisteIndexItem]
    derived: list[str]
    licence: str
    attribution: str
    note: str


class SkiPisteLiftMatch(BaseModel):
    osm_id: int
    name: Optional[str] = None
    aerialway: str
    kind: Literal["drag", "chair", "gondola", "other"]
    ascent_min: float = Field(description="Ascent duration in minutes (OSM tag when available, else estimated by lift kind)")
    duration_source: Literal["osm_tag", "estimated_by_kind"]
    dist_bot_m: int
    dist_top_m: int


class SkiPisteLift(BaseModel):
    osm_id: int
    name: Optional[str] = None
    aerialway: str
    kind: Literal["drag", "chair", "gondola", "other"]
    occupancy: Optional[int] = None
    capacity_pph: Optional[int] = None
    duration_min_osm: Optional[float] = None
    bot_m: float
    top_m: float
    length_horiz_m: float
    length_3d_m: float
    bot_ll: list[float]
    top_ll: list[float]
    coords: list[list[float]]


class SkiPisteKeyPoints(BaseModel):
    top: list[float]
    mid: list[float]
    bot: list[float]


class SkiPisteHorizon(BaseModel):
    top: str = Field(description="Base64-encoded 180-byte uint8 horizon profile (2 deg azimuth, 0.5 deg elevation step)")
    mid: str = Field(description="Base64-encoded 180-byte uint8 horizon profile at midpoint")
    bot: str = Field(description="Base64-encoded 180-byte uint8 horizon profile at bottom")


class SkiPiste(BaseModel):
    id: str
    osm_id: int
    name: Optional[str] = None
    ref: Optional[str] = None
    difficulty: Optional[Literal["novice", "easy", "intermediate", "advanced", "expert", "freeride", "extreme"]] = None
    grooming: Optional[str] = None
    lit: Optional[str] = None
    surface: Optional[str] = None
    was_flipped: bool = False
    open_status: Optional[Literal["open", "closed"]] = Field(
        default=None,
        description="Always null: no open live status source exists; Vigie never invents open/closed state",
    )
    top_m: float
    mid_m: float
    bot_m: float
    drop_m: float
    length_horiz_m: float
    length_3d_m: float
    avg_slope_deg: float
    max_slope_deg: float
    terrain_aspect_deg: float
    exposure_cardinal: str
    exposure_class: Literal["adret", "ubac", "east", "west", "flat"]
    svf: float
    sx_8sectors: dict[str, float]
    key_points: SkiPisteKeyPoints
    horizon_b64: SkiPisteHorizon
    profile: list[list[int]] = Field(description="Compact [distance_m, elevation_m] pairs along the piste")
    coords: list[list[float]] = Field(description="Downhill-oriented [lon, lat] polyline coordinates")
    lift_match: Optional[SkiPisteLiftMatch] = None


class SkiPistesResponse(BaseModel):
    status: Literal["available", "outside_coverage"]
    area_id: str
    name: str
    country: Optional[str] = None
    lat: float
    lon: float
    bbox: list[float]
    foot_m: Optional[int] = None
    top_m: Optional[int] = None
    dem_source: Optional[str] = None
    osm_data_utc: Optional[str] = None
    ign_read_utc: Optional[str] = None
    piste_count: int
    lift_count: int
    pistes_named: int
    pistes_with_lift_match: int
    flipped_to_downhill: int
    exposure_counts: dict[str, int]
    pistes: list[SkiPiste]
    lifts: list[SkiPisteLift]
    derived: list[str]
    licence: str
    attribution: str
    note: str
