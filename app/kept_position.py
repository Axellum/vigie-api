"""What leaves the API or stays in it is kept to 0.01° (about 1 km): never the position of a person (ADR 0102).

The answers are worked out at the position asked, in memory; what goes to a third party (Géorisques), what is written down
(``POST /v1/zones``, ``POST /v1/watched-points``) and what a connection of ``/v1/stream`` follows are rounded first.
"""

from __future__ import annotations

KEPT_DECIMALS = 2  # 0.01°: about 1.1 km of latitude, 0.8 km of longitude at 45°


def kept_degree(value: float) -> float:
    """``value`` rounded to ``KEPT_DECIMALS`` decimals, ``-0.0`` written ``0.0``."""
    return round(float(value), KEPT_DECIMALS) + 0.0
