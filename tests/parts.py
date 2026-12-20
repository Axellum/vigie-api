"""One part of the suite: ``python -m pytest -p tests.parts --part 2/4`` runs the second of four parts.

The CI splits the suite into parts that run side by side, each in its own job (a process and a machine of its own):
the suite in one process took over twenty minutes. Every part collects the whole suite, then keeps the files dealt
to it and deselects the others, so the parts together run each test once. A test file is never cut: its tests run
together and in their order, as in a run of the whole suite.

The files are dealt by their weight, the heaviest first, each to the lightest part so far: the same collection always
gives the same deal. A file listed in ``SLOW`` weighs the seconds it took in a whole run; any other weighs its number
of tests times ``TYPICAL``. The weights only balance the parts: which tests run never depends on them, and a stale
table only makes one part longer than the others. To refresh it, run the whole suite with ``--junitxml=run.xml`` and
``python tests/parts.py run.xml`` prints the table.

Without ``--part`` nothing changes. The end of the run says which part ran and how many tests it kept.
"""

from __future__ import annotations

import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict

import pytest

# Seconds of the files that take five or more in a whole run (measured on a developer PC, 2026-12-20). A file is never
# cut, so the slowest one is the shortest a part can be.
SLOW: dict[str, float] = {
    "tests/test_fires_sobriety.py": 336.7,
    "tests/test_national_sobriety.py": 236.8,
    "tests/test_call_sobriety.py": 96.0,
    "tests/test_storm_sobriety.py": 72.5,
    "tests/test_swic_sobriety.py": 44.6,
    "tests/test_jtwc_sobriety.py": 42.6,
    "tests/test_vigilance_sobriety.py": 35.1,
    "tests/test_vigilance_archive.py": 30.6,
    "tests/test_travel_api.py": 26.1,
    "tests/test_live_feeds_tool.py": 25.8,
    "tests/test_measure_forecast_models.py": 11.7,
    "tests/test_admin_token.py": 10.0,
    "tests/test_events_cache.py": 9.6,
    "tests/test_fine_forecast_hardening.py": 8.2,
    "tests/test_fine_forecast_ceiling.py": 6.8,
}
# Seconds of one test of a file not in SLOW (about 0.011 on the same run).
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


def weigh(counts: dict[str, int]) -> dict[str, float]:
    """The weight of each file: its seconds in ``SLOW``, or its number of tests times ``TYPICAL``."""
    return {name: SLOW.get(name, count * TYPICAL) for name, count in counts.items()}


def deal(weights: dict[str, float], parts: int) -> dict[str, int]:
    """Each file to a part, 1 to ``parts``: the heaviest first, each to the lightest part so far."""
    loads = [0.0] * parts
    owner: dict[str, int] = {}
    for name in sorted(weights, key=lambda name: (-weights[name], name)):
        lightest = min(range(parts), key=lambda index: (loads[index], index))
        owner[name] = lightest + 1
        loads[lightest] += weights[name]
    return owner


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--part", default=None, metavar="I/N", help="run part I of N of the suite (whole test files)")


def pytest_configure(config: pytest.Config) -> None:
    value = config.getoption("--part")
    if value:
        parse(value)  # a wrong --part stops the run before the collection


def _file(item: pytest.Item) -> str:
    return item.nodeid.split("::", 1)[0]


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    value = config.getoption("--part")
    if not value:
        return
    part, parts = parse(value)
    owner = deal(weigh(dict(Counter(_file(item) for item in items))), parts)
    kept = [item for item in items if owner[_file(item)] == part]
    dropped = [item for item in items if owner[_file(item)] != part]
    files = sum(1 for name in owner if owner[name] == part)
    config.stash[_KEY] = f"part {part} of {parts}: {len(kept)} of {len(items)} tests, {files} of {len(owner)} files"
    if dropped:
        config.hook.pytest_deselected(items=dropped)
        items[:] = kept


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter, config: pytest.Config) -> None:
    line = config.stash.get(_KEY, None)
    if line:
        terminalreporter.write_line(line)


def seconds_by_file(reports: list[str]) -> dict[str, float]:
    """The seconds of each test file in JUnit XML reports (``--junitxml``) of the suite."""
    seconds: dict[str, float] = defaultdict(float)
    for report in reports:
        for case in ET.parse(report).getroot().iter("testcase"):
            module = case.get("classname", "").split(".")
            if len(module) >= 2 and module[0] == "tests":
                seconds[f"tests/{module[1]}.py"] += float(case.get("time") or 0)
    return dict(seconds)


if __name__ == "__main__":
    slow = {name: time for name, time in seconds_by_file(sys.argv[1:]).items() if time >= SLOW_FROM}
    print("SLOW: dict[str, float] = {")
    for name, time in sorted(slow.items(), key=lambda pair: (-pair[1], pair[0])):
        print(f'    "{name}": {time:.1f},')
    print("}")
