# Météo-France SIM2 soil moisture, recorded extract

`QUOT_SIM2_latest_extrait.csv.gz`: the header and the rows of `QUOT_SIM2_latest.csv.gz` (20,582,354 bytes, `Last-Modified`
2026-11-29 08:03:30 GMT, the 60 days from 2026-09-30 to 2026-11-28 of 9,892 cells) for six cells, downloaded on 2026-11-29 at
about 11:05 UTC from Météo-France's storage, rows kept unchanged (Licence Ouverte 2.0, see `SOURCES.md`): 360 rows. The cells nearest
Biarritz (LAMBX 2840, LAMBY 18410: SWI 0.776 and SSWI over 10 days -1.324 on 2026-11-28, "very dry"), Chamonix (9480, 21130: +1.89,
"extremely wet"), Paris (6040, 24250: -0.67), Ajaccio (11320, 16810), Brest (920, 24010) and Lyon (7960, 20890).

Used by `tests/test_pollen_index_soil_moisture.py` and `tests/test_live_feeds_tool.py`.
