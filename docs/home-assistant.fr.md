# Intégration Home Assistant

*[Read this page in English](home-assistant.md)*

**Vous voulez seulement l'installer ?** [Installer Vigie dans Home Assistant](install-home-assistant.fr.md) : cinq étapes avec des captures. Cette page est la référence complète.

Un projet personnel, fait avec l'aide de l'IA et partagé au cas où il servirait. Il est fourni tel quel, sans promesse de
support ni de disponibilité. **Ce n'est pas un service d'alerte officiel** : l'intégration montre les vigilances qu'une
instance de l'API Vigie relaie depuis les services météorologiques nationaux. Elles peuvent arriver en retard, être
incomplètes ou fausses. Suivez les vigilances de vos autorités nationales, et ne faites pas d'une automatisation la seule
chose sur laquelle repose une décision.

L'intégration (`custom_components/vigie`) lit les vigilances météo officielles d'un lieu sur une instance de cette API
(`GET /v1/vigilances`, voir [l'API](api.fr.md#vigilances-météo-officielles)) et donne à Home Assistant :

- un capteur de **niveau maximal** (`none`, `yellow`, `orange`, `red`), avec la liste des vigilances dans ses attributs ;
- un capteur binaire **vigilance active** (jaune ou plus) ;
- une entité événement **vigilance** qui déclenche `new`, `upgraded` ou `ended`, pour lancer des automatisations ;
- un capteur **vigilance météo**, les mêmes vigilances au format de l'intégration Météo-France de Home Assistant, pour les
  cartes écrites pour elle (et, avec l'option météo, un capteur **prochaine pluie** dans ce format ; les deux sont décrits
  plus bas, [ADR 0046](decisions/0046-home-assistant-meteo-france-format-sensors.md) (en anglais)) ;
- et, comme une couche à part, les **séismes** proches du lieu (`GET /v1/earthquakes`, USGS et EMSC) : un capteur
  **séisme le plus fort** et une entité événement **séisme** qui déclenche `new_earthquake` une fois par séisme. Ce ne sont
  pas des vigilances officielles et ils ne changent jamais les trois entités ci-dessus ;
- et, avec l'option **Météo du lieu et carte du tableau de bord** (cochée par défaut), la **météo** du lieu
  (`GET /v1/point`, une entité météo) et quatre capteurs : **pluie dans l'heure**, **rafale la plus forte, prochaines
  heures**, **prochaine pleine mer** et **écart à la normale**. La même option alimente la **carte du tableau de bord** livrée avec l'intégration
  (plus bas, « [La carte du tableau de bord](#la-carte-du-tableau-de-bord) »,
  [ADR 0042](decisions/0042-home-assistant-weather-of-the-place-and-card.md) (en anglais)).

Elle n'a besoin ni d'écran, ni de clé, ni d'un paquet de plus que ce que Home Assistant fournit. Elle n'émet rien : elle
lit l'instance publique, ou celle que vous faites tourner vous-même ([« Lancer »](run.fr.md#lancer)).

Si vous préférez l'intégration météo que vous utilisez déjà dans Home Assistant (Météo-France, Open-Meteo, Met.no),
décochez l'option : l'entrée ne garde alors que les vigilances et les séismes.

Ses tests tournent sur Home Assistant 2026.10.2. Les vigilances ont été essayées sur une installation de Home Assistant en
marche le 20/10/2026. À chaque changement, le job `install` du workflow l'installe dans un Home Assistant qui n'a jamais
tourné, comme le disent « Installer » et « Configurer » plus bas, sur la plus ancienne version de Home Assistant que
`hacs.json` accepte et sur une plus récente ; voir « Développer » pour ce que les tests couvrent et ne couvrent pas.

## Installer

[Installer Vigie dans Home Assistant](install-home-assistant.fr.md) le fait pas à pas : le Marketplace (Home Assistant 2026.11
et plus récent), HACS (2026.10) ou à la main, puis mettre à jour, revenir en arrière et désinstaller.

Le Marketplace et HACS installent et mettent à jour le dossier `custom_components/vigie` ; le `hacs.json` à la racine du dépôt
sert à cela. La boîte de dialogue du Marketplace montre la version qu'elle installe : on peut en choisir une autre, les
préversions seulement si vous les autorisez. Une nouvelle intégration n'y demande pas de redémarrage ; une mise à jour, oui
([documentation du Marketplace](https://www.home-assistant.io/integrations/marketplace/) (en anglais),
[notes de version de la 2026.11](https://www.home-assistant.io/blog/2026/11/04/release-202611/)). À la main ou avec HACS, une
nouvelle intégration personnalisée n'est trouvée qu'au démarrage.

## Configurer

| Champ | Sens |
| --- | --- |
| Nom | Nomme l'appareil et ses entités. Prérempli avec « Vigie » et le nom de votre maison. |
| Lieu | Le point dont les vigilances sont lues : une vigilance compte quand sa zone le contient. Prérempli avec les coordonnées de `zone.home` ; choisissez un autre point sur la carte pour une maison de vacances ou un bateau. |
| Avancé : adresse de l'instance | Préremplie avec l'instance publique, `https://vigie.auxfilsdesidees.fr` ; ou la vôtre, par exemple `http://vigie.local:8080`. Elle est vérifiée par une lecture de `/v1/health` (elle doit répondre comme une API Vigie) ; un `http://` manquant est ajouté. |

**Une entrée par lieu.** La même instance peut être ajoutée de nouveau pour un autre lieu, et chaque entrée est un appareil
à part. La même adresse et le même lieu (à environ 11 m près) sont refusés comme déjà configurés.

**Options** (la roue dentée de l'entrée) :

| Option | Défaut | Sens |
| --- | --- | --- |
| Intervalle de relève | 5 min (1 à 60) | La fréquence à laquelle l'instance est lue. C'est aussi le repli de l'envoi (plus bas). |
| Rayon des rivières | 5 km (1 à 50) | En France, à quelle distance du lieu un tronçon de rivière (Vigicrues) compte encore. Le défaut de l'API est lui aussi 5, et son maximum 50. |
| Rayon des séismes | 300 km (10 à 3000) | À quelle distance du lieu un séisme compte. Cette valeur est un réglage, pas une mesure du danger : un fort séisme lointain peut être ressenti, un petit séisme proche peut ne pas l'être. |
| Magnitude minimale des séismes | 4,5 (4,5 à 9) | La plus petite magnitude montrée et annoncée. Les flux que lit l'API ne listent rien sous 4,5. |
| Météo du lieu et carte du tableau de bord | cochée | Ajoute l'entité météo et les quatre capteurs de « Météo du lieu » plus bas, le capteur *Prochaine pluie*, et les données de la carte du tableau de bord. Décochez-la pour ne garder que les vigilances et les séismes : les routes météo ne sont alors pas lues du tout. |
| Pré-alerte expérimentale pour la Turquie (non officielle) | décochée | **Un essai, en cours d'amélioration, pas une vigilance officielle.** Ajoute le capteur ci-dessous pour un lieu en Turquie, lu sur une instance qui calcule la pré-alerte (`VIGIE_PREALERT_TR=1` ; l'instance publique le fait peut-être, peut-être pas). |

Changer une option recharge l'entrée. **Reconfigure** (reconfigurer ; les trois points de l'entrée) change l'adresse, le
lieu ou le nom sans perdre les entités.

Les écrans sont en anglais et en français (`translations/`), selon la langue de Home Assistant. Les identifiants d'entité
sont construits à partir des noms traduits : avec une entrée nommée « Vigie Home » et l'anglais, `sensor.vigie_home_maximum_level`,
`binary_sensor.vigie_home_warning_active`, `event.vigie_home_vigilance`, `sensor.vigie_home_weather_alert`,
`sensor.vigie_home_strongest_earthquake` et `event.vigie_home_earthquake` (en français : `..._niveau_maximal`,
`..._vigilance_active`, `..._vigilance`, `..._vigilance_meteo`, `..._seisme_le_plus_fort`, `..._seisme`). Avec l'option
météo : `weather.vigie_home` (du nom de l'entrée), `sensor.vigie_home_rain_in_the_next_hour`, `sensor.vigie_home_next_rain`,
`sensor.vigie_home_strongest_gust_next_hours`, `sensor.vigie_home_next_high_tide` et `sensor.vigie_home_gap_to_the_normal` (en
français : `..._pluie_dans_l_heure`, `..._prochaine_pluie`, `..._rafale_la_plus_forte_prochaines_heures`, `..._prochaine_pleine_mer`,
`..._ecart_a_la_normale`).

## Entités

### Niveau maximal (capteur)

Un capteur `enum` : `none`, `yellow`, `orange`, `red`. C'est le niveau le plus haut parmi les vigilances qui couvrent le lieu
et sont **en vigueur ou annoncées** (l'API liste les deux ; chaque vigilance a son `onset`, si bien qu'un modèle peut les
distinguer).

**Inconnu n'est pas « aucune ».** L'état est `none` seulement quand une source répond pour le lieu, que rien n'est trouvé et
que rien n'est caché. Il est *inconnu* (`unknown`, pas d'état) quand :

- aucune source ne couvre le lieu (l'attribut `note` le dit), par exemple un pays sans source ;
- dans un pays du lieu (deux près d'une frontière), aucune source générale n'a répondu, ou seulement avec une réponse lue il y a
  plus de 3 heures (`sources` montre chaque statut) ; Vigicrues, les messages de tsunami ou le NVE norvégien seuls ne suffisent pas ;
- une vigilance existe mais son niveau ne peut pas être lu (la table de l'API ne couvre pas le mot de la source) ;
- une source liste des vigilances que l'API ne peut pas situer sur une carte (`not_matchable` les compte ; voir « Limites »).

Un niveau trouvé est toujours montré, même quand autre chose n'a pas pu être gradué ou situé : c'est alors une borne
inférieure. Quand l'instance n'est pas joignable du tout, les entités sont *indisponibles*, ce qui est une troisième chose,
différente.

Attributs (le crédit des sources qui ont répondu est l'attribut standard `attribution`) :

| Attribut | Contenu |
| --- | --- |
| `count` | Nombre de vigilances en vigueur ou annoncées. |
| `by_phenomenon` | Le niveau le plus haut de chaque phénomène que nomment les vigilances : `{"flood": "red", "thunderstorm": "yellow", "wind": "yellow"}`. Les groupes sont ceux de l'API : `wind`, `rain`, `thunderstorm`, `snow-ice`, `heat`, `cold`, `flood`, `avalanche`, `coastal`, `fire`, `fog`, `other`. Une vigilance sans phénomène n'y figure pas. |
| `by_family` | Le niveau le plus haut de chaque famille de phénomènes de l'API (`GET /v1/families`) : `{"rain-flood": "red", "thunderstorm": "yellow", "wind": "yellow"}`. La pluie et les crues forment une seule famille, comme la neige, le verglas et les avalanches ; le brouillard a la sienne ; une vigilance dont le phénomène est inconnu est `other` ; un message de tsunami est `tsunami`. Une vigilance sans niveau n'y figure pas. |
| `vigilances` | Les vigilances, du niveau le plus haut au plus bas, au plus 20 : `id`, `source`, `country`, `level`, `phenomenon`, `headline`, `event`, `area`, `onset`, `expires`, `issuer`, `web`, `distance_km` (un tronçon de rivière). Une valeur que la source n'a pas donnée est omise. |
| `omitted` | Combien de vigilances la liste a laissées de côté. La liste est coupée par le nombre (20) et par la taille (12 000 octets d'attributs, bien en dessous des 16 Kio que garde l'enregistreur), si bien que les attributs ne peuvent jamais rendre l'état impossible à enregistrer. |
| `sources` | Pour chaque source interrogée : `source`, `country`, `status` (`ok`, `stale` quand on sert la dernière réponse, `unavailable`). Une source qui ne répond pas a aussi `last_read`, l'heure de sa dernière lecture (absent quand personne ne la connaît). |
| `not_matchable` | Les vigilances listées par les sources qui ne peuvent pas être rattachées à un point. |
| `note`, `disclaimer` | L'avis propre à l'API quand aucune source ne couvre le lieu, et l'avis que les sources demandent de publier (MeteoAlarm). |
| `server_time`, `unreadable` | L'horloge de l'instance au moment de la lecture, et combien d'éléments de la réponse n'ont pas pu être lus (absent quand c'est 0). |

`headline` est le titre propre de l'émetteur dans la langue de Home Assistant, sinon en anglais, sinon dans la première
langue que l'émetteur a donnée. Il n'est jamais traduit ici. Il est coupé à 300 caractères, pour l'affichage seulement. Les
longs textes (description et consigne) ne sont pas gardés dans les attributs : interrogez l'API (`/v1/vigilances`) ou suivez
`web`.

**Pourquoi des attributs et pas un capteur par phénomène ?** Il y a douze groupes et un lieu en voit deux ou trois à la
fois, donc douze capteurs seraient surtout `none`. Un attribut garde la liste des entités courte, se lit de la même façon
dans un modèle (`state_attr('sensor.vigie_home_maximum_level', 'by_phenomenon').wind`), et borne la taille.

### Vigilance active (capteur binaire)

`on` quand le niveau maximal est jaune ou plus, `off` quand il est `none`, inconnu quand le niveau est inconnu (les mêmes règles).

### Vigilance (événement)

Déclenche `new`, `upgraded` ou `ended`. Les données de l'événement sont celles d'un élément de `vigilances` (`level`,
`phenomenon`, `headline`, `area`, `onset`, `expires`, `source`...), plus `previous_level` pour `upgraded`.

Les événements viennent de la comparaison de chaque lecture de l'instance avec la précédente. Les règles sont celles de
l'API pour ses envois :

- la première lecture après le démarrage de Home Assistant (ou après un changement de l'entrée) est la **référence** : ce
  qui était déjà en vigueur ne déclenche rien ;
- une même vigilance est reconnue à sa source, son pays, son phénomène, le mot propre à la source pour le désigner et ses
  codes de zone, **pas à son identifiant** : MeteoAlarm réémet une vigilance comme un nouveau document, avec un nouvel
  identifiant, quand son niveau change, si bien qu'une aggravation ressemblerait sinon à une vigilance qui se termine et à
  une autre qui commence. Deux vigilances du même genre pour la même zone (une en vigueur, une pour demain) sont une seule
  vigilance, la plus forte ;
- `upgraded` est un niveau plus haut, les deux connus ; un niveau plus bas n'est pas un événement (le capteur le montre) ;
- une source qui ne répond pas ne termine rien : ce qu'elle disait avant reste valable jusqu'à sa prochaine réponse, et une
  source qui répond pour la première fois après la référence établit la sienne ;
- une réponse qui n'a pas pu être lue en entier ne termine une vigilance qu'une fois passée la fin de celle-ci ;
- tant que MeteoAlarm remplace le service national d'un pays, ses copies des vigilances sont montrées mais ne déclenchent rien : une
  vigilance apparue entre-temps déclenche `new` au retour du service national, si elle est encore en vigueur ;
- quand une lecture apporte plusieurs changements, chacun est livré comme un événement à part.

Exemple, vérifié par les tests (`tests_ha/test_documentation.py` le joue) : une notification quand une vigilance d'au moins
orange apparaît ou monte. L'identifiant d'entité est celui d'une entrée nommée « Vigie Home ».
La première ligne de la condition compte : après un redémarrage ou une coupure de l'instance, l'événement revient tel qu'il était, ce
qui n'est pas une nouvelle vigilance.

<!-- example:automation -->
```yaml
alias: Vigie, orange or red warning
triggers:
  - trigger: state
    entity_id: event.vigie_home_vigilance
conditions:
  - condition: template
    value_template: >-
      {{ now() - as_datetime(trigger.to_state.state, now() - timedelta(days=1)) < timedelta(minutes=1)
         and trigger.to_state.attributes.event_type in ['new', 'upgraded']
         and trigger.to_state.attributes.level in ['orange', 'red'] }}
actions:
  - action: notify.notify
    data:
      title: "Vigie: {{ trigger.to_state.attributes.level }}"
      message: >-
        {{ trigger.to_state.attributes.headline }}
        ({{ trigger.to_state.attributes.area }})
```

### Séisme le plus fort (capteur)

La magnitude du séisme le plus fort dans le rayon durant les dernières 24 heures, telle que ses sources l'ont rapportée
(USGS et EMSC ; un seul séisme quand les deux le rapportent). Ses attributs : `title` (les mots de la source, magnitude et
région), `time`, `distance_km` et `bearing` depuis le lieu (calculés par Vigie), `depth_km`, `magnitude_type`, `latitude` et
`longitude` de l'épicentre (pour que la carte l'affiche), `reported_by`, puis `count`, au plus dix `earthquakes` (le plus
fort d'abord ; `omitted` dit combien sont laissés de côté), les réglages (`radius_km`, `min_magnitude`, `hours`), `sources`
(si USGS et EMSC ont répondu) et `attribution`, le crédit des sources.

Il est **inconnu quand aucun séisme ne correspond**, pas 0 : une magnitude que personne n'a rapportée n'est pas un nombre.
`count` vaut alors 0 quand une source a répondu, et `null` quand aucune ne l'a fait (on ne peut rien dire).

### Séisme (événement)

Déclenche `new_earthquake` avec les données du séisme (`id`, `title`, `magnitude`, `time`, `distance_km`, `bearing`,
`depth_km`, `latitude`, `longitude`, `sources`), **une fois par séisme** :

- la première lecture après le démarrage de Home Assistant est la **référence** : un séisme d'avant ne déclenche rien ;
- un séisme lu de nouveau ne déclenche rien, pas plus que le même séisme rapporté plus tard par l'autre source sous son
  propre identifiant (à moins de deux minutes et de 100 km d'écart, la règle selon laquelle l'API les fusionne) ;
- rien ne se déclenche sous la magnitude minimale.

Un exemple : une notification pour un séisme de magnitude 5,5 ou plus.

<!-- example:earthquake-automation -->
```yaml
alias: Vigie, strong earthquake nearby
triggers:
  - trigger: state
    entity_id: event.vigie_home_earthquake
conditions:
  - condition: template
    value_template: >-
      {{ now() - as_datetime(trigger.to_state.state, now() - timedelta(days=1)) < timedelta(minutes=1)
         and trigger.to_state.attributes.event_type == 'new_earthquake'
         and trigger.to_state.attributes.magnitude | float(0) >= 5.5 }}
actions:
  - action: notify.notify
    data:
      title: "Vigie: earthquake"
      message: >-
        {{ trigger.to_state.attributes.title }}
        ({{ trigger.to_state.attributes.distance_km }} km)
```

### Pré-alerte, expérimentale et non officielle (capteur, seulement si son option est cochée)

**Pas une vigilance officielle.** Des niveaux calculés par Vigie à partir de la prévision de l'ECMWF pour la province de
Turquie où se trouve le lieu, avec des seuils qui lui sont propres ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md)
(en anglais) et son amendement) : un essai en cours d'amélioration, pour des testeurs à qui l'on dit ce que c'est. Mesuré le
25/10/2026 face aux vigilances orange que la presse a rapportées, il a atteint le niveau 2 le jour même pour 63 % des
provinces en vigilance de 2026 (71 % la veille) et a manqué toutes les vigilances de vent de l'essai. Les vigilances
officielles de la Turquie sont celles du service météorologique d'État turc (MGM) : suivez-les.

L'état est le niveau le plus haut du jour, dans les mots de Vigie : `none`, `watch`, `strong` ou `severe` (jamais les
couleurs du MGM). Ses attributs : `experimental` (true), `official` (false), `notice`, `province`, `province_code`,
`run_utc` (le passage de l'ECMWF), `day`, `days` (chaque jour local avec la valeur, l'unité et le niveau de chaque
phénomène et les trois seuils de la province), `quality`, `official_warnings_url` et `attribution`. Il est inconnu quand le
passage n'a donné aucun niveau pour aujourd'hui, et **indisponible** quand l'instance ne calcule pas la pré-alerte (404) ou
que le lieu n'est pas en Turquie (422). Il lit l'instance toutes les 30 minutes (deux passages par jour) et ne change
jamais les entités de vigilance. Son identifiant d'entité se termine par `_pre_alert_experimental_unofficial`.

### Météo du lieu (entité météo et quatre capteurs, seulement si son option est cochée)

Les valeurs sont celles de `GET /v1/point`, telles que l'instance les donne : en France les modèles de Météo-France (AROME,
ARPEGE, AROME Outre-mer), ailleurs Open-Meteo, ce que dit l'attribut standard `attribution`. Une valeur que la réponse ne
donne pas est inconnue, jamais complétée. L'entrée lit `/v1/point` toutes les 10 minutes, les marées toutes les 6 heures et
les normales du mois toutes les 12 heures (`/v1/tides` et `/v1/climate/normals` ; leur 404, dans les terres ou hors de France,
est gardé comme « rien là » pendant le même temps).

- **Météo** (`weather`) : le temps actuel (état, température, température ressentie, humidité, pression, vent, rafale,
  direction, indice UV) et les **jours** de la réponse, datés à minuit du jour propre au lieu. Les **heures** ne sont proposées
  que lorsque l'instance les donne (`hourly`, ADR 0040) ; une instance qui ne les donne pas ne propose que les jours. L'état
  vient du code WMO de la réponse ; « nuit claire » est décidé par le soleil au lieu, pas à l'endroit où se trouve Home
  Assistant. Là où l'API lit le radar de Météo-France pour la pluie du moment (France métropolitaine, Corse, Martinique et
  Guadeloupe, ADR 0082), ce code suit le radar : la pluie du moment rend l'état pluvieux ; la pluie mesurée sur le lieu donne
  son intensité à la pluie ou aux averses du modèle, et l'état devient « forte pluie » (`pouring`) sous une pluie forte
  (ADR 0101) ; sans pluie du moment, aucune pluie mesurée autour rend nuageux un code de pluie. Chaque heure de
  `weather.get_forecasts` a aussi, à côté des clés de Home Assistant, les nuages par étage (`cloud_coverage_low`,
  `cloud_coverage_mid`, `cloud_coverage_high`, %) et la lumière (`solar_irradiance`, W/m², la moyenne de l'heure qui commence à
  son horaire, 0 la nuit). Une clé manque à une heure dont la source ne donne pas la valeur, jamais 0 à la place : lisez-la avec
  une valeur par défaut. Après les 72 heures de `hourly`, les heures continuent jusqu'au bout des séries horaires de la même
  réponse (14 jours au plus), avec ce que ces séries connaissent : la température, la pluie, l'état, les nuages par étage et la
  lumière. Les autres clés (vent, point de rosée, température ressentie, pression, risque de pluie, nuages au total, indice
  UV) n'y sont pas. Aussi loin, les modèles
  avancent par pas de 3 puis 6 heures : les heures intermédiaires n'en disent pas plus qu'eux.
- **Pluie dans l'heure** (mm) : la somme des quatre pas de 15 minutes de la prévision immédiate de la réponse
  (`rain_nowcast`), avec les pas, le début du premier (`start_utc`, secondes d'époque UTC), `rain_expected_60m` et `max_mm_h`
  dans les attributs. **Inconnue quand un pas est inconnu**, jamais 0. Les pas sont l'heure à partir de la limite de 5 minutes
  où l'API a lu la pluie avec le PIAF de Météo-France ; avec Open-Meteo (hors de France, ou quand le PIAF ne donne pas une
  heure entière), le premier pas est un quart d'heure déjà écoulé, celui qui s'est terminé quand Open-Meteo a répondu (« Heures des pas » dans
  [le contrat de la trame](embedded-frame.fr.md#rain5m)). Le « pluie dans environ N min » de la carte
  compte à partir de maintenant et saute les pas déjà écoulés. En France métropolitaine, les attributs donnent aussi les douze
  intensités par 5 minutes du PIAF de Météo-France (`rate_5m_mm_h`, mm/h, lues à environ 1 km du lieu) et `slots`, les neuf
  créneaux de l'ancienne « pluie dans l'heure » de Météo-France (5 minutes pendant la première demi-heure, puis 10 ; chacun
  avec `start`, `minutes`, `mm_h`, les créneaux de 10 minutes gardant la plus forte de leurs deux intensités) ; ailleurs, les
  deux valent null. **S'il pleut maintenant** (`wet_now`) est mesuré sur la dernière image du radar de Météo-France là où
  l'API la lit (`wet_now_source` à `radar`, avec `radar_utc`, `radar_mm_h`, `radar_near_mm_h` et `radar_far_mm_h`,
  ADR 0082 ; en France métropolitaine, il pleut aussi quand le pas du moment de la prévision est pluvieux et que le radar
  mesure une averse à 5 km ou moins, ADR 0100), sinon sur le pas de la prévision qui contient maintenant (`forecast`) : le
  PIAF paraît un quart d'heure après son heure, son pas du moment est donc une prévision faite avant. Le premier créneau (les
  5 minutes du moment) est alors celui du radar quand il a mesuré de la pluie sur le lieu (sinon le pas de la prévision), de même que le
  début du capteur « prochaine pluie » au format Météo-France tant qu'il pleut ; la carte dit « Il pleut » d'après le radar
  aussi. En Martinique et en Guadeloupe, l'API ne donne que la **demi-heure suivante** (le radar de Météo-France
  prolongé par Vigie, `horizon_minutes` à 30 dans les attributs, ADR 0050) : le capteur et le capteur « prochaine pluie » au
  format Météo-France restent **inconnus** (l'heure n'est pas connue), les attributs donnent les deux quarts d'heure et les six
  intensités par 5 minutes, et la carte dit « Pas de pluie dans la demi-heure » ou « Pluie dans environ N min », sa page Journée
  « Dans la demi-heure », avec pour source le radar prolongé par Vigie.
- **Rafale la plus forte, prochaines heures** (km/h) : la rafale la plus forte des 6 prochaines heures de `hourly` quand
  l'instance les donne, sinon de la prévision à court terme (`short_term`, AROME-PI en France, avec son propre horizon) ;
  attributs `at`, `forecast` (`hourly` ou `short_term`) et `horizon_minutes`. Inconnue quand aucune des deux ne donne de
  rafale : elle n'est jamais faite à partir du vent moyen.
- **Prochaine pleine mer** (une heure) : la prochaine pleine mer de `/v1/tides`, sa `height_m`, la prochaine basse mer et sa
  hauteur, et le crédit du modèle de marée. Inconnue dans les terres.
- **Écart à la normale** (°C, une différence de températures) : le maximum prévu aujourd'hui au lieu moins la normale du
  maximum du mois (1991-2020) de la station Météo-France la plus proche (`/v1/climate/normals`, lu deux fois par jour). Attribut
  `verdict`, le même jugement que l'écran Meridien : `heat_record` (maximum prévu au-dessus du record de chaleur du mois) ou
  `cold_record` (minimum prévu sous le record de froid), seulement pour une station qui mesure encore ; sinon `near_normal` sous
  1 °C, `above_normal` ou `below_normal`. Les autres attributs : `forecast_max_c`, `forecast_min_c`, `normal_max_c`,
  `normal_min_c`, `min_gap_c`, `mean_gap_c` (la moyenne des deux écarts, la règle de l'onglet Climat de la carte),
  `heat_record_c` et `heat_record_date`, `cold_record_c` et `cold_record_date`, `forecast_rain_mm` (la pluie prévue du jour), `rain_record_mm` et
  `rain_record_date` (le record de pluie en un jour du mois), `month`, `station`, `station_distance_km`,
  `station_altitude_m`, `station_active`, `sheet_edited`. Les fiches donnent les normales et records d'un **mois**, jamais d'un
  jour ; une station à une autre altitude que le lieu peut différer de plusieurs degrés. Inconnu hors de France et de ses
  territoires d'outre-mer, le jour du changement de mois jusqu'à la relecture des normales, et quand une valeur manque (jamais 0).

En France et dans ses territoires d'outre-mer (là où les normales répondent), l'entrée lit aussi le vent mesuré en ce moment
par la station de Météo-France la plus proche (`/v1/stations/wind`, dans une boîte de 0,3° de chaque côté du lieu, soit une
trentaine de kilomètres) et, toutes les heures, le danger de feux de forêt du département (`/v1/forest-fire`, Météo-France,
de juin à septembre) et l'indice pollen de la commune (`/v1/pollen-index`, Atmo France), et toutes les 3 heures l'humidité des
sols (`/v1/soil-moisture`, Météo-France) : en France métropolitaine et en Corse seulement, l'instance répondant « non couvert »
ailleurs ; toutes les 3 heures aussi, ce qu'a mesuré hier la station de Météo-France la plus proche (`/v1/climate/recent?days=1`).
Toutes les heures aussi, les gaz des sargasses échouées (`/v1/sargassum/gases`, bulletin de Madininair de chaque jour à
midi) : en Martinique seulement, « non couvert » ailleurs. Partout, toutes les 3 heures, la prochaine éclipse de Soleil que voit
le lieu (`/v1/sky/eclipses`, puis `/v1/sky/eclipses/{date}` pour celle-là : ses contacts, le Soleil à son maximum et les nuages
de cette heure, ADR 0061 de l'API) ; ses heures sont dites à l'heure du lieu ce jour-là, d'après le fuseau de Home Assistant
quand c'est celui du lieu (l'heure d'été a pu commencer ou finir d'ici là), sinon en UTC.
Cette mesure, ces réponses, les normales et les verdicts d'un spot (`/v1/activities/{spot_id}`, lus
seulement quand une carte demande un spot à moins de 60 km, et gardés 30 minutes) vont à la carte du tableau de bord, pas à des
entités : ils sont trop gros pour les attributs d'un état.

**Pour la carte**, l'intégration répond à vingt-sept commandes sur le WebSocket de Home Assistant lui-même : `vigie/card/entries`
et `vigie/card/spots` (pour l'éditeur de la carte), `vigie/card/data` (ce que la carte montre pour une entrée, avec les
verdicts de `spot`, un identifiant ou `auto` pour le spot le plus proche à moins de 20 km), `vigie/card/beach` (une plage de
la page Mer : `spot`, n'importe quel spot de l'instance), `vigie/card/mountain` (une station de la page Montagne : `lat`,
`lon`, et `top_m`, `base_m`, `ski_area` et `name`, tous facultatifs), `vigie/card/ski_areas` (les domaines skiables près d'une
station, pour l'éditeur), `vigie/card/place` (la page Lieu), `vigie/card/map`, `vigie/card/places`, `vigie/card/towns`, `vigie/card/towns_now` (le résumé des villes en entier), `vigie/card/town_places` (les plages et domaines skiables de France d'un cadre, tirés du résumé des villes), `vigie/card/wind_field`, `vigie/card/tide_field`, `vigie/card/tide_ports`,
`vigie/card/wind`, `vigie/card/radar` et `vigie/card/basemap` (la page Carte), et `vigie/card/favorites`, `vigie/card/favorites/set` et
`vigie/card/favorites/subscribe` (les plages gardées pour la page Mer), `vigie/card/saved_places`, `vigie/card/saved_places/set` et
`vigie/card/saved_places/subscribe` (les lieux gardés depuis la page Carte), `vigie/card/data_at` (la carte montrée pour l'un
d'eux : `lat`, `lon`), et `vigie/card/stations`, `vigie/card/stations/set` et `vigie/card/stations/subscribe` (les stations gardées
pour la page Montagne). La carte n'appelle jamais l'instance elle-même.
Les images du vent prévu et les tuiles du radar de pluie passent par des vues de Home Assistant, avec la connexion de l'écran
(`/api/vigie/{entry_id}/wind_field/{level}/{stamp}.png`, `/api/vigie/{entry_id}/radar/{area}/{epoch}/{z}/{x}/{y}.png`).

**Une station de la page Montagne** n'est lue que lorsqu'une carte la demande : quatre requêtes à l'instance, la météo à son
sommet et à sa base (`/v1/point?elevation=`, sans la mer), son bulletin d'avalanches (`/v1/avalanches`) et la neige au sol
de sa base à son sommet (`/v1/snow/depth`, demandée seulement quand l'altitude de la base est connue ; ADR 0053), gardées 10 minutes
et partagées par tous les écrans ; 6 stations au plus sont gardées. Les réponses sont réduites à ce que la page dessine. Une
instance plus ancienne que `elevation` répond à l'altitude de sa maille de prévision : l'intégration le dit alors
(`elevation_ignored`) plutôt que de dessiner la même météo au sommet et à la base. L'instance lit la météo à l'altitude arrondie à sa grille (50 m par défaut : 2 420 m
est lue à 2 400 m) et la donne dans `coordinates.elevation_m` ; l'intégration la dessine quand elle est à moins de la moitié
du plus grand pas qu'une instance peut choisir (1 000 m).

**Les altitudes d'une station viennent de son domaine skiable** quand elles ne sont pas saisies : l'intégration lit les domaines
skiables à moins de 30 km de la station (`/v1/ski/areas`, une fois par jour pour chaque lieu) et prend celui choisi dans l'éditeur
(`ski_area`), sinon le plus proche dont le nom est celui de la station (une ou deux fautes de frappe admises : « coterets » est
Cauterets), sinon celui où se trouve la station (à 1 km près) ; le plus haut bout de ses remontées donne le sommet, le plus bas la
base (le sol aux gares des remontées : le RGE ALTI de l'IGN en France, ADR 0059, le MNT Copernicus ailleurs). Le domaine le plus
proche ne suffit pas : un point de la vallée de Cauterets est à 2,9 km de Luz Ardiden et à 3,1 km de Cauterets. Une altitude
saisie l'emporte sur celle du domaine. Sans domaine, la base est l'altitude de la maille de prévision et le sommet est à saisir :
la page le dit, et ne lit rien à une altitude que personne n'a donnée. La page nomme le domaine dont viennent ses altitudes, et
crédite l'IGN et OpenStreetMap (OpenStreetMap et Copernicus hors de France).

**L'eau et les risques de la page Lieu** ne sont lus que lorsqu'une carte les demande, en France : les risques connus du lieu de l'entrée
(`/v1/risks/place`, Géorisques, relus une fois par jour) et les rivières et la nappe à proximité (`/v1/water/levels`, Hub'Eau,
toutes les 15 minutes), réduits à ce que la page dessine et gardés sur le disque avec la météo (ADR 0057 de l'API). En Martinique,
la page a un onglet Sargasses : chaque commune du bulletin de Madininair, la plus proche en haut, un point par capteur
à la couleur de son niveau d'H2S, la valeur la plus haute, et dessous les sites à partir de « moyen » (la réponse vient avec la
météo, pas avec la page). Jusqu'à la fin de la prochaine éclipse de Soleil que voit le lieu, un dernier onglet, Éclipse : le
Soleil dessiné au maximum comme le voit le lieu, le jour, le genre d'éclipse ici et la part du Soleil cachée (ou la durée de la
totalité ou de l'anneau), le début, le maximum et la fin avec la hauteur du Soleil, et les nuages de l'heure du maximum comme les
dit le site : une barre pour les mêmes heures des dix années passées et une pour les 51 scénarios de l'ensemble ECMWF (à partir
de 14 jours avant environ ; en pointillés jusque-là), chacune dégagé (25 % ou moins), entre les deux, couvert (75 % ou plus), et
à moins de 48 heures la couverture de la prévision heure par heure.

**Une plage de la page Mer** (un spot coché dans l'éditeur ou gardé d'une étoile sur la page Carte, ou celui de `spot` quand il
n'y en a aucun) n'est lue que lorsqu'une carte montre la page Mer : sa prévision heure par heure
(`/v1/surf/spots/{spot_id}?days=2`), l'eau à sa maille (`/v1/point` avec la mer), les sites de baignade surveillés à moins de
2 km (`/v1/sea/places`, France : la classe de leur eau sur quatre ans) et ses verdicts (`/v1/activities/{spot_id}`), gardés
30 minutes (les sites de baignade un jour) et partagés par tous les écrans ; 6 plages au plus sont gardées. Les réponses sont
réduites à ce que la page dessine.

**Le paysage des pages Mer et Montagne** ([ADR 0144](decisions/0144-the-landscapes-of-the-website-in-the-card.md), en anglais) est
celui du site : la plage ou la montagne elle-même pour quelques lieux de France, une illustration ailleurs, à l'heure choisie.
L'intégration le sert à côté de la carte (`/local/vigie/landscapes/` ou `/vigie/landscapes/`) : aucun autre site n'est appelé, et
rien n'est chargé avant l'ouverture d'une de ces pages. Il reste fixe avec `animations: none`, quand l'appareil demande moins
d'animations et sur un écran qui ne suit pas. Ce dossier est sous AGPL, comme le site, avec ses propres crédits ; le reste de
l'intégration est sous MIT.

**La page Carte** ([ADR 0048](decisions/0048-home-assistant-card-map-page.md), en anglais) est lue quand une carte qui l'a est
au repos ou l'ouvre : tous les spots de l'instance avec le verdict de chaque activité, le meilleur des heures de jour des 24
prochaines comme sur les épingles du site (`/v1/activities/overview`), et la houle, le vent et la marée de l'heure en cours
(`/v1/surf/overview`), gardés 30 minutes ; et les lieux du littoral français, ports, cales de mise à l'eau, mouillages,
sites de plongée et de baignade (`/v1/sea/places`, tout le catalogue par pages de 500, environ 4 000 lieux en 9 requêtes),
gardés un jour. Les deux sont partagés par tous les écrans. La carte elle-même est dessinée par MapLibre GL JS 6.14 (BSD
3-Clause), que l'intégration sert à côté de la carte du tableau de bord (`/local/vigie/maplibre/`, avec des copies compressées,
ou `/vigie/maplibre/`) : pas de CDN. Une carte du tableau de bord sans la page Carte ne la charge jamais ; une carte qui l'a la
charge une fois ses données dessinées, quand le navigateur est au repos, et ne fabrique la carte que lorsque la page
s'ouvre.

**Le fond de la page Carte** est celui d'OpenFreeMap, dans les deux styles du site. Quand le site de l'instance sert sa propre
copie des petits zooms (le monde entier jusqu'au zoom 5, la France et ses départements d'outre-mer jusqu'au 8 : vigie-web
`docs/basemap.md`), la carte dessine le style du site, qui lit ces tuiles-là, plusieurs fois plus légères, et celles
d'OpenFreeMap pour les autres. L'intégration lit ce style (`/data/basemap/dark.json` ou `light.json` de l'adresse de
l'instance) et le donne à la carte (`vigie/card/basemap`), gardé une heure, car le site ne le sert qu'à ses propres pages ; les
tuiles, elles, sont ouvertes à toutes les adresses et gardées un an par le navigateur. Une instance sans cette copie (une API
seule) n'y répond rien, et la carte dessine le style d'OpenFreeMap comme avant ; de même une carte qui n'a pas reçu le style en
3 secondes.

**La météo des villes de la page Carte** n'est lue que tant qu'une carte montre ce calque : la carte envoie les mailles de la
grille météo (0,05°) des villes que le fond nomme dans la vue, 40 au plus (`vigie/card/towns`), et l'intégration répond avec
ce qu'elle garde, après une requête au `/v1/points` de l'instance pour les mailles qu'elle n'a pas ou qui datent de plus de
15 minutes. Un seul lecteur par instance sert toutes les entrées et tous les écrans : un serveur public répond à `/v1/points`
20 fois par minute et 100 fois par heure pour une adresse, que tous les écrans d'une maison se partagent, si bien que
l'intégration envoie une requête toutes les 4 secondes au plus et 75 par heure (les trois quarts, un quart restant aux autres clients de la
maison), et attend le `Retry-After` d'un 429. Elle
répond avec ce qu'elle a et le nombre de secondes après lequel redemander (`retry_s` ; `paused` quand la part de l'heure est
épuisée). Pas le `/data/towns.json` du site lui-même : cette route appartient au site, pas à l'API, et une autre instance ne
l'a pas. Les réponses sont réduites à ce que dessinent les pastilles et la fiche.

**Au moment « maintenant », les pastilles viennent d'abord du résumé des villes de l'API** (`GET /v1/towns/weather`, ADR 0052
et 0089 de l'API), comme sur le site : une seule réponse que l'API tient prête pour une liste fixe d'environ 3 800 villes, avec
les conditions de chaque maille de la grille et la pluie de ses 3 prochaines heures. La carte demande avec `now` ; chaque ville
dont le résumé a la maille arrive avec sa ligne (`now`) et n'a pas besoin de `/v1/points`, et seules les autres mailles sont
lues comme plus haut. L'intégration demande le résumé quand une carte demande « maintenant » et que celui qu'elle garde a plus
de 5 minutes (le `max-age` de la réponse), avec son `ETag` (un 304 tant que l'API n'a pas relu ses villes, deux fois par heure)
; une ligne lue il y a plus de 2 heures n'est pas dessinée, et une réponse que l'API dit inutilisable (`stale`, pas `ok`) est
écartée aussitôt : ces mailles sont lues par `/v1/points`. La pluie d'une pastille tirée d'une ligne est celle du modèle sur 3
heures (`rain_3h_mm`). Une fois sa maille lue en entier (un autre moment de la barre puis retour, la fiche de la ville) et tant
que cette lecture est fraîche (lue sur l'instance il y a moins de 15 minutes : l'intégration dit l'âge de chaque lecture,
`age_s`, car elle sert aussitôt une maille gardée et la relit derrière), la pastille est tirée de celle-ci, comme sur le site :
sa pluie est alors celle de la prévision immédiate par 5 minutes sur l'heure qui vient (PIAF, en France ; un pas inconnu
n'ajoute rien), puis les heures du modèle après elle, prises par leur heure. Le crédit sous la carte nomme les sources des deux
quand les deux sont dessinées. Les autres moments de la barre et la fiche d'une ville lisent la maille en entier, comme avant. Le résumé
est une requête de plus dans la zone générale de l'API d'un serveur public (300 par minute pour une adresse), pas dans celle de
`/v1/points`.

**Les villes restent à leur place quand la carte bouge.** La carte demande ce résumé en entier (`vigie/card/towns_now` : toutes les
lignes, environ 4 900 mailles et 0,4 Mo sur le réseau de Home Assistant, une fois pour toutes les cartes de la page, puis seulement
quand l'intégration en a un plus récent, reconnu à son `tag`), si bien qu'une ville où la carte arrive a aussitôt sa météo. Son nom
s'affiche d'abord dans tous les cas, sa météo dès qu'elle est connue. Chaque ville a un zoom à partir duquel elle est dessinée, calculé
une fois d'après l'importance des villes et la place de leurs pastilles, jamais d'après la vue : déplacer la carte n'en retire aucune,
s'approcher ne fait qu'en ajouter, s'éloigner retire chacune une seule fois. De temps en temps, une ville laisse encore sa place à une
plus importante que le fond n'avait pas encore nommée. Les plages et les domaines skiables prennent la place que les villes laissent :
l'un d'eux n'apparaît que s'il peut rester au moins un demi-niveau de zoom. Une intégration sans cette commande est interrogée pour les
villes de chaque vue, comme avant.

**Le vent de la page Carte** fait deux calques de plus, éteints au départ, allumés dans le menu des calques. **Le vent
prévu**, dessiné en traînées qui bougent avec lui comme sur la carte du site : la carte demande la liste des grilles de
l'heure (`vigie/card/wind_field`, depuis le `/v1/wind/field` de l'instance,
[ADR 0038](decisions/0038-forecast-wind-of-the-map-as-images.md), en anglais), puis les images des niveaux dont la vue a besoin
(le monde, l'Europe, la France) par la vue ci-dessus ; l'intégration ne lit une image qu'une fois et garde les six dernières
pour tous les écrans, et ne donne que les images des deux dernières listes. La liste est redemandée toutes les 10 minutes et
quand l'heure change. Les traînées ne sont dessinées que tant que la page est vue : une autre page, un onglet caché ou un
écran éteint les arrête, et éteindre le calque les enlève (avec `prefers-reduced-motion`, elles restent immobiles). **Le vent
mesuré**, un badge pour chaque station au sol de Météo-France et chaque bouée, dans la couleur de sa moyenne, son bec tourné
vers où va le vent, la rafale en petit quand elle est bien au-dessus de la moyenne ; là où deux se toucheraient, le plus fort
est gardé ; un toucher ouvre sa fiche. L'intégration lit chaque station (`/v1/stations/wind`) et chaque bouée
(`/v1/sea/buoys`) toutes les 6 minutes au plus, au rythme où elles mesurent, et répond avec les points de la boîte que la carte
demande (`vigie/card/wind`, un peu plus grande que la vue). Une légende sous la carte dit l'heure de chacun et leurs couleurs,
ou que le vent n'est pas disponible. Une intégration ou une Vigie sans la météo ne les propose pas.

**Le radar de pluie de la page Carte** est un calque de plus, éteint au départ, comme sur la carte du site et celle de
l'appli : la pluie que les radars de Météo-France ont mesurée sur la France, les Antilles, La Réunion ou la Nouvelle-Calédonie
(la France quand la vue la recouvre, une zone d'outre-mer quand le centre de la vue s'y trouve, à partir du zoom 3), les 8
dernières images (35 minutes), la plus récente montrée d'abord. Un panneau en bas à gauche de la carte donne son heure, un
bouton qui joue les images en boucle (600 ms chacune, 1,5 s sur la plus récente), un curseur, la légende de l'instance et une
note : mesuré, pas une prévision. La carte demande la liste de la zone (`vigie/card/radar`, depuis le `/v1/radar/{area}` de
l'instance) quand le calque est allumé et toutes les 5 minutes, et dessine la plus récente image seule jusqu'à ce que le radar
joue ou que son curseur bouge, puis toutes. L'intégration lit une liste toutes les 2 minutes au plus et ne relaie que les
tuiles des images qu'elle a données, dans leurs zooms ; une tuile ne change jamais, elle est donc gardée (1 500 au plus) et
deux écrans qui la demandent en même temps partagent une seule requête. Les tuiles vont à l'instance 4 à la fois et 200 par
minute au plus, sous les 300 requêtes par minute d'un serveur public pour une adresse ; un 429 les met en pause pour son
`Retry-After`. Le radar ne joue que tant que la page est vue.

**Une même étoile sur chaque fiche de la carte**, en premier dans sa dernière rangée, pleine quand le lieu est gardé ; un second
appui le retire, et un troisième, avant de quitter la fiche, le remet comme il était (nom, icône, rang). Un spot de surf va dans les plages de la page
Mer ; une ville, une plage, un site de baignade ou un domaine skiable est gardé aussitôt avec son nom dans les lieux ci-dessous ; un
point n'a pas encore de nom : son étoile en demande un. Une plage qui est aussi un spot de surf n'a qu'une étoile, celle du spot. Une
montagne gardée près d'un domaine (5 km) est aussi un onglet de la page Montagne, après les stations et six en tout ; l'étoile de l'onglet de la station montrée la retire
(un appui sur une station de la configuration écrit la liste de l'entrée, comme l'éditeur, voir plus bas). La liste
du bouton « Lieux » et le menu du nom en tête montrent les trois ensemble, et un lieu montré par la carte a son étoile près de son nom.

**Où se montre une plage ou une montagne gardée** se choisit dans sa fiche, sous l'étoile, de la même façon pour les deux :
« Accueil » (le menu du nom en tête), la page de son genre (« Mer » ou « Montagne »), ou les deux, comme au moment de la garder. L'un
des deux reste coché : c'est l'étoile qui retire un lieu. La liste du bouton « Lieux » et la carte montrent toujours tout ce qui est
gardé. Une page en montre six au plus : la septième est gardée à l'accueil, et sa fiche le dit. Le choix appartient à l'entrée (`show`,
`home` ou `page`, sur le lieu ou la station ; à côté de la liste pour les spots de surf) ; une carte d'avant le laisse tel quel. Une
intégration d'avant l'efface à son premier changement de la liste (tout se montre alors aux deux endroits), et ne garde que six
spots de surf. Une plage qui n'est pas un spot de surf a aussi son onglet dans la page Mer, avec sa météo, les vagues au large et la
marée, et dit qu'il n'y a pas de prévision détaillée ; celle qui est à moins d'un kilomètre d'une
plage de lac ou de rivière connue n'a ni vagues ni marée.

**Les plages gardées pour la page Mer** appartiennent à l'entrée, dans le stockage de Home Assistant
(`.storage/vigie.favorites`), pas à un tableau de bord : une étoile sur le téléphone se voit sur la tablette aussitôt
(`vigie/card/favorites/subscribe`), et elle ne demande ni les droits d'un administrateur ni un tableau de bord enregistré de
nouveau. 20 au plus, dont 6 sur la page, chacune un spot de l'instance, près du lieu ou non. Tant qu'aucune n'est gardée, la carte montre les plages
de sa configuration (`beaches`) ; retirer l'entrée retire sa liste. Une plage que l'instance ne liste plus reste gardée jusqu'à ce
qu'on la retire, et n'empêche pas de changer les autres. Quand Home Assistant ne garde pas un changement fait dans l'éditeur, la
liste d'avant revient et l'éditeur le dit.

**Les stations de la page Montagne** appartiennent aussi à l'entrée (`.storage/vigie.stations`, 6 au plus) : l'éditeur les écrit
pour tous les écrans un instant après le dernier changement, sans que le tableau de bord soit enregistré, et les cartes ouvertes
suivent aussitôt (`vigie/card/stations/subscribe`). Comme les plages et les lieux, tout utilisateur de Home
Assistant peut l'écrire, sans les droits d'un administrateur. Tant que la liste n'a jamais été écrite, chaque carte montre les
`stations` de sa configuration ; le premier changement dans l'éditeur d'une carte écrit sa liste pour l'entrée, et cette liste passe
alors devant les `stations` de toutes les cartes, même celles qui en avaient d'autres : les ajouter à la liste dans l'éditeur pour
les revoir. L'éditeur ne retire jamais `stations` de la configuration d'une carte : elles y restent en secours, montrées quand
l'entrée n'a pas de liste (son fichier perdu ou pas écrit, l'entrée retirée puis rajoutée) ou avec une intégration plus ancienne que
ces commandes, où elles sont alors les seules à se changer. Retirer l'entrée retire sa liste.

**Les lieux gardés depuis la page Carte** ([ADR 0081](decisions/0081-places-kept-from-the-card-map.md)) : un double-clic, un
appui long ou un clic droit sur la carte montre la météo de ce point dans une fiche, lue pour sa maille comme celle d'une ville
(`vigie/card/towns`). On peut la garder sous un nom (40 caractères au plus) et une icône : une maison de campagne, un coin de
pêche. Les lieux appartiennent à l'entrée, comme les plages gardées (`.storage/vigie.saved_places`, 20 au plus, vus par tous les
écrans aussitôt par `vigie/card/saved_places/subscribe`), et se montrent sur la carte en épingles nommées et dans la liste de son
bouton « Lieux ». Un point à moins de 100 m d'un lieu déjà gardé est ce lieu : le garder sélectionne le lieu au lieu d'en créer
un second. Dès qu'un lieu est gardé, le nom du lieu en tête de la carte les liste : toute la carte montre alors ce lieu
(son accueil, ses détails, ses alertes et ses normales ; ni la page Mer ni les rivières et les risques de la page Lieu, qui sont ceux du lieu de Home Assistant),
jusqu'à ce que le lieu de Home Assistant soit choisi de nouveau ou que la carte reste une minute sans qu'on la touche (sauf
si elle est réglée pour rester sur sa page, `idle: none`).
L'intégration ne lit un tel lieu que quand une carte le demande (`vigie/card/data_at`) : sa météo, sa marée, ses normales et ses
alertes, par la même instance, gardées aussi longtemps que celles du lieu de Home Assistant (10 minutes, 6 heures, 12 heures ;
les alertes 5 minutes), pour 8 lieux au plus ; le reste de ce que la carte montre pour
le lieu de Home Assistant (le vent mesuré, les feux de forêt, les pollens, les séismes, le spot) n'est pas lu pour lui, et la
carte ne montre rien à sa place. Retirer l'entrée retire ses lieux.

**Ce que la carte montre est aussi gardé sur disque**, pour qu'après un redémarrage de Home Assistant la carte et sa page Carte
répondent avant l'instance. La météo du lieu, sa marée, ses normales, les spots, leurs verdicts, les vues d'ensemble de la
carte et les lieux de la côte sont écrits dans `.storage/` avec l'heure de chaque lecture, une minute au plus après une
lecture. Un fichier n'est écrit que quand ce qu'il contient a été relu, et sans indentation : `vigie.cache.<entry>` (la météo
du lieu, sa marée, ses normales, son danger de feu de forêt : environ 75 Ko, toutes les 10 minutes), `vigie.spots.<entry>`,
`vigie.activities.<entry>`, `vigie.overview.<entry>` et `vigie.surf_overview.<entry>` (chacun quand un écran l'a demandé,
toutes les 30 minutes au plus, les spots une fois par jour), `vigie.places.<entry>` (une fois par jour) et
`vigie.towns.<digest of the instance's address>` (les villes de la page Carte). Sur un vrai Home Assistant, les écritures sont
passées d'environ 140 Mo par jour (un seul fichier de toutes les parties, indenté, à chaque lecture de la météo) à environ
11 Mo, plus 13 Mo au plus tant qu'un écran garde la page Carte affichée. Au démarrage, ils sont relus d'abord : une partie dans sa période est utilisée telle quelle ; une
partie qui l'a dépassée, mais de quelques heures ou jours au plus (les nôtres, `*_KEEP` dans `const.py`, pas un fait d'une
source), est servie aussitôt et relue en arrière-plan ; une plus ancienne est lue et attendue, comme avant. La météo du lieu
n'est réutilisée que si elle a été lue moins d'une heure avant : sa première lecture se fait alors en arrière-plan, et
l'entrée ne l'attend plus (les vigilances sont toujours lues avant que l'entrée soit mise en place, comme avant). Rien
n'est changé dans ce qui est gardé : `read_utc` dans `vigie/card/data` est l'heure à laquelle la météo a été lue. Les lieux
sont servis depuis cette copie pendant qu'ils sont relus chaque jour (neuf pages à la suite). Retirer l'entrée retire ses
fichiers.

### Pour les cartes écrites pour l'intégration Météo-France (deux capteurs)

Certaines cartes de tableau de bord ont été écrites pour l'intégration Météo-France de Home Assistant lui-même : la carte
Météo-France de HACF, Weather Plus Card. Deux capteurs leur donnent la pluie de l'heure et les vigilances de Vigie au format
exact de cette intégration ([ADR 0046](decisions/0046-home-assistant-meteo-france-format-sensors.md), en anglais), si bien
qu'elles les montrent sans rien changer de leur côté. Weather Plus Card trouve les deux toute seule ; dans la carte de HACF,
réglez `rainForecastEntity` et `alertEntity` sur eux.

- **Prochaine pluie** (`sensor.vigie_home_next_rain`, en français `..._prochaine_pluie` ; avec l'option météo) : le début de
  la première partie de l'heure qui n'est pas sèche, inconnu quand toute l'heure est sèche ou n'est pas connue.
  `forecast_time_ref` est le début de l'heure (ISO, UTC) et `1_hour_forecast` le mot de chacune des neuf parties de l'heure,
  avec les clés que l'intégration de Météo-France leur donne : `"0 min"` à `"25 min"` par 5 minutes, puis `"35 min"`,
  `"45 min"`, `"55 min"` pour les trois parties de 10 minutes. En France métropolitaine, les neuf créneaux du PIAF de
  Météo-France ; ailleurs, les quatre pas de 15 minutes du modèle de prévision répartis sur eux, une partie à cheval sur deux
  pas prenant le plus fort (un modèle, pas un radar). Les mots sont ceux de Météo-France, d'après l'intensité : sous
  0,2 mm/h `Temps sec`, sous 1,6 `Pluie faible`, sous 6 `Pluie modérée`, puis `Pluie forte`.
- **Vigilance météo** (`sensor.vigie_home_weather_alert`, en français `..._vigilance_meteo`) : `green`, `yellow`, `orange` ou
  `red` (`green` là où le niveau maximal dit `none`, inconnu là où il est inconnu), et un attribut par phénomène des
  vigilances en cours ou annoncées, dans les mots de Météo-France : `Vent violent`, `Pluie-inondation`, `Orages`,
  `Inondation`, `Neige-verglas`, `Canicule`, `Grand-froid`, `Avalanches`, `Vagues-submersion`, chacun avec `Vert`, `Jaune`,
  `Orange` ou `Rouge`. Une vigilance pour une pluie qui inonde est `Pluie-inondation`, une crue de rivière `Inondation` ; les
  feux, le brouillard et les autres vigilances ne comptent que dans l'état.

- **Vigilance aujourd'hui** et **Vigilance demain** (`sensor.vigie_home_vigilance_today` et `..._vigilance_tomorrow`, en français
  `..._vigilance_aujourd_hui` et `..._vigilance_demain` ; seulement là où les vigilances de Météo-France couvrent le lieu, donc la
  France et l'outre-mer), au format de l'intégration « Vigilance Météo France » de HACF, pour **sa carte**
  (`custom:meteo-france-vigilance-card`, [`hacf-fr/meteo_france_vigilance`](https://github.com/hacf-fr/meteo_france_vigilance)),
  qui n'a alors besoin d'aucune clé Météo-France : `type: custom:meteo-france-vigilance-card` et
  `entity: sensor.vigie_home_vigilance_today` suffisent. L'état est la couleur la plus haute du jour local (`green`, `yellow`,
  `orange`, `red` ; inconnu quand la source de Météo-France n'a pas répondu, que sa réponse a plus de 3 heures ou qu'une vigilance ne peut être ni graduée ni placée),
  et `phenomena` liste chaque phénomène du jour avec son mot, sa couleur et ses créneaux, tels que Météo-France les a publiés.
  Le titre de la carte est le nom de l'entrée. Pas de carte de France (l'API n'en sert pas) ni de capteur du littoral à part ; le
  jour change à la prochaine lecture de l'API. ([ADR 0086](decisions/0086-home-assistant-vigilance-sensors-for-the-hacf-card.md).)

Ces mots restent en français quelle que soit la langue de Home Assistant, comme dans l'intégration de Météo-France : les
cartes les comparent. Pour les automatisations, préférez le niveau maximal et la pluie de l'heure suivante, qui gardent les
valeurs de l'API.

## Automatisations toutes faites

Quatre automatisations à importer d'un bouton, puis à remplir sans YAML : *Paramètres → Automatisations → Blueprints*. Vous choisissez ce
qu'elles font (une notification, un volet, une vanne). Elles sont livrées avec les fichiers de l'intégration, mais ne s'ajoutent pas seules.

| Automatisation | Ce qu'elle fait | |
| --- | --- | --- |
| **Linge avant la pluie** | Agit quand la pluie est attendue dans les minutes choisies, au plus une fois toutes les deux heures. | [![Importer : Linge avant la pluie](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Flaundry_before_rain.yaml) |
| **Store avant les rafales** | Agit quand la plus forte rafale prévue dans les 6 prochaines heures atteint votre limite. Une prévision, pas une mesure : gardez le capteur de vent du store. | [![Importer : Store avant les rafales](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fawning_before_gusts.yaml) |
| **Vigilance orange ou rouge** | Agit quand une vigilance officielle apparaît sur le lieu ou s'aggrave, aux niveaux choisis. | [![Importer : Vigilance orange ou rouge](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml) |
| **Arrosage sauf pluie** | À l'heure choisie, n'arrose que si trop peu de pluie est prévue dans les prochaines heures. Il ne connaît pas la pluie déjà tombée. | [![Importer : Arrosage sauf pluie](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fwatering_unless_rain.yaml) |

Aucune n'est un dispositif de sécurité : une prévision peut se tromper, et quand l'instance est en panne rien n'est dit (le jardin, lui, est arrosé).

## La carte du tableau de bord

La météo, les vigilances, la mer et les normales du lieu, sur des pages qu'on fait glisser ou qu'on choisit dans une barre,
dans l'esprit de la carte Météo-France de la communauté. Elle est fournie avec l'intégration
(`custom_components/vigie/frontend/vigie-card.js`), donc **aucune ressource à ajouter à la main**, et elle correspond toujours
à l'intégration qui la nourrit. Après une mise à jour de l'intégration, recharger la page suffit.

Pour la voir avant d'installer quoi que ce soit : la [démo en ligne](https://axellum.github.io/vigie-api/), cette carte sur
des réponses de l'API enregistrées à trois lieux publics (`demo/` ; `python tools/record_card_demo.py` les enregistre de
nouveau). Sa page Carte se dessine sur le fond d'OpenFreeMap, le seul autre site que la démo appelle.

Comment le frontend la reçoit ([ADR 0044](decisions/0044-home-assistant-card-as-a-dashboard-resource.md), en anglais) : là où
les tableaux de bord gardent leurs ressources dans le stockage (le réglage par défaut) et où la configuration a un dossier
`www`, l'intégration copie la carte dans `www/vigie/` (avec une copie compressée) et l'inscrit elle-même dans *Settings,
Dashboards, Resources* (Paramètres, Tableaux de bord, Ressources) sous la forme `/local/vigie/vigie-card.js?v=…`, comme les
cartes de HACS. La carte est alors là dès la première seconde d'un redémarrage de Home Assistant, avant que les intégrations
soient mises en place. Sinon (ressources en YAML, pas de dossier `www` au démarrage de Home Assistant), Home Assistant la
charge depuis le chemin propre à l'intégration à chaque page, comme avant ; un tableau de bord ouvert pendant que Home
Assistant démarre montre alors « Configuration error » jusqu'à ce que la page soit rechargée. Retirer la dernière entrée Vigie
retire cette ressource et cette copie.

La carte garde sa dernière réponse, dans le navigateur, et la dessine aussitôt pendant qu'elle redemande à Home Assistant,
pour apparaître en même temps que les autres cartes ; une réponse de plus de 30 minutes n'est pas dessinée, et une requête qui
échoue montre son erreur, jamais la réponse gardée.

On l'ajoute comme n'importe quelle carte : modifier un tableau de bord, *Add card* (ajouter une carte), « Vigie ». Son éditeur
règle tout ce qui suit ; en YAML :

```yaml
type: custom:vigie-card
entry_id: 0123456789abcdef   # facultatif : l'entrée Vigie (la première avec l'option météo si absent)
name: Home                   # facultatif : le nom affiché (sinon le nom de l'entrée, sans « Vigie »)
pages: [home, details, place, sea, map, mountain]   # facultatif : les pages montrées, dans cet ordre (`details` est la page Journée ; `alerts` et `normal` d'une ancienne carte sont la page Lieu, `surf` et `plage` la page Mer)
start_page: home             # facultatif : la page d'ouverture
idle: return                 # return : retour à la page d'ouverture après une minute sans toucher ; cycle : la page suivante toutes les 20 s ; none
idle_delay: 60               # facultatif : les secondes sans toucher avant cela (5 à 3600 ; sinon 60 pour return, 20 par page pour cycle)
idle_pages: [home, map]      # facultatif : les pages que cycle fait défiler (toutes si absent)
spot: auto                   # auto : le spot le plus proche à moins de 20 km ; none ; ou l'identifiant d'un spot (l'éditeur liste les spots à moins de 60 km)
beaches:                     # facultatif : les plages de la page Mer, 6 au plus, chacune une pastille (sans elles : le spot ci-dessus),
  - biarritz-plage-des-corsaires   # jusqu'à ce qu'une étoile ou l'éditeur en garde pour l'entrée (voir plus bas) ; l'identifiant d'un spot
weather_entity: weather.home # facultatif, hors de France : cette entité sur l'accueil, à la place de la météo de Vigie
forecast_style: clouds       # les heures et les jours de l'accueil : clouds (les nuages, comme l'écran Meridien, par défaut), classic ou sky
hours_style: sky             # facultatif : le style des heures seules (sinon forecast_style)
days_style: classic          # facultatif : le style des jours seuls (sinon forecast_style)
home_blocks: [now, sky_band, rain_hour, season, hours, days]   # facultatif : les blocs de l'accueil (tous si absent)
home_order: [now, days, hours]   # facultatif : l'ordre de ces blocs ; ceux qui manquent suivent dans l'ordre habituel
home_hours: 48               # facultatif : le nombre d'heures de la bande, 24, 48 ou 72 (toutes si absent)
home_days: 7                 # facultatif : le nombre de jours de la bande, 5, 7, 10 ou 14 (tous si absent)
home_touch: day              # ce qu'ouvre un toucher sur une heure ou un jour : day (la page Journée, par défaut), none, ou une page de la carte
rain_style: auto             # la pluie des heures et des jours dans les trois styles : auto (le dessin du style, par défaut), veil, ribbon, columns ou figures
wind_style: auto             # le vent des heures et des jours dans les trois styles : auto (le dessin du style, par défaut), band, pills, line ou figures
sky_animation: false         # true : les gouttes tombent et l'éclair s'allume (jusqu'au sol dans le ciel dessiné, dans les icônes ailleurs)
icon_style: meridien         # les icônes météo : meridien (celles de l'écran, par défaut), line, duo ou badge
text_size: normal            # normal, large (15 % plus grand) ou larger (30 %) : toute la carte, qui devient plus haute, sauf la carte de la page Carte et ce qui est posé dessus (moins sur une carte étroite)
density: normal              # la place autour des blocs et entre eux : normal, compact ou airy (aérée : l'accueil fait alors quelques pixels de plus)
animations: auto             # none : rien ne bouge (ni gouttes, ni éclairs, ni traînées du vent, ni glissement des marées)
wind_unit: kmh               # kmh, kn (nœuds), ms (m/s) ou mph ; l'onglet Vent de la page Mer s'ouvre en nœuds, sauf si ms ou mph est demandé
temp_unit: c                 # c ou f ; une entité météo montrée sur l'accueil garde les siennes
stations:                    # facultatif : les stations de la page Montagne, 6 au plus, jusqu'à ce que l'éditeur en garde pour l'entrée (voir plus haut)
  - name: Gourette           # le nom affiché
    latitude: 42.96          # la position (l'éditeur la règle sur une carte)
    longitude: -0.335
    ski_area: ski-gourette-1a2b   # facultatif : le domaine skiable dont les remontées donnent les altitudes (sinon celui du nom, ou de la position)
    base_m: 1350             # facultatif : l'altitude de la base, en mètres (sinon le plus bas bout des remontées du domaine, ou la maille de prévision)
    top_m: 2400              # facultatif : l'altitude du sommet, en mètres (sinon le plus haut bout des remontées du domaine)
```

L'identifiant d'un domaine skiable est celui de `GET /v1/ski/areas` (`ski-gourette-1a2b` ci-dessus est inventé) ; l'éditeur liste
les domaines à moins de 30 km de la position, le plus proche en premier, et dit sous chaque altitude ce que prend une case vide.

**Pourquoi les deux altitudes** : une maille de prévision fait environ 5 km de large, et en montagne son altitude peut être
très loin de celle d'une station (mesuré le 27/11/2026 : la maille de Gourette se trouve 320 m au-dessus du village et y est
plus froide de 2,6 °C). La page Montagne demande la météo du sommet et de la base chacune à sa propre altitude.

**Les heures et les jours de l'accueil** existent en trois styles. *Nuages*, par défaut, les dessine comme l'écran Meridien :
les nuages par étage (hauts, moyens, bas), la lumière du soleil, une courbe des températures, la pluie en voile au pas le
plus fin de la réponse, comme le ciel dessiné, avec sa quantité sous chaque heure (et dessous sa probabilité) et chaque jour, puis le vent et sa rafale ;
ses jours ombrent chaque nuit du haut des nuages jusqu'au-dessus des quantités, sous les icônes, les nuages et le voile, plus
sombre dans le thème clair pour qu'elle s'y voie comme en sombre.
*Classique* donne une tuile à chaque heure et à chaque jour, plus proche des premières versions de la carte : l'icône, les
températures, la pluie (sa quantité, et dessous sa probabilité), l'UV dès 3, la neige, le soleil, le vent et sa rafale. Les deux
coiffent chaque heure et chaque jour d'un petit en-tête, teinté du neutre au doré selon l'ensoleillement, comme le ciel
dessiné. *Ciel dessiné* (`sky`) donne à chaque heure et à chaque
jour une case avec un petit en-tête (l'heure ; le jour), teinté du neutre au doré selon l'ensoleillement (la lumière de
l'heure ; les heures de soleil du jour sur sa durée), et dessous le ciel de l'écran Meridien : de la nuit au jour avec le lever et le coucher du soleil, gris sous
les nuages et bleu au soleil, les étoiles la nuit et la lueur de l'aube et du soir ; les trois couches de nuages tassées en
haut, aussi épaisses qu'elles couvrent, l'éclair d'un orage en elles ; sous elles ce qui tombe (gouttes, bruine, neige, grêle, brouillard), la pluie
tranche par tranche et le reste d'après le code du temps de chaque heure, sur un voile de la pluie (bleu le jour, plus sombre la nuit) ; les températures écrites sur le ciel ; à son pied, juste au-dessus du vent, l'arc du soleil du lever
au coucher, rempli de la lumière prévue (seulement là où la réponse la donne), et la pluie en voile sous le trait de l'arc, d'autant plus
haut qu'elle tombe fort (les mêmes paliers logarithmiques que les colonnes des autres styles), en nuances de bleu jusqu'à
16 mm/h, puis orange, et rouge dès 32 mm/h. À côté, le trajet de la lune de son lever à son coucher, un peu plus bas, son
sommet à son passage au méridien, rempli de points argentés selon le clair de lune à attendre (sa part éclairée, moins les nuages
moyens et bas, la nuit seulement), le disque au sommet dans sa phase et éclairé du côté vu du lieu, d'après les passages que
calcule l'instance (`moon` de la réponse : une instance qui ne les donne pas ne dessine pas de lune) ; les heures du soleil et
de la lune ne sont pas écrites sur les heures, un point au pied de l'arc du soleil marque son lever et son coucher. Sous le ciel, le vent est une bande teintée par sa force (ardoise sous 20 km/h,
puis les six crans de ses chiffres, en plus sombre ; une forte rafale compte pour 60 % de sa vitesse), avec sa provenance, sa vitesse et,
5 km/h ou plus au-dessus, sa rafale dans une petite pastille après elle.
Les jours commencent demain (les heures ont aujourd'hui), avec un jour de moins en vue que dans les autres styles, pour des
cases plus grandes ; leur courbe écrit le maximum et le minimum de chaque jour, à leur heure et dans sa colonne (les autres
styles écrivent ses sommets et ses creux).
L'heure en cours a une case deux fois plus large, avec ses détails au pas le plus fin de la réponse : la température du moment,
la lumière en W/m², sa pluie par 5 minutes (les gouttes sur les minutes de la prévision immédiate qui pleuvent, le
pas du moment tel que le radar le mesure) et son cumul, le vent du moment et la plus forte rafale de ses quarts d'heure. Le ciel est un tableau : il reste sombre en thème clair. Les trois montrent les mêmes 72 heures et
défilent de la même façon.

**L'orage et le gel, pareils dans les trois styles.** Un éclair marque chaque heure orageuse, en haut à droite de sa tuile, de sa
colonne ou de sa case, et suit le nom de chaque jour orageux, de la couleur de son niveau : les éclairs d'AROME sur les heures
qu'il prévoit (en France, environ deux jours), et au-delà ou hors de France un code du temps d'orage (95 à 99), compté comme
probable ; pas d'éclair quand aucun des deux n'en donne. Les températures prennent leur couleur d'une seule échelle pour toute
la carte : sous 0 °C, des couleurs à elles, de la lavande au violet, puis au magenta à mesure qu'il fait plus froid ; un chiffre
écrit « 0° » ou moins les prend. Dès 1 °C : bleu, blanc à 14 °C, vert de 18 à 20, jaune jusqu'à 24, puis rouge à 35, en plus foncé
sur un thème clair (`docs/temperature-scale.json`, la référence de tous les affichages de Vigie). La courbe des jours écrit une basse
par nuit et une haute par jour, à leur heure.
Les courbes des nuages et du ciel dessiné marquent 0 °C d'un trait pointillé quand elles le traversent, qui s'interrompt sous
les chiffres écrits en travers. Le ressenti et l'eau de mer sont colorés comme l'air. Chaque chiffre se lit à 4,5:1 au moins là où
il est écrit : sur la carte et les tuiles, sur les colonnes du style Nuages (à travers leur teinte à la hauteur du chiffre, sous
tout le chiffre : à cheval sur le bord d'une nuit ou de deux jours, sur les deux) et sur la scène de la plage, sombre dans les
deux thèmes.

**Les chiffres des bandes aux couleurs de leurs crans, et aucun tiret.** Un chiffre prend la couleur de son cran, la même que
dans les tableaux de la Mer et de la Montagne, et garde la couleur du texte sous le premier. Dans les styles Classique et
Nuages : le vent et les rafales dès 20, 29, 39, 50, 62 et 75 km/h (forces 4 à 9 de Beaufort : gris-bleu, jaune, orange, brique, rose, violet ; une seule échelle pour toute la carte, la boussole, la bande du Ciel dessiné, les tuiles de la page Mer et les pastilles de la page Carte comprises) ;
la pluie d'une heure à ses classes, une seule échelle pour toute la carte (des bleus, puis orange dès 16 mm/h et rouge dès 32), et la pluie d'un jour à la classe de son heure la plus pluvieuse ; la probabilité de
pluie dès 30 et 60 % aux deux premières classes de la pluie ; le soleil d'un jour dès 1, 3 et 6 heures en dorés ; dans le style
Classique, la neige fraîche dès 1, 5 et 20 cm en lavandes. En thème clair, chaque classe a son bleu plus
soutenu, à partir de #356d8b : les bleus pâles ne s'y lisent pas. Seul le radar de la page Carte garde les couleurs de ses
images, avec sa légende. Dans le ciel dessiné, la pluie des heures et des jours prend les
mêmes classes ; le vent reste blanc sur sa bande, et les rafales prennent les six mêmes paliers en pastilles
et en ligne. Chacun se lit à 4,5:1 au moins sur la carte et sur une tuile de jour ou de nuit, dans les deux thèmes ; dans le
style Nuages, chacun se lit sur sa colonne, là où il est écrit (la ligne du soleil d'un jour sur l'or d'une colonne ensoleillée). Les températures gardent les couleurs de
leur échelle : sur les tuiles du style Classique, elles se lisent telles quelles, et le style Nuages rend chacune lisible sur sa
colonne, là où elle est écrite.
Aucun tiret : une valeur que la réponse ne donne pas est masquée ; les jours du style Classique n'ont plus de barre du minimum
au maximum, ni la pluie du style Nuages de trait sous elle.

**Chaque bande son style, et seulement les blocs voulus.** Les heures et les jours peuvent prendre chacun leur style
(`hours_style`, `days_style` ; `forecast_style` règle les deux, comme dans les cartes réglées avant eux). La pluie et le vent
prennent les mêmes dessins dans les trois styles (`rain_style`, `wind_style`) ; `auto`, par défaut, garde celui de chaque
style : le voile et la bande de la force du vent dans le ciel dessiné, le voile et les chiffres dans les nuages, les chiffres
dans le classique. La pluie peut être un voile (`veil`), un ruban (`ribbon`), de fines colonnes bleues (`columns`, les jours
par 3 heures) ou ses seuls chiffres (`figures`) ; le vent une bande teintée par sa force (`band`), des pastilles (`pills`),
une courbe au-dessus de la bande de ses rafales (`line`) ou ses seuls chiffres (`figures`). Un vent dessiné porte ses rafales,
et les jours des styles Classique et Nuages l'écrivent sans son unité ; sur leurs tuiles, sa courbe, ses chiffres, ses flèches
et ses rafales se lisent à 4,5:1 dans les deux thèmes. Les cartes réglées avant gardent `sky_rain` et `sky_wind`, lus pour le
seul ciel dessiné ; l'éditeur visuel écrit les réglages communs à leur place, et jamais les valeurs par défaut. `home_blocks` ne garde que certains blocs de l'accueil, quel que
soit l'ordre où ils sont écrits : le moment et ses jauges (`now`), la course du soleil et la lune (`sky_band`), la pluie de l'heure
(`rain_hour`), la ligne de la saison (`season`), les heures (`hours`) et les jours (`days`) ; les bandes qui restent prennent
la place libérée. Avec l'accueil seul (`pages: [home]`) et une partie seulement des blocs, la carte est aussi haute que ce
qu'elle montre (dans une vue en sections, sa hauteur suit son contenu) au lieu des 824 px des autres pages. `home_order`
est l'ordre des blocs, à part de `home_blocks` pour qu'une carte réglée avant ne change pas ; sur une carte de 640 px ou plus, la
pluie et la saison restent à côté du moment, où qu'il soit.

**L'éditeur visuel** a six rubriques : Mes lieux, Accueil, Apparence, Pages, Alertes et Avancé (repliée). Les blocs de l'accueil, les
pages, les plages et les lieux enregistrés se rangent en glissant leur ligne ou avec ses flèches ; les plages, les stations et les
lieux enregistrés appartiennent à l'entrée, pour tous les écrans, et le reste à cette carte. Il n'écrit jamais une valeur par défaut.
Les alertes se règlent par une automatisation de Home Assistant : la rubrique dit où. Les couleurs des vigilances ne
se règlent pas.

**La pluie sous les nuages du ciel dessiné** dit sa quantité : la pluie faible (moins de 1 mm/h), modérée (moins de 4), forte
(moins de 16) et très forte ont chacune des gouttes plus grosses et plus serrées, de la couleur de la légende (des bleus, orange
dès 16 mm/h, rouge dès 32), avec un liseré sombre et un reflet ; au moins le niveau du code du temps (un code de forte pluie
dessine des gouttes de forte pluie) ; la bruine est en fins points pâles. La pluie tombe tranche par tranche, au pas le plus fin de la réponse : par 5 minutes sur
l'heure de la prévision immédiate (le pas du moment tel que le radar le mesure), puis par quart d'heure sur les heures
d'AROME-PI (environ cinq), puis par heure ; chaque case dessine ses gouttes sur les seules minutes qui pleuvent, quoi que dise le
code de son heure, et écrit sous elle la quantité de ses tranches dès 0,05 mm (la case du moment dans ses détails), et une fine barre au pied
du ciel marque chaque tranche de la couleur de sa pluie. Une seule règle dit où il pleut, celle de la tuile de la pluie : un quart
d'heure d'AROME-PI pleut quand il nomme une précipitation ou apporte 0,05 mm au moins, un pas de la prévision immédiate quand son
taux dépasse zéro, une heure dès 0,1 mm ; les gouttes, la barre et le voile montrent toutes ces tranches, et aucun ne montre les autres. Les barres de la tuile de la
pluie et les quarts d'heure de la page Journée suivent la même règle ; dans la tuile, un quart d'heure qui finit dans l'heure
de la prévision immédiate reste éteint, comme le radar la voit. Avec `sky_animation: true`, chaque goutte quitte sa
rangée sous les nuages et tombe jusqu'au sol, lentement (3 à 5,4 s, d'autant plus lentement qu'il pleut peu), sous les arcs du soleil et de
la lune et en s'écartant de la courbe des températures, de ses chiffres et des heures écrites sur le ciel ; l'éclair d'un orage
illumine son nuage d'une lueur douce toutes les 10 secondes environ ; dans les styles Classique et Nuages, les gouttes des
icônes tombent et leur éclair s'allume ; rien ne bouge quand le système demande moins d'animations.

**Les icônes météo** sont le jeu d'icônes de la famille Vigie ([ADR 0045](decisions/0045-home-assistant-card-weather-icons.md), en anglais), les dessins de l'écran Meridien, en
quatre styles : *Meridien*, les formes propres à l'écran ; *Trait*, un contour ; *Duo*, le contour rempli de sa couleur au
tiers ; *Pastille*, un glyphe plein sur un carré teinté de la couleur du temps. Leurs couleurs suivent le thème clair ou
sombre de Home Assistant, comme le reste de la carte, et les heures de la nuit montrent la lune.
| Page | Ce qu'elle montre | Où |
| --- | --- | --- |
| Accueil | L'horloge et la date en tête de page à la place du titre (le lieu et l'heure de la dernière lecture à droite) ; maintenant (icône, température dans sa couleur, le temps et le ressenti) avec quatre jauges : le vent (une boussole, sa vitesse, sa direction et sa rafale), la pression (un cadran, sa tendance en un mot : en hausse, stable, en baisse), l'humidité (une goutte qui se remplit : sec, confort, humide, très humide) et la qualité de l'air (un anneau et son mot) ; dessous, seulement quand la station de Météo-France utilisable la plus proche mesure du brouillard (France métropolitaine, mesure de 30 minutes au plus), une ligne courte avec sa distance et son heure (« Brouillard mesuré à 8 km, à 7 h 36 ») : c'est une mesure à cette station, donc l'icône et les mots du temps ne la suivent pas (sur la page la plus pleine, neige et avalanches à la fois, la bande du ciel lui cède sa place) ; puis la bande du ciel : la course du soleil sur la journée avec l'heure présente, le lever et le coucher, la durée du jour et son écart avec la veille, l'UV du moment et le plus fort du jour, et la lune (sa phase dessinée, sa part éclairée, croissante ou décroissante) ; un écran mural ajoute, dans la rangée des jauges, les nuages par étage (haut, moyen, bas) et l'isotherme 0. Les jauges et l'UV ont des couleurs à seuils : le vent vert sous 20 km/h, bleu sous 40, jaune sous 60, orange sous 80, rouge au-delà ; la pression rouge sous 990 hPa, bleue sous 1005, grise sous 1020, jaune sous 1035, orange au-delà ; l'humidité orange sous 30 %, verte sous 60, bleue sous 80, bleu pluie au-delà ; l'UV selon l'échelle de l'OMS (vert, jaune dès 3, orange dès 6, rouge dès 8, violet dès 11). Ensuite la pluie de l'heure suivante en 12 barres de 5 minutes (prévision immédiate du radar, sinon AROME-PI ; elle ouvre Détails), avec la quantité de cette pluie selon AROME-PI ; quand AROME prévoit de la foudre maintenant, ou dans les 24 heures sans pluie dans l'heure, une tuile d'orage à la place (« Orage probable demain de 9 h à 16 h », son pic, et un éclair sur les colonnes des heures concernées) ; quand l'heure reste sèche mais qu'AROME-PI voit de la pluie dans les six heures, quand elle vient et combien, une barre par quart d'heure jusqu'à six heures ; sous la tuile, quand AROME-PI voit de la pluie ou de la neige dans ses six heures, une bande d'une barre par quart d'heure jusqu'à six heures, avec sa fin et la quantité de l'ensemble (elle ouvre Détails ; quand l'Accueil ne tiendrait pas dans la carte, elle perd sa ligne de texte, puis cède sa place), la ligne la plus forte de la saison (elle ouvre l'onglet Risques de la page Lieu), les heures, heure par heure, et les jours, deux bandeaux qui défilent de côté sur les 72 heures et tous les jours de la réponse, 7 heures et 5 jours visibles sur un téléphone (une colonne de 52 px ou plus pour une heure, de 72 px ou plus pour un jour : jusqu'à 18 heures et 9 jours sur un écran mural). Les heures et les jours sont des colonnes teintées par leur soleil (du gris à l'or, bleu marine la nuit ; l'heure en cours et aujourd'hui cerclés), avec la température, la pluie et le vent ; les jours en une seule courbe de la température heure par heure, tirée de `temp_hourly` (la température de chaque heure sur 14 jours) quand l'instance la donne : un voile dessous, les nuits en bandes sombres derrière (du coucher au lever du soleil au lieu), un point et la température seulement à ses sommets et à ses creux (dès que la courbe s'en éloigne de 1,5 °C), à leur heure, pour lire quand un jour est le plus froid et le plus chaud ; elle traverse les jours qu'elle couvre entiers, jusqu'à un trou de plus de 3 heures inconnues, et les jours d'après (ou tous, avec une instance sans la série) gardent deux courbes, la plus haute et la plus basse ; la pluie de chaque jour en voile heure par heure, aux couleurs du Ciel dessiné (son échelle est dans le titre des jours), avec sa quantité dessous (« 2 mm » dès 0,5 mm, sinon « sec »), son vent en km/h et ses rafales (les plus fortes des heures, sinon `gust_max` du jour) sur une ligne à part. Sous les icônes, trois rangées de petits traits donnent les nuages par étage (hauts, moyens, bas ; plus opaques quand le ciel est plus couvert, les traits des heures couvertes se rejoignent), et sous les températures une ligne en pointillé donne le rayonnement solaire à venir (du gris à l'or selon sa force, pleine pour un ciel clair à midi en cette saison ; les heures écrivent le pic de chaque jour en W/m²) : par heure dans les heures, par 3 heures dans les jours, d'après `sky_hourly` (14 jours) quand l'instance le donne, sinon d'après les heures (72). De la couleur seulement là où elle dit quelque chose : une température dans la couleur de sa valeur, la pluie, le vent et sa rafale dès 20 km/h dans les couleurs de leurs crans, gris en dessous (les jauges ont leurs couleurs, plus haut). Quand la réponse donne les heures d'ensoleillement d'un jour (`sunshine_h`), le jour les dit sous son icône (« ● 6 h », le point doré pour un jour de soleil ; Détails les dit aussi) et sa colonne est teintée par leur part de la durée du jour ; un jour sans elles garde l'estimation d'après la couverture nuageuse. Sous les jours, quand une de leurs nuits s'annonce pluvieuse (de 20 h à 8 h, dès 2,5 mm en une heure ou 10 mm en tout, `night_rain`, ADR 0128 de l'API), une ligne le dit avec la quantité approchée (« Nuit pluvieuse de mardi à mercredi, environ 11 mm »), car l'icône d'un jour est celle de sa journée ; sans les quantités quand la page n'a plus de place, et sur la page la plus pleine la bande du ciel lui cède la sienne. Les heures demandent une instance qui les donne (ADR 0040 de l'API). La vigilance est la pastille de l'en-tête, nommée par son phénomène. | Partout ; hors de France, voir plus bas |
| Journée | Une journée heure par heure. Un toucher sur une heure, un jour ou le titre d'une bande de l'Accueil l'ouvre sur ce jour et cette heure, dans les trois styles (au clavier : Tab jusqu'à la bande, les flèches d'une colonne à l'autre, Entrée), et « ‹ Accueil » ou Échap ramène au même endroit ; glisser fait toujours défiler la bande. Son onglet ouvre aujourd'hui, et un jour s'ouvre depuis l'Accueil même si la page n'est pas cochée. Le jour entre deux flèches et le bandeau des jours (14 au plus) ; une phrase calculée sur les heures dessinées (« Pluie de 14 h à 18 h, 4 mm, de 7° à 12°. ») ; l'heure choisie (temps, température, ressenti, pluie, vent, vigilances en vigueur à cette heure), puis la frise où on la choisit : le ciel et ses étages de nuages, la température, la pluie, le vent et un éclair sur chaque heure de foudre qu'AROME prévoit ([ADR 0055](decisions/0055-lightning-forecast-from-arome.md)) ; puis le soleil, l'UV le plus fort, la chance de pluie, le soleil et la lune du jour. Aujourd'hui montre les 24 heures à partir de maintenant. Les 72 heures de l'API disent tout ; ensuite la température, la pluie et le ciel continuent heure par heure, et le vent est dit une fois pour le jour. Sous aujourd'hui, la pluie au plus fin : les périodes jusqu'à demain midi (sec, pluie, pluie faible, accalmie), l'heure suivante par 5 minutes (prévision immédiate du radar), les prochaines heures par quart d'heure (AROME-PI : quantités, rafales, grêle et visibilité) ; et sous les jours qu'elles couvrent, les chances par 3 heures (PE-AROME : pluie de 1 mm, rafales de 56 km/h, orage ; neige, rafales de 93 km/h et grêle quand un créneau en a). Dans l'heure, la prévision immédiate et AROME-PI peuvent ne pas être d'accord ; la carte montre les deux, chacun dans son bloc. | Partout où l'instance donne la météo ; hors de France, sans AROME-PI ni PE-AROME |
| Mer | Choisissez une plage parmi les favoris ou gardez-la avec l’étoile de la carte. **Plage** s’ouvre sur le paysage de la plage (la mer, l’air et l’eau à l’heure choisie), puis un ruban des 72 prochaines heures (la marée avec ses pleines et basses mers, les coefficients estimés et les heures de baïnes, la houle heure par heure dans la couleur de la note de Vigie, le vent et ses rafales), l’état à l’heure choisie, un tableau horaire centré sur cette heure (chaque chiffre dans la couleur de son cran : le vent et les rafales dès 20 km/h dans les crans du site, la pluie dans ses classes (des bleus, puis orange et rouge), l’air sur la rampe des températures, les vagues dès 0,5 m), le soleil, le classement de l’eau et les prévisions. **Surf** indique la houle, son incidence et les coupes du fond disponibles. **Vent** compare le vent moyen et les rafales en nœuds ou en km/h et indique leur orientation par rapport au rivage. On choisit une heure en glissant ou en touchant le ruban, avec ses flèches ou au clavier, ou avec une colonne du tableau ; « Maintenant » revient à l’heure courante. Le ruban est en haut des trois onglets, qui conservent cette heure et la plage choisie. Quand l’API ne donne rien pour une heure (l’air après 49 heures, la prévision détaillée après 28, les verdicts des activités après les heures qu’elles jugent), la page la laisse vide. Sans fiche de plage, les marées et la mer du lieu restent disponibles. | Près de la côte |
| Carte | Tous les spots de l'instance sur une carte, colorés par leur verdict de surf (le meilleur des heures de jour des 24 prochaines, dans les bleus du site ; leur fiche donne aussi le kite et le bateau), un dans chaque zone de la carte : les plages gardées d'abord, puis les meilleurs verdicts, les autres en zoomant ; les 12 meilleurs avec le chiffre de leur heure (la houle et sa période ou le vent) et la flèche de la marée ; en zoomant, les sites de baignade, puis les ports, cales de mise à l'eau, mouillages et sites de plongée du littoral français. Un toucher ouvre une fiche : pour un spot, ses trois verdicts, son heure, une étoile qui le garde parmi les plages de la page Mer (6 au plus, partagées par tous les écrans) et un bouton vers sa page Mer ; pour un lieu, son genre, la ville proche et la classe de son eau. Le bouton en haut à gauche montre les calques : **la météo des villes**, allumée au départ, dessine une pastille pour chaque ville que le fond nomme dans la vue, comme sur la carte d'accueil du site (le ciel et la température dans sa couleur, une goutte et les millimètres quand de la pluie est attendue dans les 3 heures, la rafale quand le vent souffle fort), avec une barre pour l'échéance montrée (maintenant, dans 3, 6 et 9 heures, demain à 8 et 14 h, les deux jours suivants : la plus haute et la plus basse) ; un toucher sur une pastille ouvre la fiche de la ville (maintenant, la pluie de l'heure, les six prochaines heures, le jour). Les plages et les domaines skiables de France ont des pastilles de la même liste, avec une bande de couleur, montrées et espacées comme les villes. La bande d'une plage est la mer elle-même, aussi haute derrière son drapeau blanc que la marée est pleine, avec une flèche pour son sens, et une deuxième ligne donne l'heure de la prochaine pleine ou basse mer (lue toutes les 3 heures dans `/v1/beaches/tides` de l'instance ; le drapeau seul sur un lac, là où il n'y a presque pas de marée, et pour un jour entier de la barre) ; les sommets d'un domaine sont blancs aussi bas que descend la neige du modèle de Météo-France, et sa deuxième ligne donne l'épaisseur de neige en haut, maintenant et dans les heures qui viennent, tant que ce modèle n'a pas plus de 3 jours (la fiche donne son jour ; après 15 jours les sommets sont dessinés comme inconnus). Un domaine se montre dès le zoom où le fond nomme une ville, une plage dès celui d'un village. Ils passent après toutes les villes, villages compris, et ne prennent jamais leur place : les domaines d'abord, celui qui a le plus de remontées, puis le plus grand dénivelé (lus toutes les 3 heures dans `/v1/ski/snow-summary` de l'instance), puis les plages, comme sur le site. La fiche d'une plage ajoute sa mer du moment (vagues, eau), ses prochaines pleine et basse mers, l'UV du jour et la classe d'un site de baignade à un kilomètre au plus, et un bouton **Plage** vers la page Mer du spot de surf le plus proche (5 km au plus) ; la fiche d'un domaine ajoute ses altitudes, avec la température du moment en haut et en bas et la hauteur de neige, et un bouton **Montagne** vers la page Montagne sur ce domaine. Un bouton manque quand la carte n'a pas cette page, ou qu'aucun spot n'est assez près. **Le vent prévu** (traînées qui bougent avec lui, d'après les images de l'heure de l'instance) et **le vent mesuré** (un badge pour chaque station et bouée, dans la couleur de sa moyenne, avec sa rafale ; un toucher ouvre sa fiche), tous deux éteints au départ, avec une légende sous la carte. **Le radar de pluie**, éteint au départ : les 35 dernières minutes des radars de Météo-France sur la France et les zones françaises d'outre-mer, avec un bouton qui les joue, un curseur et sa légende. **Les marées (océan)**, éteintes au départ, répondent à une question à la fois : **Maintenant** (où la mer est haute, en bleu, et basse, en sable), **Quand ?** (la pleine mer comme une vague qui voyage, un trait pour chaque heure où elle arrivera) et **Combien ?** (le marnage, de la mer basse à la mer haute), avec un bouton qui fait défiler les 48 prochaines heures, une phrase qui dit ce que montre la carte, dix ports de France avec leur prochaine marée et, sous la carte, ce que la météo ajoute à la marée calculée aux marégraphes, pourquoi la marée est forte ou faible (la Lune et le Soleil) et les coefficients estimés de quatorze jours. Un toucher sur un port ouvre ses quatre prochaines marées, un toucher sur un jour montre les siennes (tant que valent les constantes astronomiques de l'instance, une semaine). Les autres couches et les spots se mettent en retrait pendant les marées, avec un lien qui les remet ; les villes et les plages restent, à l'heure présente. Le choix est gardé par chaque écran. Un doigt fait défiler le tableau de bord, deux déplacent la carte. Le fond est celui du site (OpenFreeMap, sombre ou clair selon le thème de Home Assistant) : il demande WebGL2 et Internet, et le dit quand il ne peut pas dessiner. Un double-clic, un appui long ou un clic droit montre la météo d'un point, à garder sous un nom (les lieux gardés, plus haut). | Partout |
| Lieu | Une page pour ce que disaient trois pages avant le 19/12/2026 (Alertes, Lieu et Normal ?, devenues ses onglets), avec un menu court : **Synthèse**, **Eau & Sols**, **Risques**, **Climat**, puis Sargasses et Éclipse quand elles existent (ci-dessous). Un onglet sans rien à montrer n'est pas dans le menu, mais l'onglet Risques est toujours là, comme l'était la page Alertes (il dit que les vigilances sont inconnues quand elles ne sont pas lues), et l'onglet Climat est là quand les normales sont lues et qu'il a quelque chose à dessiner (au moins les rafales prévues, comme les dessinait la page « Normal ? »). La page s'ouvre sur sa **Synthèse**, qui dit sur un seul écran, sans défilement : les vigilances officielles en vigueur (ou qu'elles sont inconnues, quand elles ne sont pas lues : rien n'est dit des rivières alors) (les phénomènes les plus forts avec leur fin, une barre pour le premier, la vigilance crues de Vigicrues du lieu, et les autres lignes de la saison en pastilles qui ouvrent l'onglet Risques) ; le **massif** de la position (le bulletin d'avalanches en vigueur : son niveau sur une échelle de cinq, ses problèmes, son émetteur et sa fin ; la position est celle de l'entrée, envoyée à cinq décimales, donc le massif et la sécheresse sont ceux du lieu) ; la station de la rivière principale et ses 48 heures, la nappe, la sécheresse de VigiEau et l'humidité des sols ; les risques à l'adresse (quatre au plus) et ceux de la commune ; les normales et records du mois avec la prévision du jour comparée, la pluie du jour face à son record et ce que la station a mesuré la veille. Une carte étroite la dessine de plus en plus serrée (une courbe plus basse, trois risques de la commune, aucun, puis plus de notes sous la rivière) : les onglets disent tout. **Eau & Sols** : la station de rivière à moins de 20 km qui mesure un débit la plus proche du lieu, sa hauteur et son débit maintenant et leur évolution sur 48 heures (une courbe, un point par heure), son débit face à la médiane des débits moyens du mois (un cinquième en dessous ou un quart au-dessus, une règle de la carte), la vigilance crues de Vigicrues à proximité et les autres stations près d'elle ; le piézomètre à moins de 20 km qui a mesuré dans les 60 derniers jours, sa profondeur sous le sol et la place de son niveau parmi la même saison des autres années (très bas à très haut, avec 10 ans ou plus), avec le jour de la mesure (un piézomètre peut avoir des semaines de retard) ; la ligne de la sécheresse (VigiEau, dès la vigilance) et celle de l'humidité des sols. **Risques** : l'ancienne page Alertes, entière : le niveau officiel, une ligne par phénomène avec sa fin sur une frise, le titre de l'émetteur tel qu'il l'a émis, le lien vers son bulletin ; en France les tronçons de rivière sous vigilance à proximité (Vigicrues) ; les lignes de la saison (ci-dessous) sauf la sécheresse et les sols, qui sont dans l'onglet Eau & Sols ; les séismes à proximité ; puis ce que Géorisques sait du lieu, naturels puis technologiques, ceux à la position d'abord, puis ceux de la commune (les argiles avec leur niveau ici et dans la commune, la zone sismique, la classe radon, les installations classées à moins de 5 km et combien sont Seveso), et le lien vers le rapport complet. Des relevés bruts, pas des vigilances. **Climat** : l'ancienne page « Normal ? », entière : un thermomètre du mois à la station de Météo-France la plus proche (ses records de froid et de chaleur du mois avec leur jour, les normales, et le minimum et le maximum du jour face à eux), la pluie du jour face au record de pluie en un jour, plus large les rafales prévues face à leur record et le vent mesuré maintenant à côté, et, sur une ligne, ce que la station a mesuré hier (avant-hier tant que Météo-France ne publie pas hier, dès 11 h 30 UTC). Les fiches donnent les records d'un mois, pas d'un jour. Une carte dont la configuration liste `alerts`, `place` ou `normal` (dans `pages`, dans `start_page`) montre cette seule page, ouverte sur l'onglet de la page listée (`alerts` : Risques, `normal` : Climat, `place` : la Synthèse), et l'éditeur la propose une seule fois. La page ne dit que ce que l'API sert. | La Synthèse et l'onglet Risques partout ; les rivières, la nappe, les risques de Géorisques et le climat en France |
| Montagne | Les stations choisies dans l'éditeur, en pastilles, et trois onglets. **Domaine** (ouvert au départ) : le paysage de la montagne (en France), puis le niveau d'avalanche du bulletin avec son massif, ses étages, ses problèmes et la rose de leurs expositions, et la neige au sol à la base, au poste nivo-météo le plus proche et au sommet ; une frise des 72 prochaines heures au sommet (l'isotherme 0 °C heure par heure entre les lignes du sommet et de la base du domaine, le vent et ses rafales de la maille du modèle, à 10 m de son sol et non au sommet, les précipitations de l'heure en barres, les nuits), avec un seul curseur (glisser ou toucher la frise, ses flèches, le clavier, ou une colonne du tableau ; « Maintenant » revient ; un geste dessus ne fait pas défiler le tableau de bord), et dessous le tableau des heures centré sur l'heure choisie (le ciel et la température au sommet, la température à la base, le vent et les rafales, l'isotherme 0 °C ; chaque chiffre dans la couleur de son cran, l'isotherme selon le pied et le sommet du domaine ; 8 colonnes sur une carte large, 5 sur un téléphone). L'isotherme de chaque heure est confrontée aux températures du sommet et du pied : une iso au-dessus d'une altitude sous 0 °C, ou sous une altitude au-dessus de 0 °C, n'est pas dessinée comme celle du modèle. Ce que disent les températures est dessiné à la place : 0 °C sous le pied ou au-dessus du haut (un triangle du côté extérieur de cette ligne, `<` ou `>` dans le tableau), ou, avec le pied au-dessus de 0 °C et le haut en dessous, une iso placée par Vigie sur la droite entre les deux températures (en pointillés, `≈` dans le tableau, à 50 m près) ; une note sous le tableau dit laquelle et pourquoi. Sous 0 °C au pied et au-dessus en haut (une inversion), l'iso du modèle reste et la note dit que le pied est plus froid. Le garde-fou ne voit que les signes : une iso que les températures ne contredisent pas reste celle du modèle. **Avalanche** : le bulletin d'avalanches en vigueur (ses niveaux par altitude, les expositions de ses problèmes sur une rose, les problèmes, la tendance ou ce qui vient ensuite, le lien vers le bulletin officiel). **Altitude** : le danger d'avalanche, l'isotherme 0 °C maintenant et où elle va sur 3 jours (d'après les seules iso du modèle que les températures ne contredisent pas : jamais une iso placée par Vigie, ni le bout du domaine qu'une iso dépasse), la prochaine neige fraîche au sommet ; la neige au sol du sommet jusqu'à la base (le modèle d'enneigement de Météo-France tous les 300 m, terrain plat, et la dernière mesure du poste nivo-météo le plus proche, en bleu à son altitude ; seulement dans les massifs français des bulletins d'avalanches) ; les 24 prochaines heures au sommet et à la base (deux courbes de température autour de 0°, les précipitations en blanc pour la neige et en bleu pour la pluie, partagées quand il neige en haut et pleut en bas : estimées d'après la température de l'heure, la page le dit) ; les 7 prochains jours au sommet (neige fraîche, plus haute et plus basse, vent à 10 m du sol). Sous les pastilles de chaque onglet, une phrase : la prochaine neige ou pluie des 24 heures au sommet, jusqu'à la base ou non, puis le prochain beau jour. L'onglet et l'heure sont gardés tant que la page reste. Rien n'est dessiné que nulle source ne donne : l'API sert les précipitations de l'heure, pas la neige de l'heure, et ni webcam, ni limite pluie-neige, ni inclinaison des pentes. | Avec une station ; les bulletins là où Vigie en relaie un (massifs français, Suisse, Tyrol) |

**Les lignes de la saison** ne sont montrées que lorsqu'il y a quelque chose à dire, la plus forte d'abord, chacune avec sa
source et sa page officielle :

| Ligne | Montrée quand | Couleur |
| --- | --- | --- |
| Avalanches | un bulletin d'avalanches est en vigueur pour la zone (BRA de Météo-France, SLF, Avalanche.report), quel que soit son niveau | celle de l'échelle : 1 vert, 2 jaune, 3 orange, 4 et 5 rouge |
| Sécheresse | des restrictions d'eau sont en vigueur (VigiEau : alerte, alerte renforcée, crise) ; une veille sans restriction n'est pas montrée. Quand VigiEau n'a pas pu être lu, ou n'a pas tout publié, la page Lieu dit « Sécheresse : inconnue », avec la raison et un lien ; l'accueil ne dit rien | alertes orange, crise rouge |
| Pollens, en France métropolitaine et en Corse | l'indice de la commune (Atmo France, niveaux 1 à 6) est « faible » (2) ou plus aujourd'hui ou les jours suivants ; la ligne donne chaque jour et les taxons | 2 vert, 3 jaune, 4 orange, 5 et 6 rouge |
| Pollens, ailleurs en Europe | une espèce atteint 1 grain/m³ dans les jours à venir (modèle CAMS) | neutre : le modèle ne donne aucun seuil sanitaire |
| Sols | l'humidité du sol sur 10 jours n'est pas « autour de la normale » pour la saison (Météo-France, 1991-2020) ; la ligne dit tous les combien un sol pareil revient | sec : jaune, orange, rouge ; humide : neutre (l'échelle en bleu) |
| Feux de forêt | le danger du département est modéré (2 sur 4) ou plus demain ou après-demain (Météo-France, de juin à septembre). Quand il n'a pas pu être lu, la page Lieu dit « Feux de forêt : non lu », avec les alertes ; l'accueil ne dit rien | 2 jaune, 3 orange, 4 rouge |
| Sargasses, en Martinique | l'H2S du dernier bulletin de Madininair (moyenne des 24 h avant midi) est « moyen » (3 sur 5) ou plus sur un site d'une commune à 10 km ou moins ; la ligne donne les communes proches, combien de leurs capteurs et leur valeur la plus haute | 3 jaune, 4 orange, 5 rouge |
| Éclipse | une éclipse de Soleil que voit le lieu arrive dans les 30 jours (catalogue de la NASA, calculé par Vigie) ; la ligne donne la part du Soleil cachée, les heures, la hauteur du Soleil et les nuages de l'heure du maximum (années passées, puis ensemble ECMWF, puis prévision heure par heure) | neutre |

Les couleurs suivent les niveaux propres à chaque source ; aucune n'est un niveau de vigilance officiel.

Les anciennes pages `surf` et `plage` sont regroupées sous `sea`. Une carte qui démarrait sur `surf` ouvre encore Surf.
Les coupes Litto3D (2020-2022) ont des hauteurs grossies 5 fois, la même échelle pour toutes les plages. Un trou de 50 m au plus est
relié en pointillé et dit « non mesuré » au toucher ; le reste du fond non mesuré est hachuré. Le calcul du déferlement et de la largeur de sable
suppose que le niveau moyen du modèle coïncide avec l’altitude zéro IGN69. Les bancs de sable évoluent. Ces estimations
ne conviennent ni à la navigation ni à une décision de sécurité.

**Une page sans rien pour le lieu n'est pas montrée**, même cochée : dans les terres il n'y a pas de page Mer, et, hors de
France, une page Lieu sans ses rivières, ses risques ni son climat ; sans station pas de page Montagne. Hors de France, l'Accueil et
la page Journée sont les mêmes qu'en France, avec la météo que l'instance donne pour le lieu (celle d'Open-Meteo) : la pluie de
l'heure y est par quarts d'heure, l'en-tête dit où l'instance ne relaie pas d'alerte officielle, et le dernier séisme proche prend la ligne de la saison. Une entité météo choisie dans l'éditeur
garde l'Accueil : la carte la montre à la place, dite comme telle. Sans l'une ni l'autre, l'Accueil montre les vigilances, les
séismes et la marée.

Elle suit la langue de Home Assistant (français ou anglais) et son mode sombre (deux thèmes de la famille Vigie) ; son fond est
celui du tableau de bord. À partir de 640 px de large, elle prend la disposition d'un écran mural (la barre en haut à droite,
les heures à côté de « maintenant »). Elle fait 824 px de haut (13 rangées et toute la largeur d'une section de la vue en
sections) et la page d'accueil tient toujours, sans texte coupé (sur une carte étroite ses
courbes sont plus plates, « maintenant » se met en colonne à côté de ses jauges, qui passent dessous quand un texte
serait coupé, la bande du ciel tient sur une ligne, puis les blocs se rapprochent, la pastille de saison s'affine et les icônes des jours rapetissent, la date de l'en-tête s'abrège, la ligne sous la tuile de pluie
prend deux lignes et les jours sont dits par leur seul nom) ; une page plus longue rend la carte aussi haute qu'elle, au lieu de défiler dedans (dans une vue en
sections, les rangées suivent la carte). Quand les noms des pages
ne tiennent pas dans leurs onglets (six pages sur un téléphone), la barre montre leurs icônes, chacune nommée pour les
lecteurs d'écran ; un écran mural abandonne d'abord les icônes à côté des noms. Glissez vers la gauche ou la droite, ou
utilisez les touches fléchées, pour changer de page (sur une bande d'heures ou de jours, les touches fléchées la font
défiler) ; Échap ferme un menu ou une fiche de la carte. Chaque page sauf la page d'accueil cite les fournisseurs de ce qu'elle
montre, relayés par l'instance.

Ses limites sont celles des données : elle ne montre que le niveau **officiel** ; la marée est celle du large, calculée par
l'instance (dans une baie la vraie marée peut venir une heure ou plus plus tard, et elle n'est pas faite pour la navigation) ;
les verdicts d'un spot sont des règles de Vigie, pas un conseil de sécurité ; il en va de même pour l'heure des baïnes (aucun
texte officiel ne dessine où elles sont) ; la classe d'un site de baignade est celle de ses quatre dernières saisons, pas l'eau
du jour, et une plage « surveillée en saison » ne l'est pas tous les jours ; « plus doux » ou « plus frais que la normale » est
une règle de la carte (à plus de 1 °C des normales en moyenne), pas de Météo-France. Une valeur que les données ne donnent pas
n'est pas dessinée.

## Envoi et relève

L'intégration est déclarée `cloud_polling` : par défaut elle lit l'instance publique par Internet, et la relève. Un envoi
ne vient en plus que d'une instance qui fait tourner son planificateur. Le `WS /v1/stream` de l'API dit à un client qui suit un
lieu quand une vigilance pour lui est apparue, est montée ou s'est terminée, **mais seulement quand l'instance fait tourner son
planificateur** (`VIGIE_SCHEDULER=1`, voir [« Configuration »](run.fr.md#configuration)). Donc :

- L'intégration interroge `/v1/health` ; si `scheduler.running` est vrai, elle ouvre le flux, suit le lieu, et chaque
  `vigilance_push` pour ce lieu lui fait **relire `/v1/vigilances` aussitôt** (avec votre rayon de rivière). L'envoi est un
  signal de lecture, pas la donnée : il n'y a qu'un seul endroit qui calcule les états et les événements.
- Elle se reconnecte avec un délai croissant (de 5 s à 5 minutes) quand le flux se coupe, et interroge de nouveau `/v1/health`
  toutes les 15 minutes quand l'instance n'a pas de planificateur.
- **La relève ne s'arrête jamais**, à l'intervalle que vous avez réglé. C'est le repli, et tout le mécanisme pour une
  instance sans planificateur (l'instance est alors lue toutes les 5 minutes par défaut, et le flux n'est même pas ouvert :
  l'ouvrir ferait construire à l'instance tout son instantané pour rien).

Le coût pour l'instance est une lecture en cache par entrée et par intervalle ; les sources sont interrogées aussi rarement que
leur propre rythme le permet (voir [« Appels aux sources »](run.fr.md#appels-aux-sources)).

La météo du lieu n'a pas d'envoi : elle est lue toutes les 10 minutes. Avec son option cochée, un lieu coûte à l'instance
environ 144 lectures de `/v1/point` par jour, 144 de `/v1/stations/wind` en France, 24 de `/v1/forest-fire`, de `/v1/pollen-index` et de `/v1/sargassum/gases` et 8 de `/v1/soil-moisture` et de `/v1/climate/recent` en France, 8 de `/v1/sky/eclipses` et de `/v1/sky/eclipses/{date}`, 4 de
`/v1/tides`, 2 de `/v1/climate/normals`, 1 de `/v1/surf/spots`, et au plus 48 de `/v1/activities` par spot qu'une carte
montre (ADR 0042) ; une plage qu'une carte montre sur sa page Mer ajoute au plus 48 lectures de `/v1/surf/spots/{spot_id}` et de
`/v1/point`, 1 de `/v1/sea/places` et 1 de `/v1/surf/spots/{spot_id}/seabed`. Ces réponses sont aussi mises en cache par l'instance.

## L'essayer sans attendre une vigilance

Le `POST /v1/simulate` de l'API injecte des dangers (séismes, tsunamis...), pas des vigilances officielles : il ne peut rien
faire dire à `/v1/vigilances`, et il est coupé sauf si l'instance définit `VIGIE_ENABLE_SIMULATION=1`. Pour voir les entités et
les événements fonctionner, ce dépôt a une fausse instance qui sert les deux routes que lit l'intégration, avec les
vigilances que vous choisissez, **toutes étiquetées `SIMULATION`**, et aucun contact avec un fournisseur :

```
python tools/fake_instance.py --port 8099
```

Ajoutez ensuite une deuxième entrée de l'intégration (un autre nom, un lieu quelconque) avec l'adresse de la machine qui la
fait tourner (sous « Avancé »), par exemple `http://<PC address>:8099`, et changez les vigilances (PowerShell 5.1) :

```
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/set?phenomenon=wind&level=YELLOW"
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/set?phenomenon=wind&level=ORANGE"
Invoke-RestMethod -Method Post "http://<PC address>:8099/fake/remove?phenomenon=wind"
```

À la prochaine relève (jusqu'à l'intervalle ; baissez-le à 1 minute dans les options) le capteur passe au jaune et l'entité
événement déclenche `new`, puis `upgraded` (avec `previous_level`), puis `ended`. (`tests_ha/test_fake_instance.py` joue
exactement cela sur du vrai HTTP.) Supprimez l'entrée quand vous avez fini. La fausse instance n'a aucune
authentification : lancez-la sur un réseau de confiance. Elle ne sert pas la météo : pour son entrée, l'entité météo et ses
capteurs restent indisponibles (ou décochez l'option), et les vigilances fonctionnent comme décrit.

**Pour voir la carte sans l'instance publique**, lancez-la avec `--replay tests_ha/fixtures` : elle sert alors aussi les
routes météo, à partir des vraies réponses enregistrées pour Biarritz le 22/11/2026 (et des vigilances en vigueur alors),
chaque heure qu'elles contiennent ramenée à maintenant. Donnez à l'entrée le lieu de Biarritz. C'est un rejeu d'une vieille
lecture, pas la météo d'aujourd'hui : dites-le partout où vous le montrez. Le job `card` du workflow fait exactement cela dans
un vrai Home Assistant (`tools/card_in_home_assistant.py`).

## Limites

- **Il vous faut une instance**, et elle doit être joignable depuis Home Assistant. L'intégration n'en démarre pas.
- **Elle ne fait que lire.** Elle interroge des routes `GET` et suit son lieu sur le flux ; elle n'envoie aucun `POST`, `PUT`,
  `PATCH` ni `DELETE` (un test le vérifie), si bien qu'une instance qui définit `VIGIE_ADMIN_TOKEN` (toute écriture le demande
  alors) n'exige rien dans l'intégration.
- **Certaines vigilances ne peuvent pas être rattachées à un point.** Les vigilances qui ne nomment que des codes `EMMA_ID` de
  MeteoAlarm (Italie, Espagne, Autriche, Pologne...) n'ont pas de forme fournie ([`SOURCES.md`](../SOURCES.md)), et les alertes
  du NWS qui nomment des zones (UGC) au lieu d'un polygone ne sont pas rattachées non plus. Pour un tel lieu, le capteur est
  *unknown* tant que les sources en listent (`not_matchable` dit combien), jamais `none` : une liste vide n'est pas « rien à
  craindre ».
- **Le Canada (ECCC)** est lu par MSC GeoMet, qui n'a pas répondu lors d'une vérification le 20/10/2026. Quand une source ne
  répond pas, le capteur est inconnu (ou au niveau des autres sources, s'il y en a), et `sources` dit `unavailable`.
- **La France a deux sources** qui disent deux choses : MeteoAlarm, une couleur par département, et Vigicrues, une couleur par
  tronçon de rivière. Quand un tronçon de rivière dit une crue que la vigilance « inondation » de MeteoAlarm du département
  disait déjà, l'API retire la vigilance du département de sa réponse ; vous pouvez donc voir un `ended` pour elle à côté d'un
  `new` pour le tronçon.
- **Les vigilances annoncées comptent.** Une vigilance pour demain est dans le niveau et dans la liste ; comparez son `onset`
  à l'heure pour la distinguer d'une vigilance en vigueur.
- **Les mots sont ceux de l'émetteur.** Seul le titre est gardé dans les attributs, dans une seule langue ; l'API les a tous.
- **La première lecture est la référence.** Après un redémarrage de Home Assistant, une vigilance déjà en vigueur ne déclenche
  pas `new`.
- **Diagnostics** (les trois points de l'entrée, *Download diagnostics*) masquent le titre de l'entrée, les coordonnées et
  l'adresse de l'instance, et gardent les vigilances telles que lues ; leur zone est le nom d'une région.
- **Les séismes ne sont pas des vigilances.** Une magnitude dit la force d'un séisme, pas ce qu'il a fait là où vous êtes. Les
  flux ne listent rien sous la magnitude 4,5, l'USGS garde le dernier jour et l'EMSC ses 40 derniers événements ; un séisme
  qu'ils ne listent plus vient de l'historique que l'instance a gardé, si bien qu'une instance démarrée récemment en connaît
  moins. Ils sont lus à l'intervalle de relève : il n'y a pas d'envoi pour eux.
- **Une instance plus ancienne** sans `/v1/earthquakes` laisse les deux entités de séisme indisponibles ; les vigilances
  fonctionnent comme avant.
- **La météo est une prévision, pas une vigilance.** L'entité météo et ses capteurs ne changent jamais les entités de
  vigilance, et la pluie de l'heure suivante ou une rafale ne sont pas des seuils officiels. Quand `/v1/point` ne peut pas être
  lu, l'entité météo et ses capteurs sont indisponibles et les vigilances sont lues comme d'habitude.

## Développer

L'intégration est dans ce dépôt exprès : une seule version, et les réponses que ses tests utilisent sont vérifiées contre les
modèles de l'API elle-même (`tests/test_home_assistant_contract.py`, dans la CI de l'API). Voir
l'[ADR 0004](decisions/0004-home-assistant-integration-same-repository.md) (en anglais).

```
python -m pytest                       # les tests de l'API (Python 3.12 ou plus récent) ; n'installe jamais Home Assistant
python -m ruff check .                 # lint de tout, intégration comprise
python -m venv .venv-ha                # les tests de l'intégration : leur propre environnement, Python 3.14.2 ou plus récent
.venv-ha/bin/pip install -r tests_ha/requirements.txt
.venv-ha/bin/python -m pytest tests_ha
```

`tests_ha/requirements.txt` épingle `pytest-homeassistant-custom-component` à la version qui suit une version de Home
Assistant (aujourd'hui 0.13.373 pour la 2026.10.2, qui demande Python 3.14.2 ou plus récent ; c'est pourquoi la CI a son propre
job). Le workflow `.github/workflows/home-assistant.yml` lance les tests, **hassfest** et la **validation HACS**. L'action HACS
refuse un dépôt privé (« can only validate public repositories »), si bien que ce job est sauté tant que le dépôt est privé ;
il tourne depuis que le dépôt est public. Aucune de ses vérifications n'est ignorée : elle trouve les
images que porte l'intégration, `custom_components/vigie/brand/`, que Home Assistant 2026.10 et plus récent affiche.

Le **job `card`** du workflow essaie la carte du tableau de bord dans un vrai Home Assistant : son conteneur officiel (la
version est épinglée dans le workflow), l'intégration montée, la fausse instance qui rejoue les réponses enregistrées, et
Playwright qui parcourt chaque page à une largeur de téléphone et à une largeur d'écran mural, dans les deux thèmes. Il échoue
quand la carte ne se charge pas, ne montre aucune page ou journalise une erreur ; ses captures sont gardées comme artefact
`card-captures`, pour être regardées (un job vert ne dit pas que la carte est belle). En local, avec un Home Assistant à vous
sur le port 8123 et la fausse instance sur 8099 :

```
pip install playwright && python -m playwright install chromium
python tools/card_in_home_assistant.py --ha http://127.0.0.1:8123 --instance http://127.0.0.1:8099 --out captures
```

Ce job voit la page d'accueil à un seul lieu (Biarritz) et à une seule largeur de téléphone. Le **job `fit` du workflow de la
démo de la carte** (`pages.yml`, `tools/card_demo_fit.py`) couvre les autres, sans Home Assistant : sur les réponses de la démo
(une plage, la montagne avec une pastille de la saison, un lieu à l'étranger), en français et en anglais, de 300 à 720 px de
large, la page d'accueil ne doit ni défiler, ni faire dépasser de ses bords un texte ou une boîte, ni mettre un texte sous le
bas de ses colonnes, et à partir de 340 px elle ne doit ni couper un texte ni serrer deux colonnes. Il mesure en Roboto, la
police dans laquelle Home Assistant dessine ses cartes, que la démo sert elle-même (les fichiers du frontend de Home
Assistant, dans `demo/fonts/roboto/`), sur une machine sans Roboto à elle, comme celle de la plupart des visiteurs (sans aucune
Roboto, Chromium sous Linux se replie sur une police plus large et coupe ce que Home Assistant ne coupe pas). Ses captures
d'un échec sont l'artefact `card-fit-captures`. En local, avec Playwright installé (le script dit dans quelle police il a
mesuré, et si la démo l'a servie ; `--need-roboto` échoue sans Roboto) :

```
python tools/build_card_demo.py _site
python tools/card_demo_fit.py _site --out fit-captures
```

Le **job `install`** fait ce que fait une personne, dans les écrans de Home Assistant lui-même
(`tools/install_in_fresh_home_assistant.py`) : `custom_components/vigie` copié depuis les fichiers du commit (ce que HACS ou une
copie à la main y met, pas l'arbre de travail) dans un Home Assistant qui n'a jamais tourné, l'accueil initial (onboarding),
puis *Settings*, *Devices & services*, *Add integration*, « Vigie » et son formulaire (l'adresse de la fausse instance au lieu
de la publique), les entités que cette page liste, et la carte ajoutée depuis le sélecteur de cartes (*Edit*, *Add card*,
« Vigie », *Save*) sur un tableau de bord vide. Il échoue sur toute erreur que l'intégration écrit dans le journal de Home
Assistant. Il tourne sur le plus ancien Home Assistant que `hacs.json` accepte et sur une version stable plus récente, toutes
deux épinglées ; les captures de chaque étape sont gardées comme artefacts `install-captures-<version>`. HACS lui-même n'est
pas lancé (il demande un compte GitHub), pas plus que le tableau de bord fait par les écrans (sa carte, elle, l'est).

Les deux scripts terminent l'accueil initial d'un Home Assistant neuf : lancez-les sur un Home Assistant jetable, jamais sur
votre propre installation. Home Assistant n'est pas fait pour Windows : son greffon de test demande les modules Unix `fcntl` et
`resource`, et pytest-socket refuse la paire de sockets que la boucle d'événements de Windows ouvre. Pour un lancement sous
Windows seulement, `tests_ha/windows/` contient trois toutes petites doublures pour eux :

```
$env:PYTHONPATH = "tests_ha\windows"
.venv-ha\Scripts\python.exe -m pytest tests_ha -p winshim
```

Le lancement Linux de la CI est celui qui compte.
