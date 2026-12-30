"""Record the answers of the online demo of the Home Assistant card (`demo/`, published on GitHub Pages).

    python tools/record_card_demo.py                     # the public instance
    python tools/record_card_demo.py --base http://localhost:8080

For each place of `PLACES` (public places: a beach, a mountain town, a city centre; never anyone's home), it asks the instance
what the integration asks for the card (the same routes, the same parameters: the integration's own client, `api.py`), puts the
answers together as the WebSocket command `vigie/card/data` gives them to the card (`websocket.py`), and writes
`demo/data/<id>.json`. A place with `stations` also gets, for each, what `vigie/card/mountain` gives the Mountain page (the
weather at its top and at its base, each at its own altitude, and its avalanche bulletin); a place with `beaches`, for each,
what `vigie/card/beach` gives the Sea page (the forecast of the spot hour by hour, its verdicts, the water at its cell and its
monitored bathing site), and the spots near it, as `vigie/card/spots` lists them; a place in France, what `vigie/card/place`
gives the Place page (the known risks of the place and the rivers and groundwater near it, ADR 0057), asked of `--place-base`
when it is given (an instance with these routes, while the public one has not got them yet). The Map page's answers are the same for every
place (every spot of the instance with its verdicts and its hour, and the places of the French coast): they are recorded once,
in the same run, as `vigie/card/map` and `vigie/card/places` give them, into `demo/data/map.json`. So is the weather of its towns, as
`vigie/card/towns` gives it, into `demo/data/towns.json`: "now" for every town of the summary, the coming hours and days for the
towns of `MAP_TOWNS`. The demo page then plays the part of Home Assistant and sets the card's clock to the time of the read.

The integration's modules are loaded from `custom_components/vigie` as they are, without Home Assistant: `api.py`, `const.py`,
`models.py` and `quakes.py` do not import it; for `towns.py` and `weather_data.py` (whose helpers choose the nearest station and spots, trim
the answers of the Mountain and Sea pages and make those of the Map page), the few names it imports from Home Assistant and
astral are stand-ins that are never called. The small parts that need Home Assistant to load (the answer's shape and the
earthquakes' summary of `websocket.py`, the station's and the beach's shapes of `weather_data.py`) are written again here, and
`tests/test_card_demo.py` checks their keys against those files; the places of the coast are read by the integration's own
method, given the client. Needs aiohttp and yarl (Home Assistant's own client libraries): `pip install aiohttp yarl`. An instance that ignores
the altitude of `GET /v1/point?elevation=` is refused: its top and base would be the same weather.
"""

from __future__ import annotations

import argparse
import ast
import asyncio
import importlib.util
import json
import sys
import time
import types
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
INTEGRATION = ROOT / "custom_components" / "vigie"
OUT = ROOT / "demo" / "data"
# The record of the Map page, beside those of the places (`demo/data/map.json`).
MAP_ID = "map"
# The record of the weather of the towns of the Map page (`demo/data/towns.json`): "now" for the whole summary, the coming hours
# and days for the towns around each place (`MAP_TOWNS`).
TOWNS_ID = "towns"
PUBLIC_INSTANCE = "https://vigie.auxfilsdesidees.fr"
LANGUAGES = ("fr", "en")
# `GET /v1/point` costs the instance calls to a provider: the public one allows 10 a minute per address.
POINT_SPACING_S = 7
POINT_RETRY_S = 20
POINT_TRIES = 4

# Public places only. `spot`: what the card is set to (`auto`: the nearest spot within 20 km, as the editor offers).
# `beaches`: the Sea page's, as the card's editor writes them (ids of spots near the place, from `app/data/surf-spots.json`).
# `stations`: the Mountain page's, as the card's editor writes them. Each is a village at the foot of a public lift, with the
# altitude of the summit it climbs to; positions and altitudes from GeoNames (Open-Meteo's geocoding API, read on 2026-11-27).
PLACES: tuple[dict[str, Any], ...] = (
    {
        "id": "biarritz",
        "name": "Biarritz",
        "lat": 43.4832,
        "lon": -1.5586,
        "time_zone": "Europe/Paris",
        "spot": "auto",
        # A sand beach 3 km north-east of the place, and a beach of sand and rock 1.3 km south-west of it.
        "beaches": ["biarritz-plage-des-corsaires", "biarritz-plage-de-la-cote-des-basques"],
    },
    {
        "id": "chamonix",
        "name": "Chamonix",
        "lat": 45.9237,
        "lon": 6.8694,
        "time_zone": "Europe/Paris",
        "spot": "none",
        "stations": [
            # Chamonix-Mont-Blanc (1,060 m) and Le Brévent (2,524 m)
            {"name": "Brévent", "latitude": 45.9238, "longitude": 6.8693, "base_m": 1060, "top_m": 2524},
            # Argentière (1,245 m) and the Aiguille des Grands Montets (3,295 m)
            {"name": "Grands Montets", "latitude": 45.9826, "longitude": 6.9268, "base_m": 1245, "top_m": 3295},
        ],
    },
    {"id": "tokyo", "name": "Tokyo", "lat": 35.6812, "lon": 139.7671, "time_zone": "Asia/Tokyo", "spot": "none"},
)

# The towns the background of the Map page names around each place, at the zoom the page opens on and a little further out (read on
# 2026-12-22, as the card asks for them): the cell of the weather grid each falls in. Many are too small for the summary, and their
# forecast is what the other moments of the bar and the sheet of a town show. 40 a place at most, the API's limit.
MAP_TOWNS: dict[str, tuple[tuple[str, float, float], ...]] = {
    "biarritz": (
        ("Biarritz", 43.5, -1.55),
        ("Bayonne", 43.5, -1.45),
        ("Anglet", 43.5, -1.5),
        ("Tarnos", 43.55, -1.45),
        ("Ustaritz", 43.4, -1.45),
        ("Arcangues", 43.45, -1.5),
        ("Bidart", 43.45, -1.6),
        ("Villefranque", 43.45, -1.45),
        ("Ahetze", 43.4, -1.55),
        ("Irun", 43.35, -1.8),
        ("Saint-Jean-de-Luz", 43.4, -1.65),
        ("Capbreton", 43.65, -1.45),
        ("Hasparren", 43.4, -1.3),
        ("Soustons", 43.75, -1.35),
        ("Bera", 43.3, -1.7),
        ("Sare", 43.3, -1.6),
        ("Seignosse", 43.7, -1.35),
        ("Ossès", 43.25, -1.3),
        ("Louhossoa", 43.3, -1.35),
        ("Urcuit", 43.5, -1.35),
        ("San Sebastián", 43.3, -2.0),
    ),
    "chamonix": (
        ("Passy", 45.9, 6.7),
        ("Chamonix-Mont-Blanc", 45.9, 6.85),
        ("Courmayeur", 45.8, 6.95),
        ("Les Contamines-Montjoie", 45.8, 6.75),
        ("Servoz", 45.95, 6.75),
        ("Sixt-Fer-à-Cheval", 46.05, 6.8),
        ("Vallorcine", 46.05, 6.95),
        ("Argentière", 46.0, 6.95),
        ("Cluses", 46.05, 6.6),
        ("Martigny", 46.1, 7.05),
        ("Orsières", 46.05, 7.15),
        ("Taninges", 46.1, 6.6),
        ("Beaufort", 45.7, 6.55),
        ("Valgrisenche", 45.65, 7.05),
        ("Aosta", 45.75, 7.3),
        ("Sion", 46.25, 7.35),
        ("Albertville", 45.7, 6.4),
        ("Sallanches", 45.95, 6.65),
    ),
    "tokyo": (
        ("Tokyo", 35.7, 139.75),
        ("Yokohama", 35.45, 139.65),
        ("Kawasaki", 35.55, 139.7),
        ("Saitama", 35.85, 139.65),
        ("Adachi", 35.75, 139.8),
        ("Ichikawa", 35.7, 139.95),
        ("Itabashi", 35.75, 139.7),
        ("Niiza", 35.8, 139.55),
        ("Setagaya", 35.65, 139.65),
        ("Kawaguchi", 35.8, 139.7),
        ("Matsudo", 35.8, 139.9),
        ("Edogawa", 35.7, 139.85),
        ("Suginami", 35.7, 139.65),
        ("Sōka", 35.85, 139.8),
        ("Kawagoe", 35.95, 139.5),
        ("Fujisawa", 35.35, 139.5),
        ("Kashiwa", 35.85, 140.0),
        ("Kisarazu", 35.4, 139.9),
        ("Funabashi", 35.7, 140.0),
        ("Tokorozawa", 35.8, 139.45),
        ("Kamagaya", 35.8, 140.0),
        ("Fuchū", 35.65, 139.5),
        ("Kodaira", 35.75, 139.5),
        ("Koshigaya", 35.9, 139.8),
        ("Moriya", 35.95, 140.0),
        ("Hachiōji", 35.65, 139.3),
        ("Chiba", 35.6, 140.1),
        ("Tsukuba", 36.1, 140.1),
        ("Kumagaya", 36.15, 139.4),
        ("Yokosuka", 35.3, 139.65),
    ),
}

PACKAGE = "vigie_integration"


def _stand_ins() -> None:
    """The names `towns.py` and `weather_data.py` import from Home Assistant and astral, for loading it without them (never called here).
    `tests_ha/test_record_card_demo.py` loads the integration through them, so a new import fails there first."""

    class _Generic:
        def __class_getitem__(cls, _item: Any) -> type:
            return cls

    def module(name: str, **names: Any) -> None:
        if name not in sys.modules:
            stand_in = types.ModuleType(name)
            stand_in.__dict__.update(names)
            sys.modules[name] = stand_in

    module("astral", Observer=object)
    module("astral.sun", elevation=lambda *_a, **_k: None)
    module("homeassistant")
    module("homeassistant.config_entries", ConfigEntry=_Generic)
    module("homeassistant.const", CONF_LATITUDE="latitude", CONF_LONGITUDE="longitude", CONF_URL="url")
    module("homeassistant.core", CALLBACK_TYPE=object, HomeAssistant=object, callback=lambda function: function)
    module("homeassistant.helpers")
    # The rain of now, asked at its minutes (`async_track_rain_now`).
    module("homeassistant.helpers.event", async_track_utc_time_change=lambda *_a, **_k: None)
    module("homeassistant.helpers.update_coordinator", DataUpdateCoordinator=_Generic, UpdateFailed=Exception)
    # `kept.py` (the parts kept on disk), which `weather_data.py` imports.
    module("homeassistant.helpers.json", json_bytes=lambda *_a, **_k: b"", json_fragment=lambda *_a, **_k: None)
    module("homeassistant.helpers.storage", Store=_Generic)


def _load(name: str) -> types.ModuleType:
    """One module of the integration, loaded from its file (the package's `__init__.py`, which needs Home Assistant, is not run)."""
    if PACKAGE not in sys.modules:
        package = types.ModuleType(PACKAGE)
        package.__path__ = [str(INTEGRATION)]
        sys.modules[PACKAGE] = package
    full = f"{PACKAGE}.{name}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, INTEGRATION / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[full] = module
    spec.loader.exec_module(module)
    return module


def _integration() -> types.SimpleNamespace:
    """The integration's modules the tool uses, loaded from their files; `weather_data.py` with the stand-ins of Home Assistant."""
    api, const, models, quakes = _load("api"), _load("const"), _load("models"), _load("quakes")
    _stand_ins()
    return types.SimpleNamespace(
        api=api, const=const, models=models, quakes=quakes, weather_data=_load("weather_data"), towns=_load("towns")
    )


def auto_spot_km() -> float:
    """`AUTO_SPOT_KM` of `websocket.py`, read from the file (the module needs Home Assistant to load)."""
    tree = ast.parse((INTEGRATION / "websocket.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "AUTO_SPOT_KM" for t in node.targets
        ):
            return float(ast.literal_eval(node.value))
    raise SystemExit("AUTO_SPOT_KM not found in websocket.py")


def quakes_summary(data: Any) -> dict[str, Any]:
    """`_quakes` of `websocket.py`: the count, the credit and the five strongest earthquakes."""
    return {
        "count": data.count,
        "attribution": data.attribution,
        "earthquakes": [
            {
                "title": quake.title,
                "magnitude": quake.magnitude,
                "time_utc": quake.time_utc,
                "distance_km": quake.distance_km,
                "bearing_cardinal": quake.bearing_cardinal,
                "depth_km": quake.depth_km,
                "tsunami_warning": quake.tsunami_warning,
            }
            for quake in data.quakes[:5]
        ],
    }


def station_area(weather_data: Any, areas: Any, station: dict[str, Any]) -> dict[str, Any] | None:
    """The ski area whose runs `async_mountain` reads for a station with both altitudes typed: the one chosen, else the one
    of its name."""
    near = weather_data.ski_areas_near(areas) or []
    return weather_data.pick_ski_area(near, area_id=station.get("ski_area"), name=station.get("name"))


def mountain_station(
    weather_data: Any,
    top: Any,
    base: Any,
    avalanches: Any,
    snow: Any,
    station: dict[str, Any],
    areas: Any = None,
    runs: Any = None,
) -> dict[str, Any]:
    """`async_mountain` of `weather_data.py`, after its reads: the top, the base, the bulletin, the snow on the ground, the ski
    areas near the station and the runs of its own, trimmed by its helpers."""
    top_point = weather_data.mountain_point(top, station["top_m"])
    base_point = weather_data.mountain_point(base, station.get("base_m"))
    own = station_area(weather_data, areas, station)
    return {
        "top": top_point,
        "base": base_point,
        "avalanches": weather_data.mountain_avalanches(avalanches),
        "snow": weather_data.mountain_snow(snow),
        "runs": weather_data.ski_runs(runs) if own else None,
        "landscape_area": own,
        "nearby": weather_data.nearby_areas(weather_data.ski_areas_near(areas), (own or {}).get("id")),
        "elevation_ignored": (top_point is None and isinstance(top, dict) and isinstance(top.get("daily"), list))
        or (
            base_point is None
            and station.get("base_m") is not None
            and isinstance(base, dict)
            and isinstance(base.get("daily"), list)
        ),
    }


def beach_answer(
    weather_data: Any,
    near: dict[str, Any],
    forecast: Any,
    activities: Any,
    water: Any,
    bathing: Any,
    seabed: Any,
    now_utc: int,
) -> dict[str, Any]:
    """`async_beach` of `weather_data.py`, after its reads: the forecast, the verdicts, the water, the bathing site, the sea
    floor and the air of the spot, trimmed by its helpers to what the Sea, Surf and Beach pages draw."""
    spot = forecast.get("spot") if isinstance(forecast, dict) and isinstance(forecast.get("spot"), dict) else {}
    trimmed = weather_data.beach_forecast(forecast, now_utc)
    return {
        "spot": {**near, **(trimmed["spot"] if trimmed else {})},
        "forecast": trimmed,
        "activities": weather_data.beach_activities(activities, now_utc),
        "water": weather_data.beach_water(water),
        "bathing": weather_data.bathing_site(bathing, spot),
        "outlook": weather_data.beach_outlook(forecast, now_utc),
        "weather": weather_data.beach_weather(water, now_utc),
        "seabed": weather_data.beach_seabed(seabed),
    }


async def record(base: str, place: dict[str, Any], place_base: str | None = None) -> dict[str, Any]:
    import aiohttp  # noqa: PLC0415 - only this tool needs it

    loaded = _integration()
    api, const, models, quakes, weather_data = loaded.api, loaded.const, loaded.models, loaded.quakes, loaded.weather_data
    lat, lon = place["lat"], place["lon"]

    async def optional(read: Any) -> Any:
        """A part the integration keeps as "nothing there" when the instance answers 404 (the tide inland)."""
        try:
            return await read
        except api.VigieNotFoundError:
            return None

    headers = {"User-Agent": "vigie-api card demo recorder (+https://github.com/Axellum/vigie-api)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        client = api.VigieClient(session, base)

        async def read_point(*args: Any, **kwargs: Any) -> Any:
            """`GET /v1/point` within the limit of the public instance for one address (10 a minute, 120 an hour, shared
            with whatever else reads it from the same address): spaced, and asked again a little later after a 429."""
            for attempt in range(POINT_TRIES):
                await asyncio.sleep(POINT_SPACING_S if attempt == 0 else POINT_RETRY_S)
                try:
                    return await client.point(*args, **kwargs)
                except api.VigieResponseError as err:
                    if "HTTP 429" not in str(err) or attempt == POINT_TRIES - 1:
                        raise
                    print(f"  429 from {base}: asking again in {POINT_RETRY_S} s")
            raise AssertionError("unreachable")

        point = await read_point(lat, lon)
        read_utc = int(time.time())
        tides = await optional(client.tides(lat, lon))
        normals = await optional(client.climate_normals(lat, lon))
        # As `_eclipse_answer`: the next eclipse the place sees, trimmed for the card (anywhere in the world).
        eclipse_id = weather_data.next_eclipse_id(await optional(client.eclipses(lat, lon)), time.time())
        eclipse = weather_data.eclipse_for_card(await optional(client.eclipse(eclipse_id, lat, lon))) if eclipse_id else None
        if eclipse is not None and isinstance(point, dict):
            # As the integration with Home Assistant's time zone (`time_zone`: the place's, as Home Assistant's would be).
            eclipse = weather_data.with_local_offset(eclipse, ZoneInfo(place["time_zone"]), point.get("utc_offset_s"), time.time())
        station = forest_fire = pollen_index = soil_moisture = climate_recent = sargassum_gases = None
        if isinstance(normals, dict) and normals.get("status") == "available":
            forest_fire = await optional(client.forest_fire(lat, lon))
            pollen_index = await optional(client.pollen_index(lat, lon))
            soil_moisture = await optional(client.soil_moisture(lat, lon))
            climate_recent = await optional(client.climate_recent(lat, lon))
            sargassum_gases = await optional(client.sargassum_gases(lat, lon))
            box = const.STATION_BOX_DEG
            station = weather_data.nearest_station(
                await client.station_wind(lon - box, lat - box, lon + box, lat + box), lat, lon
            )
        place_page = None
        if isinstance(normals, dict) and normals.get("status") == "available":
            # As `async_place`: the two answers at the place, trimmed to what the Place page draws.
            reader = api.VigieClient(session, place_base) if place_base else client
            risks, water = await asyncio.gather(
                optional(reader.place_risks(lat, lon)), optional(reader.water_levels(lat, lon))
            )
            place_page = {"risks": weather_data.place_risks(risks), "water": weather_data.water_levels(water)}
        warnings = models.parse_response(await client.vigilances(lat, lon, const.DEFAULT_RIVER_RADIUS_KM))
        quake_data = quakes.parse_earthquakes(
            await client.earthquakes(
                lat, lon, const.DEFAULT_QUAKE_RADIUS_KM, const.DEFAULT_QUAKE_MIN_MAGNITUDE, const.QUAKE_WINDOW_HOURS
            ),
            const.DEFAULT_QUAKE_MIN_MAGNITUDE,
        )
        spot = activities = None
        spots: list[dict[str, Any]] = []
        if place["spot"] == "auto" or place.get("beaches"):
            spots = weather_data.nearby_spots(await client.surf_spots(), lat, lon)
        if place["spot"] == "auto":
            if spots and spots[0]["distance_km"] <= auto_spot_km():
                spot = spots[0]
                activities = await optional(client.activities(spot["id"]))
        beaches = []
        for spot_id in place.get("beaches", []):
            # As `async_beach`: a spot of the list near the place, then its forecast, and the rest at the spot's own position.
            near = next((s for s in spots if s["id"] == spot_id), None)
            if near is None:
                raise SystemExit(
                    f"{spot_id} is not among the spots near {place['name']}: the card would not ask for it"
                )
            forecast = await optional(client.surf_forecast(spot_id))
            at: dict[str, Any] = (
                forecast["spot"] if isinstance(forecast, dict) and isinstance(forecast.get("spot"), dict) else {}
            )
            b_lat, b_lon = at.get("lat"), at.get("lon")
            water = bathing = None
            if isinstance(b_lat, int | float) and isinstance(b_lon, int | float):
                water = await optional(read_point(b_lat, b_lon))
                bathing = await optional(client.bathing_sites(b_lat, b_lon, const.BATHING_ASK_KM))
            beach_verdicts = await optional(client.activities(spot_id))
            seabed = await optional(client.surf_seabed(spot_id))
            # Trimmed at the time of the place's read, the card's clock in the demo.
            beaches.append(beach_answer(weather_data, near, forecast, beach_verdicts, water, bathing, seabed, read_utc))
        mountain = []
        for station in place.get("stations", []):
            s_lat, s_lon = station["latitude"], station["longitude"]
            areas = await optional(
                client.ski_areas(s_lat, s_lon, weather_data.SKI_AREAS_KM, weather_data.SKI_AREAS_LIMIT)
            )
            own = station_area(weather_data, areas, station)
            runs = await optional(client.ski_pistes(own["id"])) if own else None
            answer_of_station = mountain_station(
                weather_data,
                await optional(read_point(s_lat, s_lon, elevation_m=station["top_m"], marine=False)),
                await optional(read_point(s_lat, s_lon, elevation_m=station.get("base_m"), marine=False)),
                await optional(client.avalanches(s_lat, s_lon)),
                # Every station of `PLACES` has its base: the snow is asked from it to the top, as `async_mountain` does.
                await optional(client.snow_depth(s_lat, s_lon, station["base_m"], station["top_m"])),
                station,
                areas,
                runs,
            )
            if answer_of_station["elevation_ignored"] or answer_of_station["top"] is None:
                raise SystemExit(
                    f"{base} ignores the altitude of GET /v1/point?elevation=: deploy a newer vigie-api first"
                )
            mountain.append(answer_of_station)

    def answer(language: str) -> dict[str, Any]:
        """What `vigie/card/data` gives the card, in one language (only the warnings' texts depend on it)."""
        return {
            "entry_id": f"demo-{place['id']}",
            "title": place["name"],
            "language": language,
            "read_utc": read_utc,
            "point": point,
            "tides": tides if isinstance(tides, dict) else None,
            "normals": normals if isinstance(normals, dict) else None,
            "station_wind": station,
            "forest_fire": forest_fire if isinstance(forest_fire, dict) else None,
            "pollen_index": pollen_index if isinstance(pollen_index, dict) else None,
            "soil_moisture": soil_moisture if isinstance(soil_moisture, dict) else None,
            "climate_recent": climate_recent if isinstance(climate_recent, dict) else None,
            "sargassum_gases": sargassum_gases if isinstance(sargassum_gases, dict) else None,
            "eclipse": eclipse,
            "warnings": {
                "max_level": warnings.max_level,
                "server_utc": warnings.server_utc,
                "note": warnings.note,
                "warnings_read": warnings.warnings_read,
                "rivers_read": warnings.rivers_read,
                "attribution": warnings.attribution,
                "vigilances": [vigilance.summary(language) for vigilance in warnings.vigilances],
            },
            "earthquakes": quakes_summary(quake_data),
            "spot": spot,
            "activities": activities if isinstance(activities, dict) else None,
        }

    first, *others = LANGUAGES
    recorded = answer(first)
    return {
        "place": place,
        "recorded_utc": read_utc,
        "instance": base,
        "answer": recorded,
        # The warnings' texts in each language; the rest of the answer is the same in every language.
        "vigilances": {language: answer(language)["warnings"]["vigilances"] for language in (first, *others)},
        # What `vigie/card/mountain` gives for each station of the place, in their order (without its `language`).
        "mountain": mountain,
        # What `vigie/card/spots` gives (the spots near the place, nearest first; the names of the Sea page's tabs), and what
        # `vigie/card/beach` gives for each beach of the place, in their order (without its `language`). Only with beaches.
        "spots": spots if place.get("beaches") else [],
        "beaches": beaches,
        # What `vigie/card/place` gives the Place page (without its `language`); `null` outside France.
        "place_page": place_page,
    }


async def record_map(base: str) -> dict[str, Any]:
    """What the Map page asks for, the same for every place: `vigie/card/map` (every spot of the instance, `async_map` of
    `weather_data.py`: its three reads, then `map_spots`) and `vigie/card/places` (the places of the French coast, read by
    pages by the integration's own `_read_places`)."""
    import aiohttp  # noqa: PLC0415 - only this tool needs it

    loaded = _integration()
    api, weather_data = loaded.api, loaded.weather_data
    headers = {"User-Agent": "vigie-api card demo recorder (+https://github.com/Axellum/vigie-api)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        client = api.VigieClient(session, base)
        spots = await client.surf_spots()
        overview = await client.activities_overview()
        surf = await client.surf_overview()
        read_utc = int(time.time())
        # The method reads the pages through `self.client` only.
        places = await weather_data.VigieWeatherCoordinator._read_places(types.SimpleNamespace(client=client))
    answer = weather_data.map_spots(spots, overview, surf)
    if not answer["spots"] or not answer["verdicts_read"] or not answer["hour_read"]:
        raise SystemExit(f"{base} gave no spot, no verdict or no hour: the Map page would be empty")
    if not places["places"]:
        raise SystemExit(f"{base} gave no place of the coast (GET /v1/sea/places)")
    return {
        "recorded_utc": read_utc,
        "instance": base,
        # What `vigie/card/map` gives (without its `language`) and what `vigie/card/places` gives.
        "map": answer,
        "places": places,
    }


async def record_towns(base: str) -> dict[str, Any]:
    """What `vigie/card/towns` gives the Map page (`towns.py`): the rows of the summary of the towns, for the moment "now", and the
    forecast in full (`weather`) of the towns around each place, for the other moments, the sheet of a town and the towns too small
    for the summary."""
    import aiohttp  # noqa: PLC0415 - only this tool needs it

    loaded = _integration()
    api, towns = loaded.api, loaded.towns
    headers = {"User-Agent": "vigie-api card demo recorder (+https://github.com/Axellum/vigie-api)"}
    async with aiohttp.ClientSession(headers=headers) as session:
        client = api.VigieClient(session, base)
        body, _ = await client.towns_weather()
        read_utc = int(time.time())
        # The towns alone: the beaches and the ski areas of the summary are another layer of the card, not recorded.
        at = {name: i for i, name in enumerate(body["fields"])}
        body["towns"] = [row for row in body["towns"] if row[at["kind"]] == "town"]
        rows = towns.summary_rows(body)
        if not rows:
            raise SystemExit(f"{base} gave no weather of the towns (GET /v1/towns/weather)")
        forecasts: dict[tuple[float, float], Any] = {}
        credit = None
        for around in MAP_TOWNS.values():
            cells = list(dict.fromkeys(towns.cell_of(lat, lon) for _, lat, lon in around))
            if len(cells) > towns.PER_REQUEST:
                raise SystemExit("MAP_TOWNS: a place has more cells than one request can ask for")
            answer = await client.points(cells, hours=towns.HOURS, days=towns.DAYS)
            credit = towns.join_credits(credit, answer.get("attribution"))
            for cell, point in zip(cells, answer["places"], strict=True):
                forecasts[cell] = towns.town_weather(point)
            await asyncio.sleep(towns.GAP_S)
    names = [name for _, name in towns.SUMMARY_FIELDS]
    return {
        "recorded_utc": read_utc,
        "instance": base,
        "attribution": body["attribution"],
        "attribution_forecast": credit,
        # A row a cell of the weather grid: its position, then what the integration gives the card as `now`.
        "fields": ["lat", "lon", *names],
        "now": [[lat, lon, *(row[name] for name in names)] for (lat, lon), row in rows.items()],
        "weather": [{"lat": lat, "lon": lon, "weather": w} for (lat, lon), w in forecasts.items() if w is not None],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("--base", default=PUBLIC_INSTANCE, help=f"the Vigie instance (default {PUBLIC_INSTANCE})")
    parser.add_argument("--only", help=f"the id of one place, {MAP_ID!r} for the Map page or {TOWNS_ID!r} for its towns")
    parser.add_argument("--place-base", help="the Vigie instance asked for the Place page (default: --base)")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if not args.only or args.only == MAP_ID:
        coast = asyncio.run(record_map(args.base.rstrip("/")))
        path = OUT / f"{MAP_ID}.json"
        path.write_text(
            json.dumps(coast, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
        )
        rated = sum(1 for spot in coast["map"]["spots"] if any(spot["verdicts"].values()))
        print(
            f"{MAP_ID}: {path.stat().st_size // 1024} KiB, read at {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(coast['recorded_utc']))},"
            f" {len(coast['map']['spots'])} spots ({rated} with a verdict), {len(coast['places']['places'])} places"
        )
    if not args.only or args.only == TOWNS_ID:
        towns = asyncio.run(record_towns(args.base.rstrip("/")))
        path = OUT / f"{TOWNS_ID}.json"
        path.write_text(
            json.dumps(towns, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
        )
        print(
            f"{TOWNS_ID}: {path.stat().st_size // 1024} KiB, read at {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(towns['recorded_utc']))},"
            f" {len(towns['now'])} cells now, {len(towns['weather'])} with their forecast"
        )
    for place in PLACES:
        if args.only and place["id"] != args.only:
            continue
        data = asyncio.run(record(args.base.rstrip("/"), place, (args.place_base or "").rstrip("/") or None))
        path = OUT / f"{place['id']}.json"
        path.write_text(
            json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8", newline="\n"
        )
        answer = data["answer"]
        print(
            f"{place['id']}: {path.stat().st_size // 1024} KiB, read at {time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(data['recorded_utc']))},"
            f" tide {'yes' if answer['tides'] else 'no'}, normals {'yes' if answer['normals'] else 'no'},"
            f" spot {answer['spot']['name'] if answer['spot'] else 'none'}, warnings {answer['warnings']['max_level']},"
            f" earthquakes {answer['earthquakes']['count']}"
        )
        for beach in data["beaches"]:
            forecast, verdicts = beach["forecast"] or {}, beach["activities"] or {}
            print(
                f"  {beach['spot'].get('name')}: {len(forecast.get('hours') or [])} hours,"
                f" {len(verdicts.get('activities') or [])} activities,"
                f" water {(beach['water'] or {}).get('sea_surface_temperature_c')} °C,"
                f" bathing site {(beach['bathing'] or {}).get('name')}"
            )
        for station, kept in zip(place.get("stations", []), data["mountain"], strict=True):
            avalanches = kept["avalanches"] or {}
            print(
                f"  {station['name']}: top {kept['top']['coordinates'].get('elevation_m')} m,"
                f" base {(kept['base'] or {}).get('coordinates', {}).get('elevation_m')} m,"
                f" avalanches {avalanches.get('status')} {avalanches.get('max_danger_level')}"
            )


if __name__ == "__main__":
    main()
