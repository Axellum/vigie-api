"""Call budget of the providers: the published quotas, and the sliding windows that enforce them.

Every collector counts the upstream requests it really sends (and, for Open-Meteo, their weight, see
``weights.py``) over a sliding window of 24 hours. A provider that publishes a quota also has a budget:
a request that would exceed it is **not sent**; the collector serves its cache, even expired, and the
responses that carry that data say it is stale. A provider with no published quota has no budget, but
its calls are still counted. The one exception is ``wmo_swic`` (the national services of the WMO registry, which
publish no quota): it has a ceiling of our own, said to be ours wherever it is shown.

The quotas are declared in ``QUOTAS``, the only place, each with the page it comes from. Open-Meteo
applies one quota to its four APIs (forecast, air quality, river discharge, marine), so those four
collectors share one budget (``share_budgets``).

What a budget spent is kept across a restart (``app/services/budget_memory.py``, ADR 0138): the provider goes on counting.

``VIGIE_BUDGET_FRACTION`` (default 0.9) is the part of each published limit the budget lets through. It
keeps a margin for what the API cannot see: another program on the same IP address, the redirects, the
difference between this count and the provider's.

Each caller may use at most a share of the budget of a provider asked place by place (the weather, the air, the sea, the drought, the
tides of a position), so that the others keep theirs (``CallerShares``): ``VIGIE_CALLER_SHARE`` (default 0.2), and 65 % of a limit
counted over less than an hour (``Quota.short_window_share``: 40 % for the drought). Past its share a caller gets what the cache
holds, as when the budget is used up; the others are read for as before. See ``app/callers.py`` for who a caller is.
"""

from __future__ import annotations

import os
from collections import OrderedDict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Optional

from app.models.schemas import QuotaLimitStatus, QuotaStatus

DAY_S = 86_400
DEFAULT_BUDGET_FRACTION = 0.9
DEFAULT_CALLER_SHARE = 0.2
# A caller's part of a limit counted over less than an hour, when ``VIGIE_CALLER_SHARE`` is smaller: a list of forty places read for
# the first time weighs about 190 at once, and 345 where a second model is asked by name (the Netherlands), of the 540 of Open-Meteo's
# minute.
SHORT_WINDOW_S = 3_600
SHORT_WINDOW_SHARE = 0.65


class BudgetExhaustedError(RuntimeError):
    """The request was not sent: it would exceed the call budget of the provider."""


class CallerShareError(BudgetExhaustedError):
    """The read was not started: the caller used its share of the call budget. The provider's budget may have room for the others."""


@dataclass(frozen=True)
class Limit:
    """At most ``calls`` (in weight units) in any window of ``window_s`` seconds."""

    window_s: int
    calls: float


@dataclass(frozen=True)
class Quota:
    """A published quota, shared by every collector of the same ``group``."""

    group: str
    limits: tuple[Limit, ...]
    source_url: str
    # One caller's part of a limit counted over less than an hour (``SHORT_WINDOW_SHARE``).
    short_window_share: float = SHORT_WINDOW_SHARE


# Open-Meteo, free API: "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute"
# (the monthly limit, 300,000 calls, is the daily one over 30 days). The limits are on the weighted calls.
OPEN_METEO_QUOTA = Quota(
    group="open-meteo",
    limits=(Limit(DAY_S, 10_000), Limit(3_600, 5_000), Limit(60, 600)),
    source_url="https://open-meteo.com/en/terms",
)

# Kartverket's water level API and NOAA CO-OPS publish no quota: a ceiling of ours each, shared by the collectors of the same service
# (see QUOTAS).
KARTVERKET_QUOTA = Quota("kartverket-tideapi", (Limit(DAY_S, 2000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md")
NOAA_COOPS_QUOTA = Quota("noaa-coops", (Limit(DAY_S, 2000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md")

# The images the gateway computes between two radar images (ADR 0111): an animation asks for about five times more of their tiles than of the
# measured ones. A ceiling of our own, apart from the one of ``meteofrance_radar`` and half of it: used up, the animation skips computed
# images, and the measured tiles and the list of the images, which the rain of a point is read from, are asked as before.
RADAR_COMPUTED_QUOTA = Quota("vigie-meteo-radar-computed", (Limit(60, 1500),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md")

# provider_id -> published quota. A provider that is not listed publishes none (not verified): it has no
# budget, and its calls are still counted.
QUOTAS: dict[str, Quota] = {
    "open_meteo_hd": OPEN_METEO_QUOTA,
    "open_meteo_aqi": OPEN_METEO_QUOTA,
    "open_meteo_flood": OPEN_METEO_QUOTA,
    "open_meteo_marine": OPEN_METEO_QUOTA,
    "open_meteo_surf": OPEN_METEO_QUOTA,  # the swell (MFWAM) and the wind of the surf spots: the same free API
    "open_meteo_eclipse_clouds": OPEN_METEO_QUOTA,  # the ensemble and the past years of an eclipse (ADR 0061): the same free API
    # Géorisques: "1000 requêtes/min par IP" (`rate_limiting` of its API on data.gouv.fr, read on 2026-11-29); a place costs 5 or 6.
    "georisques": Quota("georisques", (Limit(60, 1_000),), "https://www.data.gouv.fr/dataservices/api-georisques"),
    # "Anything over 20 requests/second per application (total, not per client) requires special agreement."
    "met_norway_fallback": Quota("met-norway", (Limit(1, 20),), "https://api.met.no/doc/TermsOfService"),
    # "Rate limiting set to 100 requests/IP/minute" (since 2026-01-01).
    "rainviewer_radar": Quota("rainviewer", (Limit(60, 100),), "https://rainviewer.com/api/transition-faq.html"),
    # MSC Open Data Service Usage Policy: "If you or your application's usage, involves 86,400 requests per day or
    # higher (about 1 request per second), contact us" (read 2026-10-20). A threshold above which the MSC asks to be
    # told, not a quota that refuses: it is kept as the limit all the same (this API sends under 300 a day).
    "eccc_alerts": Quota("eccc-msc", (Limit(DAY_S, 86_400),), "https://eccc-msc.github.io/open-data/usage-policy/readme_en/"),
    # The same policy and the same counter for the SWOB observations of the stations (ADR 0065): one request every 10 minutes.
    "eccc_swob": Quota("eccc-msc", (Limit(DAY_S, 86_400),), "https://eccc-msc.github.io/open-data/usage-policy/readme_en/"),
    # KNMI's Open Data API: a registered key has "1000 requests/hour" (https://developer.dataplatform.knmi.nl/open-data-api, read
    # 2026-11-30; the API answered x-ratelimit-limit 1000 the same day). This API asks the newest file, its address and the file
    # (on KNMI's storage, counted all the same) every 10 minutes: 18 an hour. One counter with the warnings (``knmi_warnings``
    # below): the quota is the key's.
    "knmi_stations": Quota("knmi-open-data", (Limit(3600, 1_000),), "https://developer.dataplatform.knmi.nl/open-data-api"),
    # The national services of the WMO registry publish no quota, and neither does the WMO: this is a ceiling of our own, not a
    # published limit, against a loop or an instance that follows the whole world. The worst case measured by the simulation
    # (every country of the registry followed all day, tests/test_swic_sobriety.py) is about 37,000 requests: the ceiling is 50,000.
    # The page it points to is the one of this project that states it (SOURCES.md).
    "wmo_swic": Quota("wmo-swic", (Limit(DAY_S, 50_000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # NASA FIRMS: "MAP_KEY limit is 5000 transactions / 10-minute interval. Larger transactions may count as multiple requests
    # (ex. requesting 7 days)" (https://firms.modaps.eosdis.nasa.gov/api/area/, read 2026-10-20). The limit is the one of the area API,
    # which this API reads only as a fallback, with a key, when a static file could not be read: a world read of one day is weighed
    # 36 transactions (measured with /mapserver/mapkey_status/), see ``WORLD_DAY_TRANSACTIONS`` in ``firms.py``. The static files
    # have no key and no transaction: they weigh 0 and are counted as calls only.
    "nasa_firms": Quota("nasa-firms", (Limit(600, 5_000),), "https://firms.modaps.eosdis.nasa.gov/api/area/"),
    # NASA GIBS WMTS (GPM IMERG 30-minute observed precipitation tiles): no numeric rate limit is published on the GIBS
    # documentation pages (https://nasa-gibs.github.io/gibs-api-docs/, read 2026-11-22). A ceiling of our own protects
    # upstream against runaway tile loops: 600 requests/minute (held to 90% = 540/min), backed by a 600-tile LRU cache,
    # in-flight coalescing, and 10-minute DescribeDomains caching (at most 6 XML calls/hour).
    "nasa_gibs_imerg": Quota("nasa-gibs-imerg", (Limit(60, 600),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # ECMWF open data on its AWS mirror (the unofficial pre-alert pilot for Turkey, off by default): no request limit is published
    # for the mirror (ECMWF's own server allows 500 to 2,000 simultaneous connections). A ceiling of our own: 2 runs of 144 requests
    # (an index and five byte ranges per lead) and a check every 30 minutes (one or two HEAD) make about 400 a day; 1,000 leaves room
    # for a run read again after a failure.
    "ecmwf_opendata": Quota("ecmwf-opendata", (Limit(DAY_S, 1_000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # GOV.UK Content API (the FCDO's travel advice): "There is a maximum limit of 10 requests per second per client"
    # (https://content-api.publishing.service.gov.uk/, read 2026-10-28). The pages are read one after the other, 0.2 s apart.
    "travel_gb": Quota("gov-uk-content-api", (Limit(1, 10),), "https://content-api.publishing.service.gov.uk/"),
    # The registered key of the KNMI Open Data API: 1,000 requests an hour (and 200 a second), read on 2026-11-30. The quota is
    # the key's: every dataset read with the same key shares it (``knmi-open-data``). The warnings read two datasets: at most
    # 12 listings an hour, plus 2 requests per new file.
    "knmi_warnings": Quota("knmi-open-data", (Limit(3600, 1_000),), "https://developer.dataplatform.knmi.nl/open-data-api"),
    # CANDHIS (Cerema): "150 requêtes par jour et 12 mois de données par requête maxi", in the e-mail of the Candhis team that came with
    # the key (2026-11-09). The guide (https://candhis.cerema.fr/doc/04_Candhis_API_v1_Utilisateur.pdf, read 2026-11-09) states no number: it
    # only says that a 429 answers once the daily quota is reached. This API sends at most 72 a day (three kinds, once an hour).
    "candhis_tr": Quota("candhis", (Limit(DAY_S, 150),), "https://candhis.cerema.fr/doc/04_Candhis_API_v1_Utilisateur.pdf"),
    # Météo-France Portail API (DPVigilance v1): the free plan allows 50 requests per minute
    # (https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesVigilance, read 2026-11-15). This API sends at most
    # two requests (the map and the texts) every 3 minutes.
    "meteofrance_vigilance": Quota(
        "meteofrance-vigilance",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesVigilance",
    ),
    # The overseas entry points of the same API (ADR 0036): the same plan; this API sends at most three requests (the ZIP of the Antilles,
    # Guyane, La Réunion, Mayotte and Saint-Pierre-et-Miquelon, and the maps of French Polynesia and New Caledonia) every 5 minutes.
    "meteofrance_vigilance_overseas": Quota(
        "meteofrance-vigilance",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesVigilance",
    ),
    # Météo-France Portail API (DPPaquetObs v2): the free plan allows at least 50 requests per minute
    # (https://portail-api.meteofrance.fr/web/fr/api/PaquetObs, read 2026-11-15). This API sends at most one request
    # every 6 minutes (10 an hour), and with VIGIE_NEAR_STATIONS_SHADOW 3 more every three hours, 24 in a row at the first turn.
    "meteofrance_obs": Quota(
        "meteofrance-obs",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/PaquetObs",
    ),
    # Météo-France Portail API (DPBRA v1): 50 requests per minute, as stated by the owner for this subscription on 2026-11-16 (not
    # re-read on https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesBRA; the same plan as DPVigilance).
    # This API sends at most one request per massif every 30 minutes (35 massifs: 70 an hour at the very most).
    # MeteoSwiss publishes no number: its terms forbid "excessive use in terms of access frequency or data volume"
    # (https://opendatadocs.meteoswiss.ch/general/terms-of-use, read 2026-11-30). A ceiling of ours: this API asks the file of
    # every station once every 10 minutes and their list once a day (145 requests a day), so 400 leaves room for retries only.
    "meteoswiss_smn": Quota("meteoswiss-ogd", (Limit(DAY_S, 400),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # The DWD's open data server publishes no number (https://opendata.dwd.de/README.txt, read 2026-11-30). A ceiling of ours:
    # the listing of the report folder every 10 minutes (144) and each new file once (201 on 2026-11-29), so 1,000 leaves room.
    "dwd_stations": Quota("dwd-opendata-reports", (Limit(DAY_S, 1000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # The DWD's GeoServer (maps.dwd.de) publishes no number either (its capabilities, read 2026-12-23: "Fees: none"). A ceiling of ours: two
    # requests every 5 minutes (576 a day), one every 2 minutes while it fails, and those a closed connection makes ask again.
    "dwd_lightning": Quota("dwd-geoserver", (Limit(DAY_S, 1500),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # EUMETView publishes no daily number; its answers say `x-rate-limit-limit: 20`, without the period (read 2026-12-26). A ceiling of ours: one
    # request every 15 minutes (96 a day), one every 5 minutes while it fails (288).
    "eumetsat_cloud_mask": Quota("eumetsat-view", (Limit(DAY_S, 320),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # The rain of ICON-D2-RUC on the same open data server as the reports above, which publishes no number (README read again 2026-12-24). A ceiling
    # of ours: 16 files a run, 24 runs a day (384), 23 more a run with the six hours (936 in all), and those of a read cut short, asked again five minutes later or more.
    "dwd_rain_forecast": Quota("dwd-opendata-icon", (Limit(DAY_S, 2000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # NOAA's archive on AWS publishes no number (https://registry.opendata.aws/noaa-gfs-bdp-pds/, read 2026-12-23). A ceiling of ours: 28 hours a
    # day at 16 requests (448), and those that fail, asked again every five minutes.
    "noaa_gfs": Quota("noaa-gfs-aws", (Limit(DAY_S, 1500),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # GeoSphere Austria's Data Hub: "5 requests per second and 240 requests per hour"
    # (https://dataset.api.hub.geosphere.at/v1/docs/user-guide/request-limit.html, read 2026-11-30). This API asks the latest
    # values of every TAWES station once every 10 minutes and their list once a day: 6 or 7 an hour.
    "geosphere_tawes": Quota(
        "geosphere-datahub",
        (Limit(1, 5), Limit(3600, 240)),
        "https://dataset.api.hub.geosphere.at/v1/docs/user-guide/request-limit.html",
    ),
    # GeoSphere's Warn API publishes no number (https://openapi.hub.geosphere.at/warnapi/v1/openapi.json, read 2026-11-30; the
    # 240 an hour of the Data Hub is for its dataset API, another host). A ceiling of ours: the warnings and the automated
    # thunderstorm warnings every 5 minutes (576 a day), plus at most 30 lookups of words or outlines per refresh: two per version
    # of a warning, one per municipality of an automated thunderstorm warning (2,092 municipalities, each asked once while the
    # process runs); 4,000 leaves room for a first day of storms over the whole country.
    "geosphere_warnings": Quota("geosphere-warnapi", (Limit(DAY_S, 4000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # DMI publishes no number: its fair use asks to avoid "unnecessary polling"
    # (https://www.dmi.dk/friedata/dokumentation/terms-of-use, read 2026-11-30). A ceiling of ours: this API asks three
    # parameters once every 10 minutes and the list of the stations once a day (433 requests a day), so 1,000 leaves
    # room (48% of the 900 effective budget at 90%, avoiding false-positive >75% quota alerts under normal operation).
    "dmi_stations": Quota("dmi-metobs", (Limit(DAY_S, 1000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # FMI's download service: "20000 requests per day" and "600 requests per 5 minutes"
    # (https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services, read 2026-11-30). This API asks one request every
    # 10 minutes (144 a day).
    "fmi_stations": Quota(
        "fmi-opendata",
        (Limit(300, 600), Limit(DAY_S, 20_000)),
        "https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services",
    ),
    # DMI's open data: "a fair use limit to allow only 500 requests per 5 seconds" (https://www.dmi.dk/friedata/dokumentation/faq,
    # read 2026-11-30). This API asks two parameters of the oceanObs API every 10 minutes and the list of the gauges once a day
    # (289 a day, ADR 0072).
    "dmi_sea_level": Quota("dmi-oceanobs", (Limit(5, 500),), "https://www.dmi.dk/friedata/dokumentation/faq"),
    # FMI's download service, the same quota as its weather stations (``fmi-opendata``): one request every 10 minutes (144 a day,
    # ADR 0072).
    "fmi_sea_level": Quota(
        "fmi-opendata",
        (Limit(300, 600), Limit(DAY_S, 20_000)),
        "https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services",
    ),
    # Kartverket publishes no number: it asks not to "abuse the API by excessive polling of data" and says it "should be able to
    # handle about 20 requests per second" for all its users together (https://vannstand.kartverket.no/tideapi_en.html, read
    # 2026-11-30). A ceiling of ours, for its tide gauges and its tide predictions together: every permanent gauge once every 10
    # minutes (144 a day, ADR 0072) and two requests a day for each position of the coast asked (ADR 0073), so 2,000 a day.
    "kartverket_sea_level": KARTVERKET_QUOTA,
    "kartverket_tides": KARTVERKET_QUOTA,
    # NOAA CO-OPS publishes no number (https://api.tidesandcurrents.noaa.gov/api/prod/ and
    # https://tidesandcurrents.noaa.gov/disclaimers.html, read 2026-11-30). A ceiling of ours, for its tide gauges and its tide
    # predictions together: every active gauge once every 6 minutes and their names once a day (241 a day, ADR 0072), the list of
    # the prediction stations once a week and two requests a day for each station asked (ADR 0073), so 2,000 a day.
    "coops_sea_level": NOAA_COOPS_QUOTA,
    "coops_tides": NOAA_COOPS_QUOTA,
    "meteofrance_bra": Quota(
        "meteofrance-bra",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesBRA",
    ),
    # Météo-France Portail API (DPObs v2, buoys): 50 requests a minute, the plan of the portal's public data (not re-read on the
    # page of this API, rendered by script). This API sends at most one request every 30 minutes (48 a day).
    "meteofrance_buoys": Quota(
        "meteofrance-buoys",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesObservation",
    ),
    # Météo-France PIAF, read through a vigie-meteo gateway (``app/collectors/meteo_gateway.py``). Since vigie-meteo #3 the gateway
    # downloads one map of France per run (about 18 PIAF requests every 5 minutes, whatever the number of points; Météo-France's
    # free plan allows 50 a minute) and reads each point from it, so a point costs a gateway call, not a Météo-France request.
    # A ceiling of our own, per instance, that protects the gateway: 3,000 points every 5 minutes (held to 90 %: 2,700). A point
    # over the ceiling keeps Open-Meteo's rain. The page it points to is the one of this project that states it (SOURCES.md).
    "meteofrance_piaf": Quota("vigie-meteo-piaf", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # Météo-France Portail API (PaquetENVIRONNEMENT, PHEALTH daily UV index): 50 requests a minute, as the key of the application says
    # for this API (the portal's free plan). This API sends three requests an hour (the runs, the newest run, its file when new).
    # Météo-France Portail API (AROME and ARPEGE WCS, wind at 10 m, 1-hour precipitation and cloud cover for the maps, and the AROME lightning
    # of ``meteofrance_lightning.py``): 50 requests a minute on the portal's free plan, the plan of the application's key, for each API
    # (arome, arpege). These four collectors read the same APIs, so they share ONE budget (``share_budgets``): 50 a minute held to 45, counted
    # for the two APIs together (stricter than the portal). Their requests are also spaced by the pacers of ``map_frames.py`` (30 a minute
    # to the AROME API, 12 to ARPEGE: 42 together), so that the budget is a
    # wall and not the rule: ADR 0062 counts what they send (a new AROME run is about 290 requests, a new ARPEGE run about 100).
    "meteofrance_wind_field": Quota(
        "meteofrance-arome-arpege-maps",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/AROME",
    ),
    "meteofrance_rain_field": Quota(
        "meteofrance-arome-arpege-maps",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/AROME",
    ),
    "meteofrance_cloud_field": Quota(
        "meteofrance-arome-arpege-maps",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/AROME",
    ),
    # Météo-France AROME lightning density over one hour (``app/collectors/meteofrance_lightning.py``, ADR 0055): one request per hour of a
    # new run (up to 48 every 3 hours) and one every 30 minutes in between, about 20 an hour, paced by the same pacer as the maps.
    "meteofrance_lightning": Quota(
        "meteofrance-arome-arpege-maps",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/AROME",
    ),
    # Météo-France Portail API (AROME-PI WCS, the rain every 15 minutes for the map): 50 requests a minute on the portal's free plan, for
    # this API, which the vigie-meteo gateway also reads (96 + 24 requests a run, 20 a minute). This API sends about 22 requests an hour,
    # paced at 12 a minute, and only while a visitor asked for the map.
    "meteofrance_rain_nowcast": Quota(
        "meteofrance-aromepi-map",
        (Limit(60, 50),),
        "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md",
    ),
    "meteofrance_uv": Quota(
        "meteofrance-uv",
        (Limit(60, 50),),
        "https://portail-api.meteofrance.fr/web/fr/api/PaquetENVIRONNEMENT",
    ),
    # Météo-France radar mosaic, read through a vigie-meteo gateway (``app/collectors/meteofrance_radar.py``): this API sends the
    # gateway one request for the list of images every two minutes and one per tile not in its memory; the gateway alone reads
    # DPRadar (850 requests every 5 minutes on the portal; it makes two). A ceiling of our own that protects the gateway: 3,000
    # requests a minute (held to 90 %), well above a few hundred clients, each asking a dozen tiles when an image is new.
    "meteofrance_radar": Quota("vigie-meteo-radar", (Limit(60, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # The rain of the next half hour in Martinique and Guadeloupe, Météo-France's radar extended by a vigie-meteo gateway
    # (``app/collectors/radar_half_hour.py``): the gateway reads the radar files itself (the same two requests every 5 minutes as
    # for the tiles), this API asks it for a point. A ceiling of our own, per instance, that protects the gateway: 3,000 points
    # every 5 minutes (held to 90 %). A point over the ceiling keeps the rain of its weather provider.
    "meteofrance_radar_nowcast": Quota(
        "vigie-meteo-radar-nowcast", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"
    ),
    # Météo-France AROME-PI (hail, gusts, visibility, type of precipitation), read through a vigie-meteo gateway
    # (``app/collectors/meteofrance_shortterm.py``): the gateway alone reads the Météo-France WCS (96 requests an hour, spaced out, out of
    # 50 a minute), this API asks it for a point. A ceiling of our own, per instance, that protects the gateway: 3,000 points every 5
    # minutes (held to 90 %). A point over the ceiling has no ``short_term``.
    "meteofrance_shortterm": Quota("vigie-meteo-shortterm", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # Météo-France AROME-OM weather of the overseas territories, read through a vigie-meteo gateway (``app/collectors/meteofrance_overseas.py``): the
    # gateway alone reads the Météo-France files (245 requests per run, spaced out, out of 50 a minute), this API asks it for a point. A ceiling of
    # our own, per instance, that protects the gateway: 3,000 points every 5 minutes (held to 90 %). A point over the ceiling has Open-Meteo's weather.
    "meteofrance_overseas": Quota("vigie-meteo-overseas", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # Météo-France ensemble forecasts (PE-AROME, PE-ARPEGE: probabilities), read through a vigie-meteo gateway
    # (``app/collectors/meteofrance_ensemble.py``): the gateway alone reads the Météo-France WCS (119 + 140 requests per 6 hours, spaced out, out of
    # 50 a minute), this API asks it for a point. A ceiling of our own, per instance, that protects the gateway: 3,000 points every 5 minutes
    # (held to 90 %). A point over the ceiling has no ``probabilities``.
    "meteofrance_ensemble": Quota("vigie-meteo-ensemble", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # Météo-France daily climatological data (DPClim) and Météo des forêts, read through the same gateway: the gateway alone calls the portal (one order
    # per station and per day, spread out; one file every 30 minutes at most), this API asks it for a station or a department. A ceiling of our own
    # that protects the gateway (held to 90 %).
    "meteofrance_station_daily": Quota("vigie-meteo-station-daily", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # The weather of the towns (``app/services/towns_weather.py``, ADR 0052), read from the gateway and the self-hosted Open-Meteo only, never
    # from the public API: two reads an hour, at 7 and 47 past (ADR 0089), of 50 requests of 100 places each (26 to the gateway, 24 to the
    # self-hosted Open-Meteo: the towns of ADR 0090 and its amendment, then the beaches and ski areas of France of ADR 0095), 100 an hour.
    # A ceiling of our own that protects those instances: 170 requests an hour (held to 90 %: 153), raised from 135 by ADR 0095 so that
    # the two reads and one more of 50 requests, 150, fit in it. The hour is a sliding one: a slow read at 7 past, a quick one at 7 past the
    # next hour and the read of 47 past between them fall in one hour. ``tools/build_towns.py`` takes the number of requests a read may have
    # from this line and from the reads of an hour: 153 over three reads is 51; the towns of the shipped list take 36 by choice (rebuilt with
    # ``--max-batches 36``), the beaches and ski areas 14 more, pinned by tests of ``tests/test_build_towns_base_map.py``.
    "towns_weather": Quota("vigie-towns-weather", (Limit(3600, 170),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    "meteofrance_forests": Quota("vigie-meteo-forests", (Limit(300, 3000),), "https://github.com/Axellum/vigie-api/blob/main/SOURCES.md"),
    # VigiEau (https://api.vigieau.gouv.fr): MTES-MCT/vigieau-api configures ThrottlerModule at 300 requests per 15 minutes
    # per IP (``x-ratelimit-limit: 300`` observed on 2026-11-15, alongside a 1s reset header from throttler v6 ms units).
    # Enforcing 300 / 900s (held to 90% = 270 / 15 min) protects the upstream and is backed by 1-hour grid/commune caching.
    "vigieau": Quota(
        "vigieau",
        (Limit(900, 300),),
        "https://api.vigieau.gouv.fr/swagger-json",
        # 108 of the 270: a list of forty places inland (one or two requests each) fits, and it takes three callers to use it all up.
        short_window_share=0.4,
    ),
    # Not listed, no published quota: usgs_eq, emsc_seismic, emsc_regional, gdacs_global, noaa_nws (a limit exists but "is
    # not public information"), usgs_volcano_gvp, noaa_swpc, and the other warning services: dwd_cap, metservice_cap and
    # vigicrues_flow publish none (nothing about a request rate on their terms or documentation pages, 2026-10-20: not
    # verified), meteoalarm_atom and meteoalarm_cap neither. The other travel advice sources (travel_us, travel_ca, travel_au,
    # travel_nl) publish none on the pages read on 2026-10-28 (not verified that none exists), nor does the CDC (health_cdc,
    # read on 2026-12-01).
    # slf_avalanche and euregio_avalanche publish no numeric rate limit on their open-data pages (2026-11-15: SLF terms
    # forbid impairing/overloading infrastructure; both use a 1800s TTL + conditional ETag/304). nve_avalanche publishes
    # none either (its API documentation, https://api.nve.no/doc/snoeskredvarsel/, read on 2026-11-30, states no rate): one
    # request for the whole of Norway, cached 30 minutes, at most 48 a day.
}


def budget_fraction_from_env() -> float:
    """The part of each limit the budget lets through: ``VIGIE_BUDGET_FRACTION``, in ]0, 1], else 0.9."""
    raw = os.environ.get("VIGIE_BUDGET_FRACTION", "").strip()
    if not raw:
        return DEFAULT_BUDGET_FRACTION
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_BUDGET_FRACTION
    return value if 0.0 < value <= 1.0 else DEFAULT_BUDGET_FRACTION


def caller_share_from_env() -> float:
    """The part of a budget one caller may use: ``VIGIE_CALLER_SHARE``, in ]0, 1], else 0.2 (1: no share, the whole budget)."""
    raw = os.environ.get("VIGIE_CALLER_SHARE", "").strip()
    if not raw:
        return DEFAULT_CALLER_SHARE
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_CALLER_SHARE
    return value if 0.0 < value <= 1.0 else DEFAULT_CALLER_SHARE


class UsageWindow:
    """Calls and weight over the last ``seconds`` seconds (a sliding window)."""

    def __init__(self, seconds: int = DAY_S) -> None:
        self.seconds = seconds
        self._items: deque[tuple[float, float]] = deque()
        self._weight = 0.0

    def prune(self, now: float) -> None:
        """Forget what left the window."""
        while self._items and self._items[0][0] <= now - self.seconds:
            self._weight -= self._items.popleft()[1]
        if not self._items:
            self._weight = 0.0

    def add(self, now: float, weight: float) -> None:
        self.prune(now)
        self._items.append((now, weight))
        self._weight += weight

    def calls(self, now: float) -> int:
        self.prune(now)
        return len(self._items)

    def give_back(self, at: float, weight: float) -> None:
        """Forget the item added at ``at`` with ``weight`` (counted, then not spent after all); nothing when it already left."""
        for index in range(len(self._items) - 1, -1, -1):
            if self._items[index] == (at, weight):
                del self._items[index]
                self._weight -= weight
                return

    def items(self, now: float) -> list[tuple[float, float]]:
        """The time and the weight of each call of the window, oldest first."""
        self.prune(now)
        return list(self._items)

    def put_back(self, items: Iterable[tuple[float, float]], now: float) -> None:
        """Count again calls made before the first of this window (``items``: oldest first)."""
        before = [item for item in items if item[0] > now - self.seconds]
        self._items.extendleft(reversed(before))
        self._weight += sum(weight for _, weight in before)

    def weight(self, now: float) -> float:
        self.prune(now)
        return round(max(0.0, self._weight), 4)


class _CallerUse:
    """What one caller used in each window of a budget, and what its reads under way are expected to use."""

    __slots__ = ("windows", "reading", "reserved", "last")

    def __init__(self, limits: Iterable[Limit], now: float) -> None:
        self.windows = [UsageWindow(limit.window_s) for limit in limits]
        self.reading = 0  # its reads under way
        self.reserved = 0.0
        self.last = now


class CallerRead:
    """A read one caller started: the weight it is expected to have is reserved, less what its requests already counted, until it ends.

    ``free_only``: the share is used up, so the read has only what costs nothing (an instance of our own)."""

    def __init__(self, shares: CallerShares, caller: bytes, reserved: float, free_only: bool = False) -> None:
        self.shares = shares
        self.free_only = free_only
        self._caller = caller
        self._reserved = reserved

    def charge(self, weight: float, now: float) -> None:
        """Count one request the budget of the provider let through."""
        self._release(min(weight, self._reserved))
        self.shares._add(self._caller, weight, now)

    def end(self) -> None:
        """The read is over: what it did not use is given back."""
        self._release(self._reserved)
        if not self.free_only:
            self.shares._ended(self._caller)

    def _release(self, weight: float) -> None:
        self._reserved -= weight
        self.shares._give_back(self._caller, weight)


class CallerShares:
    """How much of the budget of a provider (or of a group) each caller used, and the most one may use.

    A read is refused before it starts, or, with an instance of our own, before it asks the public API: never between two requests
    that count, and never one that another caller already started. What a caller is refused changes nothing for the others. Only the
    requests the budget let through are counted, so the callers held in memory are at most those of the requests of its longest
    window, whatever the number of addresses that ask."""

    def __init__(self, limits: tuple[Limit, ...], fraction: float, share: float, short_share: float = SHORT_WINDOW_SHARE) -> None:
        self.limits = limits
        self.share = share
        self._bounds = [
            limit.calls * fraction * (max(share, short_share) if limit.window_s < SHORT_WINDOW_S else share) for limit in limits
        ]
        self._longest_s = max((limit.window_s for limit in limits), default=0)
        self._used: OrderedDict[bytes, _CallerUse] = OrderedDict()  # the last charged at the end

    def __len__(self) -> int:
        return len(self._used)

    def start_free_only(self, caller: bytes) -> CallerRead:
        """The read ``caller`` starts past its share: nothing is reserved, and none of its requests may count in the budget."""
        return CallerRead(self, caller, 0.0, free_only=True)

    def start(self, caller: bytes, weight: float, now: float) -> CallerRead:
        """Reserve the read of ``weight`` that ``caller`` starts, or raise ``CallerShareError``.

        A caller with nothing counted is never refused, however small the budget is."""
        use = self._used.get(caller)
        if use is not None:
            for window, bound in zip(use.windows, self._bounds, strict=True):
                held = window.weight(now) + use.reserved
                if held > 0.0 and held + weight > bound + 1e-9:
                    raise CallerShareError("the share of one caller (VIGIE_CALLER_SHARE) is used up")
        else:
            use = self._used[caller] = _CallerUse(self.limits, now)
        use.reading += 1
        use.reserved += weight
        return CallerRead(self, caller, weight)

    def _give_back(self, caller: bytes, weight: float) -> None:
        use = self._used.get(caller)
        if use is not None:
            use.reserved = max(0.0, use.reserved - weight)

    def _ended(self, caller: bytes) -> None:
        """One read less under way. A caller whose reads cost nothing (our own instance answered them all) is forgotten."""
        use = self._used.get(caller)
        if use is None:
            return
        use.reading -= 1
        if use.reading == 0:
            use.reserved = 0.0  # what is left of sums of 1.1 and 1.7 is not a reservation
            if not any(window._items for window in use.windows):
                del self._used[caller]

    def _add(self, caller: bytes, weight: float, now: float) -> None:
        use = self._used.get(caller)
        if use is None:
            use = self._used[caller] = _CallerUse(self.limits, now)
        for window in use.windows:
            window.add(now, weight)
        use.last = now
        self._used.move_to_end(caller)
        while self._used:  # the oldest charged first: those whose last request left every window
            oldest = next(iter(self._used))
            if self._used[oldest].reading or self._used[oldest].last > now - self._longest_s:
                break
            del self._used[oldest]


class CallBudget:
    """The budget of one provider, or of the group of providers that share a quota."""

    def __init__(
        self, quota: Optional[Quota], fraction: float = DEFAULT_BUDGET_FRACTION, caller_share: float = DEFAULT_CALLER_SHARE
    ) -> None:
        self.quota = quota
        self.fraction = fraction
        # The shares of the callers of the collectors that read place by place (``BaseCollector.reads_a_place``); ``None``: no share.
        self.callers = (
            CallerShares(quota.limits, fraction, caller_share, quota.short_window_share) if quota is not None and caller_share < 1.0 else None
        )
        self._windows: list[tuple[Limit, UsageWindow]] = (
            [(limit, UsageWindow(limit.window_s)) for limit in quota.limits] if quota is not None else []
        )

    def try_spend(self, weight: float, now: float) -> bool:
        """Count a request of ``weight`` if it fits in every limit; ``False`` (nothing counted) if it does not."""
        for limit, window in self._windows:
            if window.weight(now) + weight > limit.calls * self.fraction + 1e-9:
                return False
        for _, window in self._windows:
            window.add(now, weight)
        return True

    def spent(self, now: float) -> list[tuple[float, float]]:
        """The time and the weight of each request of the longest window, oldest first (kept for a restart, ADR 0138)."""
        longest = max((window for _, window in self._windows), key=lambda window: window.seconds, default=None)
        return [] if longest is None else longest.items(now)

    def restore(self, items: list[tuple[float, float]], now: float) -> None:
        """Count again what was spent before a restart (``items``: oldest first, all before the first request of this process)."""
        for _, window in self._windows:
            window.put_back(items, now)

    def is_exhausted(self, now: float) -> bool:
        """True when a request of weight 1 would not fit."""
        return any(window.weight(now) + 1.0 > limit.calls * self.fraction + 1e-9 for limit, window in self._windows)

    def used_part(self, now: float) -> float:
        """The part of the budget used, of its fullest limit: 0.0 with nothing used or no quota, 1.0 when it is used up."""
        return max((window.weight(now) / (limit.calls * self.fraction) for limit, window in self._windows), default=0.0)

    def status(self, now: float) -> Optional[QuotaStatus]:
        """The state of the quota for ``GET /v1/providers``; ``None`` for a provider with no published quota."""
        if self.quota is None:
            return None
        return QuotaStatus(
            group=self.quota.group,
            source_url=self.quota.source_url,
            exhausted=self.is_exhausted(now),
            limits=[
                QuotaLimitStatus(
                    window_s=limit.window_s,
                    limit=limit.calls,
                    budget=round(limit.calls * self.fraction, 2),
                    used=window.weight(now),
                )
                for limit, window in self._windows
            ],
        )


def share_budgets(collectors: Iterable[Any]) -> None:
    """Make the collectors that share a quota share one budget (each one keeps its own call counts)."""
    shared: dict[str, CallBudget] = {}
    for collector in collectors:
        quota = collector.budget.quota
        if quota is not None:
            collector.budget = shared.setdefault(quota.group, collector.budget)
