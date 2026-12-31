# Contrat de la trame embarquée

*[Read this page in English](embedded-frame.md)*

`GET /v1/embedded/frame` renvoie une trame de texte compacte, décodée par le firmware d'écran de
l'ESP32-P4 (dépôt à part, l'écran Vigie). **Ce fichier est la seule source de vérité du
contrat.** Il est verrouillé par `tests/test_embedded_frame_contract.py` : quand un test de ce
fichier doit changer, changez ce document dans le même commit et prévenez le dépôt de l'écran.

Générateur : `app/services/embedded_frame.py`.

## Requête

```
GET /v1/embedded/frame?device_type=waveshare-7b&lat=47.75&lon=-3.36&marine=true&max_hazards=12
GET /v1/embedded/frame?device_type=tab5&spot=soorts-hossegor-plage-sud-point-d-or&wind_min_kn=12&wind_max_kn=25
```

| Paramètre | Défaut | Sens |
| --- | --- | --- |
| `device_type` | `waveshare-7b` | Profil d'écran : `waveshare-7b`, `tab5`, `marine`, `web`, `generic`. |
| `lat`, `lon` | aucun | Position GPS facultative. Quand les deux sont donnés, une première zone `GPS` est ajoutée. |
| `marine` | `false` | Ajoute les vagues, la houle et le courant à la zone `GPS` (aussi sous-entendu par `device_type=marine`). |
| `max_hazards` | `12` (1 à 30) | Nombre maximal de lignes `HAZ`. |
| `spot` | aucun | Identifiant facultatif d'un spot de surf (`GET /v1/surf/spots`). Ajoute les lignes `SEA`, `ACT` et `CRIT` des activités de ce spot. Un identifiant inconnu répond `404`. |
| `wind_min_kn`, `wind_max_kn` | `12`, `25` (nœuds, `0 < min < max <= 60`) | La plage de vent du kite, du wing ou de la planche à voile (lue seulement avec `spot`). Toute autre valeur répond `422`. |

La réponse est en `text/plain; charset=utf-8`.

## Règles générales

1. Texte UTF-8, un enregistrement par ligne, chaque ligne se termine par `\n` (jamais `\r\n`).
2. Les champs sont séparés par `|`. Un `|` à l'intérieur d'un texte est remplacé par `/`, les sauts de ligne par des espaces.
3. **Un champ vide veut dire « inconnu ».** L'API ne remplace jamais une valeur manquante par un
   nombre plausible (ni `0`, ni `15.0`, ni `1013`). `0` veut dire un zéro mesuré. Un décodeur doit garder
   les champs vides (n'utilisez pas `strtok`, qui fusionne les séparateurs consécutifs).
4. Chaque type de ligne a un nombre fixe de champs, **balise comprise**. Les champs sont positionnels
   (l'indice 0 est la balise).
5. Les nombres utilisent `.` comme séparateur décimal, aucun séparateur de milliers, un nombre fixe de décimales
   par colonne (donné plus bas). Les températures sont en degrés Celsius, les vitesses en km/h (sauf les
   lignes `CRIT`, qui donnent l'unité de chaque valeur : nœuds, Beaufort, mètres...).
6. La dernière ligne est `END|<CRC32>`.
7. **Un décodeur saute une balise qu'il ne connaît pas** (le CRC couvre quand même la ligne). Les balises s'ajoutent de cette
   façon (`SEA`, `ACT`, `CRIT` l'ont été), et le champ 4 de `HEAD` reste alors `1.1`.

## Ordre des lignes

```
HEAD
ZONE, RAIN5M, DAY x n      <- la zone GPS, seulement quand lat et lon sont donnés
ZONE, RAIN5M, DAY x n      <- un bloc par zone surveillée, dans l'ordre des identifiants de zone
HAZ x m
SEA                        <- seulement avec `spot`, et seulement quand la houle a pu être lue
ACT, CRIT x k              <- quatre fois : surf, kite, boat, shore_fishing, dans cet ordre
END
```

Chaque `ZONE` est suivie immédiatement de sa propre `RAIN5M` (toujours présente, éventuellement vide), puis
de ses lignes `DAY` (aucune quand la zone n'a pas de météo). Chaque `ACT` est suivie immédiatement des
lignes `CRIT` de son propre verdict.

## `HEAD`

`HEAD` a 13 champs.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `HEAD` | |
| 1 | `server_utc` | secondes d'époque UTC | jamais |
| 2 | `solar_kp` | indice Kp planétaire, `0.0` à `9.0`, 1 décimale | vide quand NOAA SWPC n'a pas pu être lu |
| 3 | réservé | constante `0` | |
| 4 | `version` | version de la charge utile, actuellement `1.1` | jamais |
| 5 | `device_type` | profil servi | jamais |
| 6 | `max_severity` | `GREEN`, `YELLOW`, `ORANGE` ou `RED` : la gravité la plus haute parmi tous les dangers actifs | vide quand aucune source de dangers n'a répondu |
| 7 | `red_count` | entier, tous les dangers actifs (pas seulement les lignes `HAZ` envoyées) | vide avec le champ 6 |
| 8 | `orange_count` | entier | vide avec le champ 6 |
| 9 | `yellow_count` | entier | vide avec le champ 6 |
| 10 | `gps_degraded` | `1` quand Kp >= 6, sinon `0` | vide avec le champ 2 |
| 11 | `hf_radio_blackout_risk` | `1` quand Kp >= 5, sinon `0` | vide avec le champ 2 |
| 12 | `simulation` | `1` tant qu'un scénario simulé est actif, sinon `0` | jamais |

`GREEN` avec des compteurs à zéro veut dire « au moins une source de dangers a répondu et n'a rien signalé ».
Des champs 6 à 9 vides veulent dire « aucune source de dangers n'a répondu » : ce n'est **pas** une
fin d'alerte. Quand seulement certaines sources ont répondu, la trame ne peut pas le dire ; voir `GET /v1/health` et `GET /v1/snapshot`
(`global_status.hazard_sources_ok`).

## `ZONE`

`ZONE` a 24 champs. Une zone est soit la position `GPS`, soit une zone surveillée (`z0`, `z1`, ...).

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `ZONE` | |
| 1 | `zone_id` | 12 caractères au plus | jamais |
| 2 | `name` | 32 caractères au plus | jamais |
| 3 | `lat` | degrés, 4 décimales | jamais |
| 4 | `lon` | degrés, 4 décimales | jamais |
| 5 | `utc_offset_s` | secondes à l'est d'UTC, entier | vide pour la zone `GPS` quand aucun fournisseur météo ne l'a donné |
| 6 | `temp_c` | 1 décimale | vide |
| 7 | `feels_like_c` | 1 décimale | vide (MET Norway n'en donne pas) |
| 8 | `humidity_pct` | entier de 0 à 100 | vide |
| 9 | `pressure_hpa` | pression moyenne au niveau de la mer, 1 décimale | vide |
| 10 | `wind_kmh` | 1 décimale | vide |
| 11 | `gust_kmh` | 1 décimale | vide (MET Norway n'en donne pas) |
| 12 | `wind_deg` | direction d'où vient le vent, entier de 0 à 359 | vide |
| 13 | `weather_code` | code OMM (`0` ciel dégagé, `61` pluie, `95` orage...) | vide |
| 14 | `uv` | indice UV, 1 décimale | vide |
| 15 | `aqi` | indice européen de qualité de l'air, entier | vide quand le fournisseur de qualité de l'air a échoué |
| 16 | `rain_eta_min` | minutes entre le champ 1 de `HEAD` et le début du premier pas du champ 18 au-dessus de 0.05 mm qui n'est pas fini, arrondies au supérieur (`0` = ce pas a commencé) ; un pas déjà terminé est sauté (voir « Heures des pas » sous `RAIN5M`) ; `-1` = aucun pas à venir au-dessus de 0.05 mm | vide quand la prévision immédiate est inconnue |
| 17 | `rain_max_mm_h` | le plus grand pas du champ 18 multiplié par 4, 1 décimale | vide avec le champ 16 |
| 18 | `rain_15m_csv` | quatre valeurs séparées par `,` : mm par pas de 15 minutes, la plus ancienne d'abord, 2 décimales (heures : voir `RAIN5M`) | vide avec le champ 16 |
| 19 | `wave_m` | hauteur significative des vagues, 2 décimales | vide |
| 20 | `wave_period_s` | 1 décimale | vide |
| 21 | `wave_dir_deg` | entier de 0 à 359 | vide |
| 22 | `swell_m` | hauteur de la houle principale, 2 décimales | vide |
| 23 | `current_kt` | courant de surface en nœuds, 2 décimales | vide |

Règles :

- **Une zone sans météo** (aucun fournisseur n'a répondu) garde les champs 0 à 5 et a les champs 6 à 23
  **tous vides**. Sa `RAIN5M` est vide et elle n'a aucune ligne `DAY`.
- Les champs 19 à 23 ne sont remplis que pour la zone `GPS`, quand les données marines ont été demandées et
  étaient disponibles. Les zones surveillées les envoient toujours vides.
- La prévision immédiate (champs 16 à 18) est du tout ou rien : les quatre valeurs de 15 minutes et le début de
  leur premier pas sont connus, ou les trois champs sont vides. MET Norway (le fournisseur de repli) n'a pas de
  prévision immédiate à 15 minutes.
- La zone `GPS` s'appelle `GPS position` ; sa prévision et son décalage sont ceux de la position GPS,
  jamais ceux d'une zone surveillée.

## `RAIN5M`

`RAIN5M` a 3 champs : `RAIN5M|zone_id|v0,v1,...,v11`.

Douze intensités de pluie en mm/h, une par tranche de 5 minutes, la plus ancienne d'abord, 2 décimales. La pluie à
court terme de la trame (cette ligne et les champs 16 à 18 de `ZONE`) ne vient jamais du radar RainViewer
(l'API gratuite de RainViewer n'a plus de prévision immédiate depuis le 01/01/2026). Elle vient de l'une de deux sources :

- **PIAF de Météo-France**, en France, quand l'instance a une passerelle vigie-meteo
  (`VIGIE_METEO_GATEWAY_URL`) et que la passerelle donne les douze pas de 5 minutes à partir de la limite
  de 5 minutes en cours : les douze valeurs sont les intensités propres de PIAF, et le champ 18 de `ZONE` contient leurs
  sommes par quart d'heure (les champs 16 et 17 sont calculés à partir de ces sommes, comme plus bas).
- Sinon, **les précipitations `minutely_15` d'Open-Meteo**. Open-Meteo documente que ses
  données à 15 minutes ne sont natives qu'en Europe centrale et en Amérique du Nord ; ailleurs, Open-Meteo les
  interpole à partir de données horaires : hors de ces régions, les quatre valeurs ne sont donc pas une
  vraie prévision immédiate. Le fournisseur ne donne que quatre cumuls de 15 minutes ; chaque cumul est donc converti
  en intensité (cumul x 4) et répété pour ses trois pas de 5 minutes ; cette API n'interpole ni n'extrapole rien.

Le format est le même avec les deux sources. Le champ est vide quand la prévision immédiate est inconnue (même
condition que le champ 16 de `ZONE`).

En Martinique et en Guadeloupe, `GET /v1/point` ne donne que la prochaine demi-heure (le radar de Météo-France
prolongé par Vigie, `rain_nowcast.horizon_minutes` 30, ADR 0050) : la trame n'a pas d'heure de pluie
pour un tel point GPS ; sa `RAIN5M` et les champs 16 à 18 de `ZONE` sont donc **vides** (inconnus), jamais une
heure complétée par des pas secs. Les zones surveillées gardent la pluie de leur fournisseur météo.

**Heures des pas.** La trame ne les porte pas : le champ 16 de `ZONE` est calculé à partir d'elles par
cette API (les réponses JSON les donnent : `rain_nowcast.start_utc` de `GET /v1/point`,
`rain_next_60m_start_utc` des zones). Elles diffèrent entre les deux sources :

- Avec **PIAF**, les douze valeurs (et les quatre sommes du champ 18 de `ZONE`) sont l'heure qui part de la
  limite de 5 minutes où la pluie a été lue, normalement le champ 1 de `HEAD` arrondi à 5 minutes inférieures.
- Avec **Open-Meteo**, chaque valeur de 15 minutes est la pluie des 15 minutes **avant** son heure
  (Open-Meteo : « Preceding 15 minutes sum »), et sa première heure est le début du quart d'heure pendant
  lequel Open-Meteo a répondu. Donc le pas 0 (`v0` à `v2`, la première valeur du champ 18) est le
  quart d'heure qui s'est terminé alors, déjà passé ; le pas 1 est le quart d'heure en cours alors ; les pas 2
  et 3 sont les suivants. Cette API garde une réponse jusqu'à 15 minutes, et en France une passerelle vigie-meteo
  qui lit les modèles de Météo-France garde la sienne (15 minutes par défaut) ; ce
  quart d'heure est donc celui du champ 1 de `HEAD` ou celui d'avant (jusqu'à deux avant par la
  passerelle). Quand Open-Meteo et MET Norway échouent tous les deux, la dernière réponse d'Open-Meteo est servie depuis
  un cache expiré et elle est plus ancienne.

## `DAY`

`DAY` a 10 champs. Une ligne par jour de prévision, dans l'ordre chronologique, normalement 5 jours.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `DAY` | |
| 1 | `zone_id` | la zone à laquelle le jour appartient | jamais |
| 2 | `date` | jour civil local, ISO 8601 `YYYY-MM-DD` (pas un nom de jour de la semaine : l'écran calcule le jour de la semaine) | jamais |
| 3 | `weather_code` | code OMM du jour (le plus sévère de la journée) | vide |
| 4 | `tmin_c` | 1 décimale | vide |
| 5 | `tmax_c` | 1 décimale | vide |
| 6 | `rain_mm` | total du jour, 1 décimale | vide |
| 7 | `rain_probability_pct` | probabilité maximale de précipitations du jour, entier de 0 à 100 | vide (MET Norway n'en donne pas) |
| 8 | `wind_max_kmh` | 1 décimale | vide |
| 9 | `uv_max` | indice UV maximal de ce jour, 1 décimale | vide (MET Norway n'en donne pas) |

## `HAZ`

`HAZ` a 12 champs : un danger actif. Sans `lat` ni `lon`, ce sont les dangers du monde
triés par gravité puis par valeur ; avec une position GPS, ce sont les dangers proches de cette position
(dans le rayon de recherche, plus tous ceux en `RED`) : ceux du rayon d'abord, puis par gravité, puis par distance.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `HAZ` | |
| 1 | `id` | 28 caractères au plus | jamais |
| 2 | `category` | `EARTHQUAKE`, `TSUNAMI`, `VOLCANO`, `HURRICANE`, `TORNADO`, `FLOOD`, `EXTREME_RAIN`, `WILDFIRE`, `SOLAR_STORM` | jamais |
| 3 | `severity` | `GREEN`, `YELLOW`, `ORANGE`, `RED` | jamais |
| 4 | `lat` | degrés, 4 décimales | jamais |
| 5 | `lon` | degrés, 4 décimales | jamais |
| 6 | `value` | la valeur principale de la source, 1 décimale. Son unité dépend de la catégorie et de la source (magnitude, km/h, VEI, m...) et n'est pas transmise | vide quand la source n'en donne pas (alertes NOAA NWS, volcans sans VEI) |
| 7 | `depth_km` | profondeur du séisme, 1 décimale | vide |
| 8 | `tsunami` | `1` quand une alerte ou un potentiel de tsunami est signalé, sinon `0` | jamais |
| 9 | `timestamp_utc` | heure de l'événement, secondes d'époque UTC | jamais (un événement sans heure est écarté, pas daté « maintenant ») |
| 10 | `sources` | organismes joints par `+` (par exemple `USGS+EMSC`), 24 caractères au plus | jamais |
| 11 | `title` | 64 caractères au plus | jamais |

## Activités d'un spot de surf : `SEA`, `ACT`, `CRIT`

Seulement avec `spot`. Ces lignes portent ce que dit `GET /v1/activities/{spot_id}` pour les 24 heures à partir de
l'heure en cours (la question que pose l'écran est « puis-je y aller aujourd'hui ? »), dans l'ordre `SEA`, puis, pour chacune de
`surf`, `kite`, `boat`, `shore_fishing`, sa ligne `ACT` suivie de ses lignes `CRIT`. Elles sont **additives** :
un décodeur qui ne connaît pas ces balises les saute (le CRC les couvre quand même) et le champ 4 de `HEAD` reste
`1.1`.

- **Chaque verdict est une règle de Vigie** (ADR 0016 : des seuils écrits dans `rules` de
  `GET /v1/activities/{spot_id}`), pas un verdict officiel, et **pas pour la sécurité**. Un écran qui montre un
  verdict le dit, et dit que le coefficient de marée est une estimation (`tide_coefficients`), pas
  celui du SHOM.
- Pas de bloc sans `spot`. Avec `spot`, le bloc manque quand la houle n'a pas pu être lue : la
  météo et les alertes de la trame ne sont pas retenues par la mer, et un écran lit le bloc manquant
  comme **inconnu**, pas comme « rien à faire ».
- Cela ne coûte aux fournisseurs rien de plus que la page de surf du même spot (la houle et le vent, tous deux
  en cache) ; la marée est calculée par Vigie et les vigilances côtières sont celles, en cache, de
  `GET /v1/vigilances`.
- Les heures sont en secondes d'époque UTC. Les vitesses sont dans l'unité du critère (champ 4 de `CRIT`), pas toujours en km/h.

### `SEA`

`SEA` a 18 champs : une seule ligne, le spot et ce qui est commun aux quatre activités.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `SEA` | |
| 1 | `spot_name` | 32 caractères au plus | jamais |
| 2 | `spot_place` | la ville ou le village le plus proche, 32 caractères au plus | vide |
| 3 | `generated_utc` | quand les verdicts ont été établis | jamais |
| 4 | `first_hour_utc` | début de la première des 24 heures des bandes `ACT` (l'heure en cours) | vide quand aucune activité n'a d'heure |
| 5 | `stale` | `1` quand un fournisseur n'a pas répondu et que sa dernière réponse est servie, sinon `0` | jamais |
| 6 | `wind_min_kn` | la plage du kite telle que demandée (12 par défaut), 1 décimale | jamais |
| 7 | `wind_max_kn` | 1 décimale (25 par défaut) | jamais |
| 8 | `sunrise_utc` | le premier coucher du soleil à venir, et le lever de ce jour-là | vide |
| 9 | `sunset_utc` | | vide |
| 10 | `sunrise2_utc` | le jour d'après | vide |
| 11 | `sunset2_utc` | | vide |
| 12 | `tide_extremes` | les pleines et basses mers de 6 heures avant la première heure à 30 heures après elle, 8 au plus, sous la forme `<H ou L>:<time_utc>:<height_m>` jointes par `,` (hauteur par rapport au niveau moyen de la mer du modèle, 2 décimales) | vide là où aucun modèle de marée n'est proche du spot |
| 13 | `tide_coefficients` | les coefficients que Vigie **estime** (pas ceux du SHOM), un par pleine mer de Brest de cette fenêtre, 4 au plus, sous la forme `<brest_high_water_utc>:<value>` joints par `,` | vide avec le champ 12 |
| 14 | `vigilance_status` | `ok`, ou `unknown` quand les vigilances côtières n'ont pas pu être lues : rien n'est alors plafonné, et un champ 15 vide ne veut **pas** dire « rien à craindre » | jamais |
| 15 | `vigilance_level` | le niveau le plus haut (`GREEN`, `YELLOW`, `ORANGE`, `RED`) des vigilances côtières officielles (en France, la vigilance vagues-submersion) en vigueur à un moment des 24 heures ; une vigilance dont le niveau n'est pas dans cette table est écartée | vide quand aucune n'est en vigueur, ou avec le statut `unknown` |
| 16 | `vigilance_until_utc` | la fin la plus tardive des vigilances à ce niveau | vide avec le champ 15, ou quand l'une d'elles ne donne pas de fin |
| 17 | `vigilance_source` | la source de la première vigilance à ce niveau, 24 caractères au plus (`meteoalarm`...) | vide avec le champ 15 |

Les vigilances officielles gardent la priorité : l'orange garde le bateau et la pêche du bord à `possible` au
mieux, le rouge met chaque verdict à `poor` (les lignes `ACT` le disent déjà, avec la raison
`vigilance.orange` ou `vigilance.red`).

### `ACT`

`ACT` a 12 champs : une activité.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `ACT` | |
| 1 | `activity` | `surf`, `kite` (kite, wing ou planche à voile), `boat`, `shore_fishing` | jamais |
| 2 | `available` | `1`, ou `0` quand l'activité ne peut pas être jugée ici (la pêche du bord là où aucun modèle de marée n'est proche) : les champs 3 à 11 sont alors vides | jamais |
| 3 | `verdict` | `good`, `possible` ou `poor` : le meilleur verdict des heures de jour des 24 heures | vide quand aucune heure de jour n'a de verdict |
| 4 | `reason` | pourquoi ce n'est pas `good` : `<criterion>.<state>` de l'heure sur laquelle repose le champ 9 (le vocabulaire plus bas), ou `vigilance.orange`, `vigilance.red` | vide quand `good`, ou avec le champ 3 |
| 5 | `slot_start_utc` | le meilleur créneau : la plus longue suite d'heures de jour consécutives au verdict du champ 3, la première en cas d'égalité | vide quand le verdict est `poor` (pas de créneau pour y aller), ou avec le champ 3 |
| 6 | `slot_end_utc` | la fin de la dernière heure du créneau (exclue) | vide avec le champ 5 |
| 7 | `hours` | 24 caractères, un par heure à partir de `first_hour_utc` : `G` good, `P` possible, `X` poor, `-` aucun verdict ou aucune heure | tous `-` |
| 8 | `daylight` | 24 caractères, un par heure : `1` jour, `0` nuit, `-` inconnu | tous `-` |
| 9 | `detail_utc` | l'heure sur laquelle repose le verdict (la première heure du créneau, sinon la première heure de jour qui a un verdict) : ses critères sont les lignes `CRIT` qui suivent | vide quand il n'y en a pas |
| 10 | `points` | surf seulement : les points de la note de cette heure ; moins que la somme des lignes `CRIT` quand un vent fort la limite | vide |
| 11 | `out_of` | surf seulement : le maximum que donnent les critères qui ont pu être notés | vide |

Le titre ne regarde que les heures de jour ; les bandes montrent aussi les heures de nuit, pour que l'écran
dessine les 24 barres.

### `CRIT`

`CRIT` a 9 champs : un critère de l'heure que nomme le champ 9 de `ACT`, dans l'ordre où le verdict les lit.

| Indice | Nom | Format / unité | Inconnu |
| --- | --- | --- | --- |
| 0 | balise | `CRIT` | |
| 1 | `activity` | l'activité de la ligne `ACT` juste au-dessus | jamais |
| 2 | `name` | le critère (la table plus bas) | jamais |
| 3 | `value` | 1 décimale, dans l'unité du champ 4 | vide |
| 4 | `unit` | `m`, `s`, `deg`, `km/h`, `kn`, `Beaufort`, `min`, ou vide (le coefficient) | jamais |
| 5 | `state` | ce que la règle fait de la valeur, sous forme de code (la table plus bas) | vide quand la valeur, ou ce à quoi on la compare, est inconnue |
| 6 | `verdict` | `good`, `possible` ou `poor` | vide : le critère ne compte pour rien |
| 7 | `points` | surf seulement : les points que donne la note, de `0` à `max_points` | vide |
| 8 | `max_points` | surf seulement | vide |

Le vocabulaire (l'écran écrit son propre texte pour chaque code ; les seuils sont dans `rules` de
`GET /v1/activities/{spot_id}` et dans l'ADR 0016). `swell_height.too_small` et `swell_height.too_big` valent
0 point : le surf est alors `poor`, quoi que donnent les autres critères. Un critère de surf sans
points (la marée, dont Vigie ne connaît pas le meilleur moment) est montré avec sa seule valeur et n'est pas
compté.

| Activité | Critère | Unité | États |
| --- | --- | --- | --- |
| `surf` | `swell_height` | m | `too_small`, `small`, `right`, `big`, `too_big` |
| `surf` | `swell_period` | s | `short`, `medium`, `long` |
| `surf` | `swell_direction` | deg | `facing`, `oblique`, `off_axis` |
| `surf` | `wind` | km/h | `light`, `offshore`, `cross_shore`, `onshore`, `strong` |
| `surf` | `tide` | m | `right_stage`, `wrong_stage` |
| `kite` | `wind` | kn | `in_range`, `a_bit_light`, `a_bit_strong`, `too_light`, `too_strong` |
| `kite` | `gust_gap` | kn | `steady`, `gusty`, `very_gusty` |
| `kite` | `wind_direction` | deg | `onshore`, `offshore`, `cross_shore` |
| `boat` | `wind_force` | Beaufort | `up_to_moderate`, `fresh`, `strong_or_more` |
| `boat` | `gust_force` | Beaufort | `up_to_fresh`, `strong`, `gale_or_more` |
| `boat` | `sea_height` | m | `low`, `moderate`, `high` |
| `shore_fishing` | `low_water` | min | `in_window`, `outside_window` |
| `shore_fishing` | `coefficient` | (vide) | `small`, `moderate`, `large`, `very_large` |
| `shore_fishing` | `wind_force` | Beaufort | `up_to_fresh`, `strong`, `near_gale_or_more` |
| `shore_fishing` | `sea_height` | m | `low`, `moderate`, `high` |

`swell_direction` est l'angle entre la direction d'où vient la houle et celle vers laquelle la plage fait face
(0 est de face) ; `wind_direction` est la direction d'où vient le vent, en degrés depuis le nord ; `gust_gap` est la
rafale moins le vent moyen ; `low_water` est le nombre de minutes entre le milieu de l'heure et la basse mer
qui suit ; `coefficient` est celui que Vigie estime pour cette basse mer.

### Exemple

La houle et le vent enregistrés d'Hossegor (le jeu d'essai des tests) et une vigilance côtière orange. Ce
bloc est généré par le code : un test échoue s'il dérive.

<!-- example-activities:start -->
```text
SEA|Plage Centrale|Hossegor|1793182200|1793181600|0|12.0|25.0|1793169372|1793206936|1793255849|1793293253|H:1793160960:1.93,L:1793182980:-2.01,H:1793205660:1.86,L:1793227380:-1.83,H:1793249940:1.85,L:1793272080:-1.88|1793163180:101,1793207820:99,1793252100:96|ok|ORANGE|1793210400|meteoalarm
ACT|surf|1|good||1793181600|1793196000|GGGGPPPGPPPGGGGGGGGGGGGG|111111110000000000000111|1793181600|6|8
CRIT|surf|swell_height|2.6|m|big|possible|1|2
CRIT|surf|swell_period|10.0|s|medium|possible|1|2
CRIT|surf|swell_direction|21.0|deg|facing|good|2|2
CRIT|surf|wind|18.7|km/h|offshore|good|2|2
CRIT|surf|tide|-2.0|m||||2
ACT|kite|1|possible|wind.a_bit_light|1793199600|1793206800|PXXXXPPXPXXXXXXXXXXXXXXX|111111110000000000000111|1793199600||
CRIT|kite|wind|11.9|kn|a_bit_light|possible||
CRIT|kite|gust_gap|0.8|kn|steady|good||
CRIT|kite|wind_direction|350.0|deg|cross_shore|good||
ACT|boat|1|possible|sea_height.moderate|1793257200|1793268000|XXXXXXXXXXXXXXXXPPPPPPPP|111111110000000000000111|1793257200||
CRIT|boat|wind_force|2.0|Beaufort|up_to_moderate|good||
CRIT|boat|gust_force|3.0|Beaufort|up_to_fresh|good||
CRIT|boat|sea_height|1.9|m|moderate|possible||
ACT|shore_fishing|1|possible|sea_height.moderate|1793264400|1793268000|XXXXXXXXXXXXXXXXXXXXXXXP|111111110000000000000111|1793264400||
CRIT|shore_fishing|low_water|98.0|min|in_window|good||
CRIT|shore_fishing|coefficient|96.0||large|good||
CRIT|shore_fishing|wind_force|2.0|Beaufort|up_to_fresh|good||
CRIT|shore_fishing|sea_height|1.7|m|moderate|possible||
```
<!-- example-activities:end -->

## `END` et le CRC

`END` a 2 champs : `END|<CRC32>`.

Le CRC32 (IEEE 802.3, celui de zlib / PNG, polynôme `0xEDB88320` réfléchi, valeur initiale
et XOR final `0xFFFFFFFF`) est calculé sur **tous les octets avant la ligne `END|`**, c'est-à-dire
du premier octet de `HEAD` jusqu'au `\n` qui termine la dernière ligne avant
`END`, compris. Il est écrit en 8 chiffres hexadécimaux **en majuscules**, suivis de `\n`. Une trame dont la
ligne `END` manque, ou dont le CRC ne correspond pas, doit être rejetée.

## Budget de taille et limites du décodeur

- La trame entière reste sous **8 KiB** (8 192 octets) pour l'ensemble de zones par défaut (zone GPS, 5
  zones surveillées, 5 jours chacune, 12 dangers). Un test le vérifie, et le vérifie de nouveau avec le
  bloc d'activités d'un spot ajouté.
- Le bloc d'activités (`SEA`, `ACT`, `CRIT`) fait moins de **2 KiB** à lui seul. Un test le vérifie.
- Aucune ligne ne dépasse **512 octets**. La ligne `SEA` est celle qui peut grossir (la marée) : elle contient au plus
  8 pleines et basses mers et 4 coefficients, ce qui la garde sous 480 octets avec les plus longs noms.
- Limites actuellement fixées dans le décodeur de l'écran (dépôt de l'écran, `firmware/core/vigie_model.cpp`,
  lu le 20/10/2026) : 32 champs par ligne, 10 zones, 30 dangers, 10 jours de prévision par zone. L'API
  doit rester dans ces limites.

## Exemple

Trois zones : `z0` a toute sa météo, `z1` n'en a aucune (tous les fournisseurs ont échoué), `z2` a une météo
partielle venue du fournisseur de repli (ni température ressentie, ni rafale, ni UV, ni qualité de l'air, ni prévision immédiate, ni probabilité de
pluie). Deux dangers : un séisme, et une alerte de tornade de la NOAA qui ne porte ni magnitude ni
profondeur. Ce bloc est généré par le code : un test échoue s'il dérive.

<!-- example:start -->
```text
HEAD|1792334600|2.3|0|1.1|waveshare-7b|RED|1|1|0|0|0|0
ZONE|z0|Paris, FR|48.8566|2.3522|7200|18.2|17.6|68|1016.4|19.5|31.0|245|61|1.7|31|0|2.0|0.00,0.20,0.50,0.10|||||
RAIN5M|z0|0.00,0.00,0.00,0.80,0.80,0.80,2.00,2.00,2.00,0.40,0.40,0.40
DAY|z0|2026-10-18|61|12.0|19.0|2.4|80|32.0|3.5
DAY|z0|2026-10-19|2|11.5|20.5|0.0|10|20.0|4.0
DAY|z0|2026-10-20|1|10.0|21.0|0.0|5|18.0|4.2
ZONE|z1|Tokyo, JP|35.6762|139.6503|32400||||||||||||||||||
RAIN5M|z1|
ZONE|z2|Reykjavik, IS|64.1466|-21.9426|0|3.5||88|998.2|30.2||200|63||||||||||
RAIN5M|z2|
DAY|z2|2026-10-20|63|1.0|4.5|3.2||38.0|
HAZ|usgs_us7000test|EARTHQUAKE|ORANGE|35.1500|25.2000|6.5|18.0|1|1792334500|USGS+EMSC|M 6.5 - Crete, Greece
HAZ|noaa_1234|TORNADO|RED|35.5000|-97.5000|||0|1792334300|NOAA_NWS|Tornado Warning - Oklahoma County, OK
END|268D35A8
```
<!-- example:end -->

## Ce qui a changé dans cette version du contrat

L'ordre et le nombre des colonnes sont inchangés. Par rapport aux trames précédentes :

- Le champ 2 de `DAY` est une date ISO (`2026-10-20`), pas une abréviation française de jour de la semaine (`Mar`).
- Le champ 7 de `DAY` est la vraie probabilité maximale de précipitations (elle était dérivée du
  cumul de pluie) et le champ 9 est l'UV maximal de ce jour (il répétait l'UV du moment).
- Les valeurs inconnues sont des **champs vides** au lieu de nombres inventés (température `15.0`,
  humidité `70`, pression `1013.2`, vent `10`, AQI `20`/`22`, Kp `2.0`, profondeur `0.0`, vagues
  nulles, une prévision de pluie nulle...). Les champs 6 à 23 de `ZONE` sont tous vides quand une zone n'a pas de
  météo. Les champs 2, 6 à 11 de `HEAD` peuvent être vides.
- `RAIN5M` est une fonction en escalier des cumuls de 15 minutes (elle était lissée, avec une
  décroissance inventée de 20 % sur le dernier pas).
- La zone `GPS` a sa propre prévision et son propre décalage UTC local (elle répétait la prévision de la première
  zone surveillée et un décalage calculé d'après la longitude), et s'appelle `GPS position`.

### Ajouté plus tard : les activités d'un spot de surf

Les lignes `SEA`, `ACT` et `CRIT`, et les paramètres de requête `spot`, `wind_min_kn` et `wind_max_kn`. Rien d'autre
ne change : sans `spot`, la trame est identique octet pour octet à ce qu'elle était, et un décodeur qui saute les balises inconnues
la lit comme avant.
