# La météo des villes : `GET /v1/towns/weather`

*[Read this page in English](towns-weather.md)*

Le contrat de la réponse ([ADR 0052](decisions/0052-weather-of-the-towns.md) (en anglais)). Le code est `app/services/towns_weather.py`, les
tests sont `tests/test_towns_weather.py`. Tout changement d'un champ, de son ordre ou de son sens met à jour cette page, le code et les tests
dans le même changement.

## À quoi elle sert

Une carte qui nomme des villes (le site, l'appli Android, la carte de Home Assistant) dessine une pastille par ville : le ciel, la température, la pluie,
un vent fort. Jusqu'ici, chaque ville était lue une maille à la fois quand elle entrait dans la vue (`GET /v1/points`). Cette réponse donne les
mêmes champs pour une **liste fixe de 2 632 villes** en une seule requête, lue avant que quiconque la demande. Un client dessine les villes de la liste qui sont
dans la vue, et garde `GET /v1/points` pour un lieu que la liste ne contient pas.

## Requête

```
GET /v1/towns/weather
If-None-Match: "<the ETag of the answer the client holds>"   (optional)
```

Aucun paramètre. La réponse est la même pour tous les clients.

| En-tête de la réponse | Valeur |
| --- | --- |
| `Content-Type` | `application/json` |
| `ETag` | une étiquette forte des octets (`"` + 32 chiffres hexadécimaux + `"`) ; elle change quand une lecture ou `stale` change |
| `Cache-Control` | `public, max-age=300, stale-while-revalidate=3600` |

Avec un `If-None-Match` qui désigne l'étiquette courante (ou `*`), la réponse est `304 Not Modified`, sans corps et avec les mêmes en-têtes.

## Réponse

```json
{
  "status": "ok",
  "generated_utc": 1795936500,
  "generated_at": "2026-11-29T07:15:00Z",
  "stale": false,
  "count": 2632,
  "read_count": 2632,
  "grid_deg": 0.05,
  "fields": ["id", "name", "name_fr", "country", "lat", "lon", "population",
             "source", "time_utc", "temp_c", "weather_code", "is_day", "wind_kmh", "wind_dir_deg", "gust_kmh", "rain_1h_mm", "rain_3h_mm"],
  "units": {"temp_c": "°C", "wind_kmh": "km/h", "gust_kmh": "km/h", "wind_dir_deg": "degree", "rain_1h_mm": "mm", "rain_3h_mm": "mm", "time_utc": "s"},
  "sources": {
    "meteofrance": "Source: Météo-France, modèles AROME et ARPEGE (https://portail-api.meteofrance.fr), through an Open-Meteo server ...",
    "open-meteo": "Weather data by Open-Meteo.com (https://open-meteo.com/)"
  },
  "towns": [
    ["ne-Q1490", "Tokyo", null, "JP", 35.687, 139.7495, 35676000, "open-meteo", 1795936500, 11.1, 0, true, 10.5, 333, 46.4, 0.0, 0.0],
    ["fr-75056", "Paris", null, "FR", 48.857, 2.352, 2103778, "meteofrance", 1795936500, 4.0, 53, false, 8.2, 165, 18.4, 0.0, 1.3]
  ],
  "note": "The weather of a fixed list of towns ... Not for safety.",
  "attribution": "Source: Météo-France, modèles AROME et ARPEGE ... | Weather data by Open-Meteo.com (https://open-meteo.com/) | Towns: chosen by Vigie from ..."
}
```

| Champ | Sens |
| --- | --- |
| `status` | `ok` une fois lue. `pending` avant la première lecture, après un démarrage sans rien sur le disque : les villes sont listées, leur météo est `null`, et une lecture a commencé. `not_configured` : l'instance n'a ni la passerelle (`VIGIE_METEO_GATEWAY_URL`) ni un Open-Meteo auto-hébergé (`VIGIE_OPEN_METEO_FORECAST_URL` qui n'est pas `open-meteo.com`) ; les villes sont listées avec une météo `null` |
| `generated_utc`, `generated_at` | Quand la dernière lecture s'est terminée (secondes Unix, ISO 8601 UTC) ; `null` avant la première |
| `stale` | `true` quand la lecture la plus récente a plus de 30 minutes (les instances n'ont pas répondu : une lecture a été manquée) |
| `count` | Le nombre de lignes (toutes les villes de la liste, toujours) |
| `read_count` | Le nombre de lignes qui ont une lecture |
| `grid_deg` | Le pas de la grille météo : une ville est lue au nœud où elle tombe, et deux villes d'un même nœud partagent une seule lecture |
| `fields` | Les colonnes de chaque ligne de `towns`, dans cet ordre (plus bas) |
| `units` | L'unité de chaque colonne qui en a une |
| `sources` | Le crédit de chaque source qui a donné une lecture dans cette réponse, avec pour clé la valeur de la colonne `source` |
| `towns` | Une ligne par ville, **la plus peuplée d'abord** |
| `note` | Ce que la réponse est, et ce qu'elle n'est pas |
| `attribution` | Les crédits à afficher avec les données : chaque source qui a répondu, puis la liste des villes |

### Les colonnes d'une ligne

| # | Colonne | Type | Sens |
| --- | --- | --- | --- |
| 0 | `id` | chaîne | `fr-<code INSEE>` pour une commune de France, `ne-<identifiant Wikidata>` pour un lieu de Natural Earth (sinon `ne-<nom>-<pays>`). Stable d'une réponse à l'autre |
| 1 | `name` | chaîne | Le nom tel que la source l'écrit (le nom officiel de la commune ; le `NAME` de Natural Earth) |
| 2 | `name_fr` | chaîne ou null | Le nom français de Natural Earth quand il diffère de `name` ; `null` sinon (toujours `null` pour une commune) |
| 3 | `country` | chaîne | ISO 3166-1 alpha-2. Les départements d'outre-mer ont leur propre code (`GP`, `MQ`, `GF`, `RE`, `YT`) |
| 4 | `lat` | nombre | La position de la ville (la mairie pour une commune), 4 décimales au plus |
| 5 | `lon` | nombre | |
| 6 | `population` | entier ou null | La population que donne la source (celle de la commune ; le `POP_MAX` de Natural Earth, sa propre estimation de l'agglomération) |
| 7 | `source` | chaîne ou null | `meteofrance` (la passerelle, modèles de Météo-France, France métropolitaine et Corse) ou `open-meteo` (l'Open-Meteo auto-hébergé, ailleurs) ; `null` quand aucune lecture n'est arrivée jusqu'à la ville |
| 8 | `time_utc` | entier ou null | L'heure des conditions (secondes Unix ; le `current.time` d'Open-Meteo, un quart d'heure) |
| 9 | `temp_c` | nombre ou null | Température à 2 m, °C, 1 décimale |
| 10 | `weather_code` | entier ou null | Code météo OMM, tel qu'Open-Meteo le donne |
| 11 | `is_day` | booléen ou null | Jour ou nuit au nœud |
| 12 | `wind_kmh` | nombre ou null | Vent moyen à 10 m, km/h, 1 décimale |
| 13 | `wind_dir_deg` | entier ou null | D'où vient le vent, en degrés (0 à 359) |
| 14 | `gust_kmh` | nombre ou null | Rafale à 10 m, km/h, 1 décimale |
| 15 | `rain_1h_mm` | nombre ou null | Pluie de l'heure en cours (le cumul horaire qui se termine à la prochaine heure pleine), mm, 2 décimales |
| 16 | `rain_3h_mm` | nombre ou null | Pluie des trois heures qui commencent au début de l'heure en cours (l'heure en cours et les deux suivantes), mm, 2 décimales : la somme de trois cumuls horaires, chacun tel que `GET /v1/points` le donne (jamais sous zéro, 2 décimales). C'est la somme que les cartes additionnent pour la pluie d'une pastille à « maintenant » (`sumOf(next3)` du site, `next3` de la carte), **pas** la pluie des 60 prochaines minutes que le site et la carte calculent à partir des intensités à 5 minutes une fois la maille en main. `null` quand une des trois heures n'a pas de cumul : aucun zéro ne tient lieu d'une heure que personne n'a donnée, et une carte qui la compte pour 0 afficherait un nombre plus petit |

Une valeur que la source n'a pas donnée, ou qu'elle a donnée dans une autre unité, vaut `null` : rien n'est converti, estimé ni copié d'un voisin.
Les colonnes 7 à 16 valent toutes `null` ensemble quand aucune lecture n'est arrivée jusqu'à la ville. Quand un lot échoue, ses villes gardent leur lecture précédente
avec son propre `time_utc` : les lignes d'une même réponse peuvent donc avoir des heures différentes.

Un client lit une ligne par la position du nom dans `fields`, pas par un indice fixe : une colonne peut être **ajoutée à la fin** sans préavis ;
une colonne n'est jamais retirée, renommée ni déplacée sans un nouvel ADR.

## Quand elle change

Toutes les 15 minutes, à H + 7, H + 22, H + 37 et H + 52 minutes, quand le planificateur est en marche (`VIGIE_SCHEDULER=1`), et seulement si un visiteur a demandé
la réponse dans la dernière journée (le bloc `current` des instances avance par quarts d'heure, [ADR 0089](decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md) (en anglais)).
Sans le planificateur, une réponse de plus de 15 minutes est relue en arrière-plan quand on la demande, et servie telle quelle
en attendant. Un client peut la demander toutes les 5 minutes (`max-age`) avec `If-None-Match` : un 304 coûte quelques centaines d'octets.

## Taille

2 632 lignes : environ 305 Ko de JSON et 90 Ko compressés en gzip (calculé le 18/12/2026 d'après la taille moyenne d'une ligne de la réponse de ce
jour, 252 461 octets pour 2 165 lignes ; non mesuré sur une réponse réelle). La liste elle-même est `app/data/towns.json.gz` (62 Ko), refaite par
`tools/build_towns.py` à partir de deux fichiers épinglés et des tuiles du fond de carte (voir `SOURCES.md`, `towns_list`).

## Les lignes qui viennent du fond de carte

Les 2 165 premières lignes sont les villes de l'[ADR 0052](decisions/0052-weather-of-the-towns.md) (en anglais) : les communes de France d'au moins
10 000 habitants et les grandes villes de Natural Earth, la plus peuplée d'abord. Les 467 suivantes (`id` commençant par `bm-`, `population` nulle)
sont des lieux que le fond de carte du site nomme, ajoutés par l'[ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) (en anglais)
pour les mailles qu'une carte demande et que la liste n'avait pas : une carte qui dessine la météo d'une ville lit sa maille ici quand elle y est, et par
`GET /v1/points` sinon. Une ligne `bm-` est là où la carte dessine le lieu : ce peut être une ville que la liste a déjà, à quelques kilomètres et dans la
maille voisine (Londres, Marseille) ; un client qui dessine une pastille par ville de la liste laisse de côté les lignes `bm-`. Un lieu lu à la maille de
deux zooms de la carte a deux lignes (`bm-<id>`, `bm-<id>-2`).

## Ce qu'elle n'est pas

Une prévision de modèle des conditions du moment à un nœud de grille d'environ 5 km, pas une mesure à la ville, et **pas pour la sécurité**. Les vigilances
officielles sont dans `GET /v1/vigilances` ; la prévision complète d'un lieu est `GET /v1/point` ou `GET /v1/points`.
