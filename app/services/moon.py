"""The Moon over a place (``moon`` of ``GET /v1/point``): its passes from the day before to 15 days ahead, each from its rise
to its set with its highest at the transit, its height there, its lit fraction and the side it is lit from as seen from the place.

Computed by Vigie with astronomy-engine (MIT, the library of the aurora's Moon): no provider, no request. A pass is keyed by its
transit, the Moon's crossing of the meridian, so that a pass that starts one local day and ends the next is one pass, and a
local day without a rise or without a set (the Moon rises about 50 minutes later each day) needs nothing special. The rise is
searched backwards from the transit and the set forwards, each within 0.7 day; a Moon that stays up through it (the far north
or south) has no rise or no set (``None``); a transit under the horizon is no pass.

The side the Moon is lit from at its transit (``bright_limb_deg``): the position angle of its bright limb (Meeus, Astronomical
Algorithms, 2nd ed., ch. 48, χ, from the north through the east), turned to the place's view by the parallactic angle, which at
the transit is 0 when the Moon passes south of the zenith and 180 degrees when it passes north of it (south of the tropics, and
in the tropics at times). Degrees clockwise from the top of the disc: 90 is the right, as for a waxing Moon seen from France,
270 the left, as for a waxing Moon seen from New Caledonia.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from functools import lru_cache
from typing import Optional

from app.models.schemas import MoonPass, MoonSky

DAY_S = 86400
# The span of the passes: from the day before (the card draws the arcs that end today) to 15 days ahead (the 14 days of
# `sky_hourly` and a day to end the last arc).
SPAN_BEFORE_DAYS = 1
SPAN_AFTER_DAYS = 15
# The rise and the set are within 0.7 day of their transit (a pass lasts 25 hours at most outside the polar regions).
EDGE_SEARCH_DAYS = 0.7


def _time(utc_s: float):
    import astronomy

    moment = datetime.fromtimestamp(utc_s, tz=timezone.utc)
    return astronomy.Time.Make(
        moment.year, moment.month, moment.day, moment.hour, moment.minute, moment.second + moment.microsecond / 1e6
    )


def _utc(time) -> int:
    return int(round(time.Utc().replace(tzinfo=timezone.utc).timestamp()))


def _bright_limb(lat: float, sun, moon) -> int:
    """Degrees clockwise from the top of the disc to the middle of its lit side, seen from the place at the transit."""
    a_s, d_s = math.radians(sun.ra * 15.0), math.radians(sun.dec)
    a_m, d_m = math.radians(moon.ra * 15.0), math.radians(moon.dec)
    chi = math.atan2(
        math.cos(d_s) * math.sin(a_s - a_m),
        math.sin(d_s) * math.cos(d_m) - math.cos(d_s) * math.sin(d_m) * math.cos(a_s - a_m),
    )
    q = math.pi if math.radians(lat) < d_m else 0.0
    return int(round(math.degrees(q - chi))) % 360


def passes(lat: float, lon: float, start_utc: int, end_utc: int) -> list[MoonPass]:
    """The passes of the Moon over the place that touch [start_utc, end_utc], in order."""
    import astronomy

    observer = astronomy.Observer(lat, lon, 0.0)
    out: list[MoonPass] = []
    t = _time(start_utc - DAY_S)
    while True:
        event = astronomy.SearchHourAngle(astronomy.Body.Moon, observer, 0.0, t, +1)
        transit = event.time
        transit_utc = _utc(transit)
        if transit_utc > end_utc + DAY_S:
            break
        t = transit.AddDays(0.5)
        if event.hor.altitude <= 0.0:
            continue  # under the horizon at its highest: no pass
        rise = astronomy.SearchRiseSet(astronomy.Body.Moon, observer, astronomy.Direction.Rise, transit, -EDGE_SEARCH_DAYS)
        set_ = astronomy.SearchRiseSet(astronomy.Body.Moon, observer, astronomy.Direction.Set, transit, EDGE_SEARCH_DAYS)
        rise_utc: Optional[int] = _utc(rise) if rise is not None else None
        set_utc: Optional[int] = _utc(set_) if set_ is not None else None
        if (set_utc if set_utc is not None else transit_utc + DAY_S // 2) < start_utc:
            continue
        if (rise_utc if rise_utc is not None else transit_utc - DAY_S // 2) > end_utc:
            continue
        sun = astronomy.Equator(astronomy.Body.Sun, transit, observer, True, True)
        moon = astronomy.Equator(astronomy.Body.Moon, transit, observer, True, True)
        out.append(
            MoonPass(
                rise_utc=rise_utc,
                transit_utc=transit_utc,
                set_utc=set_utc,
                altitude_deg=round(event.hor.altitude, 1),
                illuminated=round(astronomy.Illumination(astronomy.Body.Moon, transit).phase_fraction, 3),
                waxing=astronomy.MoonPhase(transit) < 180.0,
                bright_limb_deg=_bright_limb(lat, sun, moon),
            )
        )
    return out


@lru_cache(maxsize=512)
def _sky_of_day(lat: float, lon: float, day: int) -> MoonSky:
    start = day * DAY_S - SPAN_BEFORE_DAYS * DAY_S
    return MoonSky(passes=passes(lat, lon, start, day * DAY_S + SPAN_AFTER_DAYS * DAY_S))


def moon_sky(lat: float, lon: float, now_utc: int) -> MoonSky:
    """The passes of the Moon from the day before `now_utc` to 15 days ahead, at the place rounded to 0.01 degree (about a
    kilometre: a few seconds on the times). Kept for the UTC day, so that a place asked again is not computed again."""
    return _sky_of_day(round(lat, 2), round(lon, 2), int(now_utc // DAY_S))
