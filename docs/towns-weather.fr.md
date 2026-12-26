# La météo des villes : `GET /v1/towns/weather`

*[Read this page in English](towns-weather.md)*

Le contrat de la réponse ([ADR 0052](decisions/0052-weather-of-the-towns.md) (en anglais)). Le code est `app/services/towns_weather.py`, les
tests sont `tests/test_towns_weather.py`. Tout changement d'un champ, de son ordre ou de son sens met à jour cette page, le code et les tests
dans le même changement.

## À quoi elle sert

Une carte qui nomme des villes (le site, l'appli Android, la carte de Home Assistant) dessine une pastille par ville : le ciel, la température, la pluie,
un vent fort. Jusqu'ici, chaque ville était lue une maille à la fois quand elle entrait dans la vue (`GET /v1/points`). Cette réponse donne les
mêmes champs pour une **liste fixe de 3 832 villes** en une seule requête, lue avant que quiconque la demande. Un client dessine les villes de la liste qui sont
dans la vue, et garde `GET /v1/points` pour un lieu que la liste ne contient pas. La liste contient aussi les **plages et les domaines skiables
de France** (3 875 lignes, [ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md), en anglais), lus comme les villes : une carte peut les dessiner comme elle dessine une ville et proposer,
au toucher, leur météo ou leur propre page (`kind`, `place_id`, plus bas).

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
| `Cache-Control` | `public, max-age=300, stale-while-revalidate=900` |

Avec un `If-None-Match` qui désigne l'étiquette courante (ou `*`), la réponse est `304 Not Modified`, sans corps et avec les mêmes en-têtes.

## Réponse

```json
{
  "status": "ok",
  "generated_utc": 1795936500,
  "generated_at": "2026-11-29T07:15:00Z",
  "stale": false,
  "oldest_time_utc": 1795935600,
  "count": 7707,
  "read_count": 7707,
  "grid_deg": 0.05,
  "fields": ["id", "name", "name_fr", "country", "lat", "lon", "population",
             "source", "time_utc", "temp_c", "weather_code", "is_day", "wind_kmh", "wind_dir_deg", "gust_kmh", "rain_1h_mm", "rain_3h_mm", "grid_lat", "grid_lon",
             "kind", "place_id"],
  "units": {"temp_c": "°C", "wind_kmh": "km/h", "gust_kmh": "km/h", "wind_dir_deg": "degree", "rain_1h_mm": "mm", "rain_3h_mm": "mm", "time_utc": "s", "grid_lat": "degree", "grid_lon": "degree"},
  "sources": {
    "meteofrance": "Source: Météo-France, modèles AROME et ARPEGE (https://portail-api.meteofrance.fr), through an Open-Meteo server ...",
    "open-meteo": "Weather data by Open-Meteo.com (https://open-meteo.com/)"
  },
  "towns": [
    ["ne-Q1490", "Tokyo", null, "JP", 35.687, 139.7495, 35676000, "open-meteo", 1795936500, 11.1, 0, true, 10.5, 333, 46.4, 0.0, 0.0, 35.7, 139.75, "town", null],
    ["fr-75056", "Paris", null, "FR", 48.857, 2.352, 2103778, "meteofrance", 1795936500, 4.0, 53, false, 8.2, 165, 18.4, 0.0, 1.3, 48.85, 2.35, "town", null],
    ["ski-abries-ebfb", "Abriès", null, "FR", 44.8013, 6.9511, null, "meteofrance", 1795936500, -3.2, 3, false, 6.1, 290, 14.0, 0.0, 0.0, 44.8, 6.95, "ski_area", "ski-abries-ebfb"],
    ["beach-aber-ar-biliou-73d0", "Aber ar Biliou", null, "FR", 48.6835, -3.9247, null, "meteofrance", 1795936500, 8.4, 61, false, 24.5, 240, 51.1, 0.4, 1.9, 48.7, -3.9, "beach", "beach-aber-ar-biliou-73d0"]
  ],
  "note": "The weather of a fixed list of towns ... Not for safety.",
  "attribution": "Source: Météo-France, modèles AROME et ARPEGE ... | Weather data by Open-Meteo.com (https://open-meteo.com/) | Towns: chosen by Vigie from ..."
}
```

La météo des deux dernières lignes de l'exemple est inventée pour l'exemple ; leurs autres colonnes sont celles de la liste.

| Champ | Sens |
| --- | --- |
| `status` | `ok` une fois lue. `pending` avant la première lecture, après un démarrage sans rien sur le disque : les villes sont listées, leur météo est `null`, et une lecture a commencé. `not_configured` : l'instance n'a ni la passerelle (`VIGIE_METEO_GATEWAY_URL`) ni un Open-Meteo auto-hébergé (`VIGIE_OPEN_METEO_FORECAST_URL` qui n'est pas `open-meteo.com`) ; les villes sont listées avec une météo `null` |
| `generated_utc`, `generated_at` | Quand la dernière lecture s'est terminée (secondes Unix, ISO 8601 UTC) ; `null` avant la première |
| `stale` | `true` quand la lecture **la plus récente** de la réponse a plus de 60 minutes (les instances n'ont pas répondu : une lecture a été manquée ; entre deux lectures elle a au plus environ 49 minutes). Elle ne dit rien d'un lot qui échoue en continu pendant que les autres sont lus : `stale` reste `false`, et ses villes gardent leur lecture pendant une lecture manquée et sont servies sans météo dès la deuxième (plus bas, [ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md) (en anglais)). **Un client qui a besoin de l'âge d'une ville lit le `time_utc` de sa ligne** (colonne 8), pas `stale` |
| `oldest_time_utc` | Le plus ancien `time_utc` des lignes (secondes Unix) : l'heure de la ville qui attend sa nouvelle lecture depuis le plus longtemps ; `null` quand aucune ville n'a de lecture (une lecture trop vieille pour être servie, plus bas, compte pour aucune). Une heure, pas un âge, donc la réponse et son étiquette ne changent pas avec l'horloge : l'âge est l'heure actuelle moins celle-ci. Un client qui veut « rien ici n'a plus de N minutes » la compare à l'horloge ; celui qui veut l'âge d'une ville lit le `time_utc` de sa ligne |
| `count` | Le nombre de lignes (toutes les lignes de la liste, toujours, plages et domaines compris ; `towns_weather.towns` de `GET /v1/health`) |
| `read_count` | Le nombre de **lignes** qui ont une lecture. Deux villes d'un même nœud de la grille se partagent une lecture et comptent toutes les deux (2 165 le 18/12/2026). Ce n'est pas le nombre de lectures : `towns_weather.read` de `GET /v1/health` compte les lectures gardées, une par nœud et par source (1 933 ce jour-là) ; une lecture trop vieille pour être servie (plus bas) y compte encore, pas dans `read_count` |
| `grid_deg` | Le pas de la grille météo : une ville est lue au nœud où elle tombe, et deux villes d'un même nœud partagent une seule lecture |
| `fields` | Les colonnes de chaque ligne de `towns`, dans cet ordre (plus bas) |
| `units` | L'unité de chaque colonne qui en a une |
| `sources` | Le crédit de chaque source qui a donné une lecture dans cette réponse, avec pour clé la valeur de la colonne `source` |
| `towns` | Une ligne par ville, **la plus peuplée d'abord**, puis les lieux du fond de carte (plus bas), puis les domaines skiables et les plages de France (`kind`, plus bas) |
| `note` | Ce que la réponse est, et ce qu'elle n'est pas |
| `attribution` | Les crédits à afficher avec les données : chaque source qui a répondu, puis la liste des villes |

### Les colonnes d'une ligne

| # | Colonne | Type | Sens |
| --- | --- | --- | --- |
| 0 | `id` | chaîne | `fr-<code INSEE>` pour une commune de France, `ne-<identifiant Wikidata>` pour un lieu de Natural Earth (sinon `ne-<nom>-<pays>`), `bm-<id>` pour un lieu du fond de carte, et pour une plage ou un domaine l'identifiant de son catalogue (`beach-…`, `ski-…`, le même que `place_id`). Stable d'une réponse à l'autre |
| 1 | `name` | chaîne | Le nom tel que la source l'écrit (le nom officiel de la commune ; le `NAME` de Natural Earth) |
| 2 | `name_fr` | chaîne ou null | Le nom français de Natural Earth quand il diffère de `name` ; `null` sinon (toujours `null` pour une commune) |
| 3 | `country` | chaîne | ISO 3166-1 alpha-2. Les départements d'outre-mer ont leur propre code (`GP`, `MQ`, `GF`, `RE`, `YT`), comme les collectivités d'outre-mer pour une plage (`BL`, `MF`, `PM`) : à la différence de `GET /v1/beaches`, qui dit `FR` pour toute plage de France |
| 4 | `lat` | nombre | La position de la ville (la mairie pour une commune), 4 décimales au plus |
| 5 | `lon` | nombre | |
| 6 | `population` | entier ou null | La population que donne la source (celle de la commune ; le `POP_MAX` de Natural Earth, sa propre estimation de l'agglomération) ; `null` pour un lieu du fond de carte, une plage et un domaine |
| 7 | `source` | chaîne ou null | `meteofrance` (la passerelle, modèles de Météo-France, France métropolitaine et Corse) ou `open-meteo` (l'Open-Meteo auto-hébergé, ailleurs) ; `null` quand aucune lecture n'est arrivée jusqu'à la ville, ou quand sa lecture est trop vieille pour être servie (plus bas) |
| 8 | `time_utc` | entier ou null | L'heure des conditions (secondes Unix ; le `current.time` d'Open-Meteo, un quart d'heure) |
| 9 | `temp_c` | nombre ou null | Température à 2 m, °C, 1 décimale |
| 10 | `weather_code` | entier ou null | Code météo OMM, tel qu'Open-Meteo le donne |
| 11 | `is_day` | booléen ou null | Jour ou nuit au nœud |
| 12 | `wind_kmh` | nombre ou null | Vent moyen à 10 m, km/h, 1 décimale |
| 13 | `wind_dir_deg` | entier ou null | D'où vient le vent, en degrés (0 à 359) |
| 14 | `gust_kmh` | nombre ou null | Rafale à 10 m, km/h, 1 décimale |
| 15 | `rain_1h_mm` | nombre ou null | Pluie de l'heure en cours (le cumul horaire qui se termine à la prochaine heure pleine), mm, 2 décimales |
| 16 | `rain_3h_mm` | nombre ou null | Pluie des trois heures qui commencent au début de l'heure en cours (l'heure en cours et les deux suivantes), mm, 2 décimales : la somme de trois cumuls horaires, chacun arrondi à 2 décimales comme le fait `GET /v1/points`. C'est la somme que les cartes additionnent pour la pluie d'une pastille à « maintenant » (`sumOf(next3)` du site, `next3` de la carte), **pas** la pluie des 60 prochaines minutes que le site et la carte calculent à partir des intensités à 5 minutes une fois la maille en main. `null` sauf si les trois heures consécutives ont chacune un cumul qui est un nombre fini et pas négatif : un cumul absent, qui n'est pas un nombre ou qui est sous zéro rend toute la colonne `null`, jamais la somme des autres, et aucun zéro ne tient lieu d'une heure que personne n'a donnée (une carte qui la compte pour 0 afficherait un nombre plus petit ; `GET /v1/points` ramène un cumul négatif à 0, cette colonne dit `null` et laisse le lieu à `GET /v1/points`) |
| 17 | `grid_lat` | nombre ou null | Latitude du nœud de la grille météo (`grid_deg`) où la ville est lue, en degrés, 4 décimales au plus : **le nombre même que l'API a demandé à l'instance** pour cette ville. Deux villes d'un même nœud ont les deux mêmes nombres (et se partagent une lecture). Prendre le nœud ici plutôt que d'arrondir soi-même `lat` et `lon` : l'API arrondit au pair (Python) et le `Math.round` de JavaScript arrondit vers le haut, si bien qu'une ville sur un demi-pas tombe sur un autre nœud là-bas (22 des 2 165 villes, dont Dhaka, Surakarta, Ulan-Ude, Sousse et Bayonne : 1 933 nœuds distincts selon l'arrondi de l'API, 1 937 selon celui de JavaScript). C'est un fait de la ville, pas d'une lecture, donc il est là avant la première lecture ; `null` seulement pour une ville qu'aucune instance à nous ne lit (les mêmes villes dont `source` reste `null` pour toujours) |
| 18 | `grid_lon` | nombre ou null | Longitude de ce nœud, en degrés, 4 décimales au plus (`-180` à `180`) |
| 19 | `kind` | chaîne | Ce qu'est la ligne : `town` (une commune, un lieu de Natural Earth ou du fond de carte), `beach` ou `ski_area` (une plage ou un domaine skiable de France, [ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md)). Un fait de la liste, jamais `null` ; un client qui ne dessine que des villes garde les lignes de sorte `town` |
| 20 | `place_id` | chaîne ou null | Pour une `beach` ou un `ski_area`, son identifiant dans le catalogue de `GET /v1/beaches` (et de `GET /v1/beaches/map`) ou de `GET /v1/ski/areas` ; `null` pour une `town` |

Une valeur que la source n'a pas donnée, ou qu'elle a donnée dans une autre unité, vaut `null` : rien n'est converti, estimé ni copié d'un voisin.
Les colonnes 7 à 16 valent toutes `null` ensemble quand aucune lecture n'est arrivée jusqu'à la ville, ou quand sa lecture est trop vieille pour être servie (plus bas) ; les colonnes 17 et 18 (le nœud) sont connues sans lecture et ne valent `null` que pour une ville qu'aucune instance à nous ne lit ; les colonnes 19 et 20 sont des faits de la liste, là quoi qu'on ait lu. Quand un lot échoue, ses villes gardent leur lecture précédente
avec son propre `time_utc` : les lignes d'une même réponse peuvent donc avoir des heures différentes (`oldest_time_utc` donne la plus
ancienne), mais pas indéfiniment : une lecture de plus d'une heure (`STALE_S`) plus ancienne que la fin de la lecture qui a fait
la réponse (`generated_utc`) n'est pas servie, et les colonnes 7 à 16 de sa ville valent `null` jusqu'à ce qu'une lecture
l'atteigne de nouveau ([ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md) (en anglais)). Lue à H + 7 et H + 47, une ville garde sa météo pendant une
lecture manquée (49 minutes au plus quand la suivante arrive) et la perd à la deuxième (64 ou 69 minutes). L'âge est pris à la
lecture, pas avec l'horloge : la réponse et son étiquette ne changent toujours qu'avec une lecture ou `stale` ; tant que `stale`
vaut `false`, aucune ligne n'a deux heures. Une lecture dont le `time_utc` est antérieur à celui de la lecture
gardée pour son nœud (une instance revenue à une exécution plus ancienne) ne la remplace pas : aucune ville ne recule dans le temps
([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (en anglais)).

Un client lit une ligne par la position du nom dans `fields`, pas par un indice fixe : une colonne peut être **ajoutée à la fin** sans préavis ;
une colonne n'est jamais retirée, renommée ni déplacée sans un nouvel ADR.

## Quand elle change

Deux fois par heure, à H + 7 et H + 47 minutes, quand le planificateur est en marche (`VIGIE_SCHEDULER=1`), et seulement si un visiteur a demandé
la réponse dans la dernière journée ([ADR 0089](decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md) (en anglais), troisième changement ; c'était toutes les 15 minutes, à H + 7,
H + 22, H + 37 et H + 52, le 18/12/2026). La pluie d'une ville change à l'heure pleine et quand un modèle a une nouvelle exécution, pas
avec les quarts d'heure du `current` des instances : la lecture de H + 7 prend la nouvelle heure, celle de H + 47 l'exécution d'AROME
(Météo-France) de l'heure, qui arrive sur l'instance de la passerelle 33 à 43 minutes après son heure. Une demande fait relire la
réponse en arrière-plan, et la reçoit telle quelle en attendant, quand elle a plus de 30 minutes sans le planificateur et plus d'une
heure avec lui : ses lectures ne la laissent jamais vieillir autant, si bien qu'avec le planificateur une demande n'ajoute aucune
lecture entre les siennes, et ne fait relire qu'une réponse que personne n'a demandée dans la journée, une réponse relue après un
redémarrage ou une réponse dont les lectures ont échoué ([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (en anglais)). Un redémarrage relit
les lectures de la dernière journée et les sert aussitôt, ainsi que l'heure de la dernière demande ([ADR 0093](decisions/0093-towns-wanted-after-a-restart-and-a-failing-batch-bounded.md) (en anglais)) :
le planificateur lit à la prochaine de H + 7 et H + 47 sans attendre de demande, si quelqu'un a demandé dans la journée. La
demande est écrite à chaque lecture : un redémarrage oublie celles venues depuis la dernière lecture (40 minutes au plus). Une
demande fait relire aussitôt une réponse relue qui a une heure. Sans demande, rien n'est lu et rien ne borne l'âge de la réponse : `stale` le
dit au bout d'une heure, et chaque ligne donne son propre `time_utc`. Un client peut la
demander toutes les 5 minutes (`max-age`) avec `If-None-Match` : un 304 coûte quelques centaines d'octets ; la demander plus souvent
que deux fois par heure ne trouve que la même réponse.
`stale-while-revalidate` vaut 900 s : avec `max-age`, cela fait 20 minutes, le plus court intervalle entre deux lectures (de H + 47 à H + 7), si bien qu'un cache qui détient la réponse sert, pendant qu'il la redemande, une copie qui a manqué au plus une lecture, en plus de l'âge des lectures elles-mêmes (environ 49 minutes au plus, une lecture manquée exceptée). Un client qui veut un « maintenant » plus frais la demande avec `If-None-Match` ; il n'a pas besoin d'un autre en-tête.

## Taille

Quand la liste avait 2 165 lignes, toutes lues, 19 colonnes : 276 Ko de JSON, 86 Ko compressés en gzip (`gzip -6`), mesurés le 18/12/2026 en sérialisant les lectures de la réponse du serveur public (il ne sert pas encore `rain_3h_mm` : cette colonne a été remplie avec `rain_1h_mm` pour la mesure). Les deux colonnes du nœud en font 24 Ko et 10 Ko compressés (+9,5 % des octets, +13,1 % de la réponse compressée). Le chiffre qui était ici, 54 Ko compressés le 29/11/2026, n'est pas reproduit par une mesure du 18/12/2026 (75 Ko pour les 16 colonnes que sert le serveur public, `gzip -6`). Avec les 467 lignes de l'[ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) (en anglais), soit 2 632 lignes, le serveur public l'a envoyée en 112 Ko compressés en gzip
le 18/12/2026 vers 18 h UTC (`Accept-Encoding: gzip`, à travers son proxy ; les 105 Ko qui étaient ici étaient un calcul). Avec les 1 200 lignes de plus de son avenant du même jour, soit 3 832 lignes : 498 Ko de JSON et 164 Ko compressés (`gzip -6`),
mesurés hors ligne le 18/12/2026 en sérialisant une lecture du service dont les instances répondent des réponses enregistrées aux valeurs
tirées au hasard ; la même mesure donne 340 Ko et 112 Ko pour les 2 632 lignes, comme le serveur public les a envoyées. Avec les 3 875 plages et
domaines de l'[ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md) (en anglais), 7 707 lignes de 21 colonnes : **1 258 Ko de JSON et 320 Ko compressés** (`gzip -6`), contre 527 Ko et 161 Ko
pour les 3 832 villes avec les mêmes 21 colonnes, mesurés hors ligne le 19/12/2026 de la même façon (lectures tirées au hasard ; non mesuré sur le
serveur public). La liste elle-même est `app/data/towns.json.gz` (196 Ko), refaite par `tools/build_towns.py` à partir de deux fichiers épinglés,
des tuiles du fond de carte et des catalogues de France des plages et des domaines (voir `SOURCES.md`, `towns_list`).

## Les lignes qui viennent du fond de carte

Les 2 165 premières lignes sont les villes de l'[ADR 0052](decisions/0052-weather-of-the-towns.md) (en anglais) : les communes de France d'au moins
10 000 habitants et les grandes villes de Natural Earth, la plus peuplée d'abord. Les 1 667 suivantes (`id` commençant par `bm-`, `population` nulle)
sont des lieux que le fond de carte du site nomme, ajoutés par l'[ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) (en anglais ; 467, puis 1 200 de plus par son avenant du même jour)
pour les mailles qu'une carte demande et que la liste n'avait pas : une carte qui dessine la météo d'une ville lit sa maille ici quand elle y est, et par
`GET /v1/points` sinon. Une ligne `bm-` est là où la carte dessine le lieu : ce peut être une ville que la liste a déjà, à quelques kilomètres et dans la
maille voisine (Londres, Marseille) ; un client qui dessine une pastille par ville de la liste laisse de côté les lignes `bm-`. Un lieu lu à la maille de
deux zooms de la carte a deux lignes (`bm-<id>`, `bm-<id>-2`).

## Les plages et les domaines skiables de France

Après toutes les villes viennent les **251 domaines skiables et les 3 624 plages de France** (`kind` `ski_area` et `beach`, [ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md), en anglais) :
chaque lieu des catalogues de `GET /v1/ski/areas` et de `GET /v1/beaches` pour la France, outre-mer compris, dont le point est en France ou dans
un de ses territoires d'outre-mer : selon les frontières de Natural Earth quand elles le mettent dans un seul territoire français, sinon selon
celles de l'IGN (les collectivités territoriales françaises de la BD TOPO, que `tools/build_towns.py` interroge pour les 60 lieux proches d'une
frontière ou en mer). Le catalogue de France contient quelques domaines à cheval sur la frontière dont le point est à l'étranger (Courmayeur,
La Thuile, Grandvalira, Champéry, Candanchú) et une plage de Monaco (le Larvotto) : ils ne sont pas des lignes, et aucune plage ni aucun
domaine d'un autre pays ne l'est. Les plages de Cap-d'Ail et de Menton, que les frontières de Natural Earth mettent à Monaco ou en Italie, en
sont. Une telle ligne est lue comme une ville, au nœud de sa propre position et par l'instance de sa
propre position (la passerelle en France métropolitaine et en Corse, l'Open-Meteo à nous outre-mer) ; elle est là où son catalogue la met (un point
de la plage, un point dans le domaine) : la météo d'un domaine est celle du modèle au nœud, pas en haut de ses remontées
(`GET /v1/point?elevation=` la donne). Deux lieux d'un même nœud, ou un lieu et une ville d'un même nœud, partagent une lecture.

Une ligne dit ce qu'elle est pour qu'une carte la traite comme une ville tout en la distinguant : `place_id` est l'identifiant du lieu dans son
catalogue, qu'un client envoie à la page de la plage ou du domaine (`GET /v1/beaches`, `GET /v1/ski/areas`).

Ce qu'une carte peut ajouter à leur pastille vient en une réponse par genre de lieu, à relier par `place_id` : les pleines et basses mers des deux
prochains jours à chaque plage qui donne sur la mer ouverte (`GET /v1/beaches/tides`, d'où un client tire si la mer est haute et si elle monte), et la neige de chaque
domaine skiable (`GET /v1/ski/snow-summary`).

**Comment les dessiner : une proposition, pas une règle de l'API.** Les villes ont leur population et les classes du fond de carte pour décider à
partir de quel zoom une pastille apparaît ; les plages et les domaines n'ont ni l'une ni les autres. Vigie propose, pour une carte de la taille
d'une fenêtre de bureau, et laisse chaque client libre de faire autrement :

- un **domaine à partir du zoom 7**, une **plage à partir du zoom 9**. Comptés sur la liste dans une fenêtre de 1440 x 900 (tuiles de 512 px de
  MapLibre) : les Alpes au zoom 7 (45,9 N, 7,0 E) en montrent 180 domaines sur 161 nœuds à côté de 276 villes, et 116 domaines au zoom 8 ; la
  Bretagne (48,2 N, 3,0 O) 1 038 plages sur 247 nœuds au zoom 8 à côté de 70 villes, et 109 plages sur 25 nœuds au zoom 9 ; la Provence
  (43,6 N, 5,5 E) 614 plages au zoom 8, 143 au zoom 9. Une plage avant le zoom 9 cacherait les villes d'une côte ;
- placés **après les villes** de la vue, dans l'ordre de la liste, par le même placement de boîtes : là où la pastille d'un lieu toucherait celle
  d'une ville, la ville garde la sienne ;
- **une pastille par nœud** pour les lieux (la première ligne d'un nœud vaut pour les autres) : ils partagent une lecture ;
- au toucher, **« Météo » ou « Plage »** pour une `beach`, **« Météo » ou « Montagne »** pour un `ski_area` : la météo du nœud (la même que
  celle d'une ville), ou la page du lieu par son `place_id`.

## Ce qu'elle n'est pas

Une prévision de modèle des conditions du moment à un nœud de grille d'environ 5 km, pas une mesure à la ville, et **pas pour la sécurité**. Les vigilances
officielles sont dans `GET /v1/vigilances` ; la prévision complète d'un lieu est `GET /v1/point` ou `GET /v1/points`.
