# <img src="docs/logo.svg" alt="" width="40" height="40" align="top"> Vigie for Home Assistant

*[Lire ce document en français](README.fr.md)*

<!-- The parts between the ha-marketplace markers are left out of the page the Home Assistant Marketplace shows (2026.12 and later):
how to install, and the API. tests_ha/test_files.py holds what stays. -->
The weather of your home, the official warnings and the rain of the next hour, in Home Assistant. Vigie comes with a card for
your dashboard and with sensors for your automations: no key, no account at Vigie, no YAML.

<p align="center">
  <img src="docs/images/ha-card-en.png" width="860" alt="Three pages of the Vigie card side by side: Home at Biarritz, with a yellow wind warning, 12 degrees and the next hours and days; Sea, with the waves and the tide; Mountain at Chamonix, with the snow and the avalanche risk">
</p>

**[Try the card in your browser](https://axellum.github.io/vigie-api/)**, without Home Assistant, on answers recorded at three public places.

A personal project, made with the help of AI and shared in case it helps someone, with no promise of support, availability or
accuracy. It is **not an official warning service** ([before you rely on it](#before-you-rely-on-it)).

## What you get

| The day, hour by hour | The map of the area | Another look for the home page |
| :---: | :---: | :---: |
| <img src="docs/images/ha-card-day-en.png" width="260" alt="The Day page: the days to choose from, the warnings of the day, then the sky, the temperature, the rain and the wind hour by hour"> | <img src="docs/images/ha-card-map-en.png" width="260" alt="The Map page around Biarritz: the height of the waves at each beach, the temperature and the rain of the towns"> | <img src="docs/images/ha-card-sky-en.png" width="260" alt="The Home page in the Drawn sky style, at Chamonix: snow now, avalanche risk 3, and each day with its light, its clouds, the sun and the moon"> |

For each place you watch:

- **the official warnings**: the highest level (none, yellow, orange, red), and an event when one appears, goes up or ends;
- **the weather**: Home Assistant's standard weather, the rain of the next hour, the next rain, the strongest gust, the next high tide;
- **the earthquakes** near it, shown apart from the warnings;
- **the Vigie card**: up to six pages, chosen in its editor. The Sea page needs a surf spot nearby (French Atlantic and Channel coasts), the
  Mountain page a ski resort you choose.

Every entity and every option: [the full documentation](docs/home-assistant.md).

<!-- ha-marketplace:exclude-start -->
## Install

You need **Home Assistant 2026.10 or later**. Nothing else to install: Vigie reads a public server that already runs.

[![Open Vigie in the Marketplace, or in HACS before Home Assistant 2026.11](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration)

This button opens the page of Vigie in the Marketplace (*Settings → Marketplace*), or in HACS if you are on 2026.10.

1. **Add the address of Vigie** when Home Assistant offers it. The first time, it asks for a free GitHub account.
2. **Download Vigie**: *Install* in the Marketplace, with no restart; *Download* in HACS, then restart Home Assistant.

With pictures, or by hand without a GitHub account: [the installation guide](docs/install-home-assistant.md).
<!-- ha-marketplace:exclude-end -->

## Set it up

Vigie is downloaded; what is left is to tell it which place to watch:

[![Add the Vigie integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vigie)

1. **Add the integration**: *Settings → Devices & services → Add integration*, then "Vigie".
2. **Check the place**, already filled in with your home, and submit.
3. **Add the Vigie card**: edit a dashboard, add a card, search for "Vigie".

## Three useful automations

Each button imports a blueprint. Then *Create automation*: you choose the sensor of Vigie and what to do, without YAML.
To be told on your phone, you need the Home Assistant app on it.

- **Laundry before the rain**: tells you shortly before the rain, as long ahead as you choose.<br>
  [![Import: laundry before the rain](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Flaundry_before_rain.yaml)
- **Awning before the gusts**: acts when the strongest gust forecast in the next 6 hours reaches your limit.<br>
  [![Import: awning before the gusts](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Fawning_before_gusts.yaml)
- **Orange or red warning**: tells you when an official warning appears or goes up.<br>
  [![Import: orange or red warning](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml)

<details>
<summary><b>Prefer to copy YAML?</b></summary>

For `automations.yaml`. The names are those of a place called "Vigie Home": yours are in *Settings → Devices & services → Vigie*.
`notify.notify` and `cover.awning` are to be replaced by yours.

<!-- example:three-automations -->
```yaml
- alias: "Vigie: laundry before the rain"
  triggers:
    - trigger: template
      value_template: >-
        {% set at = as_datetime(states('sensor.vigie_home_next_rain'), none) %}
        {{ at is not none and at - now() < timedelta(minutes=30) }}
  actions:
    - action: notify.notify
      data:
        message: "Rain is expected within 30 minutes."

- alias: "Vigie: awning before the gusts"
  triggers:
    - trigger: numeric_state
      entity_id: sensor.vigie_home_strongest_gust_next_hours
      above: 50   # km/h
  actions:
    - action: cover.close_cover
      target:
        entity_id: cover.awning

- alias: "Vigie: orange or red warning"
  triggers:
    - trigger: state
      entity_id: event.vigie_home_vigilance
  conditions:   # a warning that has just changed, not one that comes back after a restart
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

None of them is a safety device: a forecast can be wrong, and when the server is down nothing happens: no message, and the awning stays out.

## Before you rely on it

- **It is not an official warning service.** The warnings are relayed from public feeds. They can be late, incomplete or wrong, and
  do not replace official warnings: follow those of your national authorities.
- **One small personal server** answers. It can stop, for an hour or for good. The position of the places you add is sent to it. You can
  also [run your own](docs/run.md).
- **France is the best served** (Météo-France, tides, rivers, avalanches). Elsewhere the weather is Open-Meteo's, and the card shows fewer
  things. The official warnings cover France and its overseas territories, much of Europe, the United States, Canada, New Zealand and a few others:
  [the list as it stands](https://vigie.auxfilsdesidees.fr/v1/vigilances/countries).
- **In some countries, such as Italy or Poland, Vigie cannot tell whether a warning concerns your address**: the level then reads "unknown", never "none".
- **What no source gives stays unknown.** A few values are worked out by Vigie, such as the French tide coefficient, marked "estimated".
- The card and the settings are in English and in French.

<!-- ha-marketplace:exclude-start -->
## The API

The same server also answers any other program, with no key: official warnings, weather, tides, earthquakes, storms and fires, in JSON, GeoJSON
or CAP. It feeds [the Vigie website](https://vigie.auxfilsdesidees.fr) and [Meridien](https://github.com/Axellum/meridien), a screen without Home Assistant.

```
curl "https://vigie.auxfilsdesidees.fr/v1/vigilances?lat=43.48&lon=-1.56"
```

- [The routes, the answers and the sources](docs/api.md)
- [Run your own](docs/run.md), with Docker or Python, on Linux or Windows

<!-- ha-marketplace:exclude-end -->
## Licence, data and credits

- The integration and its card ([`custom_components/vigie/`](custom_components/vigie)) are under the
  [MIT licence](custom_components/vigie/LICENSE), but for the [landscapes](custom_components/vigie/frontend/landscapes/README.md) of its card (AGPL). The rest of the code is under the [AGPL, version 3 or later](LICENSE).
- **The data is not covered by it**: it belongs to each provider, under that provider's own terms. [`SOURCES.md`](SOURCES.md) lists
  each source, its licence, the credit it asks for and what could not be verified.
- All the details, commercial use among them: [licence, data and credits](docs/api.md#licence-data-and-credits).

Copyright © 2026 Axel Duviella. <!-- vie-privee-ok -->

<!-- ha-marketplace:exclude-start -->
## Documentation

- **Home Assistant**: [install](docs/install-home-assistant.md) · [everything else](docs/home-assistant.md)
- **The API**: [routes and answers](docs/api.md) · [run your own](docs/run.md) · [the sources in detail](docs/data-sources.md) ·
  [the text frame of the screens](docs/embedded-frame.md)
- **The code**: [architecture](docs/architecture.md) · [decisions](docs/decisions) · [`AGENTS.md`](AGENTS.md) (guide for AI coding agents)
- [What changed](CHANGELOG.md) · [Ask a question or report a problem](https://github.com/Axellum/vigie-api/issues) (public: leave out keys and
  home positions)
<!-- ha-marketplace:exclude-end -->
