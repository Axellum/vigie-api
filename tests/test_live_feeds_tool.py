"""The weekly live-feeds check (``tools/check_live_feeds.py``), played against simulated providers.

The tool itself reaches the real providers and runs outside pytest (``.github/workflows/live-feeds.yml``).
Here every provider is simulated (``httpx.MockTransport``), so these tests check the *judgement* of the tool:
a good answer passes, a valid empty answer is not a failure, and an answer the parsers cannot read is.
"""

from __future__ import annotations

import gzip
import json
import re
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

import httpx
import pytest

from app.collectors.meteofrance_radar import TRANSPARENT_PNG
from tests import firms_samples, health_samples, samples, station_samples, storm_samples, swic_samples, travel_samples
from tests import vigilance_samples as national
from tests.helpers import SimClock
from tests.test_dwd import archive, cap_document
from tests.test_metservice import BASE, synthetic_cap, synthetic_feed
from tests.test_rain_forecasts import message as icon_message
from tests.test_storms import SAMPLE_KEY as METEOFRANCE_KEY
from tests.test_storms import LightningWcs
from tests.test_tsunami import TsunamiServer
from tests.test_vigicrues import recorded_image_headers
from tools import check_live_feeds as tool

FIRMS_HOST = "firms.modaps.eosdis.nasa.gov"

GOOD_USGS = {
    "features": [
        {
            "id": "us1",
            "properties": {"mag": 5.1, "place": "Somewhere", "time": 1792334500000},
            "geometry": {"coordinates": [10.0, 20.0, 15.0]},
        }
    ]
}
GOOD_EMSC = {
    "features": [
        {
            "id": "e1",
            "properties": {"mag": 5.0, "flynn_region": "SOMEWHERE", "time": "2026-10-18T12:00:00Z"},
            "geometry": {"coordinates": [10.0, 20.0, -15.0]},
        }
    ]
}
GOOD_GDACS = {
    "features": [
        {
            "properties": {"eventtype": "TC", "eventid": "1", "alertlevel": "Red", "name": "Cyclone X",
                           "fromdate": "2026-10-18T10:00:00Z", "iscurrent": "true"},
            "geometry": {"coordinates": [-82.5, 27.5]},
        }
    ]
}
GOOD_NWS = {
    "features": [
        {
            "id": "urn:1",
            "properties": {"event": "Tornado Warning", "severity": "Extreme", "areaDesc": "A County",
                           "status": "Actual", "messageType": "Alert", "sent": "2026-10-18T13:00:00+00:00"},
            "geometry": {"type": "Point", "coordinates": [-97.5, 35.5]},
        }
    ]
}
GOOD_VOLCANO = [
    {"vName": "Great Sitkin", "vnum": "1", "lat": 52.0, "long": -176.1, "colorCode": "ORANGE", "sentUtc": "2026-10-19 20:01:42"}
]
# An interval that began 4 hours ago: a Kp of days ago is refused, as an old answer.
GOOD_KP = [{"time_tag": datetime.fromtimestamp(time.time() - 4 * 3600, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"), "Kp": 2.33}]
GOOD_FLOOD = {"daily": {"river_discharge": [10.0], "river_discharge_mean": [9.0], "river_discharge_max": [12.0]}}
GOOD_AIR = {"current": {"european_aqi": 31, "pm10": 14.0}}
GOOD_RADAR = {"host": "https://tilecache.example", "radar": {"past": [{"time": 1792330000, "path": "/v2/radar/1792330000"}]}}
FIXTURES = Path(__file__).parent / "fixtures" / "meteoalarm"
VIGIEAU_FIXTURES = Path(__file__).parent / "fixtures" / "vigieau"
AVALANCHE_FIXTURES = Path(__file__).parent / "fixtures" / "avalanches"
SNOW_FIXTURES = Path(__file__).parent / "fixtures" / "meteofrance_snow"
GEORISQUES_FIXTURES = Path(__file__).parent / "fixtures" / "georisques"
ASNR_FIXTURES = Path(__file__).parent / "fixtures" / "asnr"
HUBEAU_FIXTURES = Path(__file__).parent / "fixtures" / "hubeau"
SIM_FIXTURES = Path(__file__).parent / "fixtures" / "meteofrance_sim"
POLLEN_FIXTURES = Path(__file__).parent / "fixtures" / "atmo_pollen"
SARGASSUM_FIXTURES = Path(__file__).parent / "fixtures" / "madininair_sargassum"
DWD_LIGHTNING_FIXTURES = Path(__file__).parent / "fixtures" / "dwd_lightning"
METNO_HEADERS = {
    "Expires": "Tue, 20 Oct 2026 12:00:00 GMT",
    "Date": "Tue, 20 Oct 2026 11:30:00 GMT",
    "Last-Modified": "Tue, 20 Oct 2026 11:25:00 GMT",
}


def metno_of_now() -> dict[str, Any]:
    """The sample answer of MET Norway, its times moved so that the first is the hour in progress, as in a live one."""
    payload = samples.metno_payload()
    steps = payload["properties"]["timeseries"]
    shift = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - datetime.fromisoformat(steps[0]["time"])
    for step in steps:
        step["time"] = (datetime.fromisoformat(step["time"]) + shift).strftime("%Y-%m-%dT%H:%M:%SZ")
    return payload


def full_vigicrues_flow() -> bytes:
    """The recorded subset (31 sections) repeated up to the size of the real flow (341 sections), under other codes."""
    payload = json.loads(national.national_fixture("vigicrues", "InfoVigiCru_subset.geojson"))
    features = payload["features"]
    copies = [json.loads(json.dumps(f)) for _ in range(10) for f in features]
    for index, feature in enumerate(copies):
        feature["properties"]["CdEntCru"] = f"{feature['properties']['CdEntCru']}-{index}"
    payload["features"] = features + copies
    return json.dumps(payload).encode()


def vigicrues_host(flow: bytes, image: Optional[dict[str, str]] = None, image_status: int = 200) -> Callable[[httpx.Request], httpx.Response]:
    """Vigicrues as recorded: the flow, and the head of the publication image (stamped 21 seconds after the recorded flow)."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/ftp/img_france.png":
            return httpx.Response(image_status, headers=recorded_image_headers() if image is None else image)
        return httpx.Response(200, content=flow)

    return answer


def meteoalarm_answer(request: httpx.Request) -> httpx.Response:
    """The recorded Atom feed of France, and its recorded CAP document for any document asked."""
    if request.url.path.startswith("/api/v1/warnings/"):
        return httpx.Response(200, content=(FIXTURES / "cap_france_b77d3bc0.xml").read_bytes())
    return httpx.Response(200, content=(FIXTURES / "atom_france.xml").read_bytes())


def tsunami_host() -> Callable[[httpx.Request], httpx.Response]:
    """tsunami.gov as recorded: the list of 40 bulletins, and (the newest being an information statement) the recorded Alaska one for its CAP."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == storm_samples.TSUNAMI_LISTING_PATH:
            return httpx.Response(200, content=storm_samples.tsunami_fixture("previous.js"))
        return httpx.Response(200, content=storm_samples.tsunami_document(request.url.path) or storm_samples.tsunami_fixture("PAAQCAP_information_alaska.xml"))

    return answer


def nhc_host(status: bytes | None = None, bundle: bytes | int | None = None) -> Callable[[httpx.Request], httpx.Response]:
    """The NHC as recorded: Hurricane Isaias of 2026-10-09 and the ZIP of its advisory 13A (or the answer a test puts in their place)."""
    files = storm_samples.isaias_only() if status is None else status
    zipped = storm_samples.nhc_fixture("al092026_5day_013A.zip") if bundle is None else bundle

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/CurrentStorms.json":
            return httpx.Response(200, content=files)
        return httpx.Response(zipped) if isinstance(zipped, int) else httpx.Response(200, content=zipped)

    return answer


JTWC_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "jtwc"


def jtwc_host(feed: bytes | None = None, texts: bool = True) -> Callable[[httpx.Request], httpx.Response]:
    """The JTWC as recorded: the feed of 2026-10-28 (Super Typhoon In-fa, Tropical Cyclone Arnab) and their two warning texts (or the answer a test puts in their place)."""
    body = (JTWC_FIXTURES / "jtwc_2026-10-28_nwpac_nio.rss").read_bytes() if feed is None else feed

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/jtwc/rss/jtwc.rss":
            return httpx.Response(200, content=body)
        recorded = JTWC_FIXTURES / request.url.path.rsplit("/", 1)[-1]
        return httpx.Response(200, content=recorded.read_bytes()) if texts and recorded.is_file() else httpx.Response(403, text="Access Denied")

    return answer


SWPC_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "swpc"


def swpc_answer(request: httpx.Request) -> httpx.Response:
    """SWPC as recorded on 2026-10-28 for the aurora files; the planetary Kp of the sample for the older one."""
    name = request.url.path.rsplit("/", 1)[-1]
    if name == "ovation_aurora_latest.json":
        return httpx.Response(200, content=gzip.decompress((SWPC_FIXTURES / "ovation_aurora_latest.json.gz").read_bytes()))
    if name in ("noaa-planetary-k-index-forecast.json", "propagated-solar-wind-1-hour.json", "alerts.json"):
        return httpx.Response(200, content=(SWPC_FIXTURES / name).read_bytes())
    return httpx.Response(200, json=GOOD_KP)


SURF_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "surf"
REFMAR_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "refmar"
CANDHIS_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "candhis"
KNMI_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "knmi"
SMHI_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "smhi"
GEOSPHERE_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "geosphere"
NDBC_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ndbc"
CANDHIS_KEY = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"  # made up, in the shape of a key (low entropy on purpose: the secret scan reads a key-like literal as a leak)


def surf_or(other: Callable[[httpx.Request], httpx.Response], fixture: str) -> Callable[[httpx.Request], httpx.Response]:
    """An Open-Meteo host that gives the recorded surf answer to the surf requests (MFWAM swell, wind with sunrise), else ``other``."""
    surf = (SURF_FIXTURES / fixture).read_bytes()

    def answer(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        if params.get("models") == "meteofrance_wave" or "sunrise" in params.get("daily", ""):
            return httpx.Response(200, content=surf)
        return other(request)

    return answer


def eclipse_clouds_answer(request: httpx.Request) -> httpx.Response:
    """Open-Meteo's Ensemble API (51 members at the hour asked) and Historical API (every hour of every day of each "location")."""
    params = request.url.params
    if request.url.host == "ensemble-api.open-meteo.com":
        hourly: dict[str, Any] = {"time": [params["start_hour"]], "cloud_cover": [20.0]}
        hourly.update({f"cloud_cover_member{i:02d}": [float(i)] for i in range(1, 51)})
        return httpx.Response(200, json={"hourly": hourly})
    places = []
    for start, end in zip(params["start_date"].split(","), params["end_date"].split(","), strict=True):
        first, last = date.fromisoformat(start), date.fromisoformat(end)
        days = [(first + timedelta(days=d)).isoformat() for d in range((last - first).days + 1)]
        times = [f"{day}T{h:02d}:00" for day in days for h in range(24)]
        places.append({"hourly": {"time": times, "cloud_cover": [40.0] * len(times)}})
    return httpx.Response(200, json=places)


def good_answers() -> dict[str, Callable[[httpx.Request], httpx.Response]]:
    """What each provider answers when nothing changed, keyed by host."""
    marine = samples.marine_payload()
    answers: dict[str, Callable[[httpx.Request], httpx.Response]] = {
        "earthquake.usgs.gov": lambda r: httpx.Response(200, json=GOOD_USGS),
        "www.seismicportal.eu": lambda r: httpx.Response(200, json=GOOD_EMSC),
        "www.gdacs.org": lambda r: httpx.Response(200, json=GOOD_GDACS),
        "api.weather.gov": lambda r: httpx.Response(200, json=GOOD_NWS),
        "volcanoes.usgs.gov": lambda r: httpx.Response(200, json=GOOD_VOLCANO),
        "services.swpc.noaa.gov": swpc_answer,
        "api.open-meteo.com": surf_or(lambda r: httpx.Response(200, json=samples.open_meteo_payload()), "wind-hossegor.json"),
        "marine-api.open-meteo.com": surf_or(lambda r: httpx.Response(200, json=marine), "mfwam-hossegor.json"),
        "services.data.shom.fr": lambda r: httpx.Response(200, content=(REFMAR_FIXTURES / "brest-2026-11-08.json").read_bytes()),
        "candhis.cerema.fr": lambda r: httpx.Response(
            200, content=(CANDHIS_FIXTURES / f"list-type{r.url.params['type']}-2026-11-09.json").read_bytes()
        ),
        "www.ndbc.noaa.gov": lambda r: httpx.Response(
            200,
            content=(
                NDBC_FIXTURES / ("activestations-2026-11-15.xml" if r.url.path.endswith(".xml") else "latest_obs-2026-11-15.txt")
            ).read_bytes(),
        ),
        "ensemble-api.open-meteo.com": eclipse_clouds_answer,
        "archive-api.open-meteo.com": eclipse_clouds_answer,
        "flood-api.open-meteo.com": lambda r: httpx.Response(200, json=GOOD_FLOOD),
        "air-quality-api.open-meteo.com": lambda r: httpx.Response(200, json=GOOD_AIR),
        "api.met.no": lambda r: httpx.Response(200, json=metno_of_now(), headers=METNO_HEADERS),
        "api.rainviewer.com": lambda r: httpx.Response(200, json=GOOD_RADAR),
        "gibs.earthdata.nasa.gov": lambda r: (
            httpx.Response(200, content=(Path(__file__).parent / "fixtures" / "nasa_gibs_imerg" / "domains-2026-11-22.xml").read_bytes())
            if r.url.path.endswith(".xml")
            else httpx.Response(200, content=TRANSPARENT_PNG, headers={"Content-Type": "image/png"})
        ),
        "feeds.meteoalarm.org": meteoalarm_answer,
        "opendata.dwd.de": dwd_open_data,
        "maps.dwd.de": lightning_layer(),
        "view.eumetsat.int": cloud_image(),
        "noaa-gfs-bdp-pds.s3.amazonaws.com": gfs_index,
        "api.weather.gc.ca": lambda r: httpx.Response(200, content=national.national_fixture("eccc", "weather_alerts_items.json")),
        "alerts.metservice.com": lambda r: httpx.Response(200, content=national.national_fixture("metservice", "rss_empty.xml")),
        "opendata-download-warnings.smhi.se": lambda r: httpx.Response(200, content=(SMHI_FIXTURES / "warning-2026-11-30.json").read_bytes()),
        "warnungen.zamg.at": geosphere_host(),
        "www.vigicrues.gouv.fr": vigicrues_host(full_vigicrues_flow()),
        "api.vigieau.gouv.fr": lambda r: httpx.Response(
            200,
            content=(VIGIEAU_FIXTURES / ("departements.json" if r.url.path.endswith("/departements") else "zones_v2_paris.json")).read_bytes(),
        ),
        "aws.slf.ch": lambda r: httpx.Response(
            200,
            content=(AVALANCHE_FIXTURES / "slf_caaml_en.geojson").read_bytes(),
        ),
        "static.avalanche.report": lambda r: httpx.Response(
            200,
            content=(AVALANCHE_FIXTURES / "euregio_caaml_en.json").read_bytes(),
        ),
        "www.georisques.gouv.fr": georisques_host,
        "reglementation-controle.asnr.fr": lambda r: httpx.Response(200, content=(ASNR_FIXTURES / "avis-incidents-INB.xml").read_bytes()),
        "hubeau.eaufrance.fr": hubeau_host,
        "meteofrance.s3.sbg.io.cloud.ovh.net": storage_host,
        "data.atmo-france.org": lambda r: httpx.Response(200, content=(POLLEN_FIXTURES / "ind_national_pol_2026-11-29_extrait.csv").read_bytes()),
        "api-madininair.fr": sargassum_host,
        "www.tsunami.gov": tsunami_host(),
        "www.nhc.noaa.gov": nhc_host(),
        "www.metoc.navy.mil": jtwc_host(),
        FIRMS_HOST: firms_host()[0],
        ECMWF_HOST: ecmwf_answer,
        **swic_samples.wmo_hosts(),
        **travel_samples.hosts(),
        "www.ecdc.europa.eu": health_samples.host,
        "wwwnc.cdc.gov": health_samples.cdc_host,
    }
    answers["api01.nve.no"] = nve_host(
        lambda r: httpx.Response(200, content=gzip.decompress((AVALANCHE_FIXTURES / "nve_warnings_en_2026-03-10.json.gz").read_bytes())),
        answers["api01.nve.no"],
    )
    return {**answers, **station_samples.hosts(answers)}  # a network that shares a host answers under its own path only


def nve_host(
    avalanche: Callable[[httpx.Request], httpx.Response], cap: Callable[[httpx.Request], httpx.Response] | None = None
) -> Callable[[httpx.Request], httpx.Response]:
    """NVE's host serves the avalanche API and the CAP documents of its warnings: each under its own path."""
    cap = cap or good_answers()["api01.nve.no"]

    def handler(request: httpx.Request) -> httpx.Response:
        return avalanche(request) if "/forecast/avalanche/" in request.url.path else cap(request)

    return handler


ECMWF_HOST = "ecmwf-forecasts.s3.eu-central-1.amazonaws.com"
ECMWF_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "ecmwf_opendata"


def ecmwf_answer(request: httpx.Request) -> httpx.Response:
    """The ECMWF mirror as recorded on 2026-10-25: every run is complete, and lead 3 is the run of 00 UTC cut to Turkey."""
    if request.method == "HEAD":
        return httpx.Response(200)
    if request.url.path.endswith(".index"):
        return httpx.Response(200, content=(ECMWF_FIXTURES / "20261025000000-3h-oper-fc.index").read_bytes())
    first, last = (int(v) for v in request.headers["Range"].removeprefix("bytes=").split("-"))
    return httpx.Response(206, content=(ECMWF_FIXTURES / "20261025000000-3h-oper-fc.grib2").read_bytes()[first : last + 1])


def storage_host(request: httpx.Request) -> httpx.Response:
    """Météo-France's storage as recorded on 2026-11-29: the two yearly files of the snow, whatever the year asked, and the SIM2 file of the soil."""
    name = request.url.path.rsplit("/", 1)[-1]
    if name.startswith("QUOT_SIM2_"):
        return httpx.Response(200, content=(SIM_FIXTURES / "QUOT_SIM2_latest_extrait.csv.gz").read_bytes())
    if name.startswith("Q_"):  # the daily climatology of the posts: the recording's days, read as yesterday (the tool keeps a week)
        rows = gzip.decompress((SNOW_FIXTURES / "posts_74_extrait.csv.gz").read_bytes()).decode("utf-8").splitlines()
        day = rows[0].split(";").index("AAAAMMJJ")
        yesterday = f"{datetime.now(timezone.utc) - timedelta(days=1):%Y%m%d}"
        dated = [rows[0]] + [";".join(yesterday if i == day else v for i, v in enumerate(row.split(";"))) for row in rows[1:]]
        return httpx.Response(200, content=("\n".join(dated) + "\n").encode("utf-8"))
    extract = "donnees_nivologiques_2026_extrait.csv.gz" if name.startswith("donnees_nivologiques_") else "nivo_2026_extrait.csv.gz"
    return httpx.Response(200, content=(SNOW_FIXTURES / extract).read_bytes())


def georisques_host(request: httpx.Request) -> httpx.Response:
    """Géorisques' API v1 as recorded on 2026-11-29 for Nîmes."""
    files = {
        "resultats_rapport_risque": "rapport_nimes.json",
        "rga": "rga_nimes.json",
        "radon": "radon_30189.json",
        "zonage_sismique": "zonage_sismique_30189.json",
        "installations_classees": "icpe_nimes_5km.json",
    }
    return httpx.Response(200, content=(GEORISQUES_FIXTURES / files[request.url.path.rsplit("/", 1)[-1]]).read_bytes())


def hubeau_host(request: httpx.Request) -> httpx.Response:
    """Hub'Eau as recorded on 2026-11-29 around Nîmes."""
    path = request.url.path
    if path.endswith("referentiel/stations"):
        return httpx.Response(200, content=(HUBEAU_FIXTURES / "hydro_stations_nimes.json").read_bytes())
    if path.endswith("observations_tr"):
        return httpx.Response(200, content=(HUBEAU_FIXTURES / "hydro_obs_nearby_6h.json").read_bytes())
    if path.endswith("niveaux_nappes/stations"):
        return httpx.Response(200, content=(HUBEAU_FIXTURES / "piezo_stations_nimes.json").read_bytes())
    if path.endswith("chroniques"):
        return httpx.Response(200, content=gzip.decompress((HUBEAU_FIXTURES / "piezo_chroniques_courbessac.json.gz").read_bytes()))
    return httpx.Response(404)


@pytest.mark.asyncio
async def test_the_soil_and_the_pollen_checks_say_what_they_read_and_fail_on_a_changed_file() -> None:
    results = await run(only=["meteofrance_sim", "atmo_pollen"])
    assert results["meteofrance_sim"].outcome == "ok" and "60 days to 2026-11-28: 6 cells, 6" in results["meteofrance_sim"].detail
    assert results["atmo_pollen"].outcome == "ok" and results["atmo_pollen"].detail == "7 communes, 15 days, the highest level 1"
    changed = await run(
        {
            "meteofrance.s3.sbg.io.cloud.ovh.net": lambda r: httpx.Response(200, content=b"LAMBX;LAMBY;DATE;SWI\n600;24010;20261128;0.2\n"),
            "data.atmo-france.org": lambda r: httpx.Response(200, text='<?xml version="1.0"?><ows:ExceptionReport/>'),
        },
        only=["meteofrance_sim", "atmo_pollen"],
    )
    assert {name: r.outcome for name, r in changed.items()} == {"meteofrance_sim": "FAIL", "atmo_pollen": "FAIL"}


def gfs_index(request: httpx.Request) -> httpx.Response:
    """The recorded index of a GFS file (4 hours after the run), told of the hour asked for."""
    lead_h = int(request.url.path.removesuffix(".idx")[-3:])
    text = (Path(__file__).parent / "fixtures" / "noaa_gfs" / "gfs.t18z.pgrb2.0p25.f004.idx").read_text(encoding="utf-8")
    return httpx.Response(200, text=text.replace(":4 hour fcst:", f":{lead_h} hour fcst:").replace(":0-4 hour ave", f":0-{lead_h} hour ave"))


@pytest.mark.asyncio
async def test_the_gfs_check_reads_the_index_of_the_files_needed_now() -> None:
    results = await run(only=["noaa_gfs"])
    assert results["noaa_gfs"].outcome == "ok" and results["noaa_gfs"].detail.endswith(": 14 fields in the index")
    host = "noaa-gfs-bdp-pds.s3.amazonaws.com"
    late = await run({host: lambda r: httpx.Response(404)}, only=["noaa_gfs"])
    changed = await run({host: lambda r: httpx.Response(200, text=gfs_index(r).text.replace("PWAT", "TPW"))}, only=["noaa_gfs"])
    assert late["noaa_gfs"].outcome == changed["noaa_gfs"].outcome == "FAIL"


def dwd_open_data(request: httpx.Request) -> httpx.Response:
    """The DWD's open data server: the warnings of Germany, and a file of ICON-D2-RUC of the run and the step asked for."""
    asked = re.search(r"/icon-d2-ruc/p/TOT_PREC/r/(\d{4}-\d\d-\d\d)T(\d\d):00/s/PT(\d{3})H(\d\d)M\.grib2$", request.url.path)
    if asked is None:
        return httpx.Response(200, content=national.national_fixture("dwd", "status_district_mul.zip"))
    run = {"dataDate": int(asked[1].replace("-", "")), "dataTime": 100 * int(asked[2])}
    return httpx.Response(200, content=icon_message(2.5, 60 * int(asked[3]) + int(asked[4]), **run))


@pytest.mark.asyncio
async def test_the_check_of_icon_reads_a_file_of_a_recent_run() -> None:
    result = (await run(only=["dwd_rain_forecast"]))["dwd_rain_forecast"]
    assert result.outcome == "ok" and result.detail.endswith("UTC +240 min: 525072 cells, up to 2.5 mm")
    for answer in (httpx.Response(404), httpx.Response(200, content=icon_message(0.0, 240, dataDate=20200101))):
        failed = await run({"opendata.dwd.de": lambda r, answer=answer: answer}, only=["dwd_rain_forecast"])
        assert failed["dwd_rain_forecast"].outcome == "FAIL"


def lightning_layer(minutes_ago: int = 1) -> Callable[[httpx.Request], httpx.Response]:
    """The recorded answers of the DWD's lightning layer, its newest image moved to a few minutes ago."""
    image = datetime.fromtimestamp(time.time() - 60 * minutes_ago, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.params["count"] == "1":
            return httpx.Response(200, text=(DWD_LIGHTNING_FIXTURES / "newest.geojson").read_text(encoding="utf-8").replace("2026-12-23T21:18:00Z", image))
        return httpx.Response(200, content=(DWD_LIGHTNING_FIXTURES / "box-20261222.geojson").read_bytes())

    return answer


def cloud_image(minutes: int = 0) -> Callable[[httpx.Request], httpx.Response]:
    """The recorded image of EUMETView, dated ``minutes`` before the time that is asked."""

    def answer(request: httpx.Request) -> httpx.Response:
        asked = datetime.fromisoformat(request.url.params["time"].replace("Z", "+00:00")) - timedelta(minutes=minutes)
        png = (Path(__file__).parent / "fixtures" / "eumetsat_cloud_mask" / "20261105T1200Z.png").read_bytes()
        return httpx.Response(200, content=png, headers={"Warning": f"99 Nearest value used: time={asked:%Y-%m-%dT%H:%M:%S}.000Z  (msg_fes:clm)"})

    return answer


@pytest.mark.asyncio
async def test_the_cloud_image_check_fails_when_the_image_is_old_or_is_not_one() -> None:
    async def outcome(answer: Callable[[httpx.Request], httpx.Response]) -> tool.Result:
        return (await run({"view.eumetsat.int": answer}, only=["eumetsat_cloud_mask"]))["eumetsat_cloud_mask"]

    assert (await outcome(cloud_image())).outcome == "ok"
    assert (await outcome(cloud_image(180))).outcome == "FAIL"
    assert (await outcome(lambda r: httpx.Response(200, text="<?xml version='1.0'?><ServiceExceptionReport/>"))).outcome == "FAIL"


@pytest.mark.asyncio
async def test_the_lightning_check_says_how_late_the_layer_is_and_fails_when_it_stopped_or_changed() -> None:
    patience: set[float] = set()

    async def outcome(answer: Callable[[httpx.Request], httpx.Response]) -> tool.Result:
        def timed(request: httpx.Request) -> httpx.Response:
            patience.add(request.extensions["timeout"]["read"])
            return answer(request)

        return (await run({"maps.dwd.de": timed}, only=["dwd_lightning"]))["dwd_lightning"]

    ok = await outcome(lightning_layer(3))
    assert ok.outcome == "ok" and ok.detail == "newest image 3 min old, 12 flashes in the last hour"
    stopped = await outcome(lightning_layer(90))
    assert stopped.outcome == "FAIL" and "90 minutes old" in stopped.detail
    boxes: list[str] = []

    def turned(request: httpx.Request) -> httpx.Response:
        """The day the server takes the longitude first: it finds nothing around the newest flash (38.7 N, 24.4 E), and says no error."""
        where = request.url.params.get("cql_filter", "")
        if where and "GROUP_END_TIME" not in where:
            boxes.append(where)
            return httpx.Response(200, json={"features": [], "numberMatched": 0})
        return lightning_layer(3)(request)

    other_way = await outcome(turned)
    assert other_way.outcome == "FAIL" and "order of latitude and longitude" in other_way.detail
    assert boxes == ["BBOX(GEOM,38.5667,24.2486,38.8288,24.5377)"]  # vie-privee-ok: a flash over the Aegean Sea
    refused = await outcome(lambda r: httpx.Response(400, content=(DWD_LIGHTNING_FIXTURES / "error.xml").read_bytes()))
    assert refused.outcome == "FAIL" and "400" in refused.detail
    assert (await outcome(lambda r: httpx.Response(200, text="<html>maintenance</html>"))).outcome == "FAIL"
    assert (await outcome(lambda r: httpx.Response(503))).outcome == "unreachable"
    assert patience == {60.0}  # not the 20 seconds of the tool: this server is slow


def sargassum_host(request: httpx.Request) -> httpx.Response:
    """The recorded bulletin, dated the day asked (the check asks the day of Martinique now)."""
    text = (SARGASSUM_FIXTURES / "bulletin_public_2026-11-28.json").read_text(encoding="utf-8")
    return httpx.Response(200, text=text.replace("2026-11-28", request.url.params["date_jour"]))


@pytest.mark.asyncio
async def test_the_sargassum_check_says_what_it_read_and_fails_without_a_bulletin() -> None:
    results = await run(only=["madininair_sargassum"])
    assert results["madininair_sargassum"].outcome == "ok" and results["madininair_sargassum"].detail.endswith(": 16 sites, the highest level 3")
    empty = await run({"api-madininair.fr": lambda r: httpx.Response(200, json=[])}, only=["madininair_sargassum"])
    assert empty["madininair_sargassum"].outcome == "FAIL"


async def run(overrides: dict[str, Callable[[httpx.Request], httpx.Response]] | None = None, **kwargs: Any) -> dict[str, tool.Result]:
    answers = {**good_answers(), **(overrides or {})}

    def handler(request: httpx.Request) -> httpx.Response:
        return answers[request.url.host](request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        results = await tool.run_checks(client, pause_s=0.0, **kwargs)
    return {r.source: r for r in results}


@pytest.fixture(autouse=True)
def firms_as_an_instance_with_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """The machine that runs the tests may hold a real key: these tests never use it. FIRMS is on (the application of the tests turns it off), and its
    floor of rows is the recording's, not the real file's (the tests that want the real one say so)."""
    monkeypatch.delenv("VIGIE_FIRMS_MAP_KEY", raising=False)
    monkeypatch.delenv("VIGIE_CANDHIS_API_KEY", raising=False)  # CANDHIS needs one: the check says "skipped" without it
    monkeypatch.delenv("VIGIE_KNMI_API_KEY", raising=False)  # so do KNMI's warnings
    monkeypatch.delenv("VIGIE_METEOFRANCE_API_KEY", raising=False)  # so does Météo-France's AROME lightning
    monkeypatch.delenv("VIGIE_KNMI_API_KEY", raising=False)  # and KNMI's stations (ADR 0065)
    monkeypatch.setenv("VIGIE_ENABLE_FIRMS", "1")
    monkeypatch.setattr(tool, "FIRMS_MIN_ROWS", 200)


def test_there_is_a_check_for_each_collector() -> None:
    from app.main import aggregator

    # NASA FIRMS has a check although the application of the tests has no collector for it (it is turned off there): the check says "skipped" then.
    # The DWD's lightning is read in shadow (ADR 0064), off in the application of the tests: it has its check too.
    # So are NOAA's GFS and the DWD's ICON-D2-RUC, for the learned rain (ADR 0114, ADR 0115).
    # So is EUMETSAT's cloud mask, off by default (ADR 0134).
    # ECMWF open data is the pre-alert pilot (ADR 0011), off in the application of the tests: it has its check too.
    # The fresh snow of the ski areas reads only instances of our own (the gateway, a self-hosted Open-Meteo): no check from outside.
    # CANDHIS needs a key: the application of the tests has none, so no collector (the check says "skipped" without a key).
    # So do KNMI's warnings, and KNMI's stations (ADR 0065).
    # So does Météo-France's AROME lightning (ADR 0055).
    # Smartraveller is off unless VIGIE_ENABLE_SMARTRAVELLER turns it on: its check stays, to see when it answers again.
    assert set(tool.CHECKS) == {c.provider_id for c in aggregator.get_all_collectors()} - {"ski_snowfall"} | {
        "nasa_firms",
        "ecmwf_opendata",
        "dwd_lightning",
        "eumetsat_cloud_mask",
        "noaa_gfs",
        "dwd_rain_forecast",
        "candhis_tr",
        "knmi_warnings",
        "meteofrance_lightning",
        "knmi_stations",
        "travel_au",
    }


@pytest.mark.asyncio
async def test_every_source_passes_when_nothing_changed() -> None:
    results = await run()
    # MetService's feed was empty the day it was recorded: a valid answer, not yet a proof that its items are read.
    # FIRMS needs no key: its static file is read like any other source (the weekly workflow has none).
    # CANDHIS needs a key that the weekly workflow has not: nothing is asked, and that never fails the run.
    assert {k for k, v in results.items() if v.outcome != "ok"} == {
        "metservice_cap",
        "candhis_tr",
        "knmi_warnings",
        "meteofrance_lightning",
        "knmi_stations",
    }
    assert results["knmi_warnings"].outcome == "skipped" and "VIGIE_KNMI_API_KEY" in results["knmi_warnings"].detail
    assert results["knmi_stations"].outcome == "skipped" and "VIGIE_KNMI_API_KEY" in results["knmi_stations"].detail
    assert results["metservice_cap"].outcome == "empty"
    assert results["candhis_tr"].outcome == "skipped" and "VIGIE_CANDHIS_API_KEY" in results["candhis_tr"].detail
    assert results["meteofrance_lightning"].outcome == "skipped" and "VIGIE_METEOFRANCE_API_KEY" in results["meteofrance_lightning"].detail
    assert results["nasa_firms"].outcome == "ok"
    assert results["ecmwf_opendata"].outcome == "ok" and "the five fields" in results["ecmwf_opendata"].detail
    assert tool.exit_code(list(results.values())) == 0


@pytest.mark.asyncio
async def test_candhis_is_read_with_its_key_and_a_changed_format_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_CANDHIS_API_KEY", CANDHIS_KEY)
    seen: list[httpx.Request] = []

    def recorded(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, content=(CANDHIS_FIXTURES / "list-type2-2026-11-09.json").read_bytes())

    ok = (await run({"candhis.cerema.fr": recorded}, only=["candhis_tr"]))["candhis_tr"]
    assert ok.outcome == "ok" and ok.detail.startswith("28 buoys") and CANDHIS_KEY not in ok.detail
    assert len(seen) == 1 and seen[0].headers["Authorization"] == CANDHIS_KEY and seen[0].url.params["type"] == "2"
    renamed = {"success": True, "message": "x", "entete": ["Station", "When", "Hs"], "results": []}
    broken = (await run({"candhis.cerema.fr": lambda r: httpx.Response(200, json=renamed)}, only=["candhis_tr"]))["candhis_tr"]
    assert broken.outcome == "FAIL"
    refused = (await run({"candhis.cerema.fr": lambda r: httpx.Response(401, json={"success": False})}, only=["candhis_tr"]))["candhis_tr"]
    assert refused.outcome == "FAIL" and "401" in refused.detail and CANDHIS_KEY not in refused.detail
    busy = (await run({"candhis.cerema.fr": lambda r: httpx.Response(429, json={"success": False})}, only=["candhis_tr"]))["candhis_tr"]
    assert busy.outcome == "unreachable"  # the quota of the day is reached: nothing to say about the format


@pytest.mark.asyncio
async def test_knmi_is_read_with_its_key_and_a_snapshot_without_heartbeat_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    """The listings and the download addresses are SYNTHETIC (see tests/test_knmi.py); the snapshots are KNMI's, their time moved."""
    monkeypatch.setenv("VIGIE_KNMI_API_KEY", CANDHIS_KEY)  # a made-up key of the same shape
    snapshot = json.loads((KNMI_FIXTURES / "public_warnings_2026-11-29T234246359987Z.json").read_text(encoding="utf-8"))
    maritime = json.loads((KNMI_FIXTURES / "warnings_2026-11-30T111921301444Z.json").read_text(encoding="utf-8"))
    seen: list[httpx.Request] = []

    def platform(generated: str, maritime_generated: str) -> Callable[[httpx.Request], httpx.Response]:
        def answer(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if request.url.host == "download.knmi.example" and request.url.path == "/m.json":
                return httpx.Response(200, json={**maritime, "metadata": {**maritime["metadata"], "generated": maritime_generated}})
            if request.url.host == "download.knmi.example":
                return httpx.Response(200, json={**snapshot, "metadata": {**snapshot["metadata"], "generated_at": generated}})
            at_sea = "/maritime-warnings/" in request.url.path
            if request.url.path.endswith("/url"):
                return httpx.Response(200, json={"temporaryDownloadUrl": f"https://download.knmi.example/{'m' if at_sea else 'x'}.json"})
            name = "warnings_2026-11-30T111921301444Z.json" if at_sea else "public_warnings_2026-11-29T234246359987Z.json"
            return httpx.Response(200, json={"files": [{"filename": name}]})

        return answer

    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    hosts = ("api.dataplatform.knmi.nl", "download.knmi.example")
    ok = (await run({host: platform(now, now) for host in hosts}, only=["knmi_warnings"]))["knmi_warnings"]
    assert ok.outcome == "ok" and ok.detail.startswith("10 warnings in force") and "4 of the North Sea" in ok.detail
    assert CANDHIS_KEY not in ok.detail
    assert [r.headers.get("Authorization") for r in seen] == [CANDHIS_KEY, CANDHIS_KEY, None, CANDHIS_KEY, CANDHIS_KEY, None]
    old = (await run({host: platform("2026-11-01T05:30:00Z", now) for host in hosts}, only=["knmi_warnings"]))["knmi_warnings"]
    assert old.outcome == "FAIL" and "no heartbeat" in old.detail and "public_warnings" in old.detail
    old_sea = (await run({host: platform(now, "2026-11-01T08:30:00Z") for host in hosts}, only=["knmi_warnings"]))["knmi_warnings"]
    assert old_sea.outcome == "FAIL" and "no heartbeat" in old_sea.detail and "(warnings_" in old_sea.detail
    refused = (await run({"api.dataplatform.knmi.nl": lambda r: httpx.Response(403)}, only=["knmi_warnings"]))["knmi_warnings"]
    assert refused.outcome == "FAIL" and "403" in refused.detail and CANDHIS_KEY not in refused.detail


@pytest.mark.asyncio
async def test_meteofrance_lightning_reads_one_hour_with_its_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_METEOFRANCE_API_KEY", METEOFRANCE_KEY)
    host = "public-api.meteofrance.fr"
    server = LightningWcs()
    ok = (await run({host: server}, only=["meteofrance_lightning"]))["meteofrance_lightning"]
    assert ok.outcome == "ok" and "41x61 points" in ok.detail and METEOFRANCE_KEY not in ok.detail
    assert len(server.asked) == 1  # the newest run answers: one hour, one request
    late = LightningWcs()
    late.missing_runs = {r for r, _ in server.asked}  # the newest run is not out yet: the one before is read
    ok = (await run({host: late}, only=["meteofrance_lightning"]))["meteofrance_lightning"]
    assert ok.outcome == "ok" and len(late.asked) == 2
    refused = (await run({host: lambda r: httpx.Response(401, json={})}, only=["meteofrance_lightning"]))["meteofrance_lightning"]
    assert refused.outcome == "FAIL" and "401" in refused.detail and METEOFRANCE_KEY not in refused.detail


@pytest.mark.asyncio
async def test_a_valid_empty_answer_is_not_a_failure() -> None:
    results = await run(
        {
            "www.gdacs.org": lambda r: httpx.Response(204),  # GDACS: no event matches
            "api.weather.gov": lambda r: httpx.Response(200, json={"features": []}),
            "earthquake.usgs.gov": lambda r: httpx.Response(200, json={"features": []}),
        }
    )
    assert results["gdacs_global"].outcome == "empty" and "204" in results["gdacs_global"].detail
    assert results["noaa_nws"].outcome == "empty"
    assert results["usgs_eq"].outcome == "empty"
    assert tool.exit_code(list(results.values())) == 0


@pytest.mark.asyncio
async def test_an_answer_the_parser_drops_entirely_is_a_failure() -> None:
    renamed = {"features": [{"id": "x", "properties": {"magnitude": 5.1}, "geometry": {"coordinates": [1, 2, 3]}}]}
    results = await run({"earthquake.usgs.gov": lambda r: httpx.Response(200, json=renamed)})
    assert results["usgs_eq"].outcome == "FAIL" and "none understood" in results["usgs_eq"].detail
    assert tool.exit_code(list(results.values())) == 1


@pytest.mark.asyncio
async def test_a_changed_format_is_a_failure_for_each_kind_of_source() -> None:
    results = await run(
        {
            "www.gdacs.org": lambda r: httpx.Response(200, json={"features": [{"properties": {"type": "TC"}, "geometry": {}}]}),
            "api.weather.gov": lambda r: httpx.Response(200, json={"features": [{"properties": {"headline": "x"}}]}),
            "volcanoes.usgs.gov": lambda r: httpx.Response(200, json=[{"name": "x", "level": "RED"}]),
            "services.swpc.noaa.gov": lambda r: httpx.Response(200, json=[{"planetary_k": 2}]),
            "api.open-meteo.com": lambda r: httpx.Response(200, json={"current": {"temp": 3}}),
            "marine-api.open-meteo.com": lambda r: httpx.Response(200, json={"current": {}}),
            "ensemble-api.open-meteo.com": lambda r: httpx.Response(200, json={"hourly": {}}),
            "flood-api.open-meteo.com": lambda r: httpx.Response(200, json={"daily": {}}),
            "air-quality-api.open-meteo.com": lambda r: httpx.Response(200, json={"current": {}}),
            "api.rainviewer.com": lambda r: httpx.Response(200, json={"host": "h", "radar": {"nowcast": [{"time": 1, "path": "/p"}]}}),
            "feeds.meteoalarm.org": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>"),
            "opendata.dwd.de": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>"),
            "api.weather.gc.ca": lambda r: httpx.Response(200, json={"error": "maintenance"}),
            "alerts.metservice.com": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>"),
            "www.vigicrues.gouv.fr": lambda r: httpx.Response(200, json={"error": "maintenance"}),
            "api.vigieau.gouv.fr": lambda r: httpx.Response(200, json={"unexpected": "format"}),
            "aws.slf.ch": lambda r: httpx.Response(200, json={"unexpected": "format"}),
            "static.avalanche.report": lambda r: httpx.Response(200, json={"unexpected": "format"}),
            "api01.nve.no": nve_host(lambda r: httpx.Response(200, json={"unexpected": "format"})),
            "www.tsunami.gov": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>"),
            "www.nhc.noaa.gov": lambda r: httpx.Response(200, json={"error": "maintenance"}),
            "www.metoc.navy.mil": lambda r: httpx.Response(200, text="<html><body>maintenance</body></html>"),
            "services.data.shom.fr": lambda r: httpx.Response(200, json={"error": "maintenance"}),
            **station_samples.broken_hosts(),
        }
    )
    failed = {name for name, r in results.items() if r.outcome == "FAIL"}
    assert failed == station_samples.BROKEN | {
        "tsunami_warning_centers",
        "nhc_storms",
        "jtwc_storms",
        "gdacs_global",
        "noaa_nws",
        "usgs_volcano_gvp",
        "noaa_swpc",
        "noaa_swpc_ovation",
        "noaa_swpc_kp_forecast",
        "noaa_swpc_solar_wind",
        "noaa_swpc_alerts",
        "open_meteo_hd",
        "open_meteo_marine",
        "open_meteo_eclipse_clouds",
        "open_meteo_surf",
        "shom_refmar",
        "open_meteo_flood",
        "open_meteo_aqi",
        "rainviewer_radar",
        "meteoalarm_atom",
        "meteoalarm_cap",
        "dwd_cap",
        "dwd_rain_forecast",
        "eccc_alerts",
        "metservice_cap",
        "vigicrues_flow",
        "vigieau",
        "slf_avalanche",
        "euregio_avalanche",
        "nve_avalanche",
    }


@pytest.mark.asyncio
async def test_the_hurricane_center_with_a_storm_must_give_its_cone() -> None:
    results = await run(only=["nhc_storms"])
    assert results["nhc_storms"].outcome == "ok" and "Isaias (al092026)" in results["nhc_storms"].detail


@pytest.mark.asyncio
async def test_the_hurricane_center_with_no_storm_is_a_valid_empty_answer() -> None:
    results = await run({"www.nhc.noaa.gov": nhc_host(status=storm_samples.nhc_fixture("CurrentStorms_empty.json"))}, only=["nhc_storms"])
    assert results["nhc_storms"].outcome == "empty" and "no active storm" in results["nhc_storms"].detail
    assert tool.exit_code(list(results.values())) == 0


@pytest.mark.asyncio
async def test_the_hurricane_center_fails_when_a_storm_has_no_bundle_or_no_cone_or_the_file_changed() -> None:
    no_bundle = await run({"www.nhc.noaa.gov": nhc_host(bundle=404)}, only=["nhc_storms"])
    assert no_bundle["nhc_storms"].outcome == "FAIL" and "Isaias: its forecast bundle could not be read" in no_bundle["nhc_storms"].detail
    renamed_layers = await run({"www.nhc.noaa.gov": nhc_host(bundle=storm_samples.nhc_fixture("cp012026_5day_064.zip").replace(b"5day_pgn", b"5day_xxx"))}, only=["nhc_storms"])
    assert renamed_layers["nhc_storms"].outcome == "FAIL"
    not_the_file = await run({"www.nhc.noaa.gov": nhc_host(status=b'{"storms": []}')}, only=["nhc_storms"])
    assert not_the_file["nhc_storms"].outcome == "FAIL" and "CurrentStorms" in not_the_file["nhc_storms"].detail
    garbled = await run({"www.nhc.noaa.gov": nhc_host(status=b"<html>maintenance</html>")}, only=["nhc_storms"])
    assert garbled["nhc_storms"].outcome == "FAIL"
    busy = await run({"www.nhc.noaa.gov": lambda r: httpx.Response(503)}, only=["nhc_storms"])
    assert busy["nhc_storms"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_the_typhoon_warning_center_with_storms_must_give_their_forecast_positions() -> None:
    results = await run(only=["jtwc_storms"])
    assert results["jtwc_storms"].outcome == "ok" and "In-fa (30W)" in results["jtwc_storms"].detail and "Arnab (02B)" in results["jtwc_storms"].detail


@pytest.mark.asyncio
async def test_the_typhoon_warning_center_with_no_storm_is_a_valid_empty_answer() -> None:
    results = await run({"www.metoc.navy.mil": jtwc_host(feed=(JTWC_FIXTURES / "jtwc_2026-12-01_no_storm.rss").read_bytes())}, only=["jtwc_storms"])
    assert results["jtwc_storms"].outcome == "empty" and "no active storm" in results["jtwc_storms"].detail
    assert tool.exit_code(list(results.values())) == 0


@pytest.mark.asyncio
async def test_the_typhoon_warning_center_fails_when_a_text_is_not_there_or_the_feed_changed() -> None:
    no_text = await run({"www.metoc.navy.mil": jtwc_host(texts=False)}, only=["jtwc_storms"])
    assert no_text["jtwc_storms"].outcome == "FAIL" and "Super Typhoon 30W (In-fa): its warning text could not be read" in no_text["jtwc_storms"].detail
    no_link = await run({"www.metoc.navy.mil": jtwc_host(feed=(JTWC_FIXTURES / "jtwc_2026-10-28_nwpac_nio.rss").read_bytes().replace(b"TC Warning Text", b"Warning"))}, only=["jtwc_storms"])
    assert no_link["jtwc_storms"].outcome == "FAIL" and "2 storms of the feed could not be read" in no_link["jtwc_storms"].detail  # not a quiet day
    garbled = await run({"www.metoc.navy.mil": jtwc_host(feed=b"<html>maintenance</html>")}, only=["jtwc_storms"])
    assert garbled["jtwc_storms"].outcome == "FAIL"
    busy = await run({"www.metoc.navy.mil": lambda r: httpx.Response(503)}, only=["jtwc_storms"])
    assert busy["jtwc_storms"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_the_tsunami_centres_pass_with_a_quiet_list_and_read_the_cap_of_the_newest_bulletin() -> None:
    results = await run(only=["tsunami_warning_centers"])
    assert results["tsunami_warning_centers"].outcome == "ok"
    assert results["tsunami_warning_centers"].detail.startswith("40 bulletins listed, the CAP of the newest (PAAQ WEAK53) read")


@pytest.mark.asyncio
async def test_the_tsunami_centres_pass_with_an_event_in_force_and_name_it(sim_clock: SimClock) -> None:
    sim_clock.EPOCH = storm_samples.at("2026-10-09", "18:55")
    sim_clock.now = 0.0
    results = await run({"www.tsunami.gov": TsunamiServer(sim_clock)}, only=["tsunami_warning_centers"])
    assert results["tsunami_warning_centers"].outcome == "ok"
    assert "1 event(s) in force: PHEB 26282000 (ORANGE)" in results["tsunami_warning_centers"].detail


@pytest.mark.asyncio
async def test_the_tsunami_centres_fail_on_a_list_or_a_message_they_cannot_read() -> None:
    changed = storm_samples.tsunami_fixture("previous.js").replace(b"'TWCID'", b"'CENTRE'")
    unreadable_list = await run({"www.tsunami.gov": lambda r: httpx.Response(200, content=changed)}, only=["tsunami_warning_centers"])
    assert unreadable_list["tsunami_warning_centers"].outcome == "FAIL"
    empty_list = await run({"www.tsunami.gov": lambda r: httpx.Response(200, text="var prevEvents = {'event' : []};")}, only=["tsunami_warning_centers"])
    assert empty_list["tsunami_warning_centers"].outcome == "FAIL" and "none that could be read" in empty_list["tsunami_warning_centers"].detail

    def html_messages(request: httpx.Request) -> httpx.Response:
        if request.url.path == storm_samples.TSUNAMI_LISTING_PATH:
            return httpx.Response(200, content=storm_samples.tsunami_fixture("previous.js"))
        return httpx.Response(200, text="<html><body>maintenance</body></html>")

    not_cap = await run({"www.tsunami.gov": html_messages}, only=["tsunami_warning_centers"])
    assert not_cap["tsunami_warning_centers"].outcome == "FAIL"
    busy = await run({"www.tsunami.gov": lambda r: httpx.Response(429)}, only=["tsunami_warning_centers"])
    assert busy["tsunami_warning_centers"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_met_norway_without_cache_headers_is_a_failure() -> None:
    """The terms make us use Expires and Last-Modified: an answer without them needs a change of the collector."""
    results = await run({"api.met.no": lambda r: httpx.Response(200, json=metno_of_now())})
    assert results["met_norway_fallback"].outcome == "FAIL"
    assert "Expires" in results["met_norway_fallback"].detail


@pytest.mark.asyncio
async def test_a_removed_endpoint_fails_but_a_busy_provider_is_only_reported() -> None:
    results = await run(
        {
            "www.gdacs.org": lambda r: httpx.Response(400, text="Eventtype is required."),  # what GDACS once answered
            "api.open-meteo.com": lambda r: httpx.Response(429),
            "api.met.no": lambda r: httpx.Response(503),
            "api.weather.gov": lambda r: httpx.Response(403),
            "api.rainviewer.com": lambda r: (_ for _ in ()).throw(httpx.ConnectError("no route", request=r)),
        }
    )
    assert results["gdacs_global"].outcome == "FAIL" and "HTTP 400" in results["gdacs_global"].detail
    for source in ("open_meteo_hd", "met_norway_fallback", "noaa_nws", "rainviewer_radar"):
        assert results[source].outcome == "unreachable", source
    assert tool.exit_code(list(results.values())) == 1  # because of GDACS only
    only_busy = [r for r in results.values() if r.outcome == "unreachable"]
    assert tool.exit_code(only_busy) == 0
    assert tool.exit_code(only_busy, strict=True) == 1


@pytest.mark.asyncio
async def test_only_runs_the_chosen_sources() -> None:
    results = await run(only=["usgs_eq", "noaa_swpc"])
    assert set(results) == {"usgs_eq", "noaa_swpc"}


def test_the_table_is_markdown() -> None:
    table = tool.render([tool.Result("usgs_eq", "ok", "25 of 25 events parsed")])
    assert table.splitlines()[0] == "| Source | Outcome | Detail |"
    assert "| `usgs_eq` | ok | 25 of 25 events parsed |" in table


EMPTY_FEED = (FIXTURES / "atom_empty.xml").read_bytes()


@pytest.mark.asyncio
async def test_a_meteoalarm_feed_with_no_warning_is_not_a_failure() -> None:
    results = await run({"feeds.meteoalarm.org": lambda r: httpx.Response(200, content=EMPTY_FEED)})
    assert results["meteoalarm_atom"].outcome == "empty"
    assert results["meteoalarm_cap"].outcome == "empty"
    assert tool.exit_code(list(results.values())) == 0


@pytest.mark.asyncio
async def test_a_level_or_phenomenon_the_tables_do_not_know_is_a_failure() -> None:
    """A new awareness word must make the weekly run red, so that the tables of the collector are extended."""
    feed = (FIXTURES / "atom_france.xml").read_text(encoding="utf-8").replace("Yellow Flooding Warning", "Mauve Tsunamis Warning")
    results = await run({"feeds.meteoalarm.org": lambda r: httpx.Response(200, content=feed.encode())})
    assert results["meteoalarm_atom"].outcome == "FAIL"
    assert "Mauve" in results["meteoalarm_atom"].detail and "Tsunamis" in results["meteoalarm_atom"].detail


@pytest.mark.asyncio
async def test_a_french_code_without_a_shape_is_a_failure() -> None:
    feed = (FIXTURES / "atom_france.xml").read_text(encoding="utf-8").replace("<value>FR252</value>", "<value>FR999</value>")
    assert feed != (FIXTURES / "atom_france.xml").read_text(encoding="utf-8"), "the fixture no longer has FR252"
    results = await run({"feeds.meteoalarm.org": lambda r: httpx.Response(200, content=feed.encode())})
    assert results["meteoalarm_atom"].outcome == "FAIL"
    assert "FR999" in results["meteoalarm_atom"].detail


@pytest.mark.asyncio
async def test_a_missing_french_cap_document_is_a_failure_but_not_a_server_error() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/api/v1/warnings/"):
            return httpx.Response(404)
        return meteoalarm_answer(request)

    results = await run({"feeds.meteoalarm.org": answer})
    assert results["meteoalarm_atom"].outcome == "ok"
    assert results["meteoalarm_cap"].outcome == "FAIL" and "HTTP 404" in results["meteoalarm_cap"].detail

    def busy(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/api/v1/warnings/"):
            return httpx.Response(503)
        return meteoalarm_answer(request)

    results = await run({"feeds.meteoalarm.org": busy})
    assert results["meteoalarm_cap"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_the_french_feed_is_asked_once_for_both_meteoalarm_checks() -> None:
    paths: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        return meteoalarm_answer(request)

    await run({"feeds.meteoalarm.org": answer}, only=["meteoalarm_atom", "meteoalarm_cap"])
    assert len([p for p in paths if p.startswith("/feeds/")]) == 1
    assert len([p for p in paths if p.startswith("/api/v1/warnings/")]) == 1


# ---------------------------------------------------------------- the national services


@pytest.mark.asyncio
async def test_the_national_checks_describe_what_they_read() -> None:
    results = await run(only=["dwd_cap", "eccc_alerts", "vigicrues_flow"])
    assert results["dwd_cap"].detail == "7 areas of 4 documents read, all with a polygon"
    assert results["eccc_alerts"].detail == "36 of 36 alerts read, all with a polygon"
    assert results["vigicrues_flow"].detail == "209 of 341 sections above green (187 yellow, 22 orange)"


def geosphere_host(thunderstorms: Optional[dict[str, Any]] = None, wtype: int = 7) -> Callable[[httpx.Request], httpx.Response]:
    """GeoSphere's Warn API as recorded on 2026-11-30 (tests/fixtures/geosphere); ``wtype`` changes the type of the warning."""

    def answer(request: httpx.Request) -> httpx.Response:
        name = request.url.path.rsplit("/", 1)[-1]
        if name == "getWarnstatus":
            status = json.loads((GEOSPHERE_FIXTURES / "warnstatus-2026-11-30.json").read_text(encoding="utf-8"))
            status["features"][0]["properties"]["wtype"] = wtype
            return httpx.Response(200, json=status)
        if name == "getGewitterAuto":
            return httpx.Response(200, json=thunderstorms or {"type": "FeatureCollection", "features": []})
        if name in ("getWarningsForCoords", "getRTConfig"):
            prefix = "coords" if name == "getWarningsForCoords" else "rtconfig"
            return httpx.Response(200, content=(GEOSPHERE_FIXTURES / f"{prefix}-{request.url.params['lang']}-2026-11-30.json").read_bytes())
        return httpx.Response(404)

    return answer


def national_run(host: str, answer: Callable[[httpx.Request], httpx.Response], source: str) -> Any:
    return run({host: answer}, only=[source])


@pytest.mark.asyncio
async def test_dwd_a_quiet_status_is_empty_and_an_unknown_word_is_a_failure() -> None:
    empty = national.national_fixture("dwd", "difference_district_mul.zip")
    quiet = await national_run("opendata.dwd.de", lambda r: httpx.Response(200, content=empty), "dwd_cap")
    assert quiet["dwd_cap"].outcome == "empty"

    for content, word in ((archive(cap_document(severity="Catastrophic")), "Catastrophic"), (archive(cap_document(ii="777")), "777")):
        results = await national_run("opendata.dwd.de", lambda r, c=content: httpx.Response(200, content=c), "dwd_cap")
        assert results["dwd_cap"].outcome == "FAIL" and word in results["dwd_cap"].detail


@pytest.mark.asyncio
async def test_dwd_an_area_without_a_polygon_is_a_failure() -> None:
    content = archive(cap_document(areas=[{"name": "Ohne Form", "cell": "811000005", "polygons": []}]))
    results = await national_run("opendata.dwd.de", lambda r: httpx.Response(200, content=content), "dwd_cap")
    assert results["dwd_cap"].outcome == "FAIL" and "without a polygon" in results["dwd_cap"].detail


@pytest.mark.asyncio
async def test_dwd_a_busy_server_is_only_reported() -> None:
    results = await national_run("opendata.dwd.de", lambda r: httpx.Response(503), "dwd_cap")
    assert results["dwd_cap"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_eccc_no_alert_is_empty_and_an_unknown_colour_or_status_is_a_failure() -> None:
    quiet = await national_run("api.weather.gc.ca", lambda r: httpx.Response(200, json={"features": []}), "eccc_alerts")
    assert quiet["eccc_alerts"].outcome == "empty"

    def changed(**properties: str) -> Callable[[httpx.Request], httpx.Response]:
        payload = json.loads(national.national_fixture("eccc", "weather_alerts_items.json"))
        payload["features"][0]["properties"].update(properties)
        return lambda r: httpx.Response(200, json=payload)

    violet = await national_run("api.weather.gc.ca", changed(risk_colour_en="violet"), "eccc_alerts")
    assert violet["eccc_alerts"].outcome == "FAIL" and "violet" in violet["eccc_alerts"].detail
    upgraded = await national_run("api.weather.gc.ca", changed(status_en="upgraded"), "eccc_alerts")
    assert upgraded["eccc_alerts"].outcome == "FAIL" and "upgraded" in upgraded["eccc_alerts"].detail
    statement = await national_run("api.weather.gc.ca", changed(alert_type="statement", risk_colour_en="grey"), "eccc_alerts")
    assert statement["eccc_alerts"].outcome == "ok"  # a statement has none of the three colours: not a failure

    # REAL: GeoMet keeps listing an alert for a while after it ended, with status_en "ended" (seen live on 2026-10-20). Not a failure.
    payload = json.loads(national.national_fixture("eccc", "weather_alerts_items.json"))
    payload["features"].append(json.loads(national.national_fixture("eccc", "ended_item.json")))
    ended = await national_run("api.weather.gc.ca", lambda r: httpx.Response(200, json=payload), "eccc_alerts")
    assert ended["eccc_alerts"].outcome == "ok" and ended["eccc_alerts"].detail == "36 of 37 alerts read, all with a polygon"


@pytest.mark.asyncio
async def test_eccc_a_removed_endpoint_is_a_failure() -> None:
    results = await national_run("api.weather.gc.ca", lambda r: httpx.Response(404), "eccc_alerts")
    assert results["eccc_alerts"].outcome == "FAIL" and "HTTP 404" in results["eccc_alerts"].detail


@pytest.mark.asyncio
async def test_geosphere_a_warning_is_read_whole_and_a_new_type_or_name_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    ok = (await national_run("warnungen.zamg.at", geosphere_host(), "geosphere_warnings"))["geosphere_warnings"]
    assert ok.outcome == "ok" and ok.detail.startswith("1 warnings read with their outline and words")
    quiet = {"type": "FeatureCollection", "features": []}
    empty = (await national_run("warnungen.zamg.at", geosphere_host(quiet, wtype=8), "geosphere_warnings"))["geosphere_warnings"]
    assert empty.outcome == "FAIL" and "8/1" in empty.detail  # a type the specification does not list
    monkeypatch.setitem(tool.GEOSPHERE_EVENT_NAMES, 7, {"de": "Kälte", "en": "Cold"})
    renamed = (await national_run("warnungen.zamg.at", geosphere_host(), "geosphere_warnings"))["geosphere_warnings"]
    assert renamed.outcome == "FAIL" and "names of the types" in renamed.detail


@pytest.mark.asyncio
async def test_metservice_a_readable_item_is_ok_and_an_unreadable_one_fails() -> None:
    """The item and the document are SYNTHETIC (tests/test_metservice.py): MetService had no warning the day it was recorded."""
    address = BASE + "wellington.cap"

    def serve(feed: bytes, documents: dict[str, bytes]) -> Callable[[httpx.Request], httpx.Response]:
        def answer(request: httpx.Request) -> httpx.Response:
            content = feed if str(request.url).endswith("/cap/rss") else documents.get(str(request.url))
            return httpx.Response(404) if content is None else httpx.Response(200, content=content)

        return answer

    ok = await national_run("alerts.metservice.com", serve(synthetic_feed(address), {address: synthetic_cap("w")}), "metservice_cap")
    assert ok["metservice_cap"].outcome == "ok" and "1 warnings from 1 items" in ok["metservice_cap"].detail
    broken = await national_run("alerts.metservice.com", serve(synthetic_feed(address), {address: b"<html/>"}), "metservice_cap")
    assert broken["metservice_cap"].outcome == "FAIL" and "1 of 1 items" in broken["metservice_cap"].detail
    levelless = synthetic_cap("w", headline="Heavy Rain Warning", colour=None)  # neither a ColourCode nor a colour word
    unknown = await national_run("alerts.metservice.com", serve(synthetic_feed(address), {address: levelless}), "metservice_cap")
    assert unknown["metservice_cap"].outcome == "FAIL" and "derive_level" in unknown["metservice_cap"].detail
    # What the guide says is always there: the ColourCode (here missing, the headline still gives a level), a listed event word, a polygon.
    for document, expected in (
        (synthetic_cap("w", colour=None), "no ColourCode"),
        (synthetic_cap("w", event="Heavy Rain Warning"), "event words the guide does not list"),
        (synthetic_cap("w", polygon=None), "1 warnings without a polygon"),
    ):
        outcome = await national_run("alerts.metservice.com", serve(synthetic_feed(address), {address: document}), "metservice_cap")
        assert outcome["metservice_cap"].outcome == "FAIL" and expected in outcome["metservice_cap"].detail


@pytest.mark.asyncio
async def test_vigicrues_a_calm_day_is_empty_a_short_flow_or_an_unreadable_section_is_a_failure() -> None:
    calm = json.loads(full_vigicrues_flow())
    for feature in calm["features"]:
        feature["properties"]["NivInfViCr"] = 1
    quiet = await national_run("www.vigicrues.gouv.fr", vigicrues_host(json.dumps(calm).encode()), "vigicrues_flow")
    assert quiet["vigicrues_flow"].outcome == "empty" and "all 341 sections are green" in quiet["vigicrues_flow"].detail

    short = await national_run(
        "www.vigicrues.gouv.fr",
        vigicrues_host(national.national_fixture("vigicrues", "InfoVigiCru_subset.geojson")),
        "vigicrues_flow",
    )
    assert short["vigicrues_flow"].outcome == "FAIL" and "only 31 sections" in short["vigicrues_flow"].detail

    broken = json.loads(full_vigicrues_flow())
    broken["features"][0]["geometry"] = None
    unreadable = await national_run("www.vigicrues.gouv.fr", vigicrues_host(json.dumps(broken).encode()), "vigicrues_flow")
    assert unreadable["vigicrues_flow"].outcome == "FAIL" and "could not be read" in unreadable["vigicrues_flow"].detail

    # On a calm day too, when no warning would show it.
    renamed = json.loads(json.dumps(calm).replace('"lbentcru"', '"libelle"'))
    nameless = await national_run("www.vigicrues.gouv.fr", vigicrues_host(json.dumps(renamed).encode()), "vigicrues_flow")
    assert nameless["vigicrues_flow"].outcome == "FAIL" and "341 of 341 sections have no name" in nameless["vigicrues_flow"].detail


@pytest.mark.asyncio
async def test_vigicrues_the_publication_image_must_still_follow_the_flow() -> None:
    """The collector reads the 2.2 MB flow only when this image changed: the weekly run tells the day it stops being a signal."""
    flow = full_vigicrues_flow()
    kept = await national_run("www.vigicrues.gouv.fr", vigicrues_host(flow), "vigicrues_flow")
    assert kept["vigicrues_flow"].outcome == "ok"  # 21 seconds after the flow, as recorded

    for label, host, expected in (
        ("gone", vigicrues_host(flow, image_status=404), "HTTP 404"),
        ("no validator", vigicrues_host(flow, image={"Last-Modified": "Tue, 20 Oct 2026 07:55:36 GMT"}), "no Last-Modified or no ETag"),
        ("not a date", vigicrues_host(flow, image={"Last-Modified": "yesterday", "ETag": '"x"'}), "not a date"),
        (
            "a day late",
            vigicrues_host(flow, image={"Last-Modified": "Wed, 21 Oct 2026 07:55:36 GMT", "ETag": '"x"'}),
            "+1440 minutes",
        ),
        (
            "long before",
            vigicrues_host(flow, image={"Last-Modified": "Tue, 20 Oct 2026 07:00:00 GMT", "ETag": '"x"'}),
            "-55 minutes",
        ),
    ):
        result = await national_run("www.vigicrues.gouv.fr", host, "vigicrues_flow")
        assert result["vigicrues_flow"].outcome == "FAIL" and expected in result["vigicrues_flow"].detail, label
        assert "every hour" in result["vigicrues_flow"].detail, label


# ---------------------------------------------------------------- the WMO registry and its services


@pytest.fixture(autouse=True)
def _no_pause_between_wmo_services(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "WMO_SAMPLE_PAUSE_S", 0.0)


@pytest.mark.asyncio
async def test_the_wmo_registry_passes_and_says_what_the_snapshot_does_not_know() -> None:
    results = await run(only=["wmo_swic_registry"])
    assert results["wmo_swic_registry"].outcome == "ok"
    assert results["wmo_swic_registry"].detail.startswith("140 services (0 the bundled snapshot does not know, 0 it knows that are gone)")
    newcomer = {"sourceId": "zz-new-en", "authorityCountry": "ES", "capAlertFeed": "https://example.org/rss.xml", "byLanguage": [{"name": "New"}]}
    changed = await run(swic_samples.wmo_hosts(registry=swic_samples.registry_json(extra=[newcomer])), only=["wmo_swic_registry"])
    assert changed["wmo_swic_registry"].outcome == "ok" and "1 the bundled snapshot does not know" in changed["wmo_swic_registry"].detail
    assert "zz-new-en" in changed["wmo_swic_registry"].detail


@pytest.mark.asyncio
async def test_the_wmo_registry_fails_when_it_is_truncated_or_a_verified_service_moved_or_a_country_has_no_border() -> None:
    few = await run(swic_samples.wmo_hosts(registry=swic_samples.registry_json(drop={s.source_id for s in swic_samples.bundled()[20:]})), only=["wmo_swic_registry"])
    assert few["wmo_swic_registry"].outcome == "FAIL" and "truncated" in few["wmo_swic_registry"].detail
    moved = await run(
        swic_samples.wmo_hosts(registry=swic_samples.registry_json(change={"mx-smn-es": {"capAlertFeed": "https://example.org/new.xml"}})),
        only=["wmo_swic_registry"],
    )
    assert moved["wmo_swic_registry"].outcome == "FAIL" and "mx-smn-es" in moved["wmo_swic_registry"].detail
    # Bonaire is the one place of the registry's countries that Natural Earth draws inside another country: it has no border of its own.
    bonaire = {"sourceId": "bq-met-en", "authorityCountry": "BQ", "capAlertFeed": "https://example.org/bq.xml", "byLanguage": [{"name": "Meteo Bonaire"}]}
    no_border = await run(swic_samples.wmo_hosts(registry=swic_samples.registry_json(extra=[bonaire])), only=["wmo_swic_registry"])
    assert no_border["wmo_swic_registry"].outcome == "FAIL" and "BQ" in no_border["wmo_swic_registry"].detail
    assert "--countries-only" in no_border["wmo_swic_registry"].detail
    not_a_registry = await run({"severeweather.wmo.int": lambda r: httpx.Response(200, json={"error": "maintenance"})}, only=["wmo_swic_registry"])
    assert not_a_registry["wmo_swic_registry"].outcome == "FAIL"
    busy = await run({"severeweather.wmo.int": lambda r: httpx.Response(503)}, only=["wmo_swic_registry"])
    assert busy["wmo_swic_registry"].outcome == "unreachable"


@pytest.mark.asyncio
async def test_the_verified_wmo_services_and_the_sample_are_read(sim_clock: SimClock) -> None:
    sim_clock.advance(swic_samples.at(swic_samples.RECORDED_AT))
    results = await run(only=["wmo_swic"])
    result = results["wmo_swic"]
    assert result.outcome == "ok", result.detail
    for sid in ("ar-smn-es", "bb-dem-xx", "dz-onm-fr", "es-aemet-es", "jm-jms-en", "mx-smn-es", "ph-pagasa-en", "ru-roshydromet-en", "in-ndma-xx"):
        assert sid in result.detail, sid
    assert "Minor" in result.detail  # the Philippines' tropical cyclone signal: a level word in no table, said, not a failure


@pytest.mark.asyncio
async def test_a_wmo_service_fails_when_its_licence_line_is_gone_or_nothing_it_lists_is_cap(sim_clock: SimClock) -> None:
    sim_clock.advance(swic_samples.at(swic_samples.RECORDED_AT))
    url = swic_samples.index_url("index_ar_smn.xml")
    server = swic_samples.FixtureServer(*swic_samples.MANIFEST["indexes"])
    server.bodies[url] = server.bodies[url].replace(b"CC BY 4.0", b"All rights reserved")
    no_licence = await run(swic_samples.wmo_hosts(server), only=["wmo_swic"])
    assert no_licence["wmo_swic"].outcome == "FAIL" and "ar-smn-es" in no_licence["wmo_swic"].detail and "licence line" in no_licence["wmo_swic"].detail
    broken = swic_samples.FixtureServer(*swic_samples.MANIFEST["indexes"])
    for document in broken.documents:
        if "conagua" in document:
            broken.documents[document] = b"<html><body>maintenance</body></html>"
    not_cap = await run(swic_samples.wmo_hosts(broken), only=["wmo_swic"])
    assert not_cap["wmo_swic"].outcome == "FAIL" and "mx-smn-es" in not_cap["wmo_swic"].detail
    assert tool.exit_code(list(not_cap.values())) == 1


@pytest.mark.asyncio
async def test_wmo_services_that_do_not_answer_are_reported_not_failed() -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("simulated", request=request)

    hosts = {host: down for host in swic_samples.wmo_hosts()}
    results = await run(hosts, only=["wmo_swic"])
    assert results["wmo_swic"].outcome == "unreachable"
    assert tool.exit_code(list(results.values())) == 0


# ------------------------------------------------------------------------------------------------ NASA FIRMS


def firms_host(
    static: Optional[firms_samples.FirmsServer] = None, area: Optional[firms_samples.AreaServer] = None
) -> tuple[Callable[[httpx.Request], httpx.Response], list[httpx.Request]]:
    """A simulated FIRMS (the static files and the area API) and the requests it received."""
    static = static or firms_samples.FirmsServer(latency_ticks=0)
    area = area or firms_samples.AreaServer(latency_ticks=0)
    seen: list[httpx.Request] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return (area if request.url.path.startswith("/api/") else static)._respond(request)

    return answer, seen


async def firms_result(answer: Callable[[httpx.Request], httpx.Response]) -> tool.Result:
    return (await run({FIRMS_HOST: answer}, only=["nasa_firms"]))["nasa_firms"]


@pytest.mark.asyncio
async def test_firms_is_skipped_when_it_is_turned_off_and_nothing_is_asked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_ENABLE_FIRMS", "0")
    answer, seen = firms_host()
    result = await firms_result(answer)
    assert result.outcome == "skipped" and "VIGIE_ENABLE_FIRMS=0" in result.detail
    assert seen == []
    assert tool.exit_code([result]) == 0 and tool.exit_code([result], strict=True) == 0  # not a failure, and not even a "not reachable"
    assert "| `nasa_firms` | skipped |" in tool.render([result])


@pytest.mark.asyncio
async def test_firms_reads_the_static_file_of_one_source_with_no_key_and_describes_it() -> None:
    answer, seen = firms_host()
    result = await firms_result(answer)
    assert result.outcome == "ok", result.detail
    assert len(seen) == 1 and seen[0].url.path == "/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Global_48h.csv"  # one request, the file of the instance's window
    rows = len(firms_samples.static_rows(firms_samples.N20))
    assert f"{rows} detections" in result.detail and "VIIRS_NOAA20_NRT 48 h file" in result.detail and "satellites: N20" in result.detail
    assert "written Tue, 20 Oct 2026 19:40:30 GMT" in result.detail and "area API" not in result.detail
    assert tool.exit_code([result], strict=True) == 0


@pytest.mark.asyncio
async def test_firms_with_a_key_reads_one_world_day_of_the_area_api_too(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    sim_clock.EPOCH = firms_samples.NOW
    monkeypatch.setenv("VIGIE_FIRMS_MAP_KEY", firms_samples.KEY)
    answer, seen = firms_host()
    result = await firms_result(answer)
    assert result.outcome == "ok", result.detail
    assert [request.url.path.split("/")[1] for request in seen] == ["data", "api"]
    assert seen[1].url.path.split("/")[5:] == ["VIIRS_NOAA20_NRT", "world", "1", "2026-10-19"]  # 36 of the 5,000 transactions; yesterday's file
    assert f"VIIRS_NOAA20_NRT 2026-10-19, area API: {len(firms_samples.area_rows(firms_samples.N20))} detections" in result.detail
    assert firms_samples.KEY not in result.detail and firms_samples.KEY not in tool.render([result])


@pytest.mark.asyncio
async def test_firms_a_cut_file_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tool, "FIRMS_MIN_ROWS", 5_000)  # the recording is shorter than a real file: the real floor refuses it
    answer, _ = firms_host()
    result = await firms_result(answer)
    assert result.outcome == "FAIL" and "cut or changed" in result.detail
    assert tool.exit_code([result]) == 1


@pytest.mark.asyncio
async def test_firms_a_file_that_stops_before_its_end_is_not_a_good_file() -> None:
    """The announced size is checked by the collector: a file cut at a line break would be a valid CSV."""
    data = firms_samples.static_csv(firms_samples.N20)
    cut = b"\n".join(data.split(b"\n")[:50]) + b"\n"
    result = await firms_result(lambda request: httpx.Response(200, headers={"Content-Length": str(len(data))}, content=cut))
    assert result.outcome == "FAIL" and "announced" in result.detail


@pytest.mark.asyncio
async def test_firms_a_changed_format_is_a_failure() -> None:
    server = firms_samples.FirmsServer(latency_ticks=0)
    recorded = firms_samples.static_text(firms_samples.N20)
    lines = recorded.splitlines()
    without_power = [lines[0]] + [",".join(line.split(",")[:11] + ["", line.split(",")[-1]]) for line in lines[1:]]
    cases = {
        "renamed columns": recorded.replace("latitude,", "lat,", 1).encode("utf-8"),
        "not a CSV": b"<html><body>Service unavailable</body></html>",
        "empty": b"",
        "confidence in numbers": recorded.replace(",low,", ",10,").replace(",nominal,", ",50,").replace(",high,", ",90,").encode("utf-8"),
        "no power": ("\n".join(without_power) + "\n").encode("utf-8"),
    }
    for name, body in cases.items():
        server.answers[(firms_samples.N20, 48)] = body
        answer, _ = firms_host(server)
        result = await firms_result(answer)
        assert result.outcome == "FAIL", (name, result)


@pytest.mark.asyncio
async def test_firms_rows_that_cannot_be_read_are_a_failure_beyond_one_in_a_hundred() -> None:
    server = firms_samples.FirmsServer(latency_ticks=0)
    lines = firms_samples.static_text(firms_samples.N20).splitlines()
    broken = [lines[0]] + [line if index % 4 else "x" + line[line.index(","):] for index, line in enumerate(lines[1:])]  # a quarter of the rows lose their position
    server.answers[(firms_samples.N20, 48)] = ("\n".join(broken) + "\n").encode("utf-8")
    answer, _ = firms_host(server)
    result = await firms_result(answer)
    assert result.outcome == "FAIL" and "could not be read" in result.detail


@pytest.mark.asyncio
async def test_firms_a_busy_or_unreachable_server_is_only_reported_and_a_refused_query_fails() -> None:
    for status, outcome in ((503, "unreachable"), (504, "unreachable"), (429, "unreachable"), (403, "unreachable"), (404, "FAIL"), (400, "FAIL")):
        server = firms_samples.FirmsServer(latency_ticks=0)
        server.status[firms_samples.N20] = (status, b"no")
        answer, _ = firms_host(server)
        result = await firms_result(answer)
        assert result.outcome == outcome, (status, result)
    for failing in ({firms_samples.N20}, set()):  # a connection refused, and a server that stalls (what httpx raises after 25 s without a byte)
        server = firms_samples.FirmsServer(latency_ticks=0)
        if failing:
            server.failing = failing
        else:
            server.stall = {firms_samples.N20: 0}
            server.stall_timeout = True
        answer, _ = firms_host(server)
        result = await firms_result(answer)
        assert result.outcome == "unreachable", result
    assert tool.exit_code([result]) == 0 and tool.exit_code([result], strict=True) == 1


@pytest.mark.asyncio
async def test_firms_a_refused_key_is_a_failure_and_the_key_is_not_in_the_report(monkeypatch: pytest.MonkeyPatch, sim_clock: SimClock) -> None:
    sim_clock.EPOCH = firms_samples.NOW
    other = "fedcba9876543210fedcba9876543210"
    monkeypatch.setenv("VIGIE_FIRMS_MAP_KEY", other)
    answer, _ = firms_host()  # the file answers, and the simulated area API says "Invalid MAP_KEY." with a 200, as the real one does
    result = await firms_result(answer)
    assert result.outcome == "FAIL" and "Invalid MAP_KEY" in result.detail
    assert other not in result.detail and other not in tool.render([result])


@pytest.mark.asyncio
async def test_firms_a_key_that_is_not_one_is_not_used_and_never_quoted(monkeypatch: pytest.MonkeyPatch) -> None:
    odd = "not a key / with spaces and a slash"
    monkeypatch.setenv("VIGIE_FIRMS_MAP_KEY", odd)
    answer, seen = firms_host()
    result = await firms_result(answer)
    assert result.outcome == "ok" and len(seen) == 1 and odd not in result.detail  # the file needs none


@pytest.mark.asyncio
async def test_the_travel_checks_read_each_ministry_and_say_what_they_read() -> None:
    results = await run(only=["travel_gb", "travel_us", "travel_ca", "travel_au", "travel_nl"])
    assert {k: v.outcome for k, v in results.items()} == dict.fromkeys(results, "ok")
    assert results["travel_gb"].detail.startswith("226 pages in the index, all placed")
    assert results["travel_us"].detail == "216 advices, 216 with a level"
    assert "Mexico's risk levels read in English and French" in results["travel_ca"].detail
    assert results["travel_nl"].detail == "226 advices, 155 with a level"


@pytest.mark.asyncio
async def test_the_cdc_check_reads_the_notices_feed() -> None:
    results = await run(only=["health_cdc"])
    assert results["health_cdc"].outcome == "ok"
    assert results["health_cdc"].detail.startswith("25 notices, newest Level 2 - Chikungunya in Honduras")
    empty = await run(
        overrides={"wwwnc.cdc.gov": lambda r: httpx.Response(200, content=b"<rss><channel></channel></rss>")},
        only=["health_cdc"],
    )
    assert empty["health_cdc"].outcome == "FAIL"


@pytest.mark.asyncio
async def test_the_ecdc_check_reads_its_three_feeds() -> None:
    results = await run(only=["health_ecdc"])
    assert results["health_ecdc"].outcome == "ok"
    assert results["health_ecdc"].detail == "10 epidemiological updates, 10 risk assessments, 10 threats reports"
    empty = await run(
        overrides={"www.ecdc.europa.eu": lambda r: httpx.Response(200, content=b"<rss><channel></channel></rss>")},
        only=["health_ecdc"],
    )
    assert empty["health_ecdc"].outcome == "FAIL"


@pytest.mark.asyncio
async def test_a_travel_destination_no_table_places_or_a_new_level_is_a_failure() -> None:
    us = travel_samples.payload("us_travel_advisories")
    us.append({"Title": "Atlantis - Level 1: Exercise Normal Precautions", "Link": "https://travel.state.gov/x/destination.atl.html"})
    au = travel_samples.payload("au_destinations_export")
    au[0]["field_overall_advice_level"] = "Think twice"
    nl = [{**item, "introduction": "<p>Lees welke risico's er zijn.</p>"} for item in travel_samples.nl_items()]
    index = travel_samples.gb_index()
    index["links"]["children"][0]["details"]["country"]["slug"] = "atlantis"
    results = await run(
        {
            "cadataapi.state.gov": lambda r: httpx.Response(200, json=us),
            "www.smartraveller.gov.au": lambda r: httpx.Response(200, json=au),
            "opendata.nederlandwereldwijd.nl": lambda r: httpx.Response(200, json=nl if r.url.params["offset"] == "0" else []),
            "www.gov.uk": lambda r: httpx.Response(200, json=index),
        },
        only=["travel_gb", "travel_us", "travel_au", "travel_nl"],
    )
    assert results["travel_us"].outcome == "FAIL" and "destination.atl" in results["travel_us"].detail
    assert results["travel_au"].outcome == "FAIL" and "Think twice" in results["travel_au"].detail
    assert results["travel_nl"].outcome == "FAIL" and "single colour" in results["travel_nl"].detail
    assert results["travel_gb"].outcome == "FAIL" and "atlantis" in results["travel_gb"].detail
