"""How far ECMWF's 51 scenarios agree with the icon of a day, from the fourth to the thirteenth day in France (``icon_certainty``, ADR 0151).

**The share.** A program beside the API (``sidecars/scenario_share``) works out once a day, for the whole country, the part of the scenarios with 1 mm or
more from 8:00 to 20:00, and writes it to the file ``VIGIE_ICON_CERTAINTY_FILE`` names. The API only reads that file: no request, no provider.

**The level.** The agreement is the share when the icon served shows rain or snow (code 51 and more), and the rest of it when it shows a dry day:
``low`` under 40 %, ``medium`` under 75 %, else ``high``. Over 47 days of one autumn an icon made from ECMWF's single forecast was
right 35, 67 and 90 times of 100; that of the icon served was not measured. **On trial**: the two
cuts were chosen on those same weeks; what is said of them is judged on the winter, once, by a rule written before.

Nothing is told (the key is left out) without the setting, out of France, before the fourth day, when the file is missing or cannot be read, and
when its run started more than ``MAX_AGE_S`` ago: an old share is never told as today's.
"""

from __future__ import annotations

import io
import os
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Literal, Optional

import numpy as np

from app import clock, metrics
from app.models.schemas import DailyForecast

ENV_FILE = "VIGIE_ICON_CERTAINTY_FILE"
FIRST_DAY, LAST_DAY = 4, 13
MAX_AGE_S = 36 * 3600  # a run is read some seven hours after its start, the next one a day later
CHECK_EVERY_S = 60.0
MAX_FILE_BYTES = 5_000_000  # it is 80 kB
FAR_KM = 9.0  # the points are 9 km apart
LOW_UNDER, MEDIUM_UNDER = 0.40, 0.75
RAIN_CODE = 51
_KM_PER_DEG = 111.2


def file_from_env(env: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    name = (os.environ if env is None else env).get(ENV_FILE, "").strip()
    return Path(name) if name else None


@dataclass(frozen=True)
class ScenarioShare:
    """The part of the scenarios with rain in the daytime, [day, point]; ``nan`` where it is unknown."""

    run: date
    lat: np.ndarray
    lon: np.ndarray
    first_day: int
    share: np.ndarray

    @property
    def run_utc(self) -> float:
        return datetime(self.run.year, self.run.month, self.run.day, tzinfo=timezone.utc).timestamp()

    def near(self, lat: float, lon: float) -> Optional[np.ndarray]:
        """The shares of the days at the nearest point, ``None`` when it is too far."""
        km = _KM_PER_DEG * np.hypot(self.lat - lat, (self.lon - lon) * np.cos(np.radians(lat)))
        i = int(km.argmin())
        return self.share[:, i] if km[i] <= FAR_KM else None


def parse_share(data: bytes) -> ScenarioShare:
    """The file of the program; ``ValueError`` when it is anything else."""
    try:
        with np.load(io.BytesIO(data), allow_pickle=False) as held:
            run, lat, lon, days, share = date.fromisoformat(str(held["run"])), held["lat"], held["lon"], held["days"], held["share"]
        if any(part.dtype.kind not in "iuf" for part in (lat, lon, days, share)) or lat.ndim != 1 or days.ndim != 1:
            raise ValueError("a part is not a list of numbers")
    except Exception as exc:
        raise ValueError(f"not a file of the scenarios: {type(exc).__name__}") from exc
    if not len(lat) or lon.shape != lat.shape or share.shape != (len(days), len(lat)) or not len(days):
        raise ValueError("the parts of the file of the scenarios do not fit together")
    if (np.diff(days) != 1).any() or not np.isfinite(lat).all() or not np.isfinite(lon).all():
        raise ValueError("the days or the points of the file of the scenarios are not readable")
    if not (np.isnan(share) | ((share >= 0) & (share <= 1))).all():
        raise ValueError("a share of the scenarios is not between 0 and 1")
    return ScenarioShare(run, lat, lon, int(days[0]), share)


def level(share: float, code: int) -> Literal["low", "medium", "high"]:
    agreement = share if code >= RAIN_CODE else 1 - share
    return "low" if agreement < LOW_UNDER else "medium" if agreement < MEDIUM_UNDER else "high"


def with_icon_certainty(
    days: Sequence[Any], shares: Optional[ScenarioShare], lat: float, lon: float, offset_s: Optional[int], now_s: float
) -> list[Any]:
    """``days`` (of a place in France) with the level of each icon that has one."""
    out = list(days)
    if shares is None or offset_s is None or not 0 <= now_s - shares.run_utc <= MAX_AGE_S:
        return out
    here = shares.near(lat, lon)
    if here is None:
        return out
    today = datetime.fromtimestamp(now_s + offset_s, tz=timezone.utc).date()
    for place, day in enumerate(out):
        if not isinstance(day, DailyForecast) or day.code is None:
            continue
        date_of_day = date.fromisoformat(day.date)
        column = (date_of_day - shares.run) // timedelta(days=1) - shares.first_day
        if not FIRST_DAY <= (date_of_day - today).days <= LAST_DAY or not 0 <= column < len(here) or np.isnan(here[column]):
            continue
        out[place] = day.model_copy(update={"icon_certainty": level(float(here[column]), day.code)})
    return out


class ScenarioShareFile:
    """The file, read again when it has changed. A file that goes or breaks leaves the last one, which ends by its age."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.held: Optional[ScenarioShare] = None
        self._stamp: Optional[tuple[int, int]] = None
        self._checked: Optional[float] = None

    def _read(self) -> None:
        try:
            stat = self.path.stat()
            stamp = (stat.st_mtime_ns, stat.st_size)
            if stamp == self._stamp:
                return
            if stat.st_size > MAX_FILE_BYTES:
                raise ValueError("larger than a file of the scenarios")
            self.held = parse_share(self.path.read_bytes())
            self._stamp = stamp
            metrics.ICON_CERTAINTY_RUN_SECONDS.set(self.held.run_utc)
        except (OSError, ValueError):
            pass  # the age of the run held, in the metrics, says it

    async def current(self) -> Optional[ScenarioShare]:
        now = clock.monotonic()
        if self._checked is None or now - self._checked >= CHECK_EVERY_S:
            self._checked = now
            await clock.run_blocking(self._read)
        return self.held
