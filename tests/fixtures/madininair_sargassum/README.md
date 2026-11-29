# Madininair sargassum bulletin, recorded answer

`bulletin_public_2026-11-28.json`: the whole answer of Madininair's public API
`https://api-madininair.fr/api/mesures_sargasses/bulletin/public?date_jour=2026-11-28`, downloaded on 2026-11-29 at about 14:50 UTC
(7,576 bytes, unchanged): 32 rows, H2S and NH3 of the 16 fixed sites of the sargassum network of Martinique, the means of the 24 hours
published at noon in Martinique, with Madininair's level ("Très faible" to "Moyen" that day) and the share of the time each sensor worked.
Licence Ouverte 2.0, "Source : Madininair – Observatoire de la qualité de l'air en Martinique" (see `SOURCES.md`). The same day asked on
2026-11-29 before noon in Martinique (`date_jour=2026-11-29`) answered `[]`; the tests write that answer themselves.

Used by `tests/test_sargassum_gases.py` and `tests/test_live_feeds_tool.py`.
