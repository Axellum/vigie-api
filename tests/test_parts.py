"""The parts the CI splits the suite into (tests/parts.py): together they run every test once, whole files each."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.parts import SLOW, TYPICAL, deal, parse, seconds_by_file, weigh

ROOT = Path(__file__).resolve().parents[1]


def test_a_slow_file_weighs_its_seconds_and_any_other_its_number_of_tests() -> None:
    slow = next(iter(SLOW))
    assert weigh({slow: 3, "tests/test_not_listed.py": 50}) == {slow: SLOW[slow], "tests/test_not_listed.py": 50 * TYPICAL}
    assert all(name.startswith("tests/test_") and name.endswith(".py") for name in SLOW)
    assert all((ROOT / name).is_file() for name in SLOW)  # a renamed or removed file leaves the table


def test_the_table_is_read_from_junit_reports(tmp_path: Path) -> None:
    report = tmp_path / "run.xml"
    report.write_text(
        '<testsuites><testsuite name="pytest">'
        '<testcase classname="tests.test_a" name="test_1" time="1.5"/>'
        '<testcase classname="tests.test_a.TestGroup" name="test_2" time="0.5"/>'
        '<testcase classname="tests.test_b" name="test_1" time="0.25"/>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    assert seconds_by_file([str(report)]) == {"tests/test_a.py": 2.0, "tests/test_b.py": 0.25}


def test_a_part_is_one_of_n() -> None:
    assert parse("1/4") == (1, 4) and parse("4/4") == (4, 4) and parse("1/1") == (1, 1)
    for wrong in ("0/4", "5/4", "4", "a/4", "2/", "/4", "2/0", "-1/4"):
        with pytest.raises(pytest.UsageError):
            parse(wrong)


def test_every_file_goes_to_one_part_and_the_parts_are_even() -> None:
    sizes = {f"tests/test_{index:03d}.py": 1 + (index * 37) % 90 for index in range(240)}
    owner = deal(sizes, 4)
    assert set(owner) == set(sizes) and set(owner.values()) == {1, 2, 3, 4}
    loads = [sum(size for name, size in sizes.items() if owner[name] == part) for part in (1, 2, 3, 4)]
    assert sum(loads) == sum(sizes.values())
    assert max(loads) - min(loads) <= max(sizes.values())  # the largest first, each to the lightest part
    assert deal(dict(reversed(list(sizes.items()))), 4) == owner  # the same files give the same deal, in any order


def test_more_parts_than_files_leaves_parts_empty() -> None:
    assert deal({"a.py": 3, "b.py": 1}, 4) == {"a.py": 1, "b.py": 2}
    assert deal({}, 3) == {}


def _collect(folder: Path, part: str | None) -> list[str]:
    """The tests a run of ``folder`` keeps (``--collect-only``), with tests/parts.py loaded as the CI loads it."""
    command = [sys.executable, "-m", "pytest", "-q", "--collect-only", "-p", "tests.parts", "-p", "no:cacheprovider"]
    command += ["--rootdir", str(folder), "-c", str(folder / "pytest.ini"), str(folder)]
    if part:
        command += ["--part", part]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    out = subprocess.run(command, capture_output=True, text=True, cwd=folder, env=env, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    return [line for line in out.stdout.splitlines() if "::" in line]


def test_the_parts_of_a_run_hold_every_test_once(tmp_path: Path) -> None:
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    for name, count in {"test_a.py": 5, "test_b.py": 3, "test_c.py": 2, "test_d.py": 2, "test_e.py": 1}.items():
        body = "".join(f"def test_{index}():\n    pass\n\n\n" for index in range(count))
        (tmp_path / name).write_text(body, encoding="utf-8")
    everything = _collect(tmp_path, None)
    assert len(everything) == 13
    parts = [_collect(tmp_path, f"{index}/3") for index in (1, 2, 3)]
    assert sorted(test for part in parts for test in part) == sorted(everything)  # each test once, none lost
    files = [{test.split("::")[0] for test in part} for part in parts]
    assert all(files) and not (files[0] & files[1] or files[0] & files[2] or files[1] & files[2])  # whole files
    for part in parts:  # a part keeps the order of the whole run
        assert part == [test for test in everything if test in part]
