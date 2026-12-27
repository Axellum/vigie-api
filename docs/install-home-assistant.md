# Install Vigie in Home Assistant

*[Lire ce guide en français](install-home-assistant.fr.md)*

The integration gives Home Assistant the official weather warnings of a place, the earthquakes near it, the weather of
the place and a dashboard card. **You need Home Assistant 2026.10 or newer**: Vigie asks for no key, no account and no
YAML; the public instance and your home are filled in for you. The Marketplace and HACS ask for a free GitHub account to add
a repository; the copy [by hand](#by-hand) does not. It is not an official warning service: follow the warnings
of your national authorities.

Pick how to install it:

| [**With the Marketplace or HACS**](#with-the-marketplace-or-hacs) (recommended) | [**By hand**](#by-hand) |
| :--- | :--- |
| Five steps; Home Assistant then offers each update. | Copy one folder, then the same steps; again at each update. |

## With the Marketplace or HACS

1. **Add the repository.**
   - *Home Assistant 2026.11 and later*: *Settings → Marketplace → Add from link* (upper-right corner), the address
     `https://github.com/Axellum/vigie-api`, *Add*, and the type *Integration* if it is asked. The first time, it shows a
     warning to tick (what you add runs in your Home Assistant), then asks for a GitHub connection (a device sign-in: Home
     Assistant never sees your password). Searching for « Vigie » in the Marketplace does not find it before this step.
   - *Home Assistant 2026.10, with [HACS](https://hacs.xyz)*:
     [**Open Vigie in HACS**](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration),
     then *Add*. Without the link: HACS, *⋮ → Custom repositories*, the same address, category *Integration*.

2. **Install it.** Open « Vigie »: *Install* in the Marketplace (a new integration needs no restart there), or *Download*
   in HACS, then **restart Home Assistant**.

3. **Add the integration.** *Settings → Devices & services → Add integration*, search for « Vigie ».

   <img src="images/ha-install-search.png" width="440" alt="The Select brand box of Home Assistant, searched for Vigie: one result, Vigie, with its eye icon">

4. **Check the place, then Submit.** Everything comes filled in: the name (« Vigie » and the name of your home), the
   public instance `https://vigie.auxfilsdesidees.fr`, and your home zone on the map. Move the pin for another place (a
   holiday home, a boat); then *Submit*, and *Skip and finish* on the next box.

   <img src="images/ha-install-form.png" width="440" alt="The Watch a place form: a short description, then the Name field filled in with Vigie Biarritz">

5. **Add the card** (optional). Edit a dashboard, *Add card*, search for « Vigie », *Save*. Nothing to add in the
   dashboard resources: the integration brings its card.

> **It worked if** *Settings → Devices & services → Vigie* shows a device named after the entry, with its entities: maximum
> level, warning active, vigilance, weather alert, the earthquakes and, with the weather (on by default), the weather of the
> place, the rain in the next hour, the next rain, the strongest gust, the next high tide and the gap
> to the normal. The card shows the place, its
> weather and the warnings in force:
>
> <img src="images/ha-install-card.png" width="400" alt="The Vigie card in a dashboard: Biarritz, a yellow wind warning, 15 degrees, rain in 40 minutes and the next seven days">

<details>
<summary><b>It does not work?</b></summary>

- **« Vigie » is not in Add integration**: Home Assistant was not restarted after the download (HACS, by hand); by hand,
  check that the result is `custom_components/vigie/manifest.json`.
- **« The instance did not answer »** or **« not like a Vigie API (/v1/health) »**: the address is wrong, or your own
  instance is not reachable from Home Assistant. The public instance is `https://vigie.auxfilsdesidees.fr`.
- **« This place is already watched on this instance »**: an entry already reads this address and this place (to about
  11 m). Add another place as a new entry: one entry per place.
- **The card shows « Configuration error »** right after a restart: reload the page.

</details>

## By hand

1. Download *Source code (zip)* of [the latest release](https://github.com/Axellum/vigie-api/releases/latest) (no GitHub
   account needed) and unpack it. Copy its folder `custom_components/vigie` into the `custom_components` folder of Home Assistant's configuration (the folder that holds `configuration.yaml`; create
   `custom_components` if it is not there). The result is `custom_components/vigie/manifest.json`.
2. **Restart Home Assistant**: a new custom integration is only found at start.

Then steps 3 to 5 above. Each update asks for the same copy and restart.

## Next

Everything else is in [the full documentation of the integration](home-assistant.md): its
[options](home-assistant.md#configure) (poll interval, river and earthquake radius, the weather), every
[entity](home-assistant.md#entities) and the rule « unknown is not none », [automations to import](home-assistant.md#ready-made-automations), the
[dashboard card](home-assistant.md#the-dashboard-card) and its pages, and the [limits](home-assistant.md#limits).

The screenshots come from the repository's own test: a Home Assistant that never ran, with a test user, where the `install`
job of the workflow follows these steps on every change of the integration. The place is Biarritz, read from recorded
answers.
