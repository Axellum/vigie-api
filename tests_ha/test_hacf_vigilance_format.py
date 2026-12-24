"""The sensors in the format of the HACF "Vigilance Météo France" card (ADR 0086).

The card (`custom:meteo-france-vigilance-card`, version 2.4.0 of `hacf-fr/meteo_france_vigilance`, read on 2026-12-16) finds the
sensors of one place by the attributes `entry_id`, `department` and `period`, draws the colour of the state and, for each entry of
`phenomena`, its word, its icon, its colour and its slots. These tests hold that format on two real answers of the public
instance (Grenoble and Mayotte, 2026-12-16) and on the cases that must stay unknown.
"""

from __future__ import annotations

from collections.abc import Callable
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.vigie.const import DOMAIN
from custom_components.vigie.hacf_vigilance_format import build_period, read_slots, window_of
from custom_components.vigie.models import parse_response
from custom_components.vigie.sensor import VigieHacfVigilanceSensor

from .conftest import recorded, setup_entry
from .payloads import coverage, response, vigilance

PARIS = ZoneInfo("Europe/Paris")
MAYOTTE = ZoneInfo("Indian/Mayotte")
ISERE = "vigilances_isere_2026-12-16.json"
MAYOTTE_ANSWER = "vigilances_mayotte_2026-12-16.json"
TODAY = "sensor.vigie_test_vigilance_today"
TOMORROW = "sensor.vigie_test_vigilance_tomorrow"

# What the card reads of a sensor and of each of its phenomena (its `sensor.py`, `coordinator.py` and card, read on 2026-12-16).
SENSOR_KEYS = {"entry_id", "department", "department_name", "period", "color", "color_id", "color_name", "color_hex", "update_time", "begin_time", "end_time", "phenomena", "alerts"}
PHENOMENON_KEYS = {
    "phenomenon_id", "phenomenon_max_color_id", "phenomenon", "slug", "icon", "color", "color_id", "color_name", "color_hex", "begin_time", "end_time", "timeline",
}
SLOT_KEYS = {"begin_time", "end_time", "color_id", "color", "color_hex"}

DAY = "2026-12-16"
NEXT_DAY = "2026-12-17"
NOON = int(datetime(2026, 12, 16, 12, tzinfo=UTC).timestamp())  # the clock of the made-up answers (the recorded ones have their own)


def meteofrance(
    department: str = "38",
    phenomenon_id: int = 1,
    colour_id: int = 2,
    slots: str | None = f"{DAY}T00:00:00Z/{DAY}T23:00:00Z:Jaune",
    *,
    level: str | None = "YELLOW",
    word: str = "Vent",
    group: str = "wind",
    scheme: str = "INSEE_DEP",
) -> dict:
    """A warning of Météo-France as the API serves it: the ids and the slots in the parameters of its text."""
    parameters = [{"name": "phenomenon_id", "value": str(phenomenon_id)}, {"name": "color_id", "value": str(colour_id)}]
    if slots is not None:
        parameters.append({"name": "timelaps", "value": slots})
    return vigilance(
        f"meteofrance:{department}:{phenomenon_id}:{DAY}",
        source="meteofrance",
        level=level,
        phenomenon=group,
        original=word,
        area=f"Département {department}",
        codes=((scheme, department),),
        onset=NOON - 3600,
        expires=NOON + 2 * 86400,
        texts=[{"language": "fr-FR", "headline": f"Vigilance {word}", "parameters": parameters}],
    )


def answer(*warnings: dict, **coverage_kwargs: Any) -> dict:
    return response(list(warnings), [coverage("meteofrance", **coverage_kwargs)], server_utc=NOON)


def view(payload: dict, period: str = "today", tz: ZoneInfo = PARIS):
    return build_period(parse_response(payload), period, tz)


# ---- the real answers

def test_grenoble_has_a_yellow_wind_today_and_the_same_wind_into_tomorrow() -> None:
    data = parse_response(recorded(ISERE))
    today, tomorrow = build_period(data, "today", PARIS), build_period(data, "tomorrow", PARIS)
    assert (today.state, tomorrow.state) == ("yellow", "yellow")
    [wind] = today.phenomena
    assert (wind["phenomenon_id"], wind["phenomenon"], wind["slug"], wind["icon"]) == (1, "Vent violent", "wind", "mdi:weather-windy")
    assert (wind["color"], wind["color_id"], wind["color_name"], wind["color_hex"]) == ("yellow", 2, "Jaune", "#f2d600")
    # The slot "15:00/23:00" of the bulletin; tomorrow's is the one from 23:00 UTC, midnight in Paris, to 06:00 UTC.
    assert (wind["begin_time"], wind["end_time"]) == ("2026-12-16T15:00:00+00:00", "2026-12-16T23:00:00+00:00")
    [next_wind] = tomorrow.phenomena
    assert (next_wind["begin_time"], next_wind["end_time"]) == ("2026-12-16T23:00:00+00:00", "2026-12-17T06:00:00+00:00")
    assert today.update_time == "2026-12-16T15:00:06+00:00"  # when Météo-France published the bulletin
    # The day each sensor covers, which the card's bar of 24 hours is drawn on: Paris's midnight to midnight.
    assert (today.begin_time, today.end_time) == ("2026-12-15T23:00:00+00:00", "2026-12-16T23:00:00+00:00")
    assert (tomorrow.begin_time, tomorrow.end_time) == (today.end_time, "2026-12-17T23:00:00+00:00")


def test_mayotte_is_named_with_the_issuers_word_and_its_own_day() -> None:
    """The ids of the overseas territories are not the metropolitan ones (12 is rain and thunderstorms in the Indian Ocean): the word
    on the card is the issuer's own, "Pluie-orages", and the day is Mayotte's (UTC+3), so tomorrow starts at 21:00 UTC."""
    data = parse_response(recorded(MAYOTTE_ANSWER))
    today, tomorrow = build_period(data, "today", MAYOTTE), build_period(data, "tomorrow", MAYOTTE)
    assert (today.state, tomorrow.state) == ("yellow", "yellow")
    [rain] = today.phenomena
    assert (rain["phenomenon_id"], rain["phenomenon"], rain["slug"], rain["icon"]) == (12, "Pluie-orages", "rain", "mdi:weather-pouring")
    assert all(slot["end_time"] <= "2026-12-16T21:00:00+00:00" for slot in rain["timeline"])
    assert build_period(data, "tomorrow", MAYOTTE).phenomena[0]["timeline"][0]["begin_time"] == "2026-12-16T21:00:00+00:00"


# ---- one phenomenon, several slots, several warnings

def test_a_phenomenon_has_the_colour_and_the_hours_of_its_worst_slots_and_keeps_all_its_slots() -> None:
    slots = f"{DAY}T10:00:00Z/{DAY}T14:00:00Z:Jaune, {DAY}T14:00:00Z/{DAY}T20:00:00Z:Orange, {DAY}T20:00:00Z/{DAY}T22:00:00Z:Jaune"
    [thunder] = view(answer(meteofrance(phenomenon_id=3, colour_id=3, slots=slots, level="ORANGE", word="Orages", group="thunderstorm"))).phenomena
    assert (thunder["color"], thunder["color_id"], thunder["phenomenon_max_color_id"]) == ("orange", 3, 3)
    assert (thunder["begin_time"], thunder["end_time"]) == (f"{DAY}T14:00:00+00:00", f"{DAY}T20:00:00+00:00")
    assert [slot["color"] for slot in thunder["timeline"]] == ["yellow", "orange", "yellow"]


def test_the_state_is_the_worst_phenomenon_and_the_list_puts_it_first() -> None:
    wind = meteofrance(phenomenon_id=1, colour_id=2)
    rain = meteofrance(phenomenon_id=2, colour_id=4, slots=f"{DAY}T00:00:00Z/{DAY}T23:00:00Z:Rouge", level="RED", word="Pluie-inondation", group="rain")
    result = view(answer(wind, rain))
    assert result.state == "red"
    assert [p["phenomenon_id"] for p in result.phenomena] == [2, 1]


def test_the_department_and_its_coast_are_one_phenomenon_with_the_worse_colour() -> None:
    inland = meteofrance("64", 9, 2, f"{DAY}T00:00:00Z/{DAY}T12:00:00Z:Jaune", word="Vagues-submersion", group="coastal")
    coast = meteofrance("6410", 9, 3, f"{DAY}T06:00:00Z/{DAY}T18:00:00Z:Orange", level="ORANGE", word="Vagues-submersion", group="coastal")
    [wave] = view(answer(inland, coast)).phenomena
    assert (wave["color"], len(wave["timeline"])) == ("orange", 2)


def test_a_warning_for_tomorrow_only_leaves_today_green() -> None:
    later = meteofrance(slots=f"{NEXT_DAY}T08:00:00Z/{NEXT_DAY}T16:00:00Z:Jaune")
    assert view(answer(later), "today").state == "green"
    assert view(answer(later), "tomorrow").state == "yellow"


# ---- what stays unknown

def test_nothing_found_is_green_only_where_meteofrance_answered() -> None:
    assert view(answer()).state == "green"
    assert view(answer(status="stale")).state == "green"  # its last answer is served
    assert view(answer(status="stale", age_s=3 * 3600 + 1)).state is None  # read too long ago to tell that nothing is in force
    assert view(answer(meteofrance(), status="stale", age_s=3 * 3600 + 1)).state == "yellow"  # what it holds stays
    assert view(answer(status="unavailable")).state is None
    assert view(response([], [coverage("meteoalarm")], server_utc=NOON)).state is None  # no Météo-France source for this place


def test_what_cannot_be_graded_or_placed_leaves_the_state_unknown_unless_a_colour_is_known() -> None:
    no_level = meteofrance(level=None)
    no_slots = meteofrance(slots=None)
    assert view(answer(no_level)).state is None
    assert view(answer(no_slots)).state is None
    assert view(answer(not_matchable=2)).state is None
    # A colour already known is a lower bound the sensor can state; the hidden warning may only raise it.
    assert view(answer(meteofrance(), no_slots)).state == "yellow"


def test_a_slot_of_a_colour_the_card_does_not_know_is_left_out_and_so_is_the_phenomenon_it_leaves_empty() -> None:
    """The cyclone phases of the overseas territories are not one of the four colours: no colour is guessed for them."""
    cyclone = meteofrance("971", 10, 5, f"{DAY}T00:00:00Z/{DAY}T23:00:00Z:Violet", level=None, word="Cyclone", group="other", scheme="MF_OM")
    assert read_slots(parse_response(answer(cyclone)).vigilances[0]) == ()
    result = view(answer(cyclone))
    assert (result.state, result.phenomena) == (None, ())


def test_other_sources_are_ignored() -> None:
    """MeteoAlarm's or Vigicrues's warning has no Météo-France ids: it is neither drawn nor does it turn the colour."""
    other = vigilance("meteoalarm:1", source="meteoalarm", level="RED", onset=NOON - 3600, expires=NOON + 3600)
    result = build_period(parse_response(response([other], [coverage("meteofrance"), coverage("meteoalarm")], server_utc=NOON)), "today", PARIS)
    assert (result.state, result.phenomena) == ("green", ())


def test_a_slot_that_cannot_be_read_does_not_spoil_the_others() -> None:
    slots = f"{DAY}T00:00:00Z/{DAY}T06:00:00Z:Jaune, {DAY}T06:00:00Z/:Jaune, garbage, {DAY}T09:00:00Z/{DAY}T08:00:00Z:Jaune, {DAY}T12:00:00Z/{DAY}T14:00:00Z:Orange"
    assert [(slot.colour_id, slot.begin.hour) for slot in read_slots(parse_response(answer(meteofrance(slots=slots))).vigilances[0])] == [(2, 0), (3, 12)]


def test_a_day_of_the_clock_change_lasts_what_it_lasts() -> None:
    """Midnight to midnight of the local day: 25 hours when the clocks go back (2026-10-25 in Paris), 23 when they go forward."""
    noon = int(datetime(2026, 10, 25, 12, tzinfo=UTC).timestamp())
    start, end = window_of("today", noon, PARIS)
    assert (end - start).total_seconds() == 25 * 3600
    start, end = window_of("tomorrow", noon, PARIS)
    assert (end - start).total_seconds() == 24 * 3600
    spring = int(datetime(2026, 3, 29, 12, tzinfo=UTC).timestamp())
    assert (lambda w: (w[1] - w[0]).total_seconds())(window_of("today", spring, PARIS)) == 23 * 3600


# ---- the entities

async def test_the_two_sensors_of_a_place_in_france(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    mock_instance(recorded(ISERE))
    await setup_entry(hass, mock_entry)
    today, tomorrow = hass.states.get(TODAY), hass.states.get(TOMORROW)
    assert (today.state, tomorrow.state) == ("yellow", "yellow")
    assert set(today.attributes) >= SENSOR_KEYS
    assert today.attributes["options"] == ["green", "yellow", "orange", "red"]
    # How the card finds the sensors of one place: the same entry, the same department, the period.
    assert today.attributes["entry_id"] == tomorrow.attributes["entry_id"] == mock_entry.entry_id
    assert today.attributes["department"] == tomorrow.attributes["department"]
    assert (today.attributes["period"], tomorrow.attributes["period"]) == ("today", "tomorrow")
    assert today.attributes["department_name"] == "Vigie Test"
    for phenomenon in today.attributes["phenomena"]:
        assert set(phenomenon) == PHENOMENON_KEYS
        assert all(set(slot) == SLOT_KEYS for slot in phenomenon["timeline"])
    assert today.attributes["alerts"] == []  # yellow is not an alert; the card's own threshold is orange
    registry = er.async_get(hass)
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{mock_entry.entry_id}_vigilance_today") == TODAY
    assert registry.async_get_entity_id("sensor", DOMAIN, f"{mock_entry.entry_id}_vigilance_tomorrow") == TOMORROW


async def test_the_alerts_are_the_orange_and_red_phenomena(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    await hass.config.async_set_time_zone("Europe/Paris")
    orange = meteofrance(phenomenon_id=3, colour_id=3, slots=f"{DAY}T12:00:00Z/{DAY}T23:00:00Z:Orange", level="ORANGE", word="Orages", group="thunderstorm")
    mock_instance(answer(meteofrance(), orange))
    await setup_entry(hass, mock_entry)
    state = hass.states.get(TODAY)
    assert state.state == "orange"
    assert [p["phenomenon_id"] for p in state.attributes["alerts"]] == [3]
    assert [p["phenomenon_id"] for p in state.attributes["phenomena"]] == [3, 1]


async def test_no_such_sensor_where_meteofrance_does_not_read_the_place(
    hass: HomeAssistant, mock_instance: Callable[..., None], mock_entry: MockConfigEntry, no_stream: None
) -> None:
    mock_instance(response([vigilance()], [coverage("meteoalarm", country="IT")]))
    await setup_entry(hass, mock_entry)
    assert hass.states.get(TODAY) is None and hass.states.get(TOMORROW) is None
    assert not [entry for entry in er.async_entries_for_config_entry(er.async_get(hass), mock_entry.entry_id) if entry.unique_id.endswith("_vigilance_today")]


def test_the_detail_is_kept_out_of_the_history() -> None:
    assert {"phenomena", "alerts"} <= VigieHacfVigilanceSensor._unrecorded_attributes


@pytest.mark.parametrize("name", [ISERE, MAYOTTE_ANSWER])
def test_the_recorded_answers_are_read_whole(name: str) -> None:
    """Both keep the parameters the sensors need: if the API stops serving them, this fails before the card goes empty."""
    data = parse_response(deepcopy(recorded(name)))
    assert data.vigilances and all(dict(v.parameters).keys() >= {"phenomenon_id", "color_id", "timelaps"} for v in data.vigilances)
