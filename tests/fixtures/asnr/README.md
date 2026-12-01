# ASNR, notices of incidents in the nuclear installations, recorded on 2026-12-01

The feed of the Autorité de sûreté nucléaire et de radioprotection (ASNR) for ADR 0079, used by `tests/test_nuclear_notices.py` and
`tests/test_live_feeds_tool.py`. Licence Ouverte 2.0 (the dataset "Flux RSS de l'Autorité de sûreté nucléaire et de radioprotection" on
data.gouv.fr, read on 2026-12-01).

- `avis-incidents-INB.xml`: `GET https://reglementation-controle.asnr.fr/rss/avis-incidents-INB`, as received (UTF-8, RSS 2.0, 50 items from
  2026-04-08 to 2026-11-30, 43,725 bytes). Each item has a French `title`, `pubDate`, `link`, `author`, `guid` and `description`; no
  category and no position.
- `headers.txt`: the status line and the headers of that answer without the `Content-Security-Policy` (`Last-Modified: Mon, 30 Nov 2026
  16:28:05 GMT`, no `ETag`, `cache-control: public, s-maxage=600, stale-while-revalidate=300, stale-if-error=300`,
  `Content-Type: application/xhtml+xml`).

What the recorded items give (the tests pin these figures): 39 of the 50 name a site Vigie knows, 3 state an INES level (all level 1).
