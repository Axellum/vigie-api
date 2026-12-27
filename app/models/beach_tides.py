"""Pydantic models of the tide at the beaches of France (``GET /v1/beaches/tides``)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class BeachTidesResponse(BaseModel):
    """The high and low waters of every beach of France of the list of the towns, served pre-serialized."""

    status: Literal["ok"] = Field(description="Always `ok`: the tide is computed from files bundled with the API")
    start_utc: int = Field(description="The start of the window (Unix seconds): the times of the curves count from it")
    end_utc: int = Field(description="The end of the window (Unix seconds)")
    count: int = Field(description="The number of beaches (rows)")
    curves: list[list[tuple[int, Literal[0, 1], int]]] = Field(
        description="The curves the beaches name. Each is the list of its turns, in order: `[minutes, high, cm]`, the minutes from "
        "`start_utc` (the first turn is the last one before the window, so its minutes are zero or negative; the last one is the first after it), "
        "`1` for a high water and `0` for a low one, and the height in centimetres above the model's mean sea level, not a chart datum"
    )
    fields: list[str] = Field(description="The columns of each row of `beaches`: place_id, lat, lon, curve")
    beaches: list[tuple[str, float, float, Optional[int]]] = Field(
        description="One row per beach of `GET /v1/towns/weather`, in its order: its `place_id`, its point, and the position of its curve in `curves` "
        "(`null`: a beach of a lake or a river, one that does not face the open sea for sure, or no tide known there)"
    )
    tide_without_waves: list[str] = Field(
        description="The ids of the beaches (`GET /v1/beaches`) and of the bathing sites (`GET /v1/sea/places`) of mainland France and "
        "Corsica without an `exposure`, where the tide of `GET /v1/tides` holds all the same: the water joins the open sea within 2 km by a "
        "passage of 300 m at least (worked out by Vigie). Their waves stay unknown; a beach of this list has no curve here"
    )
    derived: list[str]
    note: str
    disclaimer: str
    attribution: str
