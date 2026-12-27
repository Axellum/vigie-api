"""A depth of snow no mountain ever had, in the files of Météo-France, is left out: the station, the post or the level is unknown."""

from __future__ import annotations

import gzip
from pathlib import Path

import pytest

from app.collectors.meteofrance_snow import parse_nivo, parse_posts, parse_snow_model

FIXTURES = Path(__file__).parent / "fixtures" / "meteofrance_snow"


def _file(name: str) -> list[str]:
    return gzip.decompress((FIXTURES / name).read_bytes()).decode("utf-8").splitlines()


def _spoil(lines: list[str], column: str, value: str) -> tuple[bytes, list[str]]:
    """The file with ``value`` in ``column`` of its last row that has a number there, and the fields of that row."""
    at = lines[0].split(";").index(column)
    row = max(i for i, line in enumerate(lines) if i and line.split(";")[at].strip() not in ("", "-99", "NaN", "nan"))
    fields = lines[row].split(";")
    fields[at] = value
    return "\n".join([*lines[:row], ";".join(fields), *lines[row + 1 :]]).encode(), fields


@pytest.mark.parametrize("value", ["9999", "99.99"])
def test_a_station_never_gives_an_impossible_depth(value: str) -> None:
    lines = _file("nivo_2026_extrait.csv.gz")
    content, _ = _spoil(lines, "ht_neige", value)
    depths = [obs.depth_cm for obs in parse_nivo(content)]
    assert depths and max(depths) < 1200


def test_a_post_never_gives_an_impossible_depth_and_the_others_stay() -> None:
    lines = _file("posts_74_extrait.csv.gz")
    whole = parse_posts("\n".join(lines).encode(), since="20260101")
    content, fields = _spoil(lines, "NEIGETOT06", "9999")
    posts = parse_posts(content, since="20260101")
    assert posts and max(post.depth_cm for post in posts) < 1200
    assert len(posts) >= len(whole) - 1


def test_a_post_with_an_impossible_depth_keeps_its_measure_of_the_day_before() -> None:
    header = "NUM_POSTE;NOM_USUEL;LAT;LON;ALTI;AAAAMMJJ;NEIGETOT06;QNEIGETOT06\n"
    rows = "74056001;POST;45.9;6.8;1500;20261222;abc;1\n74056001;POST;45.9;6.8;1500;20261223;80;1\n74056001;POST;45.9;6.8;1500;20261224;9999;1\n"
    (post,) = parse_posts((header + rows).encode(), since="20261219")
    assert post.depth_cm == 80 and post.observed_utc == 1_798_005_600  # 23 December 2026, 06:00 UTC


def test_a_level_of_the_model_with_an_impossible_depth_is_unknown() -> None:
    header = "num_massif;dat;altitude;exposition;pente;neigetot;equivalent_eau;ecoulement\n"
    day = parse_snow_model((header + "3;20261128;1500;-1;0;99999;;\n3;20261128;1800;-1;0;68;10;0\n").encode())
    assert day.depths == {3: {1800: 68}}
