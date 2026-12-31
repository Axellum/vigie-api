"""Whether each source's terms allow commercial use: one table, for the paid Android app to come.

The website and this API stay free and non-commercial. An Android app with a paid membership will come from them
(decision of 2026-10-28), and an app with a subscription or ads is commercial use. Each source says whether that is
allowed, here, **once**, keyed like the credits (``app/attribution.py``): a test fails when a credit has no line, so a
new source cannot be added without saying it.

A status is one of:

* ``allowed``: the terms or the licence read allow commercial use (public domain, CC BY 4.0, CC BY-SA 4.0, Licence
  Ouverte 2.0, NLOD 2.0), within their conditions (credit, no alteration, no suggested endorsement...);
* ``forbidden``: the terms read restrict the data, or the way it is reached, to non-commercial use;
* ``not_verified``: the terms say nothing of it, could not be read, or contradict each other.

A block of data carries several credits (Open-Meteo **and** the model behind it): its status is the most restrictive
of them (``commercial_status``). The marine block is ``forbidden`` while it comes from Open-Meteo's free API, although
the DWD's data behind it is open: it is the way the data is reached that is not.

What a line says was read on the date given, partly through an automated reader that summarizes a page: re-read the
wording in a browser before anything commercial. ``SOURCES.md`` quotes this table (``tests/test_commercial_use.py``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CommercialStatus = Literal["allowed", "forbidden", "not_verified"]

# From the least to the most restrictive: a block takes the last one any of its credits has.
_ORDER: tuple[CommercialStatus, ...] = ("allowed", "not_verified", "forbidden")


@dataclass(frozen=True)
class CommercialUse:
    """What the terms of one source say of commercial use."""

    key: str  # a key of ``app.attribution.CREDITS``
    status: CommercialStatus
    reason: str  # in a few words, as read
    evidence: tuple[str, ...]  # the pages that were read
    read_on: str = "2026-10-20"


_DWD_LEGAL_NOTICE = "https://www.dwd.de/EN/service/legal_notice/legal_notice_node.html"
_NWS_DISCLAIMER = "https://www.weather.gov/disclaimer"

COMMERCIAL_USE: dict[str, CommercialUse] = {
    use.key: use
    for use in (
        CommercialUse(
            "open_meteo",
            "forbidden",
            "The free API is for non-commercial use only, and an app with a subscription or ads is commercial. The paid "
            "API plans allow it (no price shown on the pricing page), and so does self-hosting the open-source server.",
            (
                "https://open-meteo.com/en/terms",
                "https://open-meteo.com/en/pricing",
                "https://github.com/open-meteo/open-meteo/blob/main/docs/getting-started.md",
            ),
            "2026-10-28",
        ),
        CommercialUse(
            "ecmwf_opendata",
            "allowed",
            "ECMWF open data, CC BY 4.0.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data",),
            "2026-10-28",
        ),
        CommercialUse(
            "dwd_icon_wave",
            "allowed",
            "The DWD's open data is under CC BY 4.0. Here it comes through Open-Meteo's free API, which is not: the "
            "marine block stays forbidden while it does.",
            (_DWD_LEGAL_NOTICE,),
        ),
        CommercialUse(
            "cams",
            "allowed",
            "Licence to use Copernicus products: any lawful use (including commercial) with the credit of clauses 5.1.1 and 5.1.2 "
            "('Contains modified Copernicus Atmosphere Monitoring Service information [Year]') and the non-responsibility "
            "notice of clause 5.1.3. Here it comes through Open-Meteo's free API, which is non-commercial only.",
            (
                "https://apps.ecmwf.int/datasets/licences/cams",
                "https://object-store.os-api.cci2.ecmwf.int/cci2-prod-catalogue/licences/licence-to-use-copernicus-products/"
                "licence-to-use-copernicus-products_b4b9451f54cffa16ecef5c912c9cebd6979925a956e3fa677976e0cf198c2c18.pdf",
            ),
            "2026-12-20",
        ),
        CommercialUse(
            "glofas",
            "not_verified",
            "The terms of the GloFAS data themselves were not read.",
            ("https://open-meteo.com/en/docs/flood-api",),
        ),
        CommercialUse(
            "met_norway",
            "allowed",
            "NLOD 2.0 and CC BY 4.0. The terms of service (identification, cache, rate) still apply.",
            ("https://api.met.no/doc/License", "https://api.met.no/doc/TermsOfService"),
        ),
        CommercialUse(
            "rainviewer",
            "forbidden",
            "The API is for personal and educational use only.",
            ("https://www.rainviewer.com/api.html",),
        ),
        CommercialUse(
            "usgs",
            "allowed",
            "USGS-authored data is in the U.S. public domain.",
            ("https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits",),
        ),
        CommercialUse(
            "usgs_volcano",
            "not_verified",
            "The API page states no licence; the general USGS policy presumably applies to the alert levels. The volcano numbers come "
            "from the Smithsonian's Global Volcanism Program, whose terms could not be read.",
            ("https://volcanoes.usgs.gov/vsc/api/",),
            "2026-12-20",
        ),
        CommercialUse(
            "emsc",
            "allowed",
            "CC BY 4.0. Mirroring or bulk copying of the database needs written permission.",
            ("https://www.seismicportal.eu/terms.html",),
        ),
        CommercialUse(
            "gdacs",
            "not_verified",
            "No reuse licence found on the terms page.",
            ("https://data.gdacs.org/About/termofuse.aspx",),
        ),
        CommercialUse(
            "noaa_nws",
            "allowed",
            "Public domain, unless noted otherwise. No altered content presented as official, no suggested endorsement.",
            (_NWS_DISCLAIMER,),
        ),
        CommercialUse(
            "noaa_nhc",
            "allowed",
            "Public domain, unless marked otherwise. No altered content presented as official.",
            ("https://www.nhc.noaa.gov/disclaimer.shtml",),
        ),
        CommercialUse(
            "jtwc",
            "allowed",
            "Public information that \"may be freely distributed or copied\" (17 U.S.C. 403 notice for works made mostly of its material; "
            "no altered content presented as copyrighted). Its notice says the products are intended for U.S. government agencies. "
            "Read on an archived copy: the live pages answered 403 from here.",
            ("https://www.metoc.navy.mil/jtwc/html/notices.html",),
            read_on="2026-12-01",
        ),
        CommercialUse(
            "noaa_tsunami",
            "allowed",
            "Public domain, by the NWS disclaimer that tsunami.gov links to.",
            (_NWS_DISCLAIMER,),
        ),
        CommercialUse(
            "noaa_swpc",
            "allowed",
            "Public domain by the NWS policy, to which the SWPC's data access page refers; directive NWS 10-1101 describes the SWPC's "
            "products as products of the NWS. No altered content presented as official, no suggested endorsement.",
            ("https://www.spaceweather.gov/content/data-access", _NWS_DISCLAIMER, "https://www.weather.gov/media/directives/010_pdfs/pd01011001curr.pdf"),
            "2026-12-20",
        ),
        CommercialUse(
            "nasa_eclipses",
            "allowed",
            "The eclipse site's copyright page: NASA material is not protected by copyright unless noted and may be reproduced "
            "without further permission. Each page grants reproduction of the data with the acknowledgment, which is the credit.",
            (
                "https://eclipse.gsfc.nasa.gov/SEpubs/copyright.html",
                "https://eclipse.gsfc.nasa.gov/SEbeselm/SEbeselm2001/SE2027Aug02Tbeselm.html",
            ),
            "2026-10-28",
        ),
        CommercialUse(
            "iers_eop",
            "allowed",
            "The Earth orientation data of the IERS Rapid Service/Prediction Center are published by the US Naval Observatory with "
            "'Distribution Statement A. Approved for public release: distribution unlimited'. No licence text names commercial use; "
            "only the delta-T of each eclipse, computed from them, is bundled.",
            ("https://maia.usno.navy.mil/products/bulletin-a", "https://datacenter.iers.org/data/9/finals2000A.all"),
            "2026-11-29",
        ),
        CommercialUse(
            "ecmwf_ens",
            "allowed",
            "ECMWF open data, CC BY 4.0. Here it comes through Open-Meteo's free Ensemble API, which is non-commercial only.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://open-meteo.com/en/docs/ensemble-api"),
            "2026-11-29",
        ),
        CommercialUse(
            "hourly_rain_chance",
            "allowed",
            "ECMWF open data, CC BY 4.0, whose changes must be said: the credit says that the figure is corrected by Vigie. Read on a "
            "self-hosted Open-Meteo only, never on its free API. The measures it was fitted on are Météo-France's, Licence Ouverte 2.0.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-horaires"),
            "2026-12-25",
        ),
        CommercialUse(
            "rain_of_several_models",
            "allowed",
            "Météo-France's models: Licence Ouverte 2.0. ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit "
            "does. NOAA's: public domain. Read on a self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-25",
        ),
        CommercialUse(
            "temperature_of_several_models",
            "allowed",
            "Météo-France's models: Licence Ouverte 2.0. ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit "
            "does. NOAA's: public domain. The British model of the mean in shadow (CC BY-SA) is not in it. Read on a self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-26",
        ),
        CommercialUse(
            "temperature_of_two_models",
            "allowed",
            "ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit does. NOAA's: public domain. Read on a "
            "self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-30",
        ),
        CommercialUse(
            "temperature_of_the_week",
            "allowed",
            "ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit does. NOAA's: public domain. Read on a "
            "self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-30",
        ),
        CommercialUse(
            "icon_certainty",
            "allowed",
            "ECMWF's open data: CC BY 4.0, whose changes must be said, as the credit does. Read by a program beside the API in Open-Meteo's archive "
            "on AWS, open data under CC BY 4.0 too, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://github.com/open-meteo/open-data"),
            "2026-12-31",
        ),
        CommercialUse(
            "wind_direction_of_several_models",
            "allowed",
            "Météo-France's models: Licence Ouverte 2.0. ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit "
            "does. Read on a self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-26",
        ),
        CommercialUse(
            "gusts_of_several_models",
            "allowed",
            "Météo-France's models: Licence Ouverte 2.0. ECMWF's and the DWD's open data: CC BY 4.0, whose changes must be said, as the credit "
            "does. Read on a self-hosted Open-Meteo only, never on its free API.",
            ("https://www.ecmwf.int/en/forecasts/datasets/open-data", "https://www.dwd.de/EN/service/legal_notice/legal_notice.html"),
            "2026-12-30",
        ),
        CommercialUse(
            "era5",
            "allowed",
            "Copernicus licence: any lawful use (including commercial) with the credit 'Generated using Copernicus Climate Change "
            "Service information [Year]'. Here it comes through Open-Meteo's free Historical API, which is non-commercial only.",
            ("https://cds.climate.copernicus.eu/licences", "https://open-meteo.com/en/docs/historical-weather-api"),
            "2026-11-29",
        ),
        CommercialUse(
            "nasa_firms",
            "not_verified",
            "No licence is named. NASA's policy is the full and open sharing of its data; commercial use is not stated.",
            ("https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-information-guidance",),
        ),
        CommercialUse(
            "nasa_gibs_imerg",
            "allowed",
            "CC0 / U.S. Government public domain (NASA ESDIS Data Use Guidance, read on 2026-11-22: unless marked with a "
            "use restriction, data provided from a NASA-led mission are licensed as Creative Commons Zero (CC0) with no "
            "restrictions on reuse, provided NASA is acknowledged and no endorsement is implied).",
            (
                "https://www.earthdata.nasa.gov/engage/open-data-services-software-policies/data-use-guidance",
                "https://nasa-gibs.github.io/gibs-api-docs/",
            ),
            "2026-11-22",
        ),
        CommercialUse(
            "meteoalarm",
            "allowed",
            "Terms equivalent to CC BY 4.0 for the warnings, no non-commercial clause (section 5, read in full). It asks for: an altered "
            "warning given with the original one, the credit (the national service for a single country), the time of issue, a link to "
            "meteoalarm.org, a delay under 5 minutes on average and 10 at most, and the disclaimer word for word. What this API does of it: the rows of its feeds above.",
            ("https://www.meteoalarm.org/en/live/page/terms-and-conditions",),
            "2026-12-20",
        ),
        CommercialUse(
            "dwd_warnings",
            "allowed",
            "CC BY 4.0, the source acknowledged. An altered warning must lose the DWD's name.",
            (_DWD_LEGAL_NOTICE,),
        ),
        CommercialUse(
            "eccc_alerts",
            "allowed",
            "ECCC Data Services End-use Licence 2.1.1, section 1: a licence to use the Information \"including for commercial purposes\". "
            "A weather alert is reproduced with no alteration of its content or intent, the source acknowledged, and no official "
            "status or endorsement suggested (sections 2, 3 and 5).",
            ("https://eccc-msc.github.io/open-data/licence/readme_en/",),
            "2026-11-30",
        ),
        CommercialUse(
            "knmi_warnings",
            "allowed",
            "The datasets KNMI-public-weather-warnings and maritime-warnings are under CC BY 4.0. The fair use policy of the KNMI Data "
            "Platform: \"The data is free to use, also commercially, but not without conditions\": KNMI credited, derived data said to be "
            "ours, no endorsement suggested; the key stays on the server.",
            (
                "https://dataplatform.knmi.nl/dataset/knmi-public-weather-warnings-1-0",
                "https://dataplatform.knmi.nl/dataset/maritime-warnings-1-0",
                "https://developer.dataplatform.knmi.nl/fair-use",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "smhi_warnings",
            "allowed",
            "The terms of the impact-based warnings and messages (in force since 2021-10-26): free to use, \"även för kommersiella "
            "ändamål\" (also for commercial purposes); \"Informationen får inte ändras och källan till informationen skall alltid "
            "anges\" (the information must not be changed, and its source must always be given).",
            ("https://www.smhi.se/data/oppna-data/information-om-oppna-data/villkor-for-anvandning",),
            "2026-11-30",
        ),
        CommercialUse(
            "metservice_alerts",
            "not_verified",
            "The feed says CC BY 4.0; the website terms it links to allow personal use only.",
            ("https://alerts.metservice.com/cap/rss", "https://about.metservice.com/web-terms-of-use"),
        ),
        CommercialUse(
            "geosphere_warnings",
            "allowed",
            "The dataset warnungen v1 (the Warn API) is under CC BY 4.0, as its page and the licence of the API's specification say; "
            "the page lists it as an EU High-Value Dataset (meteorological, weather alerts). CC BY 4.0 allows commercial use with "
            "the credit.",
            (
                "https://data.hub.geosphere.at/en/dataset/warnungen-v1",
                "https://openapi.hub.geosphere.at/warnapi/v1/openapi.json",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "warnings_met_norway",
            "allowed",
            "NLOD 2.0 and CC BY 4.0, stated in the copyright element of its warnings feed and on its licence page, with the credit "
            "\"Data from MET Norway\".",
            ("https://alert.met.no/feed?lang=en", "https://api.met.no/doc/License"),
            "2026-11-30",
        ),
        CommercialUse(
            "warnings_nve",
            "allowed",
            "NLOD and CC BY 4.0, stated in the copyright element of its warnings feed.",
            ("https://cap.nve.no/",),
            "2026-11-30",
        ),
        CommercialUse(
            "warnings_fmi",
            "allowed",
            "CC BY 4.0: the FMI's open data licence, and the rights element of its warnings feed (\"Licensed under Creative Commons BY "
            "4.0\").",
            ("https://en.ilmatieteenlaitos.fi/open-data-licence", "https://alerts.fmi.fi/cap/feed/atom_en-GB.xml"),
            "2026-11-30",
        ),
        CommercialUse(
            "warnings_met_eireann",
            "allowed",
            "Met Éireann Custom Open Data Licence: free to copy and redistribute \"even commercially\", the material content of the "
            "warnings not altered and the warnings kept up to date, expired ones removed.",
            ("https://data.gov.ie/en_GB/dataset/weather-warnings", "https://www.met.ie/about-us/specialised-services/open-data"),
            "2026-11-30",
        ),
        CommercialUse(
            "warnings_dhmz",
            "not_verified",
            "The DHMZ's page names the Open Licence of the Republic of Croatia and asks only that the DHMZ be named; the text of the "
            "licence is drawn by JavaScript and was not read.",
            ("https://meteo.hr/proizvodi.php?section=podaci&param=xml_korisnici", "https://data.gov.hr/open-licence-republic-croatia"),
            "2026-11-30",
        ),
        CommercialUse(
            "wmo_swic",
            "not_verified",
            "Each national service has its own terms (app/collectors/swic_terms.py); they were not reviewed for "
            "commercial use one by one.",
            ("https://severeweather.wmo.int/note.html",),
        ),
        CommercialUse(
            "gem_faults",
            "allowed",
            "CC BY-SA 4.0: commercial use allowed, and data derived from it stays under the same licence.",
            ("https://github.com/GEMScienceTools/gem-global-active-faults",),
        ),
        CommercialUse(
            "vigicrues",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the source and the date of the data named.",
            ("https://www.etalab.gouv.fr/licence-ouverte-open-licence/",),
        ),
        CommercialUse(
            "vigieau",
            "allowed",
            "Licence Ouverte 2.0 (Etalab) on VigiEau open datasets (source and date named; prefectural decrees in RAA are authoritative; the API dataservice page leaves licence unset).",
            (
                "https://www.data.gouv.fr/datasets/donnee-secheresse-vigieau",
                "https://www.data.gouv.fr/datasets/vigieau-arretes-secheresse-en-vigueur",
                "https://www.data.gouv.fr/dataservices/api-vigieau",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "gaspar_catnat",
            "allowed",
            "Licence Ouverte 2.0 (Etalab, lov2) on data.gouv.fr for both the TACCT GASPAR CatNat dataset and DINUM/Etalab API Découpage Administratif (source and date named; TACCT extraction is not live GASPAR/Géorisques and Journal officiel decrees remain authoritative).",
            (
                "https://www.data.gouv.fr/datasets/arretes-de-catastrophe-naturelle-par-commune",
                "https://www.data.gouv.fr/dataservices/api-decoupage-administratif-api-geo",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "slf_avalanche",
            "allowed",
            "CC BY 4.0 on SLF Data Service (visible source attribution to WSL Institute for Snow and Avalanche Research SLF with link to www.slf.ch required; infrastructure must not be overloaded).",
            (
                "https://www.slf.ch/en/services-and-products/slf-data-service/",
                "https://aws.slf.ch/api/bulletin/caaml/en/geojson",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "meteofrance_bra",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://www.data.gouv.fr/datasets/archive-des-bulletins-avalanches",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-16",
        ),
        CommercialUse(
            "nve_avalanche",
            "allowed",
            "NLOD, stated on the page of NVE's avalanche API, which allows any use, commercial included, with the credit NVE asks for "
            "(\"Varsler fra Snøskredvarslingen i Norge og www.varsom.no\"), a reference to the licence and the changes made said.",
            ("https://api.nve.no/doc/snoeskredvarsel/", "https://data.norge.no/nlod/en/2.0"),
            "2026-11-30",
        ),
        CommercialUse(
            "euregio_avalanche",
            "allowed",
            "CC BY 4.0 DEED on Avalanche.report Open Data (Tirol, Südtirol, Trentino CAAML v6 bulletins; EAWS micro-region boundaries are CC0 1.0 Universal).",
            (
                "https://avalanche.report/content/more/open-data/en.html",
                "https://static.avalanche.report/bulletins/latest/EUREGIO_en_CAAMLv6.json",
                "https://gitlab.com/eaws/eaws-regions/-/raw/master/LICENSE",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "meteofrance_vigilance",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://www.data.gouv.fr/datasets/675bf4442d16a89b0a767b24",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "meteofrance_climate",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://www.data.gouv.fr/datasets/fiches-climatologiques",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-17",
        ),
        CommercialUse(
            "meteofrance_stations",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://www.data.gouv.fr/datasets/66ebf2cb9dd6916802ae90a1",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "meteofrance_station_names",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://www.data.gouv.fr/datasets/66ebf2cb9dd6916802ae90a1",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-21",
        ),
        CommercialUse(
            "meteofrance_piaf",
            "not_verified",
            "Free of charge on the Météo-France portal (its catalogue says PAYANT: Non); the catalogue entry names no licence, "
            "and the terms of this API were not read.",
            ("https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/aa174208-b051-4c95-af8f-dd52241a4d06",),
            "2026-11-16",
        ),
        CommercialUse(
            "meteofrance_piaf_tiles",
            "not_verified",
            "Same PIAF API on the Météo-France portal (its catalogue says PAYANT: Non); the catalogue entry names no licence, "
            "and the terms of this API were not read.",
            ("https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/aa174208-b051-4c95-af8f-dd52241a4d06",),
            "2026-11-22",
        ),
        CommercialUse(
            "meteofrance_weather",
            "not_verified",
            "The models (AROME, ARPEGE) are Météo-France's, published as open data; the files this API reads are the ones an Open-Meteo "
            "server synchronises from Open-Meteo's own bucket (processed by Open-Meteo, whose terms for those files were not read for "
            "this source), and the weather code is Open-Meteo's calculation from ARPEGE. Open-Meteo's terms for its free API are in "
            "the `open_meteo` entry; self-hosting the server is said to allow commercial use there.",
            ("https://open-meteo.com/en/terms",),
            "2026-10-20",
        ),
        CommercialUse(
            "meteofrance_radar",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the 'Package Radar' dataset of Météo-France on data.gouv.fr states it (the radar mosaics are "
            "the content of that package): any use, commercial included, with the source named. The page of the API itself "
            "(DonneesPubliquesRadar) names no licence, only 'Source : Météo-France', and was not read beyond its catalogue entry.",
            (
                "https://www.data.gouv.fr/datasets/package-radar/informations",
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/fd7d27d0-9f8e-491a-94ce-8d281edb201d",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_radar_nowcast",
            "allowed",
            "The radar mosaic of the 'meteofrance_radar' entry (Licence Ouverte 2.0, as the 'Package Radar' dataset states it; not read "
            "again for this entry). The rain of the next 30 minutes is Vigie's own calculation from it, credited as such, so that it is "
            "not taken for a Météo-France forecast; the latest image it starts from is named by its time.",
            (
                "https://www.data.gouv.fr/datasets/package-radar/informations",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "eumetnet_opera_radar",
            "allowed",
            "CC BY 4.0: the Open Radar Data documentation says EUMETNET holds the rights of the OPERA composites and 'has decided to "
            "distribute these products under the CC BY 4.0 license', and each file says CC BY 4.0. Read anonymously through MeteoGate's "
            "API, which the same documentation calls not recommended for permanent use without a key; MeteoGate's own terms of service "
            "were not read. A written confirmation of the commercial use is still to be asked of EUMETNET.",
            (
                "https://eumetnet.github.io/openradardata-documentation/1-ORD-API-overview/",
                "https://creativecommons.org/licenses/by/4.0/",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "eccc_radar",
            "allowed",
            "ECCC Data Server End-use Licence: a licence to use the Information 'including for commercial purposes, subject to the terms "
            "below', with the sentence of attribution it gives when no other is asked (in the credit). The images are read back into rain "
            "classes and drawn in Vigie's colours, which the credit says.",
            ("https://eccc-msc.github.io/open-data/licence/readme_en/",),
            "2026-11-30",
        ),
        CommercialUse(
            "towns_list",
            "allowed",
            "A list chosen by Vigie from sources that allow it: the list of communes of data.gouv.fr (Licence Ouverte 2.0, as the "
            "dataset states it), Natural Earth's populated places (public domain, as its terms page states it), the places of "
            "OpenStreetMap that the tiles of the site's base map carry (ODbL 1.0: any use, with the credit, and a database made from it is "
            "shared under the ODbL too, the list of towns is), and the beaches and ski areas of France of Vigie's own catalogues (the IGN's "
            "BD TOPO, Licence Ouverte 2.0, and OpenStreetMap, ODbL 1.0: the lines `ign_bdtopo` and `osm_beaches_ski`). Only the names, the "
            "positions, the populations and the identifiers of the places are kept; the weather given with them has its own lines.",
            (
                "https://www.data.gouv.fr/datasets/liste-des-communes-de-france-code-insee-codes-postaux-epci-population-superficie-62-indicateurs",
                "https://www.naturalearthdata.com/about/terms-of-use/",
                "https://www.openstreetmap.org/copyright",
                "https://www.data.gouv.fr/datasets/bd-topo-r",
            ),
            "2026-12-19",
        ),
        CommercialUse(
            "meteofrance_overseas",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the licence document of the PaquetAROME-OM API on Météo-France's portal states it (read on 2026-11-18): "
            "reuse, commercial included, with the source named, the date of the last update given (the run) and the data not altered. The weather code "
            "is worked out by Vigie from the rain and the cloud cover, and says so in the credit.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/a048fffe-3c6f-41f6-97c8-35e8fb0cea2b/documents/c887eb90-20fa-44fb-93c1-7d8b42439b86/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_shortterm",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the licence document of the AROME-PI API on Météo-France's portal states it (read on 2026-11-18): "
            "reuse, commercial included, with the source named, the date of the last update given (the run) and the data not altered. The levels "
            "(strong gusts, reduced visibility) and the kinds of precipitation are worked out by Vigie.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/5b715300-4f8e-46a0-9e45-feceece08280/documents/ee8ea595-7308-4f4f-9033-009a7ca2193e/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_station_daily",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the licence document of the daily climatological data API (DPClim) on Météo-France's portal states it "
            "(read on 2026-11-18): reuse, commercial included, with the source named, the date of the data given and the data not altered. A measure "
            "Météo-France marks doubtful is left out, never altered.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/a5935def-80ae-4e7e-83bc-3ef622f0438d/documents/791f6e6d-8aea-4880-ae5c-8147e8a32402/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_forests",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the licence document of the Météo des forêts API (DPMeteoForets) on Météo-France's portal states it "
            "(read on 2026-11-18): reuse, commercial included, with the source named, the date of the data given and the data not altered. The "
            "department of a position is found by Vigie.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/1cf1b13b-19e5-4d02-830b-4fe99c2758bb/documents/0abc6c75-567c-4b22-b387-c723405e423d/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_snow_model",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the page of the dataset on data.gouv.fr states it (read on 2026-11-29): reuse, commercial included, "
            "with the source named, the date of the data given and the data not altered. The massif of a position and a depth between two levels "
            "are worked out by Vigie and said so (derived).",
            (
                "https://www.data.gouv.fr/datasets/68243ea47db32bb739936ef7",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "meteofrance_nivo",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the page of the dataset on data.gouv.fr states it (read on 2026-11-29): reuse, commercial included, "
            "with the source named, the date of the data given and the data not altered. The choice of the station and its distance are Vigie's.",
            (
                "https://www.data.gouv.fr/datasets/68aeced879316c333d564f95",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "meteofrance_snow_posts",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the page of the dataset on data.gouv.fr states it (read on 2026-12-26): reuse, commercial "
            "included, with the source named, the date of the data given and the data not altered. The choice of the posts and their "
            "distance are Vigie's.",
            (
                "https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-12-26",
        ),
        CommercialUse(
            "georisques",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the terms of use of Géorisques state it (CGU, « Propriété intellectuelle », read on 2026-11-29): "
            "the public data the service delivers are under the Licence Ouverte V2.0, which allows reuse, commercial included, with their "
            "author and the date of their last update named. Data the State does not own are marked by Géorisques and need their owner's "
            "leave: none is marked in the answers Vigie reads (read on 2026-11-29). The Seveso counts and distances are Vigie's.",
            (
                "https://www.georisques.gouv.fr/cgu",
                "https://www.georisques.gouv.fr/mentions-legales",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "asnr_nuclear_notices",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the page of the dataset \"Flux RSS de l'Autorité de sûreté nucléaire et de radioprotection\" on "
            "data.gouv.fr states it (read on 2026-12-01, its licence `lov2` through the data.gouv.fr API): reuse, commercial included, with "
            "the source named and the date of the data given. The feed is listed there at the address of the ASN (asn.fr/rss/...) and is read at "
            "the address of the ASNR's site (reglementation-controle.asnr.fr/rss/...), which answers the same notices; that the second is under "
            "the same licence is **not verified** on a page of the ASNR. The positions of the sites are EDF's open data (Licence Ouverte 2.0) "
            "and Wikidata (CC0); the site named and the INES level are Vigie's reading of the words.",
            (
                "https://www.data.gouv.fr/datasets/flux-rss-de-lautorite-de-surete-nucleaire-et-de-radioprotection",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
                "https://opendata.edf.fr/datasets/centrales-de-production-nucleaire-edf",
            ),
            "2026-12-01",
        ),
        CommercialUse(
            "hubeau_hydrometry",
            "allowed",
            "Licence Ouverte (Etalab), as the terms of use of Hub'Eau state it (read on 2026-11-29): reuse free, commercial included, with the "
            "author of the dataset named. No quota is published; the terms ask to filter and compress the requests. The trend and the month mean "
            "are Vigie's.",
            ("https://hubeau.eaufrance.fr/page/conditions-generales", "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"),
            "2026-11-29",
        ),
        CommercialUse(
            "hubeau_piezometry",
            "allowed",
            "Licence Ouverte (Etalab), as the terms of use of Hub'Eau state it (read on 2026-11-29): reuse free, commercial included, with the "
            "author of the dataset named. The level of the season is Vigie's.",
            ("https://hubeau.eaufrance.fr/page/conditions-generales", "https://www.etalab.gouv.fr/licence-ouverte-open-licence/"),
            "2026-11-29",
        ),
        CommercialUse(
            "meteofrance_sim",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the page of the dataset on data.gouv.fr states it (read on 2026-11-29): reuse, commercial included, "
            "with the source named, the date of the data given and the data not altered. The cell of a position and the class of the index are "
            "Vigie's and said so (derived).",
            (
                "https://www.data.gouv.fr/datasets/donnees-changement-climatique-sim-quotidienne",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "atmo_pollen",
            "not_verified",
            "ODbL, as Atmo France's terms of use (version of 2025-04-02) and the dataset page state it: the ODbL allows commercial use with the "
            "credit and the share-alike of a derived database. But the terms say nothing of commercial use and also forbid using the files to "
            "build a documentary database or to rebuild the original files, which the ODbL would allow: to clear with Atmo France before anything "
            "commercial.",
            (
                "https://www.atmo-france.org/article/conditions-generales-dutilisation",
                "https://www.data.gouv.fr/datasets/indice-pollen",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "madininair_sargassum",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as Madininair's terms of use of its API and the description of the API state it (read on "
            "2026-11-29): free reuse, commercial included, with the source named (\"Source : Madininair – Observatoire de la qualité de l'air "
            "en Martinique\"). The distance to the commune of a site and the English words of the levels are Vigie's and said so (derived).",
            (
                "https://www.madininair.fr/Conditions-d-utilisation-api",
                "https://api-madininair.fr/api/docs",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "meteofrance_ensemble",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the licence document of each of the two APIs on Météo-France's portal (PE-AROME and PE-ARPEGE, "
            "read on 2026-11-18) says the data are under it and that the reuse, commercial included, needs the source named, the date of the last "
            "update given (the run) and the data not altered or their meaning distorted. The PE-ARPEGE probabilities are counted by Vigie among "
            "the 35 members; the credit says so.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/435d98d5-173c-4e0f-ba75-6fa28c7de868/documents/e35741d2-177e-4cc5-84cb-c9326e81815a/content",
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/b3f3f4c9-5289-4c02-97d0-29c7570e83b1/documents/eb0fc7a2-4a86-4583-ae93-1bc27e5f343f/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_uv",
            "not_verified",
            "Free of charge on the Météo-France portal; the API's own description names the source ('Source : Météo-France') and no "
            "licence, and its terms were not read. The UV index of the current hour is calculated by Vigie.",
            ("https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/274043ad-73a8-4713-9cba-cb34fce8b746/swagger",),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_wind_field",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the licence documents of the AROME and ARPEGE APIs on Météo-France's portal (read on 2026-11-22) "
            "grant a free, non-exclusive reuse, commercial included, with the source and the date of the last update (the run) named and "
            "the data neither altered nor their meaning distorted. Vigie serves every 2nd node after a light smoothing and says so in the credit."
            " When the portal fails, the AROME grid comes from Météo-France's \"Paquets AROME\" on data.gouv.fr, under the same licence (read on 2026-11-30).",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/68b02250-382e-46b7-916d-87743b1c08cc/documents/e3ca367b-e3e6-4bf6-9e23-31b6bd837cf3/content",
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/c1f60973-310f-4ec0-961d-f15fa66372c4/documents/8d176a36-6524-40cc-aebf-9c61e64c7674/content",
                "https://www.data.gouv.fr/datasets/paquets-arome-resolution-0-025deg",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "meteofrance_cloud_field",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the licence document of the AROME API on Météo-France's portal (read on 2026-11-29) grants a free, "
            "non-exclusive reuse, commercial included, with the source and the date of the last update (the run) named and the data neither "
            "altered nor their meaning distorted. Vigie serves every 2nd node as percentages in an image and says so in the credit."
            " When the portal fails, the AROME grid comes from Météo-France's \"Paquets AROME\" on data.gouv.fr, under the same licence (read on 2026-11-30).",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/68b02250-382e-46b7-916d-87743b1c08cc/documents/e3ca367b-e3e6-4bf6-9e23-31b6bd837cf3/content",
                "https://www.data.gouv.fr/datasets/paquets-arome-resolution-0-025deg",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "meteofrance_rain_nowcast",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), as the licence document of the AROME-PI API on Météo-France's portal states it (read on 2026-11-18): "
            "reuse, commercial included, with the source named, the date of the last update given (the run) and the data not altered. "
            "Vigie averages the nodes by blocks and draws intensity classes, and says so in the credit.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/5b715300-4f8e-46a0-9e45-feceece08280/documents/ee8ea595-7308-4f4f-9033-009a7ca2193e/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-18",
        ),
        CommercialUse(
            "meteofrance_lightning",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the licence document of the AROME API on Météo-France's portal (read on 2026-11-29) grants a free, "
            "non-exclusive reuse, commercial included, with the source and the date of the last update (the run) named and the data neither "
            "altered nor their meaning distorted. Vigie gives the largest value of an area of about 30 km per 100 km2 and its own levels, and says so in the credit.",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/68b02250-382e-46b7-916d-87743b1c08cc/documents/e3ca367b-e3e6-4bf6-9e23-31b6bd837cf3/content",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-29",
        ),
        CommercialUse(
            "meteofrance_rain_field",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): the licence documents of the AROME and ARPEGE APIs on Météo-France's portal (read on 2026-11-22) "
            "grant a free, non-exclusive reuse, commercial included, with the source and the date of the last update (the run) named and "
            "the data neither altered nor their meaning distorted. Vigie renders every 2nd node in Web Mercator intensity classes and says so in the credit."
            " When the portal fails, the AROME grid comes from Météo-France's \"Paquets AROME\" on data.gouv.fr, under the same licence (read on 2026-11-30).",
            (
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/68b02250-382e-46b7-916d-87743b1c08cc/documents/e3ca367b-e3e6-4bf6-9e23-31b6bd837cf3/content",
                "https://portail-api.meteofrance.fr/api/am/devportal/v3/apis/c1f60973-310f-4ec0-961d-f15fa66372c4/documents/8d176a36-6524-40cc-aebf-9c61e64c7674/content",
                "https://www.data.gouv.fr/datasets/paquets-arome-resolution-0-025deg",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "meteofrance_buoys",
            "allowed",
            "Licence Ouverte 2.0 (Etalab), the licence of the portal's Observation API, which serves the buoys: any use, commercial "
            "included, with the source and the date of the data named, the data neither altered nor misrepresented.",
            ("https://portail-api.meteofrance.fr/web/fr/DonneesPubliquesObservation/licence",),
            "2026-12-20",
        ),
        CommercialUse(
            "meteofrance_obs",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source and the date of the data named.",
            (
                "https://portail-api.meteofrance.fr/web/fr/api/PaquetObs",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "meteoswiss_smn",
            "allowed",
            "MeteoSwiss's open data may be reused without restriction, even commercially, under CC BY 4.0, naming the source "
            "(\"Source: MeteoSwiss\") without suggesting that MeteoSwiss supports the use; excessive access is forbidden (one file "
            "for every station, read once every 10 minutes).",
            (
                "https://opendatadocs.meteoswiss.ch/general/terms-of-use",
                "https://opendatadocs.meteoswiss.ch/a-data-groundbased/a1-automatic-weather-stations",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "dwd_lightning",
            "allowed",
            "The capabilities of the DWD's GeoServer name https://www.dwd.de/copyright as its access constraints: CC BY 4.0 with a "
            "source note, which allows commercial use. EUMETSAT, whose Lightning Imager saw the flashes, grants its derived products under "
            "CC BY 4.0 too, whenever they are made available, with its own attribution (Data Policy, articles 4 to 6).",
            (
                "https://www.dwd.de/copyright",
                "https://www-cdn.eumetsat.int/files/2026-01/45173%20-%20Data_Policy.pdf",
            ),
            "2026-12-23",
        ),
        CommercialUse(
            "eumetsat_cloud_mask",
            "allowed",
            "EUMETSAT's Data Policy (amended on 2025-11-25, articles 4 to 6) grants the derived products of Meteosat's imager under "
            "CC BY 4.0, which allows commercial use, with the attribution shown. The cloud mask is one of them by our reading: the "
            "policy names the group, not the product. No page read limits or allows by name a regular automatic reading of "
            "EUMETView: this API sends one request every 15 minutes.",
            (
                "https://www-cdn.eumetsat.int/files/2026-01/45173%20-%20Data_Policy.pdf",
                "https://user.eumetsat.int/resources/user-guides/data-registration-and-licensing",
            ),
            "2026-12-26",
        ),
        CommercialUse(
            "dwd_rain_forecast",
            "allowed",
            "The DWD's legal notice: all its open spatial data, which include any weather information with a location, may be reused under "
            "CC BY 4.0 with a source note; CC BY 4.0 allows commercial use. The open data server needs no registration.",
            (
                "https://www.dwd.de/EN/service/legal_notice/legal_notice.html",
                "https://opendata.dwd.de/README.txt",
            ),
            "2026-12-24",
        ),
        CommercialUse(
            "noaa_gfs",
            "allowed",
            "NOAA's data in the Registry of Open Data on AWS are open to the public and can be used as desired; NOAA asks to be named for "
            "unmodified data, that modified data are not said to be NOAA's, and that no endorsement is suggested.",
            ("https://registry.opendata.aws/noaa-gfs-bdp-pds/",),
            "2026-12-23",
        ),
        CommercialUse(
            "dwd_stations",
            "allowed",
            "The DWD's legal notice: all its freely accessible geodata, which include all its weather information with a location, "
            "may be reused under CC BY 4.0 with a source note; CC BY 4.0 allows commercial use. The open data server needs no "
            "registration.",
            (
                "https://www.dwd.de/DE/service/rechtliche_hinweise/rechtliche_hinweise_node.html",
                "https://opendata.dwd.de/README.txt",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "geosphere_tawes",
            "allowed",
            "GeoSphere Austria: the data of its Data Hub that needs no authentication, the dataset TAWES included, is under "
            "CC BY 4.0, which allows commercial use. The API allows 5 requests a second and 240 an hour (one request every 10 "
            "minutes, the list of the stations once a day).",
            (
                "https://data.hub.geosphere.at/dataset/tawes-v1-10min",
                "https://dataset.api.hub.geosphere.at/v1/docs/user-guide/license.html",
                "https://dataset.api.hub.geosphere.at/v1/docs/user-guide/request-limit.html",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "dmi_stations",
            "allowed",
            "DMI's open data is under CC BY 4.0, commercial use included, crediting DMI. Since 2 December 2025 the API needs no "
            "key; its fair use asks to request only the data needed (three filtered requests every 10 minutes, the list of the "
            "stations once a day).",
            (
                "https://www.dmi.dk/friedata/dokumentation/terms-of-use",
                "https://www.dmi.dk/friedata/dokumentation/authentication",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "fmi_stations",
            "allowed",
            "FMI's open data is under CC BY 4.0, which allows commercial use. The download service allows 20,000 requests a day "
            "and 600 every 5 minutes (one request every 10 minutes).",
            (
                "https://en.ilmatieteenlaitos.fi/open-data-licence",
                "https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "dmi_sea_level",
            "allowed",
            "DMI's open data is under CC BY 4.0, commercial use included, crediting DMI and saying what was changed (the unit). The "
            "API needs no key and allows 500 requests every 5 seconds (two requests every 10 minutes, the list of the gauges once a "
            "day).",
            (
                "https://www.dmi.dk/friedata/dokumentation/terms-of-use",
                "https://www.dmi.dk/friedata/dokumentation/faq",
                "https://www.dmi.dk/friedata/dokumentation/oceanographic-observations-data",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "fmi_sea_level",
            "allowed",
            "FMI's open data is under CC BY 4.0, which allows commercial use. The download service allows 20,000 requests a day "
            "and 600 every 5 minutes, shared with FMI's weather stations (one request every 10 minutes).",
            (
                "https://en.ilmatieteenlaitos.fi/open-data-licence",
                "https://en.ilmatieteenlaitos.fi/open-data-manual-fmi-wfs-services",
                "https://en.ilmatieteenlaitos.fi/guidance-to-observations",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "kartverket_sea_level",
            "allowed",
            "Kartverket's water level data is under CC BY 4.0, which allows commercial use, crediting the Norwegian Mapping "
            "Authority, Hydrographic Service. The API needs no registration and publishes no quota; it asks not to poll it "
            "excessively (one request every 10 minutes).",
            (
                "https://kartverket.no/en/api-and-data/tidal-and-water-level-data",
                "https://vannstand.kartverket.no/tideapi_en.html",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "coops_sea_level",
            "allowed",
            "Public domain unless annotated otherwise, \"may be used freely by the public\"; attribution requested, no content "
            "modified and then presented as official. The raw data are preliminary, to be used with caution.",
            ("https://tidesandcurrents.noaa.gov/disclaimers.html",),
            "2026-11-30",
        ),
        CommercialUse(
            "kartverket_tides",
            "allowed",
            "Kartverket's water level data is under CC BY 4.0, which allows commercial use, crediting the Norwegian Mapping "
            "Authority, Hydrographic Service. The API needs no registration and publishes no quota; it asks not to poll it "
            "excessively (two requests a day for a position).",
            (
                "https://kartverket.no/en/api-and-data/tidal-and-water-level-data",
                "https://vannstand.kartverket.no/tideapi_en.html",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "coops_tides",
            "allowed",
            "Public domain unless annotated otherwise, \"may be used freely by the public\"; attribution requested, no content "
            "modified and then presented as official.",
            ("https://tidesandcurrents.noaa.gov/disclaimers.html",),
            "2026-11-30",
        ),
        CommercialUse(
            "eccc_swob",
            "allowed",
            "ECCC Data Servers End-use Licence: a licence to use the Information \"including for commercial purposes\", the source "
            "acknowledged (\"Data Source: Environment and Climate Change Canada\"). The usage policy asks to be told at 86,400 "
            "requests a day or more and to retrieve only the data used (one request every 10 minutes, with only the properties "
            "read).",
            ("https://eccc-msc.github.io/open-data/licence/readme_en/", "https://eccc-msc.github.io/open-data/usage-policy/readme_en/"),
            "2026-11-30",
        ),
        CommercialUse(
            "knmi_stations",
            "allowed",
            "The dataset of KNMI's 10-minute in-situ observations is under CC BY 4.0, which allows commercial use. KNMI's Open Data "
            "API needs a key: a registered key has 1,000 requests an hour (this API asks three every 10 minutes).",
            ("https://dataplatform.knmi.nl/dataset/10-minute-in-situ-meteorological-observations-1-0", "https://developer.dataplatform.knmi.nl/open-data-api"),
            "2026-11-30",
        ),
        CommercialUse(
            "copernicus_mfwam",
            "allowed",
            "Copernicus Marine licence: value-added products and derivative works may be distributed \"for any purpose\", "
            "royalty free, with the credit and the product's DOI. Here it comes through Open-Meteo's free API, which is not: "
            "the surf block stays forbidden while it does.",
            ("https://marine.copernicus.eu/user-corner/service-commitments-and-licence",),
            "2026-10-28",
        ),
        CommercialUse(
            "copernicus_ocean",
            "allowed",
            "Copernicus Marine licence: value-added products and derivative works may be distributed \"for any purpose\", "
            "royalty free, with the credit and the product's DOI. Here it comes through Open-Meteo's free API, which is not: "
            "the surf block stays forbidden while it does. Open-Meteo names Météo-France and Copernicus Marine for the sea "
            "temperature, not a product: the DOI is that of the global 1/12 degree product, not confirmed to be the one behind it.",
            ("https://marine.copernicus.eu/user-corner/service-commitments-and-licence",),
            "2026-11-08",
        ),
        CommercialUse(
            "osm_spots",
            "allowed",
            "ODbL 1.0: any use, with the credit, and a database made from it is shared under the ODbL too (the spot file is).",
            ("https://www.openstreetmap.org/copyright", "https://opendatacommons.org/licenses/odbl/1-0/"),
            "2026-10-28",
        ),
        CommercialUse(
            "gip_littoral_plages",
            "allowed",
            "Licence Ouverte 2.0 (`lov2` on data.gouv.fr, read on 2026-11-15): any use, commercial included, naming the source "
            "and the date.",
            (
                "https://www.data.gouv.fr/datasets/plages-de-nouvelle-aquitaine-1",
                "https://www.pigma.org/fr/dataset/datasets/6870/resource/13842/download/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "shom_ndf",
            "allowed",
            "Licence Ouverte 2.0 d'avril 2017 (read in the ISO 19115 CSW metadata `HOM_GEOL_NATURES_FOND_50.xml`, dated "
            "2025-07-09): any free reuse citing `Shom, 2025. Natures de fond au 1/50 000, https://dx.doi.org/10.17183/HOM_GEOL_NATURES_FOND_50`; "
            "not for navigation.",
            (
                "https://services.data.shom.fr/geonetwork/INSPIRE?service=CSW&version=2.0.2&request=GetRecordById&elementSetName=full&Id=HOM_GEOL_NATURES_FOND_50.xml",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-11-15",
        ),
        CommercialUse(
            "shom_ign_litto3d",
            "allowed",
            "Licence Ouverte 2.0 d'avril 2017 (read in the ISO 19115 CSW metadata of the archives of Litto3D Nouvelle-Aquitaine "
            "2020-2022): any free reuse citing `Shom - IGN, 2025. https://doi.org/10.17183/LITTO3D_NAQ_2020_2022`; not for "
            "navigation.",
            (
                "https://services.data.shom.fr/geonetwork/INSPIRE?service=CSW&version=2.0.2&request=GetRecordById&elementSetName=full&Id=BATHYMETRIE_LITTO3D_NAQ_2020_2022_PREPAQUET_0365_6560.xml",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-12-14",
        ),
        CommercialUse(
            "osm_places",
            "allowed",
            "ODbL 1.0: any use, with the credit, and a database made from it is shared under the ODbL too (the place file is).",
            ("https://www.openstreetmap.org/copyright", "https://opendatacommons.org/licenses/odbl/1-0/"),
            "2026-11-08",
        ),
        CommercialUse(
            "geo_communes",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, with the source and the date of the data.",
            (
                "https://www.data.gouv.fr/dataservices/api-decoupage-administratif-api-geo",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
            ),
            "2026-12-26",
        ),
        CommercialUse(
            "sandre_ports",
            "allowed",
            "Licence Ouverte (`fr-lo`, the dataset page of data.gouv.fr read on 2026-11-08): any use, with the source and the date of the "
            "data. The version of the licence is not stated on the page.",
            ("https://www.data.gouv.fr/datasets/ports-espace-maritime-francais",),
            "2026-11-08",
        ),
        CommercialUse(
            "qsb_bathing",
            "allowed",
            "Licence Ouverte 2.0 (`lov2`, the dataset page of data.gouv.fr read on 2026-11-08): any use, with the source and the date. "
            "TACCT republishes the ministry's results and calculates the class: not the ministry's own file.",
            ("https://www.data.gouv.fr/datasets/qualite-des-sites-de-baignade-1",),
            "2026-11-08",
        ),
        CommercialUse(
            "ign_bdtopo",
            "allowed",
            "Licence Ouverte 2.0 (`lov2`, the BD TOPO page of data.gouv.fr read on 2026-11-28) and the IGN Géoplateforme API terms "
            "of use (`cartes.gouv.fr/cgu/`, version 2024-10-15, read on 2026-12-21): any use, commercial included, with the source "
            "and the date of the data; per-IP fair-use limits apply (30 req/s WFS, 10 req/s routing, no cap on TMS/WMTS).",
            (
                "https://www.data.gouv.fr/datasets/bd-topo-r",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
                "https://cartes.gouv.fr/cgu/",
            ),
            "2026-12-21",
        ),
        CommercialUse(
            "ign_rge_alti",
            "allowed",
            "Licence Ouverte 2.0 (`lov2`, the RGE ALTI page of data.gouv.fr read on 2026-11-29) and the IGN Géoplateforme API terms "
            "of use (`cartes.gouv.fr/cgu/`, version 2024-10-15, read on 2026-12-21): any use, commercial included, with the source "
            "and the date of the data; per-IP fair-use limits apply (5 req/s altimetry, 40 req/s WMS-Raster, 30 req/s WFS).",
            (
                "https://www.data.gouv.fr/datasets/rge-alti-r",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
                "https://cartes.gouv.fr/cgu/",
            ),
            "2026-12-21",
        ),
        CommercialUse(
            "ign_bdtopo_shelters",
            "allowed",
            "Licence Ouverte 2.0 (`lov2`, BD TOPO and RGE ALTI pages on data.gouv.fr) and the IGN Géoplateforme API terms of use "
            "(`cartes.gouv.fr/cgu/`, version 2024-10-15, read on 2026-12-21): any use, commercial included, with the source and the "
            "date of the data; per-IP fair-use limits apply (30 req/s WFS, 5 req/s altimetry).",
            (
                "https://www.data.gouv.fr/datasets/bd-topo-r",
                "https://www.data.gouv.fr/datasets/rge-alti-r",
                "https://www.etalab.gouv.fr/licence-ouverte-open-licence/",
                "https://cartes.gouv.fr/cgu/",
            ),
            "2026-12-22",
        ),
        CommercialUse(
            "osm_beaches_ski",
            "allowed",
            "ODbL 1.0: any use, with the credit, and a database made from it is shared under the ODbL too (the beach and ski area files "
            "are).",
            ("https://www.openstreetmap.org/copyright", "https://opendatacommons.org/licenses/odbl/1-0/"),
            "2026-11-28",
        ),
        CommercialUse(
            "osm_ski_pistes",
            "allowed",
            "ODbL 1.0: any use, with the credit; the bundled derivative piste database stays under ODbL (`app/data/ski-pistes/NOTICE.md`).",
            ("https://www.openstreetmap.org/copyright", "https://opendatacommons.org/licenses/odbl/1-0/"),
            "2026-12-21",
        ),
        CommercialUse(
            "copernicus_dem",
            "allowed",
            "The licence of the Copernicus WorldDEM-90 (COP-DEM-GLO-90-F, \"Full, Free & Open\", read on 2026-11-30 in the licences "
            "document of the Copernicus Data Space Ecosystem) grants free of charge the reproduction, the distribution, the "
            "communication to the public and the adaptation, with no restriction to non-commercial use; it asks for its notice on "
            "modified data, the sentence that the organisations of Copernicus incur no liability, no suggested endorsement, and the "
            "same obligations passed on. Read through Open-Meteo's copy on a server of our own, not its public API, and for the terrain of the "
            "learned rain in the public copy on AWS.",
            (
                "https://dataspace.copernicus.eu/sites/default/files/media/files/2025-06/"
                "copernicus_contributing_mission_data_access_v2_cop_dem_licenses.pdf",
                "https://dataspace.copernicus.eu/explore-data/data-collections/copernicus-contributing-missions/collections-description/COP-DEM",
            ),
            "2026-11-30",
        ),
        CommercialUse(
            "candhis_stations",
            "allowed",
            "Licence Ouverte 2.0 (the dataset page of data.gouv.fr and the Candhis terms, `01_Utilisation.fr.pdf` read on 2026-10-28): any use, "
            "with the source and the date. This is the list of the stations only; the measures are `candhis_tr`.",
            ("https://www.data.gouv.fr/datasets/674ee38cbede289cf234d829", "https://candhis.cerema.fr/doc/01_Utilisation.fr.pdf"),
            "2026-11-09",
        ),
        CommercialUse(
            "candhis_tr",
            "allowed",
            "The Candhis site says its data are \"diffusées gratuitement sous licence Etalab\" (the home page, read on 2026-11-09), and its terms "
            "(`01_Utilisation.fr.pdf`, read on 2026-10-28) give Licence Ouverte 2.0: any use, with the source and the date of the data. Not verified: "
            "that the key of the API adds no condition (the e-mail that gave it states only the quota, 150 requests a day).",
            ("https://candhis.cerema.fr/", "https://candhis.cerema.fr/doc/01_Utilisation.fr.pdf", "https://candhis.cerema.fr/doc/04_Candhis_API_v1_Utilisateur.pdf"),
            "2026-11-09",
        ),
        CommercialUse(
            "noaa_ndbc",
            "allowed",
            "Public domain unless noted otherwise (NWS disclaimer linked from ndbc.noaa.gov footer; no implied endorsement, no altered "
            "content presented as official). Not verified: whether international partner buoys in the feed add conditions of their own.",
            ("https://www.ndbc.noaa.gov/", _NWS_DISCLAIMER),
            "2026-11-15",
        ),
        CommercialUse(
            "surf_height_factors",
            "not_verified",
            "The factors are numbers calculated by Vigie from two series. The CANDHIS measures (Licence Ouverte 2.0, `01_Utilisation.fr.pdf` read on 2026-10-28) allow any use "
            "with the source and the date. The forecast they were compared with was read, 11 months of it, through the free API of Open-Meteo, whose terms are non-commercial "
            "(see `open_meteo`); whether a constant calculated from that series may be shown in a paid app was not asked, so it is not claimed. The answer that carries the "
            "corrected height also carries the credits and the lines of `open_meteo` and `copernicus_mfwam`.",
            ("https://candhis.cerema.fr/doc/01_Utilisation.fr.pdf", "https://open-meteo.com/en/terms"),
            "2026-11-10",
        ),
        CommercialUse(
            "refmar_tides",
            "allowed",
            "Licence Ouverte 2.0 (data.gouv.fr, the RONIM network): any use, with the source. Used offline, by the tool that fits the "
            "correction; the answer carries two numbers and the credit, not the observations. The exact mention REFMAR asks for was not read.",
            ("https://refmar.shom.fr/donnees-refmar-sur-data.shom.fr/telechargement-des-donnees",),
            "2026-11-08",
        ),
        CommercialUse(
            "fes2022b",
            "allowed",
            "FES2022 height products may be used for any purpose (scientific, commercial) with the mandatory AVISO+ citation "
            "(CNES, 2024, doi:10.24400/527896/A01-2024.004). Computed locally by Vigie from bundled coastal constants, with no "
            "run-time requests.",
            (
                "https://www.aviso.altimetry.fr/en/data/products/auxiliary-products/global-tide-fes.html",
                "https://doi.org/10.24400/527896/A01-2024.004",
            ),
            "2026-12-21",
        ),
        CommercialUse(
            "eot20",
            "allowed",
            "CC BY 4.0 (the SEANOE page): the credit, a link to the licence and a statement of the changes. Computed by "
            "Vigie, with no request to anyone.",
            ("https://www.seanoe.org/data/00683/79489/", "https://creativecommons.org/licenses/by/4.0/"),
            "2026-10-28",
        ),
        CommercialUse(
            "shom_refmar",
            "allowed",
            "Licence Ouverte 2.0 (Etalab): any use, commercial included, with the source named (the REFMAR data page of data.gouv.fr). "
            "Not verified: the exact mention REFMAR asks for.",
            ("https://www.data.gouv.fr/datasets/reseaux-de-reference-des-observations-maregraphiques-refmar-maregraphes-ronim/informations",),
            "2026-11-08",
        ),
        CommercialUse(
            "travel_gb",
            "allowed",
            "Open Government Licence v3.0: commercial and non-commercial use, with the statement it prescribes; no crest or "
            "logo, no suggested official status or endorsement.",
            ("https://www.gov.uk/help/reuse-govuk-content", "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"),
            "2026-10-28",
        ),
        CommercialUse(
            "travel_us",
            "allowed",
            "Public domain unless a copyright is indicated (read on the archived copy of 2025-01-07: the live page answered "
            "with a bot check).",
            ("https://travel.state.gov/content/travel/en/copyright-disclaimer.html",),
            "2026-10-28",
        ),
        CommercialUse(
            "travel_ca",
            "allowed",
            "Open Government Licence – Canada, including for commercial purposes, with the statement it prescribes; no "
            "official symbol, no suggested endorsement.",
            ("https://open.canada.ca/data/en/dataset/bef2ebb3-ca9a-485f-aaff-5dc36eb89426", "https://open.canada.ca/en/open-government-licence-canada"),
            "2026-10-28",
        ),
        CommercialUse(
            "travel_au",
            "not_verified",
            "The site is under the latest CC BY, but the same page keeps downloadable digital material from commercial use "
            "without DFAT's written consent, and does not say whether the export is such material. Never the logo.",
            ("https://www.smartraveller.gov.au/copyright", "https://www.smartraveller.gov.au/our-role/resources"),
            "2026-10-28",
        ),
        CommercialUse(
            "travel_nl",
            "allowed",
            "CC0 1.0 Universal, in the licence field of every advice of the v2 feed.",
            ("https://opendata.nederlandwereldwijd.nl/v2/sources/nederlandwereldwijd/infotypes/traveladvice", "https://www.nederlandwereldwijd.nl/open-data"),
            "2026-10-28",
        ),
        CommercialUse(
            "health_ecdc",
            "allowed",
            "CC BY 4.0, \"for commercial or non-commercial purposes\": ECDC named as the creator, a link to the licence, and the "
            "changes said. Not for content of third parties, nor the logo.",
            ("https://www.ecdc.europa.eu/en/copyright",),
            "2026-10-28",
        ),
        CommercialUse(
            "health_cdc",
            "not_verified",
            "\"Most of the information on the CDC and ATSDR websites is not subject to copyright, is in the public domain, and may be "
            "freely used or reproduced\", with exceptions (material of contractors, grantees, third parties) that a travel notice "
            "does not mark, and four conditions (attribution, a disclaimer of endorsement, no change to the substance, a statement "
            "that it is on the agency's website at no charge). Only the title, level, date and link are relayed, never the "
            "description, but nothing says that a notice is not such an exception. Never the logo.",
            ("https://www.cdc.gov/other/agencymaterials.html",),
            "2026-12-01",
        ),
    )
}


def commercial_status(*keys: str) -> CommercialStatus:
    """The status of a block of data that carries these credits: the most restrictive of them.

    A block with no credit, or a credit with no line, is ``not_verified``: nothing says it is allowed.
    """
    if not keys:
        return "not_verified"
    statuses: list[CommercialStatus] = [
        COMMERCIAL_USE[key].status if key in COMMERCIAL_USE else "not_verified" for key in keys
    ]
    return max(statuses, key=_ORDER.index)
