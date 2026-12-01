# Recorded Joint Typhoon Warning Center answers

Real answers of the JTWC (`https://www.metoc.navy.mil/jtwc/`), played back by the tests (no test reaches the network). The feed and
the warning texts of past storms were read **once, from the Internet Archive** (Wayback Machine, raw copies), because the feed holds
no storm in December: the copy is the archive's snapshot of the same address. The only change is that the warning texts, sent with
CRLF line ends, are stored with LF (the repository's rule); the three feeds are byte for byte what the archive holds.

| File | From | What it is |
| --- | --- | --- |
| `jtwc_2026-12-01_no_storm.rss` | `/jtwc/rss/jtwc.rss` read on 2026-12-01 at 08:03 UTC (the live feed) | The feed with **no storm**: one item saying there is no active tropical warning, one for the weather outlooks. 2,378 bytes. Sent with `ETag: "b2f1b8ebea164ea57009759fdb667917"` and `Last-Modified`, **no** `Cache-Control`, no compression; a request with `If-None-Match` is answered `304` with a head of 678 bytes |
| `jtwc_2026-10-28_nwpac_nio.rss` | archive snapshot of the feed, 2026-10-28 10:13 UTC | The western North Pacific and the north Indian Ocean in one item: **Super Typhoon 30W (In-fa)**, warning 20, and **Tropical Cyclone 02B (Arnab)**, warning 10 with "Final Warning"; and an item of the central and eastern Pacific with Tropical Storm 22E (Vance), which the API ignores (the NHC's basin) |
| `jtwc_2025-02-26_southern_hemisphere.rss` | archive snapshot of the feed, 2025-02-26 17:51 UTC | The southern hemisphere with five storms (Honde 23S, Alfred 18P, Seru 21P, Garance 22S, Bianca 20S) |
| `wp3026web.txt` | archive snapshot of `/jtwc/products/wp3026web.txt`, 2026-10-28 09:48 UTC | The warning 020 of Super Typhoon 30W (In-fa) (`WTPN31 PGTW 280900`): 130 kt, gusts 160 kt, 15.1 N 158.9 E, forecast to 120 hours |
| `io0226web.txt` | archive snapshot of `/jtwc/products/io0226web.txt`, 2026-10-28 10:11 UTC | The warning 010 of Tropical Cyclone 02B (Arnab) (`WTIO31 PGTW 280900`), north Indian Ocean: 55 kt, 16.4 N 81.8 E, dissipating over land |
| `sh1825web.txt` | archive snapshot of `/jtwc/products/sh1825web.txt`, 2025-02-26 17:50 UTC | The warning 011 of Tropical Cyclone 18P (Alfred) (`WTPS31 PGTW 261500`), south Pacific: 85 kt, 15.5 S 155.4 E; its 72-hour forecast is on 1 March (a month end) |
| `sh2325web.txt`, `sh2025web.txt` | archive snapshots, 2025-02-26 17:49 UTC | The warnings of Tropical Cyclone 23S (Honde, 23.4 S 38.8 E, Mozambique Channel) and 20S (Bianca, which the forecast says dissipates over water) (`WTXS`), southern Indian Ocean |

The archive holds no copy of the texts of Seru (21P) and Garance (22S) of that moment: the tests that play the southern feed
answer them with a 403, which is what the JTWC's server (S3 behind CloudFront) answers for a file that is not there.

Public information, "may be freely distributed or copied" (the JTWC's Products and Services Notice, see `SOURCES.md`).
