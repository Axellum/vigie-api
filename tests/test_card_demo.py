"""The online demo of the Home Assistant card (`demo/`, built by `tools/build_card_demo.py`, published by `pages.yml`).

No network: the recorded answers must keep the shape the integration gives the card (`websocket.py` and `weather_data.py`, read
as text because they need Home Assistant to load), each place of the recorder must have its answers, the Map page its own, and
the built site must hold every file its page asks for, with the card and its MapLibre copied unchanged.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import pytest

from app.collectors.grid import snap_elevation_m

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "demo"
WEBSOCKET = ROOT / "custom_components" / "vigie" / "websocket.py"
WEATHER_DATA = ROOT / "custom_components" / "vigie" / "weather_data.py"
TOWNS = ROOT / "custom_components" / "vigie" / "towns.py"
CARD = ROOT / "custom_components" / "vigie" / "frontend" / "vigie-card.js"
MAPLIBRE = ROOT / "custom_components" / "vigie" / "frontend" / "maplibre"


def _tool(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


recorder = _tool("record_card_demo")
builder = _tool("build_card_demo")


def _function(name: str, path: Path = WEBSOCKET) -> ast.AST:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef) and node.name == name:
            return node
    raise AssertionError(f"{name} not found in {path.name}")


def _keys(node: ast.Dict) -> set[str]:
    return {key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}


def _dict_with(node: ast.AST, key: str) -> ast.Dict:
    """The first dict literal under `node` that has `key`."""
    for child in ast.walk(node):
        if isinstance(child, ast.Dict) and key in _keys(child):
            return child
    raise AssertionError(f"no dict with the key {key!r}")


def _constant(name: str, path: Path) -> Any:
    """A constant of a module, read from its file."""
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise AssertionError(f"{name} not found in {path.name}")


def _records() -> dict[str, dict[str, Any]]:
    """The records of the places (those of the Map page apart)."""
    return {
        path.stem: json.loads(path.read_text(encoding="utf-8"))
        for path in sorted((DEMO / "data").glob("*.json"))
        if path.stem not in (recorder.MAP_ID, recorder.TOWNS_ID)
    }


def _map_record() -> dict[str, Any]:
    return json.loads((DEMO / "data" / f"{recorder.MAP_ID}.json").read_text(encoding="utf-8"))


def test_each_place_of_the_recorder_has_its_answers_and_no_other_file_is_there() -> None:
    files = sorted(path.stem for path in (DEMO / "data").glob("*.json"))
    assert files == sorted([*(place["id"] for place in recorder.PLACES), recorder.MAP_ID, recorder.TOWNS_ID])
    records = _records()
    for place in recorder.PLACES:
        assert records[place["id"]]["place"] == place, (
            f"{place['id']}: record it again with `python tools/record_card_demo.py`"
        )


def test_the_page_offers_exactly_the_recorded_places() -> None:
    offered = re.findall(r"\bid: '([a-z]+)'", (DEMO / "demo.js").read_text(encoding="utf-8"))
    assert sorted(offered) == sorted(_records())


@pytest.mark.parametrize("place", [place["id"] for place in recorder.PLACES])
def test_a_recorded_answer_has_the_shape_the_integration_gives_the_card(place: str) -> None:
    record = _records()[place]
    answer = record["answer"]
    card_data = _function("ws_card_data")
    expected = _keys(_dict_with(card_data, "entry_id"))
    assert set(answer) == expected, (
        f"vigie/card/data changed ({sorted(expected ^ set(answer))}): update the answer in tools/record_card_demo.py, "
        "then record again with `python tools/record_card_demo.py`"
    )
    if answer["warnings"] is not None:
        assert set(answer["warnings"]) == _keys(_dict_with(_function("_warnings"), "max_level"))  # shared with vigie/card/data_at
        for language in recorder.LANGUAGES:
            assert isinstance(record["vigilances"][language], list)
    quakes = _function("_quakes")
    if answer["earthquakes"] is not None:
        assert set(answer["earthquakes"]) == _keys(_dict_with(quakes, "count"))
        for quake in answer["earthquakes"]["earthquakes"]:
            assert set(quake) == _keys(_dict_with(quakes, "magnitude"))
    # Recorded, not made up: from an instance, at a known time, with a forecast in it.
    assert record["instance"].startswith("https://") or record["instance"].startswith("http://localhost")
    assert isinstance(record["recorded_utc"], int) and record["recorded_utc"] > 1_700_000_000
    assert answer["point"] is not None and answer["read_utc"] is not None


def test_each_station_has_its_answer_with_the_shape_the_integration_gives_the_mountain_page() -> None:
    expected = _keys(_dict_with(_function("async_mountain", WEATHER_DATA), "elevation_ignored"))
    stations_seen = 0
    for record in _records().values():
        stations = record["place"].get("stations", [])
        assert len(record["mountain"]) == len(stations)
        for station, answer in zip(stations, record["mountain"], strict=True):
            stations_seen += 1
            assert set(answer) == expected, (
                f"vigie/card/mountain changed ({sorted(expected ^ set(answer))}): update mountain_station in "
                "tools/record_card_demo.py, then record again"
            )
            # Read at the altitudes asked, each snapped to the instance's grid of altitudes: the top and the base are not the same weather.
            assert answer["elevation_ignored"] is False
            assert answer["top"]["coordinates"]["elevation_m"] == snap_elevation_m(station["top_m"])
            if station.get("base_m") is not None:
                assert answer["base"]["coordinates"]["elevation_m"] == snap_elevation_m(station["base_m"])
    assert stations_seen, "no place has a station: the Mountain page is not in the demo"


def test_each_beach_has_its_answer_with_the_shape_the_integration_gives_the_sea_page() -> None:
    expected = _keys(_dict_with(_function("async_beach", WEATHER_DATA), "bathing"))
    beaches_seen = 0
    for record in _records().values():
        beaches = record["place"].get("beaches", [])
        answers = record.get("beaches", [])
        assert len(answers) == len(beaches)
        listed = {spot["id"] for spot in record.get("spots", [])}
        for spot_id, answer in zip(beaches, answers, strict=True):
            beaches_seen += 1
            assert set(answer) == expected, (
                f"vigie/card/beach changed ({sorted(expected ^ set(answer))}): update beach_answer in "
                "tools/record_card_demo.py, then record again"
            )
            # A spot near the place, as `vigie/card/spots` lists it (the name of its tab), with its hours from the one under
            # way at the time of the record and its verdicts.
            assert answer["spot"]["id"] == spot_id and spot_id in listed
            hours = answer["forecast"]["hours"]
            assert hours and all(hour["time_utc"] >= record["recorded_utc"] - 3600 for hour in hours)
            assert answer["activities"]["activities"]
    assert beaches_seen, "no place has a beach: the demo shows the Sea page of before"


def test_a_place_in_france_has_its_place_page_with_the_shape_the_integration_gives_it() -> None:
    expected = _keys(_dict_with(_function("async_place", WEATHER_DATA), "risks"))
    risks_keys = {*_constant("_RISKS_KEEP", WEATHER_DATA), "natural", "technological"}
    water_keys = {*_constant("_LEVELS_KEEP", WEATHER_DATA), "rivers", "main", "groundwater"}
    seen = 0
    for record in _records().values():
        page = record.get("place_page")
        in_france = (record["answer"]["normals"] or {}).get("status") == "available"
        assert (page is not None) == in_france, "the Place page is recorded for a place in France, and only there"
        if page is None:
            continue
        seen += 1
        assert set(page) == expected, (
            f"vigie/card/place changed ({sorted(expected ^ set(page))}): update record in tools/record_card_demo.py, then record again"
        )
        assert page["risks"] is None or set(page["risks"]) <= risks_keys
        assert page["water"] is None or set(page["water"]) == water_keys
    assert seen, "no place in France: the Place page is not in the demo"


def test_the_map_page_has_its_answers_with_the_shape_the_integration_gives_the_card() -> None:
    record = _map_record()
    answer, places = record["map"], record["places"]
    map_spots = _function("map_spots", WEATHER_DATA)
    expected = set(_constant("_MAP_ANSWER_KEEP", WEATHER_DATA)) | _keys(_dict_with(map_spots, "verdicts_read"))
    assert set(answer) == expected, (
        f"vigie/card/map changed ({sorted(expected ^ set(answer))}): record again with `python tools/record_card_demo.py`"
    )
    spot_keys = _keys(_dict_with(map_spots, "facing_deg"))
    activities = set(_constant("MAP_ACTIVITIES", WEATHER_DATA))
    assert len(answer["spots"]) > 100, "the Map page would show few spots"
    for spot in answer["spots"]:
        assert set(spot) == spot_keys
        assert set(spot["verdicts"]) == activities
    assert answer["verdicts_read"] and answer["hour_read"]
    # As `_read_places` gives them: the catalogue's notes, then each place as a short list of PLACE_FIELDS.
    fields = list(_constant("PLACE_FIELDS", WEATHER_DATA))
    assert set(places) == {*_constant("_PLACES_KEEP", WEATHER_DATA), "fields", "places"}
    assert places["fields"] == fields
    assert len(places["places"]) > 1000
    assert all(len(place) == len(fields) for place in places["places"])
    # Recorded with the places, in one run: the card's clock and the hour of the spots tell the same moment.
    assert record["instance"].startswith("https://") or record["instance"].startswith("http://localhost")
    for place in _records().values():
        assert abs(place["recorded_utc"] - record["recorded_utc"]) < 3600, (
            "the Map page and the places were not recorded together: `python tools/record_card_demo.py`"
        )


def test_the_towns_of_the_map_page_have_their_weather_as_the_integration_gives_it() -> None:
    record = json.loads((DEMO / "data" / f"{recorder.TOWNS_ID}.json").read_text(encoding="utf-8"))
    names = [name for _, name in _constant("SUMMARY_FIELDS", TOWNS)]
    assert record["fields"] == ["lat", "lon", *names], "a row of the summary changed: record the towns again"
    assert len(record["now"]) > 1000
    assert all(len(row) == len(record["fields"]) for row in record["now"])
    weather = {"utc_offset_s", "current", "rain_nowcast", "hourly", "daily"}
    for town in record["weather"]:
        assert set(town["weather"]) == weather
        assert set(town["weather"]["current"]) == set(_constant("CURRENT_FIELDS", TOWNS))
        assert all(set(hour) == set(_constant("HOUR_FIELDS", TOWNS)) for hour in town["weather"]["hourly"])
        assert all(set(day) == set(_constant("DAY_FIELDS", TOWNS)) for day in town["weather"]["daily"])
    # Every town the background names around a place, where the page opens, has its hours to come.
    held = {(town["lat"], town["lon"]) for town in record["weather"]}
    assert set(recorder.MAP_TOWNS) == {place["id"] for place in recorder.PLACES}
    for around in recorder.MAP_TOWNS.values():
        assert {(lat, lon) for _, lat, lon in around} <= held
        assert len(around) <= _constant("PER_REQUEST", TOWNS)
    assert record["attribution"] and record["attribution_forecast"]
    for place in _records().values():
        assert abs(place["recorded_utc"] - record["recorded_utc"]) < 3600, (
            "the towns and the places were not recorded together: `python tools/record_card_demo.py`"
        )


def test_another_place_is_another_card() -> None:
    """On one card the Map page keeps its view: that of Biarritz stayed under the name of Chamonix (seen on 2026-12-22)."""
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    changed = script[script.index("if (current !== rec)") : script.index("} else if (lookChanged)")]
    assert changed.index("document.createElement('vigie-card')") < changed.index("card.replaceWith(next)")
    assert changed.index("card = next") < changed.index("card.setConfig(page ? { ...config, start_page: page } : config)")


def test_the_page_answers_the_commands_of_the_map_page_and_shows_every_page_of_the_card() -> None:
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    card = CARD.read_text(encoding="utf-8")
    answered = set(re.findall(r"'(vigie/card/[a-z_/]+)'", script))
    registered = set(re.findall(r'"(vigie/card/[a-z_/]+)"', WEBSOCKET.read_text(encoding="utf-8")))
    assert answered <= registered, (
        f"the demo answers commands the integration does not have: {sorted(answered - registered)}"
    )
    for command in ("map", "places", "towns", "favorites", "favorites/set", "favorites/subscribe"):
        assert f"vigie/card/{command}" in answered, command
    pages = re.search(r"const PAGES = \[([^\]]*)\]", script)
    card_pages = re.search(r"const PAGE_IDS = \[([^\]]*)\]", card)
    assert pages and card_pages
    assert re.findall(r"'([a-z]+)'", pages.group(1)) == re.findall(r"'([a-z]+)'", card_pages.group(1)), (
        "the demo does not show every page of the card"
    )
    beaches = re.search(r"const MAX_BEACHES = (\d+);", script)
    assert beaches and beaches.group(1) == re.search(r"const MAX_BEACHES = (\d+);", card).group(1)


def test_a_place_outside_france_has_the_home_page_of_the_card() -> None:
    # The card gives its full home page abroad too, unless a weather entity of Home Assistant is chosen: the page chooses none, and the
    # record has what that home page is made of. Tokyo was a line on an earthquake and an empty card, the first thing a visitor from
    # elsewhere looked at (2026-12-22). That the card does show a temperature and days is seen in a browser by
    # `tools/card_demo_fit.py` (`HAS_WEATHER`).
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    assert "weather_entity" not in script
    abroad = [record for record in _records().values() if record["place_page"] is None]  # the Place page: France only
    assert abroad
    for record in abroad:
        point = record["answer"]["point"]
        assert {"temp_c", "feels_like_c", "wind_kmh", "gust_kmh", "wind_deg", "weather_code"} <= set(point["current"])
        assert len(point["hourly"]) >= 24 and len(point["daily"]) >= 7 and {"date", "code", "tmin", "tmax"} <= set(point["daily"][0])


def test_the_looks_of_the_page_are_options_of_the_card() -> None:
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    card = CARD.read_text(encoding="latin-1")
    looks = script[script.index("const LOOKS = [") : script.index("const PAGES = [")]
    styles = re.findall(r"'([a-z]+)'", re.search(r"const FORECAST_STYLES = \[([^\]]*)\]", card).group(1))
    assert sorted(re.findall(r"look: '([a-z]+)'", looks)) == sorted(styles)
    for option, value in re.findall(r"([a-z_]+): '([a-z]+)'", " ".join(re.findall(r"config: \{([^}]*)\}", looks))):
        choices = "FORECAST_STYLES" if option in ("hours_style", "days_style") else f"{option.upper()}S"
        assert f"'{value}'" in re.search(rf"const {choices} = \[([^\]]*)\]", card).group(1), f"{option}: {value}"
    # An option or a block the card does not know is ignored without a word.
    options = set(re.findall(r"([a-z_]+): ", " ".join(re.findall(r"config: \{([^}]*)\}", looks))))
    guide = (ROOT / "docs" / "home-assistant.md").read_text(encoding="utf-8")
    assert {"home_blocks", "days_style"} <= options and not {o for o in options if not re.search(rf"^{o}: ", guide, re.M)}
    known = re.findall(r"'([a-z_]+)'", re.search(r"const HOME_BLOCKS = \[([^\]]*)\]", card).group(1))
    for blocks in re.findall(r"home_blocks: \[([^\]]*)\]", looks):
        assert set(re.findall(r"'([a-z_]+)'", blocks)) <= set(known), blocks


def test_a_place_chosen_while_another_is_read_is_the_one_drawn() -> None:
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    drawing = script[script.index("async function draw(") : script.index("  recordedLine(rec);")]
    assert drawing.count("if (asked !== state.place) return;") == 2, "after the read, and after a read that failed"


def test_the_page_says_where_the_background_of_the_map_comes_from() -> None:
    # The one other site the demo calls is the card's own background; the page says which.
    hosts = set(re.findall(r"'https://([^/']+)/styles/", CARD.read_text(encoding="utf-8")))
    assert hosts == {"tiles.openfreemap.org"}, f"the card's background changed ({hosts}): say it in demo/index.html"
    assert "OpenFreeMap" in (DEMO / "index.html").read_text(encoding="utf-8")


def test_the_beaches_are_what_the_card_reads() -> None:
    found = re.search(r"const MAX_BEACHES = (\d+);", CARD.read_text(encoding="utf-8"))
    assert found, "MAX_BEACHES not found in vigie-card.js"
    max_beaches = int(found.group(1))
    for place in recorder.PLACES:
        beaches = place.get("beaches", [])
        assert all(isinstance(b, str) and b for b in beaches)
        assert len(set(beaches)) == len(beaches) <= max_beaches


def test_the_stations_are_what_the_card_reads() -> None:
    for place in recorder.PLACES:
        for station in place.get("stations", []):
            assert set(station) <= {"name", "latitude", "longitude", "base_m", "top_m"}
            assert -90 <= station["latitude"] <= 90 and -180 <= station["longitude"] <= 180
            assert isinstance(station["top_m"], int) and station["top_m"] > station.get("base_m", 0)


def test_the_spot_of_a_record_is_within_the_distance_the_card_uses() -> None:
    for record in _records().values():
        spot = record["answer"]["spot"]
        if record["place"]["spot"] == "auto" and spot is not None:
            assert spot["distance_km"] <= recorder.auto_spot_km()
        if record["place"]["spot"] == "none":
            assert spot is None and record["answer"]["activities"] is None


def test_the_built_site_holds_every_file_its_page_asks_for(tmp_path: Path) -> None:
    site = tmp_path / "_site"
    builder.build(site)
    page = (site / "index.html").read_text(encoding="utf-8")
    local = [ref for ref in re.findall(r'(?:src|href)="([^"]+)"', page) if not re.match(r"[a-z]+:", ref)]
    assert local, "the page asks for no local file"
    for ref in local:
        assert (site / ref).is_file(), ref
    style = (site / "demo.css").read_text(encoding="utf-8")
    for ref in re.findall(r"url\(\s*['\"]?([^'\")]+)", style):
        assert not re.match(r"[a-z]+:", ref), f"demo.css asks another site for {ref}"
        assert (site / ref).is_file(), ref
    script = (site / "demo.js").read_text(encoding="utf-8")
    assert "import('./vigie-card.js')" in script
    assert (site / "vigie-card.js").read_bytes() == CARD.read_bytes()
    for place in recorder.PLACES:
        assert (site / "data" / f"{place['id']}.json").is_file()
    assert (site / "data" / f"{recorder.MAP_ID}.json").is_file()
    # MapLibre beside the card, as the integration serves it, with its licence.
    files = sorted(path.name for path in MAPLIBRE.iterdir() if path.is_file() and path.suffix != ".gz")  # the compressed copies are for Home Assistant
    assert {"maplibre-gl.mjs", "maplibre-gl-worker.mjs", "maplibre-gl.css", "LICENSE.txt"} <= set(files)
    for name in files:
        assert (site / "maplibre" / name).read_bytes() == (MAPLIBRE / name).read_bytes(), name
    # And the landscapes of the Sea and Mountain pages, with their licences.
    assert {"beach.mjs", "mountain.mjs", "LICENSE.txt", "NOTICE-data.md"} <= {path.name for path in (site / "landscapes").iterdir()}
    for path in (MAPLIBRE.parent / "landscapes").iterdir():
        assert (site / "landscapes" / path.name).read_bytes() == path.read_bytes(), path.name
    assert (site / ".nojekyll").is_file()


def test_the_card_is_drawn_in_roboto_served_by_the_demo_with_its_licence(tmp_path: Path) -> None:
    # Home Assistant draws its cards in Roboto; a visitor without it saw the Sea page go past the bottom of a phone's card.
    style = (DEMO / "demo.css").read_text(encoding="utf-8")
    faces = re.findall(r"@font-face\s*\{([^}]*)\}", style)
    weights = {}
    for face in faces:
        assert re.search(r"font-family:\s*'Roboto'", face)
        weight = re.search(r"font-weight:\s*(\d+)", face)
        font = re.search(r"url\('([^']+\.woff2)'\)", face)
        assert weight and font, face
        weights[weight.group(1)] = font.group(1)
    assert sorted(weights) == ["400", "500", "700"]
    assert re.search(r"\.frame\s*\{[^}]*font-family:\s*Roboto,", style), (
        "the card's frame no longer asks for Roboto first"
    )
    assert "@import" not in style
    site = tmp_path / "_site"
    builder.build(site)
    for ref in weights.values():
        published = site / ref
        assert published.read_bytes()[:4] == b"wOF2", ref
        assert (published.parent / "LICENSE").is_file(), f"{ref} is published without its licence"
        assert published.name in (DEMO / "fonts" / "roboto" / "NOTICE.md").read_text(encoding="utf-8"), ref
    assert "Apache License" in (site / "fonts" / "roboto" / "LICENSE").read_text(encoding="utf-8")


def test_the_page_asks_nothing_of_an_instance() -> None:
    script = (DEMO / "demo.js").read_text(encoding="utf-8")
    assert re.findall(r"fetch\(([^)]*)\)", script) == ["`data/${id}.json`"]
    assert "https://" not in script
