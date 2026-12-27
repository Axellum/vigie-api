# <img src="docs/logo.svg" alt="" width="40" height="40" align="top"> Vigie API

*[Read this document in English](README.md)*

Les vigilances météo officielles et les dangers naturels du monde entier, rassemblés à partir de sources publiques
et servis par une seule API : JSON, GeoJSON, OASIS CAP 1.2, ou une trame texte compacte pour les petits écrans.

**Démo en ligne : [vigie.auxfilsdesidees.fr](https://vigie.auxfilsdesidees.fr)**, le site Vigie, tourne sur cette
API ([vigie-web](https://github.com/Axellum/vigie-web)). [Essayer](#essayer) · [Points d'accès](#points-daccès) ·
[Lancer la vôtre](#lancer) · [Home Assistant](#home-assistant) · [Licence et données](#licence-données-et-crédits)

**Démo de la carte : [axellum.github.io/vigie-api](https://axellum.github.io/vigie-api/)**, la carte Home Assistant sans
Home Assistant, sur des réponses de l'API enregistrées en trois lieux publics.

**Par où commencer**

| Vous voulez | Allez à |
| :--- | :--- |
| Vigie dans Home Assistant : vigilances, météo et une carte | **[Installer Vigie dans Home Assistant](docs/install-home-assistant.fr.md)**, cinq étapes, sans clé |
| Un écran sans Home Assistant | [Meridien](https://github.com/Axellum/meridien), début de projet |
| Une carte des vigilances dans le navigateur | [vigie.auxfilsdesidees.fr](https://vigie.auxfilsdesidees.fr) |
| L'API elle-même | [Essayer](#essayer), puis [lancer la vôtre](#lancer) |

| Le site, [vigie-web](https://github.com/Axellum/vigie-web) | Un écran sans Home Assistant, [Meridien](https://github.com/Axellum/meridien) |
| :---: | :---: |
| ![La carte du monde du site Vigie : le point du moment, les alertes les plus fortes d'abord, les dangers sur la carte](docs/images/website-fr.png) | ![Meridien rendu sur PC : l'heure, 11 degrés, de la pluie dans 15 minutes, la courbe des heures et cinq jours](docs/images/meridien.png) |

Un projet personnel, fait avec l'aide de l'IA et partagé au cas où il servirait à quelqu'un. Il est fourni
tel quel, sans aucune promesse de support, de disponibilité ni d'exactitude. Ce n'est pas un service d'alerte
officiel : suivez les avertissements des autorités de votre pays ([avant de vous y fier](#avant-de-vous-y-fier)).

## Essayer

L'instance publique qui sert le site répond aux routes de lecture, sans clé :

```
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances?lat=44.9334&lon=4.8924"   # les vigilances officielles en cours en un point
curl "https://vigie.auxfilsdesidees.fr/v1/geojson/hazards"                     # les dangers actifs du monde, en GeoJSON
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances/countries"                # les pays servis, et le service de chacun
```

C'est un petit serveur personnel, avec une limite par adresse : de quoi essayer l'API ou alimenter un écran chez
soi, pas de quoi bâtir un service. Pour ça, [lancez la vôtre](#lancer) (image Docker, ou Python sous Windows et Linux).

Vous utilisez l'API Vigie dans un projet ? [Dites-le-nous dans une issue](https://github.com/Axellum/vigie-api/issues), si vous le
voulez bien : cela aide à savoir à quoi elle sert, et à quoi faire attention quand quelque chose change. Les issues sont publiques :
n'y mettez ni clé ni la position de votre maison.

## Ce qu'elle rassemble

Elle rassemble des dangers naturels dans le monde (séismes, tsunamis, volcans, cyclones, tornades,
inondations, incendies, orages géomagnétiques), de la météo (conditions actuelles, pluie à 15 minutes,
prévisions, mer, débit des rivières, qualité de l'air) et les vigilances officielles des services nationaux
(MeteoAlarm en Europe, le Deutscher Wetterdienst en Allemagne, Environnement et Changement climatique Canada,
MetService en Nouvelle-Zélande, le National Weather Service aux États-Unis, et Vigicrues pour les cours d'eau de
France) à partir de sources publiques, puis les sert :

- **à un écran météo et d'alerte autonome**, sans Home Assistant : un écran ESP32-P4 lit une trame texte compacte
  ([`docs/embedded-frame.fr.md`](docs/embedded-frame.fr.md)), voir [Meridien](https://github.com/Axellum/meridien)
  (début de projet ; le premier, [vigie-display](https://github.com/Axellum/vigie-display), est mis de côté) ;
- **à un écran domotique relié à Home Assistant**, comme
  [M5-Tab5-ESPHome-LVGL](https://github.com/Axellum/M5-Tab5-ESPHome-LVGL) (M5Stack Tab5, Waveshare 7B) ;
- **à Home Assistant lui-même**, par son intégration (`custom_components/vigie`) : capteurs et événements pour
  lancer des automatisations ;
- **à une appli Android**, dans [vigie-web](https://github.com/Axellum/vigie-web) (en test, pas encore publiée) ;
- à tout autre client, site ou script.

Elle suit les normes internationales : GeoJSON (IETF RFC 7946), OASIS CAP 1.2 pour les vigilances, niveaux et textes
des services émetteurs laissés tels quels, services nationaux du registre de l'OMM, horodatage en UTC.

## Avant de vous y fier

> **Ce n'est pas un service d'alerte officiel.** Les alertes sont relayées depuis des flux publics. Elles
> peuvent arriver en retard, être incomplètes ou fausses, et ne doivent pas être la seule base d'une
> décision. **Les alertes de GDACS sont automatiques et ne remplacent pas les alertes officielles.**
> Suivez les avertissements des autorités de votre pays.

> **Aucune donnée inventée.** Quand une source ne fournit pas une valeur, l'API la déclare inconnue
> (`null` en JSON, champ vide dans la trame). Elle n'affiche jamais une valeur par défaut qui aurait l'air
> plausible. Voir l'[ADR 0001](docs/decisions/0001-two-repos-no-fabricated-data-frame-format.md)
> (en anglais).

## Points d'accès

| Point d'accès | Rôle |
| --- | --- |
| `GET /v1/embedded/frame` | Trame texte compacte pour les écrans ([contrat](docs/embedded-frame.fr.md)) ; avec `spot=<identifiant d'un spot de surf>` elle porte aussi les activités de ce spot (lignes `SEA`, `ACT`, `CRIT`). |
| `GET /v1/snapshot` | Zones surveillées (météo) et dangers mondiaux, JSON compact. Servi depuis des octets tenus prêts (90 s au plus), avec un `ETag` : `If-None-Match` reçoit un 304, comme pour `GET /v1/geojson/hazards` et `GET /v1/events`. |
| `GET /v1/point?lat=&lon=` | Météo en un point GPS, mer (`marine=true`), débit des rivières, qualité de l'air, météo spatiale, dangers proches. `forecast_grid=0.01` lit la prévision Météo-France sur un nœud de `0,01°` en France métropolitaine et en Corse pour les lieux gardés ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md) ; `0,05°` par défaut partout). |
| `GET /v1/geojson/hazards` | Dangers actifs en GeoJSON (RFC 7946) : un point chacun. `has_forecast` dit si une tempête ou un tsunami a une prévision ; `near_places` et `derived` disent de quoi un séisme, un événement volcanique ou un incendie est proche (calculé par Vigie). Voir « Lieux proches d'un danger » plus bas. |
| `GET /v1/geojson/hazards/{id}/forecast` | La prévision d'un danger en GeoJSON : le cône, la trajectoire et les positions d'un cyclone tropical, l'épicentre et les heures d'arrivée d'un tsunami. Voir « Tempêtes et tsunamis » plus bas. |
| `GET /v1/nuclear/notices?lat=&lon=&radius_km=&days=` | Les avis d'incidents de l'ASNR dans les installations nucléaires françaises, du plus récent au plus ancien (titre, texte, date et lien tels que l'ASNR les donne, en français), avec le `site` que chacun nomme et le `ines_level` que son texte énonce, tous deux lus par Vigie et listés dans `derived` (`null` quand le texte ne le dit pas, jamais une supposition). Avec une position, les avis dont le site est à moins de `radius_km`. **Pas un danger et jamais une alerte** : un incident de niveau INES 0 ou 1 n'est pas un danger pour le public, et un vrai accident passe par la préfecture et FR-Alert. ADR 0079. |
| `GET /v1/earthquakes?lat=&lon=` | Les séismes (USGS et EMSC, fusionnés) dans un rayon `radius_km` autour d'une position sur les dernières `hours` heures, le plus fort d'abord, avec leur distance ; `min_magnitude` les filtre. Aucun fournisseur météo n'est appelé. Ce n'est pas une vigilance officielle. |
| `GET /v1/sky/aurora?lat=&lon=` | Les aurores : les données de NOAA SWPC telles qu'il les donne (résumé OVATION, Kp observé et prévu à 3 jours, vent solaire, messages géomagnétiques) et, pour un lieu, **l'estimation propre à Vigie** de la chance d'en voir une, heure par heure sur la nuit qui vient, avec le meilleur créneau (latitude magnétique, Kp, nuit, Lune, nuages prévus ; [ADR 0013](docs/decisions/0013-aurora-estimate.md), mesurée sur des nuits passées). Ce n'est pas une prévision officielle. |
| `GET /v1/sky/aurora.geojson` | La prévision d'aurores OVATION de SWPC (30 à 90 minutes) en bandes pour la carte (GeoJSON). |
| `GET /v1/sky/eclipses?year_from=&year_to=&lat=&lon=` | Les éclipses de Soleil de la NASA (2001 à 2100 ; par défaut les dix ans à venir) telles que la NASA les donne et, pour un lieu, ce qu'il en voit : contacts, part du Soleil cachée, totalité ou anneau, calculés par Vigie à partir des éléments de Bessel de la NASA et vérifiés contre ses tables ([la vérification](docs/measurements/eclipse-2027-08-02.md)). |
| `GET /v1/sky/eclipses/{date}?lat=&lon=` | Une éclipse ; pour un lieu, aussi la Lune sur le disque du Soleil du premier au dernier contact et, à moins de 48 heures, les nuages prévus à l'heure du maximum. |
| `GET /v1/sky/eclipses/{date}.geojson` | Sa carte (GeoJSON), tracée par Vigie : bandes de la part du Soleil cachée, bande de totalité ou d'anneau et sa ligne centrale. |
| `GET /v1/fires?bbox=w,s,e,n`, `GET /v1/fires/grid` | Les feux actifs vus par NASA FIRMS (VIIRS, NOAA-20 et NOAA-21) : les détections d'une zone en GeoJSON, ou comptées par cellule pour les petits zooms. Sans clé (404 seulement sur une instance qui a désactivé la source avec `VIGIE_ENABLE_FIRMS=0`). Voir « Feux actifs » plus bas. |
| `GET /v1/tides?lat=&lon=`, `GET /v1/tides/coast?bbox=w,s,e,n` | La marée en un point de côte (hauteurs, pleines et basses mers, marnages, la marée maintenant, un coefficient français estimé), ou la marée maintenant le long des côtes d'une zone : **calculée par Vigie** à partir du modèle de marée océanique FES2022b (et des constantes harmoniques du marégraphe REFMAR là où l'un couvre le point, pour `GET /v1/tides`), sans appel à une source ; avec `prediction=official`, la prédiction officielle de Kartverket (Norvège) ou de NOAA CO-OPS (États-Unis) là où elle couvre le point. **Pas pour la navigation.** Voir « Marées » plus bas. |
| `GET /v1/surf/spots`, `GET /v1/surf/spots/{id}?days=`, `GET /v1/surf/overview` | Les spots de surf des côtes françaises de l'Atlantique et de la Manche (OpenStreetMap), et la prévision heure par heure de l'un d'eux : houle (MFWAM de Météo-France), vent, marée, et **une note à nous**, expliquée critère par critère, avec le meilleur créneau des trois prochains jours ; le résumé donne l'heure en cours et le meilleur créneau de tous les spots d'un coup. **Pas pour la sécurité.** Voir « Surf » plus bas. |
| `GET /v1/surf/buoys`, `GET /v1/surf/spots/{id}/buoy?compare=`, `GET /v1/surf/stations`, `GET /v1/surf/spots/{id}/station?compare=` | La bouée de houle CANDHIS et la station météo côtière Météo-France les plus proches de chaque spot de surf, leurs dernières observations temps réel de houle et de vent à 6 minutes, et leur comparaison en direct (`compare=true`) avec les prévisions de houle MFWAM et de vent horaire du spot. **Pas pour la sécurité.** |
| `GET /v1/stations/wind?bbox=&limit=` | Le vent mesuré en ce moment par chaque station au sol d'une zone (dernière observation : moyenne, rafale, direction), avec sa position, son nom, son altitude et son réseau, du plus fort au plus faible : pour une carte. Météo-France toutes les 6 minutes (le même paquet que les stations côtières, donc aucune requête de plus chez Météo-France) et, depuis l'ADR 0065, les réseaux à 10 minutes des services nationaux d'autres pays (Suisse, Allemagne, Autriche, Danemark, Finlande, Canada, Pays-Bas avec une clé), chacun lu une fois par publication pour tous les clients. **Pas pour la sécurité.** |
| `GET /v1/lightning/recent` | Les éclairs vus par Meteosat depuis une heure sur la France et ses abords : place, âge et taille de chaque éclair, heure de l'image la plus récente, et la raison quand on ne sait pas (jamais une liste vide dans ce cas). Coupée par défaut : la route n'existe qu'avec `VIGIE_LIGHTNING=1` et `VIGIE_LIGHTNING_SHADOW=1` |
| `GET /v1/stations/sea-level?bbox=` | Le niveau de la mer mesuré en ce moment par les marégraphes des services nationaux d'autres pays dans une zone (dernière mesure de chacun, en mètres par rapport à la référence que nomme le service, `datum`), avec la marée prédite du service quand il en publie une et l'écart des deux (la surcote, calculée par Vigie) : Danemark (DMI), Finlande (FMI), Norvège (Kartverket, avec sa marée prédite) et États-Unis (NOAA CO-OPS), chacun lu une fois à chaque publication (toutes les 6 ou 10 minutes) pour tous les clients (ADR 0072). Les marégraphes de France n'y sont pas. Pas pour la navigation. |
| `GET /v1/wind/field`, `GET /v1/wind/field/{level}/{stamp}.png` | Le vent **prévu** à 10 m par les modèles AROME (France, 0,025° servi à 0,05°) et ARPEGE (Europe 0,1° servi à 0,2°, monde 0,25° servi à 0,5°) de Météo-France, en trois images PNG (rouge : composante est, vert : composante nord, bleu : là où le modèle a une valeur) pour une carte qui anime le vent : `image` d'un niveau est l'échéance la plus proche de maintenant, `frames` toutes ses échéances de l'axe du temps de la carte (chaque heure jusqu'à +48 h sur la France, toutes les 3 heures ailleurs), faites en arrière-plan pour tous les clients (ADR 0038, ADR 0062). Demande `VIGIE_METEOFRANCE_API_KEY` (`not_configured` sinon, `VIGIE_WIND_FIELD=0` le coupe). |
| `GET /v1/towns/weather` | Les conditions du moment (température, code du temps, vent, rafale, pluie de l'heure en cours et des trois heures à partir de son début) d'une liste fixe de 3 832 villes (les communes de France d'au moins 10 000 habitants, les grandes villes du monde, et les lieux que le fond de carte nomme là où ces deux listes laissent une maille de la grille sans ville, ADR 0090) et des 3 875 plages et domaines skiables de France (`kind`, `place_id`, ADR 0095) en une seule réponse, pour les pastilles d'une carte ; lues deux fois par heure (à H + 7 et H + 47) par lots auprès de la passerelle et d'un Open-Meteo auto-hébergé seulement, jamais l'API publique (ADR 0052, contrat dans [`docs/towns-weather.fr.md`](docs/towns-weather.fr.md)). `ETag` et 304. `not_configured` sans `VIGIE_METEO_GATEWAY_URL` ni `VIGIE_OPEN_METEO_FORECAST_URL` auto-hébergé. |
| `GET /v1/gusts-hail/soon?at=lat,lon&at=…` | La rafale la plus forte et le diagnostic de grêle de chaque quart d'heure des heures à venir (jusqu'à 6) en 100 lieux au plus par requête, pour les alertes comme « rafales à 85 km/h vers 15 h 30 » ou « grêle possible » : les pas du modèle AROME-PI de Météo-France (France métropolitaine et Corse), lus par la même passerelle et le même cache que `short_term` de `/v1/point`, avec la rafale la plus forte et son heure, le niveau de grêle (seuils de Météo-France, 8 et 16 kg/m2) et l'heure de la première grêle ; aucun seuil à elle sur les rafales. Ailleurs `outside` ; un lieu couvert illisible pour l'instant est `unknown`, jamais calme ([ADR 0075](docs/decisions/0075-gusts-and-hail-soon-for-alerts.md), en anglais). Une prévision de modèle, pas une vigilance officielle. |
| `GET /v1/ski/snowfall` | La neige prévue sur les 24 et 48 prochaines heures au sommet de chaque domaine skiable de `GET /v1/ski/areas`, en une seule réponse, et quand elle commence et finit, pour les alertes de neige fraîche ; lue une fois par heure par lots auprès de la passerelle et d'un Open-Meteo auto-hébergé seulement, jamais l'API publique (ADR 0074). `ETag` et 304. `not_configured` sans `VIGIE_METEO_GATEWAY_URL` ni `VIGIE_OPEN_METEO_FORECAST_URL` auto-hébergé. |
| `GET /v1/rain/field`, `GET /v1/rain/field/{level}/{stamp}.png` | Les cumuls horaires de pluie **prévus** dans le monde (`world` ARPEGE 0,25°, `europe` ARPEGE 0,1°, `france` AROME 0,025°) à chaque échéance de l'axe du temps de la carte (chaque heure de +1 h à +48 h sur la France, toutes les 3 heures ailleurs), en images PNG RGBA Web Mercator (Licence Ouverte 2.0, ADR 0041, ADR 0062), et `nowcast` : la pluie des 6 prochaines heures tous les quarts d'heure (AROME-PI, France et Corse, en mm/h). Demande `VIGIE_METEOFRANCE_API_KEY` (`not_configured` sinon, `VIGIE_RAIN_FIELD=0` le coupe). Une prévision, pas une mesure radar. |
| `GET /v1/cloud/field`, `GET /v1/cloud/field/{level}/{stamp}.png` | La couverture nuageuse **prévue** (basse, moyenne et haute) du modèle AROME de Météo-France sur la France (0,025° servi à 0,05°), une image PNG RGBA par heure jusqu'à +48 h (rouge : nuages bas, vert : moyens, bleu : hauts, `pourcentage = octet / 255 * 100` ; alpha : là où le modèle a une valeur), Web Mercator, pour une carte qui dessine les trois couches (Licence Ouverte 2.0, ADR 0062). Demande `VIGIE_METEOFRANCE_API_KEY` (`not_configured` sinon, `VIGIE_CLOUD_FIELD=0` le coupe). Une prévision, pas une observation du ciel. |
| `GET /v1/rain/observed`, `GET /v1/rain/observed/tiles/{stamp}/{z}/{x}/{y}.png` | Pluie **observée** mondiale par satellite (NASA GIBS GPM IMERG, moyenne sur 30 minutes, résolution native ~10 km, délai typique de 4 à 6 h, CC0 / domaine public américain, sans clé, ADR 0043) : liste des pas observés (6 dernières heures) et tuiles PNG Web Mercator 256 px relayées (zooms 0 à 6, cache mémoire LRU borné, liste stricte de pas autorisés). Estimation satellite, pas un radar au sol ; `VIGIE_OBSERVED_RAIN=0` le coupe. |
| `GET /v1/radar/france/nowcast`, `GET /v1/radar/france/nowcast/tiles/{epoch}/{z}/{x}/{y}.png` | Prévision immédiate de pluie PIAF de Météo-France (pas de 5 minutes, de +5 à +90 min) sur la France en tuiles PNG Web Mercator 256 px, relayée depuis une passerelle `vigie-meteo` (`VIGIE_METEO_GATEWAY_URL`, ADR 0041). Une prévision, pas une mesure radar. |
| `GET /v1/activities/{id}?days=&wind_min_kn=&wind_max_kn=` | Pour un spot de surf, un verdict heure par heure (`good`, `possible`, `poor`) pour le **surf, le kite, l'aile ou la planche à voile, le bateau et la pêche à pied**, avec les critères qui le fondent, le meilleur créneau de jour des 24 prochaines heures, la marée (pleines et basses mers, coefficient **estimé**) et les vigilances côtières qui le plafonnent. **Chaque verdict est une règle à nous**, ses seuils dans `rules`. **Pas pour la sécurité.** Voir « Activités » plus bas. |
| `GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` | Les mêmes verdicts pour **tous les spots de surf en une requête**, réduits au titre de chaque activité, au verdict de l'heure en cours et au niveau le plus haut de vigilance côtière officielle : pour une liste ou un classement. Aucune requête de plus chez un fournisseur. **Pas pour la sécurité.** Voir « Activités » plus bas. |
| `GET /v1/cap/alerts` | Dangers actifs en OASIS CAP 1.2. |
| `GET /v1/vigilances?lat=&lon=` ou `?country=FR` ou `?source=tsunami` | Vigilances météo officielles qui couvrent un point, ou toutes celles d'un pays (MeteoAlarm, DWD, ECCC, MetService, NWS, Vigicrues et les services nationaux du registre de l'OMM), ou les messages de tsunami en cours, avec les mots de l'émetteur intacts. Voir plus bas. |
| `GET /v1/vigilances/countries` | Les pays que cette instance sert avec ses réglages, les sources qui répondent pour chacun, et si leur licence est vérifiée. Avec `?uncovered=true`, tous les autres pays du monde aussi, chacun avec la raison pour laquelle rien n'y est lu. |
| `GET /v1/vigilances.geojson` | Les mêmes vigilances en GeoJSON, la forme de chaque zone en géométrie. |
| `GET /v1/events` ou `?country=CH` | Des événements au lieu de lignes : les vigilances d'un même phénomène, niveau et région regroupées, les séismes d'une même séquence, chaque autre catastrophe, avec les vigilances et catastrophes elles-mêmes dedans, intactes ; un score d'impact (`min_impact=60` : ce qui compte en vue monde) et une famille (`families=`). Voir « Des événements au lieu de lignes » plus bas. |
| `GET /v1/families` | Les seize familles de phénomènes (vent, pluie et crues, …, météo de l'espace) et ce que chacune contient. |
| `GET /v1/vigilances/archive`, `GET /v1/vigilances/archive/stats` | Chaque vigilance officielle vue par l'instance, gardée telle qu'elle a été servie, filtrée par pays, zone, source, phénomène, niveau et période, avec les heures où chaque source a été lue ; et ce que l'archive pèse par jour (compté au plus toutes les cinq minutes). Voir « L'archive des vigilances officielles » plus bas. |
| `GET /v1/travel` | Les conseils aux voyageurs de cinq ministères des Affaires étrangères (Royaume-Uni, États-Unis, Canada, Australie, Pays-Bas) : le niveau de chacun pour chaque pays, dans ses propres mots, et s'ils sont en désaccord (comparaison de Vigie, pas un niveau officiel). Voir « Conseils aux voyageurs » plus bas. |
| `GET /v1/travel/{country}` | Un pays : l'avis de chaque ministère avec son texte intact, la date de sa version, l'heure où Vigie l'a lu, et les versions que cette instance a archivées. |
| `GET /v1/travel/health` | Les publications récentes de l'ECDC sur les menaces de maladies transmissibles, dans ses mots, et les avis aux voyageurs du CDC (titre, niveau propre au CDC, date et lien seulement, jamais leur texte) ; les pays que chacune nomme sont repérés par Vigie. L'OMS est en lien, pas lue. |
| `GET/POST /v1/zones`, `DELETE /v1/zones/{id}` | Zones surveillées (la liste de suivi). Une zone doit donner son `utc_offset_s`. |
| `GET/POST /v1/watched-points`, `DELETE /v1/watched-points/{id}` | Les points que vous surveillez (un lieu, une faille, un volcan...), chacun avec un rayon. **Personnels** : listés ici et dans le statut, jamais dans les dangers. `POST` et `DELETE` sont **désactivés** (403) sauf si `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`. |
| `GET /v1/watched-points/status?days=7` | Pour chaque point surveillé, les événements dans son rayon sur les derniers jours, et `quiet` seulement si chaque source de dangers a répondu et a été lue sans trou. |
| `GET /v1/history` | Historique des dangers, stocké dans SQLite. |
| `GET /v1/health`, `GET /v1/providers` | État, disjoncteur et cache de chaque source, avec ses appels, son poids et son quota sur 24 heures. |
| `GET /v1/health/live` | `{"status": "ok"}` tant que le processus répond ; il ne lit aucune source, base ni archive (pour un contrôle de santé de conteneur). |
| `GET/POST /v1/scheduler/...` | État du planificateur en arrière-plan (facultatif), lancement d'un cycle immédiat. |
| `POST /v1/simulate` | Injecte un scénario **simulé** pour les essais (toujours étiqueté comme simulation). **Désactivé par défaut** : il répond 403 sauf si `VIGIE_ENABLE_SIMULATION=1`. |
| `WS /v1/stream` | WebSocket avec l'état initial et les alertes poussées ; un client peut aussi suivre un point et être prévenu quand ses vigilances officielles changent. |
| `GET /dashboard` | Page web de supervision. |
| `GET /docs` | Documentation OpenAPI interactive. |
| `GET /v1/history/catnat` | Les arrêtés français de catastrophe naturelle, par commune (GASPAR, 1982 à 2025, embarqués). |
| `GET /v1/climate/normals`, `GET /v1/climate/recent` | Les normales et records d'un mois, et les derniers jours mesurés, à la station Météo-France la plus proche. |
| `GET /v1/forest-fire` | Le danger de feu de forêt d'un département pour les deux jours suivants (Météo des forêts, en saison). |
| `GET /v1/snow/depth`, `GET /v1/ski/snow-summary` | L'épaisseur de neige modélisée du bas au haut d'un lieu des massifs français ; un résumé pour chaque domaine skiable. |
| `GET /v1/ski/pistes`, `GET /v1/ski/pistes/{area_id}` | Les pistes, remontées, expositions et abris du vent de domaines pilotes (embarqués). |
| `GET /v1/hiking/shelters`, `GET /v1/hiking/shelters/map` | Les refuges et abris de montagne de France (IGN, embarqués), près d'un point ou tous pour une carte. |
| `GET /v1/pollen-index`, `GET /v1/pollens` | L'indice pollinique officiel d'une commune (AASQA, Atmo France) ; la prévision de pollens en Europe (CAMS). |
| `GET /v1/soil-moisture` | L'humidité du sol en un point de la métropole (SIM2 de Météo-France, 8 km). |
| `GET /v1/drought`, `GET /v1/drought/departments` | Les restrictions de sécheresse en un point de France, et le niveau le plus haut par département (VigiEau). |
| `GET /v1/water/levels` | Les rivières et les nappes mesurées près d'un point de France (Hub'Eau). |
| `GET /v1/risks/place` | Les risques naturels et technologiques connus de l'État en un lieu de France (Géorisques). |
| `GET /v1/sargassum/gases` | Les gaz des sargasses échouées en Martinique (Madininair). |
| `GET /v1/avalanches` | Les bulletins d'avalanche en un point : Suisse, Euregio, Norvège, France. |
| `GET /v1/tides/field`, `GET /v1/tides/field/grid` | Les constantes de marée du large, pour un client qui dessine la marée sur une carte. |
| `GET /v1/surf/spots/{spot_id}/seabed` | Le fond sous un spot de surf, en cinq profils (là où un levé le couvre). |
| `GET /v1/beaches/map` | Toutes les plages du catalogue en une réponse compacte pour une carte. |
| `GET /v1/beaches/tides` | Les pleines et basses mers des deux prochains jours à chaque plage de France, en une réponse compacte pour une carte. |
| `GET /v1/sea/buoys` | Le dernier relevé des bouées ancrées de Météo-France. |
| `GET /v1/radar/{area}`, `GET /v1/radar/{area}/tiles/...`, `GET /v1/radar/{area}/computed/...` | Les images radar d'une zone et leurs tuiles, mesurées, ou **calculées** entre deux mesures pour une animation. |
| `GET /v1/scheduler/status` | L'état du planificateur qui lit les sources de lui-même. |
| `GET /v1/points` | La météo de plusieurs lieux en une requête, pour les icônes d'une carte (ADR 0047). |
| `GET /v1/rain/soon` | Quand la pluie des prochaines minutes commence et s'arrête à plusieurs lieux (ADR 0063). |

**L'API n'a aucune authentification par défaut.** Utilisez-la sur un réseau de confiance. Ne l'exposez pas telle quelle
sur Internet : quiconque peut l'atteindre peut ajouter ou supprimer des zones et des points surveillés et déclencher des
cycles de collecte. Si vous devez l'exposer, placez devant elle un proxy inverse qui authentifie. **`VIGIE_ADMIN_TOKEN`** est un
premier pas : quand il est défini, toute route qui modifie quelque chose (`POST`, `PUT`, `PATCH`, `DELETE` : aujourd'hui `/v1/zones`,
`/v1/watched-points`, `/v1/scheduler/trigger` et `/v1/simulate`) exige `Authorization: Bearer <jeton>` et répond 401 sans lui ; les lectures
n'en ont jamais besoin. Non défini, rien ne change. Le jeton est un secret partagé dans un en-tête : mettez TLS devant une instance qui n'est pas
sur un réseau de confiance ([`docs/architecture.fr.md`](docs/architecture.fr.md) et [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md), en anglais).

**Sur une instance publique, `POST` et `DELETE` de `/v1/watched-points` ne doivent pas être atteignables depuis Internet**, comme `POST /v1/zones` et
`POST /v1/simulate` : placez l'instance derrière un proxy inverse qui les bloque (les lectures peuvent rester ouvertes). Comme un point surveillé est
personnel (un domicile, par exemple), ces deux routes sont aussi **désactivées par défaut** : elles répondent 403 tant que l'instance n'a pas
`VIGIE_ENABLE_WATCHED_POINTS_WRITE=1` (`GET /v1/health` indique `watched_points_write_enabled`), à réserver à une instance que seuls des clients de
confiance peuvent atteindre.

## Vigilances météo officielles

`GET /v1/vigilances` donne les vigilances que publient les services météo nationaux : **MeteoAlarm** (EUMETNET)
pour 39 pays d'Europe, le **Deutscher Wetterdienst** pour l'Allemagne, **Environnement et Changement climatique
Canada**, **MetService** pour la Nouvelle-Zélande, le **National Weather Service** pour les États-Unis et
**Vigicrues** pour les crues des cours d'eau de France, et, pour plus de pays, les services nationaux du registre de l'OMM (plus bas). L'API les relaie, elle n'en émet aucune. Les mots de
l'émetteur (titre, description et consigne, dans chaque langue qu'il a écrite) sont rendus tels quels.

**Une seule source répond pour un pays.** Pour l'Allemagne, c'est le DWD (la copie des vigilances allemandes par
MeteoAlarm n'est pas interrogée, sauf si le DWD ne répond pas) ; le Canada et la Nouvelle-Zélande ont leur propre
service ; les autres pays d'Europe sont ceux de MeteoAlarm. La France en a deux, qui disent deux choses :
MeteoAlarm une couleur par département, Vigicrues une couleur par **tronçon de cours d'eau**. Une vigilance
« inondation » de MeteoAlarm qu'un tronçon Vigicrues de la même réponse dit au même niveau ou plus haut est écartée ;
sinon elle reste ([`docs/data-sources.fr.md`](docs/data-sources.fr.md)).

```
GET /v1/vigilances?lat=44.9334&lon=4.8924      les vigilances dont la zone contient ce point exact
GET /v1/vigilances?country=FR&lang=fr          toutes les vigilances d'un pays, textes en français seulement
GET /v1/vigilances.geojson?lat=..&lon=..       les mêmes en GeoJSON (la forme de chaque zone est la géométrie)
GET /v1/vigilances?lat=..&lon=..&river_radius_km=10   jusqu'où un tronçon de cours d'eau compte encore (5 par défaut, 50 au plus)
```

Réponse réelle pour un point de la Drôme, abrégée : les flux du 20/10/2026 rejoués par les tests (les mots de
l'émetteur sont ceux de Météo-France, les noms des champs restent en anglais).

```json
{
  "query": {"lat": 44.9334, "lon": 4.8924, "country": null, "river_radius_km": 5.0},
  "countries": ["FR"],
  "vigilances": [{
    "id": "meteoalarm:b77d3bc0-76a2-4886-8da8-bac8d99f57fc:6-0-1",
    "source": "meteoalarm", "country": "FR",
    "attribution": "Source: EUMETNET – MeteoAlarm (https://meteoalarm.org/en/live/), ... | Issued by METEO-FRANCE",
    "identifier": "2.49.0.0.250.1.FR.20261020114209.041024",
    "sent_utc": 1792489329, "onset_utc": 1792533600, "expires_utc": 1792620000,
    "message_type": "Alert", "status": "new",
    "level": "YELLOW", "level_original": "Yellow",
    "phenomenon": "flood", "phenomenon_original": "Flooding", "event": "Moderate flooding warning",
    "issuer": "METEO-FRANCE",
    "texts": [{"language": "fr-FR", "headline": "Vigilance jaune inondations", "description": "...", "instruction": "..."}],
    "area": {"description": "Drôme", "geocodes": [{"scheme": "NUTS3", "value": "FR713"}, ...], "has_polygon": false, "localization": "geocode"},
    "link": "https://feeds.meteoalarm.org/api/v1/warnings/feeds-france/b77d3bc0-...",
    "derived": ["status", "level", "phenomenon"]
  }],
  "coverage": [{"source": "meteoalarm", "country": "FR", "status": "ok", "warnings_in_feed": 15, "warnings_not_matchable": 0}],
  "attribution": "...", "disclaimer": "Time delays between this website and the www.meteoalarm.org website are possible. ..."
}
```

Un tronçon de cours d'eau est une **ligne** : la même route pour Nîmes (Gard), à 3,9 km du Vistre, que Vigicrues
avait en orange ce jour-là (extrait ; le bulletin officiel du territoire disait la même chose). L'« inondation »
du département, orange elle aussi chez MeteoAlarm, est écartée de cette réponse parce que le tronçon la dit, plus
finement.

```json
{
  "vigilances": [{
    "id": "vigicrues:GA32", "source": "vigicrues", "country": "FR",
    "attribution": "Source: Vigicrues, Service central d'hydrométéorologie et d'appui à la prévision des inondations (SCHAPI), https://www.vigicrues.gouv.fr. Licence Ouverte 2.0 | Last update of the flow: 2026-10-20T07:55:15+00:00",
    "level": "ORANGE", "level_original": "3", "phenomenon": "flood",
    "area": {"description": "Vistre", "geocodes": [{"scheme": "VIGICRUES_SECTION", "value": "GA32"}, ...], "has_polygon": false, "localization": "line"},
    "distance_km": 3.93,
    "web": "https://www.vigicrues.gouv.fr/bulletin_local/20#GA32",
    "derived": ["level", "phenomenon"]
  }],
  "coverage": [{"source": "meteoalarm", "country": "FR", "status": "ok", ...}, {"source": "vigicrues", "country": "FR", "status": "ok", ...}]
}
```

- **Les mots de la source et les champs de l'API sont distingués.** `level` (GREEN, YELLOW, ORANGE, RED),
  `phenomenon` (wind, rain, thunderstorm, snow-ice, heat, cold, flood, avalanche, coastal, fire, fog, other) et
  `status` (new, update, cancel) sont ceux de l'API et sont nommés dans `derived` ; les tables sont dans
  [`docs/data-sources.fr.md`](docs/data-sources.fr.md). Un mot qu'aucune table ne couvre donne `null`. `level_original`,
  `phenomenon_original`, `event` et `texts` sont ceux de la source.
- **Affichez le crédit et l'avis.** Chaque vigilance a son `attribution`, et la réponse a le `disclaimer` que les
  conditions de MeteoAlarm obligent un redistributeur à publier. Ce n'est pas un service d'alerte officiel. Seules les
  sources qui ont répondu sont créditées.
- **Une vigilance qui ne peut pas être rattachée à un point le dit.** Un point est rattaché par le polygone de la
  vigilance, par la forme du code de sa zone ou, pour un tronçon de cours d'eau, par sa distance à la ligne
  (`river_radius_km` ; `distance_km` dans la réponse). Les vigilances de la France, de la Belgique, de l'Allemagne, du
  Canada et des pays qui envoient des polygones (par exemple la Suisse et la Norvège) sont rattachées. Celles qui ne
  nomment leur zone que par des codes MeteoAlarm `EMMA_ID` (Italie, Autriche, Pologne...) sont listées par `country=`
  mais **ne sont pas rattachées à un point** : les formes de ces codes n'ont pas de licence connue et ne sont pas
  incluses ([`SOURCES.md`](SOURCES.md), en anglais). Pour un point, `coverage[].warnings_not_matchable` les compte, de sorte
  qu'une liste vide ne se lit pas comme « rien à craindre ». C'est pareil pour les alertes NWS qui nomment des zones
  au lieu d'un polygone. Un exploitant peut fabriquer les formes `EMMA_ID` pour sa propre instance
  (`tools/build_geometries.py --emma`, puis `VIGIE_EMMA_GEOMETRIES`).
- **Envoi.** Sur `WS /v1/stream`, envoyez `{"action": "follow", "lat": 44.9334, "lon": 4.8924}` : la réponse est un
  `vigilance_state` (ce que donnerait la route), puis, avec `VIGIE_SCHEDULER=1`, un `vigilance_push` chaque fois qu'une
  vigilance de ce point est `appeared` (apparue), `upgraded` (montée d'un niveau : `previous_level` dit depuis lequel)
  ou `ended` (terminée). `{"action": "unfollow", ...}` l'arrête. Les zones surveillées sont suivies elles aussi par le
  planificateur et leurs changements vont à tous les clients. Rien n'est envoyé pour ce qui existait déjà quand un
  point est suivi pour la première fois.
- **Peu de requêtes.** Seules les sources des pays nécessaires sont interrogées (le pays d'un point se trouve hors
  ligne), chacune gardée aussi longtemps que son rythme le permet (MeteoAlarm 180 s, DWD 120 s avec une requête
  conditionnelle, ECCC et MetService 300 s, Vigicrues un coup d'œil à une image de 330 octets toutes les 15 minutes et
  le flux de 2,2 Mo seulement quand il a changé) ; un document CAP, qui contient les mots de
  l'émetteur, n'est demandé qu'une fois et seulement pour une vigilance qu'une réponse renvoie ; le NWS n'a besoin
  d'aucune requête propre. Voir « Appels aux sources » plus bas.
- La trame embarquée des écrans **ne change pas**.

### Plus de pays, par le registre de l'OMM

L'Organisation météorologique mondiale tient un registre des services nationaux qui publient des vigilances CAP (le
Severe Weather Information Centre : 140 services dans 135 pays au 2026-10-20). Pour un pays qui n'a **aucune source
propre**, l'API lit le service de ce registre, avec les mêmes règles (une seule source répond, les mots de l'émetteur
restent intacts, les champs de l'API sont nommés dans `derived`). `VIGIE_WMO_SOURCES` choisit les services lus, parce que ce
sont les conditions propres à chaque émetteur qui comptent et que la plupart n'ont pas été trouvées ou limitent la copie
([`SOURCES.md`](SOURCES.md), en anglais, une ligne pour chacun des 28 services examinés) :

- `verified` (par défaut) : seulement les **7 services dont les conditions propres ont été lues et permettent de les
  relayer** : l'Algérie, l'Argentine, la Barbade, la Jamaïque, le Mexique, les Philippines et l'Espagne (AEMET à la place
  de MeteoAlarm, parce que le flux d'AEMET donne des polygones là où celui de MeteoAlarm donne des codes : 34 contre 0 le
  2026-10-20, [ADR 0006](docs/decisions/0006-wmo-registry-services.md), en anglais).
- `all` : tous les services qui ne sont pas exclus, 95 services dans 94 pays. Seulement pour une instance que son
  propriétaire est seul à utiliser : 88 d'entre eux ont des conditions inconnues ou qui limitent la copie. Hong Kong et la
  Chine ne sont jamais lus.
- `off` : aucun.

```
GET /v1/vigilances/countries                   les pays que cette instance sert avec ses réglages : les sources, et si la licence est vérifiée
GET /v1/vigilances?country=MX                  les vigilances du Mexique (SMN), polygones, textes en espagnol tels qu'écrits
GET /v1/vigilances?lat=38.9067&lon=1.4206      Ibiza : les vigilances d'AEMET dont le polygone contient le point
```

Vraie réponse pour Ibiza à 18 h 34 UTC le 2026-10-20 (les flux ont été lus en direct ; extrait) :

```json
{
  "query": {"lat": 38.9067, "lon": 1.4206, "country": null, "river_radius_km": 5.0},
  "countries": ["ES"],
  "vigilances": [{
    "id": "swic:es-aemet-es:2.49.0.0.724.0.ES.20261020172954.645301PRP120201792517394:0.0",
    "source": "swic", "country": "ES",
    "attribution": "Source: AEMET (Agencia Estatal de Meteorología), Spain. Información elaborada por la Agencia Estatal de Meteorología. © AEMET | Warnings of a national meteorological service, from the registry of the WMO Severe Weather Information Centre (https://severeweather.wmo.int). The issuer's own terms apply to each warning",
    "identifier": "2.49.0.0.724.0.ES.20261020172954.645301PRP120201792517394",
    "onset_utc": 1792515600, "expires_utc": 1792526399, "message_type": "Alert", "status": "new",
    "level": "YELLOW", "level_original": "amarillo",
    "phenomenon": "rain", "phenomenon_original": "Aviso de lluvias de nivel amarillo",
    "event": "Aviso de lluvias de nivel amarillo", "issuer": "AEMET. Agencia Estatal de Meteorología",
    "texts": [{"language": "es-ES", "headline": "Aviso de lluvias de nivel amarillo. Ibiza y Formentera", "description": "Precipitación acumulada en una hora: 20 mm. ...", "instruction": "..."},
              {"language": "en-GB", "headline": "Moderate rain warning. Ibiza y Formentera", "description": "...", "instruction": "..."}],
    "area": {"description": "Ibiza y Formentera", "geocodes": [{"scheme": "AEMET-Meteoalerta zona", "value": "645301"}], "has_polygon": true, "localization": "polygon"},
    "derived": ["status", "level", "phenomenon"]
  }],
  "coverage": [{"source": "swic", "source_id": "es-aemet-es", "country": "ES", "status": "ok", "warnings_in_feed": 19, "warnings_not_matchable": 0}]
}
```

- **Un service qui ne répond pas n'est pas « rien en vigueur ».** Chaque service est sa propre ligne de `coverage`
  (`source: "swic"`, `source_id`) : `ok`, `stale` (sa dernière réponse, signalée) ou `unavailable`. Le même jour, le flux
  des Philippines n'a pas répondu à temps depuis le PC d'essai, et l'API a dit `unavailable` pour lui, jamais une liste
  vide.
- **Les vigilances qui ne nomment que des codes** (Philippines, Inde) sont listées par `country=` et comptées dans
  `coverage[].warnings_not_matchable` ; elles ne sont pas placées sur un point. Une vigilance avec un polygone ou un cercle
  est rattachée.
- **`level` et `phenomenon` sont dérivés** d'une couleur que l'émetteur écrit (`amarillo`, `Alerta Roja`...) ou de la
  gravité CAP (`Minor` ne donne aucun niveau), et des mots de l'événement en anglais, espagnol, portugais et français ;
  tout le reste donne `null`. `event`, `texts` dans chaque langue et `level_original` de l'émetteur restent tels qu'écrits.
- **Ce que ça coûte** : un service est interrogé toutes les 6 minutes au plus, avec des requêtes conditionnelles (`304`)
  quand le serveur donne un validateur, et chaque document CAP est lu une fois. Une journée simulée du planificateur
  (`tests/test_swic_sobriety.py`) : **2 010 requêtes et 10,6 Mo** pour les 7 services par défaut, **36 924 requêtes et
  51 Mo** pour `all` avec un point suivi dans chacun des 94 pays (le pire cas ; le nombre de clients n'ajoute rien). Un
  plafond de 50 000 requêtes par jour couvre l'ensemble. [`docs/data-sources.fr.md`](docs/data-sources.fr.md) donne le
  rythme et ses raisons.

### Un pays sans source dit pourquoi

Les frontières couvrent tous les pays (Natural Earth, 244), donc un point au Japon, en Australie ou en Chine trouve son pays. La réponse le nomme et
dit pourquoi rien n'y est lu, dans `uncovered` et dans `note`, avec un `reason_code` stable qu'un client peut traduire :

```
GET /v1/vigilances?lat=35.6762&lon=139.6503      Tokyo (abrégé)
{
  "countries": [], "vigilances": [], "coverage": [],
  "uncovered": [{"country": "JP", "name": "Japan", "covered": false, "reason_code": "law_restricts",
                 "reason": "Japanese law reserves the giving of warnings to the Japan Meteorological Agency (Meteorological Service Act, article 23): this instance reads none of its warnings."}],
  "note": "Japan (JP): Japanese law reserves ... The countries this instance reads: GET /v1/vigilances/countries."
}
GET /v1/vigilances/countries?uncovered=true      tous les pays, ceux qui ont une source inchangés
```

Les codes : `no_source` (aucun flux d'alertes officiel n'est lu pour le pays : aucun n'a été trouvé, ou rien de plus n'est connu), `licence_unverified`, `terms_restrict`,
`terms_contradictory`, `redistribution_forbidden`, `law_restricts` et `source_off`. **Une raison n'est écrite que si elle a été lue** : où, et ce qui
n'est pas vérifié, est dans [`SOURCES.md`](SOURCES.md) (en anglais), « Countries with no source ». Un point en mer, à plus de 25 km environ d'une côte,
n'est dans aucun pays et le dit. [ADR 0009](docs/decisions/0009-every-border-a-reason-per-country-and-the-admin-token.md).

### L'archive des vigilances officielles

Chaque vigilance qu'une source liste quand l'instance la lit est **archivée**, en vigueur ou non (une annulation, une vigilance
terminée), pour pouvoir relire les vigilances passées. L'archive garde la vigilance **telle que `GET /v1/vigilances` l'a servie** :
les mots de l'émetteur intacts dans chaque langue, `level` et `phenomenon` ceux de l'API (nommés dans `derived`), et quand
l'instance l'a vue la première et la dernière fois. Un élément par message et par zone : une vigilance revue reste le même élément,
une mise à jour de la source en est un nouveau. Elle n'envoie **aucune requête** aux sources.

```
GET /v1/vigilances/archive?country=ME&min_level=ORANGE          les vigilances orange et rouges du Monténégro vues par l'instance
GET /v1/vigilances/archive?area=FR813&since=1792400000           les vigilances de l'Hérault (code NUTS3) depuis une date
GET /v1/vigilances/archive?phenomenon=wind&source=dwd&limit=50   les vigilances vent du DWD, 50 à la fois (`offset` pour la suite)
GET /v1/vigilances/archive/stats?days=30                          ce que l'archive a reçu par jour, et ce qu'elle pèse sur le disque
```

Filtres : `country`, `area` (un code, `NUTS3:FR101` ou `FR101`, ou une partie du nom de la zone), `source` (`swic:<service>` pour un
service du registre de l'OMM), `phenomenon`, `level`, `min_level`, et `since` / `until` (secondes UTC : les vigilances dont la
période, du début à la plus tardive de la fin et de l'expiration, les recoupe). Les plus récemment vues d'abord. Un vrai élément,
archivé le 28/10/2026 (abrégé) :

```json
{
  "first_seen_utc": 1793220818, "last_seen_utc": 1793220818,
  "vigilance": {
    "id": "meteoalarm:cb8fa408-3c1c-4166-87d4-8bc4419bf9f3:0-0-1", "source": "meteoalarm", "country": "ME",
    "identifier": "2.49.0.1.499.0.1793173001904", "onset_utc": 1793170800, "expires_utc": 1793228340,
    "level": "ORANGE", "level_original": "Orange", "phenomenon": "wind", "phenomenon_original": "Wind",
    "issuer": "Zavod za hidrometeorologiju i seizmologiju",
    "texts": [{"language": "cnr", "headline": "Upozorenje na vjetar", "description": "Udari vjetra >17 m/s (>50km/h ili oko 8 Bofora)"},
              {"language": "en-GB", "headline": "Wind Warning", "description": "Wind gusts >17 m/s (>50km/h or about 8 Beauforts)"}],
    "area": {"description": "Adriatic coast", "geocodes": [{"scheme": "EMMA_ID", "value": "ME002"}]},
    "derived": ["status", "level", "phenomenon"]
  }
}
```

- **Une période sans vigilance n'est pas une période sans danger**, sauf si la source a été lue à ce moment-là : une instance ne lit
  une source que pour un pays dont elle a besoin (une zone surveillée, un point suivi, une demande récente). `reads` dit, par jour UTC,
  à quelles heures chaque source a été lue avec succès pour le pays demandé.
- **Une vigilance MeteoAlarm a ses mots quand l'instance avait lu son document CAP**, ce qu'elle ne fait que pour une vigilance
  qu'une réponse renvoie (40 nouveaux au plus par requête) : l'élément archivé est réécrit quand le document arrive, et garde ses mots
  une fois qu'il les a. Une vigilance terminée avant que quelqu'un demande son pays garde ses champs, sans ses mots.
- `last_seen_utc` est juste à dix minutes près. La forme d'une zone, quand la source la donne, est gardée une seule fois, quel que
  soit le nombre de vigilances qui la partagent.
- **Mesuré sur une vraie journée** (chaque pays servi demandé toutes les 10 minutes, 28-29 octobre 2026) : 1 308 nouvelles
  vigilances, 4,8 Mo sur le disque, environ 1,8 Go par an à ce rythme ([rapport](docs/measurements/vigilance-archive-2026-10.md)).
- **Combien de temps** : `VIGIE_ARCHIVE_KEEP_DAYS` (0, par défaut, garde tout) ; `keep_days` dans les réponses. `GET /v1/health`
  donne `vigilance_archive` (combien de vigilances, depuis quand, la dernière écriture ou erreur).

## Des événements au lieu de lignes

`GET /v1/events` regroupe ce que les autres routes listent une à une ([ADR 0012](docs/decisions/0012-events-and-impact.md), en anglais) :

- **Les vigilances officielles** d'un même pays, d'un même phénomène (celui de l'API ; le mot de la source quand il vaut `other` ou est
  inconnu) et d'un même niveau forment un événement quand leurs périodes se chevauchent et que leurs zones sont proches (chacune à moins
  de 300 km d'une autre). Les zones dont l'instance ne connaît pas la forme forment un événement à part, découpé par État pour les zones
  UGC du NWS, jamais un lieu deviné.
- **Les séismes** d'une même séquence (chacun à moins de 100 km et 6 heures d'un autre) forment un événement.
- **Un tsunami** des centres d'alerte forme un événement avec les messages officiels qui portent son code VTEC.
- **Toute autre catastrophe** (un cyclone, un volcan, une alerte GDACS) est un événement à elle seule. Les catastrophes que seul le NWS
  signale sont écartées quand les vigilances des États-Unis sont dans la réponse : ce sont les mêmes alertes.

```
GET /v1/events                         les catastrophes du monde et les vigilances de chaque pays servi par l'instance
GET /v1/events?country=CH              les vigilances et catastrophes d'un pays (404 pour un pays sans source)
GET /v1/events?compact=true            sans les vigilances et catastrophes elles-mêmes (leurs identifiants restent dans `alert_ids`)
GET /v1/events?lang=fr,en              les textes des vigilances dans ces langues seulement (un filtre, jamais une traduction)
GET /v1/events?min_impact=60           une vue monde de ce qui compte (voir l'impact plus bas)
GET /v1/events?families=wind,rain-flood  seulement ces familles de phénomènes
GET /v1/families                       les seize familles et ce que chacune contient
```

Le contrat. Un événement est **le nôtre** : `family`, `impact` et `impact_reasons`, `title`, `level`, `areas_count`, la période et `bbox`
sont calculés par Vigie et nommés dans `derived` ; `alerts` contient les vigilances exactement comme `GET /v1/vigilances` les sert, `hazards` les catastrophes comme
`GET /v1/geojson/hazards` les décrit, intactes. Le titre est en anglais et c'est le nôtre : un client écrit le sien dans sa langue à
partir de `phenomenon` (ou `category`), `country`, `areas_count` et `area_names` ; les mots de la source pour le phénomène sont dans
`phenomenon_words`, tels quels. L'impact le plus fort d'abord, puis le niveau le plus haut, puis le plus étendu. Deux vrais événements de la vue monde du 28/10/2026
à 21 h 15 UTC (abrégés) :

```json
{
  "events": [
    {
      "id": "warnings:f47b33705da9b6af", "kind": "warnings", "phenomenon": "cold", "category": null, "family": "cold",
      "impact": 23, "impact_reasons": ["official yellow warning", "13 areas"], "level": "YELLOW", "title": "Cold · Switzerland · 13 areas", "country": "CH", "areas_count": 13,
      "area_names": ["Vispertal - Nanztal", "Lötschental - Naters", "Val d'Hérens", "Turtmanntal", "Locarnese", "..."],
      "phenomenon_words": ["Low-temperature"], "start_utc": 1793228400, "end_utc": 1793257200,
      "bbox": [7.3399, 45.8198, 9.3, 46.4988], "sources": ["meteoalarm"],
      "alert_ids": ["meteoalarm:0345d287-62ca-4d59-8424-02388eb1d661:0-0-0", "..."],
      "alerts": [{"id": "meteoalarm:0345d287-62ca-4d59-8424-02388eb1d661:0-0-0", "source": "meteoalarm", "level": "YELLOW",
                  "level_original": "Yellow", "phenomenon": "cold", "phenomenon_original": "Low-temperature",
                  "area": {"description": "Vispertal - Nanztal"}, "...": "chaque champ de GET /v1/vigilances"}],
      "hazards": [], "attribution": "Source: EUMETNET – MeteoAlarm ...",
      "derived": ["family", "impact", "impact_reasons", "level", "title", "areas_count", "start_utc", "end_utc", "bbox"]
    },
    {
      "id": "earthquakes:9293c7eacac23a2f", "kind": "earthquakes", "phenomenon": null, "category": "EARTHQUAKE", "family": "earthquake",
      "impact": 35, "impact_reasons": ["earthquake of magnitude 5.5 (yellow)", "7 earthquakes in the sequence"], "level": "YELLOW",
      "title": "7 earthquakes · strongest: M 5.5 - Reykjanes Ridge", "country": null, "areas_count": null,
      "start_utc": 1793187469, "end_utc": 1793216732, "bbox": [-32.44, 58.056, -32.01, 58.95], "sources": ["USGS", "EMSC"],
      "alerts": [], "hazards": [{"id": "usgs_us7000ttnc", "title": "M 5.5 - Reykjanes Ridge", "value_primary": 5.5, "...": "..."}],
      "derived": ["family", "impact", "impact_reasons", "level", "title", "start_utc", "end_utc", "bbox"]
    }
  ],
  "counts": {"events": 95, "by_family": {"...": "..."}, "by_level": {"RED": 5, "ORANGE": 19, "YELLOW": 54, "GREEN": 16, "unknown": 1}},
  "coverage": ["... une ligne par source et par pays, comme dans GET /v1/vigilances ..."],
  "hazard_sources_answered": 7, "hazard_sources_total": 7
}
```

Ce soir-là, la vue monde tenait en 95 événements au lieu de 528 vigilances en vigueur et 46 catastrophes : les 13 zones suisses
« Low-temperature » font un événement, les 7 séismes de la dorsale de Reykjanes une séquence. `counts.by_level` compte le vert à part,
pour qu'un client le laisse hors de ses compteurs. `coverage` dit quelle source n'a pas répondu : ses vigilances manquent, ce qui n'est
pas « rien en vigueur ».

**Le score d'impact**, de 0 à 100, classe les événements ; c'est le nôtre, ni une probabilité ni un niveau officiel (la table et ses
raisons : [ADR 0012](docs/decisions/0012-events-and-impact.md)). Une vigilance officielle vaut 90 en rouge, 60 en orange, 20 en jaune, 0 en
vert (10 quand son niveau est inconnu), plus un point par doublement du nombre de zones, 9 au plus ; un message tsunami de 100 à 30 ; un
séisme 85, 60, 30 ou 5 selon la sévérité de l'API (PAGER, magnitude, drapeau tsunami), plus un par séisme de sa séquence, 5 au plus ; un
cyclone tropical 60 au moins ; un volcan 85 en alerte et 60 en vigilance ; une alerte GDACS 90 en rouge et 65 en orange.
**`min_impact=60` est la vue monde** : les vigilances officielles orange et rouges, GDACS orange et rouge, un séisme classé orange ou rouge,
chaque cyclone, un volcan en vigilance ou en alerte, chaque message tsunami. Le « ressenti » n'est pas lu par cette API : il ne compte pas.

**Les familles** (`family`, `GET /v1/families`, `families=`) : `wind`, `rain-flood`, `thunderstorm`, `snow-ice`, `heat`, `cold`, `fog`,
`fire`, `coastal`, `earthquake`, `volcano`, `cyclone`, `tsunami`, `air` (vide : aucune alerte de qualité de l'air n'est lue), `space`, et `other`.
Elles regroupent les phénomènes et catégories de l'API, chacun dans une seule famille ; les mots de la source restent dans chaque
vigilance.

**Ce que coûte une vue monde** : sans `country`, chaque pays servi est lu (39 flux MeteoAlarm, les services nationaux, les 7 services du
registre de l'OMM), par les mêmes caches que `GET /v1/vigilances?country=` : un flux est demandé au plus une fois par durée de cache
(180 s pour MeteoAlarm) quel que soit le nombre de clients, et 40 nouveaux documents CAP au plus par requête (`tests/test_events.py`). La
première vue monde après un moment calme attend le flux le plus lent (66 s sur le PC le 28/10/2026 ; 7 à 18 s ensuite) : la demander
depuis un serveur qui garde la réponse, pas depuis chaque navigateur.

## Conseils aux voyageurs

`GET /v1/travel` et `GET /v1/travel/{country}` relaient ce que des ministères conseillent à leurs ressortissants : le FCDO
(Royaume-Uni, GOV.UK), le Department of State (États-Unis), Affaires mondiales Canada et NederlandWereldwijd (Pays-Bas), chacun lu
dans son flux ouvert, en entier, toutes les heures ; Smartraveller (Australie) aussi, sur une instance qui l'active
(`VIGIE_ENABLE_SMARTRAVELLER`, désactivée par défaut : son serveur refuse les hébergeurs). Chaque niveau reste dans les mots du
ministère, son texte intact, avec la date de sa version (`published_utc`) et l'heure où Vigie l'a lu (`checked_utc`). L'Allemagne, la
France et l'Australie quand elle est désactivée sont listées avec la raison pour laquelle elles ne sont pas lues
(`ministries[].why_not_read`).

```
GET /v1/travel            tous les pays, le niveau de chaque ministère, et la comparaison
GET /v1/travel/UG         l'Ouganda : les textes, la comparaison et l'archive
```

- **Ce qui est à Vigie** est listé dans `derived` : le code du pays (chaque ministère nomme ses destinations à sa façon), l'indicateur
  `part` (un avis pour « Gaza » ou les « Açores » n'est pas celui du pays entier), et une **échelle commune** (`common_min`, `common_max` :
  de 1, précautions normales, à 4, éviter tout voyage) qui permet de comparer les ministères. Ce **n'est pas un niveau officiel**. Le FCDO
  n'a pas d'échelle numérotée : ses statuts donnent un intervalle (« pas de déconseil » vaut 1 à 2). Deux ministères sont **en
  désaccord** quand leurs intervalles ne peuvent pas se rejoindre.
- **Aucune forme n'est dessinée** : les zones qu'un ministère déconseille à l'intérieur d'un pays restent dans son texte.
- **L'archive** (`history`) commence le jour où l'instance lit les ministères pour la première fois : chaque nouvelle version d'un avis
  est gardée, la première marquée `first`. Le FCDO publie son propre historique des changements : il est dans `source_history`, tel quel.
- Les 226 pages du FCDO sont lues une fois, puis seulement celles qui changent ; tant que cette première lecture n'est pas finie (une ou
  deux minutes), le FCDO dit `loading`. Les tables, les coûts et les licences : [`docs/data-sources.fr.md`](docs/data-sources.fr.md) et
  [`SOURCES.md`](SOURCES.md).
- **Santé** : `GET /v1/travel/health` relaie les dernières publications de l'ECDC (Centre européen de prévention et de contrôle des
  maladies) sur les menaces de maladies transmissibles, chacune avec son titre, son résumé, sa date et son lien tels quels (CC BY 4.0),
  et les Travel Health Notices du CDC (Centers for Disease Control and Prevention), chacun avec son titre tel quel, son niveau propre
  (de 1 à 4, `level`, avec les mots du CDC dans `level_text` : son échelle, pas celle des ministères et pas comparable avec elle), sa
  date et son lien, **jamais son texte** : le CDC dit qu'une part du contenu de ses sites appartient à des tiers et qu'un avis ne dit
  pas laquelle ([`SOURCES.md`](SOURCES.md)). Aucun des deux flux ne nomme de pays : `countries` est **repéré par Vigie** d'après les
  noms du titre (pour l'ECDC, et du résumé ; dans `derived`), et un pays peut être nommé pour une autre raison qu'une menace sur
  place. `GET /v1/travel/{country}` porte les publications qui nomment le pays (`health`). L'OMS est listée avec la raison pour
  laquelle elle est en lien, pas lue.

## Tempêtes et tsunamis

`GET /v1/geojson/hazards` liste aussi les **cyclones tropicaux** du National Hurricane Center (NHC) et, hors de ses bassins, du Joint Typhoon Warning Center (JTWC, pas le centre régional de l'OMM ; [ADR 0077](docs/decisions/0077-tropical-cyclones-of-the-jtwc.md)) et les **messages de
tsunami** des U.S. Tsunami Warning Centers (le NTWC pour les États-Unis et le Canada, le PTWC pour le Pacifique et les
Caraïbes). Chacun est un **point**, comme tout autre danger (une tempête à sa position actuelle, un tsunami à
l'épicentre), avec les propriétés habituelles et `has_forecast`. La prévision est une autre route, pour qu'une carte ne la
demande que pour la tempête qu'un visiteur ouvre :

```
GET /v1/geojson/hazards/nhc_al092026/forecast             le cône, la trajectoire et les positions prévues d'une tempête
GET /v1/geojson/hazards/tsunami_pheb_26282000/forecast    l'épicentre et les heures d'arrivée d'un tsunami
GET /v1/vigilances?source=tsunami                         tous les messages de tsunami en cours, les mots du centre intacts
```

- **La prévision est une FeatureCollection** (RFC 7946) avec `source`, `issued_utc`, `advisory`, `advisory_url` et
  `attribution` ; chaque entité a `properties.kind` : `cone` (Polygon), `track` (LineString), `position` (Point avec
  `valid_utc`, `wind_kt`, `pressure_hpa`...) et `watch_warning` pour une tempête ; `epicentre` et `eta` (Point avec `eta_utc`)
  pour un tsunami. Un cône qui franchit la ligne de changement de date est coupé en deux, comme le demande la RFC 7946. Les
  coordonnées ont 3 décimales ; une pression que le NHC ne donne pas est `null`. L'avis 13A de l'ouragan Isaias pèse 22,7 ko.
  Un danger sans prévision reçoit une collection vide et une `reason` ; un identifiant inconnu donne un 404.
- **Un bulletin d'information n'est pas une alerte.** Les centres en publient beaucoup, qui disent qu'il n'y a pas de menace :
  ils ne sont jamais montrés. Une annulation, un essai, une classe de menace que les tables ne connaissent pas et le
  message « final » d'un événement n'en sont pas non plus.
- **Les niveaux sont les nôtres** (les mots sont ceux des centres) : une tempête selon son vent (34 nœuds jaune, 64 orange,
  96 rouge) ; un message de tsunami américain selon sa catégorie (veille jaune, avis orange, alerte rouge) ; un message de
  menace du PTWC selon sa classe de hauteur de vague (0,3-1 m jaune, 1-3 m ou une menace possible orange, plus de 3 m
  rouge). Les tables : [`docs/data-sources.fr.md`](docs/data-sources.fr.md).
- **Un événement, une fois.** GDACS signale les mêmes tempêtes et le NWS relaie les messages de tsunami américains : on sait
  qu'ils ne font qu'un par le nom et la saison de la tempête ou par le code VTEC du message, et la source qui observe
  l'événement donne le niveau.
- **Ce n'est pas une alerte officielle.** Le PTWC dit que ses messages de menace s'adressent aux autorités nationales, qui
  décident du niveau d'alerte de chaque pays. Un message de tsunami nomme ses côtes par un code de zone ou un pays, sans
  forme : il est listé par `country=US` ou `CA`, ou par `source=tsunami`, et jamais rapproché d'un point.
- **Peu de requêtes.** tsunami.gov et le NHC sont interrogés de façon conditionnelle : 960 et 240 requêtes par jour (toutes
  sauf la première en `304`, de quelques centaines d'octets), 230 ko et 116 ko un jour calme ; un message une fois, une
  archive une fois par avis. [ADR 0005](docs/decisions/0005-tsunamis-and-storms.md).

## Feux actifs

`GET /v1/fires` et `GET /v1/fires/grid` servent les feux actifs vus par les instruments VIIRS de NOAA-20 et NOAA-21 (le produit
quasi temps réel de [NASA FIRMS](https://www.earthdata.nasa.gov/data/tools/firms), pixels de 375 m). **Ils ne demandent aucune clé** :
l'instance lit les fichiers statiques que FIRMS publie. Une instance qui a désactivé la source (`VIGIE_ENABLE_FIRMS=0`, voir
« Configuration ») répond 404 et `GET /v1/health` liste la source dans `disabled_sources`. Les feux ne sont pas dans
`GET /v1/geojson/hazards`, qu'une carte charge en entier.

```
GET /v1/fires?bbox=28,-22,38,-12                          les détections d'une zone, les plus fortes d'abord (1 000 au plus)
GET /v1/fires?bbox=170,-25,-170,-10&hours=12&min_confidence=nominal   à cheval sur l'antiméridien, les 12 dernières heures
GET /v1/fires/grid?cell_deg=5                             le monde compté par cellule de 5 degrés
GET /v1/point?lat=-15.4&lon=28.3&fire_radius_km=50        fires_nearby : nombre, distance la plus proche, puissance maximale
```

- **Les champs sont ceux du fichier** : `acq_utc`, `satellite`, `instrument`, `confidence` (`low`, `nominal`, `high`), `frp_mw` (puissance
  radiative du feu), `bright_ti4_k`, `bright_ti5_k`, `scan_km`, `track_km`, `daynight`, `version`. Une valeur que le fichier ne donne pas est `null`.
- **Les limites** : `bbox` est `ouest,sud,est,nord` (un ouest plus grand que l'est passe l'antiméridien ; latitudes entre -90 et 90,
  `sud < nord`) ; `hours` jusqu'à la fenêtre des fichiers que l'instance lit (48 par défaut, `VIGIE_FIRMS_WINDOW_HOURS` ; au-delà, 422) ; `limit` 1 000 par défaut et 5 000 au plus (la grille : 5 000 et 20 000) ; `cell_deg` 0,25, 0,5, 1, 2, 5 ou
  10. Tout le reste est un 422. `metadata` dit combien de détections correspondaient et si la réponse a été coupée.
- **Une détection n'est pas une alerte.** C'est un pixel de satellite qui ressemble à un feu : l'absence de détection n'est pas
  l'absence de feu (un satellite passe quelques fois par jour, les nuages cachent le sol), et la NASA ne conseille pas ces données pour
  des décisions tactiques ni pour des conditions locales. Les données sont publiées environ 3 heures après l'observation ; les
  fichiers statiques ne contiennent que la version quasi temps réel, donc les détections ultra temps réel des États-Unis et du
  Canada (en quelques minutes) n'y sont pas. `fires_nearby` est nommé dans `derived` et ne relève jamais `local_alert_level`.
- **Le crédit** que demande la NASA (`attribution`) et son avertissement (`disclaimer`) sont dans chaque réponse.
- **Peu de requêtes, et un serveur qui se fige.** FIRMS écrit chaque fichier une fois par heure, et son serveur se fige par moments (14 %
  des vérifications envoyées depuis un PC n'ont pas eu de réponse en 40 secondes). L'instance vérifie un fichier au plus toutes les
  60 minutes (`VIGIE_FIRMS_REFRESH_MINUTES`), seulement quand quelqu'un demande (et une fois au démarrage), avec une requête qu'elle ferme
  après les en-têtes quand rien n'a changé, et ne lit que les octets ajoutés à un fichier qui a grandi (vérifiés contre son `ETag`). Une
  journée de 1 000 clients, c'est environ 86 requêtes et 56 Mo par simulation, sans clé et sans transaction (la première version : 60
  lectures, 2 160 transactions, 170 Mo). Une lecture qui ne reçoit aucun octet pendant 25 secondes échoue ; cette source est redemandée
  après 1, 2, 5, puis toutes les 10 minutes, et sa dernière lecture continue d'être servie, avec `stale` vrai. Une requête n'attend jamais
  FIRMS dès que quelque chose a été lu. [ADR 0007](docs/decisions/0007-active-fires-from-nasa-firms.md).
- **La clé est facultative, et jamais montrée.** Avec `VIGIE_FIRMS_MAP_KEY`, une source dont le fichier n'a pas pu être lu est lue par
  l'API de zone à la place. La clé est dans l'URL de ces requêtes : elle est masquée dans chaque erreur, dans `last_error` et dans les
  journaux. Gardez-la hors du dépôt et des commandes que vous partagez.

## Marées

`GET /v1/tides` et `GET /v1/tides/coast` calculent la marée **sur place**, à partir des constantes harmoniques du modèle de marée
océanique **FES2022b** (CNES, LEGOS, NOVELTIS, CLS, distribué par AVISO+ ; adapté, sous l'accord de licence AVISO) embarquées dans
`app/data` et, là où un marégraphe REFMAR validé couvre le point (`GET /v1/tides` seulement), des constantes de ce marégraphe (voir `app/data/README.md`). Aucune
source n'est appelée, aucun quota n'est consommé ([ADR 0015](docs/decisions/0015-tides-from-a-global-model.md),
[ADR 0105](docs/decisions/0105-tides-fes2022b-and-refmar-harmonics.md)).

```
GET /v1/tides?lat=43.48&lon=-1.56                          les deux prochains jours à Biarritz, toutes les 30 minutes
GET /v1/tides?lat=48.64&lon=-2.03&start=2026-11-03&days=3&interval_minutes=10
GET /v1/tides/coast?bbox=-6,43,3,51.5                      la marée maintenant le long des côtes d'une zone, pour une carte
```

- **Ce qui est calculé** : les hauteurs toutes les `interval_minutes` (10, 15, 30 ou 60) sur `days` jours (7 au plus) à partir de
  `start` (par défaut : maintenant, arrondi à l'heure), les pleines et basses mers avec le marnage de chaque marée, la marée maintenant
  (hauteur, montante ou descendante, prochaines pleine et basse mer) et un coefficient français **estimé** (100 fois le marnage de chaque
  marée à Brest divisé par 6,10 m : le nôtre, non officiel ; le coefficient officiel est celui du SHOM et n'est pas utilisé). Les heures
  sont en secondes UTC ; les hauteurs sont rapportées au **niveau moyen du modèle**, pas au zéro hydrographique d'un port.
- **Où** : un point reçoit la marée des cellules du modèle autour de lui (1/30 de degré), la plus proche à moins de 30 km, entre 80° S et 80° N ;
  ailleurs, une 404.
- **Ce qu'elle vaut, mesuré** ([rapport](docs/measurements/tides-2026-10.md)) : sur les côtes de France, contre les marégraphes REFMAR,
  9 ports sur 10 passent le critère fixé avant la mesure (pleines et basses mers à 3 à 18 minutes près, Le Havre 23) ; aux États-Unis,
  contre NOAA, 5 sur 10 : au fond d'un port, d'une baie ou d'un bras de mer, le modèle donne la marée plus précoce de la côte ouverte
  (New York 67 minutes, Pensacola plus de deux heures), et dans le Puget Sound il se trompe. Chaque réponse le dit (`limits`).
  **Pas pour la navigation.**
- **La prédiction officielle, sur demande** (`?prediction=official`, [ADR 0073](docs/decisions/0073-official-tide-predictions-where-open.md)) : sur la côte de Norvège (au nord de 66° N
  aussi), la prédiction de Kartverket pour la zone de marée du point ; à moins de 10 km d'une station harmonique de NOAA CO-OPS, sa
  prédiction à cette station. Les hauteurs, les pleines et basses mers et le niveau moyen sont ceux du service, tels qu'il les a
  publiés (une hauteur entre deux des siennes est interpolée, et c'est dit) ; `prediction` dit quel service a répondu, ou pourquoi
  c'est le modèle. Deux requêtes par jour pour un lieu, quel que soit le nombre de clients. Sans `prediction`, le modèle répond,
  comme avant.

## Surf

`GET /v1/surf/spots` liste les 51 spots de `app/data/surf-spots.json`, construits une fois à partir d'OpenStreetMap par
`tools/build_spots.py` (**ODbL 1.0**, « © OpenStreetMap contributors », `app/data/surf-spots.NOTICE.md`). `GET /v1/surf/spots/{id}?days=3`
(1 à 7) donne la prévision de l'un d'eux, heure par heure.

```
GET /v1/surf/spots                                         les spots, avec la direction vers laquelle chaque plage regarde
GET /v1/surf/spots/soorts-hossegor-plage-sud-point-d-or    les trois prochains jours à Hossegor
GET /v1/surf/overview                                      tous les spots maintenant, et leur meilleur créneau des trois jours
```

- **Tel que les sources le donnent** : l'état de la mer, la houle principale et secondaire (hauteur, période, direction) et la mer du
  vent du modèle MFWAM de Météo-France (Copernicus Marine, par Open-Meteo Marine), le vent et ses rafales (Open-Meteo), le lever et le
  coucher du soleil.
- **Calculé par Vigie** (`derived`) : la direction vers laquelle la plage regarde (d'après le trait de côte d'OpenStreetMap), l'angle de
  la houle avec elle et sa puissance, le vent par rapport à la côte (de terre, de mer, parallèle), la marée au spot (FES2022b, comme
  `GET /v1/tides`), et **une note à nous**, 2 points au plus par critère, chaque seuil dans `rules` et chaque critère montré avec sa
  valeur. Le **meilleur créneau** est l'heure de jour des 72 prochaines qui a la meilleure part des points.
- **Inconnu, donc `null`** : le fond d'un spot (sable, récif), la marée et la houle qui lui conviennent le mieux. Aucune source ouverte
  ne les donne et rien n'est deviné ; la marée ne compte pas dans la note tant que la meilleure marée d'un spot n'est pas donnée avec
  une source.
- **Appels** : deux requêtes par spot, gardées 3 heures (houle) et 1 heure (vent) : 34 par jour et par spot au plus, quel que soit le
  nombre de clients.
- **Hauteur de la mer, corrigée sur demande** (`?correct=true`, [ADR 0023](docs/decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md)) : le modèle lit environ 10 % sous les bouées de houle CANDHIS ([mesure](docs/measurements/surf-error-2026-11.md)). Aux huit spots dont le facteur a tenu le critère écrit avant la mesure, la hauteur de la mer entière (`hours[].waves.height_m`) est multipliée par lui, la valeur du modèle reste dans `waves_model_height_m`, et `correction` dit ce qui a été fait ou pourquoi non. Rien d'autre ne change (la houle, la note, le meilleur créneau, la vue d'ensemble et les verdicts d'activité sont ceux du modèle). Le facteur rapproche la prévision d'une bouée qui peut être à 25 km du spot. Désactivé par défaut.

**Pas pour la sécurité ni pour la navigation** : regarder la mer sur place, les drapeaux et les sauveteurs avant d'y aller.

## Lieux du littoral

`GET /v1/sea/places` liste les ports, cales de mise à l'eau, mouillages, sites de plongée et sites de baignade contrôlés du littoral français
(environ 4 000 lieux, France métropolitaine avec la Corse, chacun à moins de 2 km du trait de côte d'OpenStreetMap ; les sites de baignade
des cinq départements d'outre-mer aussi), d'après
`app/data/sea-places.json.gz`, construit une fois par `tools/build_places.py` à partir d'OpenStreetMap (**ODbL 1.0**), des ports du Sandre et
de la qualité sanitaire des sites de baignade (tous deux sous Licence Ouverte) (`app/data/sea-places.NOTICE.md`,
[ADR 0021](docs/decisions/0021-sea-places-catalogue-from-open-data.md)). Aucune source n'est interrogée quand vous demandez.
**Un catalogue, pas une prévision** : il dit où sont les lieux, pas s'ils sont utilisables ni si l'eau est saine aujourd'hui.

```
GET /v1/sea/places?near_lat=44.66&near_lon=-1.17&radius_km=10&limit=5   les lieux les plus proches d'Arcachon, du plus proche au plus loin, avec la distance
GET /v1/sea/places?type=slipway&type=port&bbox=-2,47,-1,48            les cales et les ports d'un cadre (ouest,sud,est,nord)
GET /v1/sea/places?q=joinville                                          par un mot du nom, de la localité voisine ou de la commune
GET /v1/sea/places/{id}                                                 un lieu
GET /v1/sea/communes?min_bathing=3                                      les communes qui ont au moins trois sites de baignade
GET /v1/sea/communes/{commune_id}                                       une commune (soorts-hossegor-40304) : ses sites de baignade et ses ports
```

## Plages et domaines skiables

`GET /v1/beaches` liste les plages nommées de France, outre-mer compris (environ 3 600, chacune au bord de la mer ou d'un lac ou
d'une rivière), et `GET /v1/ski/areas` les domaines skiables nommés (environ 250), chacun avec ses remontées mécaniques et les
points le plus bas et le plus haut qu'elles atteignent. Les deux lisent des fichiers construits une fois par `tools/build_beaches_ski_areas.py`
à partir de la BD TOPO de l'IGN (**Licence Ouverte 2.0**) et d'OpenStreetMap (**ODbL 1.0**) (`app/data/beaches.NOTICE.md`,
`app/data/ski-areas.NOTICE.md`, [ADR 0049](docs/decisions/0049-beaches-and-ski-areas-of-france.md)). Aucune source n'est interrogée quand vous demandez. **Un catalogue, pas une
prévision** : ni la surveillance d'une plage ni l'ouverture d'un domaine ne sont données.

Ils listent aussi ceux de seize autres pays, la Belgique, le Luxembourg, la Suisse, l'Autriche, l'Italie, l'Espagne, Andorre, le
Canada, l'Allemagne, le Portugal, la Grèce, la Croatie, les Pays-Bas, le Royaume-Uni, la Norvège et les États-Unis (environ 21 000 plages
et 2 100 domaines, chacun avec son `country`), d'après OpenStreetMap seul, avec l'altitude des gares tirée du Copernicus DEM GLO-90
(`tools/build_beaches_ski_areas_abroad.py`, `app/data/beaches-abroad.NOTICE.md`, `app/data/ski-areas-abroad.NOTICE.md`,
[ADR 0067](docs/decisions/0067-beaches-and-ski-areas-outside-france.md) (en anglais)).

```
GET /v1/beaches?near_lat=14.44&near_lon=-60.88&radius_km=5         les plages autour de Sainte-Anne (Martinique), de la plus proche à la plus loin
GET /v1/beaches?bbox=-1.6,46.0,-1.0,46.4&water=sea                les plages de mer d'un cadre (ouest,sud,est,nord)
GET /v1/ski/areas?near_lat=45.30&near_lon=6.58                    les domaines à moins de 30 km, du bord le plus proche (0 dedans)
GET /v1/ski/areas?q=chamonix                                       par un mot du nom
GET /v1/ski/areas?near_lat=46.02&near_lon=7.75                    Zermatt (Suisse) : la même réponse hors de France
```

## Activités

`GET /v1/activities/{id}` répond, pour un spot de surf, à la question que la page de surf laisse ouverte : **faut-il y aller ?** Pour le
surf, le kite, l'aile ou la planche à voile, le bateau et la pêche à pied, chaque heure à partir de maintenant reçoit un verdict, `good`,
`possible` ou `poor` (`null` quand on en sait trop peu), avec les critères qui le fondent.

```
GET /v1/activities/soorts-hossegor-plage-sud-point-d-or                                       les deux prochains jours à Hossegor
GET /v1/activities/soorts-hossegor-plage-sud-point-d-or?days=1&wind_min_kn=15&wind_max_kn=30  pour un kite qui veut 15 à 30 nœuds
```

- **Chaque verdict est une règle à nous**, écrite dans `rules` avec ses seuils, à partir de la houle et du vent de la prévision de surf,
  de la marée calculée par Vigie et des vigilances côtières officielles. Seuls l'échelle de Beaufort, les couleurs d'une vigilance et le
  conseil de la SNSM sur le coefficient viennent d'une source officielle. Elle ne connaît ni la plage ni la personne : la plage de vent du
  kite est celle qu'on demande (12 à 25 nœuds par défaut).
- **La journée** : `verdict` est le meilleur des heures de jour des 24 prochaines heures, `best_slot` la plus longue suite d'heures de jour
  consécutives à ce verdict (aucune s'il est `poor`), `detail` les critères de sa première heure.
- **La pêche à pied** est jugée dans les deux heures avant une basse mer, avec le coefficient **estimé** par Vigie (pas celui du SHOM) ;
  100 et plus donne `possible` au mieux, car la SNSM signale un danger.
- **Vigilances** : une vigilance côtière officielle rouge (en France, vagues-submersion) met tout à `poor` ; une orange garde le bateau et
  la pêche à pied à `possible` au mieux. Quand les vigilances n'ont pas pu être lues, `vigilance.status` vaut `unknown` et rien n'est
  plafonné.
- **Appels** : aucun de plus que la page de surf (les mêmes réponses de houle et de vent) ; la marée est calculée et les vigilances sont
  celles du cache. [ADR 0016](docs/decisions/0016-activity-verdicts-from-rules-of-ours.md).
- **Tous les spots en une requête** : `GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` donne le titre des quatre activités de tous
  les spots (verdict, pourquoi il n'est pas `good`, meilleur créneau, verdict de l'heure en cours), le niveau le plus haut de vigilance
  côtière officielle (`coastal_level`) et si les vigilances ont pu être lues (`warnings`), pour une liste ou un classement. Mêmes règles et
  même code que la route d'un spot ; un spot pour lequel le modèle de vagues n'a rien donné est laissé de côté.

**Pas pour la sécurité ni pour la navigation** : regarder la mer sur place, les drapeaux et les sauveteurs, lire les annuaires de marées et
les vigilances officielles.

## Lieux proches d'un danger, et points surveillés

Un séisme, un événement volcanique ou un incendie dit de quoi il est proche. Chaque danger de `/v1/geojson/hazards` (et de `/v1/history`, et de
`/v1/snapshot` et `/v1/point` avec `compact=false`) porte `near_places`, du plus proche au plus lointain, et le nomme dans `derived` :

```json
"near_places": [
  {"name": "Azuero Fault Zone", "kind": "fault", "distance_km": 4.3, "sources": ["GEM"]}
],
"derived": ["near_places"]
```

Séisme M 7,7 du Panama, 9 octobre 2026, USGS `us6000u18k` : la distance à la trace de surface cartographiée, vérifiée par un second calcul
(Vincenty sur l'ellipsoïde, jusqu'à la trace d'origine : 4,19 km).

- **C'est calculé par Vigie**, pas rapporté par une source, et cela **ne change jamais un `severity`**. Affichez-le comme « calculé par Vigie ».
  `[]` veut dire que rien n'est proche ; `null` que ce n'a pas été calculé (un danger comparé à rien, comme une tempête ou une inondation ; le fichier des
  failles est illisible ; une alerte simulée ; ou le profil compact de `/v1/snapshot` et `/v1/point`, qui reste sous 16 Kio, donc les dangers poussés sur
  `/v1/stream`).
- **Trois ensembles de lieux de référence.** Les failles actives qui ont un nom, de la base GEM Global Active Faults Database (séismes et événements
  volcaniques, à 70 km de profondeur au plus, à moins de 10 km) ; les volcans que les sources de dangers rapportent elles-mêmes (un séisme à moins
  de 20 km de l'un d'eux) ; et les feux actifs détectés par NASA FIRMS sur les dernières 24 heures (un incendie à moins de 50 km, quand FIRMS est
  activé et a une lecture récente ; son crédit entre dans `attribution` et la réponse porte l'avertissement `disclaimer` de la NASA). **Aucune liste des volcans du monde n'est embarquée** (celle du Smithsonian a une licence floue) : l'Etna n'est nommé que tant
  que GDACS ou l'USGS le signalent.
- **Les points que vous surveillez ne sont jamais dans `near_places`.** Les dangers sont partagés avec tous les clients, un site public compris, et un point
  surveillé est personnel (un domicile, par exemple) : son nom fuirait, et quiconque pourrait écrire un point ferait apparaître n'importe quel texte dans les
  dangers de tout le monde. Un point surveillé est listé par `/v1/watched-points` et son statut, et nulle part ailleurs.
- **Les rayons sont des réglages, pas des faits publiés par une source** (`VIGIE_NEAR_*` plus bas).
- **Une faille n'est nommée que si la base la nomme.** Plus de la moitié de ses traces n'ont pas de nom, et ce sont celles de la Méditerranée et de l'Asie :
  la faille nord-anatolienne n'est pas nommée dans le fichier. La mention est la distance à la *trace de surface cartographiée*, pas l'affirmation que le séisme
  a eu lieu sur cette faille.
- **Les failles sont sous CC BY-SA 4.0** (Styron et Pagani, 2020), dans un fichier à part avec sa notice : [`app/data/README.md`](app/data/README.md),
  [`SOURCES.md`](SOURCES.md). Le crédit est dans `attribution` du danger qui en nomme une.

```
POST /v1/watched-points   {"name": "Etna", "kind": "volcano", "lat": 37.751, "lon": 14.994, "radius_km": 30}
GET  /v1/watched-points/status?days=7
```

`status` liste, pour chaque point, les événements dans son rayon sur les derniers jours (un séisme à l'heure où il a eu lieu, tout autre danger à la dernière
fois que l'API l'a vu actif) et un `state` : `events` ; `quiet` (rien ne s'est passé, **et chaque source de dangers a répondu et a été lue sans trou depuis
`quiet_since_utc`**) ; ou `unknown`, avec `unreachable_sources`. L'API ne sait que ce qu'elle a vu : une instance démarrée il y a une heure le dit
(`window_covered: false`) au lieu de « rien depuis une semaine ».

Comme `/v1/zones`, les routes des points surveillés n'ont aucune authentification, et la liste et le statut sont lisibles par quiconque atteint l'API : ne
surveillez pas votre domicile sur une instance que d'autres peuvent lire. **`POST` et `DELETE` sont désactivés sauf `VIGIE_ENABLE_WATCHED_POINTS_WRITE=1`**
(403 avec un message sinon ; les lectures marchent toujours), et sur une instance publique ils doivent être bloqués par un proxy inverse, comme `/v1/zones`
et `/v1/simulate`. Détails, chiffres et ce qui n'est pas vérifié : [`docs/data-sources.fr.md`](docs/data-sources.fr.md) et
[ADR 0008](docs/decisions/0008-sensitive-points.md) (en anglais).

## Home Assistant

`custom_components/vigie` est une intégration Home Assistant qui relie Home Assistant à une instance de l'API Vigie
(l'instance publique `https://vigie.auxfilsdesidees.fr` est pré-remplie, ou votre propre instance) : sans clé d'API,
sans compte et sans YAML. **Il n'y a pas de serveur à installer** : l'API que lit l'intégration tourne déjà sur l'instance publique.

[![Ouvrir Vigie dans le Marketplace, ou dans HACS avant Home Assistant 2026.11](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration)
[![Une fois installée, ajouter l'intégration Vigie](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vigie)

Le premier bouton ajoute Vigie à votre Home Assistant ; le second, une fois l'intégration installée, ouvre son formulaire.

| Accueil : jauges, pluie 5 min, 70 h et 14 jours | Mer : vagues, marée et créneaux d'activités | Montagne : neige au sol, haut/bas et avalanches |
| :---: | :---: | :---: |
| <img src="docs/images/ha-card-home-fr.png" alt="Carte Vigie pour Home Assistant, page Accueil : horloge, météo, jauges vent, pression, humidité et air, arc solaire, pluie dans l'heure, frises 70 h et 14 jours" width="260"> | <img src="docs/images/ha-card-sea-fr.png" alt="Carte Vigie pour Home Assistant, page Mer : vagues, houle, vent, baïnes, qualité de l'eau, créneaux surf, kite, bateau, pêche à pied et courbe de marée 24 h" width="260"> | <img src="docs/images/ha-card-mountain-fr.png" alt="Carte Vigie pour Home Assistant, page Montagne : isotherme 0°, neige fraîche, neige au sol du pied au sommet, bulletin d'avalanches et courbe 24 h haut/bas" width="260"> |

Ce que l'intégration fournit pour chaque lieu surveillé (une entrée par lieu) :

- **Vigilances officielles et automatisations** : un capteur de niveau maximal (`none`, `yellow`, `orange`, `red`, selon
  la règle « inconnu n'est pas aucune »), un capteur binaire *vigilance active*, une entité événement (`new`,
  `upgraded`, `ended`) pour déclencher des automatisations, ainsi que des capteurs au format de l'intégration
  Météo-France pour les cartes existantes ([ADR 0046](docs/decisions/0046-home-assistant-meteo-france-format-sensors.md), en anglais).
- **Séismes proches** : un capteur du séisme le plus fort et une entité événement `new_earthquake` (USGS et EMSC),
  séparés des vigilances météo officielles.
- **Météo du lieu** (activée par défaut, désactivable) : une entité `weather` et cinq capteurs — pluie dans l'heure
  (pas de 5 minutes PIAF en France métropolitaine), prochaine pluie, rafale la plus forte des prochaines heures, prochaine pleine mer et
  écart du jour à la normale du mois ([ADR 0042](docs/decisions/0042-home-assistant-weather-of-the-place-and-card.md), en anglais).
- **Carte de tableau de bord embarquée (`vigie-card`)** : livrée avec l'intégration et chargée automatiquement sans
  ressource manuelle à ajouter ([ADR 0044](docs/decisions/0044-home-assistant-card-as-a-dashboard-resource.md), en anglais).
  Elle répartit les données du lieu sur des pages navigables (*Accueil*, *Journée*, *Alertes*, *Lieu*, *Mer*, *Carte*,
  *Montagne*, *Normal ?*). Démo interactive dans le navigateur : **[axellum.github.io/vigie-api](https://axellum.github.io/vigie-api/)**.

**Installation en cinq étapes** (Marketplace Home Assistant 2026.11+, HACS ou manuelle) :
**[Installer Vigie dans Home Assistant](docs/install-home-assistant.fr.md)** (avec captures). Documentation complète
(options, entités, exemples d'automatisations, configuration de la carte et limites) :
[`docs/home-assistant.fr.md`](docs/home-assistant.fr.md). Elle est fournie telle quelle, comme le reste du projet, et
n'est pas non plus un service d'alerte officiel.

## Lancer

Python 3.12 ou plus récent (la CI couvre 3.12 et 3.13).

```
git clone https://github.com/Axellum/vigie-api && cd vigie-api
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt     (Windows)
.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log --log-level warning
```

(Linux, macOS : `.venv/bin/python` à la place de `.venv\Scripts\python`)

`--no-access-log --log-level warning`, comme dans l'image : uvicorn n'écrit aucune ligne par requête, ni pour un WebSocket qui
s'ouvre, donc les positions demandées ne restent dans aucun journal ; les avertissements et les erreurs sont toujours écrits.

Sous Windows, `scripts\run.ps1` fait tout cela (voir plus bas). Ouvrez ensuite
`http://localhost:8080/dashboard` ou `http://localhost:8080/v1/embedded/frame`.

### Avec Docker

```
docker build -t vigie-api .
docker run --rm -p 8080:8080 -v vigie-data:/data -e VIGIE_CONTACT=vous@example.org vigie-api
```

L'image (`python:3.13-slim`, construite pour linux/amd64 par la CI) tourne sous un utilisateur non
administrateur, garde sa base dans le volume `/data` et a un contrôle de santé sur `/v1/health/live`. RainViewer
est désactivé dans l'image ; ajoutez `-e VIGIE_ENABLE_RAINVIEWER=1` pour une instance personnelle. NASA FIRMS
(les feux actifs) est activé, aussi dans l'image : il télécharge environ 56 Mo par jour quand quelqu'un demande les routes
des feux, et `-e VIGIE_ENABLE_FIRMS=0` le désactive. Le
workflow de publication pousse `ghcr.io/axellum/vigie-api` quand une étiquette de version (`v*`) est créée.

### Configuration

Tous les réglages sont des variables d'environnement facultatives.

| Variable | Valeur par défaut | Rôle |
| --- | --- | --- |
| `VIGIE_DB_PATH` | `vigie.db` à la racine du dépôt (ignoré par git) ; `/data/vigie.db` dans l'image Docker | Fichier SQLite (zones surveillées, historique, dernier instantané). |
| `VIGIE_SCHEDULER` | `0` | `1` démarre le planificateur en arrière-plan (rafraîchissement toutes les 90 s, envoi par WebSocket). |
| `VIGIE_ARCHIVE_KEEP_DAYS` | `0` | Combien de jours une vigilance archivée est gardée après que l'instance l'a vue pour la dernière fois (`GET /v1/vigilances/archive`) ; `0` garde tout. Les plus anciennes, les formes qu'aucune vigilance n'utilise plus et les lectures plus anciennes sont effacées une fois par jour. |
| `VIGIE_PROVIDER_HISTORY_KEEP_DAYS` | `400` | Nombre de jours gardés de l'historique horaire de chaque source (`GET /v1/providers/{provider_id}/history`, `GET /v1/providers/month`, ADR 0069) ; `0` garde tout. Les heures plus anciennes sont effacées une fois par jour. |
| `VIGIE_PREALERT_TR_KEEP_DAYS` | `120` | Combien de jours d'exécutions de la préalerte non officielle pour la Turquie sont gardés (table `prealert_tr_levels`, seulement avec `VIGIE_PREALERT_TR=1`) ; `0` garde tout. Les exécutions plus anciennes sont effacées quand une nouvelle est stockée. |
| `VIGIE_FORECAST_ARCHIVE_KEEP_DAYS` | `90` | Combien de jours une prévision de surf archivée (les valeurs prévues d'un spot, avec l'instant de leur émission ; aucune requête de plus) est gardée ; `0` garde tout. Environ 6 500 lignes par jour pour les 51 spots. |
| `VIGIE_TIDE_CORRECTION` | `off` | `on` fait corriger par `GET /v1/tides` la marée modélisée avec le marégraphe REFMAR le plus proche, sauf si la requête dit `correct=false` (par défaut seul `correct=true` le fait, et REFMAR n'est interrogé que dans ce cas). Voir l'[ADR 0017](docs/decisions/0017-tide-corrected-by-the-nearest-gauge.md). |
| `VIGIE_SURF_CORRECTION` | `off` | `on` fait multiplier par `GET /v1/surf/spots/{id}` la hauteur de la mer entière par le facteur trouvé contre une bouée de houle, aux huit spots qui en ont un, sauf si la requête dit `correct=false` (par défaut seul `correct=true` le fait). Cette route seulement : la vue d'ensemble et les verdicts d'activité ne s'en servent jamais. Voir l'[ADR 0023](docs/decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md). |
| `VIGIE_ENABLE_SIMULATION` | `0` | `1` active `POST /v1/simulate` (et les boutons du tableau de bord). La route n'a pas d'authentification et écrit les alertes simulées dans l'historique des dangers : ne l'activez que sur une instance que seuls des clients de confiance peuvent atteindre. |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | `0` | `1` active `POST` et `DELETE` de `/v1/watched-points` (403 sinon ; les lectures marchent toujours). Les routes n'ont pas d'authentification et un point surveillé est personnel : ne l'activez que sur une instance que seuls des clients de confiance peuvent atteindre, et bloquez ces deux routes dans le proxy inverse d'une instance publique. |
| `VIGIE_CLIENT_COUNT` | `0` | `1` compte, chaque jour, combien de clients différents lisent `/v1` (pas `/v1/health`), sous le premier mot de leur `User-Agent` (`HomeAssistant`, `okhttp`...). Les adresses restent en mémoire seulement, sous une clé tirée pour le jour et oubliée à minuit ; la base reçoit un compte par jour et par famille (table `client_usage`), ni adresse, ni en-tête, ni chemin. Lecture : `python -m app.client_usage` (dans le conteneur : `podman exec vigie-api python -m app.client_usage`). Un compte d'adresses est un ordre de grandeur, pas un nombre de personnes ([ADR 0085](docs/decisions/0085-anonymous-count-of-the-clients-by-day.md)). Il lit l'adresse dans `X-Forwarded-For` : à n'activer que derrière un proxy qui la pose. |
| `VIGIE_STREAM_MAX_CONNECTIONS` | `500` | Le plus de connexions à `WS /v1/stream` ouvertes à la fois sur l'instance ; la suivante reçoit 503 avec `Retry-After`. `0` donne la valeur par défaut : le flux a toujours une borne. |
| `VIGIE_ENABLE_RAINVIEWER` | `1` ; `0` dans l'image Docker | `0` cesse d'interroger RainViewer (les champs radar de `/v1/point` restent inconnus). Son API gratuite est réservée à un usage personnel et pédagogique : mettez `0` sur une instance qui sert d'autres personnes. |
| `VIGIE_ENABLE_EMSC_REGIONAL` | `1` | `0` arrête la seconde requête d'EMSC, les séismes de magnitude 3 et plus des dernières 24 heures autour de la Méditerranée (latitude 27 à 52, longitude -12 à 46 ; [ADR 0076](docs/decisions/0076-felt-earthquakes-around-the-mediterranean.md)) : la carte, les listes et `GET /v1/earthquakes?min_magnitude=3` ne montrent alors que les séismes de 4,5 et plus. Au plus 288 requêtes et environ 0,8 Mo par jour. |
| `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` | `3.0` | La plus petite magnitude de cette requête, de `2.0` à `4.5` (une autre valeur est ignorée). Un seuil plus bas liste plus d'événements : la requête garde les 200 plus récents. |
| `VIGIE_ENABLE_METSERVICE` | `1` (aussi dans l'image Docker) | `0` cesse d'interroger MetService (Nouvelle-Zélande) : une position là-bas n'a alors aucune source, et la réponse dit que la source est désactivée. Son flux indique CC BY 4.0 mais les conditions du site auxquelles il renvoie n'autorisent qu'un usage personnel et interdisent la rediffusion, et on n'a pas vérifié laquelle prévaut : mettez `0` sur une instance qui sert d'autres personnes, sauf accord de MetService. |
| `VIGIE_ENABLE_SMARTRAVELLER` | `0` (aussi dans l'image Docker) | `1` interroge de nouveau Smartraveller (Australie). Désactivée par défaut depuis le 2026-11-22 : la protection de son serveur ne répond ni au client TLS de l'image ni aux adresses des hébergeurs, si bien que chaque lecture expirait ou était refusée. Désactivée, l'Australie est listée avec la raison pour laquelle elle n'est pas lue (`ministries[].why_not_read` de `GET /v1/travel`) et la source figure dans `disabled_sources` de `GET /v1/health`. |
| `VIGIE_ADMIN_TOKEN` | aucun | Quand il est défini, toute requête qui n'est pas une lecture (`POST`, `PUT`, `PATCH`, `DELETE`) doit porter `Authorization: Bearer <jeton>`, sinon la réponse est 401 ; les lectures n'en ont jamais besoin. Non défini ou vide : rien ne change (le réseau est de confiance). Il s'ajoute aux deux interrupteurs ci-dessus : une route désactivée reste en 403. Comparé en temps constant ; il n'apparaît dans aucun journal ni aucune réponse (`GET /v1/health` dit seulement `admin_token_set`). Un secret partagé dans un en-tête : mettez TLS devant toute instance qui n'est pas sur un réseau de confiance. |
| `VIGIE_CONTACT` | aucune | Adresse e-mail ou URL ajoutée au `User-Agent` envoyé aux sources. MET Norway et NOAA exigent un contact identifiable : renseignez-la. |
| `VIGIE_CAP_SENDER` | `vigie-api` | `sender` des alertes CAP. |
| `VIGIE_GRID_FORECAST_DEG` | `0.05` | Grille (en degrés, environ 5 km) sur laquelle la position est arrondie avant d'interroger la prévision Open-Meteo et MET Norway. |
| `VIGIE_GRID_AIR_QUALITY_DEG` | `0.1` | Idem pour Open-Meteo Air Quality (environ 11 km). |
| `VIGIE_GRID_FLOOD_DEG` | `0.1` | Idem pour Open-Meteo Flood (GloFAS). |
| `VIGIE_GRID_MARINE_DEG` | `0.1` | Idem pour Open-Meteo Marine. |
| `VIGIE_GRID_RAIN_NOWCAST_DEG` | `0.01` | Idem pour la pluie dans l'heure PIAF de Météo-France lue par la passerelle vigie-meteo : environ 1 km, la maille de PIAF, pour ne pas manquer une averse plus petite que la grille des prévisions. |
| `VIGIE_GRID_ELEVATION_M` | `50` | Pas d'altitude (en mètres, de 1 à 1000) auquel `GET /v1/point?elevation=` est arrondi avant d'interroger les sources météo et de construire les clés de cache. |
| `VIGIE_EMMA_GEOMETRIES` | aucune | Chemin d'un GeoJSON compressé des formes MeteoAlarm `EMMA_ID` que vous avez fabriqué vous-même (`python tools/build_geometries.py --emma` ; par défaut `app/data/local/emma_id.geojson.gz` est lu s'il existe). Il permet de rattacher à un point les vigilances qui ne nomment leur zone que par des codes `EMMA_ID`. Non incluses dans le dépôt : voir [`SOURCES.md`](SOURCES.md). |
| `VIGIE_WMO_SOURCES` | `verified` | Quels services nationaux du registre de l'OMM sont lus pour les pays qui n'ont pas de source propre : `verified` (seulement ceux dont les conditions propres ont été lues et permettent de les relayer), `all` (tous ceux qui ne sont pas exclus, pour une instance que son propriétaire est seul à utiliser) ou `off`. Une valeur inconnue vaut `verified`. Voir « Plus de pays, par le registre de l'OMM ». |
| `VIGIE_NEAR_FAULT_KM` | `10` | Un séisme ou un événement volcanique à moins de cette distance (km) de la trace cartographiée d'une faille active nommée en est proche (0,1 à 100). Un réglage, pas un fait publié. |
| `VIGIE_NEAR_FAULT_MAX_DEPTH_KM` | `70` | Un séisme plus profond (km) n'est pas comparé aux failles (1 à 1000). |
| `VIGIE_NEAR_VOLCANO_KM` | `20` | Un séisme à moins de cette distance (km) d'un volcan qu'une source de dangers signale en est proche (0,1 à 500). |
| `VIGIE_NEAR_FIRE_KM` | `50` | Un incendie à moins de cette distance (km) d'une détection NASA FIRMS des dernières 24 heures est proche d'un feu actif (0,1 à 500). |
| `VIGIE_NEAR_MAX_PLACES` | `5` | Au plus ce nombre de lieux sous un danger, du plus proche au plus lointain (1 à 20). |
| `VIGIE_WATCHED_POINTS_MAX` | `50` | Le nombre maximal de points surveillés que l'instance garde (1 à 500). Un de plus que la limite reçoit 409. |
| `VIGIE_QUIET_MAX_GAP_S` | `900` | Une source de dangers non lue depuis plus longtemps (secondes, 60 à 86 400) rompt la série de lectures sur laquelle repose le `quiet` d'un point surveillé. |
| `VIGIE_BUDGET_FRACTION` | `0.9` | Part du quota publié de chaque source (Open-Meteo 10 000 appels par jour, MET Norway, RainViewer) que l'API laisse passer. Au-delà, le cache est servi, marqué périmé. |
| `VIGIE_CALLER_SHARE` | `0.2` | Part de ce budget qu'un appelant peut utiliser pour les lieux qu'il demande (météo, air, mer, rivières, nuages d'une éclipse, sécheresse, marées, risques naturels d'une position), pour que les autres gardent la leur ; au moins 65 % d'une limite comptée sur moins d'une heure (40 % pour la sécheresse). Au-delà, l'appelant reçoit ce que tient le cache, marqué périmé, ou la source de secours de la météo et des marées ; sans l'un ni l'autre, la valeur est dite absente. Ce que répond une instance Open-Meteo à vous ne compte pas. Un appelant est la première adresse de `X-Forwarded-For` (une adresse IPv6 compte par son /56), gardée en mémoire seulement, sous forme d'empreinte : derrière un proxy inverse, laisser le proxy écrire cet en-tête. Une requête sans lui n'est pas limitée par une part. `1` : aucun appelant ne l'est. |
| `VIGIE_ENABLE_FIRMS` | `1` | `0` désactive les feux actifs : `GET /v1/fires` et `GET /v1/fires/grid` répondent 404, `fires_nearby` de `/v1/point` est nul et `GET /v1/health` liste la source dans `disabled_sources`. Activé par défaut : l'instance télécharge alors environ 56 Mo par jour quand quelqu'un demande les routes des feux (`docs/data-sources.md`). |
| `VIGIE_FIRMS_MAP_KEY` | aucune | Facultative. La `MAP_KEY` gratuite de [NASA FIRMS](https://firms.modaps.eosdis.nasa.gov/api/map_key/). Les fichiers statiques n'en demandent pas, donc sans elle rien ne manque ; avec elle, une source dont le fichier n'a pas pu être lu est lue par l'API de zone à la place (aujourd'hui et hier, 72 des 5 000 transactions que la clé permet en 10 minutes). La clé est dans l'URL de chaque requête de ce genre : l'API ne l'écrit jamais (erreurs, `last_error`, journaux), mais gardez-la hors du dépôt, de l'historique de votre shell et des commandes que vous partagez. Une valeur qui n'est pas faite de lettres et de chiffres n'est pas utilisée, et le journal le dit. |
| `VIGIE_FIRMS_SOURCES` | `VIIRS_NOAA20_NRT,VIIRS_NOAA21_NRT` | Les produits FIRMS lus : un seul, ou les deux (un seul divise le volume par deux). Le reste est ignoré (Suomi NPP s'arrête le 2026-11-02, MODIS a une autre structure). |
| `VIGIE_FIRMS_WINDOW_HOURS` | `48` | Le fichier lu : `24` ou `48` heures. C'est aussi jusqu'où `hours` peut remonter sur cette instance (au-delà, 422). Les fichiers de 24 heures coûtent environ les deux tiers des octets (36 Mo par jour contre 56). Toute autre valeur est ignorée. |
| `VIGIE_RAIN_MODEL_SHADOW` | `0` | `1` calcule, à chaque image radar, la pluie au sol et les chances de pluie sur 90 minutes aux pluviomètres publics de France métropolitaine, **en ombre** : rangées 30 jours dans `rain-shadow/`, à côté de la base, montrées à personne, pour être comparées à ce que les pluviomètres ont mesuré ([ADR 0113](docs/decisions/0113-learned-rain-in-shadow.md)). Demande `VIGIE_METEO_GATEWAY_URL` (une passerelle vigie-meteo avec `METEO_RAIN_MODEL_SHADOW=1`) et la clé des stations, dont le paquet est alors demandé toutes les 6 minutes, toute la journée. |
| `VIGIE_RAIN_ALOFT_SHADOW` | `0` | Avec le réglage précédent, `1` calcule chaque image une seconde fois avec le relief, le vent, l'humidité et les nuages en altitude (GFS de la NOAA, environ 300 Mo par jour), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne ([ADR 0114](docs/decisions/0114-terrain-and-air-above-in-the-learned-rain.md)). |
| `VIGIE_RAIN_FORECASTS_SHADOW` | `0` | Avec `VIGIE_RAIN_MODEL_SHADOW`, `1` recalcule les chances de pluie des 90 prochaines minutes avec ce que prévoient deux modèles, AROME-PI (par la même passerelle) et ICON-D2-RUC du DWD (environ 150 Mo par jour), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne ([ADR 0115](docs/decisions/0115-two-rain-forecasts-in-the-learned-rain.md)). |
| `VIGIE_RAIN_TOGETHER_SHADOW` | `0` | Avec les trois réglages précédents, `1` calcule encore une fois les chances de pluie, en tenant compte à la fois du relief, de l'air en altitude, des deux prévisions et de l'évolution des averses qui approchent (elles grossissent ou s'affaiblissent), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne, sans requête de plus ([ADR 0117](docs/decisions/0117-the-three-additions-at-once-in-the-learned-rain.md)). Demande une passerelle vigie-meteo dont le fichier contient `change`. |
| `VIGIE_RAIN_SIX_HOURS_SHADOW` | `0` | Avec `VIGIE_RAIN_FORECASTS_SHADOW` et la carte de pluie prévue (`VIGIE_METEOFRANCE_API_KEY`), `1` calcule les chances de pluie de cinq fenêtres de plus, de 90 minutes à 6 heures, **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne. Il lit le reste des calculs d'AROME-PI et d'ICON-D2-RUC (environ 250 Mo de plus par jour chez le DWD) et quelques heures d'AROME sur le portail de Météo-France (environ 100 requêtes par jour) ([ADR 0118](docs/decisions/0118-the-learned-rain-up-to-six-hours.md)). |
| `VIGIE_LIGHTNING_SHADOW` | `0` | `1` lit, toutes les cinq minutes, les éclairs vus par Meteosat sur la France et ses abords, sur le GeoServer public du DWD, **en ombre** : rangés 30 jours dans `lightning-shadow/`, à côté de la base, montrés à personne, pour savoir si la source est fiable et avec quel retard ([ADR 0064](docs/decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md)). Aucune clé ; 576 requêtes par jour. Avec `VIGIE_LIGHTNING=1` en plus, la dernière heure est servie (`GET /v1/lightning/recent`). |
| `VIGIE_LIGHTNING` | `0` | `1` sert les éclairs de la dernière heure que lit `VIGIE_LIGHTNING_SHADOW=1` : `GET /v1/lightning/recent` ([ADR 0137](docs/decisions/0137-the-lightning-of-the-last-hour-for-the-map.md)). Aucune requête de plus à la source ; seule, elle ne fait rien. Coupée, la route n'existe pas. |
| `VIGIE_DAILY_MINIMUM_SHADOW` | `0` | `1` calcule, quatre fois par jour, la température la plus basse de chacun des trois jours suivants à 279 stations publiques de France métropolitaine, apprise sur ce que prévoient quatre modèles, **en ombre** : rangée 120 jours dans `daily-minimum-shadow/`, à côté de la base, montrée à personne, pour être comparée à ce que les stations ont mesuré ([ADR 0116](docs/decisions/0116-learned-daily-minimum-in-shadow.md)). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` : 24 requêtes par jour à chacun, aucune à l'API publique. |
| `VIGIE_RAIN_MEAN` | `0` | `1` fait dire la pluie de demain au cinquième jour, en France, par plusieurs modèles : leur moyenne dit s'il pleut, le modèle servi jusque-là combien ([ADR 0125](docs/decisions/0125-the-rain-of-the-next-days-told-by-several-models.md), en anglais). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` : une requête de plus par lieu et par heure, aucune à l'API publique. Sans réponse, la pluie est servie comme avant. À éteindre à la main au 1er juin : aucun été ne l'a prouvé. |
| `VIGIE_RAIN_MEAN_SHADOW` | `0` | `1` calcule, quatre fois par jour, la pluie de chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par la moyenne simple de plusieurs modèles, **en ombre** : gardée avec ce que disait chaque modèle dans `rain-mean-shadow/` à côté de la base pendant 400 jours (environ 65 Mo), servie à personne, pour être comparée aux pluviomètres ([ADR 0121](docs/decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md), en anglais). Demande les deux mêmes serveurs que la ligne précédente, le second avec aussi la chance de pluie d'`ecmwf_ifs025` : 24 requêtes par jour au premier, 48 au second, aucune à l'API publique. |
| `VIGIE_RAIN_SIX_SHADOW` | `0` | `1` calcule, quatre fois par jour, la chance de 0,2 mm et de 1 mm de pluie dans chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par un calcul appris sur six modèles, **en ombre** : gardée avec ce que disait chaque modèle et son âge dans `rain-six-shadow/` à côté de la base pendant 400 jours (environ 195 Mo), servie à personne, pour être comparée aux pluviomètres ([ADR 0122](docs/decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md), en anglais). Demande les deux mêmes serveurs que la ligne précédente, le second avec aussi la pluie d'`ecmwf_aifs025_single` et de `cmc_gem_gdps_15km` (sans eux, il calcule avec les quatre autres) : 24 requêtes par jour au premier et 120 au second quand tous les modèles répondent, aucune à l'API publique. |
| `VIGIE_TEMPERATURE_MEAN` | `0` | `1` fait de la température dans deux et trois jours, en France, d'octobre à avril, la moyenne de quatre modèles ([ADR 0129](docs/decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md), en anglais). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` : une requête de plus par lieu et par heure, aucune à l'API publique. Quand l'un des quatre manque, la température est servie comme avant. |
| `VIGIE_TEMPERATURE_MEAN_SHADOW` | `0` | `1` calcule, quatre fois par jour, la température de chaque heure des cinq jours suivants aux mêmes 279 stations comme la moyenne de sept modèles ramenés à l'altitude de la station, **en ombre** : gardée avec ce que disait chaque modèle, son âge et ce que Vigie sert dans `temperature-mean-shadow/` à côté de la base pendant 500 jours (environ 780 Mo), servie à personne, pour être comparée aux thermomètres ([ADR 0124](docs/decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md), en anglais). Demande les deux mêmes serveurs, le premier avec aussi la température d'`ukmo_global_deterministic_10km`, le second avec celle d'`ecmwf_aifs025_single` et de `cmc_gem_gdps_15km` (sans eux, la moyenne est celle des quatre autres et s'arrête le quatrième jour) : 48 requêtes par jour au premier et 144 au second quand tous les modèles répondent, aucune à l'API publique. |
| `VIGIE_TEMPERATURE_MEAN_MODELS` | les sept de l'ADR | Les modèles de cette moyenne, par leurs noms chez Open-Meteo séparés par des virgules, quatre au moins. `meteofrance_seamless` et `ukmo_global_deterministic_10km` sont lus à la passerelle. |
| `VIGIE_NEAR_STATIONS_SHADOW` | `0` | `1` calcule, huit fois par jour, la température de chacune des 24 heures suivantes à 150 stations publiques de France métropolitaine, corrigée par l'erreur récente de la prévision aux stations proches, **en ombre** : gardée avec ce que Vigie sert et ce qui a été mesuré dans `near-stations-shadow/` à côté de la base pendant 400 jours (environ 290 Mo), servie à personne ([ADR 0126](docs/decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md), en anglais). Demande la passerelle vigie-meteo et la clé des stations de Météo-France : 168 requêtes par jour à la première et 24 aux secondes, aucune à l'API publique d'Open-Meteo. Les corrections arrivent au bout d'une semaine. |
| `VIGIE_CLOUD_IMAGE` | `0` | `1` prend les nuages de maintenant, en France métropolitaine, sur l'image de Meteosat, qui s'efface devant la prévision en quatre heures ([ADR 0134](docs/decisions/0134-the-clouds-of-now-seen-by-meteosat.md), en anglais). Une image est lue toutes les 15 minutes pour tout le monde (96 requêtes par jour à EUMETSAT, environ 1 Mo). Demande la passerelle vigie-meteo (son radar dit où il fait sec) et la clé des stations de Météo-France (elles disent où il y a de la brume). La nuit, elle ajoute des nuages mais ne dégage pas un ciel que la prévision dit couvert. Quand l'image manque ou a plus de 50 minutes, les réponses sont celles d'avant. |
| `VIGIE_CLOUD_IMAGE_SHADOW` | `0` | `1` lit la même image et garde, chaque heure, à 117 stations qui mesurent la couverture nuageuse, ce qui est servi et ce que l'image changerait, **en ombre** : `cloud-image-shadow/` à côté de la base pendant 400 jours (environ 40 Mo), servi à personne. Mêmes besoins, et 72 requêtes de plus par jour à la passerelle. Les deux peuvent marcher ensemble : une seule image est lue. |
| `VIGIE_PREALERT_TR` | `0` | `1` lance le **pilote de pré-alerte non officielle pour la Turquie** ([ADR 0011](docs/decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) et son avenant) : chaque nouveau run des données ouvertes de l'ECMWF (2 par jour, 144 requêtes au miroir de l'ECMWF sur AWS, environ 110 Mo) devient un niveau par province, enregistré dans la base et servi par la route **expérimentale** `GET /v1/experimental/prealert?lat=&lon=` (un essai pour des testeurs, **pas une vigilance officielle** ; 404 si coupé). Coupé, rien n'est téléchargé. Demande `eccodes`, facultatif (dans l'image Docker ; sinon `pip install .[prealert]`). |
| `VIGIE_FIRMS_REFRESH_MINUTES` | `60` | Durée pendant laquelle une lecture des feux est gardée avant la vérification suivante, de 10 à 360. FIRMS écrit ses fichiers une fois par heure : 30 minutes coûtent plus de requêtes (134 par jour contre 86) et pas un octet de plus (`docs/data-sources.md`). Une fois la lecture du démarrage faite, si personne ne demande, rien n'est lu. |
| `VIGIE_CANDHIS_API_KEY` | _(vide)_ | La clé d'accès de l'API CANDHIS (Cerema), demandée par courriel à l'équipe Candhis : elle fait répondre à `GET /v1/surf/spots/{id}/buoy` la dernière mesure de la bouée de houle la plus proche (trois requêtes par heure au plus, quel que soit le nombre de clients ; la clé passe dans un en-tête, jamais dans une adresse, et n'est jamais montrée). Sans elle, cette route dit `not_configured` et `GET /v1/health` liste la source dans `disabled_sources`. Une valeur qui n'a pas la forme d'une clé (8-4-4-4-12 chiffres hexadécimaux) n'est pas utilisée. |
| `VIGIE_KNMI_API_KEY` | _(vide)_ | Une clé de l'Open Data API de la KNMI Data Platform (une clé enregistrée, demandée sur developer.dataplatform.knmi.nl) : les vigilances des Pays-Bas viennent alors du KNMI lui-même (ses avertissements publics, avec leurs polygones), MeteoAlarm prenant le relais quand le KNMI ne répond pas (six requêtes par heure au plus, et seulement tant que les Pays-Bas sont demandés), et `GET /v1/stations/wind` lit le vent à 10 minutes des stations néerlandaises (`knmi_stations`, ADR 0065 ; trois requêtes toutes les 10 minutes, quel que soit le nombre de clients). La clé passe dans un en-tête vers l'API seulement, jamais dans une adresse, et n'est jamais montrée. Sans elle, MeteoAlarm répond pour les Pays-Bas, les stations néerlandaises sont éteintes et `GET /v1/health` liste les deux sources dans `disabled_sources`. |
| `VIGIE_METEO_GATEWAY_URL` | _(vide)_ | L'adresse d'une passerelle [vigie-meteo](https://github.com/Axellum/vigie-meteo) auto-hébergée (`http://hôte:port`). En France, elle donne la pluie de l'heure à venir par Météo-France PIAF, au pas de 5 minutes (`rain_nowcast.rate_5m_mm_h`, la ligne `RAIN5M` de la trame), au lieu des pas de 15 minutes d'Open-Meteo ; quand la passerelle n'a pas l'heure complète pour un point, la pluie d'Open-Meteo reste. Avec elle, un point en France reçoit aussi ses conditions actuelles, sa pluie à 15 minutes et ses quatre premiers jours des modèles Météo-France AROME et ARPEGE par la même passerelle (`VIGIE_METEO_GATEWAY_WEATHER`), la pression et le code météo venant d'ARPEGE, et la mosaïque radar de Météo-France en tuiles (`GET /v1/radar/france`). Sans elle, `GET /v1/health` liste les sources dans `disabled_sources`. Une valeur qui n'est pas une adresse http(s) n'est pas utilisée. |
| `VIGIE_METEO_GATEWAY_WEATHER` | `1` | `0`, `false`, `no` ou `off` garde les conditions actuelles et les jours de la France sur l'API publique d'Open-Meteo même avec `VIGIE_METEO_GATEWAY_URL` définie (la pluie PIAF reste). L'API publique d'Open-Meteo reste aussi la source de la probabilité de pluie, des jours après le quatrième et de la nébulosité horaire en France, et la réponse pour tout point hors de la France métropolitaine et de la Corse. |
| `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES` | `1024` | Nombre maximal d'entrées de prévision fine à `0,01°` gardées en cache pour la passerelle (au moins `2` ; deux entrées par nœud, `now` et `daily`, soit jusqu'à 512 nœuds fins simultanés pour `1024`, isolés du cache des mailles de `0,05°`) lors des lectures `GET /v1/point?forecast_grid=0.01` en France métropolitaine et en Corse ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md)). |
| `VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR` | la moitié des nœuds que tient le cache fin (`256`) | Nombre de nœuds de `0,01°` que le cache fin ne tient pas encore et qui sont lus à la passerelle sur une heure glissante (`0` : aucun). Au-delà, un nouveau nœud reçoit la prévision de sa maille de `0,05°`, sans erreur, et `forecast_grid_deg` de la réponse dit `0.05` ; un nœud déjà tenu reste rafraîchi à son nœud ([ADR 0098](docs/decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md), amendement du 19/12/2026). |
| `VIGIE_METEO_GATEWAY_OVERSEAS` | `1` | `0`, `false`, `no` ou `off` garde la météo de l'outre-mer (Guadeloupe, Martinique, Saint-Martin, Saint-Barthélemy, Guyane, La Réunion, Mayotte, Nouvelle-Calédonie, îles de la Société, Tuamotu de l'ouest et Australes) sur l'API publique d'Open-Meteo même avec `VIGIE_METEO_GATEWAY_URL` définie. Sinon les conditions actuelles et les jours locaux complets d'un tel point viennent du modèle AROME Outre-mer de Météo-France par la passerelle (`weather_provider` le dit) ; la probabilité de pluie, l'UV maximal, les autres jours et la nébulosité horaire restent ceux d'Open-Meteo. Voir l'ADR 0033. En Martinique et en Guadeloupe, elle coupe aussi la pluie de la demi-heure à venir (`rain_nowcast` avec `horizon_minutes` 30 : la mosaïque radar de Météo-France prolongée de 30 minutes par la passerelle, ADR 0050). |
| `VIGIE_METEOFRANCE_UV_API_KEY` | _(vide ; utilise `VIGIE_METEOFRANCE_API_KEY` par défaut)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` pour `PaquetENVIRONNEMENT` (modèle PHEALTH) : l'indice UV de la France vient de Météo-France (maximum d'aujourd'hui et de demain ; l'indice de l'heure en cours est calculé par Vigie à partir de lui et de la hauteur du Soleil) au lieu d'Open-Meteo. Trois requêtes par heure. Sans elle, `GET /v1/health` liste `meteofrance_uv` dans `disabled_sources`. |
| `VIGIE_METEOFRANCE_API_KEY` | _(vide)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` (`DPVigilance/v1`, Licence Ouverte 2.0) : quand elle est définie, les vigilances officielles de la France (`GET /v1/vigilances?country=FR` et requêtes par position en France) sont lues directement auprès de Météo-France (`/cartevigilance/encours` et `/textesvigilance/encours`, avec les créneaux infra-journaliers et les domaines côtiers `Vagues-submersion`) au lieu de MeteoAlarm, et MeteoAlarm prend le relais automatiquement si Météo-France ne répond pas. Envoyée dans l'en-tête `apikey`, jamais dans une URL, et masquée dans les erreurs et journaux. Sans elle, la France continue d'utiliser MeteoAlarm + Vigicrues. |
| `VIGIE_METEOFRANCE_VIGILANCE_OVERSEAS` | `1` | Facultative. Avec `VIGIE_METEOFRANCE_API_KEY`, les vigilances officielles des territoires d'outre-mer (Guadeloupe, Martinique, Guyane, La Réunion, Mayotte, Saint-Martin, Saint-Barthélemy, Saint-Pierre-et-Miquelon, Polynésie française, Nouvelle-Calédonie) sont lues sur les points d'entrée outre-mer de `DPVigilance/v1`, trois requêtes au plus toutes les 5 minutes (ADR 0036). `0`, `false`, `no` ou `off` les désactive ; `GET /v1/health` liste alors `meteofrance_vigilance_overseas` dans `disabled_sources`. |
| `VIGIE_METEOFRANCE_WIND_API_KEY` | _(vide ; utilise `VIGIE_METEOFRANCE_API_KEY` par défaut)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` pour les WCS AROME et ARPEGE (Licence Ouverte 2.0) : le vent prévu de la carte, `GET /v1/wind/field` (un nouveau run, environ 100 requêtes espacées : ADR 0062). |
| `VIGIE_WIND_FIELD` | `1` | `0`, `false`, `no` ou `off` coupe `GET /v1/wind/field` (`status` `not_configured`, aucune requête au portail). |
| `VIGIE_METEOFRANCE_RAIN_API_KEY` | _(vide ; utilise `VIGIE_METEOFRANCE_API_KEY` par défaut)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` pour les WCS AROME et ARPEGE (`_PT1H`, Licence Ouverte 2.0) : les cumuls de pluie prévus de la carte, `GET /v1/rain/field` (un nouveau run, 48 requêtes pour AROME et 30 pour ARPEGE, espacées : ADR 0062). |
| `VIGIE_RAIN_FIELD` | `1` | `0`, `false`, `no` ou `off` coupe `GET /v1/rain/field` (`status` `not_configured`, aucune requête au portail), et avec lui la pluie au quart d'heure (`nowcast`). |
| `VIGIE_RAIN_NOWCAST` | `1` | `0`, `false`, `no` ou `off` coupe seulement la pluie tous les quarts d'heure (`nowcast` de `GET /v1/rain/field`, AROME-PI) ; elle utilise `VIGIE_METEOFRANCE_RAIN_API_KEY`, sinon `VIGIE_METEOFRANCE_API_KEY`. Avec `VIGIE_METEO_GATEWAY_URL`, ses échéances sont lues dans la grille de la passerelle (`GET /v1/shortterm/grid`, aucune requête au portail), sinon, ou quand la passerelle ne peut pas les donner, au portail (environ 22 requêtes par heure). |
| `VIGIE_METEOFRANCE_CLOUD_API_KEY` | _(vide ; utilise `VIGIE_METEOFRANCE_API_KEY` par défaut)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` pour le WCS AROME (Licence Ouverte 2.0) : la couverture nuageuse prévue de la carte, `GET /v1/cloud/field` (un nouveau run, 147 requêtes espacées : ADR 0062). |
| `VIGIE_CLOUD_FIELD` | `1` | `0`, `false`, `no` ou `off` coupe `GET /v1/cloud/field` (`status` `not_configured`, aucune requête au portail). |
| `VIGIE_AROME_OPEN_DATA` | `1` | `0`, `false`, `no` ou `off` coupe la seconde voie des cartes du vent, de la pluie et des nuages : quand une requête au portail échoue, la grille France (AROME) est lue pendant 10 minutes dans les paquets AROME de Météo-France sur data.gouv.fr (sans clé ; ADR 0070). |
| `VIGIE_STORMS` | `1` | `0`, `false`, `no` ou `off` coupe la prévision de foudre d'AROME (`storms` de `GET /v1/point` reste null, aucune requête au portail ; ADR 0055). Demande `VIGIE_METEOFRANCE_API_KEY`. |
| `VIGIE_MAP_IMAGES_DIR` | `map-images` à côté de `VIGIE_DB_PATH` s'il est posé (`/data/map-images` dans l'image Docker), sinon aucun | Le dossier où sont gardées les images de `GET /v1/wind/field` et `GET /v1/rain/field`, relues au démarrage : un redémarrage ne les refait pas et leurs adresses restent valides (images des 6 dernières heures, quelques Mo). `0`, `false`, `no` ou `off` les garde en mémoire seulement. Avec le planificateur (`VIGIE_SCHEDULER`), les images de l'heure suivante sont aussi faites 5 minutes avant la demie, pour une carte qu'un visiteur a demandée dans la dernière journée. |
| `VIGIE_KEPT_ANSWERS` | `1` | La dernière réponse de 22 sources de vigilances, d'avalanches, de cyclones et de bulletins sans second fournisseur (vigilance de Météo-France et ses flux d'outre-mer, Vigicrues, les bulletins d'avalanches, MeteoAlarm et les services nationaux d'alertes, le NHC, le JTWC, les centres d'alerte aux tsunamis, GDACS, les pollens d'Atmo, Madininair, les avis de l'ASNR) est gardée dans la table `collector_kept` de `VIGIE_DB_PATH` et relue seulement quand la source échoue sans rien en mémoire, après un redémarrage : elle est servie `stale`, avec l'âge de sa lecture, jusqu'à 6 heures (36 heures pour les bulletins d'avalanches, 48 heures pour les pollens et les sargasses, 7 jours pour les avis de l'ASNR). Jamais une clé qui nomme une position ; au plus 2 Mo par ligne et 64 Mo en tout ([ADR 0099](docs/decisions/0099-last-answers-of-sources-kept-for-a-restart.md) (en anglais)). `0`, `false`, `no` ou `off` les garde en mémoire seulement. |
| `VIGIE_OBSERVED_RAIN` | `1` | Facultative, sans clé. `0`, `false`, `no` ou `off` coupe `GET /v1/rain/observed` (tuiles de pluie observée par satellite NASA GIBS GPM IMERG 30 min, ADR 0043 : `status` `disabled`, aucune requête vers NASA GIBS). |
| `VIGIE_METEOFRANCE_OBS_API_KEY` | _(vide ; utilise `VIGIE_METEOFRANCE_API_KEY` par défaut)_ | Facultative. La clé d'API de `portail-api.meteofrance.fr` (`DPPaquetObs/v2`, Licence Ouverte 2.0) : quand elle est définie (ou quand `VIGIE_METEOFRANCE_API_KEY` est abonnée à `DPPaquetObs`), `GET /v1/surf/spots/{id}/station` renvoie la dernière observation à 6 minutes de la station terrestre côtière la plus proche et `measured_fog` de `GET /v1/point` le brouillard qu'une station proche mesure en France (`/paquet/stations/infrahoraire-6m`, au plus une requête toutes les 6 minutes pour tous les clients). Sans elle, cette route répond `not_configured` et `GET /v1/health` liste `meteofrance_obs` dans `disabled_sources`. |
| `VIGIE_SEA_LEVEL_NETWORKS` | `all` | Les réseaux de marégraphes d'autres pays que lit `GET /v1/stations/sea-level` (ADR 0072) : `all` (ou non défini), `none`, ou une liste de leurs identifiants séparés par des virgules (`dmi_sea_level`, `fmi_sea_level`, `kartverket_sea_level`, `coops_sea_level`). Un réseau laissé de côté est dans `disabled_sources` de `/v1/health`. |
| `VIGIE_STATION_NETWORKS` | `all` | Les réseaux de stations au sol d'autres pays que lit `GET /v1/stations/wind` (ADR 0065) : `all` (ou non défini), `none`, ou une liste de leurs identifiants séparés par des virgules (`meteoswiss_smn`, `dwd_stations`, `geosphere_tawes`, `dmi_stations`, `fmi_stations`, `eccc_swob`, `knmi_stations`). Sans clé ; chaque réseau n'est interrogé que quand la route l'est, une fois par publication pour tous les clients. Un réseau écarté est listé dans `disabled_sources` de `GET /v1/health`. |
| `VIGIE_OPEN_METEO_FORECAST_URL` | `https://api.open-meteo.com/v1/forecast` | Facultative. URL de base du point d'accès de prévision Open-Meteo (par exemple une instance Open-Meteo auto-hébergée). Utilisée par le collecteur météo et par le collecteur de vent des spots de surf. |
| `VIGIE_OPEN_METEO_MARINE_URL` | `https://marine-api.open-meteo.com/v1/marine` | Facultative. URL de base du point d'accès Open-Meteo Marine (par exemple une instance Open-Meteo auto-hébergée). Utilisée par le collecteur marin et par le collecteur de houle des spots de surf. |
| `VIGIE_OPEN_METEO_AIR_QUALITY_URL` | `https://air-quality-api.open-meteo.com/v1/air-quality` | Facultative. URL de base du point d'accès Open-Meteo Air Quality (par exemple une instance Open-Meteo auto-hébergée). Utilisée par le collecteur de qualité de l'air. |
| `VIGIE_OPEN_METEO_PUBLIC_FALLBACK` | `1` | Quand l'une des trois URL Open-Meteo ci-dessus désigne une instance auto-hébergée, la requête lui est envoyée d'abord, hors du quota public, puis à l'API publique si l'instance ne répond pas, renvoie une erreur ou n'a aucune valeur pour le lieu (ADR 0039). `0` coupe ce secours public tout en continuant à servir une réponse gardée de moins de 30 minutes si l'instance est lente ou injoignable. |
| `VIGIE_OPEN_METEO_LOCAL_CONCURRENCY` | `6` | Nombre maximal de requêtes simultanées par hôte Open-Meteo auto-hébergé (`scheme://netloc`), partagé entre les collecteurs météo, mer, surf et qualité de l'air pour éviter de saturer le disque après un renouvellement de modèle. `0` désactive le plafond. |

Aucune source ne demande de clé d'API, sauf CANDHIS (`VIGIE_CANDHIS_API_KEY`), les stations du KNMI et ses avertissements facultatifs (`VIGIE_KNMI_API_KEY`) et le collecteur direct facultatif de la Vigilance Météo-France (`VIGIE_METEOFRANCE_API_KEY` ; NASA FIRMS en accepte aussi une facultative : `VIGIE_FIRMS_MAP_KEY`). Une valeur de grille hors de 0,0001 à 10 degrés est ignorée (la
valeur par défaut est utilisée). Seules la requête envoyée à la source et la clé du cache utilisent le point
arrondi : la réponse donne toujours la position exacte du client, et les distances aux dangers l'utilisent.

### Appels aux sources

Les appels aux sources ne devraient pas augmenter avec le nombre de clients : ils dépendent du nombre de
cases de 5 km distinctes demandées et de la vitesse à laquelle chaque source change vraiment (grilles, une
entrée de cache par case, une seule requête pour des appelants simultanés, durées de cache calées sur le
rythme de chaque source, un budget d'appels ; voir [`docs/architecture.fr.md`](docs/architecture.fr.md) et
[`docs/data-sources.fr.md`](docs/data-sources.fr.md)). `tests/test_call_sobriety.py` rejoue une journée
simulée avec le planificateur actif et ses 5 zones par défaut, et 1 000 clients sur 50 points (20 chacun,
qui interrogent toutes les 30 minutes ; 10 points sont des ports qui demandent aussi la mer ; deux points ne
partagent jamais une case, donc les grilles n'aident pas), contre une source simulée, et compte les requêtes
que reçoit chaque source :

| Source | Appels par jour, avant | après |
| --- | ---: | ---: |
| Open-Meteo prévision | 17 212 | 6 167 |
| Open-Meteo qualité de l'air | 7 182 | 1 320 |
| Open-Meteo débit des rivières | 6 122 | 200 |
| Open-Meteo mer | 2 216 | 240 |
| **Open-Meteo, pondéré** (le quota gratuit est de 10 000 par jour) | **46 502** | **8 412** |
| Séismes USGS, EMSC | 1 980 chacun | 1 393 chacun |
| Alertes NOAA NWS | 1 069 | 705 |
| GDACS | 676 | 474 |
| RainViewer | 662 | 144 |
| NOAA SWPC | 403 | 286 |
| tsunami.gov (liste des bulletins, requête conditionnelle) | sans objet | 1 393 (330 ko) |
| NOAA National Hurricane Center (tempêtes actives, requête conditionnelle) | sans objet | 286 (140 ko) |
| Volcans USGS | 212 | 144 |
| Flux MeteoAlarm (France et Islande : les pays de deux des cinq zones) | sans objet | 640 |
| Documents CAP de MeteoAlarm | sans objet | 0 |
| Vigicrues (Paris est en France) : lectures du flux, 2,2 Mo chacune, seulement quand une publication l'a changé (c'était 138, 310 Mo, tant qu'un tronçon est en orange ; 46, 103 Mo, un jour calme) | sans objet | 4 (9,1 Mo) |
| Vigicrues : coups d'œil à l'image de la publication, environ 330 octets chacun (un tronçon en orange : toutes les 5 minutes ; calme : 15) | sans objet | 240 (88 un jour calme) |
| DWD, ECCC, MetService (aucune zone en Allemagne, au Canada ni en Nouvelle-Zélande) | sans objet | 0 |

« Avant » est `main` au commit 1864e25 (même simulation, mesurée une fois) ; « après » est ce code. L'heure
la plus chargée d'Open-Meteo pèse 2 305 avant et 412 après (quota de 5 000), la minute la plus chargée 497 et
231 (quota de 600). Avec des clients qui interrogent toutes les 15 minutes, « avant » passe à 54 766 et
« après » à 8 667 : la charge des clients change à peine le « après ». Les 55 cases distinctes de ce scénario
consomment 84 % du quota gratuit ; au-delà, le budget arrête les requêtes et sert le cache, marqué périmé.
À rejouer soi-même : `python -m tests.simulation` (une vingtaine de secondes).

Les vigilances officielles ajoutent un flux MeteoAlarm par pays nécessaire, soit 320 requêtes par jour quand le
planificateur le garde à jour (un cache de 180 s, redemandé au cycle de 90 s suivant), et rien pour le NWS : sa
réponse est celle des dangers, ce que confirme la même journée simulée (705 appels avec ou sans les vigilances).
`tests/test_vigilance_sobriety.py` joue 500 clients sur 50 positions de quatre pays pendant 6 heures : 6 000
réponses coûtent 320 requêtes de flux (80 par pays) et 4 documents CAP.

Une zone, un point suivi ou un client en **Allemagne** coûte 480 requêtes par jour au DWD (479 d'entre elles en
`304`, quelques centaines d'octets) et plus le flux MeteoAlarm allemand (320 par jour) ; au **Canada**, 240 à ECCC
(31 Ko chacune avec gzip) ; en **Nouvelle-Zélande**, 240 à MetService (239 en `304`). Quel que soit le nombre de
lecteurs des vigilances, une source n'est interrogée qu'une fois par durée de cache au plus (720, 288, 288 et 288
par jour pour le DWD, ECCC, MetService et Vigicrues, dont les requêtes sont des coups d'œil de 330 octets à une
image). `tests/test_national_sobriety.py` joue ces journées.

**Vigicrues** est la source lourde : son flux pèse 2,2 Mo, n'est pas compressé, n'a pas de validateur, ignore
`Range` et n'accepte aucun filtre, et aucun point d'accès plus léger ne porte le niveau. Le collecteur demande donc
(`HEAD`) l'image de la carte nationale que la même publication régénère, toutes les 15 minutes (5 tant qu'un tronçon
est orange ou rouge), et ne lit le flux que si l'image a changé, et au plus tard après 12 heures. Sur la journée
simulée des cinq zones par défaut, cela fait 4 lectures et 9,1 Mo (9,0 Mo un jour calme ; 6,8 Mo par jour une fois
lancé : les deux publications, à 10 h et à 16 h, et une lecture de sécurité) contre 138 lectures et 310 Mo (46 et
103 Mo en jour calme) avant. Une crue publiée à 16 h est servie au coup d'œil suivant : 16,5 minutes plus tard au
plus quand c'est calme, 6 en crue. [`docs/data-sources.fr.md`](docs/data-sources.fr.md) donne les mesures.

### Lancer sous Windows (un PC qui alimente l'écran)

L'écran récupère `http://<adresse du PC>:8080/v1/embedded/frame`. Donnez au PC une adresse fixe dans la box
ou le routeur pour que cette URL ne change pas. Ci-dessous, `<dossier du dépôt>` est le dossier où vous avez
cloné ce dépôt.

1. **Démarrer l'API**, depuis n'importe quel dossier, dans un PowerShell normal (pas administrateur) :

   ```
   powershell -NoProfile -ExecutionPolicy Bypass -File <dossier du dépôt>\scripts\run.ps1
   ```

   Le script crée `.venv` dans le dépôt au premier lancement, installe `requirements.txt` (de nouveau
   seulement si le fichier change) et démarre `uvicorn app.main:app --host 0.0.0.0 --port 8080 --no-access-log --log-level warning`.
   Options : `-Port`, `-BindAddress`, `-LogFile <fichier>`, `-NoInstall`. Arrêt avec Ctrl+C.

2. **Autoriser l'écran à l'atteindre.** Le pare-feu Windows bloque les connexions entrantes par défaut.
   Lancez cette ligne **une seule fois, dans un PowerShell ouvert en administrateur** (elle ouvre le port
   TCP 8080 sur le profil réseau Privé, pour le sous-réseau local seulement) :

   ```
   New-NetFirewallRule -DisplayName "Vigie API 8080" -Direction Inbound -Protocol TCP -LocalPort 8080 -Action Allow -Profile Private -RemoteAddress LocalSubnet
   ```

   Le réseau de la maison doit être déclaré *Privé* dans Windows (Paramètres, Réseau et Internet). Pour
   retirer la règle plus tard : `Remove-NetFirewallRule -DisplayName "Vigie API 8080"`.

3. **Vérifier depuis un autre appareil** du même réseau :

   ```
   Invoke-WebRequest http://<adresse du PC>:8080/v1/health -UseBasicParsing
   ```

4. **Démarrer à l'ouverture de session** avec le Planificateur de tâches (le dépôt ne crée rien).
   Planificateur de tâches, *Créer une tâche...* (pas *Créer une tâche de base*) :

   - *Général* : nom `Vigie API` ; « Exécuter uniquement si l'utilisateur est connecté ».
   - *Déclencheurs* : Nouveau, « À l'ouverture de session », utilisateur précis : vous.
   - *Actions* : Nouvelle, « Démarrer un programme ». Programme : `powershell.exe`. Arguments :
     `-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File "<dossier du dépôt>\scripts\run.ps1" -LogFile "<dossier du dépôt>\logs\vigie-api.log"`.
     Commencer dans : `<dossier du dépôt>`.
   - *Paramètres* : « Si la tâche échoue, la redémarrer toutes les » 1 minute, 3 tentatives ; décochez
     « Arrêter la tâche si elle s'exécute plus de ». Si le dépôt est sur un autre disque, ce disque doit être
     disponible à l'ouverture de session. Si le dossier du dépôt est renommé ou déplacé, mettez les chemins à
     jour. La sortie du serveur va dans `logs\vigie-api.log` (ignoré par git) ; arrêtez le serveur en
     terminant la tâche dans le Planificateur de tâches.

## Développer

```
python -m pytest              # aucun test ne touche le réseau
python -m ruff check .        # analyse statique
python tools/capture_frame.py frame.txt     # écrit une VRAIE trame (utilise les vraies sources)
python tools/fake_instance.py               # une fausse instance dont vous choisissez les vigilances (pour essayer l'intégration Home Assistant)
python tools/check_live_feeds.py            # interroge chaque vraie source une fois, vérifie que les analyseurs la lisent encore
python tools/build_geometries.py            # reconstruit app/data (frontières et formes NUTS) depuis Natural Earth et Wikidata
```

`tools/capture_frame.py` démarre l'application dans le processus, récupère
`/v1/embedded/frame?device_type=waveshare-7b` auprès des vraies sources et l'écrit dans le fichier donné.
Il sert à produire le jeu d'essai du dépôt de l'écran.

CI (`.github/workflows/`) :

- `ci.yml`, à chaque envoi sur `main` et chaque pull request : ruff et pytest sur Python 3.12 et 3.13, et une
  tâche qui construit l'image Docker, la lance et interroge `/v1/health` et `/v1/embedded/frame`.
- `secret-scan.yml` : gitleaks sur tout l'historique git, à chaque pull request et envoi sur `main`.
- `live-feeds.yml` : chaque lundi et à la demande, jamais dans une pull request, `tools/check_live_feeds.py`
  interroge chaque vraie source une fois (MeteoAlarm, les vigilances du NWS, le DWD, ECCC, MetService, Vigicrues, le
NHC, le JTWC et les centres d'alerte aux tsunamis compris). Une exécution rouge
  veut dire qu'une source a changé de format, retiré un point d'accès, ou envoyé un mot de niveau ou de
  phénomène que les tables ne connaissent pas.
- `home-assistant.yml` : l'intégration Home Assistant (`custom_components/vigie`), seulement quand elle change, et
  chaque semaine : ses tests (`tests_ha/`, dans un environnement à part : Python 3.14 et la version de Home Assistant
  qu'ils fixent), hassfest et la validation HACS.
- `publish-image.yml` : pousse l'image Docker vers `ghcr.io/axellum/vigie-api` quand une étiquette `v*` est
  poussée.

## Sources de données

| Domaine | Source |
| --- | --- |
| Séismes | USGS, EMSC / SeismicPortal, GDACS |
| Catastrophes | GDACS, NOAA NWS, USGS Volcano Hazards Program, NOAA National Hurricane Center (cyclones tropicaux), NOAA U.S. Tsunami Warning Centers (messages de tsunami) |
| Vigilances météo officielles | MeteoAlarm (EUMETNET, 39 pays d'Europe), Deutscher Wetterdienst (Allemagne), Environnement et Changement climatique Canada, MetService (Nouvelle-Zélande), NOAA NWS (États-Unis), Vigicrues (crues des cours d'eau de France), les services nationaux du registre du Severe Weather Information Centre de l'OMM (7 lus par défaut : Algérie, Argentine, Barbade, Jamaïque, Mexique, Philippines, Espagne) |
| Failles actives (`near_places`) | GEM Global Active Faults Database, les traces qui ont un nom (CC BY-SA 4.0, embarquée) |
| Météo spatiale | NOAA SWPC |
| Météo | Open-Meteo (principale), MET Norway (secours), RainViewer (radar) |
| Mer, débit des rivières, qualité de l'air | Open-Meteo Marine, Flood (GloFAS), Air Quality (CAMS) |
| Marées (calculées) | Modèle de marée océanique FES2022b (CNES, LEGOS, NOVELTIS, CLS, distribué par AVISO+, accord de licence AVISO, adapté et embarqué) et constantes harmoniques REFMAR (SHOM) ; mesuré contre REFMAR (SHOM) et NOAA CO-OPS |

Licence, conditions, crédit, quota et clauses de chaque source, et ce qui n'est pas vérifié :
[`SOURCES.md`](SOURCES.md). Comment chacune est mise en cache et ce qu'elle coûte en appels :
[`docs/data-sources.fr.md`](docs/data-sources.fr.md).

## Licence, données et crédits

Le code est un logiciel libre sous [licence GNU Affero GPL, version 3 ou suivante](LICENSE) (texte en anglais), **sauf
l'intégration Home Assistant et sa carte** ([`custom_components/vigie/`](custom_components/vigie)), qui restent sous
[licence MIT](custom_components/vigie/LICENSE) (MapLibre, que la carte embarque, garde la sienne, BSD). En bref (c'est le texte de la licence qui compte) :

- utilisez-le, modifiez-le et faites-le tourner pour vous comme vous voulez ;
- si vous le transmettez, ou si vous ouvrez à d'autres, par le réseau, une version que vous avez modifiée, proposez-leur son
  code source sous la même licence ;
- ce qui a été publié sous licence MIT avant ce changement le reste ;
- la licence ne donne pas le droit de prendre le nom Vigie ou son logo comme marque : merci de donner un autre nom à une
  version modifiée.

Copyright © 2026 Axel Duviella. <!-- vie-privee-ok -->

**Les données n'en font pas partie** : elles appartiennent à
chaque fournisseur et restent soumises à ses propres conditions. [`SOURCES.md`](SOURCES.md) (en anglais)
donne, pour chaque source, la licence, les conditions, le crédit demandé, le quota, et ce qui n'a pas pu
être vérifié.

- Chaque bloc de données des réponses JSON porte un champ `attribution` avec le crédit que sa source
  demande (la trame compacte n'a pas ce champ). Les textes sont déclarés dans
  [`app/attribution.py`](app/attribution.py).
- Ce que les conditions de chaque source disent de l'**usage commercial** (pour l'appli payante à venir : le site et
  cette API restent gratuits) est déclaré une seule fois dans [`app/commercial.py`](app/commercial.py) et listé dans
  [`SOURCES.md`](SOURCES.md#commercial-use-for-the-paid-app-to-come) : permis, interdit ou non vérifié. Une nouvelle
  source ne peut pas entrer sans sa ligne (un test échoue).
- **L'API gratuite d'Open-Meteo ne peut être utilisée qu'à des fins non commerciales**
  ([conditions](https://open-meteo.com/en/terms)), dans la limite de 10 000 appels par jour, avec un lien
  vers Open-Meteo partout où ses données sont affichées. Ce projet est personnel et non commercial.
  **Ne l'utilisez pas à des fins commerciales sans abonnement payant à Open-Meteo**, et vérifiez les
  conditions des autres fournisseurs.
- L'API gratuite de RainViewer est réservée à un usage personnel et pédagogique. Désactivez-la sur une
  instance qui relaie ses données à d'autres personnes (`VIGIE_ENABLE_RAINVIEWER=0` ; l'image Docker le
  fait).
- MetService (Nouvelle-Zélande) publie ses vigilances sous licence CC BY 4.0 et avec un code de bonne pratique, mais les
  conditions du site auxquelles il renvoie n'autorisent qu'un usage personnel et interdisent la rediffusion. Aucun
  souci pour une maison ; demandez à MetService avant de relayer ses vigilances à d'autres personnes, ou désactivez-la
  sur une instance qui en sert (`VIGIE_ENABLE_METSERVICE=0` ; activée par défaut, l'image Docker la garde activée)
  ([`SOURCES.md`](SOURCES.md)).
- Le fichier des failles actives nommées (`app/data/gem-active-faults.geojson.gz`, utilisé pour `near_places`) est sous **CC BY-SA 4.0**
  (GEM Global Active Faults Database, Styron et Pagani 2020), pas celle du code : partage dans les mêmes conditions, avec sa notice à côté
  ([`app/data/README.md`](app/data/README.md), [`SOURCES.md`](SOURCES.md)).
- Les services nationaux du registre de l'OMM (`VIGIE_WMO_SOURCES`) : ce sont les conditions de chaque émetteur qui comptent,
  et la plupart n'ont pas été trouvées ou limitent la copie. Le réglage par défaut ne lit que les 7 dont les conditions
  propres ont été lues et permettent de les relayer ; `all` est pour une instance que son propriétaire est seul à utiliser.
  Hong Kong et la Chine ne sont jamais lus ([`SOURCES.md`](SOURCES.md)).

## Documentation

Chaque page existe en anglais et en français, sauf `SOURCES.md` et les décisions, en anglais seulement.

- [`SOURCES.md`](SOURCES.md) : les sources, leurs licences, leurs crédits et leurs quotas.
- [`docs/architecture.fr.md`](docs/architecture.fr.md) : composants, flux de données, limites.
- [`docs/embedded-frame.fr.md`](docs/embedded-frame.fr.md) : le contrat de la trame (source unique de vérité).
- [`docs/data-sources.fr.md`](docs/data-sources.fr.md) : comment chaque source est utilisée, cache et volume d'appels.
- [`docs/install-home-assistant.fr.md`](docs/install-home-assistant.fr.md) : installer l'intégration Home Assistant, pas à pas.
- [`docs/home-assistant.fr.md`](docs/home-assistant.fr.md) : l'intégration Home Assistant en détail.
- [`docs/decisions/`](docs/decisions) : décisions d'architecture.
- [`CHANGELOG.md`](CHANGELOG.md), [`AGENTS.md`](AGENTS.md) (guide pour les agents de code IA).
