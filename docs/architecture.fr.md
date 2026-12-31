# Architecture

*[Read this page in English](architecture.md)*

## Vue d'ensemble

```
 USGS  EMSC  GDACS  NOAA NWS  USGS Volcano  NHC  tsunami.gov    Open-Meteo (forecast, marine, flood, air)   MET Norway   RainViewer   NOAA SWPC   MeteoAlarm
   \     |     |       |         /                       |                                     |             |          |          |
    +----+-----+-------+--------+--------------+---------+-------------------------------------+-------------+----------+----------+
                                       Collectors (app/collectors)
                          circuit breaker + TTL cache + parsers that never invent a value
                                                |
                                  AggregatorService (app/services/aggregator.py)
                       fusion, geofencing, weather fallback chain, snapshot, point, CAP, GeoJSON
                                  |                                     |
                     SQLite (storage_wal.py)                   FastAPI routes (app/main.py)
              watchlist, hazard history, last snapshot         /v1/*, /dashboard, WS /v1/stream
                                                                        |
                                                  embedded_frame.py  ->  text frame  ->  ESP32-P4 display
```

Deux dépôts coopèrent : **cette API** (Python, tourne sur le PC) et le **firmware d'écran**
(C++, ESP32-P4). La seule interface entre eux est la trame de texte, documentée dans
[`embedded-frame.fr.md`](embedded-frame.fr.md). Voir l'[ADR 0001](decisions/0001-two-repos-no-fabricated-data-frame-format.md) (en anglais).

## Modules

| Module | Rôle |
| --- | --- |
| `app/main.py` | Application FastAPI, routes, concentrateur WebSocket, planificateur facultatif (cycle de vie). |
| `app/models/schemas.py` | Modèles Pydantic. Une valeur qu'un fournisseur n'a pas donnée est `None` ; aucun modèle n'a de nombre par défaut qui tienne lieu de donnée manquante. |
| `app/collectors/grid.py`, `app/collectors/weights.py`, `app/collectors/budget.py` | Grilles de points (calage, réglages) ; poids d'une requête Open-Meteo ; quotas publiés et budget d'appels. |
| `app/callers.py` | Pour qui une requête est lue : une empreinte de l'adresse que donne le proxy, ou personne (tout le monde), pour la part d'un budget d'appels qu'un appelant peut utiliser. |
| `app/attribution.py` | Le crédit que demande chaque source : une seule table, lue par les modèles, les collecteurs, l'agrégateur et le tableau de bord (voir [`SOURCES.md`](../SOURCES.md) (en anglais)). |
| `app/clock.py` | Source de temps des collecteurs, remplaçable par un test (horloge simulée). |
| `app/collectors/base.py` | `BaseCollector` : client HTTP, disjoncteur (`CLOSED`, `OPEN`, `HALF_OPEN`), cache à durée de vie (TTL), regroupement des requêtes identiques, état de santé. |
| `app/collectors/seismic.py` | Séismes de l'USGS et de l'EMSC. |
| `app/collectors/disasters.py` | Alertes de GDACS et de NOAA NWS (la réponse du NWS est aussi lue comme vigilances officielles). |
| `app/collectors/nhc.py`, `app/shapefile.py`, `app/storm_geo.py` | Le National Hurricane Center : le fichier des tempêtes actives, puis le ZIP de shapefiles de l'avis de chaque tempête (un lecteur strict du format ESRI, et le GeoJSON fait de ses formes : arrondi, anneaux dans le sens inverse des aiguilles d'une montre, coupés à la ligne de changement de date). |
| `app/collectors/tsunami.py` | Les centres d'alerte aux tsunamis des États-Unis : la liste des derniers bulletins, le message CAP de chacun de ceux qui peuvent être une alerte, la table des heures d'arrivée d'un message de menace ; les événements, dangers et vigilances qui en sont tirés. |
| `app/models/forecast.py`, `app/services/forecasts.py` | La prévision d'un danger sous forme de GeoJSON FeatureCollection (`GET /v1/geojson/hazards/{id}/forecast`). |
| `app/collectors/meteoalarm.py` | MeteoAlarm : le flux Atom d'un pays et les documents CAP vers lesquels il renvoie ; les tables de niveaux, de phénomènes et d'états. |
| `app/collectors/dwd.py`, `eccc.py`, `metservice.py`, `vigicrues.py` | Les services nationaux de vigilance : le DWD (un ZIP de documents CAP, lu de façon conditionnelle), ECCC (MSC GeoMet), MetService (un flux RSS et ses documents CAP) et Vigicrues (le flux GeoJSON des tronçons de rivière, 2,2 Mo, lu seulement quand une publication l'a changé) ; chacun avec ses tables de niveaux, de phénomènes et d'états. |
| `app/collectors/swic_registry.py`, `swic.py`, `swic_cap.py`, `swic_terms.py` | Les services du registre de l'OMM : le registre (un jour, avec un instantané fourni), les flux et documents CAP de chaque service (fusionnés par `sender` et `identifier`, `references` suivies, une requête par document, un disjoncteur par service), le lecteur CAP et les tables de niveaux et de phénomènes, et la fiche des conditions de chaque service (vérifiées ou non, le crédit, les services jamais lus). Voir l'[ADR 0006](decisions/0006-wmo-registry-services.md) (en anglais). |
| `app/collectors/firms.py`, `app/services/fires.py`, `app/models/fires.py` | NASA FIRMS, à partir de ses fichiers mondiaux statiques (sans clé) : chaque fichier vérifié par ses en-têtes, lu pour ce qui y a été ajouté, gardé quand le serveur se bloque (délai de lecture, échéance, attente croissante par source, reprise avec `Range`), analysé dans un fil d'exécution à part en colonnes typées triées par latitude ; avec une clé facultative, l'API par zone sert de repli pour un fichier qui n'a pas pu être lu (la clé est masquée dans chaque message et chaque ligne de journal) ; la sélection d'un rectangle, la grille par cellule et le résumé autour d'un point ; les modèles qui décrivent les réponses. Désactivé avec `VIGIE_ENABLE_FIRMS=0`. Voir l'[ADR 0007](decisions/0007-active-fires-from-nasa-firms.md) (en anglais). |
| `app/collectors/flood_air.py` | Débit des rivières (GloFAS), qualité de l'air et poussières, volcans de l'USGS. |
| `app/collectors/weather.py` | Open-Meteo (principal), MET Norway (repli), RainViewer (radar). |
| `app/collectors/marine.py`, `space_weather.py` | Open-Meteo Marine, indice Kp de NOAA SWPC. |
| `app/collectors/surf.py` | La prévision de surf d'un spot : la houle horaire de MFWAM (Open-Meteo Marine, `models=meteofrance_wave`) et le vent horaire avec lever et coucher du soleil (Open-Meteo), chacun mis en cache par spot ; ou tous les spots en une requête par type, pour la vue d'ensemble, que la prévision propre d'un spot lit tant qu'elle est fraîche. Le vent des 72 prochaines heures est celui de la météo du lieu, posé sur celui d'Open-Meteo par `app/services/beach_wind.py` (ADR 0152). |
| `app/services/aggregator.py` | Orchestration : chaîne de repli météo, fusion des dangers, `build_snapshot`, `build_point_response`, trame, GeoJSON, CAP, simulateur. |
| `app/models/vigilance.py` | Le modèle `Vigilance` (une vigilance officielle) et les réponses construites dessus. |
| `app/geo.py`, `app/services/geoindex.py` | Polygones d'un message CAP ; le pays d'un point et la forme d'un code (shapely), à partir des fichiers de `app/data/`. |
| `app/services/vigilance.py` | `VigilanceService` : les vigilances d'un point ou d'un pays, et les changements à envoyer. |
| `app/services/uncovered.py` | Pourquoi un pays n'a aucune source sur une instance : un code stable et une phrase par pays, seulement pour ce qui a été lu ([`SOURCES.md`](../SOURCES.md) (en anglais), « Countries with no source »). |
| `app/security.py` | Le jeton d'administration facultatif (`VIGIE_ADMIN_TOKEN`) : un intergiciel qui demande `Authorization: Bearer <token>` pour toute requête qui n'est pas une lecture. |
| `app/data/`, `tools/build_geometries.py`, `tools/build_faults.py` | Les fichiers de référence fournis et les scripts qui les refont : les frontières et les formes NUTS, et les failles actives nommées (CC BY-SA 4.0, avec sa mention ; licences : [`SOURCES.md`](../SOURCES.md) (en anglais)). |
| `app/models/places.py`, `app/services/places.py` | `near_places` d'un danger : les failles actives nommées (`FaultIndex`, `shapely.STRtree`), et les volcans en alerte (jamais les points surveillés : ils sont personnels et les dangers sont partagés) ; les rayons sont des réglages (`PlaceSettings`). Calculé par Vigie, nommé dans `derived`, jamais une gravité ([ADR 0008](decisions/0008-sensitive-points.md) (en anglais)). |
| `app/models/earthquakes.py`, `app/services/earthquakes.py` | Les séismes près d'une position (`GET /v1/earthquakes`) : les séismes que les flux listent maintenant et ceux de l'historique, fusionnés quand deux sources en signalent un, dans un rayon et une fenêtre ; aucun fournisseur météo n'est interrogé. |
| `app/models/watch.py`, `app/services/watch.py` | L'état des points surveillés (`GET /v1/watched-points/status`) : les événements dans chaque rayon, et `quiet` seulement quand chaque source de dangers a répondu et a été lue sans interruption (`SourceReads`). |
| `app/models/tides.py`, `app/services/tides.py` | La marée calculée à partir du modèle FES2022b fourni dans `app/data` (`GET /v1/tides`, `GET /v1/tides/coast`) ou, pour `GET /v1/tides`, des constantes d'un marégraphe REFMAR qui couvre le point ([ADR 0105](decisions/0105-tides-fes2022b-and-refmar-harmonics.md) (en anglais)) : les cellules océaniques autour du point, la plus proche à moins de 30 km, la somme des 34 composantes, les pleines et basses mers, le coefficient estimé ; aucun fournisseur n'est interrogé ([ADR 0015](decisions/0015-tides-from-a-global-model.md) (en anglais)). |
| `app/models/surf.py`, `app/services/surf.py` | Les spots de surf (`app/data/surf-spots.json`, fait par `tools/build_spots.py` à partir d'OpenStreetMap) et la prévision de l'un d'eux (`GET /v1/surf/spots`, `GET /v1/surf/spots/{spot_id}`, `GET /v1/surf/overview`) : la houle et le vent des fournisseurs heure par heure, la marée de `tides`, et ce que Vigie calcule (vent par rapport à la côte, angle et puissance de la houle, une note avec ses règles, le meilleur créneau des 72 prochaines heures). |
| `app/models/sea_places.py`, `app/services/sea_places.py` | Le catalogue des lieux du littoral (`GET /v1/sea/places`, `GET /v1/sea/places/{place_id}`, [ADR 0021](decisions/0021-sea-places-catalogue-from-open-data.md) (en anglais)) : ports, cales de mise à l'eau, mouillages, sites de plongée et sites de baignade, tirés de `app/data/sea-places.json.gz` (`tools/build_places.py`) et, pour les sites de baignade qui donnent sur la mer ouverte, de `app/data/bathing-exposures.json` (`tools/build_bathing_exposures.py`), filtrés par type, distance, rectangle et nom ; aucun fournisseur n'est interrogé. À ne pas confondre avec `places.py` (les lieux près desquels se trouve un événement). |
| `app/models/sea_communes.py`, `app/services/sea_communes.py` | Les communes du littoral qui ont un site de baignade (`GET /v1/sea/communes`, `GET /v1/sea/communes/{commune_id}`, [ADR 0130](decisions/0130-the-bathing-sites-and-ports-of-a-commune-in-one-answer.md) (en anglais)) : les lieux du catalogue ci-dessus par commune, avec `app/data/sea-communes.json` (`tools/build_sea_communes.py`) ; aucun fournisseur n'est interrogé. |
| `app/models/beaches.py`, `app/services/beaches.py` | Les plages et les domaines skiables de France et de seize autres pays (`GET /v1/beaches`, `GET /v1/ski/areas`, [ADR 0049](decisions/0049-beaches-and-ski-areas-of-france.md) et [ADR 0067](decisions/0067-beaches-and-ski-areas-outside-france.md) (en anglais)) tirés de `app/data/beaches.json.gz` et `app/data/ski-areas.json.gz` (`tools/build_beaches_ski_areas.py`) et de leurs fichiers `-abroad` (`tools/build_beaches_ski_areas_abroad.py`), filtrés par distance (jusqu'au bord d'un domaine skiable), rectangle, eau et nom ; aucun fournisseur n'est interrogé. |
| `app/models/activities.py`, `app/services/activities.py` | Les verdicts de `GET /v1/activities/{spot_id}` ([ADR 0016](decisions/0016-activity-verdicts-from-rules-of-ours.md) (en anglais)) : pour un spot de surf, heure par heure, le surf, le kite, le bateau et la pêche du bord, à partir de la prévision de surf, de la marée de `tides` et des vigilances côtières de `vigilance`, par des seuils à nous écrits dans la réponse ; aucun fournisseur n'est interrogé au-delà de ceux de la page de surf. |
| `app/services/activities_overview.py` | `GET /v1/activities/overview` : les titres de ces verdicts pour chaque spot de surf en une requête, calculés par le même `activities.build` à partir des deux réponses « tous les spots » que garde la vue d'ensemble du surf ; les vigilances sont demandées une fois par spot et gardées cinq minutes. |
| `app/services/geodesy.py` | Distance de haversine, relèvement, heure d'arrivée d'un tsunami, dédoublonnage des dangers entre organismes. |
| `app/services/embedded_frame.py` | Sérialise l'instantané (et un point GPS facultatif) en trame de texte, avec son CRC32. |
| `app/services/storage_wal.py` | SQLite en mode WAL : liste de surveillance, points surveillés, historique des dangers, dernier instantané, les passages de lecture des sources de dangers, l'archive des vigilances officielles. |
| `app/models/events.py`, `app/services/events.py` | Les événements de `GET /v1/events` (ADR 0012) : les vigilances d'un pays, d'un phénomène et d'un niveau dont les périodes se recoupent et dont les zones sont proches, les séismes d'une même séquence, un tsunami avec ses messages, chacun des autres dangers ; leur score d'impact et leur famille, et les familles de `GET /v1/families` ; à nous, nommés dans `derived`, les vigilances et dangers à l'intérieur restant intacts. |
| `app/services/events_cache.py`, `app/freshness.py`, `app/etag.py` | `GET /v1/events`, et avec une seconde instance `GET /v1/snapshot` et `GET /v1/geojson/hazards` (`ready_answers` ; un instantané de 90 s au plus, pour son `server_utc`), gardés prêts, déjà sérialisés, par jeu de paramètres (8 au plus, 64 MiB), chacun avec un `ETag` fort calculé une fois (un 304 pour un `If-None-Match` qui le nomme). À chaque cycle de 90 s, le planificateur fait l'instantané par défaut (et en écrit la copie dans SQLite : une requête n'écrit jamais) et recalcule les réponses que les visiteurs ont demandées dans le dernier jour et qui ne tiennent plus (`warm`, 32 jeux de paramètres au plus). Un calcul exécuté dans `freshness.watching()` note quelle entrée de cache chaque `BaseCollector.fetch_ex` a servie ; la réponse est servie de nouveau tant que chaque entrée est toujours celle du collecteur et toujours fraîche (un nouveau calcul n'enverrait aucune requête et lirait les mêmes objets), qu'aucune vigilance qu'elle contient n'a pris fin, et que l'état hors des caches (simulation, zones surveillées, réglages, registre) est le même. Une lecture échouée qu'on réessaiera, ou des documents CAP encore à lire (40 par requête), empêchent de la garder ; une lecture échouée derrière un disjoncteur qui n'envoie rien pendant un temps (celui du collecteur, ou celui de chaque service de l'OMM, `_quiet_until`) tient jusqu'à ce moment. `server_utc` et `fetched_age_s` sont ceux du moment où elle a été calculée ; `events_cache` de `GET /v1/health` compte les succès, les échecs et les réponses non gardées, et pourquoi des réponses n'ont pas été gardées ou ont été écartées (`not_kept_by`, `dropped_by` : la raison et le fournisseur, jamais une clé de cache). La compression reste au mandataire inverse. |
| `app/collectors/travel.py`, `travel_codes.py`, `app/services/travel.py`, `travel_store.py`, `app/models/travel.py` | Les conseils aux voyageurs de cinq ministères étrangers (`GET /v1/travel`) : un collecteur par ministère, chaque flux lu en entier une fois par heure (les pages du FCDO seulement quand elles changent, gardées en base), les codes de pays, l'échelle commune et la comparaison (à nous, nommée dans `derived`), les versions archivées par l'instance (ADR 0014). |
| `app/services/vigilance_archive.py` | L'archive des vigilances officielles (`GET /v1/vigilances/archive`) : chaque vigilance qu'une source liste, une fois par message et par zone, telle qu'elle a été servie, avec sa première et sa dernière observation, et les heures où chaque source a été lue. Elle écrit ce qui a changé et n'interroge aucun fournisseur. Elle est lue une requête à la fois, dans un fil qui écrit aussi le JSON ; quelques-unes attendent, les suivantes reçoivent un 503 avec `Retry-After` ; les comptes de `/stats` sont gardés cinq minutes. |
| `app/services/scheduler.py` | Collecte périodique facultative et envoi différentiel des alertes nouvelles ou qui s'aggravent. |
| `app/routers/dashboard.py` | Page de supervision. |
| `tools/capture_frame.py` | Capture une vraie trame dans un fichier. |
| `tools/check_live_feeds.py` | Interroge une fois chaque vrai fournisseur et vérifie que les analyseurs lisent encore la réponse (workflow hebdomadaire). |
| `tools/check_served_points.py` | Interroge l'instance en service sur 12 lieux témoins, chaque zone radar et sa santé, et échoue sur un bloc vide alors que ses sources sont saines ou sur une donnée dont l'heure ne bouge plus ; les défauts déjà connus sont listés sans échec (même workflow, chaque jour). |
| `tools/measure_forecast_models.py` | Une mesure, qui ne fait pas partie de l'application : note `best_match` et plusieurs modèles d'Open-Meteo, et leur moyenne, contre des observations à une échéance fixe (registre des appels pondérés, cache sur disque, aucun réseau pour renoter). Rapport : [`measurements/forecast-models-2026-10.md`](measurements/forecast-models-2026-10.md) (en anglais) ; décision : [ADR 0010](decisions/0010-forecast-model-blend.md) (en anglais). |
| `app/prealert/` | Le pilote de pré-alerte non officielle pour la Turquie ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) (en anglais)), qui ne répond que par une route expérimentale : les passages ECMWF lus et stockés (`shadow.py`), les champs GRIB2 décodés et découpés sur la Turquie (`gfs.py`, `numpy` et `eccodes` facultatifs), les jours locaux, les 81 provinces et leurs points de grille (`provinces.py`), un niveau par province et par phénomène (`levels.py`), la réponse de `GET /v1/experimental/prealert` (`view.py`). |
| `tools/backtest_prealert_tr.py` | Une mesure, qui ne fait pas partie de l'application : le même calcul sur les passages GFS passés de l'archive AWS, pour les épisodes de presse de [`measurements/prealert-tr-episodes.csv`](measurements/prealert-tr-episodes.csv) (en anglais) et pour des jours ordinaires ; propose des seuils à partir du jeu d'apprentissage et note un jeu une seule fois. |
| `scripts/run.ps1` | Lance l'API sous Windows. |
| `custom_components/vigie/`, `hacs.json`, `tests_ha/` | L'intégration Home Assistant (un client de `GET /v1/vigilances`, avec `WS /v1/stream` comme signal de relire ; avec son option météo, de `/v1/point`, `/v1/tides`, `/v1/climate/normals`, `/v1/stations/wind`, `/v1/surf/spots` et `/v1/activities`, ADR 0042), ses tests et leur CI. Voir [`home-assistant.fr.md`](home-assistant.fr.md). |
| `tools/measure_archive.py` | Une mesure, qui ne fait pas partie de l'application : interroge une instance en marche pour chaque pays servi à intervalle fixe et enregistre ce que l'archive des vigilances recueille. Rapport : [`measurements/vigilance-archive-2026-10.md`](measurements/vigilance-archive-2026-10.md) (en anglais). |
| `tools/fake_instance.py` | Une fausse instance (`/v1/health`, `/v1/vigilances`) avec des vigilances ajoutées à la main, étiquetées `SIMULATION`, pour essayer l'intégration. |
| `Dockerfile`, `scripts/docker_smoke.sh` | L'image (utilisateur non root, contrôle de santé) et le script qui prouve qu'elle répond. |

## Vigilances officielles

`GET /v1/vigilances` donne les vigilances que publient les services météorologiques nationaux (MeteoAlarm pour 39 pays
européens, le DWD pour l'Allemagne, Environnement et Changement climatique Canada, MetService pour la Nouvelle-Zélande, le NWS pour les
États-Unis, et Vigicrues pour les crues des rivières de France, et, pour davantage de pays, les services nationaux du registre
de l'OMM), pour une position (`lat`, `lon`) ou un pays (`country`), en
JSON ou en GeoJSON. La trame embarquée **n'est pas modifiée** : les vigilances ont leurs propres routes et le contrat de la trame reste
[`embedded-frame.fr.md`](embedded-frame.fr.md).

```
 position ──> country (offline, bundled borders) ──> the source of the country: DWD (DE) / ECCC (CA) / MetService (NZ)
                                                     or the MeteoAlarm feed of the country (180 s cache) ───────┐
                                                 ├─> France only: Vigicrues, the river sections (a line each)   │
                                                 └─> NWS answer of the hazards (shared)                         ├─> warnings in force
 country= ──────────────────────────────────────────────────────────────────────────────────────────────────────┘        │
                                                                                                                         v
        keep those whose polygon, whose code's shape, or whose river line (within river_radius_km) holds the position
                              ──> drop the MeteoAlarm "flooding" a Vigicrues section says ──> CAP documents (once each)
```

Les décisions et leurs raisons : [ADR 0002](decisions/0002-official-warnings-kept-intact-and-localized-offline.md) (en anglais),
[ADR 0003](decisions/0003-national-source-preferred-rivers-are-lines.md) (en anglais) (une source par pays, une rivière est une ligne),
[ADR 0006](decisions/0006-wmo-registry-services.md) (en anglais) (le registre de l'OMM : davantage de pays, seulement les conditions qui ont été lues),
[ADR 0010](decisions/0010-forecast-model-blend.md) (en anglais) (les modèles de prévision : mesurés, la moyenne de huit pour le minimum et le maximum lointain),
[ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) (en anglais) (une pré-alerte non officielle pour la Turquie : un pilote, les
critères qu'il doit remplir, et une vue expérimentale sur option pour les testeurs),
[ADR 0012](decisions/0012-events-and-impact.md) (en anglais) (des événements au lieu de lignes : comment les vigilances et les dangers sont regroupés, le score d'impact, les familles),
[ADR 0015 (marées)](decisions/0015-tides-from-a-global-model.md) (en anglais) (la marée calculée à partir d'un modèle mondial, et le critère par lequel elle a été mesurée),
[ADR 0016 (activités)](decisions/0016-activity-verdicts-from-rules-of-ours.md) (en anglais) (les verdicts pour le surf, le kite, le bateau et la pêche du bord : des règles à nous, dans la réponse),
[ADR 0014 (voyage)](decisions/0014-travel-advice-side-by-side.md) (en anglais) (les conseils aux voyageurs : chaque ministère dans ses mots, côte à côte, comparés sur une
échelle à nous).
Les règles qui tiennent tout le modèle :

- **Les mots officiels restent intacts.** L'identifiant, les heures, le niveau et le phénomène d'origine, le
  titre, la description et la consigne dans chaque langue qu'a écrite l'émetteur, les codes de la zone et
  le lien vers l'original sont renvoyés tels que donnés. Les trois champs que l'API déduit (`status`, `level`,
  `phenomenon`) sont nommés dans `derived` sur chaque vigilance et viennent de tables
  ([`data-sources.fr.md`](data-sources.fr.md)) ; ce qu'aucune table ne couvre vaut `null`.
- **Chaque vigilance porte son crédit**, et la réponse porte la mention que MeteoAlarm oblige les
  redistributeurs à publier (`disclaimer`).
- **Ce qui ne peut pas être rapproché est dit, pas caché.** Une vigilance est rapprochée d'une position par son propre polygone (exact),
  par la forme d'un de ses codes (simplifiée : une position à environ 2 km du bord d'une forme compte comme
  dedans, sauf si elle se trouve dans une autre forme du même système de codes), ou, pour un tronçon de rivière, par la
  distance à sa ligne (`river_radius_km`, 5 km par défaut ; la distance revient sous `distance_km`). Un code sans forme sur cette
  instance ne peut pas être rapproché : `area.localization` vaut `none`, et `coverage` compte ces vigilances
  (`warnings_not_matchable`) au lieu de laisser une liste vide se lire comme « rien à craindre ». Quels codes ont une
  forme, et pourquoi les autres n'en ont pas, se trouve dans [`SOURCES.md`](../SOURCES.md) (en anglais).
- **Un fournisseur qui ne répond pas est signalé** (`coverage[].status` : `stale` avec l'âge de la dernière réponse,
  ou `unavailable`), jamais une fin d'alerte, et il n'est pas crédité. Une réponse vide, incomplète ou qui n'est plus
  renouvelée est signalée de la même façon ([ADR 0140](decisions/0140-an-empty-or-old-answer-is-not-green.md), en anglais).
- **Une source par pays.** La source nationale répond pour son pays et la copie qu'en fait MeteoAlarm n'est pas demandée
  (Allemagne) ; MeteoAlarm ne prend le relais que si le service national ne répond pas, ou plus depuis trois heures. La France a deux sources, qui
  disent deux choses (les départements, les rivières) ; une vigilance « crue » de MeteoAlarm qu'un tronçon de rivière de la réponse
  dit au même niveau ou à un niveau supérieur est écartée ([`data-sources.fr.md`](data-sources.fr.md)). Un service du registre de l'OMM
  ne répond que pour un pays qui n'a pas de collecteur, sauf l'Espagne (l'AEMET donne des polygones là où MeteoAlarm donne des codes) ;
  chacun de ces services est sa propre ligne de `coverage`, et un service qui n'a jamais répondu est silencieux pour l'envoi : il ne termine rien.
  `GET /v1/vigilances/countries` liste ce qu'une instance sert avec ses réglages (`VIGIE_WMO_SOURCES`).
- **Un pays sans source dit pourquoi.** Les frontières contiennent chaque pays de Natural Earth (244, environ 990 KiB), si bien qu'une position au Japon, en Australie
  ou en Chine trouve son pays ; la réponse le porte alors dans `uncovered` (`country`, `name`, `covered: false`, un `reason_code` stable et une
  `reason` d'une phrase) et, quand rien du tout n'est lu pour la position, dans `note`. Une position dans aucun pays (en mer, à plus d'environ 25 km
  d'une côte) le dit. Les raisons ne sont écrites que lorsqu'elles ont été lues : l'Australie (le Bureau n'autorise pas la redistribution), le Japon
  (une loi réserve la diffusion des alertes à la JMA), les conditions non vérifiées ou restrictives des services du registre, Hong Kong et la Chine (jamais
  lus) ; tout autre pays est `no_source`, qui n'affirme rien de plus. `GET /v1/vigilances/countries?uncovered=true` liste tous les pays, les
  pays servis restant inchangés. Un territoire a son propre code et reçoit sa propre réponse.
- **Sobre avec les fournisseurs.** Une requête par source nécessaire, conditionnelle là où la source le permet (DWD,
  MetService), un document CAP une seule fois et seulement pour une vigilance qui est renvoyée, aucune requête propre pour le NWS
  ([`data-sources.fr.md`](data-sources.fr.md) a les chiffres mesurés).

### Envoi sur `/v1/stream`

Un client envoie `{"action": "follow", "lat": .., "lon": ..}` sur le WebSocket et reçoit aussitôt un `vigilance_state`
(ce que répondrait `GET /v1/vigilances`) ; `{"action": "unfollow", ..}` l'arrête. Quand le planificateur est en marche, les
changements sont envoyés sous forme de messages `vigilance_push` avec `change` = `appeared` (une vigilance pour la position
qui n'y était pas), `upgraded` (son niveau a monté : `previous_level` dit depuis quoi) ou `ended` (elle a expiré, a été
annulée ou n'est plus listée). Les zones surveillées sont aussi suivies par le planificateur et leurs changements vont à
tous les clients (`point.zone_id`, `point.zone_name`). Le premier regard sur une position fixe seulement la référence : rien
n'est envoyé pour ce qui y était déjà ; une source qui ne répond pas ne termine jamais une vigilance, et ne fait pas taire les
autres sources de la position (ce qu'elle avait dit reste valable ; si elle répond pour la première fois après la référence, cette
première réponse est sa propre référence). Une position est
arrondie à 4 décimales (environ 11 m), une connexion en suit 10 au plus, et les positions vivent en mémoire avec la
connexion.

Le flux est borné (`app/stream_limits.py`) : 500 connexions à la fois pour l'instance (`VIGIE_STREAM_MAX_CONNECTIONS`), la suivante
reçoit 503 avec `Retry-After` ; une connexion envoie 30 messages d'un coup, puis un par seconde, et elle est fermée au-delà (code
1008), comme pour un message de plus de 4 096 caractères (code 1009 ; 4 096 octets dans l'image). Aucune adresse n'est lue pour cela :
un seul client pourrait donc prendre toutes les places, et les autres perdraient l'envoi, pas les vigilances (`GET /v1/vigilances`).
`vigie_api_ws_refused_total` les compte.

## Valeurs inconnues

Chaque analyseur garde en `None` la valeur `None` ou manquante du fournisseur, saute un élément qu'il ne peut pas
classer (par exemple un danger sans heure d'événement), ou lève une erreur pour que l'appelant se rabatte sur autre chose.
Rien n'est complété, rien n'a de valeur par défaut, rien n'est copié d'un autre champ. À chaque couche :

- Météo : Open-Meteo, puis MET Norway, puis la plus récente des dernières réponses gardées des deux (étiquetée
  `(stale cache)`, ses conditions actuelles 6 heures au plus, ses jours tant qu'ils sont à venir), puis **pas de météo**. Le même ordre vaut quand le budget d'appels d'Open-Meteo est
  épuisé : MET Norway est interrogé avant que l'entrée expirée d'Open-Meteo soit servie : une zone a alors `current = null`, aucune prévision immédiate et aucune
  prévision, et la trame envoie vides ses colonnes météo de `ZONE`.
- Qualité de l'air, débit des rivières, marine, radar, météo spatiale : chacun est facultatif ; un échec est
  `null` en JSON et un champ vide dans la trame. `GET /v1/point` attend au plus 0,6 s le débit des rivières
  (`FLOOD_POINT_WAIT_S` dans `app/services/aggregator.py`) : une lecture plus longue laisse `flood_risk` à `null`
  pour cette réponse (pas connu à temps), continue dans sa propre tâche et remplit le cache, si bien que la
  réponse suivante pour la même maille a la valeur.
- Dangers : si aucune source de dangers ne répond, l'état global est inconnu (`max_severity = null`)
  au lieu d'un `GREEN` de fin d'alerte.
- Simulation : des alertes simulées existent pour les tests (le simulateur est désactivé sauf si `VIGIE_ENABLE_SIMULATION=1`).
  Elles sont étiquetées (`(SIMULATION)` dans le titre, `simulation_active` dans l'instantané et la trame,
  état CAP `Exercise`).

## Crédits

Chaque source demande une ligne de crédit. `app/attribution.py` les déclare une seule fois ; les analyseurs des blocs à source unique
(marine, débit des rivières, qualité de l'air, météo spatiale, et les lots météo) renseignent `attribution` là où
les données du fournisseur sont lues, l'agrégateur la renseigne sur les zones, sur le bloc de pluie et sur la réponse d'un point, et un
danger calcule la sienne à partir de ses `sources` (une alerte fusionnée USGS + EMSC porte les deux crédits). Un bloc sans
données a `attribution: null` ; une alerte ou un bloc simulé n'est crédité à aucun fournisseur. Le GeoJSON et le CAP
portent aussi le crédit. La trame compacte n'en a pas : son contrat est figé. `SOURCES.md` cite les textes et
dit à qui ils appartiennent (au fournisseur, suggérés par lui, ou à nous) et ce qui n'a pas pu être vérifié.

## Chemin des données de `GET /v1/embedded/frame`

1. `build_snapshot` : en parallèle, les dangers (5 flux), la météo spatiale, et pour chaque zone
   surveillée la météo (avec repli) et la qualité de l'air.
2. Si `lat` et `lon` sont donnés, `build_point_response` ajoute la position GPS : météo, prévision,
   marine, débit des rivières, qualité de l'air, dangers proches.
3. Si `spot` est donné, `activities.forecast` (le même service que `GET /v1/activities/{spot_id}`, pour 24 heures) est lu
   en premier, pour qu'un spot inconnu échoue vite ; quand la houle ne peut pas être obtenue, la trame part sans elle.
4. `serialize_embedded_frame` écrit `HEAD`, les zones (`ZONE`, `RAIN5M`, `DAY`), les dangers
   (`HAZ`), les activités du spot (`SEA`, `ACT`, `CRIT`) et `END|<CRC32>`.

Chaque appel passe par les caches des collecteurs : un écran qui relève toutes les minutes coûte quelques
appels aux fournisseurs par durée de vie du cache (TTL), pas par requête.

## Appels aux fournisseurs

Le nombre d'appels aux fournisseurs ne doit pas croître avec le nombre de clients. Ce qui le garde plat :

- **Grilles de points.** La position envoyée en amont, et la clé de cache, sont calées sur une grille plus grossière que
  les modèles météo : 0,05 degré (environ 5 km) pour la prévision et MET Norway, 0,1 degré pour la qualité de
  l'air, le débit des rivières et les conditions marines (`app/collectors/grid.py`, réglages dans [`run.fr.md`](run.fr.md#configuration)).
  Les clients d'une même cellule partagent un appel et une entrée de cache. Le client garde sa position exacte :
  la réponse la rapporte et les distances aux dangers l'utilisent. Open-Meteo applique sa propre correction
  d'altitude au point demandé, si bien que la température près d'une colline est celle du centre de la cellule,
  pas celle du lieu exact : c'est le prix de la cellule partagée. En montagne l'écart
  est grand (mesuré le 27/11/2026 sur l'instance mondiale d'Open-Meteo : un village à 2 308 m dans une cellule dont le
  centre est à 2 900 m, 3 °C plus froid ; un autre à 1 356 m dans une cellule à 1 676 m, 2,6 °C plus froid). Un client
  qui connaît son altitude l'envoie (`GET /v1/point?elevation=`) : chaque fournisseur de la météo est
  interrogé à cette altitude (Open-Meteo et la passerelle `elevation`, MET Norway `altitude`), la clé de cache
  se termine par `@<mètres>m`, et la cellule reste partagée par les clients à la même altitude.
- **Une entrée de cache par position, quel que soit le nombre de jours.** La prévision est toujours demandée pour
  la plus grande longueur qu'une route renvoie (14 jours) et mise en cache une fois par cellule. Les profils compacts
  (5 jours : la trame, `compact=true`) découpent la réponse ; le nombre de jours ne fait partie d'aucune clé
  de cache. Une zone surveillée lue par une trame et par une page web coûtait deux appels.
- **La prévision en deux requêtes.** Open-Meteo pèse une requête selon ses variables : la requête de prévision
  unique (18 variables) pesait 1,8 appel. Les conditions du moment et la pluie à 15 minutes (11
  variables, rafraîchies toutes les 15 minutes) et la prévision quotidienne (10 variables avec la nébulosité horaire, toutes les heures) sont désormais
  des requêtes séparées avec leurs propres entrées de cache ; le poids de chaque requête est calculé d'après la
  règle publiée dans `app/collectors/weights.py` (voir `data-sources.fr.md`).
- **La météo de la France à partir des modèles de Météo-France** (facultatif, [ADR 0028](decisions/0028-weather-of-france-from-the-meteo-france-models.md) (en anglais)).
  Pour un point dans le rectangle autour de la France métropolitaine et de la Corse, `AggregatorService._france_bundle` interroge la passerelle vigie-meteo
  (conditions du moment, pluie à 15 minutes, quatre jours), la partie quotidienne d'Open-Meteo (probabilité de pluie, jours suivants, nébulosité) et la grille UV
  de Météo-France ensemble, et `merge_france_bundle` les joint champ par champ. Toute panne de la passerelle revient au chemin
  Open-Meteo ci-dessous ; une panne des deux autres n'omet que ce qu'ils auraient donné. Avec les heures (`compact=false`), la partie horaire
  d'Open-Meteo est demandée aussi, pour l'altitude de la limite de gel que les modèles ne donnent pas (celle de GFS 0,25° seul, lue à part pour la maille et la même à toutes
  les altitudes, ADR 0103 : `with_freezing_level`) et pour la pluie
  des heures qui suivent les leurs, jusqu'au 14e jour (`with_rain_hours`, lue par `rain_hourly_of` dans `rain_hourly`), et pour les nuages
  par étage et le rayonnement solaire de ces mêmes heures (`with_sky_hours`, lus par `sky_hourly_of` dans `sky_hourly`), et pour leur
  température (`with_temp_hours`, lue par `temp_hourly_of` dans `temp_hourly`) et leur code météo (`with_code_hours`, lu par `code_hourly_of` dans `code_hourly`).
  Là où Open-Meteo prend le relais des modèles, et là où il passe d'un run d'ECMWF IFS à un run plus ancien (les runs de 06 et 18 UTC
  s'arrêtent à +144 h), `temp_hourly_of` étale la marche entre les deux prévisions sur les six heures après le raccord et le note
  dans `seams_utc`. En France sous 500 m, les températures des heures elles-mêmes viennent d'Open-Meteo à partir de 48 heures d'échéance, là
  où AROME s'arrête (`with_later_temperatures`, ADR 0028 amendé le 2026-12-25) : mêmes six heures pour passer de l'une à l'autre, et le
  surlendemain et le jour 3 prennent leur minimale et leur maximale sur ces heures. Avec `VIGIE_TEMPERATURE_MEAN=1`, d'octobre à avril, ces deux
  jours sont la moyenne de quatre modèles à toute altitude (`with_mean_temperature`, ADR 0129), et avec `VIGIE_TEMPERATURE_MEAN_LATER=1` le quatrième et le
  cinquième sont la moyenne des deux d'ECMWF, sans jamais adoucir une gelée (ADR 0146) ; `VIGIE_TEMPERATURE_MEAN_WEEK=1` et `VIGIE_RAIN_MEAN_WEEK=1` continuent jusqu'au huitième jour (ADR 0149). Avec `VIGIE_WIND_DIRECTION_MEAN=1`, la direction du
  vent des trois prochains jours est la moyenne de trois modèles, sa force et ses rafales inchangées (`with_mean_direction`, ADR 0133).
  Avec `VIGIE_GUST_MEAN=1`, les rafales des
  deux premiers viennent des trois mêmes modèles, sans jamais baisser une rafale forte de Météo-France (`with_mean_gusts`, ADR 0145).
  Avec `VIGIE_ICON_CERTAINTY_FILE`, à l'essai, les jours à partir du quatrième disent à quel point les scénarios d'ECMWF sont d'accord avec leur icône, d'après un fichier
  qu'un programme à côté de l'API écrit une fois par jour (`with_icon_certainty`, `sidecars/scenario_share`, ADR 0151).
  Avec `VIGIE_CLOUD_IMAGE=1`, les nuages de maintenant et des heures suivantes en France tiennent compte de l'image de Meteosat, lue une fois pour tous (`cloud_image.py`, ADR 0134), et la lumière de `sky_hourly` les suit (pas celle de `hourly`). Les passages de la lune au-dessus du lieu (`moon`) sont calculés, pas demandés : `app/services/moon.py`, avec
  astronomy-engine, dans un fil, gardés pour la journée.
- **Un budget d'appels par source.** Chaque requête passe par `BaseCollector._get`, qui la compte
  (et son poids) sur une fenêtre glissante de 24 heures. Un fournisseur qui a un quota publié (Open-Meteo,
  MET Norway, RainViewer ; `app/collectors/budget.py`) ne reçoit jamais une requête qui le dépasserait :
  le collecteur sert alors son cache expiré et les réponses disent `stale`. La météo d'un
  point fait exception : MET Norway est interrogé en premier (`weather_provider` et le crédit le disent,
  `fallback_used` est vrai, et ce qu'il n'a pas, comme la pluie à 15 minutes, reste inconnu),
  et l'entrée expirée d'Open-Meteo ne vient que quand MET Norway n'a pas de réponse fraîche. Les quatre API
  d'Open-Meteo partagent un seul budget. `GET /v1/providers` rapporte `calls_24h`, `weight_24h` et le quota.
- **Une part de ce budget par appelant.** Un collecteur qui lit le lieu demandé par un appelant (`reads_a_place` : la météo,
  l'air, la mer, les rivières et les nuages d'éclipse d'Open-Meteo, VigiEau, Géorisques, les marées de Kartverket et de NOAA
  CO-OPS, les points de la passerelle vigie-meteo) donne à chacun au plus un cinquième du budget du fournisseur (`VIGIE_CALLER_SHARE`),
  et 65 % d'une limite comptée sur moins d'une heure (40 % pour la sécheresse) : quarante lieux lus pour la première fois y tiennent. Au-delà de sa part, un
  appelant reçoit ce qu'il recevrait avec un budget épuisé (le cache, la source de secours, ou la valeur dite absente), et les autres
  sont servis comme avant : le refus est celui de l'appelant, jamais noté contre le fournisseur ni contre le lieu, et
  une lecture lancée par un autre est attendue. Ce que répond une instance Open-Meteo à soi ne compte dans aucune part, et reste servi
  au-delà. Une réponse qu'une part a réduite est envoyée avec `Cache-Control: no-store`. L'appelant est l'adresse que le proxy donne
  dans `X-Forwarded-For`, tenue sous forme d'empreinte avec une clé propre au processus (`app/callers.py`), jamais écrite ni journalisée. Une requête sans
  cet en-tête (le site, qui demande pour tous ses visiteurs) et ce qui est lu pour tout le monde (les zones surveillées, les réponses tenues
  prêtes, le planificateur) ne comptent dans la part de personne : seul le budget les limite. MET Norway, la source de secours, n'a pas
  de part : sa limite est comptée sur une seconde. `vigie_api_provider_caller_refusals_total` compte les refus par fournisseur.
- **Des TTL tirés du rythme propre de chaque source.** Chaque source est mise en cache le temps qu'elle met à changer, pas
  pour un 5 minutes rond : la table avec les preuves, l'URL de la source et ce qui n'a pas pu être vérifié
  est [`data-sources.fr.md`](data-sources.fr.md). MET Norway est interrogé comme l'exigent ses conditions : une requête
  conditionnelle (`If-Modified-Since` avec le `Last-Modified` précédent), et sa réponse est gardée jusqu'à l'en-tête
  `Expires` ; un `304 Not Modified` garde la valeur en cache.
- **Une seule requête en amont pour des appelants simultanés.** `BaseCollector.fetch` exécute la requête d'une
  clé de cache dans une seule tâche partagée : N clients qui demandent la même clé en même temps envoient une requête
  et reçoivent tous sa réponse ou son erreur (chaque appelant applique ensuite sa propre politique de cache périmé). Le
  disjoncteur compte cet échec unique une seule fois. Un client qui raccroche n'annule pas la
  requête pour les autres, et la réponse est mise en cache même quand plus personne ne l'attend.

## Persistance

SQLite en mode WAL, fichier `VIGIE_DB_PATH` ou `vigie.db` à la racine du dépôt (ignoré par git).
Tables : `monitored_zones` (la liste de surveillance, remplie au départ avec cinq villes), `watched_points`, `hazards_history`,
`snapshot_cache`, `source_runs` (pour chaque source de dangers, depuis quand elle est lue sans interruption). Les bases plus anciennes sont migrées au démarrage (un danger sans valeur est stocké en
`NULL`). Une ancienne `vigie_mondiale.db` est réutilisée quand `vigie.db` n'existe pas.

L'archive des vigilances officielles a quatre tables : `vigilance_archive` (une ligne étroite par message et par zone : les colonnes que lisent les
filtres, et la première et la dernière observation), `vigilance_archive_payload` (la vigilance telle que servie, JSON compressé avec zlib, écrite
seulement quand la vigilance est nouvelle ou a changé), `vigilance_shapes` (chaque forme une fois, WKB compressé, par empreinte) et `vigilance_reads` (par source,
pays et jour UTC, un bit pour chaque heure où la source a été lue). Une vigilance revue sans changement voit seulement sa dernière observation déplacée, au plus
toutes les dix minutes : les écritures suivent donc l'horloge et pas le nombre de requêtes. `VIGIE_ARCHIVE_KEEP_DAYS` supprime, une fois par jour, ce qui
a été vu pour la dernière fois avant cette limite.

## Limites connues

- **Fuseaux horaires.** Une zone surveillée a un décalage UTC configuré fixe (`utc_offset_s`). Il n'est utilisé
  que quand le fournisseur météo ne donne pas de décalage (repli sur MET Norway, pas de météo). Les valeurs de départ
  sont les décalages en heure standard des villes : en été, Paris et San Francisco seraient donc décalées d'une
  heure dans ce cas. Avec Open-Meteo, le vrai décalage actuel est utilisé.
- **Pas de niveau de crue tiré du débit des rivières.** `flood_risk` donne les débits GloFAS tels quels ;
  `flood_alert_level` est toujours nul et ne relève pas `local_alert_level`. Jusqu'au 20/10/2026, il était
  tiré de `anomaly_ratio` (le membre le plus haut de l'ensemble sur la moyenne de l'ensemble), qui mesure l'étalement
  des scénarios de prévision, pas la hauteur de la rivière : il disait « jaune » pour la Seine à Paris alors que
  le débit du jour était sous la prévision moyenne. Open-Meteo ne donne ni seuil de crue ni période
  de retour. Les vigilances officielles de crue sont dans `/v1/vigilances` (Vigicrues, MeteoAlarm, NWS...).
- **Simulation et historique.** `/v1/simulate` n'est pas authentifiée, et les alertes simulées sont aussi
  écrites dans l'historique des dangers de SQLite (étiquetées `(SIMULATION)`). C'est pourquoi la route est **désactivée par
  défaut** : elle répond 403 sauf si l'instance règle `VIGIE_ENABLE_SIMULATION=1`
  (`GET /v1/health` rapporte `simulation_enabled`). Ne l'activez que là où seuls des clients de confiance peuvent joindre
  l'API. Le reste de l'API n'est pas authentifié non plus (`POST /v1/zones`, `POST /v1/scheduler/trigger`) :
  ne l'exposez pas sur Internet sans un mandataire inverse qui le fait.
- **Le jeton d'administration (facultatif).** Avec `VIGIE_ADMIN_TOKEN` défini, **toute requête qui n'est pas une lecture** (tout sauf `GET`, `HEAD` et `OPTIONS` :
  `POST`, `PUT`, `PATCH`, `DELETE`) doit porter `Authorization: Bearer <token>`, sinon la réponse est 401 et le corps n'est pas lu : aujourd'hui
  `POST /v1/zones`, `DELETE /v1/zones/{id}`, `POST /v1/scheduler/trigger`, `POST` et `DELETE /v1/watched-points` et `POST /v1/simulate`. Sans ce
  réglage, rien ne change : le réseau est de confiance, comme avant. C'est un intergiciel sur la méthode (`app/security.py`), pas une liste de routes : une route
  ajoutée plus tard est donc couverte sans que personne ait à y penser, et `tests/test_admin_token.py` parcourt les routes de l'application et échoue si l'une d'elles, avec une méthode
  d'écriture, répond sans le jeton. Le jeton est vérifié avant les interrupteurs ci-dessus (`VIGIE_ENABLE_SIMULATION`, `VIGIE_ENABLE_WATCHED_POINTS_WRITE`) : il
  n'active pas une route, une route désactivée reste en 403. Il est comparé en temps constant et n'apparaît nulle part : ni dans un journal, ni dans une réponse, ni dans
  `GET /v1/health` (qui dit `admin_token_set`). Les lectures n'en ont jamais besoin, ni le WebSocket `/v1/stream` (un client qui suit des positions ne change rien
  sur l'instance). C'est un secret partagé dans un en-tête : en HTTP simple, il peut être lu sur le réseau ; hors d'un réseau de confiance, mettez donc TLS devant
  (un mandataire inverse). Le tableau de bord le demande une fois, le garde pour l'onglet, et l'envoie avec ses deux écritures. L'intégration Home Assistant ne fait que lire
  (`GET` et le flux) et n'en a pas besoin.
- **Points surveillés.** Un point surveillé est personnel (une maison, par exemple) : il n'est listé que par `GET /v1/watched-points` et son état, et
  jamais dans les dangers, que tous les clients partagent. `POST` et `DELETE /v1/watched-points` n'ont pas non plus d'authentification : comme `/v1/zones` et
  `/v1/simulate`, **ils ne doivent pas être joignables depuis Internet sur une instance publique : placez l'instance derrière un mandataire inverse qui les
  bloque.** Ils sont aussi **désactivés par défaut** : 403 sauf si l'instance règle `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1` (`GET /v1/health` rapporte
  `watched_points_write_enabled`) ; les lectures marchent toujours.
- **Vigilances officielles, ce qui n'est pas rapproché.** Les vigilances qui nomment leur zone seulement avec des codes `EMMA_ID` de MeteoAlarm
  (Italie, Espagne, Autriche, Pologne... l'Allemagne depuis que le DWD répond pour elle) sont listées par `country=` mais ne peuvent pas être rapprochées d'une position : leurs
  formes n'ont pas de licence déclarée et ne sont pas fournies ([`SOURCES.md`](../SOURCES.md) (en anglais)). Les alertes du NWS qui nomment des zones UGC
  au lieu d'un polygone sont dans le même cas. Un changement d'une vigilance qui n'est rapprochée d'aucune position suivie n'est
  pas envoyé.
- **Vigilances officielles, le nom de l'émetteur.** Les conditions de MeteoAlarm veulent que le nom du service national soit affiché quand
  un seul pays est concerné. Le nom vient avec le document CAP (`senderName`) ; une vigilance renvoyée avant que son
  document soit lu, ou dont le serveur n'a pas le document, porte seulement le crédit d'EUMETNET – MeteoAlarm.
- **Titre et valeur en double.** Quand l'USGS et l'EMSC signalent le même séisme, l'alerte fusionnée
  garde le titre de l'USGS et la magnitude la plus haute : le titre peut donc afficher une magnitude un peu plus basse
  que la valeur.
- **Fournisseurs.** Les conditions de plusieurs fournisseurs n'ont pas pu être vérifiées ; voir
  [`data-sources.fr.md`](data-sources.fr.md).
