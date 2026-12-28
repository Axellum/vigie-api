"""Build the beaches and the ski areas of France (``app/data/beaches.json.gz``, ``app/data/ski-areas.json.gz``) from open data.

A phone that travels asks "which beaches, which ski areas are near me?": the places of the coast (``build_places.py``) stop at
metropolitan France and hold no beach, and no list of ski areas existed. Nothing is read from the Internet by the API: this script
downloads the sources once, when it is run, and writes the two files the API reads (``GET /v1/beaches``, ``GET /v1/ski/areas``)::

    python tools/build_beaches_ski_areas.py --cache-dir DIR            # download into DIR (kept for the next run), write both files
    python tools/build_beaches_ski_areas.py --cache-dir DIR --offline  # build from what DIR already holds, download nothing

Sources (the licences and the credits to give are in ``app/data/beaches.NOTICE.md``, ``app/data/ski-areas.NOTICE.md`` and
``app/attribution.py``):

- **beaches**: the named beaches of the IGN's BD TOPO (``detail_orographique`` of nature ``Plage``; Licence Ouverte 2.0), read through
  the WFS of the Géoplateforme, then the named ``natural=beach`` of OpenStreetMap (ODbL 1.0) that the IGN does not already hold. Kept in
  the territories the BD TOPO covers (``TERRITORIES``: metropolitan France with Corsica, the French West Indies with Saint-Martin and
  Saint-Barthélemy, French Guiana, La Réunion, Mayotte, Saint-Pierre-et-Miquelon), where its coastline tells a sea beach from another;
- **ski areas**: the named ``landuse=winter_sports`` areas of OpenStreetMap, drawn as ways or as multipolygon relations (the outline
  of a relation is asked apart, by its identifier: ``outlines_query``); the IGN's lifts in service (BD TOPO ``transport_par_cable``:
  drag lifts, chairlifts, gondolas and cable cars, other lifts and moving carpets) give each area its lifts. A cable for goods and a
  zip line are not lifts;
- **heights**: the height of the ground at both ends of each lift, read in the IGN's RGE ALTI (Licence Ouverte 2.0) through the
  altimetry service of the Géoplateforme (``ALTI_URL``, ``ALTI_RESOURCE``), ``ALTI_BATCH`` points a question (ADR 0059).

OpenStreetMap is asked through Overpass one request at a time, every answer kept in the cache (``overpass_gently`` of the build
abroad; ``--overpass-url`` names the instance to ask).

What Vigie works out (``derived`` in the answers):

- ``water``: a beach within ``SEA_KM`` of the IGN's land and sea limit at high water (BD TOPO ``limite_terre_mer`` of level ``Plus
  hautes eaux``) is a ``sea`` beach, unless it lies on a lake and not on that limit (``on_a_lake``: the limit follows the tide up the
  rivers, past the lakes beside them); any other one is on a lake or a river (``inland``);
- whether a beach that is not by the sea is a beach at all (``beside_water``): the BD TOPO must hold a water beside it (its
  ``surface_hydrographique``, then its ``troncon_hydrographique``). ``natural=beach`` of OpenStreetMap is also given to the sand of a
  riding school, of a garden or of a theme park, and the nature ``Plage`` of the BD TOPO to a few fields. Beside a pond and nothing else
  (``only_a_pond``), someone must also say that people bathe there: a bathing site of the file of the ministry in charge of health
  ("Qualité des sites de baignade", the one ``build_places.py`` reads) within ``OFFICIAL_KM``, or ``sport=swimming`` in OpenStreetMap. A
  town that sets deck chairs beside the pond of a park three weeks a year is no beach;
- ``exposure``: whether a ``sea`` beach faces the open sea (``open``) or lies in sheltered water (``sheltered``: a marine lake, a lagoon, a
  ria), from the shape of the same limit and the reefs of OpenStreetMap; left out when it is neither for sure (``tools/beach_exposure.py``);
- what is not a beach: a beach tagged private or disused in OpenStreetMap, a name of a whole stretch of coast (``NOT_A_BEACH``: "Côte
  d'Opale", "Plages du Débarquement"), which the BD TOPO files as a beach, and a name that says itself that the beach is no more or is
  not open to all (``GONE_OR_CLOSED``: "Ancienne plage", "N'existe plus", "Accès réglementé");
- the merge of the two sources of beaches: a beach of OpenStreetMap is dropped when an IGN beach of the same name is within
  ``SAME_NAME_KM`` or any IGN beach within ``MERGE_KM`` (the IGN's point is kept); two beaches of OpenStreetMap of the same name closer
  than ``SAME_NAME_KM`` are one (a long beach drawn in pieces). The name is compared without "Plage de", accents or capitals;
- the lifts of a ski area: a lift whose middle is inside the area. ``foot_m`` and ``top_m`` are the lowest and the highest end of
  those lifts: the ground at the station where a skier gets on or off, from the RGE ALTI. The BD TOPO's own height of the lift (its
  line, measured by photogrammetry: about 6 m above the ground, and more than 50 m away from it at 23 ends of 5,662 on 2026-11-29) is
  used only for an end the RGE ALTI has no height for. A lift without any height is counted and gives none; an area with no lift has
  no height (``null``), never a guess. An area across the border counts its French lifts only (the IGN's).

What is **not** in the files, because no open source gives it here: whether a beach is monitored or open, the water of today, whether
a ski area is open, its snow and its pistes. A beach has no locality: its name and its distance are what a phone shows. The code keeps
its own licence; the files are databases made with OpenStreetMap, **ODbL 1.0**, which is why each carries its own notice.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import re
import sys
import time
from functools import partial
from itertools import pairwise
from pathlib import Path
from typing import Any, Callable, Container, Iterable, Optional

from shapely import transform
from shapely.geometry import LineString, Point, Polygon, mapping
from shapely.geometry import shape as geojson_shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import polygonize, unary_union
from shapely.strtree import STRtree

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from tools.beach_exposure import SHORE_KM, exposures, reef_lines, reefs_query  # noqa: E402
from tools.build_geometries import download  # noqa: E402
from tools.build_places import QSB_SHA256, QSB_URL, Grid, check_pinned, clean  # noqa: E402
from tools.build_spots import FRANCE, OVERPASS_URLS, distance_km, osm_ref, position, slug  # noqa: E402

BEACHES_OUTPUT = REPO_ROOT / "app" / "data" / "beaches.json.gz"
SKI_AREAS_OUTPUT = REPO_ROOT / "app" / "data" / "ski-areas.json.gz"

WFS_URL = "https://data.geopf.fr/wfs/ows"
WFS_BEACHES = {"TYPENAMES": "BDTOPO_V3:detail_orographique", "CQL_FILTER": "nature='Plage'"}
WFS_LIFTS = {"TYPENAMES": "BDTOPO_V3:transport_par_cable", "CQL_FILTER": "etat_de_l_objet='En service'"}
WFS_COAST = {
    "TYPENAMES": "BDTOPO_V3:limite_terre_mer", "CQL_FILTER": "niveau='Plus hautes eaux'", "PROPERTYNAME": "cleabs,geometrie",
}  # fmt: skip
# The waters on land: their surfaces (lakes, ponds, wide rivers), and the lines of the watercourses, down to the streams.
WFS_WATERS = {"TYPENAMES": "BDTOPO_V3:surface_hydrographique", "PROPERTYNAME": "cleabs,nature,geometrie"}
WFS_STREAMS = {"TYPENAMES": "BDTOPO_V3:troncon_hydrographique", "PROPERTYNAME": "cleabs,nature,geometrie"}
WFS_PAGE = 5000

ALTI_URL = "https://data.geopf.fr/altimetrie/1.0/calcul/alti/rest/elevation.json"
ALTI_RESOURCE = "ign_rge_alti_wld"
# Points a question. The service answers a long list from a coarser grid: on 2026-11-29 the same points asked one by one, by 50 and by
# 120 differed by 0, 0 and up to 0.7 m, and by 400 by tens of metres. 50 gives what one point alone gives.
ALTI_BATCH = 50
ALTI_PAUSE_S = 1.1  # the service allows about a question a second; only a download waits

# South, west, north, east: the territories the BD TOPO covers. A beach elsewhere (OpenStreetMap places French Polynesia and New
# Caledonia in France) is not kept: the IGN's coastline does not reach it, so whether it is by the sea could not be told.
TERRITORIES = {
    "metropolitan France": (41.0, -5.6, 51.3, 9.8),
    "French West Indies": (14.3, -63.2, 18.2, -60.7),
    "French Guiana": (2.1, -54.7, 5.9, -51.5),
    "La Réunion": (-21.5, 55.1, -20.8, 55.9),
    "Mayotte": (-13.1, 44.9, -12.5, 45.4),
    "Saint-Pierre-et-Miquelon": (46.7, -56.5, 47.2, -56.1),
}

SEA_KM = 1.0
# Beaches by the sea whose limit at high water is farther than ``SEA_KM`` from their point, by ``source:ref``: the Grande plage of
# Gâvres, a long beach of the ocean whose next one, 1.1 km away, is by the sea.
SEA_FARTHER = {"osm:relation/15787524"}
FARTHER_SHORE_KM = 2.0  # how far the shore of those is looked for
# Beaches the shape of the coast says nothing sure of, and that two readers, apart, both saw facing the open sea on the aerial
# photographs (2026-12-27), by ``source:ref``.
OPEN_ON_THE_PHOTOGRAPH = {
    "ign:PAIOROGR0000000076159216",  # Plage de la Banche, Binic
    "osm:way/181316768",  # Plagette du Grand Nid, Sausset-les-Pins
    "osm:way/839836573",  # Plage Pointe des Douaniers (Ouest), Cap-d'Ail
}
# Beaches that the shape of the coast calls open and that have, or may have, calm water all the same: a reef or a bank that is not in
# OpenStreetMap, breakwaters that leave a view between them, a harbour, a pond behind a bar of shingle. Seen on the IGN's aerial photographs
# on 2026-12-26 and 27, every open beach of the catalogue; these, by ``source:ref``, have no exposure.
CALM_ON_THE_PHOTOGRAPH = {
    "ign:PAIOROGR0000000017254257",  # Plage des Souzeaux
    "ign:PAIOROGR0000000017254333",  # Plage de Ker Châlon
    "ign:PAIOROGR0000000017254334",  # Plage des Sapins
    "ign:PAIOROGR0000000017254335",  # Plage de la Tourette
    "ign:PAIOROGR0000000017254461",  # Plage Clemenceau
    "ign:PAIOROGR0000000023220574",  # Plage de Trégastel
    "ign:PAIOROGR0000000023220596",  # Plage de Dossen
    "ign:PAIOROGR0000000023220661",  # Plage de Park an Iliz
    "ign:PAIOROGR0000000023220674",  # ar Vale
    "ign:PAIOROGR0000000023220692",  # Plage des Crapauds
    "ign:PAIOROGR0000000023220723",  # Plage de Bilou
    "ign:PAIOROGR0000000023220744",  # Plage de la Chaise du Curé
    "ign:PAIOROGR0000000023220746",  # la Grève Blanche
    "ign:PAIOROGR0000000023220748",  # Porz Pôl
    "ign:PAIOROGR0000000023220807",  # Plage de Roc'h Gored
    "ign:PAIOROGR0000000023220808",  # Plage de Tahiti
    "ign:PAIOROGR0000000023220809",  # Plage du Cosmeur
    "ign:PAIOROGR0000000023220810",  # Plage du Penquer
    "ign:PAIOROGR0000000023220811",  # Plage du Kelenn
    "ign:PAIOROGR0000000023220866",  # Plage de Kervenni
    "ign:PAIOROGR0000000023220916",  # Plage de Trémazan
    "ign:PAIOROGR0000000023221045",  # Plage de Penn an Ero
    "ign:PAIOROGR0000000023221483",  # Plage du Fort
    "ign:PAIOROGR0000000023221507",  # Plage de Pouldohan
    "ign:PAIOROGR0000000023221608",  # Plage de Port Manec'h
    "ign:PAIOROGR0000000024229396",  # Plage Collignon
    "ign:PAIOROGR0000000024229399",  # Plage de la Saline
    "ign:PAIOROGR0000000024229628",  # Banc du Sud
    "ign:PAIOROGR0000000024229734",  # Port Homard
    "ign:PAIOROGR0000000024229740",  # Grande Grève
    "ign:PAIOROGR0000000024229762",  # Plage de Saint-Michel
    "ign:PAIOROGR0000000024229769",  # Plage de Pignochet
    "ign:PAIOROGR0000000025029705",  # Plage du Port Vieux
    "ign:PAIOROGR0000000028742263",  # Plage de Port Charlotte
    "ign:PAIOROGR0000000028742267",  # Plage de Saint-Marc
    "ign:PAIOROGR0000000028742338",  # Plage du Pavillon
    "ign:PAIOROGR0000000028742339",  # Plage de la Lande
    "ign:PAIOROGR0000000028742340",  # Plage Convert
    "ign:PAIOROGR0000000028742469",  # Plage de la Boutinardière
    "ign:PAIOROGR0000000028742483",  # Plage des Carrés
    "ign:PAIOROGR0000000028742493",  # Grande Plage
    "ign:PAIOROGR0000000028742521",  # Plage de la Source
    "ign:PAIOROGR0000000032370133",  # Plage du Gros Jonc
    "ign:PAIOROGR0000000032370289",  # Plage de Soubregeon
    "ign:PAIOROGR0000000032370840",  # Plage de la Palmyre
    "ign:PAIOROGR0000000032371025",  # Plage de l'Arnèche
    "ign:PAIOROGR0000000032371026",  # Plage de Suzac
    "ign:PAIOROGR0000000032371088",  # Plage des Vergnes
    "ign:PAIOROGR0000000032371089",  # Plage des Nonnes
    "ign:PAIOROGR0000000032371091",  # Conche des Cadets
    "ign:PAIOROGR0000000038465974",  # Plage de Saint-Vincent (Platja de Sant Vicenç)
    "ign:PAIOROGR0000000038467149",  # Plage d'el Canu (Platja del Canó)
    "ign:PAIOROGR0000000038467154",  # Plage d'el Saurel (Platja del Sorell)
    "ign:PAIOROGR0000000040206799",  # Plage des Galets
    "ign:PAIOROGR0000000040206802",  # Plage des Ours
    "ign:PAIOROGR0000000040206889",  # They de la Gracieuse
    "ign:PAIOROGR0000000040207188",  # Plage Bonneveine
    "ign:PAIOROGR0000000040207190",  # Plage de la Vieille Chapelle
    "ign:PAIOROGR0000000040207192",  # Plage de David
    "ign:PAIOROGR0000000040207193",  # Plages du Prado
    "ign:PAIOROGR0000000040207376",  # la Plageolle
    "ign:PAIOROGR0000000050698034",  # Plage de la Corniche
    "ign:PAIOROGR0000000059007602",  # le Grouin
    "ign:PAIOROGR0000000073937612",  # Plage des Sablettes
    "ign:PAIOROGR0000000073938093",  # Plage Gazagnaire
    "ign:PAIOROGR0000000073938134",  # Plage de la Figueirette
    "ign:PAIOROGR0000000074661513",  # Plage du Pourrousset
    "ign:PAIOROGR0000000074661907",  # Plage de la Croisette
    "ign:PAIOROGR0000000074662749",  # Plage des Grottes
    "ign:PAIOROGR0000000074662835",  # Plage Noire du Langoustier
    "ign:PAIOROGR0000000076158864",  # Plage de Toull Bihan
    "ign:PAIOROGR0000000076158879",  # Plage du Guerzido
    "ign:PAIOROGR0000000076158933",  # Plage de Porz-Garo
    "ign:PAIOROGR0000000076158966",  # Plage de Goaz Trez
    "ign:PAIOROGR0000000076159019",  # Plage de Saint-Quiriou
    "ign:PAIOROGR0000000076159042",  # Toull Bili
    "ign:PAIOROGR0000000076159157",  # Plage de Château Serein
    "ign:PAIOROGR0000000076159163",  # Plage du Bourg
    "ign:PAIOROGR0000000076159219",  # Plage Saint-Sieuc
    "ign:PAIOROGR0000000076159244",  # Plage des Briantais
    "ign:PAIOROGR0000000076159286",  # Plage de Jospinet
    "ign:PAIOROGR0000000076159297",  # Plage de Saint-Maurice
    "ign:PAIOROGR0000000076159298",  # Plage de la Grandville
    "ign:PAIOROGR0000000076159299",  # Plage de Bon Abri
    "ign:PAIOROGR0000000076159306",  # Grève des Courses
    "ign:PAIOROGR0000000087157582",  # Plage de Toulhars
    "ign:PAIOROGR0000000087157603",  # Plage de Port Maria
    "ign:PAIOROGR0000000087157721",  # les Sables Rouges
    "ign:PAIOROGR0000000087157820",  # Plage du Men Du
    "ign:PAIOROGR0000000087157821",  # Plage de Beaumer
    "ign:PAIOROGR0000000087157857",  # Plage de Men er Beleg
    "ign:PAIOROGR0000000087157877",  # Plage des Sables Blancs
    "ign:PAIOROGR0000000087157960",  # Plage de Rouvran
    "ign:PAIOROGR0000000087157986",  # Plage du Porigo
    "ign:PAIOROGR0000000087158145",  # Trech Yoc'h
    "ign:PAIOROGR0000000108327747",  # Plage de Vardiola
    "ign:PAIOROGR0000000108327923",  # Marina d'Arje
    "ign:PAIOROGR0000000109748173",  # Plage de l'Alga
    "ign:PAIOROGR0000000200678142",  # Plage de Monsieur Hulot
    "ign:PAIOROGR0000000221912458",  # Poull Zarab
    "ign:PAIOROGR0000000222419672",  # Pors ar Gored
    "ign:PAIOROGR0000000222419675",  # Plage de Roc'h Kroum
    "ign:PAIOROGR0000000222686449",  # Plage du Nomeur
    "ign:PAIOROGR0000000222686452",  # Porzh Kaig
    "ign:PAIOROGR0000000222905043",  # Plage Sud
    "ign:PAIOROGR0000000222934126",  # Plage du Grand Roucas
    "ign:PAIOROGR0000000222934128",  # Plage de l'Huveaune
    "ign:PAIOROGR0000000224679907",  # Porz Ronan
    "ign:PAIOROGR0000000224679908",  # Porz ar Roelen
    "ign:PAIOROGR0000000224679909",  # Toull Bili
    "ign:PAIOROGR0000000224679910",  # Toul an Truc
    "ign:PAIOROGR0000000224679911",  # an Aod Vihan
    "ign:PAIOROGR0000000224679912",  # Lenn A'Ballut
    "ign:PAIOROGR0000000224679914",  # Porz Ledan
    "ign:PAIOROGR0000000224679915",  # Sul Mari Rous
    "ign:PAIOROGR0000000224679916",  # Porz ar Blor
    "ign:PAIOROGR0000000224679917",  # Pleg Melen
    "ign:PAIOROGR0000000224679918",  # Pleg ar Porzh Bihan
    "ign:PAIOROGR0000000224679919",  # Boularc'h
    "ign:PAIOROGR0000000224679920",  # Feunteunigoù
    "ign:PAIOROGR0000000225292841",  # Plage Fernandel
    "ign:PAIOROGR0000000227503769",  # Plage du Pentagone
    "ign:PAIOROGR0000000227503784",  # Plage du Mérou
    "ign:PAIOROGR0000000229331865",  # Porz Doun
    "ign:PAIOROGR0000000229331866",  # Plage des Colons
    "ign:PAIOROGR0000000236745736",  # Plage de Kermingham
    "ign:PAIOROGR0000000241179896",  # Plage de la Palud
    "ign:PAIOROGR0000000245076496",  # Plage de Bon-Secours
    "ign:PAIOROGR0000000255807748",  # Saint-Vincent
    "ign:PAIOROGR0000000287845702",  # Plage de Korn ar Gazel
    "ign:PAIOROGR0000000289090484",  # Toull Mari Dentoc'h
    "ign:PAIOROGR0000000290427381",  # Plage du Petit Nice
    "ign:PAIOROGR0000000290427382",  # Plage du Skluz
    "ign:PAIOROGR0000000291509861",  # Plage du Larvotto
    "ign:PAIOROGR0000000305568291",  # Grève de Boulgueff
    "ign:PAIOROGR0000000305568292",  # Plage de Kerarzic
    "ign:PAIOROGR0000000314351128",  # Plage Nord
    "ign:PAIOROGR0000000314351129",  # Plage Boramar
    "ign:PAIOROGR0000000314351130",  # Plage de Port d'Avall
    "ign:PAIOROGR0000000314351132",  # Plage de la Balette
    "ign:PAIOROGR0000000320063575",  # Plage la Gracieuse
    "ign:PAIOROGR0000000320729741",  # Plage de Cavaou
    "ign:PAIOROGR0000000322413329",  # Plage de Sainte-Évette
    "ign:PAIOROGR0000000324223920",  # Plage du Pussou
    "ign:PAIOROGR0000000324386235",  # Plage de Piantarella
    "ign:PAIOROGR0000000325047743",  # Plage des Oursinières
    "ign:PAIOROGR0000000326868189",  # Plage de la Source
    "ign:PAIOROGR0000000326869941",  # Plage des Pins
    "ign:PAIOROGR0000000326876073",  # Plage du Lido
    "ign:PAIOROGR0000000327551983",  # Crique du Trou de Madame
    "ign:PAIOROGR0000000327552022",  # Plage de Renecros
    "ign:PAIOROGR0000000327802197",  # Plage du Casino
    "ign:PAIOROGR0000000327838410",  # Plage de l'Esplanade
    "ign:PAIOROGR0000000327838413",  # Plage de la Coudoulière
    "ign:PAIOROGR0000000327838416",  # Plage du Gaou
    "ign:PAIOROGR0000000329472104",  # Plage du Billou
    "ign:PAIOROGR0000000329876688",  # Plage de Perharidy
    "ign:PAIOROGR0000000330241821",  # Plage de Gouron
    "ign:PAIOROGR0000000330241825",  # Plage des Salins
    "ign:PAIOROGR0000000330241835",  # Plage de Pansard
    "ign:PAIOROGR0000000334042699",  # Plage des Amphores
    "ign:PAIOROGR0000000336503641",  # Grève de Porz Don
    "ign:PAIOROGR0000000336503644",  # Plage de Beg Mélard
    "ign:PAIOROGR0000000336593833",  # Plage de Richelot
    "ign:PAIOROGR0000000339185476",  # Plage Borély
    "ign:PAIOROGR0000000339422281",  # Beg ar C'hale
    "ign:PAIOROGR0000000343150758",  # Plage du Petit Sperono
    "ign:PAIOROGR0000000356673554",  # Plage du Grau d'Agde
    "ign:PAIOROGR0000000356673555",  # Plage de Saint-Vincent
    "ign:PAIOROGR0000001169868522",  # Plage de l'Autre Bord
    "ign:PAIOROGR0000001169868635",  # Plage des Raisins Clairs
    "ign:PAIOROGR0000001169868646",  # Plage de Gros Sable
    "ign:PAIOROGR0000001169868771",  # Plage de Roseau
    "ign:PAIOROGR0000001169869060",  # Plage de Petite Anse
    "ign:PAIOROGR0000001169869123",  # Plage de la Feuillère
    "ign:PAIOROGR0000001171439160",  # Baie Lucas
    "ign:PAIOROGR0000001171439161",  # le Galion
    "ign:PAIOROGR0000001171440732",  # Plage à Fanfan
    "ign:PAIOROGR0000001172058291",  # Plage à Fifi
    "ign:PAIOROGR0000001172058313",  # Plage de Petite Rivière
    "ign:PAIOROGR0000001172058315",  # Plage du Souffleur
    "ign:PAIOROGR0000001271242423",  # Plage Jupate
    "ign:PAIOROGR0000001271275017",  # Plage de l'Autre Bord
    "ign:PAIOROGR0000001369864474",  # Kawana
    "ign:PAIOROGR0000002000206281",  # Plage de la Pipe
    "ign:PAIOROGR0000002000206298",  # Plage de la Raie Profonde
    "ign:PAIOROGR0000002005112587",  # Plage du Château - Plage Publique
    "ign:PAIOROGR0000002005112591",  # Plage de Robinson - Plage Publique
    "ign:PAIOROGR0000002008281975",  # Plage de la Lèque et son Parc Paysager
    "ign:PAIOROGR0000002008339790",  # Plage des 4 Vaulx
    "ign:PAIOROGR0000002008339791",  # Plage de la Fosse
    "ign:PAIOROGR0000002008339799",  # Plage Kastel Yar
    "ign:PAIOROGR0000002008339800",  # Plage de Port Béni
    "ign:PAIOROGR0000002008339802",  # Plage de l'Île à Poule
    "ign:PAIOROGR0000002010464894",  # Plage du Pérello
    "ign:PAIOROGR0000002100062341",  # Carro
    "ign:PAIOROGR0000002101673554",  # Plage des Bébés
    "ign:PAIOROGR0000002101787791",  # Plage de la Ferriere
    "ign:PAIOROGR0000002201497192",  # Plage du Grazu
    "ign:PAIOROGR0000002201497195",  # Plage de Kerbihan
    "ign:PAIOROGR0000002201519575",  # Plage de la Chapelle
    "ign:PAIOROGR0000002202848960",  # Plage de Porh Koustic
    "ign:PAIOROGR0000002203866044",  # Plage de la Baie
    "ign:PAIOROGR0000002203906119",  # Plage de Montal
    "ign:PAIOROGR0000002203906120",  # Plage des Alizés
    "ign:PAIOROGR0000002204234202",  # Plage de Port Andro
    "ign:PAIOROGR0000002204891466",  # Soukana Plage
    "ign:PAIOROGR0000002205623099",  # Plage de la Caye d'Argent
    "ign:PAIOROGR0000002205708377",  # Plage de Grand-Bourg
    "ign:PAIOROGR0000002205717424",  # Plage du Lizeau
    "ign:PAIOROGR0000002205717425",  # Plage de Poul Perneau
    "ign:PAIOROGR0000002205717429",  # Plage du Rohu
    "ign:PAIOROGR0000002205717430",  # Plage du Drehen
    "ign:PAIOROGR0000002206951481",  # Plage de Plaisance
    "ign:PAIOROGR0000002206951482",  # Plage de Foulerot
    "ign:PAIOROGR0000002206955270",  # Plage de Saint-Eulard
    "ign:PAIOROGR0000002207475122",  # Plage de la Grève
    "ign:PAIOROGR0000002207475124",  # Plage de Cherrueix
    "ign:PAIOROGR0000002209422157",  # Grève de Fonteneau
    "ign:PAIOROGR0000002209532571",  # Plage de Bas du Fort
    "ign:PAIOROGR0000002215506302",  # Plage du Port de Pen Lan
    "ign:PAIOROGR0000002215506468",  # Plage des Amoureux
    "ign:PAIOROGR0000002215509390",  # Plage du Rohu
    "ign:PAIOROGR0000002215509694",  # Plage de Porh Puns
    "ign:PAIOROGR0000002215510763",  # Plage du Loguy
    "ign:PAIOROGR0000002215521095",  # Plage du Lomer
    "ign:PAIOROGR0000002215521096",  # Plage de la Source
    "ign:PAIOROGR0000002215577797",  # Plage de Kerhostin
    "ign:PAIOROGR0000002223370513",  # Plage de Saint-Julien
    "ign:PAIOROGR0000002223717854",  # Plage de la Française
    "ign:PAIOROGR0000002245460495",  # Plage du Môle
    "ign:PAIOROGR0000002273226824",  # Plage de Gwisselier
    "ign:PAIOROGR0000002275547952",  # Plage du Martray
    "ign:PAIOROGR0000002275547953",  # Plage du Boutillon
    "ign:PAIOROGR0000002287574733",  # Port de l'Église
    "ign:PAIOROGR0000002287574741",  # Plage Bleue
    "ign:PAIOROGR0000002287574743",  # Plage sous le Phare
    "ign:PAIOROGR0000002287574744",  # Treh Sinago
    "ign:PAIOROGR0000002287903802",  # Plage du Fort Neuf
    "ign:PAIOROGR0000002292227028",  # Plage du Toul Keun
    "ign:PAIOROGR0000002330158082",  # Plage de la Saline
    "ign:PAIOROGR0000002332049193",  # Plage de Neuvillette
    "ign:PAIOROGR0000002332050375",  # Plage du Parc
    "ign:PAIOROGR0000002332050377",  # Plage du Pointreau
    "ign:PAIOROGR0000002333961667",  # Plage de Tahiti
    "ign:PAIOROGR0000002341953209",  # Plage de l'Anse Laborde
    "ign:PAIOROGR0000002341953226",  # Plage des Dauphins
    "ign:PAIOROGR0000002341953236",  # Plage de l'Anse Talisseronde
    "ign:PAIOROGR0000002341953239",  # Plage de l'Anse Feuillère
    "ign:PAIOROGR0000002341953242",  # Plage de Grande Anse
    "ign:PAIOROGR0000002477099341",  # Plage du Concié
    "ign:PAIOROGR0000002477593655",  # Plage du Conseil
    "ign:PAIOROGR0000002478482009",  # Cochéro
    "ign:PAIOROGR0000002488130429",  # Plage du Grand Vieil
    "ign:PAIOROGR0000002489100472",  # Plage de Furnellu
    "ign:PAIOROGR0000002490599306",  # Plage du Butin
    "ign:PAIOROGR0000002499987714",  # Plage le Petit Méjean
    "ign:PAIOROGR0000002500005243",  # Plage de Saint Gervais
    "ign:PAIOROGR0000002500005245",  # Plage des Aigues Douces
    "ign:PAIOROGR0000002500005257",  # Calanque du Petit Nid
    "ign:PAIOROGR0000002500005274",  # Plage Calanque de Sugiton
    "ign:PAIOROGR0000002500239434",  # Pointe Faula
    "ign:PAIOROGR0000002500509559",  # Plage des Combattants
    "ign:PAIOROGR0000002501027864",  # Poul C'horz
    "ign:PAIOROGR0000002501027891",  # Plage de Kergoz
    "ign:PAIOROGR0000002501027892",  # Plage de Porz Matéano
    "ign:PAIOROGR0000002501027896",  # Porz Leien
    "ign:PAIOROGR0000002501027899",  # Argoumanant
    "ign:PAIOROGR0000002501027918",  # Plage de la Digue -Port de Moguériec
    "ign:PAIOROGR0000002501027962",  # Plage des 4 Vents
    "ign:PAIOROGR0000002501027972",  # Aod Vraz
    "ign:PAIOROGR0000002501028080",  # Pointe de Perharidy
    "ign:PAIOROGR0000002501028410",  # Plage de la Sablière - Dunes de Keremma
    "ign:PAIOROGR0000002501030567",  # Porz Breign
    "ign:PAIOROGR0000002501030617",  # Plage du Curnic
    "ign:PAIOROGR0000002501030624",  # Plage Enez Glaz
    "ign:PAIOROGR0000002501240027",  # Plage des Dauphins - Plage Publique
    "ign:PAIOROGR0000002501250449",  # Plage des Oursins
    "ign:PAIOROGR0000002501250451",  # Plage Luc Provensal
    "ign:PAIOROGR0000002501397639",  # Plage les Arènes
    "ign:PAIOROGR0000002501397640",  # Plage la Brise de Mer
    "ign:PAIOROGR0000002502074903",  # Plage de l'Épi
    "osm:node/11046416204",  # crique Saint-Colomban sud
    "osm:node/12159459236",  # Plage du port de plaisance ouest
    "osm:node/12222615171",  # Bouée de la zone de baignade plage
    "osm:node/12228474252",  # Ot ar Tres
    "osm:node/12468480545",  # Blockhaus
    "osm:node/12556794118",  # plage de tharon
    "osm:node/13034064294",  # Plage de la Salie
    "osm:node/13873717803",  # Petite Anse
    "osm:node/13993449146",  # Plage de la Vierge
    "osm:node/1723311450",  # Dunes de Kéremma
    "osm:node/1723311734",  # Plage de la Redoute
    "osm:node/1723311737",  # Plage de la pointe du Banc
    "osm:node/1723311762",  # Plage des Salins
    "osm:node/289544491",  # Aod ar Ouis
    "osm:node/4868381780",  # Pointe de Pen Maryse
    "osm:node/7040982028",  # Crique de Poulgueguen
    "osm:node/7779497962",  # Plage de la Gavinette
    "osm:node/7999992252",  # Plage naturiste
    "osm:node/8979986414",  # Plage des Camélias
    "osm:node/8980012019",  # Plage des Jacinthes
    "osm:node/9981230298",  # Toutou Beach
    "osm:relation/14614364",  # Plage de l'Anse Rivière
    "osm:relation/288006",  # Plage Petite Afrique
    "osm:relation/288007",  # Plage des Fourmis
    "osm:relation/3579413",  # plage d'Achiarina
    "osm:relation/3621775",  # Grève Rose
    "osm:relation/4055819",  # Les Trois Roches
    "osm:relation/4081619",  # Le Port de la Motte
    "osm:relation/4835431",  # Plage de Gilberge
    "osm:relation/5449863",  # Plage de la Sentinelle
    "osm:relation/5449867",  # Plage du port
    "osm:relation/5479045",  # Plage de Port le Goff
    "osm:relation/6322578",  # Plage de Saint-Aubin
    "osm:relation/6322924",  # Plage de la Table
    "osm:relation/8631400",  # Plage de Belle Fontaine
    "osm:relation/8634167",  # Plage de Kerloupiots
    "osm:relation/8634168",  # Plage de Ker Villès
    "osm:relation/8634169",  # Plage de Kerlédé
    "osm:relation/8724844",  # Porzh ar Roc'h Vran
    "osm:relation/9574880",  # Plage des Grandes Cayes
    "osm:way/1095595770",  # Plage naturiste des Vieux Salins
    "osm:way/1103397097",  # Plage du Dibennou
    "osm:way/111550691",  # Plage de la Grière
    "osm:way/115714837",  # Plage de Buglais
    "osm:way/1196098598",  # Plage du Cruckin
    "osm:way/121108548",  # Plage de la Bastille
    "osm:way/1212699113",  # Les Pierres-Plates
    "osm:way/1212701122",  # Calanque des Moines
    "osm:way/1218055479",  # an aod ar marc'h
    "osm:way/122819838",  # Plage du Breneguy
    "osm:way/1302857742",  # Plage de Maréchal
    "osm:way/135709323",  # Plage du Port-Marie
    "osm:way/136316760",  # Plage de Grand Cul-de-Sac
    "osm:way/136316762",  # Plage de Petit Cul-de-Sac
    "osm:way/1378598150",  # Mardi gras
    "osm:way/1394547653",  # La Grande Plage
    "osm:way/1421351947",  # Roc'h Annick
    "osm:way/1428799543",  # Plage Bleue
    "osm:way/1447014483",  # Plage du Lancastria
    "osm:way/147054638",  # Arbitru
    "osm:way/1494402922",  # Plage de Proires
    "osm:way/1494402923",  # Plage de la Passe Blanche
    "osm:way/1494452692",  # La Piscine
    "osm:way/1497408064",  # Plage Lauzin
    "osm:way/1550868016",  # Grève de Toul-Trez
    "osm:way/1553949720",  # Plage de Pointes Longues
    "osm:way/163079177",  # Plage des Cures
    "osm:way/163807398",  # Calanque de Jeffrey
    "osm:way/172531620",  # Plage de la Ponche
    "osm:way/176020636",  # Crique de Port Maria
    "osm:way/176021706",  # Crique de la Reine Victoria
    "osm:way/18893856",  # Grande Plage
    "osm:way/221955311",  # Plage de Beg Ar Skeiz
    "osm:way/224195112",  # Plage de Saint-Georges de Didonne
    "osm:way/224876728",  # Cala Longa
    "osm:way/224876865",  # Barcaju
    "osm:way/224877443",  # Crique
    "osm:way/224880825",  # Crique
    "osm:way/224886579",  # Stagnolo
    "osm:way/224886589",  # Pisciu Cane
    "osm:way/226398145",  # Plage du Petit Pérello
    "osm:way/228592421",  # Porz Gelen
    "osm:way/228850019",  # Poull Gwenn Gereur
    "osm:way/229472004",  # Plage de Crève-Coeur
    "osm:way/232799446",  # Plage de Pors Hir
    "osm:way/233865494",  # Plage de Melon
    "osm:way/242386518",  # Plage de la Petite Côte
    "osm:way/251645973",  # Grève des Curés
    "osm:way/251645974",  # Toul Bihan
    "osm:way/255992150",  # Plage des Sables Rouges
    "osm:way/258423014",  # Cala di Conca
    "osm:way/260630161",  # Plage de la Redoute
    "osm:way/26123488",  # Plage de La Rague
    "osm:way/261400606",  # Plage de Boulogne-sur-Mer
    "osm:way/26203732",  # Palavas Ouest
    "osm:way/264915497",  # Plage des Trois Curés
    "osm:way/266456461",  # Plage du Bassin Dombret
    "osm:way/26755199",  # La Mine d'Or
    "osm:way/27047493",  # Plage du Vaugamont
    "osm:way/28146099",  # Plage Rondelli
    "osm:way/282397906",  # Lafarge
    "osm:way/285355870",  # Plage de Pontaillac
    "osm:way/300003345",  # Roc'h Hir
    "osm:way/300443759",  # Plage de l'île Instan
    "osm:way/302507499",  # Plage de Pinareddu
    "osm:way/328949294",  # Plage Porz Gwen
    "osm:way/338488283",  # Plage de la Fontanette
    "osm:way/339368722",  # Plage de la Glaye
    "osm:way/340205259",  # Anse à la Vierge
    "osm:way/340205260",  # Anse aux Moines
    "osm:way/358562272",  # Plage de Roux
    "osm:way/361686504",  # Plage de Beg Douar
    "osm:way/36867265",  # Plage de Bonne Anse
    "osm:way/37098727",  # Plage du Grau d'Agde
    "osm:way/372809397",  # Plage la Testa
    "osm:way/372809399",  # Kite Beach
    "osm:way/385638398",  # Plage de la Sintelette
    "osm:way/390657267",  # Pinarellu
    "osm:way/392740863",  # Plage de La Revellata
    "osm:way/396096245",  # Plage de Castel Erek
    "osm:way/403538607",  # Plage de Ty ar Lia
    "osm:way/438962648",  # Porz an Iliz
    "osm:way/438962649",  # Porz ar Gored
    "osm:way/438962651",  # Ar Vouge
    "osm:way/438962652",  # An oad trez
    "osm:way/451761614",  # Poull C'horz
    "osm:way/475876732",  # Plage de l'Anse Tabarin
    "osm:way/476299088",  # Plage de Virechat
    "osm:way/480873469",  # Plage de Cosmy
    "osm:way/481039982",  # Plage de l'Anse Bonneville
    "osm:way/481041976",  # Plage de l'Anse Azerot
    "osm:way/482242769",  # Plage de Baie Coco
    "osm:way/482991934",  # Plage de la Petite Anse Macabou
    "osm:way/483033029",  # Plage de l'Anse Mitan
    "osm:way/483215640",  # Plage d'Anse Grosse Roche
    "osm:way/483230029",  # Plage de l'Anse aux Bois
    "osm:way/483230281",  # Plage de l'Anse Michel
    "osm:way/483233147",  # Plage de l'Îlet Chevalier
    "osm:way/483639033",  # Plage de la Cherry
    "osm:way/483690174",  # Plage de l'Anse à l'Âne
    "osm:way/485581693",  # Plage d'Anse La Balle
    "osm:way/487931695",  # Plages des Galets
    "osm:way/514040166",  # Reden
    "osm:way/517022062",  # Port Neuf
    "osm:way/539500139",  # La jetée
    "osm:way/543082924",  # Plage de la Luzéronde
    "osm:way/576075962",  # Grèves de Kerroc'h
    "osm:way/604051090",  # Grève du Prat Ledan
    "osm:way/621962235",  # Plage de Villès-Martin
    "osm:way/624113097",  # Plage de Butin
    "osm:way/627028864",  # Porzh ar Vagoù
    "osm:way/645333835",  # Plage d'Antigues
    "osm:way/67301170",  # Cala di Chiesa
    "osm:way/680617388",  # Plage du Caducet
    "osm:way/687580325",  # Plage de Fromentine
    "osm:way/702424736",  # Plage de la Roussellerie
    "osm:way/71042985",  # Petit Guerzido
    "osm:way/719642480",  # Plage de l'Embellie
    "osm:way/767480613",  # plage de Roc'h Ar Skoed
    "osm:way/78581160",  # conche de gilet
    "osm:way/80645456",  # Plage d'Agay
    "osm:way/833497017",  # Plage de la Réserve
    "osm:way/92762431",  # Plage du Port
    "osm:way/956537496",  # Plage du Vivier
    "osm:way/956537498",  # Plage du Crapaud
    "osm:way/964967491",  # Farah Diba
    "osm:way/965245019",  # Plage du Voleur
    "osm:way/973669937",  # Plage des Cigales
    "osm:way/97901801",  # Plage de l'Aiglon
}
# How far the water of a beach that is not by the sea may be from its point. Settings of ours, read on the IGN's aerial photographs on
# 2026-12-28 for the 51 beaches a doubt was left on. The point of a beach is often the middle of a large strand: a lake or a river of
# ``LARGE_WATER_M2`` may be ``LARGE_WATER_M`` away (the beach of the campsite of Seltz: 114 m), any other water, a stream or a pond, must
# be within ``ANY_WATER_M`` (the ponds beside the sand of a riding school or of a theme park are 85 and 120 m away).
LARGE_WATER_M2 = 10_000.0
LARGE_WATER_M = 150.0
ANY_WATER_M = 50.0
# A beach this close to the sea is by the sea whatever other water is beside it; farther (up to ``SEA_KM``), a lake it lies on decides.
ON_THE_SHORE_KM = 0.3
# The IGN's kinds (``nature``) of still water on land. An estuary, a river ("Ecoulement naturel") or a lagoon is not one of them.
LAKES = {"Lac", "Mare", "Plan d'eau de gravière", "Réservoir-bassin", "Retenue", "Retenue-barrage", "Retenue-digue"}
# A still water smaller than this is a pond: the ponds of the four places it leaves out are 0.5 to 2.4 ha, and the smallest still water
# of a beach kept with neither an official bathing site nor `sport=swimming` is 3.2 ha (le Banc de Grès). A setting of ours, read on the
# photographs on 2026-12-28.
POND_M2 = 30_000.0
OFFICIAL_KM = 1.0  # how far the point of the official bathing site of a beach may be from the point of the beach
OFFICIAL_MIN = 3000  # fewer sites with a position than this is a file cut short (3,340 in that of 2026): the real beaches would go
PARK_M = 2000  # how far from a beach the outline of the theme park around it is looked for
SAME_NAME_KM = 1.5
MERGE_KM = 0.2
CLOSED_ACCESS = {"private", "no"}
# The BD TOPO files the names of whole stretches of coast under ``Plage`` (Côte d'Opale, Côte Fleurie, the Plages du Débarquement): they
# are not beaches one goes to, and their point is often kilometres inland.
NOT_A_BEACH = re.compile(r"^(?:côtes? |plages du débarquement$)", re.IGNORECASE)
# A name that says itself that there is no beach any more, or none that anyone may go to. "Plage privée" is not one: the sand of a beach
# concession is still walked on.
GONE_OR_CLOSED = re.compile(
    r"^ancien(?:ne)?s? (?:plage|base|baignade)|n['’]existe plus|\(closed\)|acc[eè]s r[eéè]glement[eé]", re.IGNORECASE
)
# The IGN's kinds of lifts (``nature``) and the kind written in the file; a kind left out is not a lift for skiers.
LIFT_KINDS = {
    "Téléski": "drag",
    "Télésiège": "chair",
    "Télécabine, téléphérique": "gondola",
    "Autre remontée mécanique": "other",
    "Tapis roulant de stations de montagne": "other",
}
NO_HEIGHT = -999.0  # the IGN writes -1000 for a lift whose height was not measured
SHAPE_TOLERANCE_DEG = 0.0005  # about 50 m: the outline kept to tell whether a point is inside an area
BEACH_PREFIX = re.compile(r"^plages?-(?:de-la-|de-l-|des-|du-|de-|d-)?")
OSM_TIMEOUT_S = 300  # what Overpass may take for one question of ``osm_queries``
OUTLINES_TIMEOUT_S = 300  # what Overpass may take for the outlines of the areas drawn as relations (``outlines_query``)


def osm_queries() -> dict[str, str]:
    """The questions asked to Overpass, by name."""

    def q(body: str, output: str) -> str:
        return f"[out:json][timeout:{OSM_TIMEOUT_S}];{FRANCE}{body}out{output};"

    return {
        "beach": q('(nwr["natural"="beach"]["name"](area.fr););', " center tags"),
        "ski": q(
            '(way["landuse"="winter_sports"]["name"](area.fr);relation["landuse"="winter_sports"]["name"](area.fr););',
            " geom tags",
        ),
        "parks": q(
            f'nwr["natural"="beach"]["name"](area.fr)->.b;wr["tourism"="theme_park"](around.b:{PARK_M})->.p;'
            ".p map_to_area->.parks;nwr.b(area.parks);",
            " ids",
        ),
    }


def outlines_query(ids: Iterable[int]) -> str:
    """The ski areas drawn as relations, by their identifiers, with the geometry of their members (``out geom``). The questions of
    the places (``osm_queries``, ``country_query`` of the build abroad) write them out at the ``tags`` level, which leaves the
    members out: every relation of their answers had none, and 15 areas of France and 197 of 15 other countries were taken for
    areas without an outline (2026-12-01). Asked apart and by identifier (no area to work out: a light question, which a busy
    instance still answers), so that the answers of the questions of the places in the cache stay good."""
    return (
        f"[out:json][timeout:{OUTLINES_TIMEOUT_S}];relation(id:{','.join(str(i) for i in sorted(set(ids)))});out geom;"
    )


def bare_relations(elements: Iterable[dict[str, Any]]) -> list[int]:
    """The identifiers of the ski areas drawn as relations that came without their members."""
    return sorted(
        {
            e["id"]
            for e in elements
            if e["type"] == "relation" and e.get("tags", {}).get("landuse") == "winter_sports" and not e.get("members")
        }
    )


def with_outlines(elements: Iterable[dict[str, Any]], outlines: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """The elements, each relation that came without its members replaced by the same relation with them (an answer of
    ``outlines_query``); an element with no outline in ``outlines`` stays as it came, and is then left out as having no outline."""
    full = {osm_ref(e): e for e in outlines if e["type"] == "relation" and e.get("members")}
    return [full.get(osm_ref(e), e) if e["type"] == "relation" and not e.get("members") else e for e in elements]


def ski_elements(
    answer: dict[str, Any], cache: Path, offline: bool, ask: Callable[..., dict[str, Any]]
) -> tuple[list[dict[str, Any]], list[str], str]:
    """The ski areas of the answer of the ``ski`` question with the outlines of those drawn as relations (one more question,
    ``outlines_query``), the OpenStreetMap date of that question's answer, and a line on what was asked."""
    elements = answer["elements"]
    bare = bare_relations(elements)
    if not bare:
        return elements, [], "ski areas: no relation without its outline"
    question = outlines_query(bare)
    if offline and not (cache / f"overpass-{hashlib.sha256(question.encode()).hexdigest()[:16]}.json").exists():
        raise FileNotFoundError("no Overpass answer in the cache for the outlines of the ski areas drawn as relations")
    raw = ask(question, cache, timeout_s=OUTLINES_TIMEOUT_S + 60)
    if raw.get("remark"):
        raise RuntimeError(f"outlines of the ski areas: Overpass says {raw['remark']!r}: the answer is not whole")
    found = sum(1 for e in raw["elements"] if e["type"] == "relation" and e.get("members"))
    line = f"ski areas: {found} of {len(bare)} relations with their outline"
    return with_outlines(elements, raw["elements"]), [raw["osm3s"]["timestamp_osm_base"]], line


def wfs(params: dict[str, str], cache: Path, name: str, offline: bool) -> dict[str, Any]:
    """Every feature of a WFS query of the Géoplateforme, as GeoJSON, read ``WFS_PAGE`` at a time (each page kept in the cache)."""
    features: list[dict[str, Any]] = []
    stamps: list[str] = []
    while True:
        path = cache / f"{name}-{len(features) // WFS_PAGE:03d}.json"
        if not offline:
            query = {
                "SERVICE": "WFS", "VERSION": "2.0.0", "REQUEST": "GetFeature", "OUTPUTFORMAT": "application/json",
                "COUNT": str(WFS_PAGE), "STARTINDEX": str(len(features)), "SORTBY": "cleabs",
            }  # fmt: skip
            download(WFS_URL, path, {**query, **params})
        page = json.loads(path.read_text(encoding="utf-8"))
        features += page["features"]
        stamps.append(page["timeStamp"])
        if not page["features"] or len(features) >= page["numberMatched"]:
            break
    if len(features) != page["numberMatched"]:
        raise ValueError(f"{name}: {len(features)} features read of {page['numberMatched']}")
    return {"features": features, "timeStamp": min(stamps)}


def lines_of(features: Iterable[dict[str, Any]]) -> list[list[tuple[float, float]]]:
    """The ``(lat, lon)`` points of each line of (Multi)LineString features."""
    lines = []
    for feature in features:
        geometry = feature["geometry"]
        parts = [geometry["coordinates"]] if geometry["type"] == "LineString" else geometry["coordinates"]
        lines += [[(float(c[1]), float(c[0])) for c in part] for part in parts]
    return lines


def in_territory(at: tuple[float, float]) -> bool:
    return any(south <= at[0] <= north and west <= at[1] <= east for south, west, north, east in TERRITORIES.values())


# --- beaches ------------------------------------------------------------------------------------------------------------------


def beach_key(name: str) -> str:
    """``Plage de l'Anse Figuier`` and ``Anse Figuier`` -> ``anse-figuier``."""
    return BEACH_PREFIX.sub("", slug(name)) or slug(name)


def ign_beaches(geojson: dict[str, Any]) -> list[dict[str, Any]]:
    found = []
    for feature in geojson["features"]:
        props, (lon, lat) = feature["properties"], feature["geometry"]["coordinates"][:2]
        name = clean(props.get("toponyme"))
        if name and not NOT_A_BEACH.match(name) and not GONE_OR_CLOSED.search(name):
            found.append({"name": name, "at": (float(lat), float(lon)), "source": "ign", "ref": props["cleabs"]})
    return sorted(found, key=lambda b: b["ref"])


def osm_beaches(elements: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    found = []
    for element in elements:
        tags = element.get("tags", {})
        at, name = position(element), clean(tags.get("name"))
        if at is None or not name or NOT_A_BEACH.match(name) or GONE_OR_CLOSED.search(name):
            continue
        if tags.get("access") in CLOSED_ACCESS or tags.get("disused") == "yes":
            continue
        beach = {"name": name, "at": at, "source": "osm", "ref": osm_ref(element)}
        if "swimming" in tags.get("sport", "").split(";"):
            beach["swimming"] = True
        found.append(beach)
    return sorted(found, key=lambda b: b["ref"])


def merge_beaches(
    ign: list[dict[str, Any]], osm: list[dict[str, Any]], key: Callable[[str], str] = beach_key
) -> list[dict[str, Any]]:
    """The IGN's beaches, then those of OpenStreetMap that are not one of them (see the module docstring); two names are the same
    when their ``key`` is (the build abroad gives one that keeps the letters of every script)."""
    kept = list(ign)
    any_grid, named = Grid(), Grid()
    for beach in ign:
        any_grid.add(*beach["at"])
        named.add(*beach["at"], key(beach["name"]))
    for beach in osm:
        name = key(beach["name"])
        if any_grid.nearest(beach["at"], MERGE_KM) is not None or _same_name_near(named, beach["at"], name):
            continue
        kept.append(beach)
        named.add(*beach["at"], name)
    return kept


def _same_name_near(grid: Grid, at: tuple[float, float], key: str) -> bool:
    span = 1 + int(SAME_NAME_KM / (grid.cell * 111.195 * 0.2))
    ci, cj = grid.key(*at)
    for i in range(ci - span, ci + span + 1):
        for j in range(cj - span, cj + span + 1):
            for lat, lon, other in grid.cells.get((i, j), ()):
                if other == key and distance_km(at, (lat, lon)) <= SAME_NAME_KM:
                    return True
    return False


def coast_near(beaches: list[dict[str, Any]], coast: Iterable[list[tuple[float, float]]]) -> Grid:
    """The points of the coastline (each segment cut every 0.2 km) that lie in the cells around a beach: the rest is not needed."""
    wanted: set[tuple[int, int]] = set()
    grid = Grid()
    for beach in beaches:
        ci, cj = grid.key(*beach["at"])
        wanted.update((ci + i, cj + j) for i in (-1, 0, 1) for j in (-2, -1, 0, 1, 2))
    for points in coast:
        for a, b in pairwise(points):
            steps = max(
                1, int(distance_km(a, b) / 0.2) + 1
            )  # a long straight segment can pass a beach far from its ends
            for s in range(steps + 1):
                at = (a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps)
                if grid.key(*at) in wanted:
                    grid.add(*at)
    return grid


Water = tuple[float, float, str]  # its distance from the point (m), its area (m², 0 for a watercourse) and its nature
Waters = Callable[[tuple[float, float]], list[Water]]


def waters_at(features: Iterable[dict[str, Any]], at: tuple[float, float]) -> list[Water]:
    """The waters of GeoJSON features (surfaces or lines) seen from the point, nearest first, on a plane laid at the point."""
    metres = (111_195.0 * math.cos(math.radians(at[0])), 111_195.0)
    found = []
    for feature in features:
        plane = transform(geojson_shape(feature["geometry"]), lambda lonlat: (lonlat - (at[1], at[0])) * metres)
        found.append((plane.distance(Point(0.0, 0.0)), plane.area, feature["properties"].get("nature") or ""))
    return sorted(found)


def ask_waters(source: dict[str, str], name: str, cache: Path, offline: bool) -> Waters:
    """What asks the BD TOPO for its waters within ``LARGE_WATER_M`` of a point, one question a point, each answer kept in the cache."""

    def ask(at: tuple[float, float]) -> list[Water]:
        lat, lon = round(at[0], 5), round(at[1], 5)
        near = f"DWITHIN(geometrie,POINT({lat} {lon}),{LARGE_WATER_M:g},meters)"  # latitude first, as the WFS reads it
        params = {**source, "CQL_FILTER": near}
        return waters_at(wfs(params, cache / name, f"{lat},{lon}", offline)["features"], at)

    return ask


def beside_water(at: tuple[float, float], surfaces: Waters, streams: Waters, in_a_park: bool = False) -> bool:
    """Whether a water on land is beside the point: a large one within ``LARGE_WATER_M``, or any one within ``ANY_WATER_M``. In a theme
    park only a large one counts: the ponds there are part of the scenery (the pirates' cove of a park near Paris)."""
    around = surfaces(at)
    if any(distance <= LARGE_WATER_M and area >= LARGE_WATER_M2 for distance, area, _ in around):
        return True
    if in_a_park:
        return False
    return any(distance <= ANY_WATER_M for distance, _, _ in around) or any(d <= ANY_WATER_M for d, _, _ in streams(at))


def only_a_pond(at: tuple[float, float], surfaces: Waters, streams: Waters) -> bool:
    """Whether the water beside the point is still and small, with no river: the pond of a park, more often than a place to bathe."""
    around = [(area, nature) for distance, area, nature in surfaces(at) if distance <= LARGE_WATER_M]
    return (
        bool(around)
        and all(area < POND_M2 and nature in LAKES for area, nature in around)
        and not any(distance <= ANY_WATER_M for distance, _, _ in streams(at))
    )


def official_sites(rows: Iterable[dict[str, str]], at_least: int = OFFICIAL_MIN) -> Grid:
    """Every bathing site of the official file, by the sea, on a lake or on a river, whatever the class of its water; a file with
    fewer than ``at_least`` is refused."""
    grid, count = Grid(), 0
    for row in rows:
        if row["latitude"] and row["longitude"]:
            grid.add(float(row["latitude"]), float(row["longitude"]))
            count += 1
    if count < at_least:
        raise RuntimeError(f"the official bathing sites: {count} with a position, {at_least} at least expected: not the whole file")
    return grid


def on_a_lake(at: tuple[float, float], surfaces: Waters) -> bool:
    return any(d <= ANY_WATER_M and area >= LARGE_WATER_M2 and nature in LAKES for d, area, nature in surfaces(at))


def build_beaches(
    ign: list[dict[str, Any]],
    osm: list[dict[str, Any]],
    coast_lines: Iterable[list[tuple[float, float]]],
    surfaces: Waters,
    streams: Waters,
    parks: Container[str] = frozenset(),
    bathing: Optional[Grid] = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The beaches, and those left out (``why``) because no water is beside them, or only a pond where nothing says that one bathes.
    ``surfaces`` and ``streams`` give the waters around a point (``ask_waters``); ``parks`` are the beaches of OpenStreetMap (``ref``)
    inside a theme park; ``bathing`` the official bathing sites (``official_sites``)."""
    official = bathing if bathing is not None else Grid()
    beaches, dry = [], []
    found = [b for b in merge_beaches(ign, osm) if in_territory(b["at"])]
    coast = coast_near(found, coast_lines)
    ids: dict[str, dict[str, Any]] = {}
    for beach in found:
        by_the_sea = f"{beach['source']}:{beach['ref']}" in SEA_FARTHER or (
            coast.nearest(beach["at"], SEA_KM) is not None
            and (coast.nearest(beach["at"], ON_THE_SHORE_KM) is not None or not on_a_lake(beach["at"], surfaces))
        )
        if not by_the_sea and not beside_water(beach["at"], surfaces, streams, beach["ref"] in parks):
            dry.append({**beach, "why": "no water beside it"})
            continue
        if (
            not by_the_sea
            and not beach.get("swimming")
            and official.nearest(beach["at"], OFFICIAL_KM) is None
            and only_a_pond(beach["at"], surfaces, streams)
        ):
            dry.append({**beach, "why": "only a pond beside it, and no bathing site"})
            continue
        beaches.append(beach)
        beach["water"] = "sea" if by_the_sea else "inland"
        beach["id"] = f"beach-{slug(beach['name']) or 'unnamed'}-{_hash(beach['source'] + ':' + beach['ref'])}"
        if beach["id"] in ids:
            raise ValueError(f"two beaches with the id {beach['id']}: {beach['ref']} and {ids[beach['id']]['ref']}")
        ids[beach["id"]] = beach
    return sorted(beaches, key=lambda b: (slug(b["name"]), b["id"])), dry


def set_exposures(
    beaches: list[dict[str, Any]], coast_lines: list[list[tuple[float, float]]], reefs: list[dict[str, Any]]
) -> None:
    """Write ``exposure`` on the beaches by the sea whose water is told for sure (``tools/beach_exposure.py``)."""
    by_the_sea = [b for b in beaches if b["water"] == "sea"]
    asked = [
        (*b["at"], FARTHER_SHORE_KM if f"{b['source']}:{b['ref']}" in SEA_FARTHER else SHORE_KM) for b in by_the_sea
    ]
    coast = [[(lon, lat) for lat, lon in line] for line in coast_lines]
    for beach, exposure in zip(by_the_sea, exposures(asked, coast, reef_lines(reefs)), strict=True):
        key = f"{beach['source']}:{beach['ref']}"
        if exposure is None and key in OPEN_ON_THE_PHOTOGRAPH:
            exposure = "open"
        if exposure is not None and key not in CALM_ON_THE_PHOTOGRAPH:
            beach["exposure"] = exposure


def beach_record(beach: dict[str, Any]) -> dict[str, Any]:
    exposure = {"exposure": beach["exposure"]} if "exposure" in beach else {}
    return {
        "id": beach["id"], "name": beach["name"], "lat": round(beach["at"][0], 4), "lon": round(beach["at"][1], 4),
        "water": beach["water"], **exposure, "source": beach["source"], "ref": beach["ref"],
    }  # fmt: skip


# --- ski areas ----------------------------------------------------------------------------------------------------------------


def area_shape(element: dict[str, Any]) -> Optional[BaseGeometry]:
    """The outline of a ``landuse=winter_sports`` way or multipolygon relation (``out geom``), or ``None`` when it is not closed."""
    if element["type"] == "way":
        ring = [(float(p["lon"]), float(p["lat"])) for p in element.get("geometry", ()) if p]
        if len(ring) < 4 or ring[0] != ring[-1]:
            return None
        shape = Polygon(ring).buffer(0)
    else:
        lines = [
            LineString([(float(p["lon"]), float(p["lat"])) for p in member["geometry"] if p])
            for member in element.get("members", ())
            if member.get("type") == "way"
            and member.get("role") in ("outer", "")
            and len(member.get("geometry") or ()) >= 2
        ]
        polygons = list(polygonize(unary_union(lines))) if lines else []
        shape = unary_union(polygons).buffer(0) if polygons else None
    return shape if shape is not None and not shape.is_empty and shape.area > 0 else None


def ign_lifts(geojson: dict[str, Any]) -> list[dict[str, Any]]:
    """The lifts for skiers: kind, middle point, the heights of the points of their line in the BD TOPO (an unmeasured height is left
    out) and their two ends (``(lon, lat, height)``, the BD TOPO's height or ``None``). ``ground_heights`` then replaces the heights."""
    found = []
    for feature in geojson["features"]:
        kind = LIFT_KINDS.get(feature["properties"]["nature"])
        coords = feature["geometry"]["coordinates"]
        if kind is None or len(coords) < 2:
            continue
        line = LineString([c[:2] for c in coords])
        heights = [float(c[2]) for c in coords if len(c) > 2 and float(c[2]) > NO_HEIGHT]
        found.append(
            {
                "kind": kind,
                "middle": line.interpolate(0.5, normalized=True),
                "heights": heights,
                "ends": [_end(coords[0]), _end(coords[-1])],
                "ref": feature["properties"]["cleabs"],
            }
        )
    return found


def _end(point: list[float]) -> tuple[float, float, Optional[float]]:
    height = float(point[2]) if len(point) > 2 and float(point[2]) > NO_HEIGHT else None
    return float(point[0]), float(point[1]), height


def rge_alti(points: list[tuple[float, float]], cache: Path, offline: bool) -> list[Optional[float]]:
    """The height of the ground (m) at each ``(lon, lat)`` in the RGE ALTI, ``None`` where it has none. Each question of
    ``ALTI_BATCH`` points is kept in the cache under a name made from its points: a run with the same lifts downloads nothing."""
    heights: list[Optional[float]] = []
    for start in range(0, len(points), ALTI_BATCH):
        batch = points[start : start + ALTI_BATCH]
        params = {
            "lon": "|".join(f"{lon:.7f}" for lon, _ in batch), "lat": "|".join(f"{lat:.7f}" for _, lat in batch),
            "resource": ALTI_RESOURCE, "zonly": "true",
        }  # fmt: skip
        key = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()[:16]
        path = cache / f"ign-alti-{key}.json"
        if not path.exists():
            if offline:
                raise FileNotFoundError(f"--offline: no answer of the altimetry service in the cache ({path.name})")
            download(ALTI_URL, path, params)
            time.sleep(ALTI_PAUSE_S)
        answer = json.loads(path.read_text(encoding="utf-8"))["elevations"]
        if len(answer) != len(batch):
            raise ValueError(f"{path.name}: {len(answer)} heights for {len(batch)} points")
        heights += [float(z) if float(z) > NO_HEIGHT else None for z in answer]
    return heights


def ground_heights(lifts: list[dict[str, Any]], cache: Path, offline: bool) -> dict[str, int]:
    """Give each lift the height of the ground at its two ends (the RGE ALTI; the BD TOPO's height of an end the RGE ALTI has none
    for) in place of the heights of its line, and say how many ends got which."""
    ground = iter(rge_alti([(lon, lat) for lift in lifts for lon, lat, _ in lift["ends"]], cache, offline))
    counts = {"rge_alti": 0, "bd_topo": 0, "none": 0}
    for lift in lifts:
        heights = []
        for _, _, bd_topo in lift["ends"]:
            height = next(ground)
            if height is not None:
                counts["rge_alti"] += 1
            elif bd_topo is not None:
                height = bd_topo
                counts["bd_topo"] += 1
            else:
                counts["none"] += 1
            if height is not None:
                heights.append(height)
        lift["heights"] = heights
    return counts


def build_ski_areas(
    elements: Iterable[dict[str, Any]], lifts: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int]:
    """The named ski areas with their lifts and heights, and how many lifts lie in no area (said by the build, not in the file)."""
    tree = STRtree([lift["middle"] for lift in lifts])
    used: set[int] = set()
    areas, ids = [], set()
    for element in elements:
        shape, name = area_shape(element), clean(element.get("tags", {}).get("name"))
        if shape is None or not name:
            continue
        inside = sorted(int(i) for i in tree.query(shape, predicate="contains"))
        used.update(inside)
        heights = [h for i in inside for h in lifts[i]["heights"]]
        kinds = {k: sum(1 for i in inside if lifts[i]["kind"] == k) for k in ("drag", "chair", "gondola", "other")}
        point = shape.representative_point()
        west, south, east, north = shape.bounds
        area = {
            "id": f"ski-{slug(name) or 'unnamed'}-{_hash('osm:' + osm_ref(element))}",
            "name": name,
            "lat": round(point.y, 4),
            "lon": round(point.x, 4),
            "bbox": [round(west, 4), round(south, 4), round(east, 4), round(north, 4)],
            "foot_m": round(min(heights)) if heights else None,
            "top_m": round(max(heights)) if heights else None,
            "lifts": len(inside),
            "lift_kinds": kinds,
            "source": "osm",
            "ref": osm_ref(element),
            "shape": _rounded(mapping(shape.simplify(SHAPE_TOLERANCE_DEG, preserve_topology=True))),
        }
        if area["id"] in ids:
            raise ValueError(f"two ski areas with the id {area['id']}")
        ids.add(area["id"])
        areas.append(area)
    return sorted(areas, key=lambda a: (slug(a["name"]), a["id"])), len(lifts) - len(used)


def _rounded(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        if value and isinstance(value[0], float):
            return [round(v, 4) for v in value]
        return [_rounded(v) for v in value]
    if isinstance(value, dict):
        return {k: _rounded(v) for k, v in value.items()}
    return value


# --- files --------------------------------------------------------------------------------------------------------------------


def _hash(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:4]


def write(path: Path, data: dict[str, Any]) -> None:
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    # No time and no file name in the gzip header: the same input gives the same bytes.
    with (
        open(path, "wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, compresslevel=9, mtime=0) as handle,
    ):
        handle.write(payload)
    print(f"wrote {path}: {path.stat().st_size / 1024:.0f} KiB gzipped")


def whole(name: str, answer: dict[str, Any]) -> dict[str, Any]:
    """An answer of Overpass, refused when it says it was cut short: a theme park missing from it would bring its beach back."""
    if answer.get("remark"):
        raise RuntimeError(f"{name}: Overpass says {answer['remark']!r}: the answer is not whole")
    return answer


def main(argv: Optional[list[str]] = None) -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument(
        "--cache-dir", type=Path, required=True, help="where the downloads and the Overpass answers are kept"
    )
    parser.add_argument(
        "--offline", action="store_true", help="download nothing: the cache directory must hold every source"
    )
    parser.add_argument(
        "--overpass-url",
        action="append",
        help="an Overpass endpoint to ask, in place of those of tools/build_spots.py (repeat it for several, asked in turn)",
    )
    parser.add_argument("--beaches", type=Path, default=BEACHES_OUTPUT)
    parser.add_argument("--ski-areas", type=Path, default=SKI_AREAS_OUTPUT)
    args = parser.parse_args(argv)
    cache: Path = args.cache_dir
    # Imported here: the build abroad imports this module.
    from tools.build_beaches_ski_areas_abroad import overpass_gently

    ask = partial(overpass_gently, urls=tuple(args.overpass_url or OVERPASS_URLS))

    ign_beach_data = wfs(WFS_BEACHES, cache, "ign-beaches", args.offline)
    ign_lift_data = wfs(WFS_LIFTS, cache, "ign-lifts", args.offline)
    ign_coast_data = wfs(WFS_COAST, cache, "ign-coast", args.offline)
    queries = {**osm_queries(), "reefs": reefs_query(OSM_TIMEOUT_S)}
    qsb_path = cache / "qsb.csv"
    if args.offline:
        missing = [
            n
            for n, q in queries.items()
            if not (cache / f"overpass-{hashlib.sha256(q.encode()).hexdigest()[:16]}.json").exists()
        ]
        if missing:
            parser.error(f"--offline: no Overpass answer in the cache for {', '.join(missing)}")
        if not qsb_path.exists():
            parser.error("--offline: qsb.csv must be in the cache directory")
    else:
        download(QSB_URL, qsb_path)
    check_pinned(qsb_path, QSB_SHA256)
    raw = {name: whole(name, ask(query, cache, timeout_s=OSM_TIMEOUT_S + 60)) for name, query in queries.items()}
    try:
        ski, outline_dates, line = ski_elements(raw["ski"], cache, args.offline, ask)
    except FileNotFoundError as exc:
        parser.error(f"--offline: {exc}")
    print(line, flush=True)
    osm_data_utc = min([a["osm3s"]["timestamp_osm_base"] for a in raw.values()] + outline_dates)
    ign_read_utc = min(ign_beach_data["timeStamp"], ign_lift_data["timeStamp"], ign_coast_data["timeStamp"])

    with open(qsb_path, encoding="utf-8", newline="") as handle:
        bathing = official_sites(csv.DictReader(handle, delimiter=";"))

    coast_lines = lines_of(ign_coast_data["features"])
    beaches, dry = build_beaches(
        ign_beaches(ign_beach_data),
        osm_beaches(raw["beach"]["elements"]),
        coast_lines,
        surfaces=ask_waters(WFS_WATERS, "ign-waters", cache, args.offline),
        streams=ask_waters(WFS_STREAMS, "ign-streams", cache, args.offline),
        parks={osm_ref(e) for e in raw["parks"]["elements"]},
        bathing=bathing,
    )
    for beach in dry:
        print(f"{beach['why']}, left out: {beach['name']} {beach['at']} {beach['source']}:{beach['ref']}")
    set_exposures(beaches, coast_lines, raw["reefs"]["elements"])
    counts = {
        "ign": sum(1 for b in beaches if b["source"] == "ign"), "osm": sum(1 for b in beaches if b["source"] == "osm"),
        "sea": sum(1 for b in beaches if b["water"] == "sea"), "inland": sum(1 for b in beaches if b["water"] == "inland"),
        "open": sum(1 for b in beaches if b.get("exposure") == "open"),
        "sheltered": sum(1 for b in beaches if b.get("exposure") == "sheltered"),
    }  # fmt: skip
    write(args.beaches, {
        "osm_data_utc": osm_data_utc, "ign_read_utc": ign_read_utc, "count": len(beaches), "counts": counts,
        "beaches": [beach_record(b) for b in beaches],
    })  # fmt: skip
    print(f"beaches: {len(beaches)} {counts}")

    lifts = ign_lifts(ign_lift_data)
    ends = ground_heights(lifts, cache, args.offline)
    areas, outside = build_ski_areas(ski, lifts)
    write(args.ski_areas, {
        "osm_data_utc": osm_data_utc, "ign_read_utc": ign_read_utc, "count": len(areas),
        "lifts": len(lifts), "lifts_in_no_area": outside, "heights": "rge_alti", "lift_ends": ends, "areas": areas,
    })  # fmt: skip
    print(f"lift ends: {ends}")
    print(
        f"ski areas: {len(areas)}, {sum(1 for a in areas if a['lifts'])} with lifts; lifts {len(lifts)}, in no area {outside}"
    )


if __name__ == "__main__":
    main()
