# ECCC SWOB recorded answer

Read on 2026-11-30 (the records of 10:00 UTC), then cut to five stations (their records unchanged):

- `swob-20261130T1000Z.json`: `https://api.weather.gc.ca/collections/swob-realtime/items?f=json&limit=10000&datetime=2026-11-30T10:00:00Z&properties=...` (the properties of `app/collectors/eccc_swob.py`), its `features` cut to the
  stations 1018611, 2401199, 8503249, 1108291 and 7041312, its `links` to the `self` link.

Data Source: Environment and Climate Change Canada (ECCC Data Servers End-use Licence, https://eccc-msc.github.io/open-data/licence/readme_en/).

What the tests rely on:

- `VICTORIA GONZALES CS` (1018611): sent twice (its minute and hourly files), read once: 23.3 km/h, maximum 35.9 km/h, from 20
  degrees;
- 1108291: its minute record has no wind, its hourly record has one (13.0 km/h);
- `SAGLEK` (8503249): no `max_wnd_spd_10m_pst10mts`, so no maximum;
- 7041312: calm (0.0 km/h), so no direction.
