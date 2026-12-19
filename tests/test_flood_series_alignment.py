"""The series of a Flood answer are read day by day, on the dates of the answer, for the horizon asked.

Follow-up of the review of #345. The parser used to check the values it was given, then take the highest of the whole maximum series,
without comparing its length to the dates or to the other series; it stopped at the first unavailable day before reading the rest of
the answer; and it averaged the ensemble mean over the days that had one. So:

- a maximum series one day short could pass for the peak of the week (Sydney, read on 2026-12-19: 0.63 instead of 2.92 m3/s), one day
  too long could add a peak that is not in the week (999), and a ``null`` past the last date made the whole cell unavailable;
- the answer for one day given for a request of seven was read as the week (0.45 instead of 2.46 m3/s in Paris);
- a series missing, or not a list, or holding a boolean, was not seen when the day's discharge or a day's maximum was ``null``: the cell
  was said unavailable, which counts as a success of the provider, instead of a malformed answer;
- a ``river_discharge_mean`` given as ``null`` was taken for one not given;
- the mean of six days could be divided into the maximum of seven (the day of the peak left out of the mean).

The answers come from ``tests/fixtures/open_meteo_flood/`` (read on 2026-12-19, see its README); a broken answer is one of them with one
thing changed. Nothing touches the network: the flood API is an ``httpx.MockTransport``.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Callable

import httpx
import pytest

from app import metrics
from app.collectors.base import CollectorUnavailableError
from app.collectors.flood_air import FLOOD_FORECAST_DAYS, NullDischargeError, OpenMeteoFloodCollector
from tests.helpers import Provider

FIXTURES = Path(__file__).parent / "fixtures" / "open_meteo_flood"
Q, M, X = "river_discharge", "river_discharge_mean", "river_discharge_max"
PARIS = (48.8566, 2.3522)  # the cell (48.9, 2.4) of the flood grid
SYDNEY = (-33.9, 151.2)


def recorded(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


PARIS_WEEK = recorded("discharge_paris.json")
SYDNEY_WEEK = recorded("discharge_sydney.json")
PARIS_ONE_DAY = recorded("discharge_paris_one_day.json")
PARIS_210_DAYS = recorded("discharge_paris_210_days.json")


def parse_errors() -> float:
    return metrics.REGISTRY.get_sample_value("vigie_api_provider_errors_total", {"provider": "open_meteo_flood", "error_type": "parse"}) or 0.0


def changed(answer: dict[str, Any], change: Callable[[dict[str, Any]], object]) -> dict[str, Any]:
    """``answer`` with ``change`` applied to a copy of its ``daily`` object."""
    copied = copy.deepcopy(answer)
    change(copied["daily"])
    return copied


def collector_answering(answer: dict[str, Any]) -> tuple[OpenMeteoFloodCollector, Provider]:
    provider = Provider(answer=lambda request: httpx.Response(200, json=answer))
    return OpenMeteoFloodCollector(http_client=provider.client()), provider


# --- the recorded answers -----------------------------------------------------------------------------------------------------------------


def test_the_recorded_answers_are_what_the_tests_rely_on() -> None:
    for answer, days in ((PARIS_WEEK, 7), (SYDNEY_WEEK, 7), (PARIS_ONE_DAY, 1), (PARIS_210_DAYS, 210)):
        daily = answer["daily"]
        assert all(len(daily[key]) == days for key in ("time", Q, M, X))
    assert all(None not in PARIS_WEEK["daily"][key] for key in (Q, M, X))
    assert SYDNEY_WEEK["daily"][X][-1] == 2.92 and max(SYDNEY_WEEK["daily"][X][:-1]) == 0.63
    # Past 198 days the three series of Paris end with nulls, on the dates of the answer: a long forecast is partial.
    assert all(PARIS_210_DAYS["daily"][key][-12:] == [None] * 12 for key in (Q, M, X))
    assert all(None not in PARIS_210_DAYS["daily"][key][:-12] for key in (Q, M, X))
    assert FLOOD_FORECAST_DAYS == 7


def test_the_week_of_paris_is_read_as_it_is() -> None:
    status = OpenMeteoFloodCollector.parse_response(PARIS_WEEK, days=FLOOD_FORECAST_DAYS)
    assert (status.river_discharge_m3s, status.river_discharge_max_m3s) == (0.2, 2.46)
    assert status.river_discharge_mean_m3s == round(sum(PARIS_WEEK["daily"][M]) / 7, 2)


async def test_the_collector_reads_the_week_of_sydney_with_its_peak_on_the_last_day() -> None:
    collector, _ = collector_answering(SYDNEY_WEEK)
    status = await collector.fetch_flood_risk(*SYDNEY)
    assert status is not None and status.river_discharge_max_m3s == 2.92


def test_the_parser_alone_still_reads_a_short_series_whose_lengths_agree() -> None:
    # The parser is not tied to the seven days of the collector: one day with its date, or three days without any, is an answer.
    one_day = OpenMeteoFloodCollector.parse_response(PARIS_ONE_DAY)
    assert (one_day.river_discharge_m3s, one_day.river_discharge_mean_m3s, one_day.river_discharge_max_m3s) == (0.2, 0.2, 0.45)
    three_days = OpenMeteoFloodCollector.parse_response({"daily": {Q: [0, 1, 2], M: [1, 2, 3], X: [3, 4, 5]}})
    assert (three_days.river_discharge_m3s, three_days.river_discharge_mean_m3s, three_days.river_discharge_max_m3s) == (0, 2, 5)


def test_a_null_at_a_date_of_the_answer_still_says_unavailable() -> None:
    with pytest.raises(NullDischargeError):
        OpenMeteoFloodCollector.parse_response(PARIS_210_DAYS)
    with pytest.raises(NullDischargeError):
        OpenMeteoFloodCollector.parse_response(changed(PARIS_WEEK, lambda d: d[X].__setitem__(6, None)), days=FLOOD_FORECAST_DAYS)


async def test_a_null_maximum_at_a_date_of_the_week_is_unavailable_kept_and_not_a_failure() -> None:
    collector, provider = collector_answering(changed(PARIS_WEEK, lambda d: d[X].__setitem__(6, None)))
    before = parse_errors()
    assert await collector.fetch_flood_risk(*PARIS) is None
    assert await collector.fetch_flood_risk(*PARIS) is None
    assert provider.count == 1 and collector.failures_total == 0 and parse_errors() == before


# --- a malformed answer is a parse error of the provider, whatever else it says ---------------------------------------------------------


def _drop_last(d: dict[str, Any], key: str) -> None:
    d[key].pop()


MALFORMED: dict[str, tuple[dict[str, Any], tuple[float, float]]] = {
    # Sydney with its last maximum (2.92, the peak of the week) taken away: it used to say 0.63.
    "short": (changed(SYDNEY_WEEK, lambda d: _drop_last(d, X)), SYDNEY),
    # Paris with an eighth maximum of 999: it used to say 999 instead of 2.46.
    "long": (changed(PARIS_WEEK, lambda d: d[X].append(999)), PARIS),
    # Paris with an eighth maximum of null: the whole cell used to be unavailable, though its seven days are whole.
    "extra-null": (changed(PARIS_WEEK, lambda d: d[X].append(None)), PARIS),
    # Six days in each of the three series and seven dates: it used to be read, with a mean of 0.69 instead of 0.61.
    "both-short": (changed(PARIS_WEEK, lambda d: [_drop_last(d, key) for key in (Q, M, X)]), PARIS),
    # The answer for one day given for a request of seven: it used to say 0.45 for the week instead of 2.46.
    "wrong-horizon": (PARIS_ONE_DAY, PARIS),
    # A null day's discharge used to hide that the maximum, which is asked, is not there at all...
    "missing-with-null": (changed(PARIS_WEEK, lambda d: (d[Q].__setitem__(0, None), d.pop(X))), PARIS),
    # ... or that it is not a list.
    "string-with-null": (changed(PARIS_WEEK, lambda d: (d[Q].__setitem__(0, None), d.__setitem__(X, "46"))), PARIS),
    # A null maximum used to hide a boolean in the mean.
    "mean-bool-with-null-max": (changed(PARIS_WEEK, lambda d: (d[X].__setitem__(6, None), d[M].__setitem__(0, True))), PARIS),
    # A mean given as null is not a mean left out: it is not a series.
    "mean-null-scalar": (changed(PARIS_WEEK, lambda d: d.__setitem__(M, None)), PARIS),
}


@pytest.mark.parametrize("kind", list(MALFORMED))
async def test_a_malformed_answer_is_a_parse_error_counted_at_each_read(kind: str) -> None:
    answer, point = MALFORMED[kind]
    collector, provider = collector_answering(answer)
    before = parse_errors()
    for _ in range(2):
        with pytest.raises(CollectorUnavailableError):
            await collector.fetch_flood_risk(*point)
    # Not kept as an answer: each read asks again and counts a failure, as for any malformed answer.
    assert provider.count == 2
    assert collector.failures_total == 2
    assert parse_errors() == before + 2


@pytest.mark.parametrize(
    "daily",
    [
        {Q: [1.0, 2.0, 3.0], X: [4.0, 5.0]},  # no dates: the series must agree with one another
        {Q: [1.0, 2.0], M: [1.0, 2.0, 3.0], X: [4.0, 5.0]},  # the mean too, when it is given
        {"time": ["2026-12-19", "2026-12-20"], Q: [1.0, 2.0, 3.0], X: [4.0, 5.0, 6.0]},  # dates given: every series is on them
        {"time": "2026-12-19", Q: [1.0], X: [4.0]},  # dates that are not a list
        {"time": None, Q: [1.0], X: [4.0]},
        {"time": [20261219], Q: [1.0], X: [4.0]},  # a date that is not a text
        {Q: [None, 2.0], X: [4.0]},  # a day's discharge that is null does not hide a short maximum
        {Q: [1.0, 2.0], M: None, X: [4.0, 5.0]},  # a mean given as null
        {Q: [1.0, 2.0], M: "1", X: [4.0, 5.0]},
    ],
)
def test_the_parser_raises_a_plain_value_error_for_a_malformed_answer(daily: dict[str, Any]) -> None:
    with pytest.raises(ValueError) as raised:
        OpenMeteoFloodCollector.parse_response({"daily": daily})
    assert not isinstance(raised.value, NullDischargeError)


def test_the_parser_checks_the_horizon_only_when_asked_and_only_on_the_dates() -> None:
    with pytest.raises(ValueError) as raised:
        OpenMeteoFloodCollector.parse_response(PARIS_ONE_DAY, days=7)
    assert not isinstance(raised.value, NullDischargeError)
    # Without dates there is nothing to check the horizon on: the series are read as they are.
    status = OpenMeteoFloodCollector.parse_response({"daily": {Q: [42.0], M: [40.0], X: [46.0]}}, days=7)
    assert status.river_discharge_max_m3s == 46.0


# --- the mean is the mean of the whole period, or unknown ---------------------------------------------------------------------------------


def test_a_mean_missing_for_a_day_leaves_the_mean_and_the_ratio_unknown_and_keeps_the_rest() -> None:
    # Six means of 1 and the last unknown, with maxima of 2 then 70 on the last day: it used to say a mean of 1 and a ratio of 70, the
    # day of the peak left out of the mean.
    daily = {**PARIS_WEEK["daily"], Q: [1.0] * 7, M: [1.0] * 6 + [None], X: [2.0] * 6 + [70.0]}
    status = OpenMeteoFloodCollector.parse_response({"daily": daily}, days=FLOOD_FORECAST_DAYS)
    assert status.river_discharge_mean_m3s is None and status.anomaly_ratio is None
    assert (status.river_discharge_m3s, status.river_discharge_max_m3s) == (1.0, 70.0)


def test_a_mean_missing_for_the_first_day_is_unknown_too() -> None:
    status = OpenMeteoFloodCollector.parse_response(changed(PARIS_WEEK, lambda d: d[M].__setitem__(0, None)), days=FLOOD_FORECAST_DAYS)
    assert status.river_discharge_mean_m3s is None and status.anomaly_ratio is None
    assert (status.river_discharge_m3s, status.river_discharge_max_m3s) == (0.2, 2.46)


def test_a_mean_left_out_is_still_unknown_and_not_an_error() -> None:
    status = OpenMeteoFloodCollector.parse_response(changed(PARIS_WEEK, lambda d: d.pop(M)), days=FLOOD_FORECAST_DAYS)
    assert status.river_discharge_mean_m3s is None and status.anomaly_ratio is None
    assert status.river_discharge_max_m3s == 2.46


def test_a_whole_mean_gives_the_mean_and_the_ratio() -> None:
    status = OpenMeteoFloodCollector.parse_response(PARIS_WEEK, days=FLOOD_FORECAST_DAYS)
    mean = round(sum(PARIS_WEEK["daily"][M]) / 7, 2)
    assert status.river_discharge_mean_m3s == mean
    assert status.anomaly_ratio == round(2.46 / max(mean, 1.0), 2)
