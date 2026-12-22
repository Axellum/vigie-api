"""The pollen index of the communes (Atmo France / AASQA, ``GET /v1/pollen-index``) and the moisture of the soil (Météo-France SIM2,
``GET /v1/soil-moisture``), ADR 0058; recorded extracts in ``tests/fixtures/atmo_pollen`` and ``tests/fixtures/meteofrance_sim``."""

from __future__ import annotations

import asyncio
import gzip
import io
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from app.collectors.atmo_pollen import AtmoPollenCollector, parse_pollen_csv
from app.collectors.meteofrance_sim import MeteoFranceSimCollector, parse_sim, sswi_class
from app.services.pollen_index import paris_day, query_pollen_index
from app.services.soil_moisture import nearest_cell, query_soil_moisture
from tests.helpers import Provider, SimClock

FIXTURES = Path(__file__).parent / "fixtures"
POLLEN = (FIXTURES / "atmo_pollen" / "ind_national_pol_2026-11-29_extrait.csv").read_bytes()
SIM = (FIXTURES / "meteofrance_sim" / "QUOT_SIM2_latest_extrait.csv.gz").read_bytes()
BIARRITZ = (43.4832, -1.5586)
GENEVA = (46.2044, 6.1432)
NOVEMBER_29_NOON = datetime(2026, 11, 29, 12, 0, tzinfo=UTC).timestamp()


def _at(sim_clock: SimClock, epoch: float) -> None:
    sim_clock.now = epoch - SimClock.EPOCH


def _with_levels(code: str, date: str, levels: dict[str, str]) -> bytes:
    """The extract with the levels of one row changed (the season is over: every level of the recording is 1)."""
    lines = POLLEN.decode().splitlines()
    header = lines[0].split(",")
    out = [lines[0]]
    for line in lines[1:]:
        fields = line.split(",")
        if fields[header.index("code_zone")] == code and fields[header.index("date_ech")] == date:
            for name, value in levels.items():
                fields[header.index(name)] = value
        out.append(",".join(fields))
    return ("\n".join(out) + "\n").encode()


def _wfs(content: bytes = POLLEN, status: int = 200) -> Provider:
    return Provider(answer=lambda request: httpx.Response(status, content=content))


def _storage(content: bytes = SIM, etag: str = '"sim-1"') -> Provider:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.headers.get("If-None-Match") == etag:
            return httpx.Response(304)
        return httpx.Response(200, content=content, headers={"ETag": etag})

    return Provider(answer=answer)


# ---- the pollen index --------------------------------------------------------------------------------------------------------------


def test_the_file_gives_each_commune_its_days_and_taxa() -> None:
    communes = parse_pollen_csv(POLLEN)
    assert sorted(communes) == ["29019", "2A004", "64024", "64102", "64122", "74056", "75056"]
    paris = communes["75056"]
    assert (paris.name, paris.issuer) == ("Paris", "Airparif")
    assert [d.date for d in paris.days] == ["2026-11-29", "2026-11-30", "2026-12-01"]
    assert [d.date for d in communes["64122"].days] == ["2026-11-29", "2026-11-30"]
    day = paris.days[0]
    assert day.level == 1 and day.alert is False and day.updated == "2026-11-29T12:00:04.533"
    assert set(day.taxa) == {"alder", "birch", "olive", "grass", "mugwort", "ragweed"}
    assert day.taxa["grass"].level == 1 and day.taxa["grass"].grains_m3 == 0


def test_a_row_without_a_level_is_skipped_and_a_level_off_the_scale_is_refused() -> None:
    changed = parse_pollen_csv(_with_levels("75056", "2026-11-30", {"code_qual": ""}))
    assert [d.date for d in changed["75056"].days] == ["2026-11-29", "2026-12-01"]
    with pytest.raises(ValueError):
        parse_pollen_csv(_with_levels("75056", "2026-11-30", {"code_gram": "7"}))
    with pytest.raises(ValueError):
        parse_pollen_csv(b"code_zone,date_ech\n75056,2026-11-29\n")  # not the columns of the layer


def test_the_day_of_paris_follows_the_summer_time() -> None:
    assert paris_day(datetime(2026, 11, 29, 23, 30, tzinfo=UTC).timestamp()) == "2026-11-30"  # UTC+1
    assert paris_day(datetime(2026, 11, 29, 22, 59, tzinfo=UTC).timestamp()) == "2026-11-29"
    assert paris_day(datetime(2026, 7, 14, 22, 30, tzinfo=UTC).timestamp()) == "2026-07-15"  # UTC+2
    assert paris_day(datetime(2026, 3, 29, 0, 59, tzinfo=UTC).timestamp()) == "2026-03-29"  # the last Sunday of March, before 01:00 UTC
    assert paris_day(datetime(2026, 10, 24, 22, 30, tzinfo=UTC).timestamp()) == "2026-10-25"  # still summer time


@pytest.mark.asyncio
async def test_the_index_is_the_nearest_commune_of_the_department_from_today(sim_clock: SimClock) -> None:
    _at(sim_clock, NOVEMBER_29_NOON)
    wfs = _wfs(_with_levels("64122", "2026-11-30", {"code_qual": "4", "code_gram": "4", "conc_gram": "52.3", "code_oliv": "2", "alerte": "true"}))
    answer = await query_pollen_index(AtmoPollenCollector(http_client=wfs.client()), lat=BIARRITZ[0], lon=BIARRITZ[1])
    assert answer.status == "available" and answer.commune is not None
    assert (answer.commune.code, answer.commune.name, answer.issuer) == ("64122", "Biarritz", "Atmo Nouvelle-Aquitaine")
    assert 0 < answer.commune.distance_km < 3
    assert [(d.date, d.level, d.label) for d in answer.days] == [("2026-11-29", 1, "very low"), ("2026-11-30", 4, "high")]
    tomorrow = answer.days[1]
    assert tomorrow.alert is True and tomorrow.taxa["grass"].level == 4 and tomorrow.taxa["grass"].grains_m3 == 52.3
    assert tomorrow.taxa["olive"].level == 2
    assert answer.derived == ["commune", "days.label"] and "Atmo France/AASQA" in answer.attribution
    # One request for the whole country, then the cache.
    await query_pollen_index(AtmoPollenCollector(http_client=wfs.client()), lat=48.857, lon=2.352)
    request = wfs.requests[0]
    assert request.url.params["CQL_FILTER"] == "date_ech>='2026-11-29'" and "the_geom" not in request.url.params["propertyName"]


@pytest.mark.asyncio
async def test_a_day_already_past_in_paris_is_left_out(sim_clock: SimClock) -> None:
    _at(sim_clock, datetime(2026, 11, 29, 23, 30, tzinfo=UTC).timestamp())  # 00:30 in Paris on the 30th
    answer = await query_pollen_index(AtmoPollenCollector(http_client=_wfs().client()), lat=48.857, lon=2.352)
    assert [d.date for d in answer.days] == ["2026-11-30", "2026-12-01"]


@pytest.mark.asyncio
async def test_outside_metropolitan_france_nothing_is_asked(sim_clock: SimClock) -> None:
    wfs = _wfs()
    collector = AtmoPollenCollector(http_client=wfs.client())
    for lat, lon in (GENEVA, (14.6, -61.07)):  # Switzerland, Martinique
        answer = await query_pollen_index(collector, lat=lat, lon=lon)
        assert answer.status == "outside_coverage" and answer.days == [] and answer.commune is None
    assert wfs.count == 0


@pytest.mark.asyncio
async def test_an_exception_report_or_an_error_is_unavailable(sim_clock: SimClock) -> None:
    report = b'<?xml version="1.0" encoding="UTF-8"?><ows:ExceptionReport><ows:Exception/></ows:ExceptionReport>'
    for wfs in (_wfs(report), _wfs(b"", status=503)):
        answer = await query_pollen_index(AtmoPollenCollector(http_client=wfs.client()), lat=BIARRITZ[0], lon=BIARRITZ[1])
        assert answer.status == "unavailable" and answer.days == []


# ---- the moisture of the soil ------------------------------------------------------------------------------------------------------


def test_the_sim_file_keeps_two_columns_of_every_cell_and_day() -> None:
    grid = parse_sim(SIM)
    assert len(grid.dates) == 60 and (grid.dates[0], grid.dates[-1]) == ("2026-09-30", "2026-11-28")
    assert len(grid.cells) == 6 and grid.swi.shape == (6, 60)
    row = grid.cells[(2840, 18410)]
    assert round(float(grid.swi[row, -1]), 3) == 0.776 and round(float(grid.sswi[row, -1]), 3) == -1.324
    with pytest.raises(ValueError):
        parse_sim(b"LAMBX;LAMBY;DATE;SWI\n600;24010;20261128;0.2\n")  # no standardized index


def test_the_classes_are_meteo_frances_table() -> None:
    cases = {-2.2: "extremely_dry", -1.75: "extremely_dry", -1.5: "very_dry", -1.28: "very_dry", -1.0: "moderately_dry", -0.84: "moderately_dry",
             0.0: "normal", 0.84: "moderately_wet", 1.28: "very_wet", 1.6: "very_wet", 1.75: "extremely_wet", 2.4: "extremely_wet"}  # fmt: skip
    assert {value: sswi_class(value) for value in cases} == cases


def test_the_nearest_cell_is_within_eight_kilometres() -> None:
    cell = nearest_cell(*BIARRITZ)
    assert cell is not None and cell[:2] == (2840, 18410) and cell[4] < 3
    assert nearest_cell(40.0, -10.0) is None  # far in the Atlantic


@pytest.mark.asyncio
async def test_the_soil_of_a_place_with_its_class_and_its_days(sim_clock: SimClock) -> None:
    storage = _storage()
    collector = MeteoFranceSimCollector(http_client=storage.client())
    answer = await query_soil_moisture(collector, lat=BIARRITZ[0], lon=BIARRITZ[1])
    assert answer.status == "available" and answer.date == "2026-11-28"
    assert (answer.swi, answer.sswi_10d, answer.sswi_class) == (0.776, -1.324, "very_dry")
    assert answer.cell is not None and (answer.cell.lambx_hm, answer.cell.lamby_hm) == (2840, 18410)
    assert len(answer.series) == 60 and answer.series[-1].sswi_10d == -1.324 and answer.derived == ["cell", "sswi_class"]
    chamonix = await query_soil_moisture(collector, lat=45.9237, lon=6.8694)
    assert chamonix.sswi_class == "extremely_wet"
    # Three hours later the file is asked again, conditionally: a 304 keeps what was read.
    sim_clock.advance(3 * 3600 + 1)
    again = await query_soil_moisture(collector, lat=BIARRITZ[0], lon=BIARRITZ[1])
    await asyncio.gather(*list(collector._inflight.values()))  # asked behind the answer (ADR 0112)
    assert again.sswi_10d == -1.324 and storage.count == 2 and storage.requests[1].headers["If-None-Match"] == '"sim-1"'


@pytest.mark.asyncio
async def test_a_cell_the_file_does_not_have_is_unavailable_and_outside_france_nothing_is_asked(sim_clock: SimClock) -> None:
    storage = _storage()
    collector = MeteoFranceSimCollector(http_client=storage.client())
    marseille = await query_soil_moisture(collector, lat=43.2965, lon=5.3698)  # not in the extract
    assert marseille.status == "unavailable" and marseille.cell is not None and marseille.sswi_10d is None
    before = storage.count
    for lat, lon in (GENEVA, (14.6, -61.07)):
        assert (await query_soil_moisture(collector, lat=lat, lon=lon)).status == "outside_coverage"
    assert storage.count == before


def test_the_routes(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    from fastapi.testclient import TestClient

    from app.main import aggregator, app

    _at(sim_clock, NOVEMBER_29_NOON)
    monkeypatch.setattr(aggregator, "atmo_pollen", AtmoPollenCollector(http_client=_wfs().client()))
    monkeypatch.setattr(aggregator, "meteofrance_sim", MeteoFranceSimCollector(http_client=_storage().client()))
    client = TestClient(app)
    pollen = client.get("/v1/pollen-index", params={"lat": BIARRITZ[0], "lon": BIARRITZ[1]})
    assert pollen.status_code == 200 and pollen.headers["cache-control"] == "public, max-age=1800"
    assert pollen.json()["commune"]["code"] == "64122" and pollen.json()["days"][0]["label"] == "very low"
    soil = client.get("/v1/soil-moisture", params={"lat": BIARRITZ[0], "lon": BIARRITZ[1]})
    assert soil.status_code == 200 and soil.headers["cache-control"] == "public, max-age=3600"
    assert soil.json()["sswi_class"] == "very_dry"
    outside = client.get("/v1/soil-moisture", params={"lat": GENEVA[0], "lon": GENEVA[1]})
    assert outside.json()["status"] == "outside_coverage" and outside.headers["cache-control"] == "public, max-age=300"
    assert client.get("/v1/pollen-index", params={"lat": 95, "lon": 0}).status_code == 422


def test_the_extract_is_unchanged_gzip() -> None:
    # The recorded file is the storage's own gzip: the collector reads it as it comes, and decoded by a proxy.
    assert parse_sim(gzip.decompress(SIM)).dates == parse_sim(SIM).dates
    assert io.BytesIO(SIM).read(2) == b"\x1f\x8b"
