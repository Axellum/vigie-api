# Sources de données

*[Read this page in English](data-sources.md)*

Tous les fournisseurs sont publics et n'ont besoin d'aucune clé d'API. (NASA FIRMS, les feux actifs, en accepte une, facultative et gratuite.) L'API Vigie est un projet **personnel et non commercial**. Cette page dit **comment chaque source est utilisée** : ce qui est lu, combien de temps c'est gardé en cache et pourquoi, combien d'appels cela coûte. La **licence, les conditions, le crédit exigé et le quota publié** de chaque source sont dans
[`SOURCES.md`](../SOURCES.md) (en anglais), la seule liste qui les donne. Vérifié le **20/10/2026** en ouvrant les pages
liées ci-dessous ; ce qui n'a pas pu l'être est marqué **non vérifié**. Les conditions changent : revérifiez-les avant
tout changement d'usage (partage des données, usage commercial, service public).

Comment une source est utilisée : chaque collecteur garde sa réponse en cache pendant un TTL, entoure les appels d'un
disjoncteur (3 échecs l'ouvrent pour 60 s) et se rabat sur sa dernière valeur en cache quand c'est permis.
Les requêtes simultanées pour la même clé partagent une seule requête amont. Les requêtes portent le
`User-Agent` `vigie-api (<VIGIE_CONTACT>)` ; réglez `VIGIE_CONTACT` sur une adresse e-mail ou une URL (voir [`run.fr.md`](run.fr.md#configuration)).

**Comment un TTL est choisi.** Il suit le rythme auquel la source change réellement, lu dans sa propre
documentation (ou, à défaut, dans les en-têtes de cache qu'elle envoie, lus le 20/10/2026). Quand
le rythme n'a pas pu être vérifié, l'ancien TTL est gardé et la ligne dit **non vérifié**. Une source
relevée pour une position est aussi interrogée pour une maille de grille, et non pour le point exact (voir [`run.fr.md`](run.fr.md#configuration),
`VIGIE_GRID_*_DEG`).

## Dangers

| Source | Ce qui est lu | Cache (TTL) |
| --- | --- | --- |
| **USGS Earthquake Hazards Program**, flux GeoJSON `summary/4.5_day.geojson` ([documentation du flux](https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php)) | Séismes de magnitude 4,5 et plus des dernières 24 h : magnitude, lieu, heure, profondeur, indicateur de tsunami, niveau PAGER. | 60 s : la page du flux dit « Updated every minute », et le fichier est envoyé avec `Cache-Control: max-age=60`. |
| **EMSC / SeismicPortal**, service d'événements FDSN ([service](https://www.seismicportal.eu/fdsn-wsevent.html)) | Séismes de magnitude 4,5 et plus, les 40 derniers. Une **seconde requête** (`emsc_regional`, ADR 0076) lit les séismes que l'on ressent autour de la Méditerranée : `minmagnitude=3.0`, `starttime` 24 heures en arrière, dans la boîte latitude 27 à 52 et longitude -12 à 46 (France métropolitaine et Corse, péninsule Ibérique, Maghreb, Italie, Balkans, Grèce, Turquie, Chypre, Levant, nord de l'Égypte), `orderby=time`, `limit=200`. Paramètres vérifiés sur la page du service ; la boîte et le 3,0 sont nos choix. Une journée mesurée le 2026-12-01 : 5 événements, 2 780 octets (43 événements et 23 ko sur la semaine du 2026-11-24 au 12-01, 8 par jour au plus). | Requête mondiale 60 s : rythme de mise à jour **non vérifié** (la page du service n'en documente aucun ; le serveur répond `max-age=15`). Requête régionale 300 s : non vérifié non plus ; la requête mondiale porte les séismes de 4,5 et plus, et un séisme ressenti peut arriver cinq minutes après : au plus 288 requêtes et environ 0,8 Mo par jour, avec 1 000 clients ou aucun. `VIGIE_ENABLE_EMSC_REGIONAL=0` l'arrête, `VIGIE_EMSC_REGIONAL_MIN_MAGNITUDE` (2,0 à 4,5, 3,0 par défaut) fixe son seuil. |
| **GDACS** (ONU / Centre commun de recherche de la Commission européenne), `geteventlist/SEARCH` ([description de l'API](https://www.gdacs.org/gdacsapi/swagger/index.html), [conditions d'utilisation](https://data.gdacs.org/About/termofuse.aspx)) | Séismes, cyclones tropicaux, inondations, volcans, feux de forêt ; niveau d'alerte ; gravité. Une seule requête pour tous les types : les événements des 30 derniers jours au niveau orange ou rouge que GDACS marque encore comme en cours (vert = faible impact humanitaire, non collecté). | 180 s : rythme de mise à jour **non vérifié** (aucune page ne le documente). |
| **NOAA National Weather Service**, `api.weather.gov/alerts/active` ([avertissement](https://www.weather.gov/disclaimer), [documentation de l'API](https://www.weather.gov/documentation/services-web-api)) | Alertes sévères et extrêmes : tornade, ouragan, tsunami, crue soudaine, incendie. | 120 s : rythme de mise à jour **non vérifié**. L'API envoie `Cache-Control: max-age=5` et documente seulement que son contenu « expires based upon the information life cycle ». |
| **USGS Volcano Hazards Program**, `volcanoApi/elevated` ([point d'accès](https://volcanoes.usgs.gov/vsc/api/volcanoApi/elevated)) | Volcans sous alerte élevée : code couleur aérien, niveau d'alerte, heure de l'avis, position. Aucun VEI n'est donné. | 600 s : rythme de mise à jour **non vérifié** (le point d'accès n'en documente aucun et n'envoie pas d'en-tête de cache). |
| **NOAA National Hurricane Center (NHC)**, `www.nhc.noaa.gov/CurrentStorms.json` et le ZIP de l'avis de chaque tempête ([données SIG](https://www.nhc.noaa.gov/gis/), [référence du fichier d'état](https://www.nhc.noaa.gov/productexamples/NHC_Tropical_Cyclone_Status_JSON_File_Reference.pdf)) | Les cyclones tropicaux qui ont un avis en ce moment (Atlantique, Pacifique est et centre) : nom, classification, position, vent, pression, déplacement, numéro d'avis ; et, depuis le lot de l'avis, le cône, la trajectoire, les positions prévues et les veilles et alertes côtières. Voir « Tempêtes et tsunamis » plus bas. | 300 s : le fichier est envoyé avec `Cache-Control: max-age=300` et un `ETag`, et le NHC émet un avis toutes les trois à six heures. Demandé de façon conditionnelle ; un lot une fois par avis. |
| **Joint Typhoon Warning Center (JTWC)**, `www.metoc.navy.mil/jtwc/rss/jtwc.rss` et le texte de l'avis de chaque tempête (`.../jtwc/products/wp3026web.txt` ; [Products and Services Notice](https://www.metoc.navy.mil/jtwc/html/notices.html)) | Les cyclones tropicaux qui ont un avis en ce moment **hors des bassins du NHC** : Pacifique nord-ouest, océan Indien nord et hémisphère sud (le Pacifique central et est est celui du NHC et n'est pas lu) : classification, nom, numéro, position, vent et rafales, et positions prévues (12 à 120 heures) lues dans le texte de l'avis. Pas de cône. Le JTWC est le centre d'avis des forces armées des États-Unis, **pas le centre régional de l'OMM** de ces bassins. Voir « Tempêtes et tsunamis » plus bas et l'[ADR 0077](decisions/0077-tropical-cyclones-of-the-jtwc.md). | 600 s (notre choix) : le flux est envoyé avec un `ETag` et un `Last-Modified` et **sans** `Cache-Control` (lu le 01/12/2026), et le JTWC émet un avis toutes les six heures. Demandé de façon conditionnelle ; un texte une fois par numéro d'avis. |
| **NOAA U.S. Tsunami Warning Centers** (NTWC, PTWC), `www.tsunami.gov/events/js/previous.js` et le message CAP de chaque bulletin ([tsunami.gov](https://www.tsunami.gov/), [page CAP](https://www.tsunami.gov/?page=cap)) | La liste des derniers bulletins (une quarantaine : de chaque événement, chaque produit, le plus récent), puis le message CAP du bulletin le plus récent de chaque produit d'alerte ou de menace, et le bulletin texte d'un message de menace (son tableau des heures d'arrivée). Voir « Tempêtes et tsunamis » plus bas. | 60 s : rythme de mise à jour **non vérifié** (rien n'est publié ; le 20/10/2026, la liste a été modifiée 3 secondes après l'enregistrement d'un bulletin). Demandé de façon conditionnelle (`Last-Modified`) ; un document une fois. |
| **NOAA Space Weather Prediction Center**, `noaa-planetary-k-index.json` ([accès aux données](https://www.spaceweather.gov/content/data-access)) | Indice planétaire Kp (toutes les 3 heures) : dernière valeur, et l'échelle G qui en découle. | 300 s : la [page du produit](https://www.spaceweather.gov/products/planetary-k-index) dit que le graphique « updates every minute » et le fichier est envoyé avec `max-age=60` ; l'indice a des intervalles de 3 heures, donc 5 minutes ne font rien perdre. |
| **VigiEau** (`vigieau`, ministère de la Transition écologique), `api.vigieau.gouv.fr/api/zones/v2` et `/api/departements` ([spécification OpenAPI](https://api.vigieau.gouv.fr/swagger-json)) | Zones de restriction de sécheresse actives (`AEP` eau potable, `SUP` eau de surface, `SOU` eau souterraine), `niveauGravite` natif (`vigilance`, `alerte`, `alerte_renforcee`, `crise`), liens vers les PDF des arrêtés préfectoraux, restrictions d'usage, `availability` par ressource, et synthèses des 101 départements. Seules les coordonnées situées dans les territoires français couverts (`FR, GP, MQ, GF, RE, YT`) sont demandées (contrôle hors ligne `CountryIndex`) ; le GeoJSON en bloc de 315 Mo n'est jamais téléchargé. | Quand VigiEau est en panne, `/v1/drought` et le bloc `drought` de `/v1/point` disent `stale` et `fetched_age_s`, et « aucune restriction » lu il y a plus de 24 heures devient `unavailable` ; sans réponse gardée, `/v1/drought` répond 503 et le bloc dit `unavailable` (null veut dire hors de ses territoires, ou aucune zone trouvée dans la partie d'une maille à cheval sur la frontière). 3600 s (1 heure) : les jeux de données de data.gouv.fr déclarent une fréquence de mise à jour `daily` et l'API envoie `Cache-Control: no-store`. Les coordonnées sont alignées sur une grille de `0,02°` (`VigiEauCollector`) et `water_type`/`profile` sont filtrés en local ; les synthèses départementales récupèrent les 101 départements une fois par heure. Une réponse dont le statut est `unavailable` n'est gardée que **300 s** (`UNAVAILABLE_TTL_SECONDS`) : ce n'est pas la donnée quotidienne de la source mais un trou, et il ne doit pas laisser une maille vide pendant une heure. Un point sans zone et sans date (`unavailable`, `asOf: null` pour les trois types d'eau) est redemandé une fois avec le code INSEE d'une commune du département qui le contient, trouvée hors ligne (`commune_of_point`) : sans commune, VigiEau prend le département dans les zones du point, donc sans zone il n'en a pas et ne peut pas dire que rien n'est en vigueur ; avec une commune, il lit le département dans les premiers chiffres du code et ne vérifie pas que le point est dans cette commune (lu dans `apps/backend/src/zones` de `MTES-MCT/vigieau`, le 18/12/2026 ; sa documentation n'en dit rien, **non vérifié** autrement). Un client qui envoie le nœud de sa maille le dit avec `cell` (sa largeur en degrés, `GET /v1/drought` et `GET /v1/point`, ADR 0092) : un nœud hors des territoires dont la maille y entre est lu aux nœuds de `0,02°` de la maille qui sont dans un territoire, le plus proche d'abord, trois au plus (`CELL_PART_MAX_NODES`), chacun demandé sans commune ; le premier que VigiEau place dans une zone est la réponse, avec `cell_part` (où elle a été lue), et une réponse sans zone n'est jamais retenue. Quota (`300` requêtes / 15 min) appliqué dans `app/collectors/budget.py`. |

## Tempêtes et tsunamis

Une tempête ou un tsunami est un danger qui est un **point** dans `GET /v1/geojson/hazards` (et dans la trame, l'instantané et le flux CAP
comme tout autre), et qui a une prévision à côté dans `GET /v1/geojson/hazards/{id}/forecast`. Les décisions, et ce qui n'est pas
vérifié : [ADR 0005](decisions/0005-tsunamis-and-storms.md) (en anglais). Licence et crédit : [`SOURCES.md`](../SOURCES.md) (en anglais).

| | Tempête (NHC) | Tsunami (NTWC, PTWC) |
| --- | --- | --- |
| `id` du danger | `nhc_<storm id>` (`nhc_al092026`) | `tsunami_<centre>_<event>` (`tsunami_pheb_26282000`) |
| Catégorie, position | `HURRICANE`, la position actuelle | `TSUNAMI`, l'épicentre du séisme |
| Heure | l'avis | le séisme |
| Valeur | le vent maximal en km/h (le NHC donne des nœuds) | aucune |
| Titre | `Hurricane Isaias` (la classification et le nom du NHC) | `Tsunami 1-3 meters - PANAMA` (l'événement du centre et le lieu) |
| `has_forecast` | le lot de l'avis a été lu | un message a donné une heure d'arrivée |
| `kind` de la prévision | `cone`, `track`, `position`, `watch_warning` | `epicentre`, `eta` |
| Aussi | | une vigilance (`source` `tsunami`) dans `GET /v1/vigilances` |

Les niveaux sont les nôtres ; les mots sont ceux des sources :

| Message | Mots de la source | Niveau |
| --- | --- | --- |
| Tempête | vent maximal de 96 kt ou plus (catégorie 3 et au-dessus) | rouge |
| | 64 à 95 kt (ouragan) | orange |
| | 34 à 63 kt (tempête tropicale) | jaune |
| | moins | vert |
| Tsunami, national (NTWC) | Warning | rouge |
| | Advisory | orange |
| | Watch | jaune |
| Tsunami, menace internationale (PTWC) | Tsunami >3.0 meters | rouge |
| | Tsunami 1-3 meters, Tsunami potential threat | orange |
| | Tsunami 0.3-1 meters | jaune |

**Les tempêtes du JTWC** (Pacifique nord-ouest, océan Indien nord, hémisphère sud) sont des dangers du même genre que ceux du NHC : catégorie
`HURRICANE`, `id` `jtwc_<lettre du bassin><numéro><année>` (`jtwc_w302026` : 30W de 2026), la position actuelle (la position d'avis, que le texte
date de trois heures avant l'avis), le vent en km/h, les mêmes niveaux d'après le vent (le tableau ci-dessus), un titre dans les mots du JTWC
(`Super Typhoon 30W (In-fa)`), `source` `JTWC`. Leur prévision a des points `position` (12 à 120 heures : heure, position, vent, rafales, et les mots du JTWC
sur le stade) et une ligne `track`, et **ni cône, ni veilles ou alertes** (le JTWC n'en publie pas dans un format lu ici ; les rayons de vent de ses
textes ne sont pas lus). Le Pacifique central et est, que le flux liste aussi, est celui du NHC et n'est jamais lu. **Le JTWC est le centre d'avis des
forces armées des États-Unis, pas le centre régional de l'OMM de ces bassins** (RSMC Tokyo, New Delhi, La Réunion, Nadi, les centres du Bureau of
Meteorology) : pour une tempête près de chez vous, le service national est la source officielle. Une tempête dont le texte ne peut être lu n'a pas de
position et n'est pas affichée.

**Un message d'information n'est pas une alerte**, pas plus qu'une annulation, un test ou un exercice (seuls les messages `Actual` comptent), une classe
de menace qui ne figure dans aucun tableau, ou le message « final » du PTWC (un CAP sans `info`), qui clôt l'événement. Un message de menace n'a pas de fin
propre (pas d'`expires` dans son CAP ; son texte annonce le message suivant dans une heure, ou plus tôt) et compte pendant trois heures
après son envoi (notre choix), comme aléa et dans `GET /v1/vigilances`, où son `expires_utc` reste nul, y compris quand la dernière réponse
des centres est servie périmée. Les 36 messages d'information des 40 bulletins du 20/10/2026 sont comptés et jamais
téléchargés. La liste est lue, et non le fichier « dernier » de chaque centre : il ne garde que le bulletin le plus récent de tous les produits, si bien qu'un
message d'information pourrait cacher une menace.

**La prévision.** `GET /v1/geojson/hazards/{id}/forecast` est une FeatureCollection (RFC 7946) avec `source`, `issued_utc`,
`advisory`, `advisory_url`, `attribution`, `bbox` et, quand il n'y a rien à dessiner, `reason`. Chaque objet a
`properties.kind` : `cone` (Polygon, MultiPolygon au passage de la ligne de changement de date), `track` (LineString, MultiLineString au même passage),
`position` (Point : `tau_h`, `valid_utc`, `wind_kt`, `wind_kmh`, `gust_kt`, `pressure_hpa`, `stage`, `category`) et `watch_warning`
(LineString : `code`, `label`) pour une tempête ; `epicentre` (Point : magnitude, profondeur, heure d'origine, messages en vigueur) et `eta`
(Point : `place`, `region`, `eta_utc` ; un lieu sans coordonnées a une géométrie nulle) pour un tsunami. Les coordonnées sont arrondies
à 3 décimales ; une pression que le NHC écrit 9999 vaut `null`. L'avis 13A de l'ouragan Isaias : un ZIP de 29,5 kB, une réponse de 22,7 kB
dont 21 kB pour le cône (`tests/test_storm_api.py`).

**Un événement, une fois.** GDACS signale les mêmes tempêtes, et le NWS relaie les messages de tsunami nationaux. Une tempête est reconnue par son
nom et sa saison (`ISAIAS-26` donne `cyclone:isaias:2026`), un message de tsunami par son code VTEC ; le danger de la source qui observe
l'événement (le NHC, le JTWC, les centres de tsunami) est conservé, avec **son** niveau et son vent. Une alerte du NWS qui porte le code VTEC d'un message
des centres est écartée des vigilances de la même réponse.

| Jour (simulé, `tests/test_storm_sobriety.py`) | Requêtes | Octets |
| --- | ---: | ---: |
| tsunami.gov, un jour calme (le planificateur seul ; 1 393 avec 1 000 clients) | 960, toutes sauf la première en `304` | 230 kB |
| tsunami.gov, le jour du séisme du Panama (09/10/2026, quatre messages de menace) | 967 : 960 consultations de la liste (15 lues en entier), 7 documents | 253 kB |
| NHC, aucune tempête (286 avec 1 000 clients) | 240, toutes sauf la première en `304` | 116 kB |
| NHC, l'ouragan Isaias avec un nouvel avis toutes les trois heures | 248 : 240 consultations et 8 lots | 387 kB |
| JTWC, aucune tempête (`tests/test_jtwc_sobriety.py`) | 138, toutes sauf la première en `304` | 95 kB |
| JTWC, deux tempêtes, un nouvel avis de l'une toutes les six heures | 143 : 138 consultations et 5 textes | 151 kB |

Aucun des fournisseurs ne publie de limite de débit (**non vérifié** qu'il n'en existe pas) : les appels sont comptés, non limités. Une requête qui
ne trouve rien de neuf est un `304` de 239 octets (tsunami.gov), de 484 octets (le NHC) ou de 678 octets (le JTWC, dont le flux fait 2 378 octets sans tempête) ; la vérification hebdomadaire (`tools/check_live_feeds.py`)
lit chacun une fois.

## Lieux proches d'un danger, et points surveillés

Un séisme, un événement volcanique ou un feu de forêt dit de quoi il est proche : `near_places` (une liste de `name`, `kind`, `distance_km`, `sources`) sur chaque danger,
nommé dans la liste `derived` du danger. **Il est calculé par Vigie à partir de données de référence et de réglages**, et non rapporté par une source ; il
ne change jamais une `severity`, et un client doit l'afficher comme tel (« calculé par Vigie »). Les décisions, et ce qui n'est pas vérifié :
[ADR 0008](decisions/0008-sensitive-points.md) (en anglais). Licence et crédit : [`SOURCES.md`](../SOURCES.md) (en anglais).

`near_places` est une liste quand il a été calculé (**vide : rien n'est proche**, une réponse, pas un manque) et `null` quand il ne l'a pas été : le danger n'est
comparé à rien (une tempête, une inondation...), le fichier de failles fourni n'a pas pu être lu, NASA FIRMS est désactivé, non lu ou vieux de plus de 24 heures pour un
feu de forêt, l'alerte est simulée, ou le profil est le profil compact (voir « Coût » plus bas).

**Il ne contient que des lieux de référence : les failles actives nommées, les volcans que les sources de dangers nomment, et les détections de feux actifs de NASA FIRMS.** Les points qu'un utilisateur surveille n'y sont jamais.
`near_places` figure dans les sorties que tous les clients partagent (`/v1/geojson/hazards`, `/v1/history`, le `/v1/snapshot` complet et `/v1/point` ; et
le flux et les profils compacts, avec `null`), site web public compris, or un point surveillé est personnel (un domicile, par exemple) : son nom et sa
position fuiraient par les dangers, et quiconque pourrait faire un `POST` d'un point pourrait faire apparaître n'importe quel texte dans les dangers de tout le monde. Les points surveillés
ne sont listés que par `/v1/watched-points` et `/v1/watched-points/status` (plus bas).

### À quoi chaque danger est comparé

| Danger | Failles actives | Volcans en alerte | Feux actifs (NASA FIRMS) |
| --- | --- | --- | --- |
| Séisme | oui, si sa profondeur est d'au plus 70 km ou inconnue | oui | non |
| Événement volcanique | oui | non | non |
| Feu de forêt | non | non | oui, quand FIRMS est activé et lu dans les 24 heures (`null` sinon) |
| Tsunami, tempête, inondation, tout autre | non (`near_places` vaut `null`) | non | non |

- **Failles actives** : les tracés qui ont un nom dans la GEM Global Active Faults Database, fournis dans `app/data/gem-active-faults.geojson.gz`
  (plus bas). La distance va de la position du danger au point le plus proche du tracé ; une faille à plusieurs tracés n'est dite qu'une fois, à son point le plus proche.
  **C'est la distance au tracé de surface cartographié.** La profondeur n'est pas utilisée, et cela ne dit pas que le séisme s'est produit sur cette faille : un
  séisme plus profond que 70 km est écarté pour cette raison (un tracé à 4 km de l'épicentre d'un séisme situé à 162 km de profondeur ne veut rien dire).
- **Volcans en alerte** : seulement ceux qu'une source de dangers du moment nomme : une alerte élevée de l'USGS (`vName` ; 4 volcans le 20/10/2026 : Great
  Sitkin, Shishaldin, Kilauea, Ahyi Seamount) ou une éruption de GDACS (`eventname` ; 2 ce jour-là, Kanlaon et Taal, tous deux n'étant plus en cours). **Il n'y a
  aucune liste fournie des volcans du monde** : la liste du Smithsonian Global Volcanism Program a une licence peu claire, et son propriétaire n'a pas encore été
  interrogé (une question pour le propriétaire du projet). L'Etna n'est donc nommé que tant qu'une source le signale (un utilisateur peut toujours le surveiller comme un point de type
  `volcano`, personnel et visible seulement dans l'état). Un volcan dont le flux ne donne pas le nom n'est pas nommé.

### Les réglages

Les rayons sont des **réglages, non des faits sourcés** : aucune agence ne publie la distance à laquelle un épicentre est « proche » d'une faille, et les positions des
catalogues sont incertaines (de combien, pour ces flux : non vérifié). Ils disent jusqu'où cette instance regarde.

| Variable | Défaut | Sens |
| --- | --- | --- |
| `VIGIE_NEAR_FAULT_KM` | 10 | Un séisme ou un événement volcanique à cette distance d'un tracé cartographié est proche de la faille (0,1 à 100). Un chiffre rond, environ 18 fois le plus que la simplification des tracés puisse les déplacer (0,56 km) |
| `VIGIE_NEAR_FAULT_MAX_DEPTH_KM` | 70 | Les séismes plus profonds ne sont pas comparés aux failles (1 à 1 000). 70 km est la limite usuelle entre séismes superficiels et séismes de profondeur intermédiaire (**non vérifié** auprès d'une source dans ce projet) |
| `VIGIE_NEAR_VOLCANO_KM` | 20 | Un séisme à cette distance d'un volcan en alerte en est proche (0,1 à 500) |
| `VIGIE_NEAR_FIRE_KM` | 50 | Un feu de forêt à cette distance d'une détection NASA FIRMS des dernières 24 heures est proche d'un feu actif (0,1 à 500) |
| `VIGIE_NEAR_MAX_PLACES` | 5 | Au plus ce nombre de lieux sous un danger, le plus proche d'abord (1 à 20) |
| `VIGIE_WATCHED_POINTS_MAX` | 50 | Le plus grand nombre de points surveillés qu'une instance garde (1 à 500) ; un nouveau au-delà de la limite reçoit un 409 |
| `VIGIE_ENABLE_WATCHED_POINTS_WRITE` | 0 (désactivé) | `1` active `POST` et `DELETE` sur `/v1/watched-points` (403 sinon ; les lectures marchent toujours). Pas un rayon : un interrupteur, listé ici avec ses voisins |
| `VIGIE_ADMIN_TOKEN` | aucun | Quand il est défini, toute requête qui n'est pas une lecture (`POST`, `PUT`, `PATCH`, `DELETE`) doit porter `Authorization: Bearer <token>`, sinon 401 ; les lectures n'en ont jamais besoin. Pas un rayon : un secret, listé ici avec les interrupteurs. Voir « Sécurité » dans [`architecture.fr.md`](architecture.fr.md) |
| `VIGIE_QUIET_MAX_GAP_S` | 900 | Une source non lue depuis plus longtemps que cela rompt la suite de relevés sur laquelle repose « rien ne s'est passé » (60 à 86 400) |

Une valeur qui n'est pas un nombre, ou qui sort de sa plage, donne le défaut. Le rayon d'un point surveillé lui est propre : jusqu'à 500 km, 50 par défaut.

### Le fichier des failles

| | |
| --- | --- |
| Source | GEM Global Active Faults Database, `geojson/gem_active_faults_harmonized.geojson`, commit `56816508` du 24/06/2021 (le dernier du dépôt : la base n'a pas changé depuis) |
| Licence | **CC BY-SA 4.0** (partage dans les mêmes conditions) : le fichier reste sous cette licence, le code garde la sienne. Notice et déclaration des modifications : `app/data/gem-active-faults.NOTICE.md` |
| Citation | Styron, Richard, and Marco Pagani. "The GEM Global Active Faults Database." *Earthquake Spectra*, vol. 36, no. 1_suppl, Oct. 2020, pp. 160-180, doi:10.1177/8755293020944182 |
| Construit par | `python tools/build_faults.py` : télécharge le commit épinglé, refuse tout autre contenu (identifiant de blob git), garde les tracés qui ont un nom |
| Gardé | 6 090 tracés sur 13 696 (26 360 sommets sur 154 994) ; 189 KiB compressé en gzip, 1 083 KiB brut |
| Simplifié | Douglas-Peucker, 0,005 degré (la ligne reste à moins de 0,56 km de l'original), coordonnées arrondies à 3 décimales (110 m), altitude supprimée |
| Chargement, mémoire | 31 à 36 ms au démarrage, +4,2 Mo de mémoire (Windows, Python 3.13, 5 chargements) |

**Les tracés sans nom ne sont pas gardés** (7 598 sur 13 696) : la mention est « à N km de <nom> », et un nom que la base ne donne pas n'est pas
inventé. La conséquence est un trou en Méditerranée et en Asie : les tracés de ces régions viennent de jeux de données qui ne donnent que des numéros de catalogue. Dans le fichier, les
74 tracés dont le centre se trouve autour de la faille nord-anatolienne (27 à 41 degrés est, 39,5 à 41,5 nord) sont tous sans nom (EMME, `ME_TRCS003`...), de même que les
198 autour de la Grèce (19 à 28 est, 36 à 41 nord), alors que 550 des 629 autour du Japon sont nommés. **La faille nord-anatolienne n'est pas nommée dans
ce fichier**, donc un séisme sur elle n'a aucune faille sous lui. Les noms sont ceux de la base, écrits comme elle les écrit (`ROMERAL_FAULT`), avec le système de failles (`fs_name`)
préféré à la faille (`name`) quand les deux existent. Un nom abîmé par une erreur d'encodage (6 noms) est traité comme une absence de nom, et non réparé.

### Précision de la mesure de distance

La distance est calculée sur une carte plane mise à l'échelle de la latitude du danger, puis comme un grand cercle (`line_distance_km`, celui qu'on utilise pour les tronçons de rivière).
`tests/test_near_places.py` la compare à **un second calcul indépendant** : la formule de Vincenty sur l'ellipsoïde WGS84, appliquée à un échantillonnage dense (100 m) des
tracés d'origine non simplifiés (`tests/oracle_geodesy.py`, lui-même comparé à l'exemple publié de Geoscience Australia, 54 972,271 m). Deux séismes réels :
le M 7,7 du Panama du 9 octobre 2026 (USGS `us6000u18k`, profondeur 12,6 km) est **à 4,3 km de la Azuero Fault Zone** (l'oracle : 4,194 km ; la méthode de l'API sur le tracé d'origine :
4,210 km ; sur le tracé simplifié fourni : 4,26 km, affiché 4,3) ; le M 4,6 de l'Assam (`us6000tzth`, profondeur 10 km) est à 3,2 km de la faille Barapani - Tyrsad (oracle 3,213 km, API 3,210 km sur le tracé d'origine).

Sur les **656 séismes de 30 jours** (le flux USGS M4.5+, jusqu'au 20/10/2026), les mêmes 47 séismes ont une faille nommée à moins de 10 km par les deux méthodes (avant la règle de profondeur),
soit 55 paires (séisme, faille), aucune trouvée par une seule des deux méthodes ; le fichier fourni diffère de l'oracle de **-0,47 à +0,46 km, moyenne +0,08 km, médiane +0,05 km**, ce qui reste dans la simplification.
Après la règle de profondeur, 43 des 656 ont une faille sous eux (132 des 656 sont plus profonds que 70 km), la plupart étant des répliques du séisme du Panama. Sans la règle
du nom, 114 en auraient une : 67 ne sont proches que de tracés sans nom.

### Coût

Mesuré sur le PC de l'auteur (Windows, Python 3.13), et non sur un serveur.

| | |
| --- | --- |
| Un séisme contre les failles | 15 microsecondes (656 séismes réels en 10 ms) |
| Tous les dangers d'une requête, 56 dangers (les flux fusionnés du 20/10/2026) | 2,5 ms (médiane de 200 exécutions). **Mesuré avec jusqu'à 50 points surveillés avant qu'ils soient retirés de `near_places` : 2,7 ms avec 5, 4,3 ms avec 50. Les points ne coûtent plus rien par requête ici** |
| 639 dangers | environ 30 ms (mesuré avec 50 points avant leur retrait : 32 ms) |
| Le `GET /v1/snapshot` et le `GET /v1/point` compacts | **ne portent pas de `near_places`** (null) : un lieu et le crédit de sa source sur chacun de 15 dangers ne tiendraient pas dans 16 KiB. L'instantané du test réaliste grossit de 480 octets (le null et le `derived` vide de 15 dangers : 14 457 à 14 937 sur 16 384). Demandez `compact=false`, `/v1/geojson/hazards`, `/v1/history` ou le flux pour avoir les lieux |

### Points surveillés et leur état

`GET/POST /v1/watched-points`, `DELETE /v1/watched-points/{id}` : un nom, un type (`place`, `fault`, `volcano`, `custom`), une position et un rayon, stockés dans SQLite
avec les zones. **Un point surveillé est personnel et n'est listé qu'ici** : par `GET /v1/watched-points` et l'état ci-dessous, jamais dans les dangers (voir plus haut).

Comme `/v1/zones`, ces routes n'ont aucune authentification, et la liste comme l'état sont lisibles par quiconque peut joindre l'API : ne surveillez pas votre domicile sur une
instance que d'autres peuvent lire.

**L'écriture est désactivée par défaut.** `POST /v1/watched-points` et `DELETE /v1/watched-points/{id}` répondent 403 avec un message tant que l'instance ne définit pas
`VIGIE_ENABLE_WATCHED_POINTS_WRITE=1` (`1`, `true`, `yes` ou `on` ; lu à chaque requête ; `GET /v1/health` indique `watched_points_write_enabled`). Les lectures
marchent toujours. L'interrupteur est du même genre que `VIGIE_ENABLE_SIMULATION`, et il ne suffit pas sur une instance publique : les deux routes d'écriture ne doivent pas être joignables
depuis Internet, comme `POST /v1/zones` et `POST /v1/simulate`, donc placez l'instance derrière un proxy inverse qui les bloque.

`GET /v1/watched-points/status?days=7` donne, pour chaque point, les événements survenus dans son rayon pendant les `days` derniers jours (1 à 30) et un `state` :

| `state` | Sens |
| --- | --- |
| `events` | Quelque chose s'est passé dans le rayon : `events` liste les plus récents (20 au plus ; `events_count` est le total), chacun avec sa distance. `unreachable_sources` dit quelle source n'a pas répondu : la liste peut être incomplète |
| `quiet` | Rien ne s'est passé, **et les sources en répondent** : `quiet_since_utc` est le début de la période calme et `window_covered` dit si elle couvre toute la fenêtre |
| `unknown` | Rien n'a été trouvé, mais les sources n'en répondent pas : l'une n'a pas répondu (`unreachable_sources`), ou aucune n'a encore été lue |

- **Les événements** viennent de l'historique des dangers que l'API garde et des dangers actifs maintenant. Un séisme compte à l'heure où il s'est produit ; tout autre danger (une
  tempête, une inondation, un volcan en alerte) à la dernière fois où l'API l'a vu actif, parce qu'il dure. Une alerte simulée ne compte jamais. Un danger est comparé par sa position : l'étendue d'une tempête
  ou d'une inondation n'est pas connue, donc un danger dont le centre est plus loin que le rayon n'est pas listé.
- **« Rien ne s'est passé » est prouvé, non supposé.** Un point n'est `quiet` que si chacune des 9 sources de dangers (USGS, EMSC, la requête d'EMSC pour les séismes ressentis autour de la Méditerranée (8 quand elle est arrêtée), GDACS, le NWS, les volcans de l'USGS, le NHC, le JTWC, les centres de tsunami) a répondu à la dernière
  lecture (une réponse périmée servie après un échec ne compte pas), **et** si chacune a été lue sans trou plus long que `VIGIE_QUIET_MAX_GAP_S` depuis `quiet_since_utc`. L'historique ne contient que ce que l'API a vu : une instance
  démarrée il y a une heure dit « rien depuis une heure » (`window_covered: false`), jamais « rien depuis une semaine ». Les suites de lectures sont gardées dans SQLite (`source_runs`), si bien qu'un redémarrage ne les oublie pas et qu'un long arrêt les rompt.
- **Aucune partie du monde n'est exemptée.** Le NWS couvre les États-Unis, le NHC et le JTWC certains océans, mais l'API ne garde aucune carte vérifiée de ce que chaque source pourrait signaler et où, donc une source en panne suspend
  l'affirmation partout : le côté prudent, pas le plus précis.
- L'état est calculé par Vigie, non rapporté par une source, et n'est pas une vigilance officielle.

## Météo

| Source | Ce qui est lu | Cache (TTL) |
| --- | --- | --- |
| Prévisions **Open-Meteo** ([documentation](https://open-meteo.com/en/docs)) | **Source principale**, sauf pour un point de la France métropolitaine ou de la Corse quand les modèles de Météo-France sont lus par la passerelle (les deux lignes plus bas, [ADR 0028](decisions/0028-weather-of-france-from-the-meteo-france-models.md) (en anglais)) : elle y garde alors la probabilité de pluie, les jours après le quatrième et la nébulosité horaire, et sert de repli. Conditions actuelles, précipitations 4 x 15 minutes (`minutely_15`, la source de la pluie à court terme de la trame, sauf si Météo-France PIAF la donne, voir plus bas ; Open-Meteo documente qu'elle n'est native qu'en Europe centrale et en Amérique du Nord et interpolée à partir de données horaires ailleurs, et que chaque valeur est la somme des 15 minutes qui précèdent son heure ; la première heure est le début du quart d'heure de la réponse, donc la première valeur est un quart d'heure déjà écoulé ; la réponse donne le début de la première dans `rain_nowcast.start_utc`, voir « Heures des pas » dans [embedded-frame.fr.md](embedded-frame.fr.md#rain5m)), prévisions journalières (code météo, min/max, somme et probabilité des précipitations, vent, UV, durée d'ensoleillement, chute de neige), et avec `compact=false` les heures (72 à venir, 24 passées) avec l'isotherme 0 (`freezing_level_height` : celle de GFS 0,25 degré seul, `models=gfs_global`, demandée sans l'altitude pour qu'un lieu ait la même à toutes les altitudes demandées, une requête de poids 1 par maille, gardée 6 heures, 10 minutes quand elle n'en donne aucune, ADR 0103 ; jusqu'au 21/12/2026 c'était celle de `best_match`, d'ICON, qui sur une maille de montagne restait près du sol du modèle), et la précipitation, les nuages par étage et le rayonnement solaire de chacune de ces heures jusqu'au 14e jour (`rain_hourly`, `sky_hourly` : la même requête demande 14 jours, seules les 72 premières heures sont gardées entières ; en France, aux Pays-Bas et dans l'ouest de l'Allemagne les heures des modèles viennent d'abord, le `best_match` d'Open-Meteo donne les suivantes). Chaque jour de `daily` a aussi `wind_deg` (la direction d'où vient le vent la plupart du jour : la moyenne des directions horaires pondérée par la vitesse horaire du vent, comme la direction dominante d'Open-Meteo) et `gust_max` (sa plus forte rafale horaire), **à nous**, calculées à partir des heures de cette même requête (la partie horaire, 14 jours), donc sans variable ni requête de plus : un jour doit avoir 18 de ses 24 heures connues pour chacune, sinon elle est inconnue (comme celle d'un jour où les vents s'annulent, et du dernier jour, coupé par la fin des heures ; aujourd'hui a ses premières heures, la requête en demande 48 passées, pour hier, et cette série en garde 24). Le jour est la date locale que la source donne à l'heure. À partir du quatrième jour les heures sont de 3 en 3 heures, puis de 6 en 6 (ci-dessus) : ces deux chiffres sont aussi grossiers que les heures dont ils viennent. En France, les heures des modèles de Météo-France les donnent pour les jours qu'elles couvrent, celles d'Open-Meteo pour les autres ; outre-mer, les heures d'AROME-OM les donnent pour les jours qu'elles couvrent (18 de leurs 24 heures), celles d'Open-Meteo pour les autres (avec `compact=false` ; sans, les autres jours : inconnue) ; MET Norway n'en donne aucune. Avec `elevation`, chaque partie est demandée à cette altitude (le paramètre `elevation` d'Open-Meteo : la température est corrigée en conséquence et la maille de grille de la hauteur la plus proche est choisie, [documentation](https://open-meteo.com/en/docs)). Aux Pays-Bas et dans l'ouest de l'Allemagne (les points allemands de 49,35 à 53,79 degrés de latitude et de 2,19 à 7,66 degrés de longitude est, où le `best_match` est l'IFS sur notre instance), hors de la boîte de la passerelle, chaque partie est aussi demandée à DWD ICON-D2 seul (`models=icon_d2`), et ses valeurs sont prises là où il en a : les conditions actuelles et la pluie à 15 minutes, les jours qu'il couvre en entier (aujourd'hui et demain : ses calculs vont à 48 heures), ses heures ; l'indice UV (il n'en a pas), les jours et les heures suivants restent ceux du `best_match`, et `weather_provider` vaut `Open-Meteo (DWD ICON-D2)` ([ADR 0071](decisions/0071-icon-d2-named-in-the-netherlands.md) (en anglais), mesuré contre les METAR). Dans la boîte de la passerelle (la France), la chance de pluie des jours et des heures est celle de l'ensemble européen d'ECMWF seul (`models=ecmwf_ifs025`, 51 scénarios, 14 jours), demandée à une instance auto-hébergée seulement, une requête par maille gardée une heure ; sans elle, ou quand elle ne répond plus depuis six heures, c'est celle du `best_match`, qui est l'ensemble américain GEFS dans une partie de l'Ouest et du Sud ([ADR 0119](decisions/0119-the-european-chance-of-rain-in-france.md) (en anglais), mesuré contre des pluviomètres). Celle des heures est ensuite corrigée par Vigie, d'après les pluviomètres, pour une seule heure, le chiffre de l'ensemble étant servi à côté ([ADR 0120](decisions/0120-the-chance-of-rain-of-an-hour-corrected.md) (en anglais)). Chaque heure de `hourly`, `rain_hourly` et `sky_hourly` est l'heure qui commence à son heure : la précipitation, sa probabilité, la rafale, l'indice UV, le rayonnement et le code météo, qu'Open-Meteo donne pour l'heure qui finit à leur heure (« Preceding hour » dans la colonne « Valid time » de sa documentation), sont lus à l'heure suivante ([ADR 0080](decisions/0080-hourly-values-labelled-by-the-start-of-their-hour.md) (en anglais)). `code_hourly` (le code météo de chaque heure, 14 jours) est lu dans la même requête, donc au même grain que les autres : mesuré le 10/12/2026 sur la réponse de Lorient, les nuages, le rayonnement et la pluie sont vraiment horaires jusqu'à environ +72 h, puis par pas de 3 h jusqu'à +144 h, puis de 6 h (la pluie répartie à parts égales sur les pas), et le code météo au-delà de +72 h a le même grain. | 15 minutes par maille (0,05 degré) : la [documentation](https://open-meteo.com/en/docs) dit « Current conditions are based on 15-minutely weather model data », et liste les mises à jour des modèles (GFS, HRRR, AROME toutes les heures, ICON toutes les 3 heures, IFS toutes les 6 heures) ; elle ne dit pas à quelle fréquence `current` change. La pluie 4 x 15 minutes de la trame a au plus un TTL. Le mélange de modèles à demander (`best_match`, ou la moyenne de plusieurs) a été mesuré contre des observations : [ADR 0010](decisions/0010-forecast-model-blend.md) (en anglais). La partie horaire d'un point complet (`compact=false`) est gardée 6 heures par maille ; passé ce délai, une partie qui ne peut être relue ne donne aucune heure plutôt qu'une série périmée, et une lecture qui échoue n'est pas refaite pendant une minute dans sa maille ([ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md) (en anglais)). |
| **Open-Meteo Marine** ([documentation](https://open-meteo.com/en/docs/marine-weather-api)) | Vagues, houle, courant océanique et température de surface de la mer à une position GPS (la température est une valeur de modèle pour une maille d'environ 8 km, et non une mesure à la plage ; c'est la 9e variable de la requête, donc le poids reste 1,0). | 1 heure par maille (0,1 degré) : la [documentation](https://open-meteo.com/en/docs/marine-weather-api) liste des données horaires (certaines toutes les 3 heures) issues de modèles mis à jour toutes les 6 à 24 heures. |
| **Open-Meteo Marine, MFWAM** (`models=meteofrance_wave`, [documentation](https://open-meteo.com/en/docs/marine-weather-api)) et **prévisions Open-Meteo**, pour les spots de surf | L'état de la mer horaire, la houle primaire et secondaire et les vagues de vent du modèle MFWAM de Météo-France, 7 jours ; le vent horaire, les rafales et la direction (servis après les 72 premières heures, ou quand ceux de Météo-France manquent), le lever et le coucher du soleil, 7 jours (`open_meteo_surf`, voir « Surf ») | Par spot (un point fixe, pas de grille nécessaire) : la houle 3 heures (MFWAM est toutes les 3 heures et mis à jour toutes les 12 heures, d'après la [documentation](https://open-meteo.com/en/docs/marine-weather-api)), le vent 1 heure (les modèles sont mis à jour toutes les heures au mieux). Toujours 7 jours : les jours demandés ne sont pas dans la clé. |
| **Open-Meteo Flood API**, fondée sur Copernicus GloFAS ([documentation](https://open-meteo.com/en/docs/flood-api)) | Débit journalier des rivières, moyenne et maximum de l'ensemble. | 6 heures par maille (0,1 degré) : la [documentation](https://open-meteo.com/en/docs/flood-api) indique que la prévision GloFAS est mise à jour chaque jour. |
| **Open-Meteo Air Quality**, fondée sur Copernicus CAMS ([documentation](https://open-meteo.com/en/docs/air-quality-api)) | AQI européen, AQI américain, PM2,5, PM10, UV, poussières ; dans CAMS Europe (`30°N–72°N`, `25°W–45°E`), pollens toutes les 6 heures (`alder`, `birch`, `grass`, `mugwort`, `olive`, `ragweed` en grains/m³) sur une fenêtre de prévision de 4 jours (poids `1.2` en Europe, `1.0` ailleurs). | 1 heure par maille (0,1 degré) : la [documentation](https://open-meteo.com/en/docs/air-quality-api) liste des valeurs horaires (Europe, mises à jour toutes les 24 heures ; prévision de 4 jours pour les pollens) et des valeurs toutes les 3 heures (monde, mises à jour toutes les 12 heures). |
| **Météo-France PIAF**, par une passerelle vigie-meteo (`GET /v1/rain-nowcast` de [vigie-meteo](https://github.com/Axellum/vigie-meteo) ; facultatif, `VIGIE_METEO_GATEWAY_URL`) | Dans une boîte autour de la France métropolitaine et de la Corse : les intensités de pluie à 5 minutes de la dernière exécution de PIAF au point (aligné sur la grille de prévision). Quand les douze pas de 5 minutes à partir de la limite de 5 minutes en cours sont tous là, ils remplacent la pluie d'Open-Meteo de l'heure à venir (`rain_nowcast`, `rain_next_60m`, le `RAIN5M` de la trame) ; sinon la pluie d'Open-Meteo reste. Une réponse dont le `source_model` n'est pas `meteofrance-piaf` (la passerelle s'est rabattue sur un modèle) est refusée. | 5 minutes par maille (0,05 degré) : PIAF fait une exécution toutes les 5 minutes, publiée 10 à 15 minutes après son heure (lu sur la passerelle le 16/11/2026). La passerelle doit lire environ 18 échéances pour que douze soient à venir ; une entrée expirée sert encore quand ses tranches couvrent l'heure, jamais complétée. La passerelle lit une carte de la France par exécution, donc un point ne coûte aucune requête à Météo-France ; au plus 3 000 points toutes les 5 minutes par instance (`app/collectors/budget.py`). |
| **Météo-France AROME et ARPEGE**, par une passerelle vigie-meteo (`GET /v1/forecast?models=meteofrance_seamless` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), au format d'Open-Meteo ; facultatif, `VIGIE_METEO_GATEWAY_URL`) | Dans une boîte autour de la France métropolitaine et de la Corse : les conditions actuelles, la pluie à 15 minutes et les quatre premiers jours (code météo, température minimale et maximale, total de pluie, vent maximal, durée d'ensoleillement, chute de neige), d'AROME HD puis d'ARPEGE Europe. La pression et le code météo viennent d'ARPEGE (AROME HD n'a ni l'un ni l'autre) ; les modèles n'ont ni indice UV, ni probabilité de pluie, ni isotherme 0. La probabilité de pluie, les jours suivants, la nébulosité horaire et, pour les heures de `compact=false`, l'isotherme 0, l'indice UV, la probabilité de pluie et, en France sous 500 m, les températures à partir de 48 heures d'échéance restent ceux d'Open-Meteo (ADR 0028, [ADR 0040](decisions/0040-point-hourly-weather-and-air-series.md) (en anglais), amendé le 18/12/2026) : sa partie horaire est lue une fois pour eux, gardée 6 heures par maille ; passé ce délai, une partie qui ne peut être relue ne donne rien plutôt qu'une série périmée ([ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (en anglais)), et une lecture qui échoue n'est pas refaite pendant une minute dans sa maille ([ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md) (en anglais)). Avec `elevation` (`GET /v1/point`, ou `at=lat,lon,elevation` de `GET /v1/points`), la passerelle est aussi interrogée à cette altitude ; AROME-OM plus bas est alors écarté (sa route ne prend pas d'altitude) et Open-Meteo donne la météo du point d'outre-mer. Avec `forecast_grid=0.01` sur `GET /v1/point` (accepté sur un nœud de `0,01` degré en France métropolitaine et en Corse seulement, jamais sur une position brute ; [ADR 0098](decisions/0098-fine-forecast-nodes-in-france-for-watched-places.md) (en anglais)), la passerelle est interrogée sur ce nœud de `0,01` degré (AROME HD ~1,5 km) tandis que les parties d'Open-Meteo restent sur la grille de `0,05` degré. | 15 minutes pour les conditions actuelles, 1 heure pour les jours, par maille de la grille de prévision (`0,05` degré par défaut ; pour les nœuds explicites `forecast_grid=0.01` en France, un cache LRU isolé borné par `VIGIE_FINE_FORECAST_CACHE_MAX_ENTRIES`, `1024` entrées / 512 nœuds par défaut). |
| **Météo-France PHEALTH**, indice UV quotidien (`DPPaquetENVIRONNEMENT`, paquet `UVQ` ; facultatif, une clé Météo-France) | L'indice UV maximal d'aujourd'hui et de demain sur une grille de 0,025 degré (ciel réel et ciel clair), un fichier GRIB2 par exécution, une exécution toutes les 3 heures. L'indice UV de l'heure en cours est calculé par cette API à partir du maximum du jour et de la hauteur du Soleil. | Une liste des exécutions par heure, un fichier (1,9 Mo) quand l'exécution est nouvelle. |
| **Mosaïques radar de Météo-France** de la France métropolitaine et des régions d'outre-mer (`DPRadar/v1`, mosaïques `METROPOLE`, `ANTILLES`, `REUNION`, `NOUVELLE-CALEDONIE`, produit `LAME_D_EAU`, 500 m, HDF5), par une passerelle vigie-meteo (`GET /v1/radar/frames`, `/v1/radar/{area}/frames` et `/v1/radar/tiles/...` de [vigie-meteo](https://github.com/Axellum/vigie-meteo) ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0030](decisions/0030-radar-mosaic-of-france-as-tiles.md) (en anglais), [ADR 0037](decisions/0037-radar-mosaics-of-the-overseas-areas.md) (en anglais)) | La pluie que les radars ont mesurée sur la France métropolitaine, une image toutes les 5 minutes (le cumul des 5 minutes avant sa date), les trois dernières heures gardées par la passerelle, dessinée en classes d'intensité dans des tuiles Web Mercator de 256 px. Listée par `GET /v1/radar/{area}` (`france`, `antilles`, `reunion`, `new-caledonia`), relayée par `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png` ; pour un point en France ou dans la grille d'une mosaïque d'outre-mer, `rain_nowcast.radar_tile_url_template` pointe vers l'image la plus récente de cette zone (elle remplace celle de RainViewer à cet endroit). Il n'existe pas de mosaïque pour la Guyane, Mayotte, la Polynésie française ni Saint-Pierre-et-Miquelon. Pas une prévision. | La passerelle lit la date de l'image la plus récente puis son fichier (2 Mo) une fois par image, soit 2 requêtes par 5 minutes et par zone (8 pour les quatre) sur les 850 par 5 minutes du portail ; cette API demande la liste à la passerelle toutes les 2 minutes, ainsi que chaque tuile qu'elle n'a pas, et garde 600 tuiles. Licence Ouverte 2.0 (jeu de données « Package Radar » de data.gouv.fr). |
| **Composite des radars d'Europe d'EUMETNET OPERA** et **mosaïque radar nord-américaine d'ECCC** (radars du Canada et des États-Unis), par une passerelle vigie-meteo (`GET /v1/radar/europe/frames`, `/v1/radar/north-america/frames` et leurs tuiles ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0068](decisions/0068-radar-outside-france.md) (en anglais)) | La passerelle lit le composite de la réflectivité maximale d'OPERA (1 km, toutes les 5 minutes, par l'API Open Radar Data de MeteoGate, sans clé) et le change en classes de pluie (Marshall-Palmer, rien sous 15 dBZ), et relit en classes de pluie les couleurs des images de la mosaïque d'ECCC (GeoMet `RADAR_1KM_RRAI`, toutes les 6 minutes) ; les deux sont dessinées dans les classes et couleurs de la mosaïque de Météo-France, la dernière heure gardée. Listées par `GET /v1/radar/{area}` (`europe`, `north-america`), relayées par `GET /v1/radar/{area}/tiles/{epoch}/{z}/{x}/{y}.png` ; hors de France et des grilles d'outre-mer, un point de ces grilles reçoit ce radar dans `rain_nowcast.radar_tile_url_template`. Pas une prévision. | La passerelle interroge OPERA une ou deux fois toutes les 5 minutes (2,2 Mo par fichier, ~650 Mo par jour ; 200 requêtes par heure sans clé) et GeoMet deux fois toutes les 6 minutes ; cette API demande chaque liste à la passerelle toutes les 2 minutes, comme pour Météo-France. CC BY 4.0 (OPERA), licence d'utilisation finale du serveur de données d'ECCC. |
| **Météo-France AROME-PI**, par une passerelle vigie-meteo (`GET /v1/shortterm` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), source de `meteofrance_shortterm` ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0031](decisions/0031-short-term-hazards-from-arome-pi.md) (en anglais)) | Dans une boîte autour de la France métropolitaine et de la Corse : la rafale la plus forte, le diagnostic de grêle, la visibilité la plus basse, le type de précipitation (chacun le pire d'un bloc d'environ 4 x 3 km) et la quantité de précipitation (la moyenne de ce bloc) de chaque quart d'heure des heures à venir (jusqu'à 6) ; `short_term` de `GET /v1/point` ajoute des niveaux (les rafales de 60 et 90 km/h et la visibilité sous 1 000 et 200 m sont les nôtres, la grêle de 8 et 16 kg/m2 est celle de Météo-France) et le premier moment où chacun est atteint. Une prévision de modèle, pas une vigilance officielle, jamais prise en compte dans `local_alert_level`. Une réponse dont le `source_model` n'est pas `meteofrance-arome-pi` ou qui contient une valeur impossible est refusée. | 5 minutes par maille (0,05 degré) ; le modèle fait une exécution toutes les heures, complète environ 20 minutes après son heure. La passerelle lit une carte de la France par produit et par pas (120 requêtes par heure, espacées, sur les 50 par minute du portail), donc un point ne coûte aucune requête à Météo-France ; au plus 3 000 points toutes les 5 minutes par instance (`app/collectors/budget.py`), partagés avec `GET /v1/gusts-hail/soon`, qui lit les mêmes mailles pour beaucoup de lieux ([ADR 0075](decisions/0075-gusts-and-hail-soon-for-alerts.md) (en anglais)). |
| **Météo-France AROME-OM** (AROME Outre-mer), par une passerelle vigie-meteo (`GET /v1/overseas` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), source de `meteofrance_overseas` ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0033](decisions/0033-weather-of-the-overseas-territories-from-arome-om.md) (en anglais)) | Dans des fenêtres autour de la Guadeloupe, de la Martinique, de Saint-Martin, de Saint-Barthélemy, de la Guyane, de La Réunion, de Mayotte, de la Nouvelle-Calédonie, des îles de la Société, des Tuamotu de l'ouest et des Australes : la température, l'humidité, le vent, les rafales, la pression, la nébulosité et la pluie de chaque heure jusqu'à +48 heures (deux exécutions mises bout à bout), au nœud le plus proche de 0,025 degré. La passerelle donne la pluie et la rafale de l'heure qui finit à un pas : l'heure de `hourly` qui commence à ce pas les prend au pas suivant ([ADR 0080](decisions/0080-hourly-values-labelled-by-the-start-of-their-hour.md) (en anglais)). `GET /v1/point` en tire les conditions actuelles et les jours locaux complets ; la probabilité de pluie, l'UV maximal, les jours suivants et la nébulosité horaire restent ceux d'Open-Meteo, et le code météo est calculé par Vigie à partir de la pluie et de la nébulosité. Pour un point complet (`compact=false`), la partie horaire d'Open-Meteo (celle lue en France, gardée 6 heures par maille quand elle répond, et pas redemandée pendant une minute dans sa maille après une lecture qui échoue, [ADR 0094](decisions/0094-a-failing-hourly-part-is-kept-a-minute-and-no-point-gets-expired-hours.md) (en anglais) ; passé ses 6 heures, une partie qui ne peut être relue ne donne rien, [ADR 0091](decisions/0091-towns-read-at-their-minutes-and-no-expired-hourly-part.md) (en anglais)) donne l'indice UV et la probabilité de pluie de chaque heure, la pression des 24 heures avant l'heure en cours (le modèle n'a aucune heure avant elle) et les heures de 3 en 3 jusqu'au 7e jour (`medium_hourly`, pour `device_type=web` et pour `GET /v1/points` avec `medium_range` seulement, à partir du premier pas de 3 heures après +72 heures depuis la lecture de la partie) ; les autres champs d'une heure que le modèle n'a pas (température ressentie, point de rosée, nuages par étage, rayonnement, jour ou nuit) restent inconnus, comme la température ressentie actuelle. Avec `elevation` (`GET /v1/point`, ou `at=lat,lon,elevation` de `GET /v1/points`), le point est celui d'Open-Meteo et rien de cela ne s'applique. Une réponse dont le `source_model` n'est pas `meteofrance-arome-om` ou qui contient une valeur impossible est refusée. | 15 minutes par maille (0,05 degré) ; le modèle fait une exécution toutes les 6 heures, complète environ 8 heures après son heure. La passerelle lit 245 fichiers par exécution (espacés, sur les 50 requêtes par minute du portail), donc un point ne coûte aucune requête à Météo-France ; au plus 3 000 points toutes les 5 minutes par instance (`app/collectors/budget.py`). |
| Ensembles **Météo-France PE-AROME et PE-ARPEGE**, par une passerelle vigie-meteo (`GET /v1/probabilities` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), source de `meteofrance_ensemble` ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0032](decisions/0032-ensemble-probabilities-from-meteo-france.md) (en anglais)) | Dans une boîte autour de la France métropolitaine et de la Corse : à partir de PE-AROME (35 membres, 2,5 km), des probabilités toutes faites par fenêtres de trois heures jusqu'à 51 heures (pluie de 1 et 5 mm, neige de 1 mm, rafale de plus de 30 et 50 nœuds, grêle de plus de 8 kg/m2, réflectivité de plus de 40 dBZ), la valeur du bloc d'environ 5 km autour du point ; à partir de PE-ARPEGE (35 membres, 10 km, un service par membre), la part des membres dont la pluie sur 24 heures atteint 1, 5, 10 et 20 mm, jusqu'à 96 heures. `probabilities` de `GET /v1/point` ajoute `rain_peak_next_24h` (la plus grande probabilité sur trois heures du jour suivant, et non la probabilité de pluie à un moment quelconque de la journée). Une prévision de modèle, pas une vigilance officielle, jamais prise en compte dans `local_alert_level` ; `daily[].rain_probability_pct` reste celle d'Open-Meteo et n'est pas fusionnée. Une réponse dont le `source_model` n'est pas celui attendu ou qui contient une valeur hors de 0..100 est refusée. | 10 minutes par maille (0,05 degré) ; une exécution toutes les 6 heures de chaque modèle. La passerelle lit une carte par produit, par pas et (pour PE-ARPEGE) par membre (119 + 140 requêtes par exécution, espacées, sur les 50 par minute du portail), donc un point ne coûte aucune requête à Météo-France ; au plus 3 000 points toutes les 5 minutes par instance (`app/collectors/budget.py`). |
| **Météo-France AROME, prévision de foudre** (WCS `arome/1.0` sur `public-api.meteofrance.fr`, couverture `LIGHTNING_STRIKE_DENSITY_CUMULATED__GROUND_OR_WATER_SURFACE___<run>_PT1H`, source de `meteofrance_lightning` ; facultatif, `VIGIE_METEOFRANCE_API_KEY`, désactivé par `VIGIE_STORMS=0` ; [ADR 0055](decisions/0055-lightning-forecast-from-arome.md) (en anglais)) | Dans le domaine d'AROME (37,5 à 55,4 N, 12 O à 16 E) : la densité d'impacts de foudre que le modèle prévoit pour chacune des 48 heures à venir (par km2, cumulée sur l'heure). La grille de la France est lue en entier, un fichier par heure (un GRIB2 d'environ 1,5 Mo), et gardée comme la plus grande valeur de chaque bloc de 0,1 degré ; `storms` de `GET /v1/point` donne, par 100 km2, la plus grande valeur du bloc du point et de ses huit voisins (environ 30 km), un niveau à nous (`possible` à partir de 0,1, `likely` à partir de 1, `strong` à partir de 5) et les heures orageuses des 24 prochaines. Une prévision de modèle, pas une mesure de foudre ni une vigilance officielle, jamais prise en compte dans `local_alert_level` ; hors du domaine ou avant qu'une première exécution soit lue, `storms` est nul. Un fichier dont le paramètre, le cumul ou la grille n'est pas celui attendu est refusé. | 30 minutes pour les grilles ; une exécution toutes les 3 heures, publiée 2 h 30 à 4 heures après son heure (lu le 29/11/2026). Une nouvelle exécution coûte une requête par heure des 48 prochaines (espacées de 2 secondes, une cinquantaine par exécution et 400 par jour, sur les 50 par minute du portail, partagées avec les cartes de pluie et de vent) ; les heures déjà lues sont gardées, et un point ne coûte aucune requête. Rien n'est demandé tant qu'un point en France ne l'est pas. |
| **Données climatologiques quotidiennes de Météo-France** (`DPClim/v1`), par une passerelle vigie-meteo (`GET /v1/station-daily` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), source de `meteofrance_station_daily` ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0034](decisions/0034-recent-days-of-a-station-from-meteo-france-dpclim.md) (en anglais)) | Les mesures quotidiennes d'une station pour les derniers jours (température minimale, maximale et moyenne, pluie, vent moyen, rafale la plus forte) : `GET /v1/climate/recent` prend la station la plus proche des fiches climatologiques qui mesure encore (puis les deux suivantes quand elle n'en a aucune) et donne ses jours avec la moyenne du mois. Hier est publié à partir de 11:30 UTC ; une mesure marquée douteuse (code qualité 2) est écartée et nommée. Une réponse dont le `source_model` n'est pas `meteofrance-dpclim`, qui concerne une autre station ou qui contient une valeur impossible est refusée. | L'API est asynchrone (une commande, puis un fichier CSV) ; la passerelle fait une commande (trois à quatre requêtes sur les 50 par minute du portail) par station et par jour au plus, étalée, et garde 14 jours par station ; cette API garde une station une heure en cache et applique un plafond de 3 000 demandes toutes les 5 minutes (`app/collectors/budget.py`). Licence Ouverte 2.0 (document de licence de l'API). |
| **Météo des forêts de Météo-France** (`DPMeteoForets/v1`), par une passerelle vigie-meteo (`GET /v1/forests` de [vigie-meteo](https://github.com/Axellum/vigie-meteo), source de `meteofrance_forests` ; facultatif, `VIGIE_METEO_GATEWAY_URL` ; [ADR 0035](decisions/0035-forest-fire-danger-from-meteo-france-meteo-des-forets.md) (en anglais)) | Le danger de feu de forêt de chaque département métropolitain en quatre niveaux (faible, modéré, élevé, très élevé) pour les deux jours après la publication : `GET /v1/forest-fire` trouve le département d'une position hors ligne et donne ses niveaux. Saisonnier, de juin à septembre : hors saison, `status` vaut `out_of_season`, sans erreur. Un danger pour le département, pas une vigilance et pas un feu détecté. Format lu sur l'échantillon 2024 de data.gouv.fr (et non sur le fichier d'aujourd'hui). | La passerelle demande un fichier toutes les 30 minutes en saison, toutes les 6 heures hors saison ; cette API garde un département dix minutes en cache (quand la passerelle est en panne, la dernière réponse est servie 24 heures au plus, avec `stale` et `fetched_age_s`) et applique un plafond de 3 000 demandes toutes les 5 minutes. Licence Ouverte 2.0 (document de licence de l'API). |
| **Climatologie quotidienne des postes de Météo-France** (`meteofrance_snow_posts`, un fichier CSV par département sur le même stockage, `.../synchro_ftp/BASE/QUOT/Q_<department>_latest-<year-1>-<year>_autres-parametres.csv.gz` ; [ADR 0132](decisions/0132-snow-model-stopped-readings-of-the-posts.md) (en anglais)) | La hauteur de neige au sol à 06:00 UTC à chaque poste. `GET /v1/snow/depth` donne les plus proches quand le modèle de neige a plus de 14 jours. | 14 fichiers (environ 4,5 Mo en tout), demandés toutes les 3 heures avec `If-None-Match`, seulement quand le modèle est arrêté et qu'un client demande. Aucun quota n'est publié. Licence Ouverte 2.0 (page du jeu de données). |
| **Modèle de neige des massifs de Météo-France** et **stations de neige** (deux fichiers CSV annuels de data.gouv.fr sur le stockage de Météo-France, `meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/NIVO/donnees_nivologiques_<year>.csv.gz` et `.../OBS/NIVOSE/nivo_<year>.csv.gz` ; sources de `meteofrance_snow_model` et `meteofrance_nivo` ; [ADR 0053](decisions/0053-snow-on-the-ground-of-the-massifs.md) (en anglais)) | La hauteur totale de neige du jour le plus récent, par massif et par altitude tous les 300 m, sur terrain plat et sur des pentes de 20 et 40 degrés tournées vers chacune des huit orientations ; la hauteur la plus récente et la neige fraîche de chaque station de neige. `GET /v1/snow/depth` trouve le massif d'une position avec les contours des bulletins d'avalanche et donne le sommet, les niveaux intermédiaires et la base, ainsi que la station la plus proche qui a mesuré ; les pentes seulement avec `by_aspect=true`, aux niveaux mêmes du modèle. | Les fichiers sont réécrits une fois par jour (le modèle vers 03:35 UTC, les stations vers 06:30 UTC, leur `Last-Modified` lu le 29/11/2026) : le modèle est demandé toutes les 3 heures et les stations toutes les heures, les deux avec `If-None-Match` (un 304 quand rien n'a changé), seulement quand un client le demande. Aucun quota n'est publié. Licence Ouverte 2.0 (pages des jeux de données). |
| API **Géorisques** v1 (`www.georisques.gouv.fr/api/v1/` : `resultats_rapport_risque`, `rga`, `radon`, `zonage_sismique`, `installations_classees` ; source de `georisques` ; [ADR 0057](decisions/0057-known-risks-and-water-levels-of-a-place.md) (en anglais)) | Le rapport des risques d'une position (12 naturels, 6 technologiques, un statut pour la commune et à l'adresse), l'exposition aux argiles, la classe de radon et la zone sismique de la commune, les installations classées dans un rayon de 5 km et leur statut Seveso. `GET /v1/risks/place`. L'adresse postale du rapport n'est pas gardée. | Cinq requêtes pour un lieu (six ou sept quand il y a plus de 1 000 installations), envoyées l'une après l'autre, gardées **une semaine** par lieu et servies depuis la copie quand Géorisques échoue ; seulement quand un client le demande. Géorisques reçoit la position à 0,01° près (environ 1 km), à 0,0001° (environ 10 m) seulement quand un client demande le statut à l'adresse (`precision=address`, [ADR 0102](decisions/0102-what-leaves-or-stays-kept-to-a-kilometre.md)). Quand ce nœud est en mer (une ville du littoral), les huit nœuds voisins sont demandés dans un ordre fixe, jusqu'au premier qui a un rapport. Les réponses portent `Cache-Control: no-store` et aucun validateur. 1 000 requêtes par minute et par adresse sont publiées (data.gouv.fr). La v2 demande un jeton et n'a pas de rapport : la v1 est lue. |
| **Avis d'incidents de l'ASNR** (RSS 2.0 `reglementation-controle.asnr.fr/rss/avis-incidents-INB`, source de `asnr_nuclear_notices` ; [ADR 0079](decisions/0079-nuclear-incident-notices-of-the-asnr.md) (en anglais)) | Les avis d'incidents des installations nucléaires françaises (50 éléments, les sept derniers mois, 44 ko le 2026-12-01) : le titre, le texte, la date et le lien de l'ASNR tels quels, en français. Le flux n'a ni catégorie ni position : le site qu'un avis nomme (29 sites de `app/data/nuclear-sites.json` : les données ouvertes d'EDF pour les 18 sites des réacteurs en exploitation, Wikidata pour les autres) et le niveau INES que son texte énonce sont la lecture des mots par Vigie (`derived`), `null` quand le texte ne le dit pas. `GET /v1/nuclear/notices`. **Pas un danger, pas une vigilance, jamais une alerte.** | Une requête avec `If-Modified-Since` (la réponse a `Last-Modified`, pas d'`ETag`) toutes les **10 minutes** au plus, le `s-maxage` que dit le serveur (`cache-control: public, s-maxage=600` ; gardé entre 10 minutes et une heure), seulement quand un client le demande. Un 304 garde les avis. Aucun quota n'est publié ; 144 requêtes par jour au plus. Licence Ouverte 2.0. |
| **Hub'Eau** hydrométrie v2 et piézométrie v1 (`hubeau.eaufrance.fr/api/v2/hydrometrie/` et `/api/v1/niveaux_nappes/` ; sources de `hubeau_hydrometry` et `hubeau_piezometry` ; [ADR 0057](decisions/0057-known-risks-and-water-levels-of-a-place.md) (en anglais)) | Les stations de rivière en service dans un rayon de 20 km, la hauteur et le débit les plus récents de toutes, les 48 heures et les débits moyens mensuels de la plus proche qui mesure un débit ; le puits de nappe le plus proche qui a mesuré dans les 60 derniers jours, ses niveaux journaliers depuis son ouverture et ses niveaux horaires les plus récents. `GET /v1/water/levels`. | Stations et puits une fois par jour, les relevés d'un lieu toutes les 10 minutes (une requête pour toutes ses stations), les 48 heures de la principale toutes les 15 minutes, ses moyennes mensuelles une fois par semaine, les niveaux journaliers d'un puits une fois par jour (environ 63 kB compressés pour 45 ans) et ses niveaux horaires une fois par heure ; seulement quand un client le demande. Aucun quota publié ; des réponses de 3 à 10 s. |
| **Indice pollen d'Atmo France** (WFS ouvert `data.atmo-france.org/geoserver/ind_pol/ows`, couche `ind_pol:ind_national_pol`, source de `atmo_pollen`) et **Météo-France SIM2** (`meteofrance.s3.sbg.io.cloud.ovh.net/data/REF_CC/SIM/QUOT_SIM2_latest.csv.gz`, source de `meteofrance_sim` ; [ADR 0058](decisions/0058-pollen-index-and-soil-moisture.md) (en anglais)) | L'indice pollen (niveaux 1 à 6 de six taxons) de chaque commune de la France métropolitaine et de la Corse à partir d'aujourd'hui ; l'indice d'humidité des sols et son indice standardisé sur 10 jours des 9 892 mailles de 8 km, les 60 derniers jours. `GET /v1/pollen-index` donne la commune la plus proche du département d'une position, `GET /v1/soil-moisture` la maille la plus proche. | Le fichier pollen de tout le pays est demandé une fois par heure sans les contours (environ 1 Mo compressé) ; le fichier SIM2 (environ 20 Mo, réécrit une fois par jour avec la veille) toutes les 3 heures avec `If-None-Match` ; les deux seulement quand un client le demande. Aucun quota n'est publié. ODbL pour l'indice pollen (conditions d'Atmo), Licence Ouverte 2.0 pour SIM2. |
| **Météo des villes**, la passerelle ci-dessus (`models=meteofrance_seamless`) dans la boîte de la France métropolitaine et de la Corse et l'Open-Meteo auto-hébergé (`VIGIE_OPEN_METEO_FORECAST_URL`, jamais l'API publique) ailleurs (source de `towns_weather`, `GET /v1/towns/weather` ; [ADR 0052](decisions/0052-weather-of-the-towns.md) (en anglais), [ADR 0089](decisions/0089-towns-weather-rain-of-three-hours-every-15-minutes.md) (en anglais), [contrat](towns-weather.fr.md)) | Les conditions du moment (`current` : température, code météo, jour ou nuit, vent, sa direction, rafale), la pluie horaire de l'heure en cours et la somme de la pluie des trois heures depuis son début (`rain_3h_mm` ; quatre pas horaires demandés, `forecast_hours=4`) des 7 686 lignes de `app/data/towns.json.gz` (3 832 villes, puis les 251 domaines skiables et 3 603 plages de France), au nœud de la grille de prévision (0,05 degré) où chacune tombe (servi en `grid_lat` et `grid_lon`) : 4 875 nœuds, 50 requêtes de 100 lieux (26 vers la passerelle, 24 vers l'Open-Meteo auto-hébergé), 2 à la fois ([ADR 0090](decisions/0090-towns-list-with-the-places-of-the-base-map.md) et son avenant : 1 667 des villes sont des lieux du fond de carte ; [ADR 0095](decisions/0095-beaches-and-ski-areas-of-france-in-the-towns-list.md) (en anglais) : les plages et les domaines, lus comme les villes). | Deux lectures par heure pour toute la liste, à H + 7 et H + 47 minutes (planificateur activé ; ADR 0089, troisième changement), ou quand une réponse de plus de 30 minutes est demandée ; rien quand personne ne l'a demandée depuis un jour (avant un redémarrage compris : l'heure de la dernière demande est écrite avec les lectures et relue, ADR 0093). Cela fait **100 requêtes par heure (52 vers la passerelle, 48 vers l'Open-Meteo auto-hébergé ; 9 750 lieux), 2 400 par jour (1 248 et 1 152), et aucune vers l'API publique**, depuis que la liste contient les plages et les domaines de France (50 requêtes par lecture, ADR 0095, 19/12/2026) ; 72 par heure (1 728 par jour) avec les villes seules (36 requêtes par lecture, avenant de l'ADR 0090, 18/12/2026) ; 50 par heure avec la liste d'avant (25 requêtes par lecture, comptées 24 jusque-là), 96 par heure (2 304 par jour) quand la liste était lue toutes les 15 minutes, le 18/12/2026, 80 avant l'ADR 0090 et 20 par heure avant ce jour-là ; une lecture de la liste d'avant a duré de 70 à 105 s, mesurée sur le serveur public (105 s le 18/12/2026 à 15 h 23 UTC), puis 21 s et 1 s (16 h 47 et 17 h 07 UTC) ; avec 36, de 84 à 394 s le 18/12/2026 (394 s après un redémarrage) et 208 s le 19/12/2026 à 8 h 07 UTC (`last_refresh_s` de `GET /v1/health`), surtout l'Open-Meteo auto-hébergé qui lit son disque ; avec 50, elle n'est pas encore mesurée. Le plafond qui nous est propre est de 170 par heure (tenu à 90 % : 153), relevé de 135 par l'ADR 0095 pour que les deux lectures et une de plus de 50 requêtes (150) y tiennent : son heure est glissante, et une lecture lente à H + 7, celle de H + 47 et une lecture rapide à H + 7 l'heure suivante peuvent tomber dans la même heure (l'ADR 0090 l'avait relevé de 120 à 135). La pluie d'une ville change à l'heure pleine et quand un modèle a une nouvelle exécution, pas avec les quarts d'heure du `current` d'Open-Meteo (`interval: 900`), dont la température et le vent sont calculés entre deux heures : la lecture de H + 7 prend la nouvelle heure, celle de H + 47 l'exécution d'AROME (Météo-France) de l'heure, qui arrive sur l'instance de la passerelle 33 à 43 minutes après son heure. Un lot qui échoue garde la lecture précédente de ses villes pendant une lecture manquée ; une lecture de plus d'une heure plus ancienne que la lecture qui a fait la réponse est servie `null` jusqu'à ce que la ville soit relue (ADR 0093). |
| **Neige fraîche des domaines skiables**, la passerelle ci-dessus (`models=meteofrance_seamless`) dans la boîte de la France métropolitaine et de la Corse et l'Open-Meteo auto-hébergé (`VIGIE_OPEN_METEO_FORECAST_URL`, jamais l'API publique) ailleurs (deux sources, chacune avec son disjoncteur : `meteofrance_ski_snowfall` pour la passerelle, une source de France, et `ski_snowfall` pour l'Open-Meteo auto-hébergé ; `GET /v1/ski/snowfall` ; [ADR 0074](decisions/0074-fresh-snow-of-the-ski-areas.md) (en anglais)) | La `snowfall` horaire (cm) des 48 prochaines heures des domaines de `GET /v1/ski/areas` (les 260 de France dans `app/data/ski-areas.json.gz`, les 2 079 de seize autres pays dans `app/data/ski-areas-abroad.json.gz`, [ADR 0067](decisions/0067-beaches-and-ski-areas-outside-france.md) (en anglais)), chacun à son sommet (`elevation=`), au nœud de la grille de prévision (0,05 degré) où il tombe : 25 requêtes de 100 lieux au plus (9 à la passerelle, dont la boîte prend les Alpes de Suisse et d'Italie et les Pyrénées d'Espagne et d'Andorre, 16 à l'Open-Meteo auto-hébergé ; comptées sur les fichiers du 01/12/2026), 2 à la fois vers chacune. | Une lecture par heure pour toute la liste, quand une réponse de plus d'une heure est demandée (pas de tâche du planificateur) ; rien quand personne ne la demande. Un lot qui échoue garde la lecture précédente de ses domaines ; quand tous les lots d'une source échouent, son propre disjoncteur compte l'échec, l'autre source est lue quand même. |
| **MET Norway Locationforecast 2.0**, compact ([conditions d'utilisation](https://api.met.no/doc/TermsOfService), [licence](https://api.met.no/doc/License)) | **Repli** quand Open-Meteo échoue ou que son budget d'appels est épuisé : conditions actuelles et séries horaires. Il n'a ni rafale, ni température ressentie, ni UV, ni prévision immédiate à 15 minutes : ces valeurs restent inconnues. | Jusqu'à l'`Expires` de chaque réponse (les conditions : « don't repeat requests until the time indicated in the `Expires` response header ») ; 300 s seulement si une réponse n'en a pas (**non vérifié**). |
| **RainViewer**, `weather-maps.json` ([documentation](https://www.rainviewer.com/api/weather-maps-api.html), [changements de 2026](https://rainviewer.com/api/transition-faq.html)) | L'horodatage de la dernière image radar observée et le modèle d'URL des tuiles, envoyés dans `/v1/point` seulement (images passées seulement ; non utilisé par la trame embarquée). L'API ne télécharge jamais de tuiles. Pas du tout demandé quand `VIGIE_ENABLE_RAINVIEWER=0` (son API gratuite est réservée à un usage personnel : voir [`SOURCES.md`](../SOURCES.md) (en anglais)). | 10 minutes : la [documentation](https://www.rainviewer.com/api/weather-maps-api.html) dit que le fichier contient les 2 dernières heures de données radar à intervalles de 10 minutes. |

Les mailles des 600 villes les plus peuplées de la liste ci-dessus sont aussi lues d'avance pour `GET /v1/points`, depuis l'Open-Meteo auto-hébergé et la passerelle seulement, jamais l'API publique ni MET Norway ([ADR 0087](decisions/0087-points-of-the-main-towns-read-ahead.md) (en anglais)) : un passage toutes les 14 minutes, seulement quand un client a demandé `/v1/points` dans le dernier jour et que l'instance a son propre Open-Meteo. Un passage relit ce qui a expiré (la partie « maintenant » toutes les 15 minutes, la partie journalière toutes les heures, la partie horaire toutes les 6 heures) : environ 600 requêtes de la partie « maintenant » par passage, et environ 3 300 requêtes par heure en tout avec les deux autres parties (600 mailles x 4,3 passages de la partie « maintenant », 600 de la partie journalière, environ 100 de la partie horaire), toutes vers notre propre instance, aucune dans le quota public.

## Brouillard mesuré par une station proche

`measured_fog` de `GET /v1/point` ([ADR 0123](decisions/0123-fog-measured-by-a-near-station.md) (en anglais) ; `app/services/measured_fog.py`)
lit la visibilité (`vv`) du paquet de 6 minutes de Météo-France, celui d'où vient déjà le vent des stations, lu au plus une fois toutes les 6 minutes pour tous.
Environ 157 de ses 1 830 stations la donnent, jamais sous 100 m. La station utilisable la plus proche est retenue : 20 km au plus,
50 m d'altitude d'écart au plus avec le lieu, 30 minutes au plus, un air assez humide pour du brouillard, une valeur qui n'est pas
figée. C'est une mesure à la station, pas une prévision.

## Vigilances météo officielles

Les vigilances des services nationaux, relayées par `GET /v1/vigilances` avec leurs mots intacts (le modèle
et ses règles : [`architecture.fr.md`](architecture.fr.md)). Licence, crédit et ce qui n'est pas vérifié : la section
« Official weather warnings » de [`SOURCES.md`](../SOURCES.md) (en anglais).

| Source | Ce qui est lu | Cache (TTL) |
| --- | --- | --- |
| **Flux Atom MeteoAlarm** (EUMETNET), `feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-<country>` ([index des 39 flux](https://feeds.meteoalarm.org/)) | Un flux par pays, demandé seulement pour les pays nécessaires (plus bas). Une entrée est une vigilance pour une zone : niveau et type (dans le titre), heures, identifiant, type de message, événement, codes ou polygone de la zone, lien vers le document CAP. Les entrées qui sont des tests ou des exercices, ou qui n'ont pas d'identifiant, sont ignorées. Un flux pèse de 1 KB environ (aucune vigilance) à 730 KB (France 146 KB avec 34 départements en vigilance, Suisse 726 KB, le 20/10/2026), sans compression. | 180 s. MeteoAlarm ne publie **aucun rythme de mise à jour ni aucune durée de cache** pour les flux (ils envoient `Cache-Control: max-age=0, private, must-revalidate`, sans `ETag`, sans `Last-Modified`, sans `304`) : **non vérifié**. La valeur vient des conditions de redistribution, qui veulent que le délai entre le site web et le redistributeur soit inférieur à cinq minutes en moyenne et à dix au plus : un cache de 3 minutes sert une vigilance vieille de 3 minutes au plus. |
| **Documents CAP de MeteoAlarm**, `feeds.meteoalarm.org/api/v1/warnings/feeds-<country>/<id>` | Les mots de l'émetteur : titre, description et consigne dans chaque langue (jusqu'à 8 pour l'Allemagne), le nom du service émetteur, la page web. Un document contient toutes les zones d'un message. | 6 heures : un document n'est jamais modifié (une mise à jour est un nouveau document, avec une nouvelle adresse), donc cela ne borne que la mémoire. Un document que le serveur n'a pas (HTTP 404 : tous les italiens le 20/10/2026) est mémorisé 15 minutes, puis redemandé. |
| **NOAA National Weather Service**, `api.weather.gov/alerts/active?status=actual&severity=Extreme,Severe` | **La réponse des dangers**, lue d'une seconde façon : les mêmes alertes comme vigilances (champs CAP, codes UGC et SAME, polygone quand il y en a un, titre, description et consigne du bureau de prévision). | 120 s, comme les dangers. **Aucune requête propre** (voir plus bas). |
| **NOAA U.S. Tsunami Warning Centers**, les messages que les dangers lisent déjà | Les messages de tsunami en vigueur comme vigilances : les champs CAP tels que donnés, les codes UGC des messages nationaux, les pays des messages de menace, pas de polygone. Listés par `country=US` ou `CA`, ou tous ensemble par `source=tsunami` ; une alerte du NWS portant le code VTEC de l'un d'eux est écartée. | 60 s, comme les dangers. **Aucune requête propre.** |
| **DWD** (Deutscher Wetterdienst), `opendata.dwd.de/weather/alerts/cap/DISTRICT_DWD_STAT/Z_CAP_C_EDZW_LATEST_PVW_STATUS_PREMIUMDWD_DISTRICT_MUL.zip` ([aide sur les données ouvertes](https://www.dwd.de/DE/leistungen/opendata/hilfe.html) : le profil CAP DWD 2.1.14, l'aperçu des produits, les notes de mise en œuvre) | Un ZIP pour toute l'Allemagne : le **statut** (chaque vigilance en vigueur à la dernière production) **par district** (le polygone d'une zone est le district, ses trous découpés), dans la variante **multilingue** (un document CAP par vigilance, un `info` par langue : allemand, anglais, français, espagnol, arabe, russe, turc, polonais). `LATEST` est un nom qui pointe toujours vers la production la plus récente. 8 à 16 KB le 20/10/2026 (4 documents, 7 zones), 80 KB au plus sur les trois jours d'historique lus. Une vigilance annulée n'est plus listée : les annulations et les fins d'alerte ne figurent que dans les produits `DIFFERENCE`, qui ne sont pas lus. Choisi plutôt que le produit `COMMUNEUNION` (plus fin, plus petit) parce que celui-ci n'a pas de polygone pour les zones maritimes. | 120 s. Le DWD produit le statut jusqu'à une fois par minute, et au moins toutes les dix minutes même si rien n'a changé (notes de mise en œuvre) ; environ toutes les 10 minutes a été observé le 20/10/2026. Il n'envoie pas de `Cache-Control` mais `ETag` et `Last-Modified`, et répond `304` à `If-None-Match` et à `If-Modified-Since` (vérifié) : un rafraîchissement qui ne trouve rien de neuf pèse quelques centaines d'octets. Le délai accordé à un redistributeur n'est pas publié : **non vérifié**. |
| **ECCC** (Environnement et Changement climatique Canada), API OGC MSC GeoMet, `api.weather.gc.ca/collections/weather-alerts/items` ([documentation](https://eccc-msc.github.io/open-data/msc-geomet/readme_en/)) | Une requête liste toutes les alertes en vigueur au Canada (`limit=1000` ; les pages suivantes ne sont demandées que si un jour d'orage en a besoin, dix au plus) : couleur, nom, textes en anglais et en français, heures, province, polygone de la zone de prévision. 156 KB (31 KB avec gzip) pour 36 alertes le 20/10/2026. Les fichiers CAP du Datamart ne sont **pas** lus : voir [`SOURCES.md`](../SOURCES.md) (en anglais). | 300 s. GeoMet n'envoie ni `Cache-Control`, ni `ETag`, ni `Last-Modified`, et ECCC ne documente aucun rythme de mise à jour pour la liste (les fichiers CAP sont déposés au fur et à mesure que les alertes sont émises) : **non vérifié**. Une requête par rafraîchissement, un débit très inférieur aux 86 400 par jour de la politique d'usage. **Joignabilité, vue une fois :** depuis le PC de l'auteur le 20/10/2026 (12:50 à 13:20 UTC), environ deux connexions sur trois vers `api.weather.gc.ca` ont expiré (21 secondes, la limite du système) alors que les autres recevaient en 0,6 seconde toute la liste : la réponse est donc rapide et c'est le chemin qui n'est pas fiable. Le délai de 6 secondes du collecteur est conservé : un essai qui échoue sert la dernière liste, marquée périmée, et le prochain cycle du planificateur redemande. Cela peut ne pas se produire depuis un autre réseau. |
| **MetService** (Nouvelle-Zélande), `alerts.metservice.com/cap/rss` ([le système](https://about.metservice.com/about-severe-weather-warnings)) | Le flux RSS, puis le document CAP vers lequel pointe chaque élément (chacun lu une fois, oublié quand il quitte le flux ; seules les adresses sous `alerts.metservice.com` sont lues). Le format est documenté par l'émetteur ([guide de l'utilisateur v1.2](https://www.metservice.com/files/documents/cap/MetService-CAP-Feed-User-Guide-v1.2.pdf)) mais **le flux était vide le 20/10/2026 : aucun élément réel n'a été vu** (voir [`SOURCES.md`](../SOURCES.md) (en anglais), qui dit aussi où en est la licence). | 300 s : le flux envoie `Cache-Control: max-age=300, must-revalidate` et un `Last-Modified` qui répond `304` à `If-Modified-Since` (vérifié). |
| **Vigicrues** (SCHAPI), `www.vigicrues.gouv.fr/services/InfoVigiCru.geojson` ([services v1.1](https://www.vigicrues.gouv.fr/services/v1.1)) | Une requête pour toute la France : 337 tronçons de rivières, une ligne chacun, avec la couleur (1 à 4) de la vigilance. Seuls les tronçons au-dessus du vert sont renvoyés (19 le 20/10/2026 : 17 jaunes, 2 orange). 2,2 Mo, non compressé. Aucun point d'accès plus léger ne porte le niveau : les autres de la documentation donnent le référentiel, les prévisions et les observations. | Un coup d'œil à l'image de publication toutes les 15 minutes (5 tant qu'un tronçon est orange ou rouge) ; le flux lui-même seulement quand l'image a changé, au plus tard après 12 heures. Le [jeu de données](https://www.data.gouv.fr/datasets/troncons-de-cours-deau-vigicrues-simplifies-avec-niveau-de-vigilance-crues-2) dit que le flux suit les bulletins de vigilance, deux fois par jour (10 h et 16 h) hors crue et plus souvent pendant (le rythme des bulletins supplémentaires est **non vérifié**). Le serveur envoie `Cache-Control: max-age=120` mais ni `ETag` ni `Last-Modified` : **aucune requête conditionnelle** sur le flux ; mesuré le 20/10/2026, il n'est pas compressé (`gzip, deflate, br` sont ignorés), une requête `Range` reçoit tout le corps et aucun filtre n'est pris en compte. Chaque lecture coûte les 2,2 Mo, donc les lectures sont réduites aux publications, en utilisant les validateurs de l'image de la carte nationale que la même publication régénère (`/ftp/img_france.png`, un `HEAD` d'environ 330 octets ; voir [`SOURCES.md`](../SOURCES.md) (en anglais) pour ce qui est vérifié ou non). |

| **Registre des services du Centre d'information sur les phénomènes météorologiques violents de l'OMM** (`wmo_swic_registry`), `severeweather.wmo.int/v2/json/sources.json` ([le centre](https://severeweather.wmo.int)) | La liste des services nationaux qui publient des vigilances CAP : identifiant, pays, nom, adresses des flux. 140 enregistrements le 20/10/2026 (156 KB). Sert à savoir quels pays peuvent être servis, et non de filtre (tous sont `operating` et `official`). | Un jour, avec `If-Modified-Since`. Le registre a changé pour la dernière fois le 18/03/2024. Un instantané est fourni ; si l'OMM ne répond pas, il est redemandé dans une heure. |
| **Les services du registre** (`wmo_swic`), les flux de `capAlertFeed` et le document CAP de chaque élément | Voir « Les services du registre de l'OMM » plus bas. | 5 minutes au plus par service, plus longtemps pour un flux qui ne peut pas être demandé de façon conditionnelle. |

### Quels flux sont demandés

Un flux n'est demandé **que pour un pays nécessaire** ; il existe 39 flux MeteoAlarm, et une requête de client ne les demande jamais tous. **Une source répond pour un pays** (les raisons : [ADR 0003](decisions/0003-national-source-preferred-rivers-are-lines.md) (en anglais)) :

| Pays | Demandé | Jamais demandé |
| --- | --- | --- |
| Allemagne | DWD | Le flux allemand de MeteoAlarm, sauf si le DWD n'a pas répondu (il prend alors le relais, et la réponse le dit) |
| Canada | ECCC | |
| Nouvelle-Zélande | MetService | |
| France | MeteoAlarm, et Vigicrues | |
| les 38 autres pays de MeteoAlarm | MeteoAlarm | |
| les États-Unis | rien de propre (la réponse du NWS pour les dangers) | |
| Espagne | le flux propre de l'AEMET, par le registre | Le flux espagnol de MeteoAlarm, sauf si l'AEMET n'a pas répondu (il prend alors le relais, et la réponse le dit) |
| tout autre pays ayant un service vérifié du registre (Algérie, Argentine, Barbade, Jamaïque, Mexique, Philippines) | ce service | |
| tout autre pays ayant un service du registre, avec `VIGIE_WMO_SOURCES=all` seulement | ce service | |

- Le pays d'une position est trouvé **hors ligne** (frontières fournies dans `app/data/`, voir [`SOURCES.md`](../SOURCES.md) (en anglais)), sans interroger aucun service.
  Chaque pays a une frontière, y compris ceux pour lesquels l'instance ne lit rien : une position là-bas reçoit en réponse le pays et la raison pour laquelle rien n'est lu
  (`uncovered`, `note` ; un `reason_code` stable et une phrase, tirés du tableau « Countries with no source » de [`SOURCES.md`](../SOURCES.md) (en anglais)), et non un simple « rien ».
- Une requête pour une position demande le flux de son pays (deux près d'une frontière) ; une requête par `country=` demande celui-là.
- Le planificateur (`VIGIE_SCHEDULER=1`) garde frais, à chaque cycle de 90 s, les flux : des pays des zones surveillées, des positions que les clients suivent sur le WebSocket, et des 8 pays demandés dans la dernière heure. Un flux plus vieux que ses 180 s est redemandé au cycle suivant, soit toutes les 270 s : **320 requêtes par jour** et par flux.
- Un document CAP n'est demandé que pour une vigilance qu'une réponse renvoie, une fois, et au plus 40 nouveaux par requête (les vigilances les plus fortes d'abord) ; le reste vient avec la requête suivante. Le planificateur n'en demande aucun tant qu'une vigilance ne change pas pour une position suivie.

Mesuré par `tests/test_vigilance_sobriety.py` (des fournisseurs simulés servant les flux enregistrés le 20/10/2026 ; lancez-le avec `pytest -s`) :

| Scénario | Requêtes MeteoAlarm |
| --- | ---: |
| Un jour de planificateur sur les 5 zones par défaut (Paris : France ; Reykjavik : Islande ; Tokyo et Pointe-à-Pitre : aucune source ; San Francisco : la réponse du NWS pour les dangers) | **640** requêtes de flux (320 France + 320 Islande), 0 document CAP |
| 500 clients sur 50 positions de quatre pays qui demandent toutes les 30 minutes pendant 6 heures (6 000 réponses) | **320** requêtes de flux (80 pour chacun des quatre pays en 6 heures, soit 320 par jour chacun), 4 documents CAP |
| Le jour simulé de 1 000 clients de `tests/test_call_sobriety.py`, avec les vigilances activées | **640** requêtes de flux, et NOAA NWS toujours **705** (autant que sans les vigilances : la seconde lecture de la réponse ne coûte aucune requête) |

Les sources nationales, mesurées de la même façon par `tests/test_national_sobriety.py` (les réponses enregistrées le 20/10/2026, un jour simulé, le cycle de 90 s du planificateur) :

| Scénario | Requêtes par jour |
| --- | ---: |
| Les 5 zones par défaut : DWD, ECCC, MetService | **0** chacun (aucune zone dans ces pays) |
| Les 5 zones par défaut : Vigicrues (Paris est en France), un jour simulé avec les deux publications de 07:55 et 13:55 UTC | **4 lectures du flux et 240 coups d'œil à l'image** tant qu'un tronçon est orange (un coup d'œil toutes les 6 minutes : 5 minutes de cache regardées toutes les 90 s), **4 et 88** un jour calme (un coup d'œil toutes les 16,5 minutes) ; les lectures sont le démarrage, les deux publications et une lecture de sécurité après 12 heures. Le flux pèse 2 245 691 octets, un coup d'œil 330 : **9,1 Mo** et **9,0 Mo** par jour. Une fois lancé, un jour fait **3 lectures et 6,8 Mo**. Avant : 138 lectures (310 Mo) et 46 (103 Mo), le flux étant demandé toutes les 10,5 ou 31,5 minutes |
| Une zone, un point suivi ou un client en **Allemagne** | **480** au DWD, dont 479 en `304` sans corps (la première réponse pèse 16 KB), et **0** à MeteoAlarm pour l'Allemagne (320 par jour avant ce travail) |
| Une zone au **Canada** | **240** à GeoMet, 31 KB chacune avec gzip (environ 7,5 Mo par jour) |
| Une zone en **Nouvelle-Zélande** | **240** à MetService, dont 239 en `304` |
| Pareil, avec 1 000 lectures des vigilances réparties sur la journée (une toutes les 86 s), ou 10 000 (une toutes les 9 s) | DWD 520 / 667, ECCC 249 / 278, MetService 247 / 278, Vigicrues 249 / 282 (coups d'œil à une image de 330 octets, le flux n'étant lu que sur ses publications) : **jamais plus d'une requête par durée de cache** (720, 288, 288 et 288 par jour), quel que soit le nombre de lecteurs |

Pour les 5 zones par défaut, les nouvelles sources n'ajoutent que le flux de Vigicrues ; un client en Allemagne coûte au DWD à la place du flux allemand de MeteoAlarm.

**Un tronçon de rivière est une ligne.** Une position est associée à un tronçon quand elle se trouve à moins de `river_radius_km` de la ligne du cours d'eau, et la distance est renvoyée (`distance_km`). 5 km par défaut, 50 au plus. Les raisons de 5 km : les lignes du cours d'eau sont simplifiées, la plaine inondable d'un grand fleuve fait plusieurs kilomètres de large, et la vigilance est un avertissement, pas une carte d'inondation de la position ; le client voit la distance et peut en demander moins. La distance est calculée sur un plan où les longitudes sont mises à l'échelle par le cosinus de la latitude (juste à l'échelle de quelques dizaines de kilomètres).

**Les doublons.** Deux règles évitent de dire deux fois le même événement :

1. *Une source nationale est préférée à la copie de MeteoAlarm* (Allemagne : DWD). Le flux allemand de MeteoAlarm est une copie des vigilances du DWD, en codes `EMMA_ID` sans polygone ; le DWD donne les mêmes vigilances avec leurs polygones et huit langues. MeteoAlarm n'est utilisé pour l'Allemagne que si le DWD ne répond pas, et il est alors signalé comme un relais (`coverage[].note`) ; ses copies figurent dans la réponse, pas dans les envois.
2. *France : une vigilance « inondation » de MeteoAlarm est écartée quand un tronçon Vigicrues de la même réponse traverse son département au même niveau ou à un niveau supérieur.* Le « Flooding » (type 12) de MeteoAlarm est la couleur « inondation » de Météo-France par département, dont les données du 20/10/2026 montrent qu'elle suit les couleurs de Vigicrues : tous les départements encore en vigilance avaient un tronçon au même niveau ou à un niveau supérieur. Si aucun tronçon n'est dans la réponse (aucun dans le rayon, ou Vigicrues ne répond pas), ou seulement un plus bas, la vigilance du département reste. « Rain-flood » (type 13) est une autre vigilance et reste toujours. Que MeteoAlarm tire sa couleur d'inondation de Vigicrues est **déduit** des données, et non lu dans un document actuel.

**L'archive.** Chaque vigilance qu'une source liste quand l'API la lit est archivée (`GET /v1/vigilances/archive`, `app/services/vigilance_archive.py`). L'archive lit ce que les sources ont déjà donné et les documents CAP que l'API détient déjà : elle n'envoie **aucune requête** à aucun fournisseur, et une vigilance MeteoAlarm dont aucune réponse n'a demandé le document est archivée sans ses mots. `tests/test_vigilance_archive.py` rejoue un jour du planificateur sur les cinq zones par défaut avec et sans l'archive : les mêmes requêtes.

### Les services du registre de l'OMM

Le registre du Centre d'information sur les phénomènes météorologiques violents de l'OMM liste les services nationaux qui publient des vigilances CAP (140 le
20/10/2026 dans 135 pays). Un pays qui a une source propre la garde (la règle de l'ADR 0003) ; un service du registre
répond pour un pays qui n'en a pas. Les décisions et leurs preuves : [ADR 0006](decisions/0006-wmo-registry-services.md) (en anglais) ; les
conditions de chaque service : [`SOURCES.md`](../SOURCES.md) (en anglais). **Les services qu'une instance lit** sont réglés par `VIGIE_WMO_SOURCES` :

| Réglage | Services lus | Pays (au 20/10/2026) |
| --- | --- | --- |
| `verified` (le défaut) | les 7 dont les conditions de réutilisation ont été lues et l'autorisent | 7 : Algérie, Argentine, Barbade, Jamaïque, Mexique, Philippines et Espagne (AEMET à la place de MeteoAlarm) |
| `all` | les 95 qui ne sont ni exclus ni masqués par un collecteur | 94 |
| `off` | aucun | aucun |

Sur les 140 enregistrements, 43 concernent des pays qui ont déjà un collecteur (les pays de MeteoAlarm, les États-Unis, l'Allemagne,
le Canada, la Nouvelle-Zélande), et 2 ne sont jamais lus (Hong Kong, Chine). `GET /v1/vigilances/countries` liste ce que l'instance sert
avec son réglage.

**Comment un service est lu.**

1. Ses flux : les adresses de `capAlertFeed` (205 pour les 140 services ; 51 services en ont plusieurs, une par langue). RSS ou Atom ;
   un élément n'est lu que s'il a moins de 14 jours, ou si l'index dit qu'il est encore en vigueur. Les liens ne sont suivis que sur le
   site propre du flux (sur un seau S3, sur son propre hôte), jamais vers une adresse IP ou `localhost`.
2. Pour un service sur un hôte national, la copie du flux par l'OMM elle-même (`severeweather.wmo.int/v2/cap-alerts/<id>/rss.xml`), pour ajouter ce que
   le flux n'a pas. Le 20/10/2026, seule 1 adresse sur 260 de ce genre a répondu (les 259 autres : HTTP 404), donc un échec est mémorisé un
   jour et trois échecs de suite suspendent la copie pendant une heure. Un service dont le flux est dans le seau de l'OMM n'est pas demandé deux fois.
3. Les deux sont fusionnés par `sender` et `identifier` CAP. Un `Update` ou un `Cancel` retire les alertes que ses `references` nomment
   (l'Argentine en enchaîne des dizaines). Chaque document CAP est lu **une fois**, quel que soit le flux qui le liste, et 60 nouveaux au plus par lecture d'un
   service (le reste à la suivante). Le XML est analysé sans DTD ni entité.
4. Une alerte CAP dont le statut n'est pas `Actual`, dont la portée n'est pas `Public`, dont l'urgence est `Past` ou la certitude `Unlikely` n'est pas une vigilance.
   Les alertes du même événement en deux langues sous deux identifiants (Russie, Kazakhstan) forment une seule vigilance avec deux textes.

**Placer une vigilance.** Un polygone (paires `lat,lon`, avec n'importe quel espace) est utilisé tel quel ; un cercle est dessiné comme un
polygone de 48 points (coupé à la ligne de changement de date, aucun près d'un pôle) ; les codes seuls (les codes SAME des Philippines, les codes de district de l'Inde, l'
ISO 3166-2 de la Thaïlande) sont gardés comme `geocodes` et la vigilance est **comptée dans `warnings_not_matchable`**, jamais placée. L'identifiant
et les geocodes sont ceux de l'émetteur, inchangés, dans `/v1/vigilances.geojson` comme dans le JSON.

**Les trois champs dérivés** (dans `derived` ; un mot absent de tout tableau donne `null`) :

| Champ | À partir de | Tableau |
| --- | --- | --- |
| `status` | `msgType` | `Alert` donne `new`, `Update` donne `update`, `Cancel` donne `cancel` |
| `level` | une couleur que l'émetteur écrit dans son propre paramètre (`awareness_level`, `AEMET-Meteoalerta nivel`, `nivel` : exactement un mot de couleur), sinon la `severity` CAP | green / verde, yellow / amarillo / amarilla, orange / naranja, red / rojo / roja donnent `GREEN`, `YELLOW`, `ORANGE`, `RED`. Gravité : `Moderate` `YELLOW`, `Severe` `ORANGE`, `Extreme` `RED` ; **`Minor` et `Unknown` donnent `null`** (les services ne s'accordent pas sur ce qu'est une alerte mineure : le DWD la dit jaune, le NWS verte, le signal 1 des Philippines est « Minor ») |
| `phenomenon` | les mots de `event`, dans toutes les langues de l'alerte (elles doivent concorder), accents et casse ignorés, un mot-clé correspond au début d'un mot, la première règle dans cet ordre l'emporte | `avalanche` ; `wind` (cyclone tropical, ouragan, typhon, tornade...) ; `coastal` (onde de tempête, tsunami, houle, mer forte, marine...) ; `fire` ; `flood` ; `other` (tempête de sable) ; `snow-ice` ; `thunderstorm` ; `cold` ; `heat` ; `fog` ; `rain` ; `wind` (vent, coup de vent, rafale) ; `other` (sécheresse, poussière). Anglais, espagnol, portugais et français seulement ; les listes complètes sont `PHENOMENON_RULES` dans `app/collectors/swic_cap.py`. Un événement dans aucune langue, ou dans deux langues en désaccord, donne `null` |

Les mots propres de l'émetteur (`event`, `texts` dans chaque langue, `level_original`, `phenomenon_original`) sont transmis sans changement.

**Couverture.** Chaque service est sa propre ligne de `coverage[]`, avec `source: swic` et son `source_id` : `ok`, `stale` (la dernière bonne réponse
est servie, marquée comme telle) ou `unavailable` (rien n'a jamais été lu ; jamais lu comme « rien en vigueur »), avec une note quand une partie seulement de ses
flux a répondu, quand ses vigilances venaient de la seule copie de l'OMM, ou quand des documents ont été laissés pour la lecture suivante. Un service
`unavailable` est muet pour l'envoi : il ne met fin à rien. Les copies espagnoles de MeteoAlarm n'apparaissent que si l'AEMET est `unavailable`.

**Le rythme d'un service**, et pourquoi :

| Règle | Valeur | Pourquoi |
| --- | --- | --- |
| Cache | 5 minutes (`SOURCE_TTL_S`) ; avec le cycle de 90 s du planificateur, un service est demandé toutes les 6 minutes, **240 fois par jour** | Sur 149 flux dont les en-têtes ont été demandés le 20/10/2026, 17 envoyaient un `Cache-Control` et 10 un `Expires`. La durée annoncée la plus courte était de 60 s (Espagne, Koweït, Singapour, Thaïlande, Uruguay ; Argentine 60 à 180 s) : 5 minutes, c'est cinq fois cela, et aucun flux n'en demandait plus. Les autres n'annonçaient rien, `no-store`, ou un défaut du serveur (Mexique : un an) |
| Requêtes conditionnelles | `If-None-Match` / `If-Modified-Since` quand la dernière réponse a donné un validateur | 138 des 150 flux qui ont répondu le 20/10/2026 en donnaient un. Un `304` pèse quelques centaines d'octets (Algérie et Espagne : 237 sur 240) |
| Un flux sans validateur | 5 minutes par 64 KiB (arrondi au supérieur) de son poids sur le réseau, 30 minutes au plus | Il est téléchargé en entier à chaque fois : le flux de Trinité-et-Tobago pèse 641 KB de XML (67 KB envoyés), donc toutes les 10 minutes |
| Plafonds de taille | un index 2 Mo et 1 500 éléments, un document CAP 1 Mo ; une page d'erreur n'est pas lue | Le flux de la Chine (jamais lu) liste 1 000 éléments, 1 Mo, et chaque document pèse 89 KiB |
| Un service qui échoue | le troisième échec de suite attend 60 s, puis deux fois plus longtemps jusqu'à une heure ; un HTTP 4xx attend une heure | Un mauvais flux ne doit pas fermer les autres : chaque service a son propre disjoncteur |
| L'ensemble | un plafond de 50 000 requêtes par jour (`wmo_swic`, le nôtre : aucun service n'en publie) | Pour qu'une boucle ne puisse pas matraquer une centaine de serveurs ; l'usage réel est très en dessous |

**Ce que cela coûte** (`tests/test_swic_sobriety.py`, à lancer avec `pytest -s` : un jour simulé du planificateur face au registre
et aux flux tels que mesurés le 20/10/2026, `tests/fixtures/swic/profile.json` ; rien ne touche le réseau). Un point suivi dans
chaque pays, le pire cas qu'une instance personnelle puisse demander à cette partie ; le nombre de clients n'ajoute rien :

| Scénario | Requêtes par jour | Octets par jour |
| --- | ---: | ---: |
| `VIGIE_WMO_SOURCES=verified` (le défaut) : 7 services dans 7 pays | **2 010** (flux 1 680, documents 322, copie de l'OMM 7, registre 1) | **10,6 Mo** (Philippines 5,2, Mexique 3,4, Argentine 0,8, les quatre autres 1,1 ensemble) |
| `all` : 95 services dans 94 pays, un point dans chacun | **36 924** (flux 35 073, documents 1 824, copie de l'OMM 26, registre 1) | **51,1 Mo** (Kazakhstan 12,6, Trinité-et-Tobago 9,4, Philippines 5,2, Mexique 3,4, Thaïlande 2,7, Russie 1,9...) |
| Le jour simulé de 1 000 clients (`python -m tests.simulation`) | le registre une fois (**1**) ; aucun service n'est demandé sans un point suivi ou une zone surveillée dans son pays | 21 kB |

Les Philippines et le Mexique sont lourds parce que leurs flux ne donnent aucun validateur ; un validateur les ramènerait à quelques centaines d'octets par
requête. Rien n'est envoyé à personne : les services sont interrogés en lecture seule, avec le `User-Agent` de l'API.

### Niveaux, phénomènes et statut : les tableaux

L'API dérive trois champs ; ils figurent dans `derived` sur chaque vigilance et les mots propres de la source restent à côté. Un mot qui n'est dans aucun tableau donne `null` : il n'est jamais deviné. `tools/check_live_feeds.py` échoue (chaque semaine) quand un flux de la France porte un mot absent d'un tableau.

**Niveau** (`level`, à partir de `level_original`).

| Mot MeteoAlarm (profil CAP v2.0, `awareness_level`) | Mot du NWS (`severity` CAP) | `level` |
| --- | --- | --- |
| Green (1, Minor) : non publié dans les flux, mais peut venir dans une mise à jour qui met fin à une vigilance | Minor | `GREEN` |
| Yellow (2, Moderate) | Moderate | `YELLOW` |
| Orange (3, Severe) | Severe | `ORANGE` |
| Red (4, Extreme) | Extreme | `RED` |
| tout autre mot | Unknown ou tout autre mot | `null` |

Les services nationaux, pour le même champ :

| Source et mot | `level` |
| --- | --- |
| **DWD**, `severity` CAP (profil 2.1.14, 2.2.2.6) : Minor (une *Wetterwarnung*) | `YELLOW` (**pas** `GREEN` comme pour le NWS : une vigilance Minor du DWD est une vigilance jaune) |
| DWD : Moderate (*markante Wetterwarnung*) | `ORANGE` |
| DWD : Severe (*Unwetterwarnung*) | `RED` |
| DWD : Extreme (*extreme Unwetterwarnung*, violet dans l'échelle du DWD) | `RED` (notre échelle s'arrête au rouge ; le mot `Extreme` reste dans `level_original`) |
| **ECCC**, `risk_colour_en` : yellow, orange, red | `YELLOW`, `ORANGE`, `RED` (aucune autre couleur n'est dans le tableau : un bulletin d'information n'en a pas, et reçoit `null` ; seul le jaune a été vu le 20/10/2026) |
| **MetService**, le paramètre `ColourCode` (toujours présent, guide 3.2.14.2) : Yellow / Orange / Red | `YELLOW` (les Watches et le Severe Thunderstorm Watch), `ORANGE` (les Orange Warnings et le Road Snowfall Warning), `RED` (les Red Warnings et le Severe Thunderstorm Warning). Toute autre valeur, ou une couleur que le titre contredit, donne `null` |
| MetService, sans `ColourCode` : les mots du titre (le guide en liste douze) | le mot de couleur (« Heavy Rain Warning - Orange ») s'il est le seul ; « Severe Thunderstorm Warning » `RED` ; « Road Snowfall Warning » `ORANGE` ; un « Watch » `YELLOW` ; tout le reste `null`. La `severity` CAP n'est jamais utilisée : un Severe Thunderstorm Watch est `Moderate` et jaune |
| **Vigicrues**, `NivInfViCr` : 1 / 2 / 3 / 4 | vert (jamais renvoyé : un tronçon vert n'est pas une vigilance) / `YELLOW` / `ORANGE` / `RED` (les couleurs des bulletins locaux officiels, comparées le 20/10/2026) |

**Phénomène** (`phenomenon`, à partir de `phenomenon_original`).

| `phenomenon` | Type MeteoAlarm (profil CAP v2.0, `awareness_type`) | Événement du NWS (la première règle dont tous les mots sont dans le nom de l'événement, dans cet ordre) |
| --- | --- | --- |
| `wind` | Wind (1) | tornado, hurricane, typhoon, tropical storm, high wind, extreme wind, wind, gale, storm warning |
| `rain` | Rain (10) | rain |
| `thunderstorm` | Thunderstorm (3) | thunderstorm |
| `snow-ice` | Snow-ice (2) | blizzard, winter storm, winter weather, ice storm, snow, freezing rain, sleet |
| `heat` | High-temperature (5) | heat |
| `cold` | Low-temperature (6) | wind chill, extreme cold, freeze, frost |
| `flood` | Flooding (12), Rain-flood (13) | flood (un « flash flood » est une inondation) |
| `avalanche` | Avalanches (9) | avalanche |
| `coastal` | CoastalEvent (7), Marine-Hazard (14) | storm surge, coastal flood, lakeshore flood, tsunami, high surf, rip current, beach hazards |
| `fire` | Forest-fire (8) | red flag, fire weather, fire |
| `fog` | Fog (4) | freezing fog, fog |
| `other` | Drought (15) | un événement qu'aucune règle ne couvre (une tempête de poussière, un avis pour petites embarcations...) |
| `null` | un type qui n'est pas dans le profil | aucun nom d'événement |

Une « rain-flood » (inondation pluviale) est rangée avec les inondations et un « marine hazard » avec les événements côtiers : ces deux choix sont les nôtres, le profil ne regroupe pas les types. Le mot MeteoAlarm est celui du titre de l'entrée ; les éléments CAP donnent le même niveau et le même type en `parameter`s.

Les services nationaux, pour le même champ (un mot qu'aucune règle ne couvre donne `other`, jamais une supposition ; `null` quand la source ne donne ni nom ni numéro) :

| `phenomenon` | **DWD**, `eventCode` `II` (profil 2.1.14, section 3.1 ; le profil dit que l'encodage peut changer) | **ECCC**, `alert_name_en` (la première règle dont tous les mots sont dans le nom, dans cet ordre) | **MetService** (le mot de `<event>` ; les mots du titre seulement pour un mot que le guide ne liste pas) | **Vigicrues** |
| --- | --- | --- | --- | --- |
| `wind` | 11-16 (côte, mer), 51-58 (rafales, vent fort, tempête) | tornado, hurricane, tropical storm, wind | `wind` (aussi une tornade, dans le titre) | |
| `thunderstorm` | 31, 33, 34, 36, 38, 40-42, 44-46, 48, 49, 90-93, 95, 96 (orages, certains avec rafales, pluie ou grêle) | thunderstorm | `thunderstorm` (le Severe Thunderstorm Watch et Warning) | |
| `rain` | 61-66 | rainfall, rain | `rain` | |
| `snow-ice` | 70-76, 84-87 (neige, congères, verglas) | blizzard, blowing snow, snow squall, snowfall, winter storm, freezing rain, freezing drizzle, flash freeze, snow | `snow` (aussi le Road Snowfall Warning) | |
| `cold` | 22, 82, 83 (gel) | arctic outflow, wind chill, extreme cold, frost | | |
| `heat` | 247, 248 | heat | | |
| `fog` | 59 | fog | | |
| `flood` | | flood | | chaque tronçon |
| `coastal` | | storm surge, tsunami | | |
| `other` | 79, 88, 89, 246 | tout autre nom | `localStorm` (un événement violent local qui n'est pas un orage), tout autre mot | |
| `null` | un numéro non listé | aucun nom | aucun mot | |

Les numéros du DWD sont ceux du tableau des événements du profil ; les règles d'ECCC viennent des noms vus le 20/10/2026 (cinq sortes en vigueur) et ne sont **pas vérifiées** contre une liste complète de noms (ECCC n'en publie aucune qui ait été trouvée). Celles de MetService viennent de son propre guide de l'utilisateur (les cinq mots de `<event>`, les douze titres, le tableau `ColourCode` : sections 3.2.2, 3.2.10 et 3.2.14.2), et **aucun élément réel du flux n'a été lu en regard**.

**Statut** (`status`, à partir de `message_type`, le `msgType` CAP ; aussi le DWD et MetService) : `Alert` donne `new`, `Update` donne `update`, `Cancel` donne `cancel` (le flux de MetService ne contient aucune alerte annulée, dit son guide : la correspondance est là au cas où on en servirait un jour). ECCC (GeoMet n'a pas de `msgType`) : `status_en` `issued` donne `new` et `continued` donne `update` (tout autre mot donne `null`) ; `ended`, le troisième mot vu le 20/10/2026, est une alerte terminée mais encore listée pendant environ une heure : elle est ignorée, non renvoyée. Vigicrues n'en a pas. Une vigilance annulée, et une vigilance dont la fin (la plus tardive de `ends_utc` et `expires_utc`) est passée, n'est pas renvoyée : les flux continuent de lister des vigilances expirées (les quatre crues orange du flux français du 20/10/2026 avaient pris fin 12 heures avant sa lecture).

## Feux actifs (NASA FIRMS)

Les détections des instruments VIIRS de NOAA-20 et NOAA-21 (pixels de 375 m, le produit en temps quasi réel) sont lues dans les **fichiers
statiques** de FIRMS, `firms.modaps.eosdis.nasa.gov/data/active_fire/{folder}/csv/{prefix}_Global_{24h|48h}.csv`, qui n'ont **besoin d'aucune clé**, et
servies par `GET /v1/fires`, `GET /v1/fires/grid` et le bloc `fires_nearby` de `GET /v1/point`. Elles ne sont pas dans
`GET /v1/geojson/hazards`. La source est activée par défaut et désactivée par `VIGIE_ENABLE_FIRMS=0` (les routes répondent alors 404 et
`GET /v1/health` liste la source dans `disabled_sources`). Une clé gratuite (`VIGIE_FIRMS_MAP_KEY`) est facultative : elle permet seulement de lire une source dont le fichier
n'a pas pu être lu par l'API de zone à la place (voir « La clé »). Les décisions : [ADR 0007](decisions/0007-active-fires-from-nasa-firms.md) (en anglais).
Licence, crédit et ce qui n'est pas vérifié : [`SOURCES.md`](../SOURCES.md) (en anglais).

**Ce qui est lu.** Un fichier par source : le monde, sur les dernières 24 ou 48 heures (`VIGIE_FIRMS_WINDOW_HOURS`, 48 par défaut ; c'est aussi jusqu'où
`hours` peut remonter sur cette instance, et en demander plus donne un 422 qui le dit). L'instance vérifie chaque fichier à chaque rafraîchissement (60 minutes
par défaut, `VIGIE_FIRMS_REFRESH_MINUTES`) et télécharge ce qui a changé. Une détection est un pixel de satellite qui ressemble à un feu : ce n'est pas une
alerte, et l'absence de détection n'est pas l'absence de feu. Les fichiers statiques ne contiennent que la version en temps quasi réel (`2.0NRT`) : les détections en
temps ultra-réel des États-Unis et du Canada, que l'API de zone renvoie en quelques minutes, **n'y sont pas** (une perte pour ces deux pays
par rapport à la première version de cette source). Suomi NPP (les livraisons cessent le 02/11/2026) et MODIS (une autre disposition, 1 km) ne sont pas lus.

**Ce qu'est un fichier statique** (mesuré le 20/10/2026 et de nouveau le 23/10/2026, depuis le PC de développement et, le 20, depuis une seconde machine du
même réseau) :

| Propriété | Ce que fait FIRMS |
| --- | --- |
| Validateurs | `ETag` (le MD5 de tout le contenu, égal à l'en-tête `x-amz-meta-md5`), `Last-Modified`, `Content-Length`, `Accept-Ranges: bytes` |
| Requêtes conditionnelles | `If-None-Match` et `If-Modified-Since` reçoivent **`200` et tout le fichier**, jamais `304` (vérifié les deux jours) : un client ne peut pas demander « est-ce que cela a changé ? » avec eux, il lit les en-têtes d'un `GET` ordinaire |
| Compression | aucune, même avec `Accept-Encoding: gzip` |
| `Range` | respecté (`206`) ; une plage qui commence à la fin du fichier donne un `416`. `If-Range` est **ignoré** : un validateur qui n'est pas celui du fichier recevait quand même un `206` (23/10/2026), donc la vérification du contenu est la nôtre |
| Rythme | chaque fichier est réécrit une fois par heure : NOAA-20 vers :40, NOAA-21 vers :43 (UTC), les fichiers 24 h et 48 h d'une source à 2 secondes d'écart. Vu sur 4 à 5 écritures consécutives chacun, le 20/10/2026 de 19:43 à 23:43 UTC |
| Croissance | au sein d'un jour UTC, un fichier ne fait que grossir : le nouveau fichier est l'ancien plus les lignes ajoutées (le fichier de NOAA-20 écrit à 20:40 était celui de 19:40 plus 257 185 octets, octet pour octet), de 0,04 à 0,6 Mo par écriture |
| Fenêtre | le fichier « 24 h » contient hier et le jour en cours (jours UTC), le fichier « 48 h » les deux jours précédents et le jour en cours : à 17:40 UTC le 23, les fichiers 24 h commençaient le 22 (00:30 et 00:01) et les fichiers 48 h le 21 (00:01 et 00:13). Ce qui se passe à minuit n'a **pas été observé** |

| Fichier | Taille | Pris à |
| --- | ---: | --- |
| NOAA-21, 24 h | 8 541 352 octets | 20/10/2026 19:43 UTC |
| NOAA-21, 24 h | 9 543 118 octets | 20/10/2026 23:43 UTC |
| NOAA-20, 24 h | 10 107 672 à 10 409 664 octets | 20/10/2026 20:40 à 23:40 UTC |
| NOAA-21, 48 h | 12 495 866 à 13 497 632 octets | 20/10/2026 19:43 à 23:43 UTC |
| NOAA-20, 48 h | 14 353 778 à 14 655 770 octets | 20/10/2026 20:40 à 23:40 UTC |
| NOAA-20, 24 h et 48 h | 10 862 421 et 16 394 940 octets | 23/10/2026 17:40 UTC |
| NOAA-21, 24 h et 48 h | 10 941 334 et 16 687 574 octets | 23/10/2026 17:44 UTC |

Les colonnes ne sont pas celles de l'API de zone : pas d'`instrument`, un autre ordre, `confidence` en mots (`low`, `nominal`, `high`), `acq_time` avec un
zéro initial, `daynight` en `D` ou `N` ; le collecteur lit les deux.

**Comment un rafraîchissement les lit.** Chaque source est traitée à part, et les deux en même temps :

1. Un `GET` est envoyé. Si l'`ETag` est celui qu'on détient, la connexion est fermée avant le corps : le fichier n'a pas changé, et le coût est une
   requête et ses en-têtes (environ 770 octets).
2. S'il a changé et que le fichier est celui qu'on détient plus des lignes ajoutées, **seuls les octets ajoutés sont lus** (`Range` à partir de la taille détenue, avec `If-Range`) : ce qu'on détient
   plus ce qui est arrivé doit être le fichier dont l'`ETag` a été annoncé (son MD5), sinon le fichier entier est lu. Un mauvais fichier n'est jamais assemblé. C'est la
   vérification de l'`ETag` qui protège, puisque le serveur ignore `If-Range`.
3. Sinon (la première lecture, le plus vieux jour qui est parti à minuit, un fichier réécrit, un serveur qui ne respecte pas `Range`) le fichier est lu
   en entier, une fois.

Le fichier est analysé dans un thread ; les lignes sont gardées sous forme de colonnes typées triées par latitude, et les octets du dernier fichier de chaque source sont gardés
aussi (c'est contre eux qu'une lecture ajoutée est vérifiée).

**Quand FIRMS cale.** Cela arrive, n'importe quel jour, aux fichiers statiques autant qu'à l'API de zone : sur 160 requêtes `HEAD` envoyées depuis le PC de développement vers
les quatre fichiers, une série toutes les 5 minutes de 20:27 à 00:10 UTC (20/10/2026), 22 (14 %) n'ont reçu aucune réponse en 40 secondes, 11 d'entre elles dans les
28 premières ; les autres ont répondu en 2,9 s à la médiane et 34,5 s au pire. Ce que fait le collecteur :

- une lecture prend fin quand **aucun octet n'arrive pendant 25 s** (`READ_TIMEOUT_S`) ou après **90 s en tout** (`TOTAL_DEADLINE_S`), et la source qui a calé est
  déclarée en échec ;
- un téléchargement interrompu au milieu est **gardé** (15 minutes au plus) et poursuivi avec `Range`, et non recommencé ;
- une source qui a échoué est redemandée après **1, 2, 5, puis toutes les 10 minutes**, **elle seule** : l'autre n'est ni retardée ni relue ;
  rien n'est demandé du tout tant que chaque source qui n'est pas fraîche est en attente, si bien qu'un visiteur ne coûte jamais une requête à FIRMS pendant ce temps ;
- la dernière bonne lecture d'une source est **gardée et servie**, et `stale` est vrai dans les métadonnées tant que la dernière tentative a échoué, et aussi quand une
  source n'a pas été confirmée depuis plus longtemps que sa durée de vie plus `TOTAL_DEADLINE_S` (les lectures sont rafraîchies par les requêtes, non par une minuterie : la
  première requête après des heures sans requête reçoit l'ancienne lecture, signalée, et lance le rafraîchissement) ; une requête n'attend jamais
  FIRMS une fois que quelque chose a été lu (seule la première le fait, 90 secondes au plus) ;
- `metadata.sources[]` dit, pour chaque source, quand elle a été confirmée à jour pour la dernière fois (`read_utc`, `null` tant qu'elle n'a jamais été lue), `ok`, comment (`via` :
  `static` ou `area`) et quand le fichier a été écrit (`published_utc`, les détections sont antérieures) ; `GET /v1/providers` donne l'
  erreur de la dernière lecture échouée, la clé n'y figurant jamais.

Un corps plus court que le `Content-Length` annoncé est une erreur (et est poursuivi, voir plus haut), une réponse qui n'est pas un CSV de FIRMS (une page HTML, un CSV
sans colonne de position ou d'heure, plus de 16 dates distinctes) est refusée plutôt que prise pour « aucun feu », et une ligne sans position ou
heure lisible est ignorée et comptée (`skipped_rows`). Le disjoncteur générique des collecteurs n'est pas utilisé pour FIRMS : son rythme
(trois échecs, dix minutes) aurait pris le pas sur l'attente progressive de la source qui a échoué.

**Ce que cela coûte par jour** (`tests/test_fires_sobriety.py` : un jour simulé de 1 000 clients sur 50 points, les fichiers écrits chaque heure et grossissant par
lignes ajoutées, leurs tailles étant celles du 20/10/2026 ; les vrais fichiers du 23/10/2026 pèsent environ un cinquième de plus, donc les chiffres en octets ci-dessous grossissent d'autant ; non simulé) :

| Jour | Requêtes | Transactions d'une clé | Octets |
| --- | ---: | ---: | ---: |
| Personne ne demande | 0 | 0 | 0 |
| 1 000 clients (ou 100 : pareil), rafraîchissement de 60 minutes, fichiers de 48 heures | 86 (dont 38 pour les seuls octets ajoutés) | 0 | 55,5 Mo |
| Pareil avec les fichiers de 24 heures | 89 | 0 | 36,2 Mo |
| Pareil avec un rafraîchissement de 30 minutes | 134 | 0 | 55,5 Mo |
| Pareil avec un serveur qui répond à chaque plage par le fichier entier | non compté | 0 | 508,8 Mo |
| FIRMS en panne toute la journée (503) | 284 (un `HEAD` chacune) | 0 | aucun |

La première version (un jour mondial de l'API de zone par source, lu chaque heure, 36 transactions de la clé chacune) coûtait **60 lectures, 2 160
transactions et environ 170 Mo par jour** (289 Mo au plus). Celle-ci n'a besoin ni de clé ni de transaction. La façon dont les octets se composent est dans le test : la
première lecture de chaque fichier, le fichier lu en entier une fois après minuit (le plus vieux jour le quitte), et ce qui est ajouté entre-temps ; vérifier un fichier
qui n'a pas changé coûte ses en-têtes. Un rafraîchissement toutes les 30 minutes coûte des requêtes et aucun octet : FIRMS écrit une fois par heure. Le même jour avec un
serveur qui ne respecterait pas `Range` coûterait environ dix fois plus d'octets. Personne ne demandant, rien n'est lu : les feux sont lus quand un visiteur
le demande, et non sur une minuterie.

**Vu sur une vraie exécution** (23/10/2026, une instance locale sans clé, un rafraîchissement toutes les 10 minutes, les fichiers de 48 heures, le PC de développement) : la première lecture des
deux fichiers (33,1 Mo) a pris 3,6 s (`latency_ms` de `GET /v1/providers`) et une vérification qui les a trouvés inchangés 2,8 s (deux requêtes, chacune fermée après ses en-têtes).
Aux écritures suivantes de FIRMS (18:40:31 UTC pour NOAA-20, 18:43:46 pour NOAA-21), l'instance a envoyé son `GET`, a vu un nouvel `ETag`, a demandé les octets après ceux
qu'elle détenait (`206`) et a lu **245 128 et 371 274 octets**, soit 616 kB au lieu des deux fichiers de 16,6 et 17,1 Mo, en 2,9 s, la vérification de l'`ETag` passant (une seconde
instance, démarrée neuf minutes plus tôt, a pris 3,1 s pour le même rafraîchissement et a compté les deux requêtes supplémentaires de la lecture par plage). `GET /v1/fires/grid` pour le monde entier a répondu en 0,22 s et `GET /v1/fires?bbox=` pour l'Europe en 0,15 s,
comptés depuis le client, les deux sans clé et depuis les fichiers. Un tel rafraîchissement est ce que coûte une heure normale ; le tableau ci-dessus est la journée.

**Mémoire et analyse** (le PC de développement, un Ryzen 9800X3D ; un Raspberry Pi ou une autre petite machine **non mesuré**) : analyser un fichier prend 0,36 s (le fichier de 24 heures, 131 000 lignes) à 0,58 s (le fichier de 48 heures, 200 000 lignes) avec le module `csv` (le meilleur de 3, 23/10/2026), dans un thread pour que la boucle d'événements ne soit pas retenue. Les lignes sont gardées sous forme de colonnes typées triées par latitude, 41 octets par ligne : 5,4 Mo pour un fichier de 24 heures, 8,2 Mo pour 48 heures. Mesuré sur une instance locale sans clé, quelques minutes après sa première lecture (les fichiers de 48 heures, 33 Mo pour les deux) : le processus occupait **150 Mo**, contre **96 Mo** pour la même instance avec `VIGIE_ENABLE_FIRMS=0`, soit environ 54 Mo (les colonnes, 16 Mo, et les octets du dernier fichier de chaque source, 33 Mo), et son **pic était de 246 Mo** contre 113 Mo (la première lecture, pendant que le fichier est analysé). Une requête est servie depuis les colonnes : sur les mêmes fichiers, la grille du monde a pris 0,22 s, une boîte sur l'Europe 0,15 s, une boîte sur l'Afrique 0,18 s, les trois comptés depuis le client.

**Quand les données arrivent.** La NASA annonce jusqu'à 3 heures après l'observation. Dans les fichiers lus, la détection la plus récente avait 2,3 à 3,4 heures de moins que le
fichier (20/10/2026 et 23/10/2026, les deux sources). Sur l'API de zone, entre deux lectures espacées de 46 minutes (20/10/2026, 18:10 et 18:56 UTC), le fichier de NOAA-20 a gagné 1 493
détections : 1 425 acquises entre 16:05 et 16:30 sur l'Amérique du Sud et l'Atlantique, publiées entre 18:10 et 18:42, donc 2 à 2,5 heures après
le passage. Le délai sur les autres régions n'a **pas été mesuré**. Un rafraîchissement chaque heure n'est donc pas plus lent que les données, puisque les fichiers sont
écrits une fois par heure.

**La clé.** Aucune n'est nécessaire. Avec `VIGIE_FIRMS_MAP_KEY` définie (8 à 64 lettres et chiffres ; une valeur qui n'est pas une clé FIRMS n'est pas utilisée, et la
raison, qui ne la contient jamais, est journalisée), une source dont le fichier n'a pas pu être lu est lue par l'**API de zone** plutôt que laissée sans données :
`firms.modaps.eosdis.nasa.gov/api/area/csv/{MAP_KEY}/{SOURCE}/world/1/{DATE}`, aujourd'hui et hier, donc au moins 24 heures en arrière. C'est un second
chemin vers les mêmes détections en temps quasi réel (celles en temps ultra-réel ne sont pas fusionnées), **non prouvé plus fiable** (c'est le chemin qui a calé
pour l'instance déployée sur un petit serveur domestique), et c'est la seule chose qui coûte des transactions : FIRMS en autorise 5 000 en 10 minutes par clé et pèse une
requête selon sa taille (« larger transactions may count as multiple requests ») ; un jour mondial a été mesuré à **36** avec `mapkey_status` (20/10/2026
19:21 UTC, le compteur à 0 avant, 36 après une lecture de 4 969 942 octets). `app/collectors/budget.py` le connaît (le quota `nasa-firms`, 90 % de
5 000, donc 125 lectures en 10 minutes). La clé est dans le chemin de l'URL de chaque requête de ce genre, donc elle n'est **jamais affichée** : ni dans une erreur, ni dans
`last_error` de `GET /v1/providers`, ni dans les journaux de `httpx`, ni dans aucune réponse. `tests/test_firms_secret.py` la cherche dans tout cela. Sans
clé, l'API de zone n'est jamais interrogée.

**Les routes.**

| | `GET /v1/fires` | `GET /v1/fires/grid` |
| --- | --- | --- |
| `bbox` | `west,south,east,north`, obligatoire | pareil, le globe entier par défaut |
| Fenêtre | `hours`, 24 par défaut, jusqu'à la fenêtre des fichiers (48 par défaut ; `VIGIE_FIRMS_WINDOW_HOURS`) | pareil |
| Filtres | `min_confidence` (`low`, `nominal`, `high`), `min_frp` (MW) | pareil |
| Plafond | `limit`, 1 000 par défaut, 5 000 au plus ; les plus forts d'abord | `limit` cellules, 5 000 par défaut, 20 000 au plus ; les plus chargées d'abord |
| Cellule | | `cell_deg` : 0.25, 0.5, 1, 2, 5 ou 10 |
| Réponse | une FeatureCollection de points avec les champs du fichier FIRMS | une FeatureCollection de centres de cellules : `count`, `max_frp_mw`, `latest_utc` |

Une `bbox` doit respecter `-90 <= south < north <= 90` et des longitudes comprises entre -540 et 540 ; un ouest supérieur à l'est traverse
l'antiméridien, et une étendue de 360 degrés ou plus est le globe entier. Tout le reste est un 422, de même qu'un `hours` au-delà de la fenêtre des fichiers
que cette instance lit (la réponse ne prétend jamais couvrir plus que le fichier). Les métadonnées de chaque réponse disent combien
de détections correspondaient (`total_matching`) et si la réponse a été coupée (`truncated`), quand FIRMS a été lu (`data_read_utc`),
si la dernière tentative a échoué (`stale`), l'état de chaque source (`sources`), et portent le crédit de la NASA (`attribution`) et son avertissement
(`disclaimer`). Les réponses sont envoyées avec `Cache-Control: public, max-age=60`.

`fires_nearby` de `GET /v1/point` (`fire_radius_km`, 50 par défaut et 500 au plus) donne `count_24h`, `nearest_km`,
`max_frp_mw` et `latest_utc` des détections des dernières 24 heures dans ce rayon. Il est listé dans `derived`, il est de nous, et
il ne relève jamais `local_alert_level`. Il vaut `null` quand l'instance a désactivé la source, que rien n'a encore été lu (le point n'attend jamais
FIRMS), ou que la lecture la plus ancienne date de plus de ces 24 heures (elle n'en contiendrait aucune : un compte de zéro serait inventé ; la requête
lance le rafraîchissement).

## Préalerte non officielle pour la Turquie (un pilote, désactivé par défaut, expérimental)

`VIGIE_PREALERT_TR=1` lance un pilote ([ADR 0011](decisions/0011-unofficial-pre-alert-turkey-shadow-pilot.md) (en anglais) et son amendement ; `app/prealert/`) :
des niveaux calculés par Vigie, par province de Turquie, à partir des données ouvertes ECMWF IFS 0,25 degré, stockés et servis uniquement par la route
expérimentale `GET /v1/experimental/prealert` (non officielle, pour les testeurs ; dans aucune autre réponse).

| Source | Ce qui est lu | À quelle fréquence, et pourquoi | Requêtes |
| --- | --- | --- | --- |
| **Données ouvertes ECMWF IFS** sur le miroir de l'ECMWF sur AWS (`ecmwf_opendata`) | Échéances de 3 à 72 heures de la dernière exécution complète de 00 ou 12 UTC : par échéance son index JSON, puis une plage d'octets par champ (précipitation, rafale, extrêmes de température à 2 m, type de précipitation). Les champs sont mondiaux (0,6 à 1,4 Mo chacun, mesuré le 25/10/2026) et découpés sur la Turquie après décodage : environ 110 Mo par exécution. | Une vérification toutes les 30 minutes : un `HEAD` sur l'index de l'échéance 72 des dernières exécutions des 30 dernières heures (une exécution est lue dès que celui-ci répond). Une exécution déjà stockée n'est pas relue. Les exécutions de 06 et 18 UTC ne sont pas lues (les seuils ont été appris sur les exécutions de 00 UTC). | Environ 2 par vérification (environ 100 par jour) et 144 par nouvelle exécution (288 par jour) : environ 400 par jour et 220 Mo. Le miroir ne publie aucune limite (il répond « 503 Slow Down » quand on demande trop vite) : le plafond de 1 000 par jour est le nôtre (`budget.py`). |

La façon dont une exécution devient des niveaux (jours locaux à UTC+3, le quantile à 90 % des points de grille d'une province, les seuils figés le 25/10/2026 dans
`app/data/prealert-tr-thresholds.json`) est dans les docstrings de `app/prealert/gfs.py` et `app/prealert/levels.py` ; les lignes vont dans la
table `prealert_tr_levels` de la base de données. `tools/backtest_prealert_tr.py` calcule la même chose sur des exécutions passées des archives AWS.
Stocker une exécution efface les exécutions plus anciennes de plus de 120 jours (`VIGIE_PREALERT_TR_KEEP_DAYS`, `0` garde tout), ce qui laisse
les 12 semaines au plus de la phase fantôme de l'ADR 0011 et le temps de la noter.


## Nuages vus par Meteosat (éteint par défaut)

`VIGIE_CLOUD_IMAGE=1` les met dans le ciel de maintenant et des heures suivantes en France métropolitaine, `VIGIE_CLOUD_IMAGE_SHADOW=1` garde l'écart à 117 stations et ne montre rien
([ADR 0134](decisions/0134-the-clouds-of-now-seen-by-meteosat.md) (en anglais) ; `app/collectors/eumetsat_cloud_mask.py`, `app/services/cloud_image.py`, `app/services/cloud_image_shadow.py`).

| Source | Ce qui est lu | Fréquence | Volume |
|---|---|---|---|
| **EUMETView d'EUMETSAT** (`eumetsat_cloud_mask`), `view.eumetsat.int/geoserver/ows`, couche WMS `msg_fes:clm` | Le masque de nuages sur la France métropolitaine, 410 sur 360 cases : nuage, terre dégagée ou mer dégagée | Une fois toutes les 15 minutes pour tout le monde, 20 minutes après l'heure de l'image (96 par jour) ; 5 minutes après un échec | Environ 9 Ko par image |

Une image de plus de 50 minutes ne sert pas. Les stations du mode en ombre (`app/data/cloud-stations.json`) sont des stations publiques de Météo-France, demandées à la passerelle une fois par heure.


## Éclairs vus par Meteosat (coupés par défaut)

`VIGIE_LIGHTNING_SHADOW=1` lit, toutes les cinq minutes, les éclairs de l'imageur de foudre de MTG-I1 entre 40 et 53 N, 8 O et 12 E
([ADR 0064](decisions/0064-lightning-seen-by-meteosat-read-in-shadow.md) (en anglais) ; `app/collectors/dwd_lightning.py`, `app/services/lightning_shadow.py`).

| Source | Ce qui est lu | Fréquence | Volume |
|---|---|---|---|
| **GeoServer public du DWD** (`dwd_lightning`), `maps.dwd.de/geoserver/dwd/ows`, couche WFS `dwd:Accumulated_Flash_Geometry`, les 72 dernières heures sur l'Europe | L'heure de l'image la plus récente, puis les lignes des images arrivées depuis la dernière lecture : numéro, heure et cadre de chaque éclair | Toutes les 5 minutes, 2 requêtes (576 par jour) ; 2 minutes après un échec | Environ 270 octets par ligne ; une réponse est coupée à 20 000 lignes et la suite est lue aussitôt |

Les champs et la façon de retrouver l'heure d'un éclair sont dans la docstring du collecteur. Les éclairs sont rangés 30 jours dans `lightning-shadow/`, à côté
de la base. « Aucun éclair » n'est écrit que d'une couche qui a été lue, avec l'heure de son image la plus récente ; une lecture ratée ne laisse pas de fichier.
L'image la plus récente a environ 4 minutes, moins de 8 minutes 95 % du temps (mesuré du 23 au 26/12/2026, ADR 0064).

`VIGIE_LIGHTNING=1` sert la dernière heure de ces lectures (`GET /v1/lightning/recent`, [ADR 0137](decisions/0137-the-lightning-of-the-last-hour-for-the-map.md) (en anglais),
`app/services/lightning_recent.py`), sans une requête de plus. Chaque éclair est ramené de 8,9 km vers le sud et 3,1 km vers l'ouest, au-dessus de sa pluie.


## Pluie apprise en France (calculée en ombre, coupée par défaut, montrée à personne)

`VIGIE_RAIN_MODEL_SHADOW=1` calcule, à chaque image radar, la pluie au sol et les chances de pluie sur 90 minutes aux pluviomètres publics
([ADR 0113](decisions/0113-learned-rain-in-shadow.md) (en anglais) ; `app/services/rain_shadow.py` ; données, notes et limites dans `app/data/rain-model.md`).
Aucune source nouvelle :

| Source | Ce qui est lu | Quand, et pourquoi | Requêtes |
| --- | --- | --- | --- |
| **`DPPaquetObs/v2` de Météo-France** (`meteofrance_obs`), le paquet d'où viennent déjà les stations | La pluie de 6 minutes, la température, l'humidité et le vent de chaque station, avec ou sans anémomètre | Une fois par publication, 6 minutes et demie après son heure, dans le cache des autres lecteurs (trois essais au plus, à 90 secondes d'écart, si elle tarde ou échoue) | 240 par jour en tout, au lieu de seulement quand un client le demande |
| **Passerelle vigie-meteo** (`meteofrance_radar`) | `GET /v1/rain-model/inputs` : ce que le radar voit autour de chaque pluviomètre à la dernière image, environ 100 Ko | À chaque nouvelle image de sa liste (toutes les 5 minutes), puis toutes les 30 secondes tant que la passerelle ne l'a pas calculée | Aucune à Météo-France |

`VIGIE_RAIN_ALOFT_SHADOW=1` ajoute aux mêmes fichiers un second calcul, qui connaît aussi le relief et l'air en altitude
([ADR 0114](decisions/0114-terrain-and-air-above-in-the-learned-rain.md) (en anglais) ; `app/services/rain_aloft.py`, `app/services/gfs_ahead.py` ; `app/data/rain-model-aloft.md`) :

| Source | Ce qui est lu | Fréquence | Volume |
| --- | --- | --- | --- |
| **GFS 0,25 degré de la NOAA sur AWS** (`noaa_gfs`), `noaa-gfs-bdp-pds.s3.amazonaws.com`, un calcul d'au moins quatre heures et demie | L'index d'un fichier, puis 11 champs à l'heure de l'image et 3 deux heures après, chacun par sa plage d'octets : nuages bas, moyens et hauts, vent à 700 et 925 hPa, humidité et mouvement vertical à 700 hPa, CAPE, eau dans la colonne | 28 heures de prévision par jour, chacune dix minutes avant la première image qui en a besoin, 16 requêtes chacune (448 par jour) ; de nouveau après un échec, cinq minutes plus tard ou davantage | Environ 11 Mo par heure de prévision, 300 Mo par jour ; 0,2 Mo de chacune restent en mémoire |
| **Copernicus DEM GLO-90** (`copernicus_dem`), dans le dépôt (`app/data/rain-terrain.md`) | L'altitude et la part de mer de chaque 0,02 degré | Jamais demandé par l'API | 0,6 Mo, et 23 Mo en mémoire une fois calculé |

`VIGIE_RAIN_FORECASTS_SHADOW=1` en ajoute un autre, qui connaît ce que prévoient deux modèles, aux mêmes fichiers
([ADR 0115](decisions/0115-two-rain-forecasts-in-the-learned-rain.md) (en anglais) ; `app/services/rain_forecasts.py`, `app/services/forecasts_ahead.py` ; `app/data/rain-model-forecasts.md`) :

| Source | Ce qui est lu | Fréquence | Volume |
| --- | --- | --- | --- |
| **ICON-D2-RUC du DWD** (`dwd_rain_forecast`), `opendata.dwd.de/weather/nwp/v1/m/icon-d2-ruc/p/TOT_PREC` | La pluie depuis le début du calcul à chaque quart d'heure de ses quatre premières heures | Chaque calcul, un par heure, 40 minutes après son heure : 16 requêtes, 384 par jour ; de nouveau cinq minutes plus tard s'il n'est pas là, et de moins en moins souvent si la lecture a été coupée | Environ 0,4 Mo par fichier, 150 Mo par jour ; 7 Mo par calcul en mémoire, deux calculs à la fois |
| **Passerelle vigie-meteo** (`meteofrance_radar`) | `GET /v1/shortterm/grid` : les mêmes quarts d'heure d'AROME-PI, sur les blocs que la passerelle garde pour la carte de la pluie | La même | Aucune requête à Météo-France ; 7 Mo par calcul en mémoire |

`VIGIE_RAIN_TOGETHER_SHADOW=1` en ajoute un dernier, qui connaît tout cela à la fois, et l'évolution des averses qui approchent : elles grossissent ou s'affaiblissent
([ADR 0117](decisions/0117-the-three-additions-at-once-in-the-learned-rain.md) (en anglais) ; `app/services/rain_together.py` ; `app/data/rain-model-together.md`). Il demande les trois autres et n'ajoute aucune requête :
l'évolution des averses tient en 12 nombres par pluviomètre, dans le fichier que la passerelle donne déjà.

`VIGIE_RAIN_SIX_HOURS_SHADOW=1`, avec les deux prévisions ci-dessus, prolonge le calcul jusqu'à 6 heures, dans les mêmes fichiers
([ADR 0118](decisions/0118-the-learned-rain-up-to-six-hours.md) (en anglais) ; `app/services/rain_six_hours.py`, `app/services/hourly_ahead.py` ; `app/data/rain-model-six-hours.md`) :

| Source | Ce qui est lu | Fréquence | Volume |
| --- | --- | --- | --- |
| **ICON-D2-RUC du DWD** (`dwd_rain_forecast`) | Les quarts d'heure des mêmes calculs, de 4 heures à 9 heures et demie | Chaque calcul, une fois ses quatre premières heures lues : 23 requêtes de plus, 936 par jour en tout | Environ 250 Mo de plus par jour ; 16 Mo par calcul en mémoire au lieu de 7 |
| **Passerelle vigie-meteo** (`meteofrance_radar`) | `GET /v1/shortterm/grid` : les deux dernières heures des mêmes calculs d'AROME-PI | La même, 8 requêtes de plus | Aucune requête à Météo-France ; 10 Mo par calcul en mémoire au lieu de 7 |
| **AROME 0,025 degré de Météo-France** (`meteofrance_rain_field`), le WCS que lit la carte de pluie prévue | La pluie de chaque heure que regardent les prochaines images, de 1 heure et demie à 7 heures après elles | Huit heures à l'arrivée d'un calcul, 3 heures et demie à 4 heures après la sienne, puis une par heure jusqu'au calcul suivant, 3 heures plus tard : environ 100 requêtes par jour avec celles qui arrivent trop tôt, espacées et comptées avec celles des cartes ; de nouveau dix minutes plus tard quand une heure n'est pas encore publiée | 9 Mo en mémoire au plus |

## Minimum appris des prochains jours en France (calculé en ombre, éteint par défaut, montré à personne)

`VIGIE_DAILY_MINIMUM_SHADOW=1` calcule, quatre fois par jour, la température la plus basse de chacun des trois jours suivants à 279 stations publiques
([ADR 0116](decisions/0116-learned-daily-minimum-in-shadow.md) (en anglais) ; `app/services/daily_minimum.py`, `app/services/daily_minimum_shadow.py` ; données, notes et
limites dans `app/data/daily-minimum.md`). Aucune source nouvelle, et aucune requête à un fournisseur : les deux serveurs sont ceux de l'instance.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | `GET /v1/forecast` : la température horaire de `meteofrance_seamless`, aujourd'hui et les trois jours suivants, 50 stations par requête, à l'altitude de chacune | À 3, 9, 15 et 21 h UTC, neuf heures après chaque calcul ; après un échec, toutes les cinq minutes pendant deux heures | 24 par jour |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | La même chose, de `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu` | La même | 24 par jour ; jamais l'API publique, même si l'instance est en panne |

## Température de deux des prochains jours en France dite par plusieurs modèles (éteinte par défaut)

`VIGIE_TEMPERATURE_MEAN=1` : la température dans deux et trois jours, d'octobre à avril ([ADR 0129](decisions/0129-the-temperature-in-two-and-three-days-told-by-four-models.md) (en anglais) ; `app/services/temperature_mean_served.py`).
`VIGIE_TEMPERATURE_MEAN_LATER=1` en plus : le quatrième et le cinquième jour, par les deux modèles d'ECMWF ([ADR 0146](decisions/0146-the-temperature-in-four-and-five-days-told-by-two-models.md) (en anglais)). La même requête nomme alors aussi `best_match`, sur 7 jours.
`VIGIE_TEMPERATURE_MEAN_WEEK=1` en plus : jusqu'au huitième jour, 10 jours demandés, avec le mini et le maxi de chaque pas du modèle (`temperature_2m_min`, `temperature_2m_max`, heure par heure ; [ADR 0150](decisions/0150-the-hours-go-through-the-extremes-of-the-steps.md)) ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md) (en anglais)).

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | Les heures de `meteofrance_seamless` déjà lues pour le point | Avec les jours du point | Aucune de plus |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | `hourly=temperature_2m` de `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` et, comme remplaçant ([ADR 0147](decisions/0147-when-a-model-of-a-mean-is-missing.md), en anglais), `ecmwf_aifs025_single`, 5 jours | Une fois par heure au plus par maille de 0,05°, gardé 6 heures quand on ne peut pas le relire ; pas de mai à septembre | Une par maille ; jamais l'API publique |

## L'accord des scénarios avec une icône, en France (à l'essai, éteint par défaut)

`VIGIE_ICON_CERTAINTY_FILE` : `icon_certainty` du quatrième au treizième jour ([ADR 0151](decisions/0151-an-icon-says-when-the-scenarios-disagree.md) (en anglais) ; `app/services/icon_certainty.py`).
L'API ne demande rien à personne : elle lit un fichier écrit par un programme à part, `sidecars/scenario_share`.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Archive d'Open-Meteo chez AWS** (lue par le programme, pas par l'API) | La pluie des 51 scénarios d'`ecmwf_ifs_europe_ensemble`, calcul de 00 h UTC, pour les 8 417 points de France métropolitaine | Une fois par jour, vers 7 h 15 UTC ; réessayé chaque heure de la matinée jusqu'à ce qu'elle soit là | Environ 770 plages d'octets, 35 Mo (mesuré le 31/12/2026) |

## Vent des trois prochains jours en France dit par plusieurs modèles (éteint par défaut)

`VIGIE_WIND_DIRECTION_MEAN=1` : la direction de demain au troisième jour ; la force et les rafales ne changent pas ([ADR 0133](decisions/0133-the-direction-of-the-wind-told-by-three-models.md) (en anglais) ; `app/services/wind_direction_mean.py`).
`VIGIE_GUST_MEAN=1` : les rafales des deux premiers de ces jours ([ADR 0145](decisions/0145-the-gusts-of-the-next-two-days-told-by-three-models.md) (en anglais) ; `app/services/gust_mean.py`). Une seule lecture sert aux deux.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | Les heures de `meteofrance_seamless` déjà lues pour le point | Avec les jours du point | Aucune de plus |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | `hourly=wind_speed_10m,wind_direction_10m,wind_gusts_10m` d'`ecmwf_ifs` et de `dwd_icon_eu`, 5 jours | Une fois par heure au plus par maille de 0,05°, gardé 6 heures quand on ne peut pas le relire | Une par maille ; jamais l'API publique |

## Pluie des prochains jours en France dite par plusieurs modèles (éteinte par défaut)

`VIGIE_RAIN_MEAN=1` : la pluie de demain au cinquième jour ([ADR 0125](decisions/0125-the-rain-of-the-next-days-told-by-several-models.md) (en anglais) ; `app/collectors/rain_mean.py`).
`VIGIE_RAIN_MEAN_WEEK=1` en plus : jusqu'au huitième jour ; la même requête nomme alors aussi `ecmwf_aifs025_single`, sur 11 jours au lieu de 8 ([ADR 0149](decisions/0149-the-sixth-to-the-eighth-day-told-by-two-models.md) (en anglais)).

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | 25 heures de plus de la partie horaire de `meteofrance_seamless` | Avec les jours du point ; demandées aussi sans `VIGIE_RAIN_MEAN`, pour le code météo du troisième jour ([ADR 0127](decisions/0127-the-weather-code-of-a-day-is-that-of-its-daytime.md), en anglais) | Aucune de plus |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | `hourly=precipitation,snowfall,weather_code,cloud_cover` de `best_match`, `ecmwf_ifs`, `ncep_gfs013` et `dwd_icon_eu`, 8 jours | Une fois par heure au plus par maille de 0,05°, gardé 6 heures quand il ne peut pas être relu | Une par maille ; jamais l'API publique |

## Moyenne de plusieurs modèles pour la pluie en France (calculée en ombre, éteinte par défaut, montrée à personne)

`VIGIE_RAIN_MEAN_SHADOW=1` calcule, quatre fois par jour, la pluie de chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par la
moyenne simple de plusieurs modèles ([ADR 0121](decisions/0121-the-mean-of-several-models-for-the-rain-in-shadow.md) (en anglais) ; `app/services/rain_mean_shadow.py`).
Aucune source nouvelle, et aucune requête à un fournisseur : les deux serveurs sont ceux de l'instance.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | `GET /v1/forecast` : la pluie horaire de `meteofrance_seamless`, aujourd'hui et les six jours suivants, 50 stations par requête | À 4, 10, 16 et 22 h UTC, dix heures après chaque calcul ; après un échec, toutes les cinq minutes pendant deux heures | 24 par jour |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | La même chose, de `ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu` et `best_match` ; puis la chance de pluie d'`ecmwf_ifs025` | La même | 48 par jour ; jamais l'API publique, même si l'instance est en panne |

## Chance de pluie apprise sur six modèles en France (calculée en ombre, éteinte par défaut, montrée à personne)

`VIGIE_RAIN_SIX_SHADOW=1` calcule, quatre fois par jour, la chance de 0,2 mm et de 1 mm de pluie dans chaque tranche de trois heures des cinq jours suivants aux mêmes 279 stations, par un
calcul appris sur six modèles ([ADR 0122](decisions/0122-the-chance-of-rain-learned-on-six-models-in-shadow.md) (en anglais) ; `app/services/rain_six_shadow.py`, `app/data/rain-six-models.md`). Aucune requête à un
fournisseur : les deux serveurs sont ceux de l'instance. L'Open-Meteo doit copier deux modèles de plus, pour leur seule pluie : AIFS du centre européen (`ecmwf_aifs025_single`, CC BY 4.0) et GEM du Canada
(`cmc_gem_gdps_15km`, [licence d'Environnement et Changement climatique Canada](https://eccc-msc.github.io/open-data/en/licence/)).

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | `GET /v1/forecast` : la pluie horaire de `meteofrance_seamless`, aujourd'hui et les sept jours suivants, 50 stations par requête | À 4, 10, 16 et 22 h UTC, dix heures après chaque calcul | 24 par jour |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | La même chose, de `dwd_icon_eu`, `ecmwf_ifs`, `ncep_gfs013`, `ecmwf_aifs025_single` et `gem_global`, un modèle par requête | La même | 120 par jour ; jamais l'API publique, même si l'instance est en panne |

Les requêtes sont celles d'un jour où tous les modèles répondent. Un modèle qui vient de se taire est redemandé, seul, toutes les cinq minutes pendant une demi-heure. Ensuite, ce qu'il disait au passage précédent est repris, jusqu'à 24 heures ; au-delà, le calcul se fait sans lui.

## Température en moyenne de sept modèles en France (calculée en ombre, éteinte par défaut, montrée à personne)

`VIGIE_TEMPERATURE_MEAN_SHADOW=1` calcule, quatre fois par jour, la température de chaque heure des cinq jours suivants aux mêmes 279 stations, comme la moyenne de sept modèles, et la garde à côté de celle qui est servie
([ADR 0124](decisions/0124-the-temperature-as-the-mean-of-seven-models-in-shadow.md) (en anglais) ; `app/services/temperature_mean_shadow.py`). Aucune requête à un fournisseur : les deux serveurs sont ceux de l'instance. Il faut copier la température de trois modèles de plus, les deux premiers à côté des modèles du monde, le britannique à côté de ceux de la passerelle :
AIFS du centre européen (`ecmwf_aifs025_single`, CC BY 4.0), GEM du Canada (`cmc_gem_gdps_15km`, [licence d'Environnement et Changement climatique Canada](https://eccc-msc.github.io/open-data/en/licence/)) et le modèle mondial britannique
(`ukmo_global_deterministic_10km`, CC BY-SA : son crédit et la même licence suivent ce qui en est tiré, si c'est un jour servi). `VIGIE_TEMPERATURE_MEAN_MODELS` change la liste.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | `GET /v1/forecast` : la température horaire de `meteofrance_seamless` et d'`ukmo_global_deterministic_10km` à l'altitude de chaque station, aujourd'hui et les six jours suivants, un modèle et 50 stations par requête | À 5, 11, 17 et 23 h UTC, onze heures après chaque calcul | 48 par jour |
| **Open-Meteo auto-hébergé** (`open_meteo_hd`) | La même chose, d'`ecmwf_ifs`, `ncep_gfs013`, `dwd_icon_eu`, `ecmwf_aifs025_single` et `gem_global`, un modèle par requête, et de `best_match`, pour ce qui est servi | La même | 144 par jour ; jamais l'API publique, même si l'instance est en panne |

Un modèle qui vient de se taire est redemandé, seul, toutes les cinq minutes pendant une demi-heure. Ensuite, ce qu'il disait au passage précédent est repris ; passé 12 heures il compte moins, et à partir de 30 heures plus du tout.

## Température corrigée par les stations proches en France (calculée en ombre, éteinte par défaut, montrée à personne)

`VIGIE_NEAR_STATIONS_SHADOW=1` calcule, huit fois par jour, la température de chacune des 24 heures suivantes à 150 stations publiques, corrigée par l'erreur récente de la prévision aux stations proches, et la garde à côté de celle qui est servie et de ce qui a été mesuré
([ADR 0126](decisions/0126-the-temperature-corrected-by-the-stations-around-in-shadow.md) (en anglais) ; `app/services/near_stations_shadow.py` ; données, notes et limites dans `app/data/near-stations.md`). Aucune source nouvelle.

| Source | Ce qui est lu | Fréquence | Requêtes |
| --- | --- | --- | --- |
| **Passerelle vigie-meteo** (`meteofrance_weather`) | `GET /v1/forecast` : la température horaire de `meteofrance_arome_france_hd` et de `meteofrance_seamless` à l'altitude de 1 015 stations, la veille, le jour même et le lendemain, 50 stations par requête | Toutes les trois heures à partir de 0 h UTC, 20 minutes après l'heure | 168 par jour |
| **Météo-France**, paquet des observations à 6 minutes (`meteofrance_obs`) | La température mesurée à chaque heure ronde | La même | 24 par jour |

## Le ciel : les aurores

`GET /v1/sky/aurora` et `GET /v1/sky/aurora.geojson` ([ADR 0013](decisions/0013-aurora-estimate.md) (en anglais)). Quatre fichiers du SWPC, une copie chacun pour
toute l'instance, demandés avec `If-Modified-Since`. Le SWPC les réécrit toutes les une à trois minutes (leur `Last-Modified`, surveillé pendant 12
minutes le 28/10/2026) et les envoie avec `max-age=60` ; les durées de cache ci-dessous suivent l'usage de chacun.

| Source | Ce qui est lu | Cache (TTL) | Requêtes |
| --- | --- | --- | --- |
| **NOAA SWPC OVATION**, `json/ovation_aurora_latest.json` (`noaa_swpc_ovation`) | La prévision d'aurore à 30 à 90 minutes sur une grille d'un degré, les deux hémisphères : dessinée en bandes de carte (niveaux à nous) une fois par prévision, et lue autour d'un lieu. | 300 s : la prévision regarde 30 à 90 minutes devant. 0,92 Mo, 0,16 Mo compressé ; analysé dans un thread. | 288 par jour au plus (seulement quand quelqu'un le demande) |
| **NOAA SWPC, prévision du Kp**, `products/noaa-planetary-k-index-forecast.json` (`noaa_swpc_kp_forecast`) | Le Kp de chaque intervalle de 3 heures, observé, estimé, puis prédit pour trois jours. | 900 s : intervalles de 3 heures, prévision de 3 jours. 7 KB. | 96 par jour au plus |
| **NOAA SWPC, vent solaire**, `products/geospace/propagated-solar-wind-1-hour.json` (`noaa_swpc_solar_wind`) | La dernière ligne de la dernière heure (vitesse, densité, Bt, Bz), montrée telle quelle ; l'estimation ne l'utilise pas. | 300 s. 6,5 KB. | 288 par jour au plus |
| **NOAA SWPC, alertes**, `products/alerts.json` (`noaa_swpc_alerts`) | Les messages géomagnétiques des dernières 72 heures, texte intact. | 300 s : les messages sont émis quand quelque chose se passe. 58 KB, 5,6 KB compressés. | 288 par jour au plus |
| **Nuages** : la nébulosité horaire des 48 prochaines heures, dans la requête **journalière** des prévisions Open-Meteo (`hourly=cloud_cover,weather_code`, journées entières ; 48 heures de nuages sont gardées), le `cloud_area_fraction` de MET Norway quand Open-Meteo échoue | Le facteur nuageux de l'estimation. | L'heure de la partie journalière, partagée avec `/v1/point` pour la même maille. | **Aucune de plus** : une variable dans une requête qui existe déjà (10 variables, le poids reste 1,0) ; un lieu demandé seulement par la route des aurores ne coûte que la requête journalière, jamais celle du « maintenant ». |

Le Soleil et la Lune de chaque heure sont calculés par `astronomy-engine` (MIT), la latitude magnétique est lue dans
`app/data/apex-latitudes.json.gz` (IGRF-14, `tools/build_magnetic_latitudes.py`) : rien n'est demandé pour eux. L'estimation elle-même, ses
réglages et sa mesure : [ADR 0013](decisions/0013-aurora-estimate.md) (en anglais) et [la mesure](measurements/aurora-2026-10.md) (en anglais).

Quand un produit est en panne, sa dernière réponse est servie 6 heures au plus (24 pour la prévision du Kp) et citée dans `stale_sources`
avec son âge ; au-delà il est dans `unavailable`, et une liste `messages` vide ne dit rien. Les nuages de la nuit viennent d'une réponse de
6 heures au plus.

## Surf (spots, houle, vent, marée et une note à nous)

`GET /v1/surf/spots` liste les spots de `app/data/surf-spots.json` ; `GET /v1/surf/spots/{id}` donne la prévision de l'un d'eux, heure par heure
à partir de l'heure en cours pour 1 à 7 jours (`app/services/surf.py`) ; `GET /v1/surf/overview` donne chaque spot en bref : son heure en cours et son
meilleur créneau, tels que la page du spot les donne pour trois jours.

**Les spots** sont construits une fois par `tools/build_spots.py` à partir d'OpenStreetMap (ODbL, `app/data/surf-spots.NOTICE.md`) : un élément étiqueté
`sport=surfing` qui est un lieu et non un commerce ; ou une plage nommée à moins de 1 km d'une école ou d'un club de surf ainsi étiqueté. Le trait de côte doit être
à moins de 650 m (une plage sur un lac ou sur une lagune derrière les dunes est écartée), et deux spots à moins de 600 m n'en font qu'un. L'**orientation** (la direction de la plage vers le
large) est la nôtre : OpenStreetMap dessine le trait de côte avec l'eau à sa droite, donc l'orientation est la direction du trait de côte sur 400 m de
chaque côté de la plage, tournée de 90 degrés vers la droite. Le **fond**, la **meilleure marée** et la **meilleure houle** d'un spot valent `null` : aucune
source ouverte ne les donne, et aucune n'est devinée. Un nom qu'OpenStreetMap orthographie mal est corrigé par la table `tools/surf-spot-corrections.json`,
avec la preuve ; le spot garde alors le nom d'OpenStreetMap dans `osm_name` (un aujourd'hui : « Plage de la Marbellla », Biarritz). OpenStreetMap
n'est pas modifié d'ici.

**Par heure**, comme les fournisseurs les donnent : l'état de la mer (`waves`), la houle primaire et secondaire (hauteur, période, d'où elle vient)
et les vagues de vent de MFWAM (le modèle global, par Open-Meteo : le modèle régional de Météo-France de 0,025 degré, couplé à AROME, a été mesuré
contre des bouées et n'est pas utilisé, [ADR 0029](decisions/0029-mfwam-france-measured-against-buoys.md) (en anglais)) ; le vent à 10 m, ses rafales et sa provenance (voir plus bas) ; le lever et le coucher du soleil (Open-Meteo). Une valeur que le fournisseur
omet vaut `null`. **Calculé par Vigie** (`derived`) : `daylight` (entre le lever et le coucher du soleil que donne Open-Meteo), le
`swell_angle_deg` de la houle par rapport à l'orientation, sa puissance `swell_power_kw_m` (eau profonde, 1025 kg/m3 x g² x hauteur² x période / 64 pi, environ 0,49 x
hauteur² x période en kW par mètre de crête, la période de la houle tenant lieu de période d'énergie), le vent `relative` à la côte
(offshore : venant de la terre à moins de 45 degrés de l'orientation retournée ; onshore : venant de la mer à moins de 45 degrés ; cross-shore
sinon), et la marée au spot (FES2022b, comme `GET /v1/tides`) : hauteur, montante ou descendante, et son stade (le tiers de l'amplitude entre la
basse et la pleine mer autour de l'heure).

**La note est la nôtre** (`rules` dans chaque réponse ; l'échelle de personne d'autre) : 2 points au plus par critère. Houle primaire sous 0,5 m : 0, de 0,5 à
1 m : 1, de 1 à 2,5 m : 2, de 2,5 à 4 m : 1, 4 m et plus : 0. Période sous 8 s : 0, de 8 à 11 s : 1, 11 s et plus : 2. Angle de la houle par rapport à l'orientation jusqu'à 30
degrés : 2, jusqu'à 60 : 1, plus : 0. Vent sous 10 km/h : 2, offshore sous 35 km/h : 2, cross-shore sous 20 km/h : 1, sinon 0. Un vent fort limite aussi
toute la note, quelle que soit la houle : dès 30 km/h (35 offshore, ou quand la direction est inconnue), elle reste sous 75 % des points possibles, dès 40 km/h sous 50 %, et `limited_by`
dit `wind` quand `points` est alors plus petit que la somme des critères. Marée : 2 quand
le stade est le meilleur du spot, 0 sinon, **écartée** tant que la meilleure marée du spot est inconnue (chaque spot aujourd'hui). Un critère dont la valeur est
inconnue est écarté, listé dans `unknown`, et abaisse `out_of` ; sans la hauteur de houle, il n'y a pas de note. Le **meilleur créneau** est l'heure
de jour des 72 prochaines qui a la plus grande part de points parmi celles où au moins trois critères ont été notés ; la première en cas
d'égalité.

**Le vent** des 72 prochaines heures est celui de la météo du même lieu, les heures que dit `GET /v1/point` ([ADR 0152](decisions/0152-the-wind-of-a-beach-is-that-of-the-weather.md) (en anglais) ;
`app/services/beach_wind.py`) : AROME puis ARPEGE de Météo-France, lus par la passerelle vigie-meteo, avec la direction et les rafales de plusieurs modèles quand elles sont
allumées. Après elles, et chaque fois que la passerelle n'a rien à donner, c'est celui d'Open-Meteo, toujours demandé comme avant ; l'écart entre les deux s'efface sur les cinq heures qui
suivent la dernière. La page d'un spot lit les entrées de cache de la météo de sa case (0,05 degré). Le survol lit les cases de tous les spots en une liste : une requête par
heure et une à minuit à la passerelle, et autant à l'Open-Meteo auto-hébergé pour les moyennes, redemandées après cinq minutes quand l'un des deux échoue, la dernière liste servie trois heures au plus. Les deux
serveurs sont ceux de l'instance : rien ne s'ajoute aux appels ci-dessous. Sans `VIGIE_METEO_GATEWAY_URL`, ou avec `VIGIE_SURF_WIND_METEOFRANCE=0`, le vent est celui d'Open-Meteo
(`tests/test_beach_wind.py`).

**Appels.** Deux requêtes par spot : la houle (10 variables horaires, 7 jours, un modèle : poids 1,0) gardée 3 heures, le vent (3 variables horaires et 2
journalières, 7 jours : poids 1,0) gardé 1 heure, donc au plus 9 + 25 = 34 par jour et par spot quel que soit le nombre de clients, et 34 x le nombre
de spots si chaque spot est demandé toute la journée (`tests/test_surf_sobriety.py`). Elles partagent le même quota et le même budget d'Open-Meteo.
**Le survol** demande chaque spot en une requête par genre (Open-Meteo répond une liste, un élément par lieu, et la compte pour un appel par
lieu) : la houle gardée 3 heures, et le vent gardé 3 heures aussi, parce que le survol est un résumé (le vent horaire d'un spot, gardé 1 heure,
est sur sa propre page). Au plus 9 + 9 requêtes par jour, chacune pesant le nombre de spots : 918 appels par jour pour les 51 spots, quel que soit le nombre
de clients. Tant que ces entrées sont fraîches, la page d'un spot y lit sa houle, et son vent tant qu'il a moins d'une heure, au lieu de
redemander. Le survol est calculé une fois par heure et par réponse (marée et note de chaque spot, dans un thread de travail : 1,6 s pour les 171 spots sur un PC, mesuré).
**Gardé prêt.** Quand le planificateur tourne (`VIGIE_SCHEDULER=1`), son cycle de préchauffage (`BackgroundAlertScheduler.run_warm_cycle`, à chaque cycle et juste après le changement
d'heure) relit les deux réponses de tous les spots environ cinq minutes avant qu'elles expirent et calcule le survol dès que l'heure tourne, pour qu'aucun visiteur n'attende
l'un ou l'autre. Il utilise les mêmes entrées de cache et les mêmes requêtes que la route, donc la borne ci-dessus tient (9 + 9 requêtes par jour) ; il ne lit rien à moins qu'un client ait demandé un
survol (ou le survol des activités, qui lit les mêmes entrées) dans le dernier jour, et une lecture qui échoue n'est pas retentée avant dix minutes
(`tests/test_surf_warm.py`). Sans le planificateur, rien ne change : le premier visiteur après une expiration paie, comme avant.

**Les bouées de houle (CANDHIS, Cerema).** `GET /v1/surf/spots/{id}/buoy` donne le dernier relevé de la bouée localisée la plus proche qui en a un
récent (`app/collectors/candhis.py`, `app/services/buoys.py`). L'API (`https://candhis.cerema.fr/API/v1/`) demande une clé, dans l'en-tête `Authorization`
tel quel (sans `Bearer`) ; le guide ne dit pas combien de temps une réponse reste valable (les réponses portent `Cache-Control: no-store`). Trois
requêtes lisent toutes les bouées, une par genre (`type` 0 H1/3 non directionnel, 1 Hm0 directionnel, 2 H1/3 directionnel, `getCampListeTR.php`, qui
répond « only the latest hourly record available »), chacune gardée une heure : **au plus 72 requêtes par jour** quel que soit le nombre de clients, pour les
150 par jour que l'équipe Candhis a annoncées avec la clé (le guide n'indique aucun nombre ; un 429 répond une fois le quota atteint). Un genre qui
échoue garde sa dernière réponse, et la route dit `stale` ; sans rien en cache elle dit `unavailable`, jamais un 5xx. Lu le 09/11/2026 (les
réponses sont dans `tests/fixtures/candhis/`) : 28 bouées ont répondu pour le genre 2, 2 pour le genre 0 et 1 pour le genre 1 ; **la date d'un relevé est « YYYY-MM-DD
HH:MM », lue en UTC** (le site Candhis intitule cette colonne « Heure (TU) » ; le guide ne le dit pas), et une bouée était datée 23 minutes en avance
sur l'horloge du serveur, donc la date est gardée telle que donnée et l'âge n'est jamais inférieur à 0 ; une valeur qu'une bouée n'a pas est écrite `999.9999` et
vaut `null` ici ; une bouée arrêtée continue de répondre avec son dernier relevé (celui de Royan avait 1,8 jour), donc un relevé de plus de 3 heures
(`MAX_AGE_S`, un réglage à nous) est écarté au profit de la bouée suivante la plus proche, et un relevé daté de plus de 30 minutes en avance sur notre horloge n'est pas
cru. Deux bouées qui ont répondu (`01102`, `08303`) ne sont pas dans la liste des stations (03/12/2024), donc elles n'ont pas de position ici et ne sont
pas utilisées. La hauteur est H1/3 ou Hm0 selon la bouée (`height_kind`), et la période aussi (TH1/3 ou T02, pas la période de pic) : elles
sont dites, non mélangées. Non vérifié : la convention de la direction (les valeurs lues sont celles d'une houle de sud-ouest, donc « d'où elle vient »).

**NOAA National Data Buoy Center (`noaa_ndbc`).** En plus de CANDHIS, `GET /v1/surf/spots/{id}/buoy` consulte aussi les bouées de houle
de NOAA NDBC (`app/collectors/ndbc.py`, domaine public sous l'avertissement du NWS `https://www.weather.gov/disclaimer`), sans clé d'API.
Deux points d'accès sont interrogés de façon conditionnelle (`ETag` et `Last-Modified`, `304 Not Modified` quand rien n'a changé) :
`https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt` (toutes les 10 minutes au plus, conformément à `Cache-Control: max-age=600`, au plus
144 requêtes par jour) pour les coordonnées, les horodatages UTC et les mesures, et `https://www.ndbc.noaa.gov/activestations.xml` (au plus une fois
par jour ; repli propre sur les identifiants de station comme noms si injoignable) pour les noms, types et propriétaires des stations. D'après la FAQ des mesures du NDBC
(`https://www.ndbc.noaa.gov/faq/measdes.shtml`), `WVHT` est H1/3 (`height_kind="H1/3"`), `DPD` est `peak_period_s` (`<= 0`, vu comme `0`
sur les bouées partenaires coréennes KMA, reste `null`), `APD` est `period_s` (`period_kind="APD"`), `MWD` est la direction d'où viennent les vagues (`degT`), et
`WTMP` est `sea_temp_c` (`[-3, 45]`) ; `hmax_m` et `spread_deg` sont absents de `latest_obs.txt` et restent `null`. Quand CANDHIS
et NDBC sont tous deux activés, la bouée récente la plus proche (au plus `MAX_AGE_S` d'âge) l'emporte ; `attribution` et `licence` suivent la source choisie.

## Bouées du large (Météo-France)

`GET /v1/sea/buoys` liste le dernier relevé horaire des bouées ancrées de Météo-France (`meteofrance_buoys`,
`app/collectors/meteofrance_buoys.py`) : `https://public-api.meteofrance.fr/public/DPObs/v2/bouees?format=json&date_debut=...`,
demandé au plus toutes les 30 minutes pour les 6 dernières heures (environ 15 kB ; 375 kB pour les 5 jours que l'API renvoie sans date). Lu le
16/11/2026 : 10 bouées, le golfe du Lion, la Provence, PACA, Azur, Ajaccio, Calvi, Porto-Vecchio et la Sardaigne en Méditerranée, Gascogne
dans le golfe de Gascogne et une au large des Antilles ; aucune n'est dans la table NOAA NDBC. Elles flottent à 30 à 100 km de la côte et aucune n'est
plus proche d'un spot de surf qu'une bouée CANDHIS en temps réel, donc elles ne servent pas pour la bouée d'un spot (`GET /v1/surf/spots/{id}/buoy`) : elles
disent ce que fait la haute mer.

L'API ne documente aucun champ. Les unités sont celles de `DPPaquetObs` (la même famille) : `haut_vag` mètres -> `wave_height_m` (quelle
hauteur significative, H1/3 ou Hm0, n'est pas précisé), `per_moy_vag` secondes -> `wave_period_s` (une période moyenne), `dir_vag` degrés ->
`wave_from_deg` (convention non précisée ; pratique de l'OMM : d'où viennent les vagues), `tmer` et `t` Kelvin -> `sea_temp_c` (gardé dans
`[-3, 45]`) et `air_temp_c`, `ff` et `rafper` m/s -> `wind_speed_kmh` et `wind_gust_kmh`, `dd` -> `wind_from_deg` (nul par temps calme),
`pmer` Pa -> `pressure_hpa`. Une bouée dont le dernier relevé a plus de 3 heures (`max_age_hours`, un réglage à nous) est écartée. Elle
demande `VIGIE_METEOFRANCE_API_KEY` (une application du portail abonnée à `DonneesPubliquesObservation`) : sans elle, `status` vaut
`not_configured` et la source est dans `disabled_sources`. **Non vérifié :** la licence de cette API (voir `SOURCES.md`).

## Lieux de la côte (ports, cales, mouillages, sites de plongée, sites de baignade)

`GET /v1/sea/places` et `GET /v1/sea/places/{id}` lisent `app/data/sea-places.json.gz`, construit par `tools/build_places.py` ([ADR 0021](decisions/0021-sea-places-catalogue-from-open-data.md) (en anglais)).
Rien n'est lu auprès d'une source pendant que l'API tourne. Les sources, une par genre et complétée seulement là où elle manque : les ports du **Sandre** avec
une activité de plaisance (Licence Ouverte), plus les marinas d'OpenStreetMap dont aucun port du Sandre n'est à moins de 1,5 km ; les **cales**,
**mouillages**, **corps-morts déclarés** et **sites de plongée** d'OpenStreetMap (ODbL, `app/data/sea-places.NOTICE.md`) ; les **sites de
baignade** côtiers du fichier « Qualité des sites de baignade » que TACCT republie à partir des résultats du ministère de la Santé (Licence Ouverte 2.0).

Ce qui fait un lieu : la France métropolitaine avec la Corse, **à moins de 2 km du trait de côte d'OpenStreetMap** (un réglage à nous) ; les sites
de baignade sont ceux que le fichier dit côtiers, en métropole et dans les cinq départements d'outre-mer (Guadeloupe, Martinique, Guyane, La Réunion,
Mayotte : seul genre de lieu listé là-bas) ; une cale marquée
privée, fermée, réservée aux clients ou à la destination, et un mouillage ou un corps-mort marqué privé, sont écartés ; deux lieux d'un même genre distants de moins
de 150 m (cales) à 600 m (marinas) n'en font qu'un. Un lieu a `near`, la localité nommée la plus proche d'OpenStreetMap à moins de 6 km, qui est
calculée par Vigie (`derived`) et d'après laquelle une cale ou un mouillage sans nom est appelé (la plupart n'ont pas de nom). `quality` d'un site de baignade
est la classe de l'eau sur les quatre années 2021 à 2024, non l'eau d'aujourd'hui. `exposure` d'un site de baignade dit s'il donne sur la mer
ouverte, comme celui d'une plage (plus bas) : la réponse de la plage à côté, sinon celle de la même règle au point du site, gardée dans
`app/data/bathing-exposures.json` ([ADR 0131](decisions/0131-the-beaches-that-face-the-open-sea.md) (en anglais)). **Aucun tarif, aucune profondeur, aucun état ni aucune autorisation n'est donné** : aucune
source ne les dit ; un mouillage est une zone cartographiée, non une permission de mouiller. Les filtres (`type`, `near_lat`/`near_lon`/`radius_km`, `bbox`,
`q`, `limit`, `offset`) et la réponse sont dans la description OpenAPI. La réponse est la même pendant une journée.

`GET /v1/sea/communes` et `GET /v1/sea/communes/{id}` donnent les mêmes lieux par **commune** ([ADR 0130](decisions/0130-the-bathing-sites-and-ports-of-a-commune-in-one-answer.md) (en anglais)) :
les communes qui ont un site de baignade et, pour l'une d'elles, ses sites de baignade et ses ports en une seule réponse. La commune d'un site de
baignade est dans la référence de sa source ; son nom, son département et la commune de chaque port viennent de l'**API Découpage Administratif**
(Licence Ouverte 2.0), lue une fois par `tools/build_sea_communes.py`. Un port dont le point tombe dans l'eau reçoit la commune de la terre à moins de
500 m, et aucune quand il y en a deux. Chaque site de baignade a la plage de `GET /v1/beaches` la plus proche à moins de 300 m, ou `null`.

## Plages et domaines skiables

`GET /v1/beaches` et `GET /v1/ski/areas` lisent `app/data/beaches.json.gz` et `app/data/ski-areas.json.gz`, construits par
`tools/build_beaches_ski_areas.py` ([ADR 0049](decisions/0049-beaches-and-ski-areas-of-france.md) (en anglais)). Rien n'est lu auprès d'une source pendant que
l'API tourne.

**Plages** : les plages nommées de la **BD TOPO** de l'IGN (`detail_orographique` de nature `Plage`, Licence Ouverte 2.0, lues par le
WFS de la Géoplateforme), complétées par les `natural=beach` nommées d'**OpenStreetMap** que l'IGN n'a pas (ODbL,
`app/data/beaches.NOTICE.md`) : une plage OpenStreetMap à moins de 200 m d'une plage de l'IGN, ou à moins de 1,5 km d'une plage gardée de même nom
(comparée sans « Plage de », accents ni majuscules), est cette plage. Une plage étiquetée privée ou désaffectée, et le nom d'un
tronçon entier de côte que la BD TOPO range comme une plage (« Côte d'Opale », « Plages du Débarquement »), sont écartés. Le sont aussi une plage dont le nom dit
qu'elle n'existe plus ou n'est pas ouverte à tous (« Ancienne plage », « N'existe plus », « Accès réglementé »), et une plage loin de la mer sans
aucune eau de la BD TOPO à côté de son point (une surface de 1 ha ou plus à moins de 150 m, ou n'importe quelle eau à moins de 50 m ; dans un parc
d'attractions d'OpenStreetMap, seule la première compte) : un manège, un champ, un décor. Au bord d'un étang seulement (une eau dormante de moins de 3 ha, sans cours d'eau à moins de 50 m),
une plage est gardée quand un site de « Qualité des sites de baignade » est à moins de 1 km, ou quand OpenStreetMap dit `sport=swimming`. Seuls les territoires que la BD TOPO
couvre sont gardés (France métropolitaine avec la Corse, Antilles françaises, Guyane, La Réunion, Mayotte, Saint-Pierre-et-Miquelon).
`water` vaut `sea` à moins de 1 km de la limite terre-mer de l'IGN aux plus hautes eaux (`limite_terre_mer` de niveau `Plus hautes eaux`), `inland`
sinon, et `inland` aussi au bord d'un lac de 1 ha ou plus à plus de 300 m de cette limite, qui remonte les fleuves avec la marée ; la Grande plage de
Gâvres, à un peu plus de 1 km, est mise à `sea` à la main. Ces distances sont des réglages à nous.
`exposure` dit si une plage de mer donne sur la mer ouverte : `open`, `sheltered` (un lac marin, une lagune, une ria, une baie fermée), ou `null`
quand rien n'est sûr. Il est calculé d'après la forme de la même limite, et d'après les récifs d'OpenStreetMap aux Antilles, à La Réunion
et à Mayotte, jamais d'après le nom ; 451 plages, dont 56 outre-mer, en eau calme, ou peut-être, sur les photographies aériennes de l'IGN n'en ont pas ([ADR 0131](decisions/0131-the-beaches-that-face-the-open-sea.md) (en anglais)).

**Domaines skiables** : les `landuse=winter_sports` nommés d'OpenStreetMap avec un contour (une voie ou un multipolygone). Les remontées en service de la
BD TOPO (`transport_par_cable` : téléskis, télésièges, télécabines et téléphériques, autres remontées et tapis roulants ; pas les câbles de marchandises
ni les tyroliennes) dont le milieu est à l'intérieur d'un domaine sont ses remontées ; `foot_m` et `top_m` sont les altitudes la plus basse et la plus haute que l'IGN donne
aux points de ces remontées (`null` quand aucun n'en a, jamais une supposition). Un domaine à cheval sur la frontière ne compte que ses remontées françaises.
`distance_km` est la distance au bord du contour, `0` à l'intérieur. **Ni enneigement, ni ouverture, ni piste, ni suivi n'est donné** : aucune source ouverte
ne les dit ici. Les filtres et la réponse sont dans la description OpenAPI. La réponse est la même pendant une journée.

**Hors de France** ([ADR 0067](decisions/0067-beaches-and-ski-areas-outside-france.md) (en anglais)) : `app/data/beaches-abroad.json.gz` et
`app/data/ski-areas-abroad.json.gz`, construits par `tools/build_beaches_ski_areas_abroad.py` pour la Belgique, le Luxembourg, la Suisse,
l'Autriche, l'Italie, l'Espagne, Andorre, le Canada, l'Allemagne, le Portugal, la Grèce, la Croatie, les Pays-Bas, le Royaume-Uni, la
Norvège et les États-Unis (`country` de chaque plage et domaine ; les États-Unis demandés État par État, les 50 États et le district de
Columbia, pas les territoires comme Porto Rico).
Aucune donnée de l'IGN n'y existe : les plages, les domaines, les remontées (`aerialway`) et le trait de côte sont ceux d'OpenStreetMap,
demandés à Overpass **une question par pays** (les contours des domaines dessinés en relations dans une question de plus, par leurs
identifiants), et pour le trait de côte les
emprises des chemins du trait de côte du pays, puis **une question par case** de 2° qui contient une plage et se trouve à moins de 0,1° de
ces emprises (les plages des autres cases sont `inland` sans question ; une case qu'Overpass ne finit pas est redemandée en quatre), avec
une pause entre deux et chaque réponse gardée. `water` vaut `sea` quand Overpass trouve le contour (ou le point) de la plage à moins de 1 km
de `natural=coastline` ; deux plages de même nom à moins de 1,5 km n'en font qu'une (les noms comparés sur les lettres de toutes les
écritures, le grec compris). Une plage qui n'est pas au bord de la mer et qui est dessinée par un contour est écartée quand OpenStreetMap n'a aucune eau
à moins de 150 m de ce contour (une question de plus par pays, par les identifiants) ; celle qui n'est qu'un point est gardée. Les zones OpenStreetMap du Royaume-Uni, des Pays-Bas et de la Norvège contiennent des territoires qui ont leur
propre code ISO 3166-1 (des îles des Caraïbes et de l'Atlantique Sud, le Svalbard et Jan Mayen) : leurs lieux sont laissés de côté, sans recevoir le code du
pays. Les remontées d'un domaine sont les remontées
OpenStreetMap dont le milieu est à l'intérieur, quel que soit leur pays ; `foot_m` et `top_m` sont le sol à leurs extrémités dans le
**Copernicus DEM GLO-90** (un modèle de surface à 90 m), lu par le point d'accès d'altitude d'un serveur Open-Meteo à nous, 100 points par
question. Un lieu que les fichiers de France ont déjà n'est pas écrit une seconde fois. Les spots de surf d'OpenStreetMap (`sport=surfing`)
sont comptés par la construction et **pas servis** : les verdicts de surf ne sont pas étendus hors de France, parce que leur houle vient de
l'API gratuite d'Open-Meteo, `forbidden` pour un usage commercial dans `app/commercial.py`.

## Activités (verdicts à nous sur la prévision de surf, la marée et les vigilances côtières)

`GET /v1/activities/{id}?days=&wind_min_kn=&wind_max_kn=` (`app/services/activities.py`, [ADR 0016](decisions/0016-activity-verdicts-from-rules-of-ours.md) (en anglais))
donne, pour un spot de surf, un verdict heure par heure à partir de l'heure en cours pour 1 à 3 jours (2 par défaut) pour `surf`, `kite` (kite, wing, planche à voile),
`boat` et `shore_fishing`. **Il n'interroge aucun fournisseur de lui-même** : la houle et le vent sont les deux réponses que la page de surf lit
(`surf.fetch`), le lever et le coucher du soleil sont dans la réponse du vent, la marée est calculée (`tides.tides_at`), et les vigilances sont
`VigilanceService.for_point`, celles en cache de `GET /v1/vigilances` (`tests/test_activities.py` compte les requêtes).

`GET /v1/activities/overview?wind_min_kn=&wind_max_kn=` (`app/services/activities_overview.py`) est la même chose pour tous les spots à la fois. Il
lit les deux réponses de tous les spots de `GET /v1/surf/overview` (`SurfForecastCollector.fetch_all("swell")` et `("wind")`, les mêmes entrées de cache,
donc **aucune requête n'est ajoutée vers un fournisseur**), et appelle `for_point` une fois par spot, gardé cinq minutes (une source en échec laisse les
`warnings` de ce spot à `unknown` ; rien n'est plafonné là, et l'échec est redemandé à l'appel suivant). La réponse est calculée une fois par heure,
cinq minutes et plage de vent (`tests/test_activities_overview.py` compte les appels).

**Chaque seuil est à nous** et figure dans `rules` de chaque réponse. Ce qui est officiel : l'échelle de Beaufort (en nœuds, la borne basse de chaque
force : 1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64), la couleur d'une vigilance officielle, et le conseil de la SNSM sur le coefficient (100 et
plus est un danger). Un verdict est `good`, `possible` ou `poor`, le plus bas des critères de l'heure ; un critère dont la valeur est inconnue
ne compte pour rien et est montré avec un verdict `null`, sauf celui sans lequel une activité ne peut pas être jugée (le vent pour le kite et le
bateau, la basse mer et le vent pour la pêche à pied), qui rend le verdict `null`.

| Activité | Critère | `good` | `possible` | `poor` |
| --- | --- | --- | --- | --- |
| `surf` | part des points de la note de surf | 75 % et plus | 50 % et plus | moins (`null` avec moins de 3 critères notés) |
| `surf` | `swell_height` (houle primaire) | | | sous 0,5 m ou 4 m et plus (0 point), quoi que donnent les autres critères |
| `kite` | `wind` par rapport à la plage demandée (12 à 25 nœuds par défaut) | dedans | à moins de 3 nœuds | plus loin |
| `kite` | `gust_gap` (rafales moins vent moyen) | 5 nœuds ou moins | 6 à 8 nœuds | plus |
| `kite` | `wind_direction` | onshore, cross-shore | offshore (venant de la terre) | |
| `boat` | `wind_force` (Beaufort du vent moyen, nœuds arrondis) | 4 ou moins | 5 | 6 et plus |
| `boat` | `gust_force` (Beaufort des rafales) | 5 ou moins | 6 à 7 | 8 et plus |
| `boat`, `shore_fishing` | `sea_height` (hauteur significative des vagues) | sous 1,25 m | sous 2,5 m | plus |
| `shore_fishing` | `low_water` (milieu de l'heure précédant une basse mer) | à moins de 2 heures de celle-ci | | en dehors |
| `shore_fishing` | `coefficient` (estimé, de la marée qui descend vers cette basse mer) | 70 à 99 | 50 à 69, et 100 et plus | sous 50 |
| `shore_fishing` | `wind_force` | 5 ou moins | 6 | 7 et plus |

**Le jour** : `verdict` est le meilleur verdict parmi les heures de jour des 24 prochaines heures (une heure de nuit n'est jamais le verdict du jour) ;
`best_slot` la plus longue suite d'heures de jour consécutives à ce verdict, la première en cas d'égalité, aucune quand il est `poor` ; `detail` les critères
de la première heure du créneau, sinon de la première heure de jour. Sans la réponse du vent, il n'y a pas de jour, donc pas de verdict du jour.
**Les vigilances** de phénomène `coastal` (en France la vigilance vagues-submersion), non annulées, plafonnent les heures qu'elles recouvrent : le rouge rend
chaque verdict `poor` (`vigilance.red`), l'orange garde `boat` et `shore_fishing` à `possible` au mieux (`vigilance.orange`). Quand aucune source n'a
répondu pour le spot ou que l'appel a échoué, `vigilance.status` vaut `unknown` : rien n'est plafonné, et une liste vide n'est pas « rien à craindre ».
**La marée** est `tide.extremes` (pleines et basses mers) et `tide.coefficients_estimated`, comme `GET /v1/tides` ; là où le modèle n'a pas de maille
près du spot ou n'atteint pas les dates, `tide` vaut `null` et `shore_fishing` vaut `available: false`.

## Marées (calculées ; un fournisseur, REFMAR, pour les corriger)

`GET /v1/tides` et `GET /v1/tides/coast` calculent la marée : la somme de 34 cosinus, à partir des constantes des mailles FES2022b proches d'
une côte et d'une table des arguments astronomiques, toutes deux dans `app/data` ([ADR 0015](decisions/0015-tides-from-a-global-model.md) et
[ADR 0105](decisions/0105-tides-fes2022b-and-refmar-harmonics.md) (en anglais), `app/services/tides.py`). Là où un marégraphe REFMAR validé couvre le
point, `GET /v1/tides` (pas `/coast`) prend les constantes de ce marégraphe. Le modèle ne coûte aucun appel ni aucun quota, quel que soit le nombre de clients. **Une exception** : `GET /v1/tides?correct=true` (pas `/coast`, et pas par défaut) corrige le modèle
avec l'écart que le marégraphe REFMAR le plus proche (SHOM, Licence Ouverte 2.0) a mesuré, quand il y en a un à moins de 50 km
([ADR 0017](decisions/0017-tide-corrected-by-the-nearest-gauge.md) (en anglais), `app/services/tide_correction.py`, `app/collectors/refmar.py`) :

| Quoi | Cache | Requêtes |
| --- | --- | --- |
| Les mesures brutes des 14 dernières heures d'un marégraphe, `services.data.shom.fr/maregraphie/observation/json/{id}?sources=1` (une valeur par minute ; sa valeur la plus récente avait 3 à 20 minutes quand elle a été lue le 08/11/2026) | 15 minutes par marégraphe (la correction s'estompe sur 12 heures, donc un quart d'heure la change de quelques millimètres) ; la dernière réponse est servie quand REFMAR échoue | Une par marégraphe et par quart d'heure, quel que soit le nombre de clients, et seulement pour un marégraphe dont un client a demandé une marée corrigée : au plus 11 marégraphes, 1 056 par jour. Aucun quota publié ; compté dans `/v1/health` comme les autres (`shom_refmar`) |

`app/data/refmar-stations.json` : les 11 marégraphes avec leur décalage de référence par rapport au modèle, construit par `tools/measure_tide_correction.py`.

| Quoi | D'où cela vient | Coût |
| --- | --- | --- |
| `tides-fes2022b.npz` (9,1 Mo) et `tides-fes2022b-ocean.npz` (1,6 Mo) : les constantes de FES2022b près des côtes, et au large pour la carte | Décrits un par un dans [`app/data/README.md`](../app/data/README.md) (en anglais) | Lus une fois |
| `tides-harmonics-fr.json.gz` (26 Ko) : les constantes de 64 marégraphes REFMAR, 49 composantes chacun | [ADR 0105](decisions/0105-tides-fes2022b-and-refmar-harmonics.md) (en anglais) | Lu une fois |
| `tides-arguments.npz` (0,2 Mo) : le facteur nodal et la phase des 50 composantes tous les 10 jours, 2024 à 2045 | `tools/build_refmar_harmonics.py`, avec pyTMD 3.0.9 (corrections nodales FES) | L'API répond 422 hors de ces années : à reconstruire avant 2045 |
| `tides-calibration.json` : par station REFMAR, l'amplitude et le retard de la marée, gardés seulement là où ils ont réduit l'erreur sur des données non utilisées pour les ajuster | `tools/calibrate_tides.py` : observations brutes à la minute (`sources=1`) du 01/03/2026 au 27/10/2026, 16 jours par requête (31 permis), requêtes espacées de 1,5 s, une quinzaine par station, mises en cache, lancé à la main ; rien à l'exécution | N'est plus appliquée tant que les constantes des marégraphes sont embarquées (ADR 0105) |

- **Vérifié contre pyTMD** par l'outil de construction (7 lieux, 2026, 2035 et 2044 : 3,9 mm au plus) et par `tests/test_tides.py` (une fixture de la
  prédiction de pyTMD lui-même).
- **La correction mesurée** par `tools/measure_tide_correction.py` à partir des mêmes téléchargements ([rapport](measurements/tide-correction-2026-11.md) (en anglais)).
- **Mesuré contre la mer** par `tools/measure_tides.py`, qui interroge REFMAR (une requête par 16 jours et par marégraphe) et NOAA CO-OPS
  (deux par station) une fois et garde les réponses dans un dossier de cache ([rapport](measurements/tides-2026-10.md) (en anglais)). L'API ne les interroge jamais.
- **Réponses** : `Cache-Control: public, max-age=300`. `/v1/tides` calcule la courbe chaque minute sur la fenêtre et un jour autour
  (quelques dizaines de millisecondes) ; `/v1/tides/coast` calcule au plus `limit` mailles toutes les 5 minutes sur 39 heures, et garde les 64 dernières
  réponses pendant cinq minutes.
  `tide_without_waves` de `/v1/beaches/tides` nomme les plages et sites de baignade dont les vagues ne sont pas connues et où la marée vaut
  tout de même, d'après la forme de la limite terre-mer de l'IGN (`tools/build_tide_reach.py`, [ADR 0139](decisions/0139-the-tide-without-the-waves.md) (en anglais)).

## Le ciel : les éclipses solaires

`GET /v1/sky/eclipses`, `GET /v1/sky/eclipses/{date}` et `GET /v1/sky/eclipses/{date}.geojson`. **Aucune requête à l'exécution** : le catalogue de la NASA
et les éléments de Bessel des 224 éclipses solaires de 2001 à 2100 sont fournis (`app/data/solar-eclipses.json.gz`, 31 KB), construits une fois par
`tools/build_eclipses.py` à partir de la table du Five Millennium Canon (la liste, les codes de type de la NASA) et de la page des éléments de Bessel de chaque
éclipse (les éléments, delta-T, gamma, magnitude, éclipse maximale : les valeurs qu'utilisent les tables de trajectoire et les cartes de la NASA ; le fichier du canon a été fait en
2006 avec un delta-T plus ancien, 76,0 s pour 2027 contre 71,7 s sur la page, ce qui décale chaque heure de 4 secondes).

| Quoi | Comment | Cache | Requêtes |
| --- | --- | --- | --- |
| La liste (`/v1/sky/eclipses`) | Valeurs de la NASA ; avec un lieu, ses circonstances locales pour chaque éclipse, calculées à partir des éléments (Explanatory Supplement, Meeus) dans un thread | aucun nécessaire (quelques millisecondes par éclipse) | aucune |
| Une éclipse (`/v1/sky/eclipses/{date}`) | La même chose, le disque en 60 instants du premier contact au dernier, et les nuages de l'heure du maximum | aucun | **Seulement** quand le maximum est dans les 48 prochaines heures : la nébulosité horaire de la requête journalière d'Open-Meteo (MET Norway quand elle échoue), la même que `/v1/point` et les aurores, partagée pour la même maille. |
| La carte (`.geojson`) | Une grille de 0,5 degré de la part masquée (bandes, niveaux à nous), les empreintes de l'ombre toutes les 20 s (trajectoire), l'axe toutes les 30 s (ligne centrale), dessinée dans un thread en environ 0,7 s | les 4 dernières cartes, en mémoire | aucune |

La méthode et sa vérification contre la table de trajectoire de la NASA du 02/08/2027 (0,2 s sur les heures, 0,12 km sur les limites) et contre astronomy-engine :
[la mesure](measurements/eclipse-2027-08-02.md) (en anglais).

## Le ciel : la lune d'un point

`moon` de `GET /v1/point` avec `compact=false` (absent de la réponse compacte). **Aucune requête** : les passages de la lune au-dessus du
lieu, de la veille à 15 jours, sont calculés par Vigie avec `astronomy-engine` (MIT, comme le soleil et la lune des aurores), au niveau de
la mer, réfraction comprise, dans un fil (environ 25 ms pour 16 passages), et gardés pour le jour UTC par lieu arrondi à 0,01 degré
(quelques secondes sur les heures ; cache en mémoire, 512 lieux). Un passage est repéré par son passage au méridien : son lever est cherché
en arrière et son coucher en avant, chacun à 0,7 jour au plus, de sorte qu'un passage qui finit le lendemain reste un seul passage et
qu'un jour sans lever ou sans coucher ne demande rien de particulier ; un passage au méridien sous l'horizon n'est pas un passage, une lune
encore levée à 0,7 jour n'a pas de lever ou pas de coucher (`null`, grand nord ou grand sud). Au méridien : sa hauteur, sa part éclairée,
si elle croît, et le côté d'où elle est éclairée vue du lieu (`bright_limb_deg`, en degrés dans le sens des aiguilles d'une montre depuis
le haut du disque : l'angle de position du limbe éclairé de Meeus, ch. 48, tourné de l'angle parallactique, 0 ou 180 degrés au méridien),
pour qu'un dessin la montre comme on la voit : à droite pour une lune croissante en France, à gauche en Nouvelle-Calédonie.

Vérifié contre la série courte de la lune de Meeus (Astronomical Algorithms, ch. 47) sur 2027 en cinq lieux (Biarritz, Lille,
Pointe-à-Pitre, Saint-Denis de La Réunion, Nouméa ; 353 passages chacun) : lever et coucher à moins de 0,7 minute, hauteur au méridien à
0,1 degré, part éclairée à 0,1 point (`tests/test_moon.py` garde un passage de chaque et les jours sans lever ou sans coucher).

## Conseils aux voyageurs

Les conseils aux voyageurs de cinq ministères étrangers (`app/collectors/travel.py` ; licences et crédits dans [`SOURCES.md`](../SOURCES.md) (en anglais), « Travel
advice »). Chaque ministère est lu **en bloc** : une réponse (ou quelques-unes) contient toutes les destinations, donc le coût ne croît ni avec les
destinations ni avec les clients.

| Source | Ce qui est lu | À quelle fréquence, et pourquoi | Requêtes |
| --- | --- | --- | --- |
| **FCDO** (`travel_gb`), API de contenu de GOV.UK | L'index (`/api/content/foreign-travel-advice`, 300 kB, `ETag`), puis **seulement les pages dont la version est plus récente que celle gardée** (`/api/content/foreign-travel-advice/<page>`, environ 66 kB chacune ; l'index et la page portent la même date, vérifié sur les 226 pages le 28/10/2026). | L'index chaque heure, de façon conditionnelle (un `304` quand rien n'a changé). Les pages gardées survivent à un redémarrage (table `travel_pages`), donc les 226 pages (15 Mo) ne sont lues qu'une fois dans la vie d'une base de données, l'une après l'autre, à 0,2 s d'écart (l'API de contenu en permet 10 par seconde). | 24 requêtes d'index par jour (surtout des `304`) et les pages modifiées : 6 dans les 24 heures avant le 28/10/2026 20:48 UTC, 35 en 7 jours (environ 0,4 Mo par jour). |
| **Department of State** (`travel_us`) | `cadataapi.state.gov/api/TravelAdvisories` : chaque conseil avec son texte (490 kB, 103 kB compressés en gzip sur le réseau). | Chaque heure ; la réponse n'a pas de validateur (`Cache-Control: no-cache`) : lue en entier. | 24 par jour, environ 2,5 Mo sur le réseau. |
| **Global Affairs Canada** (`travel_ca`) | `index-updated.json` (195 kB, `ETag` et `Last-Modified`) : chaque destination et son niveau en anglais et en français. Le texte d'une destination, `cta-cap-<code>.json` (283 kB pour le Mexique : il contient aussi les ambassades), **seulement quand cette destination est demandée**. | L'index chaque heure, de façon conditionnelle. Le texte d'une destination six heures, puis de façon conditionnelle. | 24 par jour (un `304` quand rien n'a changé), plus une par destination demandée toutes les 6 heures. |
| **Smartraveller** (`travel_au`) | `destinations-export` : chaque destination avec ses textes (298 kB, 52 kB compressés en gzip ; régénéré toutes les 15 minutes, `ETag`). | Chaque heure, de façon conditionnelle. | 24 par jour quand activé ; **désactivé par défaut** depuis le 22/11/2026 (`VIGIE_ENABLE_SMARTRAVELLER=1`) : la protection de son serveur ne répond ni au client TLS de l'image ni aux adresses des hébergeurs. |
| **NederlandWereldwijd** (`travel_nl`) | `/v2/.../traveladvice?output=json&rows=200`, puis `offset=200` : chaque destination avec son résumé « In het kort » (177 kB et 25 kB ; pas de validateur). La page d'une destination n'est pas lue : le résumé est le texte servi. | Chaque heure. | 48 par jour. |

**Le rythme des sources.** Les réponses enregistrées du 28/10/2026 (versions datées des dernières 24 heures / 7 jours) : le FCDO 6 / 35, le Canada
6 / 27, Smartraveller environ 7 / 20 (ses dates n'ont pas de fuseau horaire), les Pays-Bas 1 / 25, le Department of State 0 / 13. Un conseil
reste des semaines : une heure de retard est le compromis (`TTL_S`).

### De quel pays parle un conseil

Chaque ministère nomme ses destinations à sa façon ; la conversion en ISO 3166-1 alpha-2 est la nôtre (`app/collectors/travel_codes.py`) :
la `Category` du Department of State est un code FIPS (`IZ` est l'Irak), donc l'alpha-3 de l'adresse du conseil est lu
(`destination.irq`) ; le FCDO et Smartraveller ne donnent qu'un nom de page, cherché dans une table de leurs pages ; le Canada donne de l'alpha-2 (et
`PT-20`, les Açores, et `IC`, les Canaries, qui deviennent le Portugal et l'Espagne) ; les Pays-Bas donnent de l'alpha-3 (et `XKX`, `BQ-BO`,
`BQ-SA`, `BQ-SE`). La table alpha-3 est la liste M49 de l'ONU, plus `TWN` et `XKX`. Une destination qu'aucune table ne connaît n'est **pas placée**, jamais
devinée. Un conseil sur une partie d'un pays (les « Gaza » et « The West Bank » américains, les « Azores » canadiens) est un conseil de ce
pays sous son propre titre ; une page sur plusieurs territoires (les « Cook Islands, Tokelau and Niue » du FCDO) est le conseil de chacun.
Trois codes n'ont pas de frontière dans `app/data/countries.geojson.gz` (Bonaire, Saint-Eustache et Saba `BQ`, Svalbard et Jan Mayen `SJ`,
Tokelau `TK`) : leur conseil est servi, et ne peut pas être dessiné.

### Les niveaux, et l'échelle commune (à nous)

Le niveau de chaque ministère est servi dans ses propres mots (`level_texts`) et, là où son échelle est numérotée ou ordonnée, comme son échelon (`level`, 1 à 4) :

| Ministère | Échelon 1 | Échelon 2 | Échelon 3 | Échelon 4 | Où il est lu |
| --- | --- | --- | --- | --- | --- |
| Department of State | Level 1: Exercise Normal Precautions | Level 2: Exercise Increased Caution | Level 3: Reconsider Travel | Level 4: Do Not Travel | Le titre du conseil (`Iraq - Level 4: Do Not Travel`) |
| Global Affairs Canada | Exercise normal security precautions | Exercise a high degree of caution | Avoid non-essential travel | Avoid all travel | `advisory-state` 0 à 3, formulé dans `advisory-text` (anglais et français ; « (with regional advisories) » ajouté quand `has-regional-advisory` vaut 1) |
| Smartraveller | Exercise normal safety precautions | Exercise a high degree of caution | Reconsider your need to travel | Do not travel | `field_overall_advice_level` (tout autre mot : aucun échelon) |
| NederlandWereldwijd | groen | geel | oranje | rood | La phrase propre du résumé (« De kleurcode van het reisadvies voor Réunion is groen. »), seulement quand le résumé nomme une seule couleur : 155 sur 226 le 28/10/2026 ; les autres en nomment plusieurs (une couleur par région), et n'ont aucun échelon pour toute la destination |
| FCDO | (pas d'échelle numérotée) | | | | `alert_status` : `avoid_all_but_essential_travel_to_parts`, `avoid_all_travel_to_parts`, `avoid_all_but_essential_travel_to_whole_country`, `avoid_all_travel_to_whole_country`, ou aucun |

**L'échelle commune** permet de comparer les ministères. Elle est à nous, elle n'est **pas un niveau officiel**, et chaque conseil qui la porte le dit
(`common_min`, `common_max` dans `derived`) : 1 précautions normales, 2 prudence accrue, 3 éviter les voyages non essentiels, 4 éviter tout voyage.
Les quatre échelles numérotées ci-dessus s'y alignent échelon pour échelon. Les statuts du FCDO donnent une fourchette, parce qu'il n'a pas d'échelon pour « normal » ni pour « prudence » :
déconseiller tout voyage dans tout le pays donne 4 ; déconseiller tout voyage sauf essentiel dans tout le pays donne 3 ; sans statut pour tout le
pays, 1 à 2 quand il n'y a aucun statut, et **1 jusqu'au statut le plus strict pour des parties** sinon (un statut pour des parties ne dit rien
du reste du pays : en Ukraine, le 28/10/2026, les deux statuts pour des parties couvrent toute la carte). Un conseil néerlandais qui nomme plusieurs
couleurs, un niveau en mots qu'aucune table ne connaît, et un statut du FCDO inconnu ne donnent aucun échelon commun (`null`).

### Menaces sanitaires (ECDC)

`app/collectors/health.py` lit trois flux RSS de l'ECDC, chacun avec les dix derniers éléments : les mises à jour épidémiologiques
(`taxonomy/term/1310`, 6,8 kB), les évaluations des menaces et des risques (`1295`, 9,0 kB) et le rapport hebdomadaire Communicable disease threats
(`1505`, 8,9 kB). Chacun répond `ETag` et `Last-Modified` et une requête conditionnelle a reçu `304` (mesuré le 28/10/2026). Ils
sont demandés **chaque heure, de façon conditionnelle** : 72 requêtes par jour, surtout des `304`. L'ECDC publie un rapport par semaine (le vendredi) et quelques
mises à jour et évaluations par mois (le 28/10/2026, les dix dernières mises à jour couvraient sept mois) : une heure de retard est le compromis. Un
élément garde le titre, le résumé (HTML, tel que donné), la date et le lien de l'ECDC. **Les pays d'un élément sont à nous** : les flux n'en nomment aucun, donc
`app/services/health.py` cherche les noms anglais des pays (ceux de `app/data/countries.geojson.gz`, et les quelques autres
noms de `ALIASES`) dans le titre et le résumé, mots entiers avec leurs majuscules, le plus long d'abord (« Guinea-Bissau » n'est pas
« Guinea ») ; `countries` est listé dans `derived`.

### Menaces sanitaires (CDC)

`app/collectors/health_cdc.py` lit un flux RSS du CDC américain, ses Travel Health Notices
(`https://wwwnc.cdc.gov/travel/rss/notices.xml`) : les 25 derniers avis, 22,2 ko, **5,0 ko compressés** (mesuré le 01/12/2026). Il ne
répond **ni `ETag` ni `Last-Modified`** (`Cache-Control: no-cache`), et une requête avec `If-Modified-Since` a reçu `200` avec tout
le corps : rien ne peut être demandé de façon conditionnelle aujourd'hui, donc le collecteur envoie une requête simple, et
utiliserait un validateur si le serveur en donnait un un jour (un test le fixe). Le CDC ajoute quelques avis par mois (les 25
derniers couvrent 18 mois, six sont datés des quatre semaines avant le 01/12/2026) : le flux est demandé **toutes les 6 heures**,
soit **4 requêtes et environ 20 ko sur le réseau par jour** (89 ko décodés), quel que soit le nombre de clients ; six heures de
retard est le compromis. La réponse enregistrée est `tests/fixtures/health/cdc_notices.*`. Le flux répond `Content-Type: text/html`
pour un corps XML : le corps est lu quel que soit son type.

**Ce qui est gardé d'un élément : son titre tel que donné, le niveau (de 1 à 4, lu dans le `Level N` qui commence le titre : rien
n'est deviné quand un titre n'en a pas), sa date et son lien. Jamais la `description`** : elle n'est ni lue, ni gardée, ni envoyée,
parce que le CDC dit qu'une part du contenu de ses sites appartient à des tiers et qu'un avis ne dit pas laquelle (`SOURCES.md`). Les
mots du CDC pour chaque niveau (1 « Practice Usual Precautions », 2 « Practice Enhanced Precautions », 3 « Reconsider Nonessential
Travel », 4 « Avoid All Travel ») sont ceux de sa page des avis, lue le 01/12/2026. Le niveau est l'échelle du CDC, de 1 à 4, pas celle
des ministères (il n'est pas comparé avec elles). **Les pays d'un avis sont à nous** : le flux n'en nomme aucun, donc
`app/services/health.py` cherche les noms anglais des pays dans le titre seul, comme pour l'ECDC ; `countries` et `level` sont listés
dans `derived`.

## Volume d'appels

NASA FIRMS n'ajoute rien quand personne n'interroge les routes de feux, et quand quelqu'un le fait, 86 requêtes et environ 56 Mo par jour avec un rafraîchissement d'une heure, sans clé et sans transaction (la première version coûtait 60 lectures mondiales, 2 160 transactions et environ 170 Mo : voir « Feux actifs »).

Les services du registre de l'OMM ajoutent, par service lu, 240 requêtes par jour (une requête conditionnelle toutes les 6 minutes), les documents
une fois chacun et le registre une fois par jour : 2 010 requêtes et 10,6 Mo par jour pour les 7 services lus par défaut, 36 924 et 51 Mo avec
`VIGIE_WMO_SOURCES=all` et un point suivi dans chacun des 94 pays (voir « Les services du registre de l'OMM »).

Un rafraîchissement n'a lieu que quand quelqu'un demande après le TTL, donc les appels par jour d'une maille sont
`86400 / TTL` au plus, quel que soit le nombre de clients. Avec les TTL ci-dessus, par maille et par jour :
au plus 96 requêtes « maintenant » de la prévision (15 minutes) et 24 requêtes journalières (1 heure), 24 appels de qualité de l'air
(1 heure), 24 appels marins (1 heure) et 4 appels de débit de rivière (6 heures). Une position GPS ajoute
ces appels (marin et débit de rivière quand ils sont demandés) ; deux positions dans la même maille les partagent.
Les flux de dangers ajoutent un appel par flux et par TTL (au plus 1 440 par jour pour USGS et EMSC, qui ont le
TTL le plus court ; le planificateur seul les rafraîchit toutes les 90 s, 960 par jour ; les séismes ressentis d'EMSC, 300 s, au plus 288 par jour et environ 0,8 Mo, 2,8 ko chacun comme enregistré le 2026-12-01). `GET /v1/earthquakes` (les séismes près d'une position, lu par l'intégration Home Assistant à chaque relève) lit les mêmes flux derrière le même cache et l'historique dans SQLite : il n'ajoute aucun appel, quel que soit le nombre de clients, et n'interroge aucun fournisseur météo. Les sources de tempêtes et de tsunamis ajoutent un appel conditionnel par durée de cache : tsunami.gov 960 par jour depuis le planificateur (1 393 avec 1 000 clients ; toutes sauf la première en `304` de 239 octets) le NHC 240 (286) et le JTWC 138, plus un document par nouveau bulletin, un lot par nouvel avis et un texte par nouvel avis du JTWC (voir « Tempêtes et tsunamis »). Les vigilances officielles ajoutent un appel par flux MeteoAlarm toutes les 180 s, seulement pour les pays nécessaires
(320 par jour et par flux quand le planificateur le garde frais ; aucun pour le NWS, dont la réponse est celle des dangers), et les services nationaux un appel par durée de cache qui leur est propre pour les pays nécessaires (DWD 480 par jour, surtout des `304` ; ECCC et MetService 240 ; Vigicrues 88 coups d'œil à une image et 4 lectures du flux un jour calme, 240 et 4 en cas de crue ; voir plus haut). [`run.fr.md`](run.fr.md#appels-aux-sources) donne les appels
par jour mesurés par une simulation de 1 000 clients sur 50 points, avant et après les TTL, les grilles et le
budget.

### Poids des appels Open-Meteo

Open-Meteo compte des « API calls », non des requêtes HTTP : une requête qui demande plus de 10 variables ou plus
de 2 semaines de données compte pour plusieurs, avec des comptes fractionnaires
([tarifs](https://open-meteo.com/en/pricing) : « a request for 2 weeks of data with 15 weather variables
will be calculated as 1.5 API calls » ; [blog](https://openmeteo.substack.com/p/weather-data-for-multiple-locations) :
poids = lieux x jours / 14 x variables / 10, les variables étant la somme des variables horaires, journalières et
courantes). L'API applique `max(1, variables / 10) x max(1, days / 14)` par lieu
(`app/collectors/weights.py` ; les variables à 15 minutes sont comptées aussi, ce qui ne peut que surestimer).
La limite de 10 000 appels par jour est une limite sur ce poids, non sur le nombre de requêtes.

Open-Meteo multiplie les variables d'une requête par le nombre de modèles avant de calculer le poids (dans son code source,
`ForecastapiController.swift` et `ForecastApiResult.swift`, `calculateQueryWeight`) : les deux températures de huit modèles pèsent 1,6, non 1,0
([ADR 0010](decisions/0010-forecast-model-blend.md) (en anglais)). La règle fait de même (une requête sans `models` est un modèle, le `best_match`).
Chaque requête de l'API nomme un modèle au plus : la prévision demande le `best_match`, et aux Pays-Bas et dans l'ouest de l'Allemagne aussi DWD ICON-D2 par son nom, dans une
requête à part qui pèse ce que pèse la même requête du `best_match` ([ADR 0071](decisions/0071-icon-d2-named-in-the-netherlands.md) (en anglais)).
La chance de pluie de la France est demandée elle aussi à ECMWF par son nom, à une instance auto-hébergée seulement : elle ne pèse jamais sur le
quota de l'API publique ([ADR 0119](decisions/0119-the-european-chance-of-rain-in-france.md) (en anglais)).

| Requête | Variables | Jours | Poids |
| --- | --- | --- |
| Prévision, en une seule requête (avant) | 10 actuelles + 1 à 15 minutes + 7 journalières = 18 | 10 | **1,8** |
| Prévision, partie « maintenant » (après) | 10 actuelles + 1 à 15 minutes = 11 | défaut | **1,1** |
| Prévision, partie « journalière » (après) | 7 journalières, puis 9 journalières + 1 horaire (la nébulosité), puis 8 journalières + 2 horaires (le code météo, demandé à l'heure et non plus au jour, ADR 0127) = 10 | 10, puis 14 | **1,0** |
| Prévision, partie « horaire » (`compact=false`, gardée 6 heures) | 17 horaires, puis 18 (l'isotherme 0), puis de nouveau 17 et l'isotherme 0 de GFS dans une requête à part, une par maille (ADR 0103) | 72 + 24 heures, puis 14 jours + 24 heures, puis 14 jours + 48 heures (hier en entier, ADR 0141) (la pluie de `rain_hourly`, les nuages et le rayonnement de `sky_hourly`, la température de `temp_hourly`, le code météo de `code_hourly`) ; l'isotherme 0 78 + 24 heures | 1,7, puis 1,8, puis **1,7 + 1** |
| Qualité de l'air | 6 actuelles | défaut | 1,0 |
| Débit de rivière | 3 journalières | 7 | 1,0 |
| Marine | 9 actuelles | défaut | 1,0 |

La prévision est la seule requête de plus de 10 variables (la partie horaire de `compact=false` mise à part). Chacune de ses 18 variables est utilisée (la
trame ou les routes JSON), donc aucune n'a été abandonnée : ramener une requête au poids 1,0 aurait coûté 8
champs. La scinder n'abaisse pas le poids d'un rafraîchissement des deux parties (comptes fractionnaires : 1,1 + 1,0 =
2,1 au lieu de 1,8), mais les deux parties sont rafraîchies à leur propre rythme : les conditions
actuelles et la pluie à 15 minutes toutes les 15 minutes (11 variables), la prévision journalière toutes les heures
(10 variables, 14 jours). Par maille et par jour : 96 x 1,8 = 173 avant, 96 x 1,1 + 24 x 1,0 = 130
après (-25 %) à fraîcheur égale des conditions actuelles. Une maille des Pays-Bas coûte le double (260, et 2 x 4 x 1,8 = 14,4
pour les heures de `compact=false`) : chaque partie est demandée au `best_match` et à ICON-D2, avec les mêmes durées de vie.

### Budget d'appels

Chaque requête que l'API envoie à l'API propre d'un fournisseur est comptée (appels, et poids pour Open-Meteo) sur une fenêtre glissante de 24
heures et rapportée par `GET /v1/providers` (`calls_24h`, `weight_24h`, `quota`). Une requête à l'instance Open-Meteo auto-hébergée
ne l'est pas : elle est à nous et hors du quota public, donc comptée à part (`self_hosted.calls` de la santé, depuis le démarrage, et la
série `vigie_api_open_meteo_self_hosted_calls_total`), et une source que l'instance répond seule affiche `calls_24h` 0 tant qu'elle
fonctionne. Comptées dans `calls_24h`, ces lectures (environ 57 000 le 18/12/2026) feraient plusieurs fois le budget quotidien de l'API
publique et lui feraient refuser les requêtes qu'on lui adresse en repli. Il en va de même pour la carte de la pluie des six prochaines
heures quand la passerelle tient l'étape : aucune requête ne part au portail, donc aucune n'est comptée ; les étapes sont comptées à part selon l'endroit où elles ont été
lues (`vigie_api_rain_nowcast_frames_total{source="gateway|portal"}`). Un fournisseur qui
**publie un quota** a aussi un budget ; les quotas sont déclarés en un seul endroit,
`app/collectors/budget.py` (`QUOTAS`), et listés avec leur page source dans [`SOURCES.md`](../SOURCES.md) (en anglais) :
Open-Meteo (un quota pour ses quatre API : prévisions, qualité de l'air, débit de rivière, marine), MET Norway,
RainViewer et ECCC (une ligne de la politique d'usage de 86 400 requêtes par jour : un seuil pour prévenir ECCC, gardé quand même comme une limite) en ont un. NASA FIRMS en a un aussi pour son API de zone, en transactions : 5 000 en 10 minutes, et une lecture mondiale d'un jour pèse 36 (cette API ne lit celle-là qu'en repli, avec une clé ; les fichiers statiques ne pèsent rien). NOAA NWS a une limite qui « is not public information », et USGS, EMSC, GDACS,
USGS Volcano, NOAA SWPC, le NHC, le JTWC, les centres de tsunami, MeteoAlarm, le DWD, MetService et Vigicrues n'en publient aucune : pas de budget pour eux (**non vérifié**), leurs appels sont seulement comptés. Parmi les sources de conseils aux voyageurs, l'API de contenu de GOV.UK en publie une (10 requêtes par seconde et par client, `travel_gb`) ; les quatre autres n'en publient aucune qu'on ait trouvée, et l'ECDC (`health_ecdc`) et le CDC (`health_cdc`) non plus. Les services du registre de l'OMM n'en publient pas non plus ; l'ensemble a un plafond de 50 000 requêtes par jour (`wmo_swic`), qui est le nôtre et non une limite publiée.

Le budget laisse passer 90 % de chaque limite (`VIGIE_BUDGET_FRACTION`) : une marge pour un autre programme sur
la même adresse IP et pour l'écart entre ce compte et celui du fournisseur. Une requête qui
le dépasserait n'est **pas envoyée** : le collecteur sert son cache, même expiré, et les réponses qui
portent ces données le disent (`weather_source` se termine par `(stale cache)` et `weather_fallback_active` vaut
true ; `stale: true` et `fetched_age_s` sur `air_quality`, `flood_risk` et `marine` ; `current_age_s` et `daily_age_s` dans
`/v1/point`). Une réponse expirée vaut pour maintenant 6 heures au plus, le plafond des dangers : au-delà, `current` est nul et un
avertissement de la mer ou de l'air ne relève plus `local_alert_level`. Au-delà de 24 heures, les blocs de l'air, des rivières et de la mer
sont nuls. Les jours à venir sont gardés quel que soit leur âge, les jours passés jamais. Ces plafonds sont les nôtres. Sans rien en
cache, la donnée est inconnue. La météo fait exception : MET Norway est interrogé en premier (pas de quota journalier, 20 requêtes par seconde),
et l'entrée expirée d'Open-Meteo n'est servie que quand MET Norway n'a pas de réponse fraîche ; la qualité de l'air, le débit
de rivière et la marine n'ont pas de relais et gardent leur entrée expirée, marquée périmée. Le budget se libère à mesure que la fenêtre
glisse, et une requête refusée n'est pas un échec du fournisseur : le disjoncteur ne la voit pas. Un appelant derrière un proxy
utilise au plus un cinquième du budget d'un fournisseur interrogé lieu par lieu (`VIGIE_CALLER_SHARE`, 65 % d'une limite de moins
d'une heure (40 % pour la sécheresse)), avec les mêmes réponses au-delà : [`architecture.fr.md`](architecture.fr.md).
La limite mensuelle d'Open-Meteo (300 000 appels) est la limite journalière sur 30 jours et n'est pas suivie
séparément. Une redirection suivie par le client HTTP n'est pas comptée.

## Bulletins d'avalanche (CAAML v6, BRA de Météo-France et NVE)

Les bulletins officiels d'avalanche de neige (`GET /v1/avalanches` et `PointResponse.avalanche`) ne couvrent que des régions dont les conditions de réutilisation des données ouvertes sont directement vérifiées :

* **Suisse et Liechtenstein (`slf_avalanche`, SLF) :** `https://aws.slf.ch/api/bulletin/caaml/en/geojson` (CC BY 4.0, [SLF Data Service](https://www.slf.ch/en/services-and-products/slf-data-service/)). Chaque jour à 17:00 CET/CEST (avec des mises à jour à 08:00 en hiver quand le danger est ≥ 3 et des mises à jour non programmées lors de chutes de neige importantes). Chaque objet GeoJSON intègre directement son polygone de zone de vigilance et couvre les micro-régions suisses `CH-*` ainsi que le Liechtenstein (`CH-3311`).
* **Euregio Tyrol, Tyrol du Sud, Trentin (`euregio_avalanche`, Avalanche.report) :** `https://static.avalanche.report/bulletins/latest/EUREGIO_en_CAAMLv6.json` (CC BY 4.0 DEED, [Avalanche.report Open Data](https://avalanche.report/content/more/open-data/en.html)). Mis en correspondance hors ligne avec 108 polygones de micro-régions EAWS fournis dans `app/data/eaws-euregio-regions.geojson.gz` (CC0 1.0 Universal, `gitlab.com/eaws/eaws-regions`).

* **Massifs français (`meteofrance_bra`, BRA de Météo-France) :** `https://public-api.meteofrance.fr/public/DPBRA/v1/massif/BRA?id-massif=<code>&format=xml` (Licence Ouverte 2.0, [jeu de données](https://www.data.gouv.fr/datasets/archive-des-bulletins-avalanches), une clé dans `VIGIE_METEOFRANCE_API_KEY` envoyée dans l'en-tête `apikey`). Les 35 massifs (Alpes `1`-`23`, Corse `40`-`41`, Pyrénées `64`-`74`) sont mis en correspondance hors ligne avec `app/data/meteofrance-bra-massifs.geojson.gz` (`tools/build_bra_massifs.py`), donc un point coûte au plus une requête, pour son propre massif, gardée 30 minutes en cache (35 requêtes distinctes au grand maximum, très en dessous des 50 par minute du forfait). Les dates du XML ne portent pas de fuseau : ce sont des heures de Paris, converties en UTC. Le bulletin garde le texte français de Météo-France avec ses sauts de ligne ; le libellé EAWS d'un niveau et le type de problème d'une situation avalancheuse typique (`SitAvalTyp` : `1` neige fraîche, `2` plaque à vent, `4` neige humide vérifiés sur des bulletins en direct, `3` couches fragiles persistantes et `5` avalanche de glissement **non confirmés**, `6` « pas de situation dominante » ignoré) sont dérivés. Le tableau météo, l'enneigement et la neige fraîche du bulletin sont servis aussi (`massif_weather`, `massif_snow_cover`, `massif_fresh_snow` ; les trois étaient dans chacun des 35 bulletins du 31 décembre 2026), tels que le [descriptif du fichier](https://donneespubliques.meteofrance.fr/client/document/descriptif_bulletinrisqueavalanche_formatxml_20231026_309.pdf) de Météo-France les définit : le vent (km/h) à deux altitudes du massif, l'isotherme 0 °C et la limite pluie-neige toutes les 6 heures (`-1`, temps sec, donne null) ; le début de l'enneigement continu et les hauteurs (cm) par altitude en versants nord et sud ; la fourchette de neige fraîche (cm) de 06:00 UTC à 06:00 UTC, quatre jours analysés et deux prévus. Ce sont des valeurs pour tout un massif, jamais pour une piste ou une station. Non dit par la source, donc **non confirmé** : si le vent est un vent moyen ou une rafale, et si la date d'une neige fraîche est le début ou la fin de ses 24 heures. Une limite à `0` (vue sur un versant sans neige) donne null, comme toute valeur absente ou impossible. Sans la clé, la source est désactivée (`disabled_sources` de `GET /v1/health`) et un point dans un massif répond `status: unavailable` plutôt que `outside_coverage`.

* **Norvège et Svalbard (`nve_avalanche`, NVE, varsom.no) :** `https://api01.nve.no/hydrology/forecast/avalanche/v6.3.2/api/Warning/All/2/<today>/<tomorrow>` (licence norvégienne des données publiques ouvertes, NLOD, avec le crédit « Varsler fra Snøskredvarslingen i Norge og www.varsom.no », [documentation de l'API](https://api.nve.no/doc/snoeskredvarsel/) ; NVE ne précise pas la version de la licence, la 2.0 est la plus récente sur [data.norge.no](https://data.norge.no/nlod/en/2.0)). Une requête répond les bulletins des 46 régions de prévision pour les deux jours, en anglais (`2`), environ 130 Ko en hiver : c'est la seule requête, pour toute la Norvège, gardée 30 minutes en cache (la réponse n'a pas d'`ETag`), faite seulement quand un client demande un point dans une des régions ; aucun quota n'est publié. La région d'un point est trouvée hors ligne avec les contours de NVE, `app/data/nve-avalanche-regions.geojson.gz` (`Region/0` de la même API, sous la même licence ; `tools/build_nve_regions.py`) ; une région des contours que la réponse de NVE ne nomme pas donne `status: unavailable`, et `tools/check_live_feeds.py` échoue quand les régions changent. **Rythme :** un bulletin par jour et par région, écrit l'après-midi de la veille (ceux du 10 mars 2026 ont été publiés à 15:34, heure norvégienne, le 9 mars, ceux du 11 mars l'après-midi du 10 mars) ; les 24 régions « A » avaient un bulletin les deux jours de l'enregistrement de mars 2026, les 22 régions « B » aucun. Une région sans bulletin répond `RegId` 0 et le niveau 0 (« non évalué ») : ce n'est pas un bulletin, et le point est `confirmed_none` (toutes les régions le 30 novembre 2026, avant la saison). Les dates ne portent pas de fuseau : ce sont des heures de Norvège (la version CAP des mêmes bulletins indique `+01:00` en mars et `+02:00` en avril), converties en UTC ; `NextWarningTime` est rendu tel quel dans `next_update`. Le bulletin du lendemain, une fois écrit, n'est pas servi avant son jour. Les mots de NVE sont gardés : l'édition anglaise traduit le message principal, les problèmes, les conseils et la météo de montagne, et laisse certains longs textes (le danger, le manteau neigeux, les dernières observations) en norvégien, servis tels quels, jamais traduits. Dérivé par Vigie : le libellé EAWS d'un niveau (NVE suit l'échelle européenne de 1 à 5, [varsom.no](https://www.varsom.no/en/avalanches/about-avalanches/avalanche-danger-scale/)) ; le type de problème de `AvalancheProblemTypeId` (`3` et `7` neige fraîche, `10` plaque à vent, `30` couches fragiles persistantes, `5` et `45` neige humide, `50` avalanche de glissement ; `0` et tout autre code laissés de côté) et `slab` / `loose` de `AvalancheTypeId` ; les expositions de `ValidExpositions`, lues N, NE, E, SE, S, SW, W, NW (le seul ordre qui s'accorde avec sept bulletins dont le texte nomme les expositions) ; les altitudes de `ExposedHeightFill`, `1` au-dessus de `ExposedHeight1`, `2` en dessous, `4` entre `ExposedHeight2` et `ExposedHeight1`, chacune vérifiée sur des bulletins réels (`3` n'apparaît dans aucun et ne donne **aucune altitude** : non vérifié). Les mêmes bulletins arrivent dans `GET /v1/vigilances` en alertes CAP de NVE (`warnings_nve`), avec les vigilances crues et glissements de terrain : les deux routes gardent leur propre forme.

**Aiguillage et fraîcheur :** La source est choisie hors ligne : SLF (`CH`, `LI`), puis Euregio, puis un massif BRA, puis une région de NVE. Les coordonnées hors de `CH`, `LI`, `AT-07`, `IT-32-BZ`, `IT-32-TN`, des 35 massifs et des 46 régions de Norvège renvoient `status: outside_coverage` (`PointResponse.avalanche = null`) sans aucune requête amont. Les flux CAAML sont mis en cache avec un TTL de 30 minutes et des requêtes conditionnelles `If-None-Match` / `If-Modified-Since` (`304 Not Modified`). Les bulletins dont `validTime.endTime` est dans le passé sont traités comme expirés (`status: confirmed_none`, `max_danger_level: null`) sauf si `include_expired=true` est passé à `GET /v1/avalanches`. Quand la source est en panne et qu'aucun bulletin de sa dernière réponse n'est encore en vigueur, on ne sait pas s'il y en a un maintenant : `status: unavailable`, et `PointResponse.avalanche = null`, jamais `confirmed_none`. Les niveaux de danger d'avalanche sont indicatifs seulement et ne modifient jamais `local_alert_level`.

**Les régions d'une maille :** un client qui envoie le nœud de sa maille au lieu de sa position le dit avec `cell`, la largeur de la maille en degrés (`0,01` ou `0,05`, les grilles que l'API sert, sur `GET /v1/avalanches`, `GET /v1/drought` et `GET /v1/point` ; ADR 0092). La réponse au nœud ne change pas, et `cell_regions` liste chaque massif BRA et chaque micro-région de l'Euregio à moins de 0,005° du carré de côté `cell` autour du nœud, chacun avec son statut, son niveau, ses bulletins et son crédit (une requête en cache par massif, le flux unique de l'Euregio). Le client trouve sa propre région sur les mêmes contours, avec la même règle, et garde cette réponse : l'API ne sait jamais de quel côté d'une limite est le lieu. Une région dont le bulletin ne peut pas être lu est `unavailable` dans la liste. Les régions du SLF et de NVE ne sont pas listées.

## Crédits

Chaque bloc de données porte le crédit que sa source demande (`attribution` dans les réponses JSON) ; les
textes sont déclarés dans `app/attribution.py` et cités, avec leur formulation et ce qui n'est pas vérifié, dans
[`SOURCES.md`](../SOURCES.md) (en anglais). L'API Vigie ne produit pas d'écran elle-même, sauf le tableau de bord
de supervision (`/dashboard`), qui se termine par les crédits de chaque source et l'avis que les alertes GDACS sont
automatiques et ne remplacent pas les vigilances officielles. La trame compacte n'a pas de champ de crédit (son contrat est
figé) : créditer les sources sur les afficheurs est le travail du dépôt de l'afficheur ; s'il le fait, cela
n'a pas été vérifié.
