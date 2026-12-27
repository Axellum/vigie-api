"""Space weather collector: NOAA Space Weather Prediction Center (SWPC).

Tracks the planetary geomagnetic Kp index (0 to 9) and the storm scale (G1 to G5).
It matters for:

- GPS / GNSS accuracy at sea and on mobile terminals (M5Stack Tab5).
- HF radio propagation and blackout risk on the high seas.
"""

from __future__ import annotations

from typing import Any, Literal, Optional

import httpx

from app import clock
from app.attribution import SPACE_WEATHER, credit_text
from app.collectors.base import BaseCollector, optional_float, parse_iso_utc
from app.models.schemas import SpaceWeatherStatus

StormScale = Literal["G0", "G1", "G2", "G3", "G4", "G5"]


def kp_to_noaa_g_scale(kp: float) -> StormScale:
    """Convert a planetary Kp index to the NOAA geomagnetic storm level (G0-G5)."""
    if kp >= 9.0:
        return "G5"
    if kp >= 8.0:
        return "G4"
    if kp >= 7.0:
        return "G3"
    if kp >= 6.0:
        return "G2"
    if kp >= 5.0:
        return "G1"
    return "G0"


# A Kp is dated from the start of its interval of 3 hours and published at its end: the latest is 3 to 6 hours old. Over this, an
# interval at least is missing, and the file says nothing of now.
MAX_KP_AGE_S = 9 * 3600


class NOAASWPCCollector(BaseCollector[SpaceWeatherStatus]):
    """Asynchronous collector of the NOAA SWPC planetary Kp index."""

    KP_URL = "https://services.swpc.noaa.gov/products/noaa-planetary-k-index.json"

    def __init__(self, http_client: Optional[httpx.AsyncClient] = None) -> None:
        super().__init__(
            provider_id="noaa_swpc",
            name="NOAA Space Weather Prediction Center (Planetary Kp)",
            domain="space",
            # The page says the chart is updated every minute and the file sends max-age=60
            # (https://www.spaceweather.gov/products/planetary-k-index); the index itself has 3-hour
            # intervals, so 5 minutes loses nothing.
            ttl_seconds=300,
            http_client=http_client,
        )

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> SpaceWeatherStatus:
        resp = await self._get(client, self.KP_URL)
        resp.raise_for_status()
        status = self.parse_kp_json(resp.json())
        if status.measured_utc is not None and clock.wall() - status.measured_utc > MAX_KP_AGE_S:
            return SpaceWeatherStatus()  # unknown, and an answer: a failure would be asked again at once, for the same file
        return status

    @staticmethod
    def _kp(value: Any) -> Optional[float]:
        """A Kp, or ``None`` for a missing one or a number out of 0 to 9: a gap written 99 or -1 is no storm, nor a calm."""
        number = optional_float(value)
        return None if number is None or not 0.0 <= number <= 9.0 else number

    @staticmethod
    def _kp_of_row(row: Any, kp_column: Optional[int]) -> Optional[float]:
        """Read the Kp value of one row (an object ``{"Kp": ...}`` or a list indexed by the header)."""
        if isinstance(row, dict):
            for key in ("Kp", "kp", "kp_index"):
                if key in row:
                    return NOAASWPCCollector._kp(row[key])
            return None
        if isinstance(row, list) and kp_column is not None and len(row) > kp_column:
            return NOAASWPCCollector._kp(row[kp_column])
        return None

    @staticmethod
    def parse_kp_json(payload: Any) -> SpaceWeatherStatus:
        """Extract the latest valid Kp from the NOAA SWPC JSON.

        Two layouts are supported: a list of objects (``{"time_tag", "Kp", ...}``, the
        current one) and a list of lists whose first row is a header. Raises ``ValueError``
        when no Kp can be read: no default value is invented.
        """
        if not isinstance(payload, list) or not payload:
            raise ValueError("NOAA SWPC Kp payload is empty")

        kp_column: Optional[int] = None
        time_column: Optional[int] = None
        header = payload[0]
        if isinstance(header, list):
            names = [str(name).strip().lower() for name in header]
            kp_column = names.index("kp") if "kp" in names else None
            time_column = names.index("time_tag") if "time_tag" in names else None

        kp_val: Optional[float] = None
        kp_row: Any = None
        for row in reversed(payload):
            kp_val = NOAASWPCCollector._kp_of_row(row, kp_column)
            if kp_val is not None:
                kp_row = row
                break
        if kp_val is None:
            raise ValueError("NOAA SWPC Kp payload has no readable Kp value")

        kp_val = round(kp_val, 1)
        return SpaceWeatherStatus(
            solar_kp=kp_val,
            solar_storm_level=kp_to_noaa_g_scale(kp_val),
            gps_degraded=bool(kp_val >= 6.0),
            hf_radio_blackout_risk=bool(kp_val >= 5.0),
            attribution=credit_text(*SPACE_WEATHER),
        ).with_measured_utc(NOAASWPCCollector._time_of_row(kp_row, time_column))

    @staticmethod
    def _time_of_row(row: Any, time_column: Optional[int]) -> Optional[int]:
        """The start of the 3-hour interval of a row (``time_tag``: ``2026-10-20T03:00:00`` or ``2026-10-20 03:00:00.000``, UTC), or
        ``None`` when the row gives none that reads."""
        if isinstance(row, dict):
            value = row.get("time_tag")
        elif isinstance(row, list) and time_column is not None and len(row) > time_column:
            value = row[time_column]
        else:
            return None
        return parse_iso_utc(value.strip().replace(" ", "T")) if isinstance(value, str) else None
