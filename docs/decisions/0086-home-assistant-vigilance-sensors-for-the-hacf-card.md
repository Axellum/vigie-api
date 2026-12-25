# 0086. Home Assistant: the vigilance of the day in the format of the HACF card

- Status: accepted
- Date: 2026-12-16
- Amended 2026-12-25 (decision 2): a `stale` answer of Météo-France gives `green` only for 3 hours, then the state is unknown.
- Number: given by `scripts/prochain_adr.py` on 2026-12-16.
- Adds to [ADR 0046](0046-home-assistant-meteo-france-format-sensors.md); nothing of it changes.

## Context

The HACF forum's "Vigilance Météo France" integration (`hacf-fr/meteo_france_vigilance`, version 2.4.0, read on 2026-12-16)
ships a dashboard card, `custom:meteo-france-vigilance-card`: a colour per day, the phenomena with their hours, a bar of 24
hours per phenomenon, four layouts and four themes. It reads nothing but the sensors of its own integration, which needs a
Météo-France API key of its own for the metropolitan departments.

The card finds its sensors by attributes, never by a name: `entry_id` (the same entry), `department` (the same department) and
`period` (`today` or `tomorrow`); its title is `department_name`. Each sensor's state is `green`, `yellow`, `orange` or `red`, and
`phenomena` lists the phenomena of the day: `phenomenon_id`, the word, the icon, the colour and the `timeline` of slots.

Vigie's "weather alert" sensor (ADR 0046) is in the format of Home Assistant's own Météo-France integration, one attribute per
phenomenon; the HACF card shows it as "Vigilance undefined" with no phenomenon (tried on 2026-12-16, with the card's own file and
the real answers of the public instance). The API already keeps what the card needs: a warning of Météo-France carries its
`phenomenon_id`, `color_id` and the slots `timelaps` in the parameters of its text (ADR 0036 for the overseas territories).

## Decision

1. **Two more sensors per place, `today` and `tomorrow`, in the format of that integration**, created only where Météo-France's
   source reads the place (a `meteofrance` line in `coverage` at the first read): elsewhere they would never have a state.
   Their entity ids end in `vigilance_today` / `vigilance_tomorrow` (`vigilance_aujourd_hui` / `vigilance_demain` in French);
   they do not collide with the `weather_alert` sensor or the `vigilance` event.
2. **State**: the highest colour of the day, from the slots of Météo-France's warnings that touch the local day (Home Assistant's
   time zone, midnight to midnight; a day of the clock change lasts 23 or 25 hours). **`green` only when Météo-France's source
   answered (`ok` or `stale`) and nothing hides behind the answer**; unknown when it did not, when a warning of Météo-France has no
   level or no readable slot, or when a warning cannot be placed on a point. A colour already known is stated even then: what is
   hidden can only raise it (the rule of `max_level`, ADR 0001).
3. **Attributes**: the ones the card reads, with its names (`phenomenon_max_color_id` included, for the templates written on that
   integration): `entry_id`, `department`, `department_name`, `period`, `color`, `color_id`, `color_name`, `color_hex`,
   `update_time` (when Météo-France published the bulletin), `begin_time` and `end_time` (the local day the sensor covers, which
   the card's bar of 24 hours is drawn on: Vigie's own window, not the validity the bulletin states), `phenomena` and `alerts` (orange
   and red). A place is not a
   department: **`department` is the id of the entry and `department_name` its title**, so the card reads "Vigilance <place>".
4. **Words.** For a metropolitan department (an `INSEE_DEP` code) the nine phenomena of the metropolitan map, by their id, with
   Météo-France's words (`Vent violent`, `Pluie-inondation`, `Orages`, `Crues`, `Neige-verglas`, `Canicule`, `Grand froid`,
   `Avalanches`, `Vagues-submersion`). For an overseas territory the ids are not the same (2 is rain and thunderstorms in the
   Antilles and 12 in the Indian Ocean): the word is the issuer's own (`phenomenon_original`, "Pluie-orages") and the icon comes
   from the API's group. No table of overseas ids is written here.
5. **What is left out, never guessed**: a warning of another source; a slot whose colour is not one of the four words of the
   map (the cyclone phases of the overseas territories, `level` null in the API); a slot that cannot be read. The detail
   (`phenomena`, `alerts`) is not recorded in the history.
6. The integration reads two more things in the answer it already fetches: the `parameters` of the text and the date of the feed
   (`feed_updated_utc`). No new request.

## Consequences

- The HACF card draws Vigie's warnings for a place without a Météo-France key: its sensor, `custom:meteo-france-vigilance-card`
  with `entity: sensor.<place>_vigilance_today`. Tried on 2026-12-16: the card's own file in a browser on the sensors' attributes
  built from the real answers of Grenoble and Mayotte. **Not tried in a running Home Assistant with the HACF integration installed.**
- Two entities more per place in France and its overseas territories, none elsewhere. Their unique ids end in
  `_vigilance_today` and `_vigilance_tomorrow`.
- **Not done**: the national map of the card (`image` entities: the API serves no map of the vigilance, so the card shows
  none; tried without one on 2026-12-16, it draws the rest), the coast of a department as a sensor of its own (the card's `…10` zone: here the
  coast's warning is part of the department's phenomenon), and the cyclone phase sensor. The day changes at the next read of the
  API (every few minutes), not at midnight.
- If the HACF integration changes its format, these sensors follow it, not the other way round: `tests_ha/test_hacf_vigilance_format.py`
  holds the attributes of its version of 2026-12-16.
