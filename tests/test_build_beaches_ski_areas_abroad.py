"""The tool that builds the beaches and the ski areas outside France (``tools/build_beaches_ski_areas_abroad.py``), played on tiny
synthetic inputs.

Nothing is downloaded: the answers of Overpass and of the elevation endpoint are written here in the shape the real ones have, and what
the tool keeps, merges, gives a country, sorts and counts is checked. The real files are checked in ``test_beaches_ski_areas.py``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from tools import build_beaches_ski_areas_abroad as tool


def beach(element_id: int, name: str, lat: float, lon: float, kind: str = "way", **tags: str) -> dict[str, Any]:
    return {
        "type": kind,
        "id": element_id,
        "center": {"lat": lat, "lon": lon},
        "tags": {"natural": "beach", "name": name, **tags},
    }


def sea(element_id: int, kind: str = "way") -> dict[str, Any]:
    """What ``convert sea`` gives for a beach Overpass found near the coastline."""
    return {"type": "sea", "id": element_id, "tags": {"kind": kind}}


def square(south: float, west: float, north: float, east: float) -> list[dict[str, float]]:
    return [
        {"lat": south, "lon": west}, {"lat": south, "lon": east}, {"lat": north, "lon": east},
        {"lat": north, "lon": west}, {"lat": south, "lon": west},
    ]  # fmt: skip


def ski(element_id: int, name: str, ring: list[dict[str, float]]) -> dict[str, Any]:
    return {"type": "way", "id": element_id, "geometry": ring, "tags": {"landuse": "winter_sports", "name": name}}


def lift(element_id: int, kind: str, *points: tuple[float, float], **tags: str) -> dict[str, Any]:
    return {
        "type": "way", "id": element_id, "geometry": [{"lat": lat, "lon": lon} for lat, lon in points],
        "tags": {"aerialway": kind, **tags},
    }  # fmt: skip


def answer_of(*elements: dict[str, Any]) -> dict[str, Any]:
    return tool.sorted_answer(elements)


# ------------------------------------------------------------------------------------------------------------- the question


def test_one_question_a_country_asks_the_four_things_with_the_kinds_of_lifts_and_not_the_coastline() -> None:
    query = tool.country_query("CH")
    assert '"ISO3166-1"="CH"' in query and "[admin_level=2]" in query
    assert '"natural"="beach"' in query and '"landuse"="winter_sports"' in query and '"sport"="surfing"' in query
    assert all(kind in query for kind in tool.LIFT_KINDS) and "zip_line" not in query and "goods" not in query
    assert "coastline" not in query and "around" not in query  # asked by boxes: Spain at once took more than 1,070 s
    assert tool.country_query("CH") == query and tool.country_query("AT") != query  # one cache file a country


def test_the_coast_question_of_a_box_measures_the_named_beaches_of_the_box_from_the_coastline() -> None:
    query = tool.coast_query((36.0, -6.0, 38.0, -4.0))
    assert '["natural"="beach"]["name"](36,-6,38,-4)' in query and '"natural"="coastline"' in query
    assert f"around.b:{tool.SEA_M}" in query and f"around.coast:{tool.SEA_M}" in query and "convert sea" in query
    assert "area" not in query and f"[timeout:{tool.COAST_TIMEOUT_S}]" in query
    assert tool.coast_query((36.0, -6.0, 37.0, -5.0)) != query  # one cache file a box


def test_the_boxes_are_those_of_the_grid_that_hold_a_beach_once_each() -> None:
    beaches = [
        beach(1, "A", 36.5, -5.5),  # Andalusia
        beach(2, "B", 37.9, -4.1),  # the same box
        beach(3, "C", 43.3, -2.1),
        {
            "type": "node",
            "id": 4,
            "lat": -33.9,
            "lon": 151.2,
            "tags": {"natural": "beach", "name": "D"},
        },  # a node: its point
        {"type": "relation", "id": 5, "tags": {"natural": "beach", "name": "E"}},  # no centre given: no box from it
    ]
    side = tool.COAST_TILE_DEG
    assert side == 2.0
    assert tool.coast_boxes(beaches) == [
        (-34.0, 150.0, -32.0, 152.0),
        (36.0, -6.0, 38.0, -4.0),
        (42.0, -4.0, 44.0, -2.0),
    ]
    assert tool.coast_boxes([]) == []


def test_a_box_overpass_cannot_finish_is_asked_again_in_four_and_the_sea_beaches_are_put_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COAST_PAUSE_S", 0.0)
    asked: list[str] = []
    big = tool.coast_query((36.0, -6.0, 38.0, -4.0))

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        asked.append(query)
        stamp = {"osm3s": {"timestamp_osm_base": "2026-11-30T10:00:00Z"}}
        if query == big:
            return {
                **stamp,
                "elements": [],
                "remark": 'runtime error: Query timed out in "query" at line 1 after 301 seconds.',
            }
        if query == tool.coast_query((36.0, -6.0, 37.0, -5.0)):
            return {**stamp, "elements": [sea(1)]}
        if query == tool.coast_query((37.0, -5.0, 38.0, -4.0)):
            return {**stamp, "elements": [sea(2, "relation")]}
        return {**stamp, "elements": []}

    refs, dates, read, downloaded = tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=False, ask=ask)
    assert refs == {"way/1", "relation/2"}
    assert asked[0] == big and len(asked) == 5 and read == 5 and downloaded == 5
    assert dates == ["2026-11-30T10:00:00Z"] * 4  # the answer that timed out is not a date of the data


def test_a_box_that_still_fails_at_the_smallest_side_or_for_another_reason_is_an_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COAST_PAUSE_S", 0.0)

    def timed_out(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        return {"elements": [], "remark": 'runtime error: Query timed out in "query" at line 1 after 301 seconds.'}

    with pytest.raises(RuntimeError, match="not whole"):
        tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=False, ask=timed_out)

    def refused(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        return {"elements": [], "remark": "runtime error: something else"}

    with pytest.raises(RuntimeError, match="something else"):
        tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=False, ask=refused)


def test_a_box_no_endpoint_answers_is_cut_and_the_cut_is_kept_for_a_build_from_the_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COAST_PAUSE_S", 0.0)
    big = tool.coast_query((36.0, -6.0, 38.0, -4.0))
    asked: list[str] = []

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        asked.append(query)
        if query == big:
            raise RuntimeError("no Overpass endpoint answered in 6 requests")
        answer = {"osm3s": {"timestamp_osm_base": "2026-11-30T10:00:00Z"}, "elements": []}
        if query == tool.coast_query((36.0, -6.0, 37.0, -5.0)):
            answer["elements"] = [sea(1)]
        (cache / tool.cache_name(query)).write_text(json.dumps(answer), encoding="utf-8")  # as overpass_gently keeps it
        return answer

    refs, _, read, downloaded = tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=False, ask=ask)
    assert refs == {"way/1"} and asked.count(big) == 1 and read == 4 and downloaded == 5
    assert (tmp_path / tool.cache_name(big).replace(".json", ".unanswered")).exists()

    # from the cache alone (``overpass_gently`` reads it; the network is refused in the tests): the same cut, the same beaches
    assert tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=True)[0] == {"way/1"}


class FakeClient:
    """``httpx.Client`` for ``overpass_gently``: hands out the given answers in turn and notes where each request went."""

    def __init__(self, answers: list[Any], sent: list[str]) -> None:
        self.answers, self.sent = answers, sent

    def __call__(self, **_: Any) -> "FakeClient":
        return self

    def __enter__(self) -> "FakeClient":
        return self

    def __exit__(self, *_: Any) -> None:
        return None

    def post(self, url: str, data: dict[str, str]) -> Any:
        self.sent.append(url)
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def test_overpass_is_asked_one_request_at_a_time_the_wait_doubling_and_the_endpoints_in_turn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import httpx

    waits: list[float] = []
    monkeypatch.setattr(tool.time, "sleep", waits.append)
    sent: list[str] = []
    ok = {"osm3s": {"timestamp_osm_base": "2026-11-30T10:00:00Z"}, "elements": []}
    url = tool.OVERPASS_URLS[0]
    answers = [
        httpx.Response(502, request=httpx.Request("POST", url)),
        httpx.ConnectTimeout("no connection"),
        httpx.Response(200, json=ok, request=httpx.Request("POST", url)),
    ]
    monkeypatch.setattr(tool.httpx, "Client", FakeClient(answers, sent))
    assert tool.overpass_gently("[out:json];node(1);out;", tmp_path, timeout_s=10) == ok
    assert sent == [tool.OVERPASS_URLS[0], tool.OVERPASS_URLS[1], tool.OVERPASS_URLS[2]]  # one request each, in turn
    assert waits == [tool.OVERPASS_BACKOFF_S, 2 * tool.OVERPASS_BACKOFF_S]
    assert (tmp_path / tool.cache_name("[out:json];node(1);out;")).exists()  # kept: asked once
    assert tool.overpass_gently("[out:json];node(1);out;", tmp_path, timeout_s=10) == ok and len(sent) == 3

    busy = [httpx.Response(504, request=httpx.Request("POST", url)) for _ in range(tool.OVERPASS_TRIES)]
    monkeypatch.setattr(tool.httpx, "Client", FakeClient(busy, sent))
    with pytest.raises(RuntimeError, match="no Overpass endpoint answered"):
        tool.overpass_gently("[out:json];node(2);out;", tmp_path, timeout_s=10)
    assert len(sent) == 3 + tool.OVERPASS_TRIES and not (tmp_path / tool.cache_name("[out:json];node(2);out;")).exists()

    # the endpoints given (``--overpass-url``) in place of those of build_spots.py: only they are asked, in turn
    mine = ("https://one.example/api/interpreter", "https://two.example/api/interpreter")
    answers = [
        httpx.Response(504, request=httpx.Request("POST", url)),
        httpx.Response(200, json=ok, request=httpx.Request("POST", url)),
    ]
    monkeypatch.setattr(tool.httpx, "Client", FakeClient(answers, sent))
    assert tool.overpass_gently("[out:json];node(3);out;", tmp_path, timeout_s=10, urls=mine) == ok
    assert sent[-2:] == list(mine)


def test_the_coastline_question_asks_the_bounds_of_the_country_s_coastline_ways_only() -> None:
    query = tool.coastline_query("CA")
    assert '"ISO3166-1"="CA"' in query and 'way["natural"="coastline"](area.c)' in query and "out ids bb;" in query
    assert "beach" not in query and tool.coastline_query("US") != query


def test_a_part_of_a_country_is_asked_by_its_iso_3166_2_code_and_its_area_is_written_out() -> None:
    # the question of a country keeps the text of the build of 2026-11-30: its answer is still the one in the cache
    assert tool.area_of("CH") == 'area["ISO3166-1"="CH"][admin_level=2]->.c;'
    query = tool.country_query("US-CA")
    assert '"ISO3166-2"="US-CA"' in query and "[admin_level=4]" in query and ".c out ids;" in query
    assert '"natural"="beach"' in query and '"ISO3166-1"' not in query and tool.country_query("US-OR") != query
    coastline = tool.coastline_query("US-CA")
    assert '"ISO3166-2"="US-CA"' in coastline and ".c out ids;" in coastline and "out ids bb;" in coastline
    states = tool.COUNTRY_PARTS["US"]
    assert len(states) == len(set(states)) == 51 and "US-DC" in states  # fifty states and the District of Columbia
    assert set(tool.COUNTRY_PARTS) <= set(tool.COUNTRIES)


def answered(*elements: dict[str, Any]) -> dict[str, Any]:
    return {"osm3s": {"timestamp_osm_base": "2026-12-01T05:00:00Z"}, "elements": list(elements)}


def test_the_ski_areas_drawn_as_relations_are_asked_with_their_members() -> None:
    query = tool.outlines_query([2150871, 1762278, 2150871])
    assert (
        query.endswith(";relation(id:1762278,2150871);out geom;") and tool.outlines_query([1762278, 2150871]) == query
    )
    assert "tags" not in query  # the tags level leaves the members out: on 2026-12-01 every relation came without them
    assert "area" not in query and f"[timeout:{tool.COAST_TIMEOUT_S}]" in query  # by identifier: a light question


def test_a_relation_without_its_members_takes_the_one_with_its_outline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.time, "sleep", lambda _s: None)
    bare = {
        "type": "relation",
        "id": 7,
        "tags": {"landuse": "winter_sports", "name": "Hemsedal", "type": "multipolygon"},
    }
    outer = {"type": "way", "ref": 70, "role": "outer", "geometry": square(60.85, 8.4, 60.9, 8.5)}
    whole = {**bare, "members": [outer]}
    chair = lift(8, "chair_lift", (60.86, 8.42), (60.88, 8.45))
    # a beach drawn as a relation with a landuse: its outline is not asked, and it keeps its centre
    river_beach = beach(9, "Elvestranda", 60.87, 8.43, kind="relation", landuse="recreation_ground")
    answers = {
        tool.country_query("NO"): answered(bare, chair, river_beach),
        tool.coastline_query("NO"): answered(),
        tool.outlines_query([7]): answered(whole),
        tool.dry_query(["relation/9"]): answered(),
    }
    answer, dates, _ = tool.ask_country(
        "NO", tmp_path, offline=False, ask=lambda query, cache, timeout_s: answers[query]
    )
    assert [a.get("members") for a in answer["areas"]] == [[outer]] and len(dates) == 4
    assert answer["beaches"] == [river_beach]
    assert tool.area_shape(bare) is None and tool.area_shape(answer["areas"][0]) is not None
    areas, outside = tool.build_ski_areas({"NO": answer["areas"]}, tool.osm_lifts(answer["lifts"]), set())
    assert [(a["name"], a["lifts"], a["country"]) for a in areas] == [("Hemsedal", 1, "NO")] and outside == 0


def test_a_country_asked_by_parts_puts_them_together_and_keeps_a_place_two_parts_return_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COUNTRY_PARTS", {"US": ("US-OR", "US-WA")})
    monkeypatch.setattr(tool.time, "sleep", lambda _s: None)
    area = {"type": "area", "id": 3600000001}
    across = ski(12, "Across The Line", square(45.95, -118.2, 46.05, -118.1))  # a ski area across the state line
    coast_way = {"type": "way", "id": 5, "bounds": {"minlat": 45.5, "minlon": -124.0, "maxlat": 45.6, "maxlon": -123.9}}
    answers = {
        tool.country_query("US-OR"): answered(area, beach(1, "Cannon Beach", 45.89, -123.96), across),
        tool.coastline_query("US-OR"): answered(area, coast_way),
        tool.country_query("US-WA"): answered(area, beach(2, "Lake Beach", 47.5, -120.5), across),
        tool.coastline_query("US-WA"): answered(area),
    }
    asked: list[str] = []
    others = {
        tool.coast_query((44.0, -124.0, 46.0, -122.0)): answered(sea(1)),  # Cannon Beach is by the sea
        tool.dry_query(["way/2"]): answered(),
    }

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        asked.append(query)
        return {**answers, **others}[query]

    answer, dates, line = tool.ask_country("US", tmp_path, offline=False, ask=ask)
    assert asked == [*answers, *others]
    assert [b["id"] for b in answer["beaches"]] == [1, 2] and [a["id"] for a in answer["areas"]] == [12]
    assert answer["sea"] == {"way/1"} and len(dates) == 6
    assert "2 named beach elements, 1 near the coastline" in line and "asked in 2 parts" in line
    assert {b["ref"]: (b["country"], b["water"]) for b in tool.country_beaches(answer, "US")} == {
        "way/1": ("US", "sea"),
        "way/2": ("US", "inland"),
    }


def test_a_part_openstreetmap_does_not_know_is_an_error_not_a_part_with_nothing_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COUNTRY_PARTS", {"US": ("US-XX",)})
    monkeypatch.setattr(tool.time, "sleep", lambda _s: None)
    with pytest.raises(RuntimeError, match="US-XX"):
        tool.ask_country("US", tmp_path, offline=False, ask=lambda query, cache, timeout_s: answered())
    # a country asked whole has no area written out, as in the build of 2026-11-30, and may have nothing to give
    answer, _, line = tool.ask_country("LU", tmp_path, offline=False, ask=lambda query, cache, timeout_s: answered())
    assert answer["beaches"] == [] and "parts" not in line
    with pytest.raises(FileNotFoundError, match="US-XX"):
        tool.ask_country("US", tmp_path, offline=True)


def test_a_box_far_from_every_coastline_is_not_asked_and_its_beaches_are_inland(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool, "COAST_PAUSE_S", 0.0)
    near_box, far_box = (46.0, -72.0, 48.0, -70.0), (48.0, -76.0, 50.0, -74.0)  # the St. Lawrence, the lakes of Quebec
    # a coastline way 0.05° east of the first box: within COAST_NEAR_DEG of it, nowhere near the second
    coastline = [{"minlat": 46.5, "minlon": -69.95, "maxlat": 46.6, "maxlon": -69.9}]
    assert tool.coastal([near_box, far_box], coastline) == [near_box]
    assert tool.coastal([near_box, far_box], []) == []  # a country with no coastline asks nothing

    asked: list[str] = []

    def ask(query: str, cache: Path, timeout_s: float) -> dict[str, Any]:
        asked.append(query)
        return {"osm3s": {"timestamp_osm_base": "2026-11-30T10:00:00Z"}, "elements": [sea(1)]}

    beaches = [beach(1, "Plage de l'Anse", 47.0, -71.0), beach(2, "Plage du Lac", 49.0, -75.0)]
    refs, _, read, _ = tool.sea_refs(beaches, tmp_path, offline=False, ask=ask, coastline=coastline)
    assert refs == {"way/1"} and asked == [tool.coast_query(near_box)] and read == 1
    answer = tool.sorted_answer(beaches)
    answer["sea"] = refs
    assert {b["ref"]: b["water"] for b in tool.country_beaches(answer, "CA")} == {"way/1": "sea", "way/2": "inland"}


def test_offline_a_box_missing_from_the_cache_is_an_error_not_an_inland_beach(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="box"):
        tool.sea_refs([beach(1, "A", 36.5, -5.5)], tmp_path, offline=True)


def test_the_countries_are_asked_in_their_order_and_once() -> None:
    assert tool.COUNTRIES[:3] == ("BE", "LU", "CH")  # the French-speaking neighbours first
    assert tool.COUNTRIES[3:6] == ("AT", "IT", "ES") and tool.COUNTRIES[7] == "CA"  # then Quebec
    assert tool.COUNTRIES[-1] == "US"
    assert len(set(tool.COUNTRIES)) == len(tool.COUNTRIES) and "FR" not in tool.COUNTRIES


def test_an_answer_is_sorted_out_by_tags_and_an_element_that_comes_twice_is_kept_once() -> None:
    surfing_beach = beach(2, "Praia do Norte", 39.6, -9.1, sport="surfing")
    answer = answer_of(
        beach(1, "Spiaggia A", 44.0, 9.0),
        surfing_beach,
        sea(2),
        ski(10, "Zermatt", square(45.9, 7.6, 46.1, 7.9)),
        lift(20, "chair_lift", (46.0, 7.7), (46.01, 7.71)),
        lift(21, "zip_line", (46.0, 7.7), (46.01, 7.71)),
        surfing_beach,  # the surf spots' output gives it again
    )
    assert [b["id"] for b in answer["beaches"]] == [1, 2] and answer["sea"] == {"way/2"}
    assert [a["id"] for a in answer["areas"]] == [10] and [lf["id"] for lf in answer["lifts"]] == [20]
    assert [s["id"] for s in answer["surf"]] == [2]


# --------------------------------------------------------------------------------------------------------------------- beaches


def test_the_water_question_names_the_beaches_and_the_kinds_of_water_it_looks_for() -> None:
    query = tool.dry_query(["way/12", "relation/3", "way/2"])
    assert "(relation(id:3);way(id:2,12);)->.b;" in query
    assert all(kind in query for kind in ('"natural"="water"', '"waterway"', '"natural"="coastline"'))
    assert (
        query.count(f"around.b:{tool.DRY_M}") == 5 and "ditch" not in query and query.endswith("(.b; - .wet;);out ids;")
    )


def test_a_beach_drawn_as_an_outline_far_from_any_water_is_left_out_and_a_point_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.time, "sleep", lambda _s: None)
    monkeypatch.setattr(tool, "DRY_BATCH", 2)
    places = answered(
        beach(1, "Blankenberge", 51.31, 3.13),
        beach(2, "Piste hippique", 50.55, 4.15),  # the sand of a riding school
        beach(3, "Hofstade", 50.99, 4.5),
        beach(4, "Renipont", 50.7, 4.4, kind="relation"),
        beach(5, "Lac", 50.2, 5.9, kind="node"),  # a point: not asked about
    )
    coast_way = {"type": "way", "id": 5, "bounds": {"minlat": 51.1, "minlon": 2.6, "maxlat": 51.4, "maxlon": 3.4}}
    answers = {
        tool.country_query("BE"): places,
        tool.coastline_query("BE"): answered(coast_way),
        tool.coast_query((50.0, 2.0, 52.0, 4.0)): answered(sea(1)),
        tool.coast_query((50.0, 4.0, 52.0, 6.0)): answered(),
        tool.dry_query(["relation/4", "way/2"]): answered({"type": "way", "id": 2}),  # not way/1, by the sea
        tool.dry_query(["way/3"]): answered(),
    }
    answer, _, line = tool.ask_country(
        "BE", tmp_path, offline=False, ask=lambda query, cache, timeout_s: answers[query]
    )
    assert answer["dry"] == {"way/2"} and "1 with no water beside them left out" in line
    assert {b["ref"] for b in tool.country_beaches(answer, "BE")} == {"way/1", "way/3", "relation/4", "node/5"}
    half = {**answered(), "remark": "runtime error: Query timed out"}
    with pytest.raises(RuntimeError, match="not whole"):
        tool.dry_refs(places["elements"], {"way/1"}, tmp_path, offline=False, ask=lambda query, cache, timeout_s: half)
    with pytest.raises(FileNotFoundError):  # offline, a question never asked is an error, not a beach kept or left out
        tool.dry_refs(places["elements"], {"way/1"}, tmp_path, offline=True)


def test_a_beach_near_the_coastline_is_a_sea_beach_and_each_has_its_country() -> None:
    answer = answer_of(beach(1, "Playa de la Concha", 43.32, -1.99), sea(1), beach(2, "Lago Beach", 42.0, -3.0))
    found = {b["ref"]: b for b in tool.country_beaches(answer, "ES")}
    assert found["way/1"]["water"] == "sea" and found["way/2"]["water"] == "inland"
    assert {b["country"] for b in found.values()} == {"ES"}


def test_the_pieces_of_one_beach_are_one_and_a_private_beach_is_left_out() -> None:
    answer = answer_of(
        beach(1, "Spiaggia di Tropea", 38.68, 15.89),
        beach(2, "Spiaggia di Tropea", 38.681, 15.895),  # 0.5 km on: the same beach drawn in two pieces
        beach(3, "Lido Privato", 38.69, 15.90, access="private"),
    )
    assert [b["ref"] for b in tool.country_beaches(answer, "IT")] == ["way/1"]


def test_a_place_of_a_territory_with_a_code_of_its_own_is_left_out_not_given_the_country(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tool.time, "sleep", lambda _s: None)
    places = answered(
        beach(1, "Scheveningen", 52.11, 4.27),
        beach(2, "Arashi Beach", 12.61, -70.05),  # Aruba, inside OpenStreetMap's area "NL" (2026-12-01)
        ski(3, "SnowWorld Landgraaf", square(50.89, 6.02, 50.9, 6.04)),
        lift(4, "drag_lift", (50.892, 6.025), (50.895, 6.03)),
    )
    answers = {
        tool.country_query("NL"): places, tool.coastline_query("NL"): answered(), tool.dry_query(["way/1"]): answered(),
    }  # fmt: skip
    answer, _, line = tool.ask_country(
        "NL", tmp_path, offline=False, ask=lambda query, cache, timeout_s: answers[query]
    )
    assert [b["id"] for b in answer["beaches"]] == [1] and [a["id"] for a in answer["areas"]] == [3]
    assert len(answer["lifts"]) == 1 and "1 places outside its home box left out" in line
    assert tool.position({"type": "way", "geometry": [None, {"lat": 78.2, "lon": 15.6}]}) == (78.2, 15.6)
    assert not tool.at_home("NO", {"type": "node", "lat": 78.2, "lon": 15.6})  # Svalbard
    assert tool.at_home("NO", {"type": "node", "lat": 59.9, "lon": 10.7})  # Oslo
    assert tool.at_home("ES", {"type": "node", "lat": 28.1, "lon": -15.4})  # the Canaries are Spain: no home box
    assert tool.at_home("NO", {"type": "relation", "id": 1})  # no position: not left out here


def test_two_greek_beaches_of_different_names_close_together_are_two() -> None:
    # the French key keeps the ASCII letters only: every Greek name had the empty key, and these two were one (2026-12-01)
    assert tool.name_key("Ψιλή Άμμος") == "ψιλη-αμμοσ" and tool.name_key("Λιβάδι") != tool.name_key("Ψιλή Άμμος")
    assert tool.name_key("Plage de l'Anse Figuier") == tool.name_key("Anse Figuier") == "anse-figuier"
    answer = answer_of(
        beach(1, "Ψιλή Άμμος", 37.08, 25.15),
        beach(2, "Λιβάδι", 37.085, 25.155),  # 0.7 km on: another beach
        beach(3, "Ψιλή Άμμος", 37.081, 25.151),  # 0.1 km on: a piece of the first
    )
    assert [b["ref"] for b in tool.country_beaches(answer, "GR")] == ["way/1", "way/2"]


def test_a_beach_of_two_countries_or_of_the_files_of_france_is_written_once() -> None:
    a = tool.country_beaches(answer_of(beach(1, "Strandbad", 47.5, 9.6), beach(2, "Lido", 47.6, 9.5)), "AT")
    b = tool.country_beaches(answer_of(beach(1, "Strandbad", 47.5, 9.6), beach(3, "Seebad", 47.7, 9.4)), "DE")
    kept = tool.build_beaches({"AT": a, "DE": b}, known={"way/2"})
    assert sorted((x["ref"], x["country"]) for x in kept) == [("way/1", "AT"), ("way/3", "DE")]
    assert all(x["id"].startswith("beach-") and len(x["id"].rsplit("-", 1)[1]) == tool.ID_HASH_CHARS for x in kept)
    assert [x["name"] for x in kept] == ["Seebad", "Strandbad"]  # by name


def test_a_record_has_the_fields_of_the_answer_and_the_country() -> None:
    [b] = tool.build_beaches(
        {"GR": tool.country_beaches(answer_of(beach(5, "Navagio", 37.8597, 20.6247), sea(5)), "GR")}, set()
    )
    record = tool.beach_record(b)
    assert set(record) == {"id", "name", "lat", "lon", "water", "source", "ref", "country"}
    assert (
        record["source"] == "osm"
        and record["country"] == "GR"
        and record["water"] == "sea"
        and record["lat"] == 37.8597
    )


# ------------------------------------------------------------------------------------------------------------- lifts, heights


def test_lifts_for_skiers_only_and_not_a_disused_one() -> None:
    lifts = tool.osm_lifts([
        lift(1, "t-bar", (46.0, 7.0), (46.01, 7.0)),
        lift(2, "gondola", (46.0, 7.0), (46.02, 7.0)),
        lift(3, "mixed_lift", (46.0, 7.0), (46.02, 7.0)),
        lift(4, "chair_lift", (46.0, 7.0), (46.02, 7.0), disused="yes"),
        lift(5, "goods", (46.0, 7.0), (46.02, 7.0)),
        lift(6, "drag_lift", (46.0, 7.0)),  # one point: no line
    ])  # fmt: skip
    assert [(lf["ref"], lf["kind"]) for lf in lifts] == [("way/1", "drag"), ("way/2", "gondola"), ("way/3", "other")]
    assert lifts[0]["ends"] == [(7.0, 46.0), (7.0, 46.01)]


def dem_file(cache: Path, points: list[tuple[float, float]], text: str) -> None:
    params = {
        "latitude": ",".join(f"{lat:.5f}" for _, lat in points),
        "longitude": ",".join(f"{lon:.5f}" for lon, _ in points),
    }
    key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
    (cache / f"dem-{key}.json").write_text(text, encoding="utf-8")


def test_the_heights_are_read_from_the_cache_and_nan_is_no_height(tmp_path: Path) -> None:
    points = [(7.0, 46.0), (7.1, 46.1), (3.0, 43.0)]
    dem_file(tmp_path, points, '{"elevation":[1620.0, 2410.4, nan]}')  # Open-Meteo writes nan over the sea
    assert tool.elevation(points, None, tmp_path, offline=True) == [1620.0, 2410.4, None]


def test_no_answer_in_the_cache_and_no_endpoint_is_an_error_not_a_guess(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="--elevation-url"):
        tool.elevation([(7.0, 46.0)], None, tmp_path, offline=False)


def test_an_answer_of_the_wrong_length_is_refused(tmp_path: Path) -> None:
    points = [(7.0, 46.0), (7.1, 46.1)]
    dem_file(tmp_path, points, '{"elevation":[1620.0]}')
    with pytest.raises(ValueError, match="1 heights for 2 points"):
        tool.elevation(points, None, tmp_path, offline=True)


def test_each_lift_gets_the_ground_at_its_ends_and_the_ends_are_counted(tmp_path: Path) -> None:
    lifts = tool.osm_lifts(
        [lift(1, "chair_lift", (46.0, 7.0), (46.01, 7.01)), lift(2, "t-bar", (46.02, 7.0), (46.03, 7.0))]
    )
    dem_file(
        tmp_path, [(7.0, 46.0), (7.01, 46.01), (7.0, 46.02), (7.0, 46.03)], '{"elevation":[1500, 1900, nan, 2100]}'
    )
    assert tool.ground_heights(lifts, None, tmp_path, offline=True) == {"copernicus_dem": 3, "none": 1}
    assert lifts[0]["heights"] == [1500.0, 1900.0] and lifts[1]["heights"] == [2100.0]


# ------------------------------------------------------------------------------------------------------------------ ski areas


def heighted(*lifts: dict[str, Any], heights: list[list[float]]) -> list[dict[str, Any]]:
    found = tool.osm_lifts(lifts)
    for lf, h in zip(found, heights, strict=True):
        lf["heights"] = h
    return found


def test_an_area_counts_the_lifts_of_every_country_inside_it_and_takes_the_lowest_and_highest_ends() -> None:
    # Across the border of Switzerland and Italy: one lift on each side, both inside the area.
    area = ski(1, "Matterhorn Ski Paradise", square(45.90, 7.60, 46.05, 7.80))
    lifts = heighted(
        lift(10, "gondola", (46.02, 7.75), (45.98, 7.72)),  # Swiss side
        lift(11, "chair_lift", (45.93, 7.65), (45.95, 7.66)),  # Italian side
        lift(12, "t-bar", (44.0, 7.0), (44.01, 7.0)),  # in no area
        heights=[[1620.0, 3883.0], [2050.0, 2480.0], [1500.0, 1600.0]],
    )
    areas, outside = tool.build_ski_areas({"CH": [area], "IT": [area]}, lifts, known=set())
    [a] = areas
    assert a["country"] == "CH" and a["lifts"] == 2 and outside == 1  # written once, under the first country
    assert a["foot_m"] == 1620 and a["top_m"] == 3883
    assert a["lift_kinds"] == {"drag": 0, "chair": 1, "gondola": 1, "other": 0}
    assert a["id"].startswith("ski-matterhorn-ski-paradise-") and len(a["id"].rsplit("-", 1)[1]) == tool.ID_HASH_CHARS
    assert a["shape"]["type"] == "Polygon" and a["source"] == "osm" and a["ref"] == "way/1"


def test_an_area_without_lifts_has_no_height_and_one_the_french_file_holds_is_left_out() -> None:
    areas, _ = tool.build_ski_areas(
        {
            "AT": [
                ski(1, "Kleiner Hang", square(47.0, 11.0, 47.01, 11.01)),
                ski(2, "Portes du Soleil", square(46.1, 6.7, 46.3, 6.9)),
            ]
        },
        [],
        known={"way/2"},
    )
    assert [(a["name"], a["foot_m"], a["top_m"], a["lifts"]) for a in areas] == [("Kleiner Hang", None, None, 0)]


def test_two_areas_whose_names_slug_alike_keep_two_ids() -> None:
    # The id holds a hash of the reference, not only the name.
    areas, _ = tool.build_ski_areas(
        {"CH": [ski(1, "Saas-Fee", square(46.0, 7.9, 46.1, 8.0)), ski(2, "Saas Fee", square(46.0, 7.9, 46.1, 8.0))]},
        [],
        set(),
    )
    assert len({a["id"] for a in areas}) == 2
