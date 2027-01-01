"""The credit that goes with the data: one table, read by every response and by the dashboard.

Each provider asks (or at least suggests) a credit line for the data it publishes; some also ask that
their alerts are not taken for official warnings. The text of each credit is declared **here, once**
(``CREDITS``). The models carry it in an ``attribution`` field, the dashboard prints it, and
``SOURCES.md`` (licence, terms, quota and clauses of every source) quotes the same texts: a test fails
when the two drift apart.

Where a provider prescribes no wording, the text is ours and says so (``wording="ours"``); nothing is
presented as the provider's own words when it is not. See ``SOURCES.md`` for what was checked on
2026-10-20 and what is **not verified**.

The compact embedded frame (``docs/embedded-frame.md``) has no field for a credit and does not get one:
a display that shows its data credits the sources itself.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Optional

from app import clock

# What separates two credits in one ``attribution`` string.
SEPARATOR = " | "

# Alerts with this id prefix come from the simulator (``POST /v1/simulate``): no provider issued them.
SIMULATED_ID_PREFIX = "sim_"
SIMULATION_CREDIT = "Simulated test data: not issued by any provider"


# Whose words a credit is in (``Credit.wording``, and the records of the WMO registry's services in ``app/collectors/swic_terms.py``).
Wording = Literal["provider", "suggested", "ours"]


@dataclass(frozen=True)
class Credit:
    """The credit line of one source.

    ``wording`` tells whose words the text is: ``"provider"`` (the provider prescribes this text),
    ``"suggested"`` (the provider names a credit line and this is it) or ``"ours"`` (the provider
    prescribes no wording: the text is ours, written to name the source and, where the terms ask, to
    say that the alert is automatic or that the provider does not endorse this service).
    """

    key: str
    provider: str
    text: str
    wording: Wording

    @property
    def shown(self) -> str:
        """The text as it is shown: ``[Year]``, the word of the Copernicus licence, is the current year (UTC)."""
        return self.text.replace("[Year]", str(datetime.fromtimestamp(clock.wall(), tz=timezone.utc).year))


CREDITS: dict[str, Credit] = {
    credit.key: credit
    for credit in (
        Credit("open_meteo", "Open-Meteo", "Weather data by Open-Meteo.com (https://open-meteo.com/)", "provider"),
        Credit(
            "ecmwf_opendata",
            "ECMWF (open data)",
            "Forecast: ECMWF IFS open data (CC BY 4.0). Unofficial pre-alert computed by Vigie, not an official warning",
            "ours",
        ),
        Credit(
            "dwd_icon_wave",
            "DWD (through Open-Meteo Marine)",
            "Generated using ICON Wave forecast from the German Weather Service DWD",
            "provider",
        ),
        # "ECMWF" is spelled out: the cards and the apps already installed look for that word to name the model of the forecast.
        Credit(
            "cams",
            "CAMS (through Open-Meteo Air Quality)",
            "Air quality: CAMS ENSEMBLE data provider (Copernicus Atmosphere Monitoring Service). Contains modified Copernicus "
            "Atmosphere Monitoring Service information [Year]; neither the European Commission nor the European Centre "
            "for Medium-Range Weather Forecasts is responsible for any use that may be made of it",
            "provider",
        ),
        Credit(
            "glofas",
            "GloFAS (through Open-Meteo Flood)",
            "River discharge: Global Flood Awareness System (GloFAS)",
            "ours",
        ),
        Credit("met_norway", "MET Norway", "Data from MET Norway (https://api.met.no/)", "suggested"),
        Credit(
            "rainviewer",
            "RainViewer",
            "Radar data: RainViewer (https://www.rainviewer.com/)",
            "ours",
        ),
        Credit("usgs", "USGS Earthquake Hazards Program", "Credit: U.S. Geological Survey", "suggested"),
        Credit(
            "usgs_volcano",
            "USGS Volcano Hazards Program",
            "Credit: U.S. Geological Survey, Volcano Hazards Program",
            "ours",
        ),
        Credit(
            "emsc",
            "EMSC / SeismicPortal",
            "Credit: EMSC-CSEM SeismicPortal, https://www.seismicportal.eu",
            "provider",
        ),
        Credit(
            "gdacs",
            "GDACS",
            "Global Disaster Alert and Coordination System, GDACS (https://www.gdacs.org). "
            "GDACS alerts are automatic and do not replace official warnings",
            "ours",
        ),
        Credit(
            "noaa_nws",
            "NOAA National Weather Service",
            "Source: NOAA National Weather Service (https://api.weather.gov). Not endorsed by NOAA or the NWS",
            "ours",
        ),
        Credit(
            "noaa_nhc",
            "NOAA National Hurricane Center",
            "Source: NOAA National Weather Service, National Hurricane Center (https://www.nhc.noaa.gov). Not endorsed by NOAA or the NWS",
            "ours",
        ),
        Credit(
            "jtwc",
            "Joint Typhoon Warning Center",
            "Source: Joint Typhoon Warning Center, Pearl Harbor (https://www.metoc.navy.mil/jtwc/): a warning centre of the U.S. armed "
            "forces, not the WMO's regional centre for these basins. Levels computed by Vigie. Not endorsed by the U.S. Navy",
            "ours",
        ),
        Credit(
            "noaa_tsunami",
            "NOAA U.S. Tsunami Warning Centers",
            "Source: NOAA National Weather Service, U.S. Tsunami Warning Centers (https://www.tsunami.gov). Not endorsed by NOAA or the NWS",
            "ours",
        ),
        Credit(
            "noaa_swpc",
            "NOAA Space Weather Prediction Center",
            "Source: NOAA Space Weather Prediction Center (https://www.swpc.noaa.gov). Not endorsed by NOAA",
            "ours",
        ),
        Credit(
            "nasa_eclipses",
            "NASA eclipse predictions (Fred Espenak, GSFC)",
            "Eclipse Predictions by Fred Espenak, NASA's GSFC",
            "provider",
        ),
        Credit(
            "iers_eop",
            "IERS Earth orientation data (Rapid Service/Prediction Center, USNO)",
            "Delta-T: IERS Earth orientation data (finals2000A, USNO), extrapolated by Vigie beyond the IERS's predictions",
            "ours",
        ),
        Credit(
            "ecmwf_ens",
            "ECMWF ensemble (through Open-Meteo Ensemble API)",
            "Cloud odds: ECMWF IFS ensemble forecast (CC BY 4.0), counted by Vigie",
            "ours",
        ),
        Credit(
            "hourly_rain_chance",
            "ECMWF ensemble (through Open-Meteo), chance of rain of the hours in France",
            "Chance of rain of each hour in France: ECMWF IFS ensemble forecast (CC BY 4.0), corrected by Vigie from the hourly rain measured "
            "by Météo-France (Licence Ouverte 2.0)",
            "ours",
        ),
        Credit(
            "rain_of_several_models",
            "Several models (through Open-Meteo), rain of the next days in France",
            "Rain of the next days in France: worked out by Vigie from the forecasts of Météo-France (Licence Ouverte 2.0), ECMWF (CC BY 4.0), "
            "NOAA and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "temperature_of_several_models",
            "Several models (through Open-Meteo), temperature of two of the next days in France",
            "Temperature in two and three days in France: worked out by Vigie from the forecasts of Météo-France (Licence Ouverte 2.0), ECMWF (CC BY 4.0), "
            "NOAA and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "temperature_of_two_models",
            "Several models (through Open-Meteo), temperature of the fourth and fifth days in France",
            "Temperature in four and five days in France: worked out by Vigie from the forecasts of ECMWF (CC BY 4.0), "
            "NOAA and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "temperature_of_the_week",
            "Several models (through Open-Meteo), temperature of the fourth to the eighth day in France",
            "Temperature in four to eight days in France: worked out by Vigie from the forecasts of ECMWF (CC BY 4.0), "
            "NOAA and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "icon_certainty",
            "ECMWF's ensemble (through Open-Meteo's archive), how far it agrees with the icon of a day in France",
            "Agreement of the scenarios with the icon of the day in France: worked out by Vigie from the ensemble forecast of ECMWF (CC BY 4.0), "
            "read in the open data archive of Open-Meteo (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "wind_direction_of_several_models",
            "Several models (through Open-Meteo), direction of the wind of the next three days in France",
            "Direction of the wind of the next three days in France: worked out by Vigie from the forecasts of Météo-France (Licence Ouverte 2.0), "
            "ECMWF (CC BY 4.0) and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "gusts_of_several_models",
            "Several models (through Open-Meteo), gusts of the next two days in France",
            "Gusts of the next two days in France: worked out by Vigie from the forecasts of Météo-France (Licence Ouverte 2.0), "
            "ECMWF (CC BY 4.0) and Deutscher Wetterdienst (CC BY 4.0)",
            "ours",
        ),
        Credit(
            "era5",
            "Copernicus ERA5 (through Open-Meteo Historical API)",
            "Clouds of past years: ERA5 reanalysis, generated using Copernicus Climate Change Service information 2026, counted by Vigie",
            "ours",
        ),
        Credit(
            "nasa_firms",
            "NASA FIRMS (LANCE, ESDIS)",
            "We acknowledge the use of data and/or imagery from NASA's Fire Information for Resource Management System (FIRMS) "
            "(https://earthdata.nasa.gov/firms), part of NASA's Land, Atmosphere Near real-time Capability for Earth observations "
            "(LANCE) (https://earthdata.nasa.gov/lance) and NASA's Earth Science Data and Information System (ESDIS).",
            "provider",
        ),
        Credit(
            "nasa_gibs_imerg",
            "NASA GIBS (GPM IMERG, ESDIS)",
            "We acknowledge the use of imagery provided by services from NASA's Global Imagery Browse Services (GIBS), "
            "part of NASA's Earth Science Data and Information System (ESDIS).",
            "provider",
        ),
        Credit(
            "meteoalarm",
            "MeteoAlarm (EUMETNET)",
            "Source: EUMETNET – MeteoAlarm (https://meteoalarm.org/en/live/), warnings of the national meteorological "
            "and hydrological services. Terms equivalent to CC BY 4.0 with additional requirements for redistributors",
            "ours",
        ),
        Credit("dwd_warnings", "Deutscher Wetterdienst (DWD)", "Source: Deutscher Wetterdienst", "provider"),
        Credit(
            "eccc_alerts",
            "Environment and Climate Change Canada (MSC)",
            "Data Source: Environment and Climate Change Canada. Contains information licenced under the Data Server "
            "End-use Licence of Environment and Climate Change Canada (https://eccc-msc.github.io/open-data/licence/readme_en/)",
            "provider",
        ),
        Credit(
            "metservice_alerts",
            "MetService (New Zealand)",
            "Source: MetService (Meteorological Service of New Zealand Limited), licensed under Creative Commons BY 4.0 "
            "(https://creativecommons.org/licenses/by/4.0/)",
            "ours",
        ),
        Credit(
            "knmi_warnings",
            "KNMI (Royal Netherlands Meteorological Institute)",
            "Source: KNMI (https://dataplatform.knmi.nl/dataset/knmi-public-weather-warnings-1-0 and, for the coastal waters, "
            "https://dataplatform.knmi.nl/dataset/maritime-warnings-1-0), licensed under Creative Commons BY 4.0 "
            "(https://creativecommons.org/licenses/by/4.0/). Not a KNMI product and not endorsed by KNMI; the common level and "
            "phenomenon beside each warning are Vigie's",
            "suggested",
        ),
        Credit(
            "smhi_warnings",
            "SMHI (Swedish Meteorological and Hydrological Institute)",
            "Source: SMHI (Swedish Meteorological and Hydrological Institute), impact-based weather warnings and messages "
            "(https://opendata-download-warnings.smhi.se), shown as issued. The common level and phenomenon beside each warning "
            "are Vigie's",
            "ours",
        ),
        Credit(
            "geosphere_warnings",
            "GeoSphere Austria",
            "Source: GeoSphere Austria, weather warnings (https://warnungen.zamg.at, dataset warnungen v1 of "
            "https://data.hub.geosphere.at), licensed under Creative Commons BY 4.0 (https://creativecommons.org/licenses/by/4.0/); "
            "municipality outlines by GeoSphere from Statistik Austria (data.statistik.gv.at). Converted to WGS 84 by Vigie; the "
            "common level and phenomenon beside each warning are Vigie's",
            "ours",
        ),
        Credit(
            "wmo_swic",
            "WMO Severe Weather Information Centre (national services)",
            "Warnings of a national meteorological service, from the registry of the WMO Severe Weather Information "
            "Centre (https://severeweather.wmo.int). The issuer's own terms apply to each warning",
            "ours",
        ),
        Credit(
            "warnings_met_norway",
            "MET Norway (Norwegian Meteorological Institute)",
            "Source: MET Norway (Norwegian Meteorological Institute). Data from MET Norway, licensed under the Norwegian Licence for Open "
            "Government Data (NLOD) 2.0 and Creative Commons BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
            "ours",
        ),
        Credit(
            "warnings_nve",
            "NVE (Norwegian Water Resources and Energy Directorate)",
            "Source: NVE (Norwegian Water Resources and Energy Directorate), varsom.no, licensed under the Norwegian Licence for Open "
            "Government Data (NLOD) and Creative Commons BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
            "ours",
        ),
        Credit(
            "warnings_fmi",
            "Finnish Meteorological Institute (FMI)",
            "Source: Finnish Meteorological Institute (FMI). Copyright Finnish Meteorological Institute. Licensed under Creative Commons "
            "BY 4.0 (https://creativecommons.org/licenses/by/4.0/)",
            "ours",
        ),
        Credit(
            "warnings_met_eireann",
            "Met Éireann",
            "Source: met.ie. Copyright Met Éireann. Published under the Met Éireann Custom Open Data Licence (CC BY 4.0, the warnings kept "
            "up to date and their content unaltered). Met Éireann does not accept any liability whatsoever for any error or omission in "
            "the data, their availability, or for any loss or damage arising from their use. The warnings are shown as issued; the "
            "common level beside them is Vigie's",
            "ours",
        ),
        Credit(
            "warnings_dhmz",
            "DHMZ (Croatian Meteorological and Hydrological Service)",
            "Source: DHMZ (Državni hidrometeorološki zavod), Croatia, under the Open Licence of the Republic of Croatia",
            "ours",
        ),
        Credit(
            "gem_faults",
            "GEM Global Active Faults Database",
            "Active faults: GEM Global Active Faults Database (Styron and Pagani, 2020, Earthquake Spectra, "
            "doi:10.1177/8755293020944182), CC BY-SA 4.0, simplified by Vigie",
            "suggested",
        ),
        Credit(
            "fes2022b",
            "FES2022b ocean tide model (CNES / LEGOS / NOVELTIS / CLS / AVISO)",
            "The FES2022 Tide product was funded by CNES, produced by LEGOS, NOVELTIS and CLS and made freely available by AVISO "
            "(https://doi.org/10.24400/527896/A01-2024.004), under the AVISO License Agreement "
            "(https://www.aviso.altimetry.fr/fileadmin/documents/data/License_Aviso.pdf); adapted by Vigie (cells and constituents "
            "selected or resampled, constants rounded). Not for navigation",
            "provider",
        ),
        Credit(
            "eot20",
            "EOT20 ocean tide model (DGFI-TUM)",
            "Tides computed by Vigie from the EOT20 ocean tide model (Hart-Davis et al. 2021, DGFI-TUM, SEANOE, "
            "https://doi.org/10.17882/79489), CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/); constants kept near the coasts "
            "and rounded by Vigie. Not for navigation",
            "ours",
        ),
        Credit(
            "shom_refmar",
            "REFMAR tide gauges (SHOM)",
            "Source: SHOM, REFMAR network of tide gauges (Licence Ouverte 2.0), https://refmar.shom.fr; the correction of the tide worked "
            "out from it is Vigie's",
            "ours",
        ),
        Credit(
            "copernicus_mfwam",
            "Copernicus Marine (Météo-France MFWAM, through Open-Meteo Marine)",
            "Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00017",
            "provider",
        ),
        Credit(
            "copernicus_ocean",
            "Copernicus Marine (Météo-France ocean model, through Open-Meteo Marine)",
            "Generated using E.U. Copernicus Marine Service Information; https://doi.org/10.48670/moi-00016",
            "provider",
        ),
        Credit(
            "osm_spots",
            "OpenStreetMap (surf spots)",
            "Surf spots: © OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright); chosen and their "
            "facing worked out by Vigie",
            "ours",
        ),
        Credit(
            "gip_littoral_plages",
            "GIP Littoral (beaches of Nouvelle-Aquitaine)",
            "Beaches of Nouvelle-Aquitaine: GIP Littoral, \"Plages de Nouvelle-Aquitaine\" (PIGMA / data.gouv.fr, read on 2026-11-15), "
            "Licence Ouverte 2.0",
            "ours",
        ),
        Credit(
            "shom_ndf",
            "Shom (Natures de fond au 1/50 000)",
            "Shom, 2025. Natures de fond au 1/50 000, https://dx.doi.org/10.17183/HOM_GEOL_NATURES_FOND_50 (not for navigation)",
            "provider",
        ),
        Credit(
            "shom_ign_litto3d",
            "Shom - IGN (Litto3D Nouvelle-Aquitaine 2020-2022)",
            "Shom - IGN, 2025. https://doi.org/10.17183/LITTO3D_NAQ_2020_2022 (not for navigation)",
            "provider",
        ),
        Credit(
            "osm_places",
            "OpenStreetMap (places of the coast)",
            "Places and localities: © OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright); chosen, merged "
            "and named after the nearest locality by Vigie",
            "ours",
        ),
        Credit(
            "sandre_ports",
            "Sandre (Système d'Information sur l'Eau), ports",
            "Ports: Sandre / Système d'Information sur l'Eau, \"Ports - Espace maritime français\" (file of 2023-12-19), Licence Ouverte; "
            "the ports with pleasure boats are chosen by Vigie",
            "ours",
        ),
        Credit(
            "qsb_bathing",
            "Quality of the bathing sites (TACCT, from the Ministry of Health's results)",
            "Bathing sites: \"Qualité des sites de baignade\", TACCT on data.gouv.fr (Licence Ouverte 2.0), classes of the four years "
            "2021 to 2024 calculated by TACCT from the results of the Ministère des Solidarités et de la Santé",
            "ours",
        ),
        Credit(
            "geo_communes",
            "Communes of France (API Découpage Administratif)",
            "Communes: API Découpage Administratif (geo.api.gouv.fr), Licence Ouverte 2.0, read on 2026-12-26",
            "ours",
        ),
        Credit(
            "ign_bdtopo",
            "IGN, BD TOPO (beaches, lifts and coastline)",
            "Beaches, lifts and coastline: IGN, BD TOPO, read through the Géoplateforme (data.geopf.fr) on 2026-11-28, Licence Ouverte "
            "2.0; whether a beach is by the sea, the lifts of each ski area and its lowest and highest points worked out by Vigie",
            "ours",
        ),
        Credit(
            "ign_rge_alti",
            "IGN, RGE ALTI (heights of the lift stations)",
            "Heights of the ground at the lift stations: IGN, RGE ALTI, read through the altimetry service of the Géoplateforme "
            "(data.geopf.fr) on 2026-11-29, Licence Ouverte 2.0; the lowest and highest points of each ski area worked out by Vigie",
            "ours",
        ),
        Credit(
            "ign_bdtopo_shelters",
            "IGN, BD TOPO & RGE ALTI (mountain refuges and shelters of France)",
            "Mountain refuges and shelters of France: IGN, BD TOPO (zone_d_activite_ou_d_interet) and RGE ALTI (ground elevations), "
            "read through the Géoplateforme (data.geopf.fr) on 2026-12-22, Licence Ouverte 2.0; representative points and "
            "straight-line distances worked out by Vigie",
            "ours",
        ),
        Credit(
            "osm_beaches_ski",
            "OpenStreetMap (beaches and ski areas)",
            "Beaches and ski areas, and outside France the lifts and the coastline: © OpenStreetMap contributors, ODbL 1.0 "
            "(https://www.openstreetmap.org/copyright); in France merged with the IGN's beaches by Vigie",
            "ours",
        ),
        Credit(
            "osm_ski_pistes",
            "OpenStreetMap (downhill ski pistes and lifts)",
            "Downhill ski pistes and lifts: © OpenStreetMap contributors, ODbL 1.0 (https://www.openstreetmap.org/copyright); "
            "profiles, slope, aspect, 360° horizon, wind shelter and lift matching worked out by Vigie",
            "ours",
        ),
        Credit(
            "copernicus_dem",
            "Copernicus DEM GLO-90 (heights of the lift stations outside France)",
            "Heights of the lift stations outside France: produced using Copernicus WorldDEM-90 © DLR e.V. 2010-2014 and © Airbus "
            "Defence and Space GmbH 2014-2018 provided under COPERNICUS by the European Union and ESA; all rights reserved. The "
            "organisations in charge of the Copernicus programme by law or by delegation do not incur any liability for any use of "
            "the Copernicus WorldDEM-90",
            "provider",
        ),
        Credit(
            "candhis_stations",
            "CANDHIS (Cerema), list of the wave buoys",
            "Source: Candhis, Cerema (Licence Ouverte 2.0), list of the stations of 2024-12-03; the distances to the surf spots are "
            "calculated by Vigie",
            "ours",
        ),
        Credit(
            "candhis_tr",
            "CANDHIS (Cerema), latest record of the wave buoys",
            "Source: Candhis, Cerema (Licence Ouverte 2.0), latest real-time record of the buoy, dated as in the answer (measured_at, UTC); "
            "the choice of the buoy, its distance and its age are calculated by Vigie",
            "ours",
        ),
        Credit(
            "noaa_ndbc",
            "NOAA National Data Buoy Center (NDBC), latest marine buoy observations",
            "Source: NOAA National Weather Service, National Data Buoy Center (https://www.ndbc.noaa.gov), latest buoy observation "
            "(measured_at, UTC); the choice of the buoy, its distance and its age are calculated by Vigie. Not endorsed by NOAA or the NWS",
            "ours (follows the NWS disclaimer: no credit required, no implied endorsement)",
        ),
        Credit(
            "surf_height_factors",
            "Factors of the sea height of some surf spots, found against CANDHIS buoys",
            "Height of the sea at some surf spots, when the correction is asked: factors calculated by Vigie from the measures of the wave buoys of "
            "Candhis, Cerema (Licence Ouverte 2.0), 2025-12-01 to 2026-10-31, against the MFWAM forecast of Météo-France (Copernicus Marine, through Open-Meteo)",
            "ours",
        ),
        Credit(
            "refmar_tides",
            "REFMAR (SHOM), tide gauge observations",
            "Calibration of the tide: observations of REFMAR, SHOM (Licence Ouverte 2.0, https://refmar.shom.fr); the correction is "
            "calculated by Vigie",
            "ours",
        ),
        Credit(
            "vigicrues",
            "Vigicrues (SCHAPI)",
            "Source: Vigicrues, Service central d'hydrométéorologie et d'appui à la prévision des inondations (SCHAPI), "
            "https://www.vigicrues.gouv.fr. Licence Ouverte 2.0",
            "ours",
        ),
        Credit(
            "meteofrance_vigilance",
            "Météo-France (DPVigilance)",
            "Source: Météo-France, Vigilance météorologique (https://vigilance.meteofrance.fr). Licence Ouverte 2.0",
            "ours",
        ),
        Credit(
            "meteofrance_stations",
            "Météo-France (POSTES_MF.csv), list of the coastal ground stations",
            "Source: Météo-France, file 'POSTES_MF.csv' (Licence Ouverte 2.0), open real-time stations within 35 km of the surf spots; "
            "the distances to the surf spots are calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_station_names",
            "Météo-France (POSTES_MF.csv), names and altitudes of the ground stations",
            "Source: Météo-France, file 'POSTES_MF.csv' (Licence Ouverte 2.0), names and altitudes of the open ground stations",
            "ours",
        ),
        Credit(
            "meteofrance_obs",
            "Météo-France (DPPaquetObs), latest 6-minute observations",
            "Source: Météo-France, observations infrahoraires 6 min (https://portail-api.meteofrance.fr/web/fr/api/PaquetObs, Licence Ouverte 2.0), "
            "dated as in the answer (measured_at, UTC); the choice of the station, its distance, its age and the relative wind are calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteoswiss_smn",
            "MeteoSwiss (SwissMetNet), latest 10-minute observations",
            "Source: MeteoSwiss, automatic weather stations SwissMetNet (https://opendatadocs.meteoswiss.ch, CC BY 4.0), latest "
            "10-minute values; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "dwd_stations",
            "Deutscher Wetterdienst (DWD), station reports",
            "Source: Deutscher Wetterdienst, reports of the German weather stations (opendata.dwd.de, CC BY 4.0), latest "
            "10-minute wind; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "dwd_lightning",
            "Deutscher Wetterdienst (DWD), lightning seen by Meteosat",
            "Source: Deutscher Wetterdienst (https://www.dwd.de/copyright, CC BY 4.0). Contains modified EUMETSAT Meteosat product "
            "[Year] (Lightning Imager, CC BY 4.0). The time and the place of each flash are worked out by Vigie",
            "ours",
        ),
        Credit(
            "eumetsat_cloud_mask",
            "EUMETSAT, clouds seen by Meteosat",
            "Contains modified EUMETSAT Meteosat Cloud Mask [Year] (https://view.eumetsat.int, CC BY 4.0). The cloud cover of now and of "
            "the next hours is worked out by Vigie from this image and the forecast",
            "ours",
        ),
        Credit(
            "dwd_rain_forecast",
            "Deutscher Wetterdienst (DWD), rain forecast by ICON-D2-RUC",
            "Source: Deutscher Wetterdienst, ICON-D2-RUC (opendata.dwd.de, CC BY 4.0), brought to a grid over France and used in a calculation "
            "by Vigie",
            "ours",
        ),
        Credit(
            "noaa_gfs",
            "NOAA Global Forecast System (GFS), the air above France",
            "Forecast: NOAA Global Forecast System (GFS, https://registry.opendata.aws/noaa-gfs-bdp-pds/), cut to France and used in a "
            "calculation by Vigie. Not endorsed by NOAA",
            "ours",
        ),
        Credit(
            "geosphere_tawes",
            "GeoSphere Austria (TAWES), latest 10-minute observations",
            "Source: GeoSphere Austria, automatic weather stations TAWES (https://data.hub.geosphere.at, CC BY 4.0), latest "
            "10-minute values; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "dmi_stations",
            "DMI (Danish Meteorological Institute), latest 10-minute observations",
            "Source: DMI, observations of the weather stations of Denmark, Greenland and the Faroe Islands "
            "(https://opendataapi.dmi.dk, CC BY 4.0), latest 10-minute values; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "fmi_stations",
            "Finnish Meteorological Institute (FMI), latest 10-minute observations",
            "Source: Finnish Meteorological Institute, observations of the weather stations of Finland (https://opendata.fmi.fi, "
            "CC BY 4.0), latest 10-minute values; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "dmi_sea_level",
            "DMI (Danish Meteorological Institute), sea level of the tide gauges",
            "Source: DMI, sea level measured by the tide gauges of Denmark against DVR90 (https://opendataapi.dmi.dk, CC BY 4.0), "
            "latest 10-minute values, converted from centimetres to metres by Vigie; the age of each measure is calculated by Vigie",
            "ours",
        ),
        Credit(
            "fmi_sea_level",
            "Finnish Meteorological Institute (FMI), sea level of the tide gauges",
            "Source: Finnish Meteorological Institute, sea level measured by the tide gauges of Finland against the theoretical mean "
            "water (https://opendata.fmi.fi, CC BY 4.0), converted from millimetres to metres by Vigie; the age of each measure is "
            "calculated by Vigie",
            "ours",
        ),
        Credit(
            "kartverket_sea_level",
            "Kartverket (Norwegian Mapping Authority, Hydrographic Service), sea level of the tide gauges",
            "Source: the Norwegian Mapping Authority, Hydrographic Service (Kartverket), sea level measured by the permanent tide "
            "gauges of Norway and their predicted tide, against mean sea level (https://vannstand.kartverket.no, CC BY 4.0), latest "
            "10-minute values, converted from centimetres to metres by Vigie; the age of each measure and the surge (the level "
            "minus the predicted tide) are calculated by Vigie",
            "ours",
        ),
        Credit(
            "coops_sea_level",
            "NOAA CO-OPS (National Ocean Service), sea level of the tide gauges",
            "Source: NOAA National Ocean Service, Center for Operational Oceanographic Products and Services (CO-OPS), preliminary "
            "sea level measured by the active tide gauges of the United States against mean sea level (https://tidesandcurrents.noaa.gov, "
            "public domain), latest 6-minute values; the age of each measure is calculated by Vigie",
            "ours",
        ),
        Credit(
            "kartverket_tides",
            "Kartverket (Norwegian Mapping Authority, Hydrographic Service), tide prediction",
            "Source: the Norwegian Mapping Authority, Hydrographic Service (Kartverket), tide prediction for the tidal zone of the "
            "point and its high and low waters, against mean sea level (https://vannstand.kartverket.no, CC BY 4.0), converted from "
            "centimetres to metres by Vigie; the ranges, the tide now and any height between two of Kartverket's are calculated by "
            "Vigie",
            "ours",
        ),
        Credit(
            "coops_tides",
            "NOAA CO-OPS (National Ocean Service), tide prediction",
            "Source: NOAA National Ocean Service, Center for Operational Oceanographic Products and Services (CO-OPS), tide "
            "prediction at its harmonic station and its high and low waters, against mean sea level (https://tidesandcurrents.noaa.gov, "
            "public domain); the ranges, the tide now and any height between two of CO-OPS' are calculated by Vigie",
            "ours",
        ),
        Credit(
            "eccc_swob",
            "Environment and Climate Change Canada (MSC), SWOB surface weather observations",
            "Data Source: Environment and Climate Change Canada, surface weather observations (SWOB, MSC GeoMet OGC API), latest "
            "10-minute wind. Contains information licenced under the Data Server End-use Licence of Environment and Climate Change "
            "Canada (https://eccc-msc.github.io/open-data/licence/readme_en/); the age of each observation is calculated by Vigie",
            "provider",
        ),
        Credit(
            "knmi_stations",
            "KNMI (Royal Netherlands Meteorological Institute), 10-minute in-situ observations",
            "Source: KNMI, 10-minute in-situ meteorological observations of the stations of the Netherlands and the Caribbean "
            "Netherlands (https://dataplatform.knmi.nl, CC BY 4.0), latest values; the age of each observation is calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_buoys",
            "Météo-France (DPObs), latest records of the moored buoys",
            "Source: Météo-France, observations des bouées (https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesObservation), "
            "dated as in the answer (measured_at, UTC); the distance and the age are calculated by Vigie, the units converted by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_piaf",
            "Météo-France (PIAF), rain over the next hour",
            "Source: Météo-France, prévision immédiate des précipitations PIAF (https://portail-api.meteofrance.fr), "
            "5-minute steps read through a vigie-meteo gateway; the 15-minute amounts are summed by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_piaf_tiles",
            "Météo-France (PIAF), rain nowcast tiles over France",
            "Source: Météo-France, prévision immédiate des précipitations PIAF (https://portail-api.meteofrance.fr), "
            "5-minute steps drawn as tiles by a vigie-meteo gateway: the intensity classes and their colours are ours",
            "ours",
        ),
        Credit(
            "meteofrance_weather",
            "Météo-France (AROME, ARPEGE), weather over France",
            "Source: Météo-France, modèles AROME et ARPEGE (https://portail-api.meteofrance.fr), "
            "through an Open-Meteo server (https://open-meteo.com/) synchronised with the Météo-France models "
            "and a vigie-meteo gateway; the weather code is calculated by Open-Meteo",
            "ours",
        ),
        Credit(
            "meteofrance_overseas",
            "Météo-France (AROME Outre-mer), weather of the overseas territories",
            "Source: Météo-France, modèle AROME Outre-mer (https://portail-api.meteofrance.fr, Licence Ouverte 2.0), read by a vigie-meteo gateway, "
            "dated by its run; the weather code is worked out by Vigie from the rain and the cloud cover, not a Météo-France product",
            "ours",
        ),
        Credit(
            "meteofrance_radar",
            "Météo-France (DPRadar), radar mosaics of metropolitan France and of the overseas areas",
            "Source: Météo-France, mosaïque radar lame d'eau (https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesRadar, "
            "Licence Ouverte 2.0), drawn as tiles by a vigie-meteo gateway: the intensity classes and their colours are ours",
            "ours",
        ),
        Credit(
            "meteofrance_radar_nowcast",
            "Météo-France (DPRadar) radar mosaic of the Antilles, extended 30 minutes by Vigie",
            "Source: Météo-France, mosaïque radar lame d'eau (https://portail-api.meteofrance.fr/web/fr/api/DonneesPubliquesRadar, "
            "Licence Ouverte 2.0), dated by its latest image; the rain of the next 30 minutes is calculated by Vigie (a vigie-meteo "
            "gateway moves that image along the motion of the showers measured over the last 30 minutes), not a Météo-France forecast",
            "ours",
        ),
        Credit(
            "eumetnet_opera_radar",
            "EUMETNET OPERA, composite of the radars of Europe",
            "Source: EUMETNET OPERA, composite radar européen (https://eumetnet.github.io/openradardata-documentation/, CC BY 4.0), read "
            "through MeteoGate's Open Radar Data API and drawn as tiles by a vigie-meteo gateway: its maximum reflectivity is turned into "
            "rain by Vigie (Marshall-Palmer), the intensity classes and their colours are ours",
            "ours",
        ),
        Credit(
            "eccc_radar",
            "Environment and Climate Change Canada (GeoMet), North American radar mosaic",
            "Data Source: Environment and Climate Change Canada, North American radar mosaic (GeoMet RADAR_1KM_RRAI, the radars of Canada "
            "and the United States). Contains information licenced under the Data Server End-use Licence of Environment and Climate Change "
            "Canada (https://eccc-msc.github.io/open-data/licence/readme_en/); read back from its images and drawn as tiles by a vigie-meteo "
            "gateway: the intensity classes and their colours are ours",
            "provider",
        ),
        Credit(
            "towns_list",
            "Vigie's list of towns, beaches and ski areas (communes of France, Natural Earth, OpenStreetMap, IGN)",
            "Towns: chosen by Vigie from the Liste des communes de France (Ville de rêve, data.gouv.fr, Licence Ouverte 2.0), "
            "the populated places of Natural Earth (public domain) and the places of the base map of the site, © OpenStreetMap "
            "contributors (ODbL 1.0, https://www.openstreetmap.org/copyright), through the tiles of OpenFreeMap (https://openfreemap.org); "
            "with the beaches and ski areas of France of Vigie's catalogues: IGN, BD TOPO (Licence Ouverte 2.0) and © OpenStreetMap "
            "contributors (ODbL 1.0)",
            "ours",
        ),
        Credit(
            "meteofrance_shortterm",
            "Météo-France (AROME-PI), hail, gusts, visibility and type of precipitation of the next hours",
            "Source: Météo-France, modèle AROME-PI (https://portail-api.meteofrance.fr, Licence Ouverte 2.0), read by a vigie-meteo gateway; "
            "the levels (strong gusts, reduced visibility) and the kinds of precipitation are worked out by Vigie, not an official warning",
            "ours",
        ),
        Credit(
            "meteofrance_ensemble",
            "Météo-France (PE-AROME, PE-ARPEGE), probabilities of rain, snow, gusts, hail and storm",
            "Source: Météo-France, prévisions d'ensemble PE-AROME and PE-ARPEGE (https://portail-api.meteofrance.fr, Licence Ouverte 2.0), read by a "
            "vigie-meteo gateway; the PE-AROME probabilities are Météo-France's, the PE-ARPEGE ones are counted by Vigie among the 35 members; "
            "a model forecast, not an official warning",
            "ours",
        ),
        Credit(
            "meteofrance_station_daily",
            "Météo-France (données climatologiques de base), daily measures of the stations",
            "Source: Météo-France, données climatologiques de base quotidiennes (https://portail-api.meteofrance.fr, Licence Ouverte 2.0), "
            "read by a vigie-meteo gateway and dated as in the answer (fetched_at_utc); a measure Météo-France marks doubtful is left out; "
            "the choice of the station and its distance are calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_forests",
            "Météo-France (Météo des forêts), forest fire danger of the departments",
            "Source: Météo-France, Météo des forêts (https://portail-api.meteofrance.fr, Licence Ouverte 2.0), read by a vigie-meteo gateway and "
            "dated as in the answer (reference_time); a danger for a whole department, not a warning and not a fire detected; the department of "
            "a position is found by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_snow_model",
            "Météo-France (Modèle de Simulation Nivologique), snow on the ground of the massifs",
            "Source: Météo-France, données de modèle de simulation nivologique (https://www.data.gouv.fr/datasets/68243ea47db32bb739936ef7, "
            "Licence Ouverte 2.0), the depth of the day given (model_date), flat ground and, when asked, slopes; the massif of a position and a depth between two "
            "levels of the model are worked out by Vigie; a model, not a measure",
            "ours",
        ),
        Credit(
            "meteofrance_nivo",
            "Météo-France (réseau nivo-météorologique), measures of the snow stations",
            "Source: Météo-France, archive réseau nivo-météorologique (https://www.data.gouv.fr/datasets/68aeced879316c333d564f95, "
            "Licence Ouverte 2.0), measures of the stations run with partners for the watch of the snowpack, dated as in the answer "
            "(observed_utc); the choice of the station and its distance are calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_snow_posts",
            "Météo-France (daily climatology), snow on the ground at its posts",
            "Source: Météo-France, données climatologiques de base quotidiennes "
            "(https://www.data.gouv.fr/datasets/donnees-climatologiques-de-base-quotidiennes, Licence Ouverte 2.0), depth of snow read at the "
            "posts, dated as in the answer (observed_utc); the choice of the posts and their distance are calculated by Vigie",
            "ours",
        ),
        Credit(
            "georisques",
            "Géorisques (BRGM for the State), the known risks of a place",
            "Source: Géorisques (https://www.georisques.gouv.fr, BRGM for the State, Licence Ouverte 2.0), report of the risks of the position, "
            "radon potential, seismic zoning, exposure to the clays and classified installations, as read on the date of the answer; the Seveso "
            "counts and distances are calculated by Vigie",
            "ours",
        ),
        Credit(
            "asnr_nuclear_notices",
            "ASNR (Autorité de sûreté nucléaire et de radioprotection), notices of incidents in the nuclear installations",
            "Source: ASNR, Autorité de sûreté nucléaire et de radioprotection (https://reglementation-controle.asnr.fr, Licence Ouverte 2.0), "
            "notices of incidents in the nuclear installations (avis d'incidents), titles and texts as published, dated as in the answer "
            "(published_utc); the site a notice names and its INES level are read by Vigie from the words (derived), and the positions of the "
            "sites come from EDF's open data (Licence Ouverte 2.0) and from Wikidata (CC0)",
            "ours",
        ),
        Credit(
            "hubeau_hydrometry",
            "Hub'Eau hydrometry (OFB, BRGM), rivers in real time",
            "Source: Hub'Eau, API Hydrométrie (https://hubeau.eaufrance.fr, OFB and BRGM, Licence Ouverte), raw heights and flows of the "
            "stations of the flood forecasting services (SCHAPI, PHyC), dated as in the answer (observed_utc); the trend and the month "
            "mean are calculated by Vigie",
            "ours",
        ),
        Credit(
            "hubeau_piezometry",
            "Hub'Eau piezometry (OFB, BRGM), groundwater levels",
            "Source: Hub'Eau, API Piézométrie (https://hubeau.eaufrance.fr, OFB and BRGM, ADES, Licence Ouverte), levels of the groundwater "
            "wells, dated as in the answer (observed_utc); the level of the season is calculated by Vigie",
            "ours",
        ),
        Credit(
            "meteofrance_sim",
            "Météo-France (SIM2), moisture of the soil",
            "Source: Météo-France, données changement climatique - SIM quotidienne (https://www.data.gouv.fr/datasets/donnees-changement-climatique-sim-quotidienne, "
            "Licence Ouverte 2.0), the soil wetness index and the standardized soil wetness index over 10 days of the day given (date), 8 km grid; "
            "the cell of a position and the class of the index (Météo-France's table) are worked out by Vigie; a model, not a measure",
            "ours",
        ),
        Credit(
            "atmo_pollen",
            "Atmo France and the AASQA, pollen index of the communes",
            "Source des données : Atmo France/AASQA (Associations agréées de surveillance de la qualité de l'air); indice pollen of Atmo Data "
            "(https://www.data.gouv.fr/datasets/indice-pollen), ODbL; the commune of a position is found by Vigie; a modelled index, not a count",
            "ours",
        ),
        Credit(
            "madininair_sargassum",
            "Madininair, gases of the stranded sargassum in Martinique",
            "Source : Madininair – Observatoire de la qualité de l'air en Martinique (https://www.madininair.fr), sargassum network bulletin "
            "(H2S, NH3), Licence Ouverte 2.0; the distance to the commune of each site and the English words of the levels are Vigie's",
            "ours",
        ),
        Credit(
            "meteofrance_uv",
            "Météo-France (PHEALTH), daily UV index",
            "Source: Météo-France, indice UV quotidien du modèle PHEALTH (https://portail-api.meteofrance.fr); "
            "the UV index of the current hour is calculated by Vigie from the maximum of the day",
            "ours",
        ),
        Credit(
            "meteofrance_wind_field",
            "Météo-France (AROME, ARPEGE), wind forecast at 10 m for the map",
            "Source: Météo-France, forecast models AROME (France) and ARPEGE (Europe, world), wind at 10 m "
            "(https://portail-api.meteofrance.fr, or data.gouv.fr when the portal fails; Licence Ouverte 2.0), dated by the run in the answer (run_at); drawn by Vigie "
            "at a reduced resolution (every 2nd node, lightly smoothed)",
            "ours",
        ),
        Credit(
            "meteofrance_rain_field",
            "Météo-France (AROME, ARPEGE), precipitation forecast for the map",
            "Source: Météo-France, forecast models AROME (France) and ARPEGE (Europe, world), total precipitation "
            "(https://portail-api.meteofrance.fr, or data.gouv.fr when the portal fails; Licence Ouverte 2.0), dated by the run in the answer (run_at); rendered by Vigie "
            "at a reduced resolution",
            "ours",
        ),
        Credit(
            "meteofrance_cloud_field",
            "Météo-France (AROME), low, medium and high cloud cover forecast for the map",
            "Source: Météo-France, modèle AROME, couverture nuageuse basse, moyenne et haute (https://portail-api.meteofrance.fr, "
            "or data.gouv.fr when the portal fails; Licence Ouverte 2.0), dated by the run in the answer (run_at); resampled by Vigie to a reduced resolution",
            "ours",
        ),
        Credit(
            "meteofrance_rain_nowcast",
            "Météo-France (AROME-PI), precipitation forecast every 15 minutes for the map",
            "Source: Météo-France, modèle AROME-PI, précipitations cumulées sur 15 minutes (https://portail-api.meteofrance.fr, "
            "Licence Ouverte 2.0), dated by the run in the answer (run_at); averaged by Vigie over blocks of 4 by 4 nodes and drawn in mm/h",
            "ours",
        ),
        Credit(
            "meteofrance_lightning",
            "Météo-France (AROME), lightning forecast around a point",
            "Source: Météo-France, modèle AROME, densité de foudre cumulée sur une heure (https://portail-api.meteofrance.fr, "
            "Licence Ouverte 2.0), dated by the run in the answer (run_utc); per 100 km2, the largest value of an area of about 30 km "
            "and the levels are worked out by Vigie; a model forecast, not a measure and not an official warning",
            "ours",
        ),
        Credit(
            "meteofrance_climate",
            "Météo-France (Fiches climatologiques), normals 1991-2020 and records of the stations",
            "Source: Météo-France, Fiches climatologiques (https://www.data.gouv.fr/datasets/fiches-climatologiques, Licence Ouverte 2.0), "
            "dated as in the answer (sheet_edited); the choice of the station, its distance and the comparison with a given value are "
            "calculated by Vigie",
            "ours",
        ),
        Credit(
            "vigieau",
            "VigiEau (Ministère de la Transition écologique)",
            "Source: VigiEau, Ministère de la Transition écologique (https://vigieau.gouv.fr). Licence Ouverte 2.0",
            "ours",
        ),
        Credit(
            "gaspar_catnat",
            "GASPAR CatNat (TACCT extraction on data.gouv.fr) and API Découpage Administratif (DINUM/Etalab)",
            "Source: Arrêtés de catastrophe naturelle par commune (TACCT / GASPAR extraction, 2026-07-20, Licence Ouverte 2.0); "
            "commune centroids from API Découpage Administratif (DINUM/Etalab, Licence Ouverte 2.0)",
            "ours",
        ),
        Credit(
            "slf_avalanche",
            "WSL Institute for Snow and Avalanche Research SLF",
            "Source: WSL Institute for Snow and Avalanche Research SLF (https://www.slf.ch). CC BY 4.0",
            "ours",
        ),
        Credit(
            "euregio_avalanche",
            "Avalanche.report (Tirol, Südtirol, Trentino)",
            "Source: Avalanche.report — Avalanche Warning Service Tirol, Südtirol, Trentino (https://avalanche.report). CC BY 4.0 DEED",
            "ours",
        ),
        Credit(
            "meteofrance_bra",
            "Météo-France (DPBRA), avalanche-risk bulletins",
            "Source: Météo-France, bulletin d'estimation du risque d'avalanche (BRA, https://meteofrance.com/meteo-montagne). "
            "Licence Ouverte 2.0 (Etalab)",
            "ours",
        ),
        Credit(
            "nve_avalanche",
            "NVE (Norwegian Water Resources and Energy Directorate), avalanche warnings (Varsom)",
            "Varsler fra Snøskredvarslingen i Norge og www.varsom.no (NVE, Norwegian Licence for Open Government Data, NLOD: "
            "https://data.norge.no/nlod/). Changed by Vigie: times in UTC; levels, problems, aspects and heights in EAWS terms",
            "ours",
        ),
        # The travel advice of the foreign ministries (SOURCES.md, "Travel advice").
        Credit(
            "travel_gb",
            "Foreign, Commonwealth & Development Office (GOV.UK)",
            "Source: FCDO foreign travel advice (https://www.gov.uk/foreign-travel-advice). "
            "Contains public sector information licensed under the Open Government Licence v3.0.",
            "ours",
        ),
        Credit(
            "travel_us",
            "U.S. Department of State, Bureau of Consular Affairs",
            "Source: Bureau of Consular Affairs, U.S. Department of State (https://travel.state.gov)",
            "suggested",
        ),
        Credit(
            "travel_ca",
            "Global Affairs Canada",
            "Source: Global Affairs Canada, travel advice and advisories (https://travel.gc.ca). "
            "Contains information licensed under the Open Government Licence – Canada.",
            "ours",
        ),
        Credit(
            "travel_au",
            "Smartraveller (Australian Government, DFAT)",
            "Source: the Department of Foreign Affairs and Trade's Smartraveller website - www.smartraveller.gov.au",
            "suggested",
        ),
        Credit(
            "travel_nl",
            "Ministerie van Buitenlandse Zaken (NederlandWereldwijd)",
            "Source: Ministerie van Buitenlandse Zaken, NederlandWereldwijd (https://www.nederlandwereldwijd.nl/reisadvies), CC0 1.0",
            "ours",
        ),
        Credit(
            "health_ecdc",
            "European Centre for Disease Prevention and Control (ECDC)",
            "Source: European Centre for Disease Prevention and Control (ECDC), https://www.ecdc.europa.eu. Licensed under CC BY 4.0 "
            "(https://creativecommons.org/licenses/by/4.0/); the countries an item names are matched by Vigie",
            "ours",
        ),
        Credit(
            "health_cdc",
            "U.S. Centers for Disease Control and Prevention (CDC), Travel Health Notices",
            "Source: U.S. Centers for Disease Control and Prevention (CDC), Travel Health Notices, https://wwwnc.cdc.gov/travel/notices "
            "(title, level, date and link only, as published; the notices are on the CDC's website at no charge). Use of this material "
            "does not imply endorsement by the CDC, HHS or the U.S. Government; the countries a title names are matched by Vigie",
            "ours",
        ),
    )
}

# The sentence the terms of MeteoAlarm oblige every redistributor to publish, word for word (terms of 2024-03-15,
# section 5, read on 2026-10-20: https://meteoalarm.org/en/live/page/terms-and-conditions).
METEOALARM_DISCLAIMER = (
    "Time delays between this website and the www.meteoalarm.org website are possible. For the most up-to-date "
    "awareness information as published by the participating National Meteorological and Hydrological Services, "
    "please refer to www.meteoalarm.org."
)

# What NASA asks of whoever provides FIRMS data to a third party, besides the credit above: its disclaimer. Word for word, the sentence that the FIRMS
# page puts under "Disclaimer", then the second paragraph of the full LANCE disclaimer (read on 2026-10-20: https://www.earthdata.nasa.gov/data/tools/firms
# and https://www.earthdata.nasa.gov/data/projects/lance/disclaimer). The full disclaimer goes on with the limits of liability and ends with the remark
# that the designations imply no opinion on any frontier: not reproduced. Every answer that carries fire detections has it.
FIRMS_DISCLAIMER = (
    "The information presented through LANCE, GIBS, Worldview, and FIRMS are provided “as is” and users bear all responsibility and "
    "liability for their use of data. Due to the spatial resolution and other characteristics of these data, their use for tactical "
    "decision-making or informing about conditions at a local scale are not advised."
)

# The ``source`` / ``sources`` names a hazard alert carries -> the credit of that source.
HAZARD_SOURCE_CREDITS: dict[str, str] = {
    "USGS": "usgs",
    "EMSC": "emsc",
    "GDACS": "gdacs",
    "NOAA_NWS": "noaa_nws",
    "USGS_VOLCANO": "usgs_volcano",
    "NHC": "noaa_nhc",
    "JTWC": "jtwc",
    "PTWC": "noaa_tsunami",
    "NTWC": "noaa_tsunami",
}

# The ``sources`` of a place named in ``near_places`` -> the credit of that source. A volcano carries the names of the hazard
# sources that report it (``HAZARD_SOURCE_CREDITS``); a fault carries ``GEM``; an active fire carries its FIRMS product(s);
# a point the user watches carries none.
PLACE_SOURCE_CREDITS: dict[str, str] = {
    "GEM": "gem_faults",
    "VIIRS_NOAA20_NRT": "nasa_firms",
    "VIIRS_NOAA21_NRT": "nasa_firms",
    "NASA_FIRMS": "nasa_firms",
}

# Blocks of data and the credits they carry (the order is the order of the text).
OPEN_METEO_WEATHER = ("open_meteo",)
MET_NORWAY_WEATHER = ("met_norway",)
AIR_QUALITY = ("open_meteo", "cams")
FLOOD = ("open_meteo", "glofas")
MARINE = ("open_meteo", "dwd_icon_wave")
SPACE_WEATHER = ("noaa_swpc",)
ECLIPSES = ("nasa_eclipses", "iers_eop")
ECLIPSE_ENSEMBLE = ("open_meteo", "ecmwf_ens")
ECLIPSE_PAST_YEARS = ("open_meteo", "era5")
RADAR = ("rainviewer",)
FIRES = ("nasa_firms",)
DROUGHT = ("vigieau",)
GASPAR_CATNAT = ("gaspar_catnat",)
PREALERT = ("ecmwf_opendata",)
AVALANCHE_SLF = ("slf_avalanche",)
AVALANCHE_EUREGIO = ("euregio_avalanche",)
AVALANCHE_BRA = ("meteofrance_bra",)
AVALANCHE_NVE = ("nve_avalanche",)
RAIN_PIAF = ("meteofrance_piaf",)
RAIN_RADAR_HALF_HOUR = ("meteofrance_radar_nowcast",)
METEOFRANCE_CLIMATE = ("meteofrance_climate",)
TIDES = ("fes2022b",)
TIDES_CALIBRATED = ("fes2022b", "refmar_tides")
TIDES_FIELD = ("fes2022b",)
TIDE_CORRECTION = ("shom_refmar",)
SURF_SPOTS = ("osm_spots", "gip_littoral_plages", "shom_ndf")
SURF = ("open_meteo", "copernicus_mfwam", "osm_spots", "gip_littoral_plages", "shom_ndf", "fes2022b")
SURF_BUOYS = ("candhis_stations", "osm_spots")
# Added to the credit of marine conditions that carry the temperature of the sea.
MARINE_SEA_TEMPERATURE = ("copernicus_ocean",)


def credit_text(*keys: str) -> str:
    """The text of the credits ``keys``, in order, without repeats. An unknown key is a bug and raises ``KeyError``."""
    return merge_credits(*(CREDITS[key].shown for key in keys)) or ""


def compact_credit(text: Optional[str]) -> Optional[str]:
    """``text`` with the credit of CAMS cut to its first sentence, which names the source: the compact snapshot is held to 16 KiB
    and repeats the credit on each of its zones. The notices of the licence are in every other answer and in the page of the credits.

    Whatever the year in it: an answer kept in a cache on New Year's Eve still says the year it was read."""
    before, after = CREDITS["cams"].text.split("[Year]")
    source = before.split(". ", 1)[0]
    return re.sub(re.escape(before) + r"\d{4}" + re.escape(after), lambda _match: source, text) if text else text


def merge_credits(*texts: Optional[str]) -> Optional[str]:
    """Join credit texts (each may already hold several), without repeats; ``None`` when there is none."""
    parts: list[str] = []
    for text in texts:
        for part in (text or "").split(SEPARATOR):
            if part and part not in parts:
                parts.append(part)
    return SEPARATOR.join(parts) if parts else None


def hazard_credit(hazard_id: str, sources: Iterable[str]) -> Optional[str]:
    """The credit of a hazard alert, from the sources that report it.

    A source this table does not know adds nothing (no credit is invented); an alert none of whose
    sources is known has no credit. A simulated alert is credited to no provider.
    """
    if hazard_id.startswith(SIMULATED_ID_PREFIX):
        return SIMULATION_CREDIT
    texts: list[Optional[str]] = []
    for source in sources:
        for name in str(source).split("+"):
            key = HAZARD_SOURCE_CREDITS.get(name.strip())
            if key is not None:
                texts.append(CREDITS[key].shown)
    return merge_credits(*texts)


def place_credit(sources: Iterable[str]) -> Optional[str]:
    """The credit of the places named in ``near_places``, from their ``sources`` (a name this table does not know adds nothing)."""
    texts: list[Optional[str]] = []
    for source in sources:
        for name in str(source).split("+"):
            key = PLACE_SOURCE_CREDITS.get(name.strip()) or HAZARD_SOURCE_CREDITS.get(name.strip())
            if key is not None:
                texts.append(CREDITS[key].shown)
    return merge_credits(*texts)


def has_fire_near_places(hazards: Iterable[Any]) -> bool:
    """Whether any hazard carries NASA FIRMS active fire detections in ``near_places``."""
    return any(
        place.kind == "fire"
        for hazard in hazards
        for place in (getattr(hazard, "near_places", None) or ())
    )


def merge_disclaimers(*texts: Optional[str]) -> Optional[str]:
    """Join distinct non-empty disclaimers with a blank line; ``None`` when there is none."""
    parts: list[str] = []
    for text in texts:
        cleaned = (text or "").strip()
        if cleaned and cleaned not in parts:
            parts.append(cleaned)
    return "\n\n".join(parts) if parts else None


def fires_disclaimer_for(hazards: Iterable[Any]) -> Optional[str]:
    """``FIRMS_DISCLAIMER`` when any hazard carries NASA FIRMS detections in ``near_places``, else ``None``."""
    return FIRMS_DISCLAIMER if has_fire_near_places(hazards) else None
