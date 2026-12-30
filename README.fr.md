# <img src="docs/logo.svg" alt="" width="40" height="40" align="top"> Vigie pour Home Assistant

*[Read this document in English](README.md)*

La météo de votre maison, les vigilances officielles et la pluie de l'heure qui vient, dans Home Assistant. Vigie apporte une carte
pour votre tableau de bord et des capteurs pour vos automatisations : ni clé, ni compte chez Vigie, ni YAML.

<p align="center">
  <img src="docs/images/ha-card-fr.png" width="860" alt="Trois pages de la carte Vigie côte à côte : l'accueil à Biarritz, avec une vigilance jaune vent, 12 degrés, les heures et les jours qui viennent ; la mer, avec les vagues et la marée ; la montagne à Chamonix, avec la neige et le risque d'avalanche">
</p>

**[Essayer la carte dans votre navigateur](https://axellum.github.io/vigie-api/)**, sans Home Assistant, sur des réponses enregistrées en trois lieux publics.

Un projet personnel, fait avec l'aide de l'IA et partagé au cas où il servirait à quelqu'un, sans aucune promesse de support, de
disponibilité ni d'exactitude. **Ce n'est pas un service d'alerte officiel** ([avant de vous y fier](#avant-de-vous-y-fier)).

## Ce que vous obtenez

| La journée, heure par heure | Le plan des environs | Un autre style pour l'accueil |
| :---: | :---: | :---: |
| <img src="docs/images/ha-card-day-fr.png" width="260" alt="La page Journée : les jours à choisir, les vigilances du jour, puis le ciel, la température, la pluie et le vent heure par heure"> | <img src="docs/images/ha-card-map-fr.png" width="260" alt="La page Carte autour de Biarritz : la hauteur des vagues à chaque plage, la température et la pluie des villes"> | <img src="docs/images/ha-card-sky-fr.png" width="260" alt="L'accueil dans le style Ciel dessiné, à Chamonix : la neige du moment, le risque d'avalanche 3, et chaque jour avec sa lumière, ses nuages, le soleil et la lune"> |

Pour chaque lieu surveillé :

- **les vigilances officielles** : le niveau le plus haut (aucune, jaune, orange, rouge), et un événement quand l'une apparaît,
  s'aggrave ou se termine ;
- **la météo** : la météo standard de Home Assistant, la pluie dans l'heure, la prochaine pluie, la rafale la plus forte, la prochaine pleine mer ;
- **les séismes** proches, affichés séparément des vigilances ;
- **la carte Vigie** : jusqu'à six pages, à choisir dans son éditeur. La page Mer demande un spot de surf proche (côtes françaises de
  l'Atlantique et de la Manche), la page Montagne une station de ski que vous choisissez.

Toutes les entités et tous les réglages : [la documentation complète](docs/home-assistant.fr.md).

## Installer

Il vous faut **Home Assistant 2026.10 ou plus récent**. Rien d'autre à installer : Vigie lit un serveur public qui tourne déjà.

[![Ouvrir Vigie dans le Marketplace, ou dans HACS avant Home Assistant 2026.11](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration)

Ce bouton ouvre la page de Vigie dans le Marketplace (*Paramètres → Marketplace*), ou dans HACS si vous êtes en 2026.10.

1. **Ajoutez l'adresse de Vigie** quand Home Assistant le propose. La première fois, il demande un compte GitHub gratuit.
2. **Téléchargez Vigie** : *Installer* dans le Marketplace, sans redémarrage ; *Download* dans HACS, puis redémarrez Home Assistant.

En images, ou à la main sans compte GitHub : [le guide d'installation](docs/install-home-assistant.fr.md).

## Mettre en route

Vigie est téléchargée ; reste à lui dire quel lieu surveiller :

[![Ajouter l'intégration Vigie](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vigie)

1. **Ajoutez l'intégration** : *Paramètres → Appareils et services → Ajouter une intégration*, puis « Vigie ».
2. **Vérifiez le lieu**, déjà rempli avec votre maison, et validez.
3. **Posez la carte Vigie** : modifiez un tableau de bord, ajoutez une carte, cherchez « Vigie ».

## Trois automatisations utiles

Chaque bouton importe un modèle. Ensuite, *Créer une automatisation* : vous choisissez le capteur de Vigie et ce qu'il faut faire, sans YAML.
Pour être prévenu sur votre téléphone, il faut l'application Home Assistant dessus.

- **Linge avant la pluie** : vous prévient un peu avant la pluie, au délai de votre choix.<br>
  [![Importer : linge avant la pluie](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Flaundry_before_rain.yaml)
- **Store avant les rafales** : agit quand la plus forte rafale prévue dans les 6 prochaines heures atteint votre limite.<br>
  [![Importer : store avant les rafales](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fawning_before_gusts.yaml)
- **Vigilance orange ou rouge** : vous prévient quand une vigilance officielle apparaît ou s'aggrave.<br>
  [![Importer : vigilance orange ou rouge](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml)

<details>
<summary><b>Vous préférez copier du YAML ?</b></summary>

Pour `automations.yaml`. Les noms sont ceux d'un lieu appelé « Vigie Maison » : les vôtres sont dans *Paramètres → Appareils et
services → Vigie*. Remplacez `notify.notify` et `cover.store` par les vôtres.

<!-- example:three-automations -->
```yaml
- alias: "Vigie : linge avant la pluie"
  triggers:
    - trigger: template
      value_template: >-
        {% set at = as_datetime(states('sensor.vigie_maison_prochaine_pluie'), none) %}
        {{ at is not none and at - now() < timedelta(minutes=30) }}
  actions:
    - action: notify.notify
      data:
        message: "La pluie est attendue dans les 30 minutes."

- alias: "Vigie : store avant les rafales"
  triggers:
    - trigger: numeric_state
      entity_id: sensor.vigie_maison_rafale_la_plus_forte_prochaines_heures
      above: 50   # km/h
  actions:
    - action: cover.close_cover
      target:
        entity_id: cover.store

- alias: "Vigie : vigilance orange ou rouge"
  triggers:
    - trigger: state
      entity_id: event.vigie_maison_vigilance
  conditions:   # une vigilance qui vient de changer, pas une qui revient après un redémarrage
    - condition: template
      value_template: >-
        {{ now() - as_datetime(trigger.to_state.state, now() - timedelta(days=1)) < timedelta(minutes=1)
           and trigger.to_state.attributes.event_type in ['new', 'upgraded']
           and trigger.to_state.attributes.level in ['orange', 'red'] }}
  actions:
    - action: notify.notify
      data:
        title: "Vigie: {{ trigger.to_state.attributes.level }}"
        message: "{{ trigger.to_state.attributes.headline }}"
```

</details>

Aucune n'est un dispositif de sécurité : une prévision peut se tromper, et quand le serveur est en panne rien ne se passe : pas de message, et le store reste
ouvert.

## Avant de vous y fier

- **Ce n'est pas un service d'alerte officiel.** Les vigilances sont relayées depuis des flux publics. Elles peuvent arriver en retard,
  être incomplètes ou fausses, et ne remplacent pas les alertes officielles : suivez celles des autorités de votre pays.
- **Un petit serveur personnel** répond. Il peut s'arrêter, une heure ou pour de bon. La position des lieux que vous ajoutez lui est
  envoyée. Vous pouvez aussi [lancer le vôtre](docs/run.fr.md).
- **La France est la mieux servie** (Météo-France, marées, rivières, avalanches). Ailleurs, la météo est celle d'Open-Meteo et la carte
  montre moins de choses. Les vigilances officielles couvrent la France et l'outre-mer, une bonne partie de l'Europe, les États-Unis,
  le Canada, la Nouvelle-Zélande et quelques autres : [la liste du moment](https://vigie.auxfilsdesidees.fr/v1/vigilances/countries).
- **Dans certains pays, comme l'Italie ou la Pologne, Vigie ne sait pas dire si une vigilance concerne votre adresse** : le niveau est alors
  « inconnu », jamais « aucune ».
- **Ce qu'aucune source ne donne reste inconnu.** Quelques valeurs sont calculées par Vigie, comme le coefficient de marée, marqué
  « estimé ».
- La carte et les réglages sont en français et en anglais.

## L'API

Le même serveur répond aussi à tout autre programme, sans clé : vigilances officielles, météo, marées, séismes, tempêtes et feux, en
JSON, GeoJSON ou CAP. Il alimente [le site Vigie](https://vigie.auxfilsdesidees.fr) et [Meridien](https://github.com/Axellum/meridien),
un écran sans Home Assistant.

```
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances?lat=43.48&lon=-1.56"
```

- [Les routes, les réponses et les sources](docs/api.fr.md)
- [Lancer la vôtre](docs/run.fr.md), avec Docker ou Python, sous Linux ou Windows

## Licence, données et crédits

- L'intégration et sa carte ([`custom_components/vigie/`](custom_components/vigie)) sont sous
  [licence MIT](custom_components/vigie/LICENSE), sauf les [paysages](custom_components/vigie/frontend/landscapes/README.md) de sa carte (AGPL). Le reste du code est sous [AGPL, version 3 ou suivante](LICENSE).
- **Les données n'en font pas partie** : elles appartiennent à chaque fournisseur, à ses propres conditions.
  [`SOURCES.md`](SOURCES.md) (en anglais) donne pour chaque source sa licence, le crédit demandé et ce qui n'a pas pu être vérifié.
- Tous les détails, dont l'usage commercial : [licence, données et crédits](docs/api.fr.md#licence-données-et-crédits).

Copyright © 2026 Axel Duviella. <!-- vie-privee-ok -->

## Documentation

- **Home Assistant** : [installer](docs/install-home-assistant.fr.md) · [tout le reste](docs/home-assistant.fr.md)
- **L'API** : [routes et réponses](docs/api.fr.md) · [lancer la vôtre](docs/run.fr.md) · [les sources en détail](docs/data-sources.fr.md) ·
  [la trame texte des écrans](docs/embedded-frame.fr.md)
- **Le code** : [architecture](docs/architecture.fr.md) · [décisions](docs/decisions) (en anglais) · [`AGENTS.md`](AGENTS.md) (guide pour les IA qui codent)
- [Ce qui a changé](CHANGELOG.md) (en anglais) · [Poser une question ou signaler un problème](https://github.com/Axellum/vigie-api/issues) (public : n'y
  mettez ni clé ni la position de votre maison)
