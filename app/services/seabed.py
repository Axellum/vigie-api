"""The sea floor under a surf spot: the profiles of ``app/data/surf-seabed-profiles.json.gz``, read once in Litto3D (ADR 0083).

The file is built offline by ``tools/build_seabed_profiles.py``; this module only reads it. A spot that is not in it (it covers
Nouvelle-Aquitaine) gets ``not_surveyed``, never a profile borrowed from another spot.
"""

from __future__ import annotations

import gzip
import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.models.seabed import SpotSeabed
from app.services import surf

SEABED_FILE = Path(__file__).resolve().parents[1] / "data" / "surf-seabed-profiles.json.gz"


@lru_cache(maxsize=1)
def seabed_file() -> dict[str, Any]:
    with gzip.open(SEABED_FILE, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def for_spot(spot_id: str) -> SpotSeabed:
    """The profiles of a spot; ``surf.UnknownSpot`` for an id the instance does not have."""
    surf.find_spot(spot_id)
    data = seabed_file()
    entry = data["spots"].get(spot_id)
    if entry is None:
        return SpotSeabed(spot_id=spot_id, status="not_surveyed")
    return SpotSeabed(
        spot_id=spot_id,
        status="ok",
        survey=data["survey"],
        vertical_reference=data["vertical_reference"],
        profile=data["profile"],
        profiles=entry["profiles"],
        derived=entry["derived"],
        derived_note=data["derived"],
        not_for_navigation=bool(data["not_for_navigation"]),
        licence=data["licence"],
        attribution=data["attribution"],
    )
