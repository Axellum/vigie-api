# Lancer votre propre API Vigie

*[Read this page in English](run.md)*

Installer votre propre instance : Docker, Python, tous les réglages, et les appels qu'elle fait aux sources. Les routes et les réponses sont dans [L'API Vigie](api.fr.md). **Rien de tout cela n'est nécessaire pour Home Assistant** : l'instance publique suffit.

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
| `VIGIE_TIDE_CORRECTION` | `off` | `on` fait corriger par `GET /v1/tides` la marée modélisée avec le marégraphe REFMAR le plus proche, sauf si la requête dit `correct=false` (par défaut seul `correct=true` le fait, et REFMAR n'est interrogé que dans ce cas). Voir l'[ADR 0017](decisions/0017-tide-corrected-by-the-nearest-gauge.md). |
| `VIGIE_SURF_CORRECTION` | `off` | `on` fait multiplier par `GET /v1/surf/spots/{id}` la hauteur de la mer entière par le facteur trouvé contre une bouée de houle, aux huit spots qui en ont un, sauf si la requête dit `correct=false` (par défaut seul `correct=true` le fait). Cette route seulement : la vue d'ensemble et les verdicts d'activité ne s'en servent jamais. Voir l'[ADR 0023](decisions/0023-sea-height-corrected-at-eight-spots-only-if-asked.md). |
| `VIGIE_ENABLE_SIMULATION` | `0` | `1` active `POST /v1/simulate` (et les boutons du tableau de bord). La route n'a pas d'authentification et écrit les alertes simulées dans l'historique des dangers : ne l'activez que sur une instance que seuls des clients de confiance peuvent atteindre. |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | `0` | `1` active `POST` et `DELETE` de `/v1/watched-points` (403 sinon ; les lectures marchent toujours). Les routes n'ont pas d'authentification et un point surveillé est personnel : ne l'activez que sur une instance que seuls des clients de confiance peuvent atteindre, et bloquez ces deux routes dans le proxy inverse d'une instance publique. |
| `VIGIE_CLIENT_COUNT` | `0` | `1` compte, chaque jour, combien de clients différents lisent `/v1` (pas `/v1/health`), sous le premier mot de leur `User-Agent` (`HomeAssistant`, `okhttp`...). Les adresses restent en mémoire seulement, sous une clé tirée pour le jour et oubliée à minuit ; la base reçoit un compte par jour et par famille (table `client_usage`), ni adresse, ni en-tête, ni chemin. Lecture : `python -m app.client_usage` (dans le conteneur : `podman exec vigie-api python -m app.client_usage`). Un compte d'adresses est un ordre de grandeur, pas un nombre de personnes ([ADR 0085](decisions/0085-anonymous-count-of-the-clients-by-day.md)). Il lit l'adresse dans `X-Forwarded-For` : à n'activer que derrière un proxy qui la pose. |
| `VIGIE_STREAM_MAX_CONNECTIONS` | `500` | Le plus de connexions à `WS /v1/stream` ouvertes à la fois sur l'instance ; la suivante reçoit 503 avec `Retry-After`. `0` donne la valeur par défaut : le flux a toujours une borne. |
| `VIGIE_ENABLE_RAINVIEWER` | `1` ; `0` dans l'image Docker | `0` cesse d'interroger RainViewer (les champs radar de `/v1/point` restent inconnus). Son API gratuite est réservée à un usage personnel et pédagogique : mettez `0` sur une instance qui sert d'autres personnes. |
| `VIGIE_ENABLE_EMSC_REGIONAL` | `1` | `0` arrête la seconde requête d'EMSC, les séismes de magnitude 3 et plus des dernières 24 heures autour de la Méditerranée (latitude 27 à 52, longitude -12 à 46 ; [ADR 0076](decisions/0076-felt-earthquakes-around-the-mediterranean.md)) : la carte, les listes et `GET /v1/earthquakes?min_magnitude=3` ne montrent alors que les séismes de 4,5 et plus. Au plus 288 requêtes et environ 0,8 Mo par jour. |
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
| `VIGIE_EMMA_GEOMETRIES` | aucune | Chemin d'un GeoJSON compressé des formes MeteoAlarm `EMMA_ID` que vous avez fabriqué vous-même (`python tools/build_geometries.py --emma` ; par défaut `app/data/local/emma_id.geojson.gz` est lu s'il existe). Il permet de rattacher à un point les vigilances qui ne nomment leur zone que par des codes `EMMA_ID`. Non incluses dans le dépôt : voir [`SOURCES.md`](../SOURCES.md). |
| `VIGIE_WMO_SOURCES` | `verified` | Quels services nationaux du registre de l'OMM sont lus pour les pays qui n'ont pas de source propre : `verified` (seulement ceux dont les conditions propres ont été lues et permettent de les relayer), `all` (tous ceux qui ne sont pas exclus, pour une instance que son propriétaire est seul à utiliser) ou `off`. Une valeur inconnue vaut `verified`. Voir [« Plus de pays, par le registre de l'OMM »](api.fr.md#plus-de-pays-par-le-registre-de-lomm). |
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
| `VIGIE_RAIN_MODEL_SHADOW` | `0` | `1` calcule, à chaque image radar, la pluie au sol et les chances de pluie sur 90 minutes aux pluviomètres publics de France métropolitaine, **en ombre** : rangées 30 jours dans `rain-shadow/`, à côté de la base, montrées à personne, pour être comparées à ce que les pluviomètres ont mesuré ([ADR 0113](decisions/0113-learned-rain-in-shadow.md)). Demande `VIGIE_METEO_GATEWAY_URL` (une passerelle vigie-meteo avec `METEO_RAIN_MODEL_SHADOW=1`) et la clé des stations, dont le paquet est alors demandé toutes les 6 minutes, toute la journée. |
| `VIGIE_RAIN_ALOFT_SHADOW` | `0` | Avec le réglage précédent, `1` calcule chaque image une seconde fois avec le relief, le vent, l'humidité et les nuages en altitude (GFS de la NOAA, environ 300 Mo par jour), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne ([ADR 0114](decisions/0114-terrain-and-air-above-in-the-learned-rain.md)). |
| `VIGIE_RAIN_FORECASTS_SHADOW` | `0` | Avec `VIGIE_RAIN_MODEL_SHADOW`, `1` recalcule les chances de pluie des 90 prochaines minutes avec ce que prévoient deux modèles, AROME-PI (par la même passerelle) et ICON-D2-RUC du DWD (environ 150 Mo par jour), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne ([ADR 0115](decisions/0115-two-rain-forecasts-in-the-learned-rain.md)). |
| `VIGIE_RAIN_TOGETHER_SHADOW` | `0` | Avec les trois réglages précédents, `1` calcule encore une fois les chances de pluie, en tenant compte à la fois du relief, de l'air en altitude, des deux prévisions et de l'évolution des averses qui approchent (elles grossissent ou s'affaiblissent), **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne, sans requête de plus ([ADR 0117](decisions/0117-the-three-additions-at-once-in-the-learned-rain.md)). Demande une passerelle vigie-meteo dont le fichier contient `change`. |
| `VIGIE_RAIN_SIX_HOURS_SHADOW` | `0` | Avec `VIGIE_RAIN_FORECASTS_SHADOW` et la carte de pluie prévue (`VIGIE_METEOFRANCE_API_KEY`), `1` calcule les chances de pluie de cinq fenêtres de plus, de 90 minutes à 6 heures, **en ombre** aussi : écrit dans les mêmes fichiers, montré à personne. Il lit le reste des calculs d'AROME-PI et d'ICON-D2-RUC (environ 250 Mo de plus par jour chez le DWD) et quelques heures d'AROME sur le portail de Météo-France (environ 100 requêtes par jour) ([ADR 0118](decisions/0118-the-learned-rain-up-to-six-hours.md)). |
| `VIGIE_LIGHTNING_SHADOW` | `0` | `1` lit, toutes les cinq minutes, les éclairs vus par Meteosat sur la France et ses abords, sur le GeoServer public du DWD, **en ombre** : rangés 30 jours dans `lightning-shadow/`, à côté de la base, montrés à personne, pour savoir si la source est fiable et avec quel retard ([ADR 0064](decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md)). Aucune clé ; 576 requêtes par jour. Avec `VIGIE_LIGHTNING=1` en plus, la dernière heure est servie (`GET /v1/lightning/recent`). |
| `VIGIE_LIGHTNING` | `0` | `1` sert les éclairs de la dernière heure que lit `VIGIE_LIGHTNING_SHADOW=1` : `GET /v1/lightning/recent` ([ADR 0137](decisions/0137-the-lightning-of-the-last-hour-for-the-map.md)). Aucune requête de plus à la source ; seule, elle ne fait rien. Coupée, la route n'existe pas. |
| `VIGIE_DAILY_MINIMUM_SHADOW` | `0` | `1` calcule, quatre fois par jour, la température la plus basse de chacun des trois jours suivants à 279 stations publiques de France métropolitaine, apprise sur ce que prévoient quatre modèles, **en ombre** : rangée 120 jours dans `daily-minimum-shadow/`, à côté de la base, montrée à personne, pour être comparée à ce que les stations ont mesuré ([ADR 0116](decisions/0116-learned-daily-minimum-in-shadow.md)). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` : 24 requêtes par jour à chacun, aucune à l'API publique. |
| `VIGIE_RAIN_MEAN` | `0` | `1` fait dire la pluie de demain au cinquième jour, en France, par plusieurs modèles : leur moyenne dit s'il pleut, le modèle servi jusque-là combien ([ADR 0125](decisions/0125-the-rain-of-the-next-days-told-by-several-models.md), en anglais). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` : une requête de plus par lieu et par heure, aucune à l'API publique. Quand l'un des modèles manque, les autres continuent jusqu'au troisième jour, sauf demain sans ICON-EU ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md), en anglais) ; sans réponse, la pluie est servie comme avant. À éteindre à la main au 1er juin : aucun été ne l'a prouvé. |
| `VIGIE_RAIN_MEAN_WEEK` | `0` | `1` continue du sixième au huitième jour, d'octobre à avril : la moyenne de l'IFS et de l'AIFS d'ECMWF dit s'il pleut de 8 h à 20 h ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md), en anglais). Seulement avec `VIGIE_RAIN_MEAN=1`, dont la requête prend un modèle de plus (`ecmwf_aifs025_single`) et trois jours de plus : aucune requête ne s'ajoute. À juger sur un hiver avant de l'allumer. |
| `VIGIE_RAIN_MEAN_SHADOW` | `0` | `1` calcule, quatre fois par jour, la pluie de chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par la moyenne simple de plusieurs modèles, **en ombre** : gardée avec ce que disait chaque modèle dans `rain-mean-shadow/` à côté de la base pendant 400 jours (environ 65 Mo), servie à personne, pour être comparée aux pluviomètres ([ADR 0121](decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md), en anglais). Demande les deux mêmes serveurs que la ligne précédente, le second avec aussi la chance de pluie d'`ecmwf_ifs025` : 24 requêtes par jour au premier, 48 au second, aucune à l'API publique. |
| `VIGIE_RAIN_SIX_SHADOW` | `0` | `1` calcule, quatre fois par jour, la chance de 0,2 mm et de 1 mm de pluie dans chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par un calcul appris sur six modèles, **en ombre** : gardée avec ce que disait chaque modèle et son âge dans `rain-six-shadow/` à côté de la base pendant 400 jours (environ 195 Mo), servie à personne, pour être comparée aux pluviomètres ([ADR 0122](decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md), en anglais). Demande les deux mêmes serveurs que la ligne précédente, le second avec aussi la pluie d'`ecmwf_aifs025_single` et de `cmc_gem_gdps_15km` (sans eux, il calcule avec les quatre autres) : 24 requêtes par jour au premier et 120 au second quand tous les modèles répondent, aucune à l'API publique. |
| `VIGIE_WIND_DIRECTION_MEAN` | `0` | `1` fait de la direction du vent des trois prochains jours, en France, la moyenne de trois modèles ([ADR 0133](decisions/0133-the-direction-of-the-wind-told-by-three-models.md), en anglais) ; la force et les rafales restent celles de Météo-France. Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a le vent d'`ecmwf_ifs` et de `dwd_icon_eu` : une requête de plus par lieu et par heure, aucune à l'API publique. Quand l'un des deux autres manque, le reste continue ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md), en anglais) ; sinon la direction est servie comme avant. |
| `VIGIE_GUST_MEAN` | `0` | `1` tire de trois modèles les rafales des deux prochains jours en France ([ADR 0145](decisions/0145-the-gusts-of-the-next-two-days-told-by-three-models.md), en anglais). Une rafale forte annoncée par les modèles de Météo-France n'est jamais baissée. Mêmes besoins et même unique requête que `VIGIE_WIND_DIRECTION_MEAN`, pour les deux ensemble. Quand l'un des deux autres manque, le reste continue ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md), en anglais) ; sinon les rafales sont servies comme avant. |
| `VIGIE_ICON_CERTAINTY_FILE` | aucun | À l'essai : le fichier du programme `sidecars/scenario_share`, lancé une fois par jour à côté de l'API. Avec lui, `icon_certainty` dit à quel point les 51 scénarios d'ECMWF sont d'accord avec l'icône du quatrième au treizième jour en France ([ADR 0151](decisions/0151-an-icon-says-when-the-scenarios-disagree.md), en anglais). Aucune requête de l'API ; au-delà de 36 heures sans nouveau calcul, rien n'est dit. |
| `VIGIE_TEMPERATURE_MEAN` | `0` | `1` fait de la température dans deux et trois jours, en France, d'octobre à avril, la moyenne de quatre modèles ([ADR 0129](decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md), en anglais). Demande `VIGIE_METEO_GATEWAY_URL` et un Open-Meteo à soi (`VIGIE_OPEN_METEO_FORECAST_URL`) qui a `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` et, comme remplaçant, `ecmwf_aifs025_single` : une requête de plus par lieu et par heure, aucune à l'API publique. Quand un modèle manque, le reste continue ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md), en anglais) ; sans ceux de Météo-France, ou s'il en reste trop peu, la température est servie comme avant. |
| `VIGIE_TEMPERATURE_MEAN_LATER` | `0` | `1` continue avec le quatrième et le cinquième jour, la moyenne de l'IFS et de l'AIFS d'ECMWF ([ADR 0146](decisions/0146-the-temperature-in-four-and-five-days-told-by-two-models.md), en anglais). Seulement avec `VIGIE_TEMPERATURE_MEAN=1`, dont la requête prend un nom de plus (`best_match`) et deux jours de plus : aucune requête ne s'ajoute. Une gelée de la prévision servie n'est jamais adoucie. |
| `VIGIE_TEMPERATURE_MEAN_WEEK` | `0` | `1` continue du sixième au huitième jour, par les deux mêmes modèles et avec la même garde ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md), en anglais). Seulement avec `VIGIE_TEMPERATURE_MEAN_LATER=1`, dont la requête prend trois jours de plus : aucune requête ne s'ajoute. À juger sur un hiver avant de l'allumer. |
| `VIGIE_TEMPERATURE_MEAN_SHADOW` | `0` | `1` calcule, quatre fois par jour, la température de chaque heure des cinq jours suivants aux mêmes 279 stations comme la moyenne de sept modèles ramenés à l'altitude de la station, **en ombre** : gardée avec ce que disait chaque modèle, son âge et ce que Vigie sert dans `temperature-mean-shadow/` à côté de la base pendant 500 jours (environ 780 Mo), servie à personne, pour être comparée aux thermomètres ([ADR 0124](decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md), en anglais). Demande les deux mêmes serveurs, le premier avec aussi la température d'`ukmo_global_deterministic_10km`, le second avec celle d'`ecmwf_aifs025_single` et de `cmc_gem_gdps_15km` (sans eux, la moyenne est celle des quatre autres et s'arrête le quatrième jour) : 48 requêtes par jour au premier et 144 au second quand tous les modèles répondent, aucune à l'API publique. |
| `VIGIE_TEMPERATURE_MEAN_MODELS` | les sept de l'ADR | Les modèles de cette moyenne, par leurs noms chez Open-Meteo séparés par des virgules, quatre au moins. `meteofrance_seamless` et `ukmo_global_deterministic_10km` sont lus à la passerelle. |
| `VIGIE_NEAR_STATIONS_SHADOW` | `0` | `1` calcule, huit fois par jour, la température de chacune des 24 heures suivantes à 150 stations publiques de France métropolitaine, corrigée par l'erreur récente de la prévision aux stations proches, **en ombre** : gardée avec ce que Vigie sert et ce qui a été mesuré dans `near-stations-shadow/` à côté de la base pendant 400 jours (environ 290 Mo), servie à personne ([ADR 0126](decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md), en anglais). Demande la passerelle vigie-meteo et la clé des stations de Météo-France : 168 requêtes par jour à la première et 24 aux secondes, aucune à l'API publique d'Open-Meteo. Les corrections arrivent au bout d'une semaine. |
| `VIGIE_CLOUD_IMAGE` | `0` | `1` prend les nuages de maintenant, en France métropolitaine, sur l'image de Meteosat, qui s'efface devant la prévision en quatre heures ([ADR 0134](decisions/0134-the-clouds-of-now-seen-by-meteosat.md), en anglais). Une image est lue toutes les 15 minutes pour tout le monde (96 requêtes par jour à EUMETSAT, environ 1 Mo). Demande la passerelle vigie-meteo (son radar dit où il fait sec) et la clé des stations de Météo-France (elles disent où il y a de la brume). La nuit, elle ajoute des nuages mais ne dégage pas un ciel que la prévision dit couvert. Quand l'image manque ou a plus de 50 minutes, les réponses sont celles d'avant. |
| `VIGIE_CLOUD_IMAGE_SHADOW` | `0` | `1` lit la même image et garde, chaque heure, à 117 stations qui mesurent la couverture nuageuse, ce qui est servi et ce que l'image changerait, **en ombre** : `cloud-image-shadow/` à côté de la base pendant 400 jours (environ 40 Mo), servi à personne. Mêmes besoins, et 72 requêtes de plus par jour à la passerelle. Les deux peuvent marcher ensemble : une seule image est lue. |
| `VIGIE_PREALERT_TR` | `0` | `1` lance le **pilote de pré-alerte non officielle pour la Turquie** ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) et son avenant) : chaque nouveau run des données ouvertes de l'ECMWF (2 par jour, 144 requêtes au miroir de l'ECMWF sur AWS, environ 110 Mo) devient un niveau par province, enregistré dans la base et servi par la route **expérimentale** `GET /v1/experimental/prealert?lat=&lon=` (un essai pour des testeurs, **pas une vigilance officielle** ; 404 si coupé). Coupé, rien n'est téléchargé. Demande `eccodes`, facultatif (dans l'image Docker ; sinon `pip install .[prealert]`). |
| `VIGIE_FIRMS_REFRESH_MINUTES` | `60` | Durée pendant laquelle une lecture des feux est gardée avant la vérification suivante, de 10 à 360. FIRMS écrit ses fichiers une fois par heure : 30 minutes coûtent plus de requêtes (134 par jour contre 86) et pas un octet de plus (`docs/data-sources.md`). Une fois la lecture du démarrage faite, si personne ne demande, rien n'est lu. |
| `VIGIE_CANDHIS_API_KEY` | _(vide)_ | La clé d'accès de l'API CANDHIS (Cerema), demandée par courriel à l'équipe Candhis : elle fait répondre à `GET /v1/surf/spots/{id}/buoy` la dernière mesure de la bouée de houle la plus proche (trois requêtes par heure au plus, quel que soit le nombre de clients ; la clé passe dans un en-tête, jamais dans une adresse, et n'est jamais montrée). Sans elle, cette route dit `not_configured` et `GET /v1/health` liste la source dans `disabled_sources`. Une valeur qui n'a pas la forme d'une clé (8-4-4-4-12 chiffres hexadécimaux) n'est pas utilisée. |
| `VIGIE_KNMI_API_KEY` | _(vide)_ | Une clé de l'Open Data API de la KNMI Data Platform (une clé enregistrée, demandée sur developer.dataplatform.knmi.nl) : les vigilances des Pays-Bas viennent alors du KNMI lui-même (ses avertissements publics, avec leurs polygones), MeteoAlarm prenant le relais quand le KNMI ne répond pas (six requêtes par heure au plus, et seulement tant que les Pays-Bas sont demandés), et `GET /v1/stations/wind` lit le vent à 10 minutes des stations néerlandaises (`knmi_stations`, ADR 0065 ; trois requêtes toutes les 10 minutes, quel que soit le nombre de clients). La clé passe dans un en-tête vers l'API seulement, jamais dans une adresse, et n'est jamais montrée. Sans elle, MeteoAlarm répond pour les Pays-Bas, les stations néerlandaises sont éteintes et `GET /v1/health` liste les deux sources dans `disabled_sources`. |
| `VIGIE_METEO_GATEWAY_URL` | _(vide)_ | L'adresse d'une passerelle [vigie-meteo](https://github.com/Axellum/vigie-meteo) auto-hébergée (`http://hôte:port`). En France, elle donne la pluie de l'heure à venir par Météo-France PIAF, au pas de 5 minutes (`rain_nowcast.rate_5m_mm_h`, la ligne `RAIN5M` de la trame), au lieu des pas de 15 minutes d'Open-Meteo ; quand la passerelle n'a pas l'heure complète pour un point, la pluie d'Open-Meteo reste. Avec elle, un point en France reçoit aussi ses conditions actuelles, sa pluie à 15 minutes et ses quatre premiers jours des modèles Météo-France AROME et ARPEGE par la même passerelle (`VIGIE_METEO_GATEWAY_WEATHER`), la pression et le code météo venant d'ARPEGE, et la mosaïque radar de Météo-France en tuiles (`GET /v1/radar/france`). Sans elle, `GET /v1/health` liste les sources dans `disabled_sources`. Une valeur qui n'est pas une adresse http(s) n'est pas utilisée. |
| `VIGIE_METEO_GATEWAY_WEATHER` | `1` | `0`, `false`, `no` ou `off` garde les conditions actuelles et les jours de la France sur l'API publique d'Open-Meteo même avec `VIGIE_METEO_GATEWAY_URL` définie (la pluie PIAF reste). L'API publique d'Open-Meteo reste aussi la source de la probabilité de pluie, des jours après le quatrième et de la nébulosité horaire en France, et la réponse pour tout point hors de la France métropolitaine et de la Corse. |
| `VIGIE_SURF_WIND_METEOFRANCE` | `1` | `0`, `false`, `no` ou `off` laisse à Open-Meteo le vent des spots de surf, de leurs activités et de leurs lignes pour les écrans. Par défaut, là où la passerelle donne la météo de la France (les deux lignes ci-dessus), leurs 72 prochaines heures sont celles de la météo du même lieu ([ADR 0152](decisions/0152-the-wind-of-a-beach-is-that-of-the-weather.md), en anglais). Aucune requête à un fournisseur dans les deux cas. |
| `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES` | `1024` | Nombre maximal d'entrées de prévision fine à `0,01°` gardées en cache pour la passerelle (au moins `2` ; deux entrées par nœud, `now` et `daily`, soit jusqu'à 512 nœuds fins simultanés pour `1024`, isolés du cache des mailles de `0,05°`) lors des lectures `GET /v1/point?forecast_grid=0.01` en France métropolitaine et en Corse ([ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md)). |
| `VIGIE_FINE_FORECAST_NEW_NODES_PER_HOUR` | la moitié des nœuds que tient le cache fin (`256`) | Nombre de nœuds de `0,01°` que le cache fin ne tient pas encore et qui sont lus à la passerelle sur une heure glissante (`0` : aucun). Au-delà, un nouveau nœud reçoit la prévision de sa maille de `0,05°`, sans erreur, et `forecast_grid_deg` de la réponse dit `0.05` ; un nœud déjà tenu reste rafraîchi à son nœud ([ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md), amendement du 19/12/2026). |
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
| `VIGIE_KEPT_ANSWERS` | `1` | La dernière réponse de 22 sources de vigilances, d'avalanches, de cyclones et de bulletins sans second fournisseur (vigilance de Météo-France et ses flux d'outre-mer, Vigicrues, les bulletins d'avalanches, MeteoAlarm et les services nationaux d'alertes, le NHC, le JTWC, les centres d'alerte aux tsunamis, GDACS, les pollens d'Atmo, Madininair, les avis de l'ASNR) est gardée dans la table `collector_kept` de `VIGIE_DB_PATH` et relue seulement quand la source échoue sans rien en mémoire, après un redémarrage : elle est servie `stale`, avec l'âge de sa lecture, jusqu'à 6 heures (36 heures pour les bulletins d'avalanches, 48 heures pour les pollens et les sargasses, 7 jours pour les avis de l'ASNR). Jamais une clé qui nomme une position ; au plus 2 Mo par ligne et 64 Mo en tout ([ADR 0099](decisions/0099-last-answers-of-sources-kept-for-a-restart.md) (en anglais)). `0`, `false`, `no` ou `off` les garde en mémoire seulement. |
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
rythme de chaque source, un budget d'appels ; voir [`docs/architecture.fr.md`](architecture.fr.md) et
[`docs/data-sources.fr.md`](data-sources.fr.md)). `tests/test_call_sobriety.py` rejoue une journée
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
plus quand c'est calme, 6 en crue. [`docs/data-sources.fr.md`](data-sources.fr.md) donne les mesures.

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
