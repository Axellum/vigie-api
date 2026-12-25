"""Two sensors in the format of the HACF "Vigilance Météo France" integration, for its dashboard card (ADR 0086).

That integration (`hacf-fr/meteo_france_vigilance`, read on 2026-12-16 at version 2.4.0) comes with a card, `custom:meteo-france-vigilance-card`,
that reads nothing but the sensors of its own integration: one sensor per department and per day (`today`, `tomorrow`), whose state is
the colour (`green`, `yellow`, `orange`, `red`) and whose attributes carry `entry_id`, `department`, `department_name`, `period` and
`phenomena`, the list of the phenomena of the day with their slots. The card finds the sensors of the same entry and the same
department by those attributes, never by a name.

Everything here comes from Météo-France's own warning as the API keeps it (`phenomenon_id`, `color_id` and `timelaps` in the
parameters of the text, ADR 0036 for the overseas territories): nothing is made up. A warning of another source, a warning without
slots, a slot whose colour is not one of the four (the cyclone phases of the overseas territories) leaves a phenomenon out; and when
that could hide something the state is unknown, never `green` (the rule of the API, ADR 0001).

Nothing here needs Home Assistant, so the rules can be read (and tested) on their own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any

from .models import LEVEL_ORDER, VigieData, Vigilance

SOURCE = "meteofrance"
PERIODS = ("today", "tomorrow")
STATES = LEVEL_ORDER  # the options of the sensor: green, yellow, orange, red

# The four colours of the vigilance map, by Météo-France's `color_id`, with the word of its map and the tint the card paints it.
COLOURS: dict[int, tuple[str, str, str]] = {
    1: ("green", "Vert", "#2e9e37"),
    2: ("yellow", "Jaune", "#f2d600"),
    3: ("orange", "Orange", "#f28c00"),
    4: ("red", "Rouge", "#e01f1f"),
}
_ID_OF_WORD = {word.lower(): colour_id for colour_id, (_, word, _) in COLOURS.items()}
_ID_OF_SLUG = {slug: colour_id for colour_id, (slug, _, _) in COLOURS.items()}

# The nine phenomena of the metropolitan map by Météo-France's `phenomenon_id`: slug, word, icon. The ids of the overseas territories
# are not these (rain and thunderstorms are 2 in the Antilles and 12 in the Indian Ocean): there the issuer's own word is used.
METROPOLITAN_PHENOMENA: dict[int, tuple[str, str, str]] = {
    1: ("wind", "Vent violent", "mdi:weather-windy"),
    2: ("rain", "Pluie-inondation", "mdi:weather-pouring"),
    3: ("thunderstorm", "Orages", "mdi:weather-lightning"),
    4: ("flood", "Crues", "mdi:home-flood"),
    5: ("snow", "Neige-verglas", "mdi:snowflake-alert"),
    6: ("heat", "Canicule", "mdi:sun-thermometer"),
    7: ("cold", "Grand froid", "mdi:snowflake-thermometer"),
    8: ("avalanche", "Avalanches", "mdi:image-filter-hdr"),
    9: ("wave", "Vagues-submersion", "mdi:waves-arrow-up"),
}
# The icon of a phenomenon the table above does not name, from the API's own group of it.
GROUP_ICONS = {
    "wind": "mdi:weather-windy",
    "rain": "mdi:weather-pouring",
    "thunderstorm": "mdi:weather-lightning",
    "flood": "mdi:home-flood",
    "snow-ice": "mdi:snowflake-alert",
    "avalanche": "mdi:image-filter-hdr",
    "heat": "mdi:sun-thermometer",
    "cold": "mdi:snowflake-thermometer",
    "coastal": "mdi:waves-arrow-up",
}
UNKNOWN_ICON = "mdi:alert-circle-outline"


@dataclass(frozen=True, slots=True)
class Slot:
    """One slot of a phenomenon: from `begin` to `end` at the colour `colour_id`."""

    begin: datetime
    end: datetime
    colour_id: int


@dataclass(frozen=True, slots=True)
class PeriodView:
    """What one sensor shows: the colour (`None`: cannot be told) and the phenomena of the day, the worst first."""

    state: str | None
    phenomena: tuple[dict[str, Any], ...]
    update_time: str | None
    # The day the sensor covers (local midnight to midnight, ISO UTC): the card's bar of 24 hours is drawn on it.
    begin_time: str | None = None
    end_time: str | None = None


def _parameter(vigilance: Vigilance, name: str) -> str | None:
    return next((value for key, value in vigilance.parameters if key == name), None)


def _utc(value: str) -> datetime:
    return datetime.fromisoformat(value.strip().replace("Z", "+00:00")).astimezone(UTC)


def read_slots(vigilance: Vigilance) -> tuple[Slot, ...]:
    """The slots of a Météo-France warning (`timelaps`: `begin/end:Colour, begin/end:Colour`); the ones that cannot be read are left out.

    A slot is left out when its colour is not one of the four words of the map, when a time is missing or when it ends before it
    begins: the cyclone phases of the overseas territories are not a colour of this card, and a half-cut slot is not a slot.
    """
    text = _parameter(vigilance, "timelaps")
    if not text:
        return ()
    slots: list[Slot] = []
    for chunk in text.split(", "):
        span, _, word = chunk.rpartition(":")
        begin, _, end = span.partition("/")
        colour_id = _ID_OF_WORD.get(word.strip().lower())
        if colour_id is None or not begin or not end:
            continue
        try:
            slot = Slot(_utc(begin), _utc(end), colour_id)
        except ValueError:
            continue
        if slot.end > slot.begin:
            slots.append(slot)
    return tuple(slots)


def window_of(period: str, now_utc: int, tz: tzinfo) -> tuple[datetime, datetime]:
    """The local day of a period, midnight to midnight, at the time zone of Home Assistant (Météo-France's day is the local one)."""
    midnight = datetime.fromtimestamp(now_utc, UTC).astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    start = midnight + timedelta(days=PERIODS.index(period))
    # Calendar arithmetic, not 24 hours: a day of the clock change lasts 23 or 25.
    end = (start + timedelta(days=1, hours=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    return start.astimezone(UTC), end.astimezone(UTC)


def _entry(vigilance: Vigilance, slots: list[Slot]) -> dict[str, Any] | None:
    """The phenomenon of one warning over the slots that touch the day, in the shape the card reads."""
    raw_id = _parameter(vigilance, "phenomenon_id")
    if raw_id is None or not raw_id.isdigit() or not slots:
        return None
    phenomenon_id = int(raw_id)
    top = max(slot.colour_id for slot in slots)
    metropolitan = any(scheme == "INSEE_DEP" for scheme, _ in vigilance.geocodes)
    known = METROPOLITAN_PHENOMENA.get(phenomenon_id) if metropolitan else None
    if known is not None:
        slug, word, icon = known
    elif vigilance.phenomenon_original:
        slug, word, icon = vigilance.phenomenon or "other", vigilance.phenomenon_original, GROUP_ICONS.get(vigilance.phenomenon or "", UNKNOWN_ICON)
    else:
        return None
    colour, colour_word, hex_colour = COLOURS[top]
    worst = [slot for slot in slots if slot.colour_id == top]
    return {
        "phenomenon_id": phenomenon_id,
        # The name the sensors of that integration also carry, for the templates written on them.
        "phenomenon_max_color_id": top,
        "phenomenon": word,
        "slug": slug,
        "icon": icon,
        "color": colour,
        "color_id": top,
        "color_name": colour_word,
        "color_hex": hex_colour,
        "begin_time": min(slot.begin for slot in worst).isoformat(),
        "end_time": max(slot.end for slot in worst).isoformat(),
        "timeline": [
            {
                "begin_time": slot.begin.isoformat(),
                "end_time": slot.end.isoformat(),
                "color_id": slot.colour_id,
                "color": COLOURS[slot.colour_id][0],
                "color_hex": COLOURS[slot.colour_id][2],
            }
            for slot in sorted(slots, key=lambda s: (s.begin, s.end))
        ],
    }


def _merge(kept: dict[str, Any], other: dict[str, Any]) -> dict[str, Any]:
    """Two warnings of one phenomenon (the department and its coast): the worse one, with the slots of both."""
    first, second = (kept, other) if kept["color_id"] >= other["color_id"] else (other, kept)
    seen = {(slot["begin_time"], slot["end_time"], slot["color_id"]) for slot in first["timeline"]}
    extra = [slot for slot in second["timeline"] if (slot["begin_time"], slot["end_time"], slot["color_id"]) not in seen]
    return {**first, "timeline": sorted(first["timeline"] + extra, key=lambda slot: (slot["begin_time"], slot["end_time"]))}


def build_period(data: VigieData, period: str, tz: tzinfo) -> PeriodView:
    """The sensor of one day, from one answer of the API."""
    covering = [item for item in data.coverage if item.source == SOURCE and item.status != "unavailable"]
    if not covering:
        return PeriodView(None, (), None)
    updated = max((item.feed_updated_utc for item in covering if item.feed_updated_utc is not None), default=None)
    update_time = datetime.fromtimestamp(updated, UTC).isoformat() if updated is not None else None

    start, end = window_of(period, data.server_utc, tz)
    day = {"begin_time": start.isoformat(), "end_time": end.isoformat()}
    by_id: dict[int, dict[str, Any]] = {}
    # An answer read too long ago does not tell green either: what it holds is kept, nothing more is said.
    unplaced = any(item.warnings_not_matchable > 0 for item in covering) or not any(item.recent for item in covering)
    for vigilance in data.vigilances:
        if vigilance.source != SOURCE:
            continue
        slots = read_slots(vigilance)
        if vigilance.level is None or not slots:
            unplaced = True  # a warning of Météo-France that this sensor cannot grade or place may hide a colour
            continue
        entry = _entry(vigilance, [slot for slot in slots if slot.begin < end and slot.end > start])
        if entry is None:
            # No slot touches the day (it is for the other day), or the warning has no phenomenon this sensor can name.
            if any(slot.begin < end and slot.end > start for slot in slots):
                unplaced = True
            continue
        key = entry["phenomenon_id"]
        by_id[key] = _merge(by_id[key], entry) if key in by_id else entry

    phenomena = tuple(sorted(by_id.values(), key=lambda p: (-p["color_id"], p["phenomenon_id"])))
    best = max((p["color_id"] for p in phenomena), default=0)
    if best >= 2:  # `color_id` 1 is green (no phenomenon lists it: the API only lists a warning above green), 2 is yellow
        return PeriodView(COLOURS[best][0], phenomena, update_time, **day)
    return PeriodView(None if unplaced else COLOURS[1][0], phenomena, update_time, **day)


def colour_attributes(state: str | None) -> dict[str, Any]:
    """The colour of the sensor as that integration words it (`color`, `color_id`, `color_name`, `color_hex`); empty when unknown."""
    colour_id = _ID_OF_SLUG.get(state or "")
    if colour_id is None:
        return {}
    slug, word, hex_colour = COLOURS[colour_id]
    return {"color": slug, "color_id": colour_id, "color_name": word, "color_hex": hex_colour}
