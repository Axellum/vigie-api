# Atmo France pollen index, recorded extract

`ind_national_pol_2026-11-29_extrait.csv`: the header and 15 rows (7 communes) of the answer of Atmo Data's open WFS
(`data.atmo-france.org/geoserver/ind_pol/ows`, layer `ind_pol:ind_national_pol`, `outputFormat=csv`, the columns of
`app/collectors/atmo_pollen.py` without the shapes, `date_ech>='2026-11-29'`), downloaded on 2026-11-29 at about 11:10 UTC
(75,332 rows for 34,806 communes, 1,043,241 bytes compressed). Rows kept unchanged (ODbL, "Source des données : Atmo France/AASQA",
see `SOURCES.md`): the communes Biarritz (64122), its neighbours Anglet (64024) and Bayonne (64102), Paris (75056), Chamonix-Mont-Blanc (74056), Ajaccio (2A004) and
Brest (29019); two or three days each (Airparif gives the day after tomorrow, the other associations stop at tomorrow). Out of season:
every level is 1 ("Très faible") and every concentration 0. Tests that need another level change a copy of a row in the test itself.

Used by `tests/test_pollen_index_soil_moisture.py` and `tests/test_live_feeds_tool.py`.
