# Install Vigie in Home Assistant

*[Lire ce guide en français](install-home-assistant.fr.md)*

This guide starts from nothing: install, choose your place, add the card, receive a warning, then update or remove
everything. **Vigie is not an official warning service**: follow the warnings of your national authorities.

[Before you start](#before-you-start) · [1. Install](#1-install) · [2. Choose your place](#2-choose-your-place) ·
[3. Add the card](#3-add-the-card) · [4. Adjust](#4-adjust) · [5. Receive a warning](#5-receive-a-warning) ·
[Update](#update) · [Go back](#go-back-to-an-older-version) · [Uninstall](#uninstall) · [It does not work](#it-does-not-work)

## Before you start

- **Home Assistant 2026.10 or newer.** Your version is in *Settings → About*.
- **Internet access.** Vigie reads a public server (an « instance »), `https://vigie.auxfilsdesidees.fr`, filled in for you. It receives the
  coordinates of the place you choose. You can also [run your own](run.md).
- **No key, no Vigie account, no YAML.**
- **A free GitHub account**, only for the Marketplace or HACS. The copy [by hand](#by-hand) does without.

## 1. Install

| Your case | The way |
| :--- | :--- |
| Home Assistant 2026.11 or newer | [The Marketplace](#with-the-marketplace) |
| Home Assistant 2026.10, with HACS | [HACS](#with-hacs) |
| No GitHub account, or neither of them | [By hand](#by-hand) |

### With the Marketplace

1. Open *Settings → Marketplace*, then *Add from link*, at the top right. The first time, there is a warning to tick: what
   you add runs in your Home Assistant.
2. Paste `https://github.com/Axellum/vigie-api`, then *Add*. Searching for « Vigie » does not find it before this step.

   <img src="images/ha-guide-link-en.png" width="420" alt="The Add from a GitHub link box, with the address of Vigie">

3. Home Assistant asks to connect GitHub: it shows a code, to enter on GitHub's site. It never sees your password.
4. Open « Vigie », then *Install*. A new integration needs no restart there.

### With HACS

1. Click
   [**Open Vigie in HACS**](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration),
   then *Add*. Without the link: HACS, ⋮ → *Custom repositories*, the address `https://github.com/Axellum/vigie-api`,
   category *Integration*.
2. Open « Vigie », then *Download*.
3. **Restart Home Assistant.**

### By hand

1. Download *Source code (zip)* of [the latest release](https://github.com/Axellum/vigie-api/releases/latest), then unpack
   it.
2. Open the configuration folder of Home Assistant, the one that holds `configuration.yaml` (through the Samba share, for
   example). Create a `custom_components` folder in it if there is none.
3. Copy the folder `custom_components/vigie` of the zip into it. The result must be `custom_components/vigie/manifest.json`.
4. **Restart Home Assistant.** Without it, Vigie is not found.

## 2. Choose your place

1. Open *Settings → Devices & services → Add integration*, then search for « Vigie ».

   <img src="images/ha-guide-search-en.png" width="560" alt="The search for an integration: Vigie, with its eye icon">

2. Everything is filled in, with the place of your home. For another place, move the pin or search for an address (that search
   goes to OpenStreetMap). Then *Submit*. *Advanced* is only for those who run their own instance of Vigie.

   <img src="images/ha-guide-form-en.png" width="380" alt="The Watch a place form: the name, the map with its pin, and Advanced, folded">

3. The next box offers an area. Choose one, or *Skip and finish*.

**It worked if** the device opens with its sensors. « Unknown » is normal for the earthquakes and for the events as long as
nothing has happened; « Warning active: Off » means there is none.

<img src="images/ha-guide-device-en.png" width="560" alt="The Vigie Hossegor device and its sensors: maximum level, rain in the next hour, next high tide, warnings">

For a second place, repeat these three steps: one entry per place.

## 3. Add the card

1. Open a dashboard, then the pencil at the top right, and *Add card*.
2. *By card* tab, search for « Vigie », then click it.

   <img src="images/ha-guide-picker-en.png" width="560" alt="The choice of a card, searched for Vigie, with a preview of the card">

3. The editor shows the card on the right and its settings on the left. *Save*, then *Done*.

   <img src="images/ha-guide-editor-en.png" width="620" alt="The editor of the Vigie card: the place, the beaches nearby and the preview">

There is nothing to add in the dashboard resources.

## 4. Adjust

**The card.** The pencil of the dashboard, then *Edit* under the card. Everything is set on the screen: the place, the beaches
of the Sea page, a ski resort (the Mountain page only appears then), the look. Each setting is described in
[the dashboard card](home-assistant.md#the-dashboard-card).

**The readings.** *Settings → Devices & services → Vigie*, then the cog of the place: how often, how far for the rivers and the
earthquakes, the weather. Leave *Weather of the place* ticked: the card uses it. The other starting values suit most places.

<img src="images/ha-guide-options-en.png" width="380" alt="The options of Vigie: poll interval, river radius, earthquake radius and magnitude, weather of the place">

**The place or its name.** Same page, ⋮ → *Reconfigure*. The entities are kept.

## 5. Receive a warning

This example tells you when an orange or red warning reaches your place. It uses a blueprint, a ready-made automation to fill
in. To be told on your phone, first install the Home Assistant app on it and connect it to your home.

1. Click this button, then *Preview*, then *Import blueprint*:

   [![Import: Orange or red warning](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml)

2. You land in the list *Settings → Automations & scenes → Blueprints*. Click « Vigie: orange or red warning · vigilance orange ou rouge ».
3. In *Vigilance*, choose the **Vigilance** event of your place, not Earthquake.
4. *Add action*: search for « notification », then choose the one of your phone (`notify.mobile_app_` followed by its name).
   In the message, write for example `Warning {{ level }}: {{ headline }}`. Vigie replaces `{{ level }}` with the level
   (*yellow*, *orange*, *red*) and `{{ headline }}` with the headline of the warning.
5. *Save*.

<img src="images/ha-guide-automation-en.png" width="620" alt="The automation filled in: the Vigilance event of Vigie Hossegor, the orange and red levels, a notification">

*The picture shows a notification in Home Assistant itself (« persistent notification »), handy without a phone.*

**To try it**, open the ⋮ menu of the action, then *Run action*: the notification must arrive, with blanks in
place of the level and the headline. Do not use *Run actions*, in the menu at the top: without a real warning, it fails. To play a fake
warning from end to end, see
[Try it without waiting](home-assistant.md#try-it-without-waiting-for-a-warning).

Three more automations are ready: the laundry before the rain, the awning before the gusts, watering unless it rains.
[Import them](home-assistant.md#ready-made-automations).

## Update

- **Marketplace or HACS**: Home Assistant announces the update in *Settings*. Install it, then restart.
- **By hand**: replace the folder `custom_components/vigie` with the one of the new version, then restart.

Then reload the page of the dashboard. Your places, your cards and your automations stay. What is new is in
[the release notes](https://github.com/Axellum/vigie-api/releases).

## Go back to an older version

- **Marketplace**: open « Vigie », then *Install another version* in its menu, and restart.
- **HACS**: open « Vigie », download it again and choose an older version, then restart.
- **By hand**: put back the folder `custom_components/vigie` of
  [the version you want](https://github.com/Axellum/vigie-api/releases), then restart.

To be safe, make a backup of Home Assistant before an update.

## Uninstall

1. Delete the automations that use Vigie, and the card from your dashboards.
2. *Settings → Devices & services → Vigie*, ⋮ of the place, then *Delete*. Do it for each place.

   <img src="images/ha-guide-menu-en.png" width="560" alt="The menu of a place: reload, reconfigure, disable, delete">

3. In the Marketplace, open « Vigie », then *Uninstall*; in HACS, remove it from its menu; by hand, delete the folder `custom_components/vigie`.
4. Restart Home Assistant.

## It does not work

- **« Vigie » is not in Add integration**: restart Home Assistant. By hand, also check
  `custom_components/vigie/manifest.json`: a `vigie` folder inside another `vigie` folder does not work.
- **« The instance did not answer »**: check the address, under *Advanced*: `https://vigie.auxfilsdesidees.fr`. If it is your own instance,
  Home Assistant must be able to reach it.
- **« not like a Vigie API (/v1/health) »**: the address answers, but it is not Vigie. Correct it.
- **« This place is already watched on this instance »**: this place already has its entry. Choose another point.
- **« Vigie » is not among the cards**: reload the page. At least one place must be added (step 2).
- **The card shows « Configuration error »**: right after a restart, reload the page. If you deleted all your places, delete
  the card too.
- **The card kept its old look after an update**: reload the page, or close the app and open it again.
- **The times on the card no longer move**: the instance does not answer. The card keeps the last data with their time, and
  recovers on its own.
- **A sensor stays « Unknown »**: normal for the earthquakes when there are none. For *Maximum level*, the source did not
  answer or does not say where it applies: it is not « no warning ». [The limits, country by
  country](home-assistant.md#limits).
- **The notification does not arrive**: try the action alone, as in step 5. If nothing arrives, look at the notification
  settings of the app on the phone. A warning already in force when Home Assistant starts does not notify.
- **No Mountain page**: add a resort in the editor of the card.

None of these? [Open an issue](https://github.com/Axellum/vigie-api/issues) with the file of ⋮ → *Download diagnostics*: your
coordinates and the address of the instance are removed from it. This is a personal project, shared in case it is useful: I
answer when I can.

## Further

[The reference of the integration](home-assistant.md) describes each [entity](home-assistant.md#entities), the rule « unknown is
not none », the [options](home-assistant.md#configure) and the card page by page.

*The screenshots come from a fresh Home Assistant, with Hossegor as the place.*
