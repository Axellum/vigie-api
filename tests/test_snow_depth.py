"""The snow on the ground from the base to the top of a place (``GET /v1/snow/depth``, ADR 0053): Météo-France's snow model of the massif and
the nearest snow station that measured, read from two open files of data.gouv.fr (recorded extracts in ``tests/fixtures/meteofrance_snow``)."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.collectors.meteofrance_snow import (
    MeteoFranceNivoCollector,
    MeteoFranceSnowModelCollector,
    MeteoFranceSnowPostsCollector,
    NivoObservation,
    PostReading,
    parse_nivo,
    parse_posts,
    parse_snow_model,
)
from app.services import ski_snow_summary
from app.services.snow import (
    levels_between,
    measures_near,
    model_too_old,
    nearest_station,
    query_snow_depth,
    slopes_around,
)
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures" / "meteofrance_snow"
MODEL = (FIXTURES / "donnees_nivologiques_2026_extrait.csv.gz").read_bytes()
NIVO = (FIXTURES / "nivo_2026_extrait.csv.gz").read_bytes()
BREVENT = (45.9238, 6.8693)  # in the massif of Mont-Blanc (3)
NOVEMBER_29 = datetime(2026, 11, 29, 9, 0, tzinfo=UTC).timestamp()


def _at_november_29(sim_clock: SimClock) -> None:
    sim_clock.now = NOVEMBER_29 - SimClock.EPOCH


def _storage(files: dict[str, bytes], etags: Optional[dict[str, str]] = None) -> Provider:
    """Météo-France's storage: the files by the end of their path, 404 otherwise; 304 when the ETag asked is the file's."""

    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name not in files:
            return httpx.Response(404, text="<Error><Code>NoSuchKey</Code></Error>")
        etag = (etags or {}).get(name)
        if etag and request.headers.get("If-None-Match") == etag:
            return httpx.Response(304)
        return httpx.Response(200, content=files[name], headers={"ETag": etag} if etag else {})

    return Provider(answer=answer)


def test_the_model_keeps_the_newest_day_of_flat_ground() -> None:
    day = parse_snow_model(MODEL)
    assert day.date == "2026-11-28" and sorted(day.depths) == [3, 6]
    assert day.depths[3][2400] == 125 and day.depths[3][2700] == 174 and day.depths[3][1200] == 0
    assert set(day.depths[3]) == set(range(300, 4801, 300))  # the model starts at the lowest level of the massif


def test_a_depth_the_model_left_empty_is_unknown_and_a_file_without_depth_is_refused() -> None:
    header = "num_massif;dat;altitude;exposition;pente;neigetot;equivalent_eau;ecoulement\n"
    day = parse_snow_model((header + "3;20261128;1500;-1;0;;;\n3;20261128;1800;-1;0;68;10;0\n").encode())
    assert day.depths == {3: {1800: 68}}
    with pytest.raises(ValueError):
        parse_snow_model((header + "3;20261128;1500;180;40;12;;\n").encode())  # no flat ground
    with pytest.raises(ValueError):
        parse_snow_model(b"num_massif;dat;altitude\n3;20261128;1500\n")  # not the model's columns


MODEL_HEADER = "num_massif;dat;altitude;exposition;pente;neigetot;equivalent_eau;ecoulement\n"


def _model(*rows: str) -> bytes:
    return (MODEL_HEADER + "".join(f"{row};;\n" for row in rows)).encode()


def test_the_model_keeps_the_slopes_of_its_newest_day_as_the_file_has_them() -> None:
    day = parse_snow_model(MODEL)
    expected: dict[tuple[int, int, str], int] = {}
    for line in gzip.decompress(MODEL).decode().splitlines()[1:]:
        massif, date, altitude, aspect, slope, depth = line.split(";")[:6]
        if date == "20261128" and slope == "40":
            expected[int(massif), int(altitude), {"0": "N", "180": "S"}[aspect]] = round(float(depth))
    kept = {(m, a, aspect): cm for m, levels in day.slopes.items() for a, faces in levels.items() for (_, aspect), cm in faces.items()}
    assert kept == expected and len(kept) == 56  # 28 levels of two massifs, north and south


def test_each_aspect_and_slope_of_the_file_has_its_own_name() -> None:
    rows = [f"3;20261128;1800;{index * 45};{slope};{slope + index}" for index in range(8) for slope in (20, 40)]
    day = parse_snow_model(_model("3;20261128;1800;-1;0;68", *rows))
    around = slopes_around(day.slopes[3], 1800, 2000)
    assert around is not None and around.aspects == ["N", "NE", "E", "SE", "S", "SW", "W", "NW"]
    (level,) = around.levels
    assert level.slope_20_cm == [20, 21, 22, 23, 24, 25, 26, 27] and level.slope_40_cm == [40, 41, 42, 43, 44, 45, 46, 47]


def test_slopes_of_another_day_than_the_flat_ground_are_left_out() -> None:
    newer = parse_snow_model(_model("3;20261128;1800;-1;0;68", "3;20261129;1800;-1;0;", "3;20261129;1800;0;40;90"))
    assert (newer.date, newer.depths, newer.slopes) == ("2026-11-28", {3: {1800: 68}}, {})
    older = parse_snow_model(_model("3;20261128;1800;0;40;90", "3;20261129;1800;-1;0;68"))
    assert (older.date, older.slopes) == ("2026-11-29", {})


@pytest.mark.parametrize("bad", ["", "-99", "mq", "abc", "nan", "-5", "99999"])
def test_a_slope_without_a_good_depth_is_unknown_and_never_costs_the_flat_ground(bad: str) -> None:
    day = parse_snow_model(_model("3;20261128;1800;-1;0;68", f"3;20261128;1800;0;40;{bad}", "3;20261128;1800;180;40;30"))
    assert day.depths == {3: {1800: 68}} and day.slopes == {3: {1800: {(40, "S"): 30}}}
    around = slopes_around(day.slopes[3], 1500, 2100)
    assert around is not None and around.levels[0].slope_40_cm == [None, None, None, None, 30, None, None, None]
    assert around.levels[0].slope_20_cm == [None] * 8


@pytest.mark.parametrize("bad", ["3;20261128;;0;40;90", ";20261128;1800;0;40;90", "3;20261128;1800.0;0;40;90", "3;20261128;1650;0;40;90"])
def test_a_slope_of_an_unreadable_place_is_left_out_and_never_costs_the_flat_ground(bad: str) -> None:
    day = parse_snow_model(_model("3;20261128;1800;-1;0;68", bad, "3;20261128;1800;180;40;30"))
    assert day.depths == {3: {1800: 68}} and day.slopes == {3: {1800: {(40, "S"): 30}}}


def test_nothing_of_the_day_before_stays_in_the_newest_day() -> None:
    day = parse_snow_model(
        _model(
            "3;20261128;1500;-1;0;50", "3;20261128;1800;-1;0;68", "3;20261128;1800;0;40;90", "3;20261128;1800;180;40;30",
            "3;20261129;1500;-1;0;", "3;20261129;1800;-1;0;70", "3;20261129;1800;0;40;95", "3;20261129;1800;180;40;",
            "6;20261128;1800;-1;0;40", "6;20261128;1800;0;40;45",  # a massif the newest day does not have
        )
    )  # fmt: skip
    assert (day.date, day.depths, day.slopes) == ("2026-11-29", {3: {1800: 70}}, {3: {1800: {(40, "N"): 95}}})


def test_a_top_above_the_last_level_of_the_massif_gives_the_levels_there_are() -> None:
    around = slopes_around({altitude: {(20, "N"): 10} for altitude in (1500, 1800, 2100)}, 1525, 2144)
    assert around is not None and [level.elevation_m for level in around.levels] == [2100, 1800, 1500]


def test_a_cut_line_of_the_model_is_left_out() -> None:
    assert parse_snow_model(_model("3;20261128;1800;-1;0;68") + b"\n3;20261128;21").depths == {3: {1800: 68}}


@pytest.mark.parametrize(
    ("base_m", "top_m", "levels"),
    [(1031, 2476, [2700, 2400, 2100, 1800, 1500, 1200, 900]), (1200, 1800, [1800, 1500, 1200]), (1600, 1700, [1800, 1500]), (4750, 4800, [4800, 4500])],
)
def test_the_slopes_are_the_levels_that_hold_the_base_and_the_top(base_m: int, top_m: int, levels: list[int]) -> None:
    around = slopes_around(parse_snow_model(MODEL).slopes[3], base_m, top_m)
    assert around is not None and [level.elevation_m for level in around.levels] == levels


def test_no_slopes_around_the_place_is_nothing_rather_than_an_empty_list() -> None:
    assert slopes_around({}, 1200, 2400) is None


def test_the_stations_keep_their_newest_depth_in_centimetres() -> None:
    stations = {obs.name: obs for obs in parse_nivo(NIVO)}
    flegere = stations["LA FLEGERE"]
    assert (flegere.elevation_m, flegere.depth_cm, flegere.fresh_cm) == (1850, 145, 0)
    assert flegere.observed_utc == int(datetime(2026, 11, 28, 7, 30, tzinfo=UTC).timestamp())
    assert stations["LE TOUR BALME"].observed_utc < datetime(2026, 1, 3, tzinfo=UTC).timestamp()  # in the file, but old


def test_a_station_without_a_depth_is_left_out() -> None:
    header = gzip.decompress(NIVO).decode().splitlines()[0]
    row = "45.96;6.88;7393;1850;0;NO DEPTH;;x;2026-11-28T07:30:00Z" + ";" * (header.count(";") - 8)
    fields = row.split(";")
    fields[header.split(";").index("ht_neige")] = "-99"
    assert parse_nivo((header + "\n" + ";".join(fields) + "\n").encode()) == []


def test_the_levels_are_the_top_the_grid_between_and_the_base_from_the_top_down() -> None:
    depths = parse_snow_model(MODEL).depths[3]
    levels, interpolated = levels_between(depths, 1060, 2524)
    assert [(lv.elevation_m, lv.depth_cm, lv.interpolated) for lv in levels] == [
        (2524, 145, True),
        (2400, 125, False),
        (2100, 102, False),
        (1800, 68, False),
        (1500, 50, False),
        (1200, 0, False),
        (1060, 0, True),
    ]
    assert interpolated
    on_grid, interpolated = levels_between(depths, 1200, 2100)
    assert [lv.elevation_m for lv in on_grid] == [2100, 1800, 1500, 1200] and not interpolated
    # A top above the model's highest level is not extended: it is left out.
    assert [lv.elevation_m for lv in levels_between({1200: 0, 1500: 20}, 1200, 1700)[0]] == [1500, 1200]


def test_the_station_is_the_nearest_that_measured_lately_between_the_base_and_the_top() -> None:
    stations = parse_nivo(NIVO)
    found = nearest_station(stations, lat=BREVENT[0], lon=BREVENT[1], base_m=1060, top_m=2524, now_utc=NOVEMBER_29)
    assert found is not None and found.name == "LA FLEGERE" and found.distance_km == 4.6 and found.depth_cm == 145
    # Too late: nothing measured in the last 36 hours.
    assert nearest_station(stations, lat=BREVENT[0], lon=BREVENT[1], base_m=1060, top_m=2524, now_utc=NOVEMBER_29 + 3 * 86400) is None
    # Out of the altitudes of the place (300 m of margin): Chamonix's valley station (1,043 m) is not a measure of 1,600 to 2,500 m.
    found = nearest_station(stations, lat=45.9306, lon=6.8758, base_m=1600, top_m=2500, now_utc=NOVEMBER_29)
    assert found is not None and found.name != "CHAMONIX-OBS"


def _place(name: str, km_north: float = 1.0, elevation_m: int = 1500, age_s: int = 3600) -> dict[str, Any]:
    """What a station or a post measured ``km_north`` km north of 45 N, 6 E."""
    lat = 45.0 + km_north / 111.195
    return {"name": name, "lat": lat, "lon": 6.0, "elevation_m": elevation_m, "observed_utc": int(NOVEMBER_29) - age_s, "depth_cm": 50}


def _nearest(*places: dict[str, Any]) -> Optional[str]:
    stations = [NivoObservation(**place, fresh_cm=None) for place in places]
    found = nearest_station(stations, lat=45.0, lon=6.0, base_m=1200, top_m=2000, now_utc=NOVEMBER_29)
    return None if found is None else found.name


def _measures(*places: dict[str, Any]) -> list[str]:
    readings = [PostReading(**place) for place in places]
    return [m.name for m in measures_near(readings, lat=45.0, lon=6.0, base_m=1200, top_m=2000, now_utc=NOVEMBER_29)]


def test_the_nearest_station_wins_whatever_the_order_of_the_file() -> None:
    near, far = _place("near", 2.0), _place("far", 9.0)
    assert _nearest(near, far) == _nearest(far, near) == "near"


@pytest.mark.parametrize(
    ("limit", "over"),
    [
        ({"km_north": 14.9}, {"km_north": 15.1}),
        ({"elevation_m": 900}, {"elevation_m": 899}),  # 300 m under the base
        ({"elevation_m": 2300}, {"elevation_m": 2301}),  # 300 m above the top
    ],
)
def test_a_station_and_a_post_are_read_up_to_the_limits_and_not_past_them(limit: dict[str, Any], over: dict[str, Any]) -> None:
    assert _nearest(_place("limit", **limit)) == "limit" and _nearest(_place("over", **over)) is None
    assert _measures(_place("limit", **limit), _place("over", **over)) == ["limit"]


def test_a_measure_grows_too_old() -> None:
    hour = 3600
    assert _nearest(_place("36 h", age_s=36 * hour)) == "36 h" and _nearest(_place("later", age_s=36 * hour + 1)) is None
    # The posts are read once a day: three days back are kept (at 9:00 on the 29th, all of the 26th), not the fourth.
    assert _measures(_place("the 26th", age_s=81 * hour), _place("the 25th", age_s=81 * hour + 1)) == ["the 26th"]


def test_only_the_three_nearest_posts_are_given_the_highest_first() -> None:
    posts = [_place("4", 8.0, 1900), _place("3", 6.0, 1400), _place("1", 1.0, 1300), _place("2", 3.0, 1800)]
    assert _measures(*posts) == ["2", "3", "1"]


@pytest.mark.asyncio
async def test_the_answer_gives_the_model_and_the_station_with_their_credits(sim_clock: SimClock) -> None:
    _at_november_29(sim_clock)
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL, "nivo_2026.csv.gz": NIVO})
    model = MeteoFranceSnowModelCollector(http_client=storage.client())
    nivo = MeteoFranceNivoCollector(http_client=storage.client())
    answer = await query_snow_depth(model, nivo, lat=BREVENT[0], lon=BREVENT[1], base_m=1060, top_m=2524)
    assert answer.status == "available" and answer.massif is not None and (answer.massif.code, answer.massif.name) == (3, "Mont-Blanc")
    assert answer.model_date == "2026-11-28" and answer.levels[0].depth_cm == 145 and answer.station is not None
    assert answer.derived == ["massif", "station.distance_km", "levels.interpolated"]
    assert "simulation nivologique" in answer.attribution and "réseau nivo-météorologique" in answer.attribution
    assert {request.url.host for request in storage.requests} == {"meteofrance.s3.sbg.io.cloud.ovh.net"}


@pytest.mark.asyncio
async def test_the_files_are_asked_again_only_with_their_etag(sim_clock: SimClock) -> None:
    _at_november_29(sim_clock)
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL}, etags={"donnees_nivologiques_2026.csv.gz": '"abc"'})
    model = MeteoFranceSnowModelCollector(http_client=storage.client())
    first = await model.fetch_day()
    sim_clock.advance(3 * 3600 + 1)
    again = await model.fetch_day()
    assert again == first and storage.count == 2
    assert "If-None-Match" not in storage.requests[0].headers and storage.requests[1].headers["If-None-Match"] == '"abc"'


@pytest.mark.asyncio
async def test_in_the_first_hours_of_a_year_the_file_of_the_year_before_is_read(sim_clock: SimClock) -> None:
    sim_clock.now = datetime(2027, 1, 1, 2, 0, tzinfo=UTC).timestamp() - SimClock.EPOCH
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL})
    day = await MeteoFranceSnowModelCollector(http_client=storage.client()).fetch_day()
    assert day.date == "2026-11-28"
    assert [request.url.path.rsplit("/", 1)[-1] for request in storage.requests] == [
        "donnees_nivologiques_2027.csv.gz",
        "donnees_nivologiques_2026.csv.gz",
    ]


@pytest.mark.asyncio
async def test_outside_the_massifs_nothing_is_asked(sim_clock: SimClock) -> None:
    storage = _storage({})
    model = MeteoFranceSnowModelCollector(http_client=storage.client())
    answer = await query_snow_depth(model, MeteoFranceNivoCollector(http_client=storage.client()), lat=48.85, lon=2.35, base_m=30, top_m=330)
    assert answer.status == "outside_coverage" and answer.levels == [] and storage.count == 0


@pytest.mark.asyncio
async def test_a_model_that_cannot_be_read_is_unavailable_but_the_station_stays(sim_clock: SimClock) -> None:
    _at_november_29(sim_clock)
    storage = _storage({"nivo_2026.csv.gz": NIVO})  # the model answers 404 for both years
    answer = await query_snow_depth(
        MeteoFranceSnowModelCollector(http_client=storage.client()),
        MeteoFranceNivoCollector(http_client=storage.client()),
        lat=BREVENT[0],
        lon=BREVENT[1],
        base_m=1060,
        top_m=2524,
    )
    assert answer.status == "unavailable" and answer.levels == [] and answer.station is not None and answer.station.name == "LA FLEGERE"


def test_the_route_checks_the_altitudes(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    from fastapi.testclient import TestClient

    from app.main import aggregator, app

    _at_november_29(sim_clock)
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL, "nivo_2026.csv.gz": NIVO})
    monkeypatch.setattr(aggregator, "meteofrance_snow_model", MeteoFranceSnowModelCollector(http_client=storage.client()))
    monkeypatch.setattr(aggregator, "meteofrance_nivo", MeteoFranceNivoCollector(http_client=storage.client()))
    client = TestClient(app)
    params = {"lat": BREVENT[0], "lon": BREVENT[1], "base_m": 1060, "top_m": 2524}
    reply = client.get("/v1/snow/depth", params=params)
    assert reply.status_code == 200 and reply.headers["cache-control"] == "public, max-age=1800"
    body = reply.json()
    assert body["status"] == "available" and body["levels"][0] == {"elevation_m": 2524, "depth_cm": 145, "interpolated": True}
    assert body["station"]["name"] == "LA FLEGERE" and body["station"]["fresh_cm"] == 0
    assert body["by_aspect"] is None
    asked = client.get("/v1/snow/depth", params={**params, "by_aspect": "true"}).json()
    assert [level["elevation_m"] for level in asked["by_aspect"]["levels"]] == [2700, 2400, 2100, 1800, 1500, 1200, 900]
    assert "slopes" in asked["note"] and "slopes" not in body["note"]
    assert {key: value for key, value in asked.items() if key not in ("by_aspect", "note")} == {
        key: value for key, value in body.items() if key not in ("by_aspect", "note")
    }  # asking for the slopes changes nothing else
    assert client.get("/v1/snow/depth", params={**params, "top_m": 1000}).status_code == 422
    assert client.get("/v1/snow/depth", params={**params, "top_m": 5000}).status_code == 422


POSTS = (FIXTURES / "posts_74_extrait.csv.gz").read_bytes()
POSTS_FILE = "Q_74_latest-2025-2026_autres-parametres.csv.gz"
DECEMBER_26 = datetime(2026, 12, 26, 9, 0, tzinfo=UTC).timestamp()


def test_the_posts_keep_their_newest_reading_and_leave_the_doubtful_ones() -> None:
    header = gzip.decompress(POSTS).decode().splitlines()[0]
    columns = header.split(";")

    def row(post: str, day: str, depth: str, quality: str) -> str:
        fields = [""] * len(columns)
        for name, value in (("NUM_POSTE", post), ("NOM_USUEL", post), ("LAT", "45.9"), ("LON", "6.8"), ("ALTI", "1000"),
                            ("AAAAMMJJ", day), ("NEIGETOT06", depth), ("QNEIGETOT06", quality)):
            fields[columns.index(name)] = value
        return ";".join(fields)

    rows = [row("A", "20261222", "10", "1"), row("A", "20261224", "12", "9"), row("B", "20261224", "300", "2"), row("C", "20261224", "", ""),
            row("D", "20261201", "5", "1")]
    readings = parse_posts(("\n".join([header, *rows]) + "\n").encode(), since="20261219")
    assert [(r.name, r.depth_cm) for r in readings] == [("A", 12)]
    assert readings[0].observed_utc == int(datetime(2026, 12, 24, 6, 0, tzinfo=UTC).timestamp())


def test_a_model_is_too_old_past_fourteen_days() -> None:
    day = "2026-12-16"
    assert not model_too_old(day, datetime(2026, 12, 30, 23, 0, tzinfo=UTC).timestamp())
    assert model_too_old(day, datetime(2026, 12, 31, 1, 0, tzinfo=UTC).timestamp())


@pytest.mark.asyncio
async def test_a_model_that_stopped_gives_way_to_the_dated_readings_of_the_posts(sim_clock: SimClock) -> None:
    sim_clock.now = DECEMBER_26 - SimClock.EPOCH
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL, POSTS_FILE: POSTS})
    answer = await query_snow_depth(
        MeteoFranceSnowModelCollector(http_client=storage.client()),
        None,
        lat=BREVENT[0],
        lon=BREVENT[1],
        base_m=1060,
        top_m=2524,
        posts=MeteoFranceSnowPostsCollector(http_client=storage.client()),
    )
    assert answer.status == "unavailable" and answer.levels == [] and answer.model_date == "2026-11-28"
    assert 1 <= len(answer.measures) <= 3
    assert all(m.distance_km <= 15 and 760 <= m.elevation_m <= 2824 for m in answer.measures)
    assert [m.elevation_m for m in answer.measures] == sorted((m.elevation_m for m in answer.measures), reverse=True)
    assert "climatologiques" in answer.attribution and "measures.distance_km" in answer.derived


@pytest.mark.asyncio
async def test_a_recent_model_is_given_without_reading_the_posts(sim_clock: SimClock) -> None:
    _at_november_29(sim_clock)
    storage = _storage({"donnees_nivologiques_2026.csv.gz": MODEL, POSTS_FILE: POSTS})
    answer = await query_snow_depth(
        MeteoFranceSnowModelCollector(http_client=storage.client()),
        None,
        lat=BREVENT[0],
        lon=BREVENT[1],
        base_m=1060,
        top_m=2524,
        posts=MeteoFranceSnowPostsCollector(http_client=storage.client()),
    )
    assert answer.status == "available" and answer.measures == [] and storage.count == 1


def test_the_summary_of_the_areas_draws_nothing_from_a_model_that_stopped(sim_clock: SimClock) -> None:
    sim_clock.now = DECEMBER_26 - SimClock.EPOCH
    body, _ = ski_snow_summary.serialize_summary(parse_snow_model(MODEL), None, ())
    answer = json.loads(body)
    assert answer["model_date"] == "2026-11-28"
    assert not any(area["snow_model_status"] == "available" or area["top_depth_cm"] is not None for area in answer["areas"])
