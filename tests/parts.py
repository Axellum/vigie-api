"""One part of the suite: ``python -m pytest -p tests.parts --part 2/4`` runs the second of four parts.

The CI splits the suite into parts that run side by side, each in its own job (a process and a machine of its own):
the suite in one process took over twenty minutes. Every part collects the whole suite, then keeps the tests dealt
to it and deselects the others, so the parts together run each test once, and each part keeps the order of the whole
run. A test file goes whole to one part, its tests together; only the files of ``CUT`` are dealt test by test. In the CI
each part then shares its tests between four processes (pytest-xdist, ``-n 4 --dist worksteal``), test by test.

What is dealt (a file, or a test of a file of ``CUT``) goes by its weight, the heaviest first, each to the lightest part
so far: the same collection always gives the same deal. What is listed in ``SLOW`` weighs the seconds it took in a whole
run; anything else weighs its number of tests times ``TYPICAL``. The weights only balance the parts: which tests run
never depends on them, and a stale table only makes one part longer than the others. To refresh it, run the whole suite
with ``--junitxml=run.xml`` and ``python tests/parts.py run.xml`` prints the table.

Without ``--part`` nothing changes. The end of the run says which part ran and how many tests it kept.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from typing import Any

import pytest

# The files dealt test by test. Each test of tests/test_fires_sobriety.py plays a whole day on its own simulated clock
# (a fixture of its own, nothing shared with the others): together they took a third longer than any other part.
CUT = frozenset({"tests/test_fires_sobriety.py"})

# Seconds of the files (or, in CUT, of the tests) that take five or more in a whole run (a developer PC, 2026-12-20).
SLOW: dict[str, float] = {
    "tests/test_national_sobriety.py": 236.8,
    "tests/test_fires_sobriety.py::test_a_day_of_1000_clients_costs_the_same_as_a_day_of_100": 126.2,
    "tests/test_call_sobriety.py": 96.0,
    "tests/test_storm_sobriety.py": 72.5,
    "tests/test_fires_sobriety.py::test_files_of_24_hours_cost_less_than_files_of_48": 55.7,
    "tests/test_fires_sobriety.py::test_a_refresh_every_thirty_minutes_costs_more_requests_and_no_more_bytes": 53.9,
    "tests/test_fires_sobriety.py::test_a_firms_that_does_not_honour_ranges_costs_the_whole_file_each_hour": 53.1,
    "tests/test_swic_sobriety.py": 44.6,
    "tests/test_jtwc_sobriety.py": 42.6,
    "tests/test_vigilance_sobriety.py": 35.1,
    "tests/test_vigilance_archive.py": 30.6,
    "tests/test_fires_sobriety.py::test_a_firms_that_is_down_all_day_is_not_hammered": 26.5,
    "tests/test_travel_api.py": 26.1,
    "tests/test_live_feeds_tool.py": 25.8,
    "tests/test_fires_sobriety.py::test_nobody_asking_means_no_request": 21.4,
    "tests/test_measure_forecast_models.py": 11.7,
    "tests/test_admin_token.py": 10.0,
    "tests/test_events_cache.py": 9.6,
    "tests/test_fine_forecast_hardening.py": 8.2,
    "tests/test_fine_forecast_ceiling.py": 6.8,
}
# Seconds of one test not in SLOW (about 0.011 on the same run).
TYPICAL = 0.01
# What ``python tests/parts.py run.xml`` lists.
SLOW_FROM = 5.0

_KEY = pytest.StashKey[str]()


def parse(value: str) -> tuple[int, int]:
    """``"2/4"`` -> ``(2, 4)``; a part outside 1..N is an error."""
    index, slash, total = value.partition("/")
    try:
        part, parts = int(index), int(total)
    except ValueError:
        part, parts = 0, 0
    if not slash or parts < 1 or not 1 <= part <= parts:
        raise pytest.UsageError(f"--part {value!r}: expected I/N with 1 <= I <= N, e.g. 2/4")
    return part, parts


def unit(nodeid: str, cut: frozenset[str] = CUT) -> str:
    """What a test is dealt with: its file, or the test alone when its file is in ``cut``."""
    file = nodeid.split("::", 1)[0]
    return nodeid if file in cut else file


def weigh(counts: dict[str, int], slow: dict[str, float] | None = None) -> dict[str, float]:
    """The weight of each unit: its seconds in ``slow`` (``SLOW``), or its number of tests times ``TYPICAL``."""
    table = SLOW if slow is None else slow
    return {name: table.get(name, count * TYPICAL) for name, count in counts.items()}


def deal(weights: dict[str, float], parts: int) -> dict[str, int]:
    """Each unit to a part, 1 to ``parts``: the heaviest first, each to the lightest part so far."""
    loads = [0.0] * parts
    owner: dict[str, int] = {}
    for name in sorted(weights, key=lambda name: (-weights[name], name)):
        lightest = min(range(parts), key=lambda index: (loads[index], index))
        owner[name] = lightest + 1
        loads[lightest] += weights[name]
    return owner


def plan(
    nodeids: list[str], parts: int, cut: frozenset[str] = CUT, slow: dict[str, float] | None = None
) -> dict[str, int]:
    """The part of each test of a collection."""
    owner = deal(weigh(dict(Counter(unit(nodeid, cut) for nodeid in nodeids)), slow), parts)
    return {nodeid: owner[unit(nodeid, cut)] for nodeid in nodeids}


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", default=None, metavar="I/N", help="run part I of N of the suite (see tests/parts.py)")


def pytest_configure(config: pytest.Config) -> None:
    value = config.getoption("--part")
    if value:
        parse(value)  # a wrong --part stops the run before the collection


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    value = config.getoption("--part")
    if not value:
        return
    part, parts = parse(value)
    owner = plan([item.nodeid for item in items], parts)
    kept = [item for item in items if owner[item.nodeid] == part]
    dropped = [item for item in items if owner[item.nodeid] != part]
    files = {item.nodeid.split("::", 1)[0] for item in items}
    mine = {item.nodeid.split("::", 1)[0] for item in kept}
    config.stash[_KEY] = f"part {part} of {parts}: {len(kept)} of {len(items)} tests, from {len(mine)} of {len(files)} files"
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


def pytest_sessionfinish(session: pytest.Session) -> None:
    # In a process of pytest-xdist the end of the run is written by another one: the line is handed to it.
    output = getattr(session.config, "workeroutput", None)
    if output is not None:
        output["part"] = session.config.stash.get(_KEY, "")


@pytest.hookimpl(optionalhook=True)
def pytest_testnodedown(node: Any, error: object) -> None:
    line = getattr(node, "workeroutput", {}).get("part")
    if line:
        node.config.stash[_KEY] = line


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter, config: pytest.Config) -> None:
    line = config.stash.get(_KEY, None)
    if line:
        terminalreporter.write_line(line)


def seconds_by_unit(reports: list[str], cut: frozenset[str] = CUT) -> dict[str, float]:
    """The seconds of each unit (a file, or a test of a file of ``cut``) in JUnit XML reports (``--junitxml``)."""
    seconds: dict[str, float] = defaultdict(float)
    for report in reports:
        for case in ET.parse(report).getroot().iter("testcase"):
            module = case.get("classname", "").split(".")
            if len(module) >= 2 and module[0] == "tests":
                nodeid = "::".join([f"tests/{module[1]}.py", *module[2:], case.get("name", "")])
                seconds[unit(nodeid, cut)] += float(case.get("time") or 0)
    return dict(seconds)


if __name__ == "__main__":
    slow = {name: time for name, time in seconds_by_unit(sys.argv[1:]).items() if time >= SLOW_FROM}
    print("SLOW: dict[str, float] = {")
    for name, time in sorted(slow.items(), key=lambda pair: (-pair[1], pair[0])):
        print(f'    "{name}": {time:.1f},')
    print("}")
