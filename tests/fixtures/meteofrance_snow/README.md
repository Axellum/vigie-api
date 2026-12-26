# Météo-France snow model and snow stations, recorded extracts

Two extracts of the yearly files of data.gouv.fr, downloaded on 2026-11-29 at 08:41 UTC from Météo-France's storage, rows kept unchanged
(Licence Ouverte 2.0, see `SOURCES.md`):

- `donnees_nivologiques_2026_extrait.csv.gz`: the header and the rows of `donnees_nivologiques_2026.csv.gz` (11,170,311 bytes) for the
  massifs 3 (Mont-Blanc) and 6 (Haute-Tarentaise), the days 2026-11-27 and 2026-11-28, flat ground (`exposition` -1) and the aspects 0
  and 180, the slopes 0 and 40: 168 rows. On 2026-11-28, flat ground, massif 3: 0 cm at 1,200 m, 50 at 1,500, 68 at 1,800, 102 at 2,100,
  125 at 2,400, 174 at 2,700; the massif starts at 300 m.
- `nivo_2026_extrait.csv.gz`: the header and the rows of `nivo_2026.csv.gz` (328,011 bytes) of six stations: LA FLEGERE, Lognan,
  Tignes, CHAMONIX-OBS and Orelle from 2026-11-20 on, and LE TOUR BALME at the start of January (an old measure). LA FLEGERE (1,850 m)
  measured 1.45 m on the ground and 0 of fresh snow on 2026-11-28 at 07:30 UTC.

- `posts_74_extrait.csv.gz` (downloaded on 2026-12-26): the header and the rows from 2026-12-20 on of the daily climatology of the posts
  of Haute-Savoie (`Q_74_latest-2025-2026_autres-parametres.csv.gz`), rows kept unchanged.

Used by `tests/test_snow_depth.py`.
