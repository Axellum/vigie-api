# 0079. The ASNR's notices of incidents in the French nuclear installations, with the site they name

- Status: accepted. Builds on ADR 0014 (an official text kept untouched, what Vigie works out named in `derived`) and ADR 0057 (references of a place, not warnings: the same family of French public sources).
- Date: 2026-12-01

## Context

The Autorité de sûreté nucléaire et de radioprotection (ASNR) publishes a notice for each significant event of a nuclear installation in
France (an « avis d'incident »), in an RSS 2.0 feed: `https://reglementation-controle.asnr.fr/rss/avis-incidents-INB`. It is listed with the ASNR's
other feeds in the dataset "Flux RSS de l'Autorité de sûreté nucléaire et de radioprotection" on data.gouv.fr, whose licence is Licence Ouverte 2.0
(`lov2` through the API of data.gouv.fr, read on 2026-12-01). The owner wants a read-only route of these notices, near a position if asked.

What the feed gives (answer of 2026-12-01, recorded in `tests/fixtures/asnr`): 50 items from 2026-04-08 to 2026-11-30, 44 kB. Each item has a French
`title`, a `pubDate` (when the ASNR **published** the notice: the day of the event is in the text), a `link`, a `guid` and a `description` of
one to four sentences. **No category and no position.** The server answers `Last-Modified` (no `ETag`) and
`cache-control: public, s-maxage=600, stale-while-revalidate=300, stale-if-error=300`.

## Decision

**A collector** (`app/collectors/asnr_nuclear.py`, source `asnr_nuclear_notices`) asks the feed with `If-Modified-Since` when it holds a copy and
keeps it the `s-maxage` the server says, between 10 minutes and an hour (`cache_lifetime_s`). A 304 keeps the notices and the validator. It is asked
only when a client asks (no scheduler task), so a quiet instance sends nothing. The 10 minutes are the server's own lifetime: asking more often
cannot give a newer answer from its cache, and the feed changes a few times a month (50 items over seven months), so the next ask is a 304 almost
every time. When the ASNR fails, the last copy is served and says `stale: true`; with no copy the answer is `unavailable`. Nothing is added to the
budget table: the ASNR publishes no quota, and the route sends at most 144 requests a day.

**A route**, `GET /v1/nuclear/notices`, read-only (nothing to change, so nothing for the admin token of rule 17), newest first:

- the ASNR's `title`, `description`, `published_utc` and `url`, **as given** (French; tags and entities removed the way the ECDC's feed is);
- `site`: the nuclear site the title or the text names (`id`, `name`, position and, with `lat` and `lon`, `distance_km`), **worked out by Vigie**;
- `ines_level`: the number of « niveau N de l'échelle INES » when the text states one, **worked out by Vigie**;
- `derived: ["site", "ines_level"]` on each notice (rules 13 and 15: the ASNR's words stay the ASNR's; what is ours is named).

Options: `lat` and `lon` together, `radius_km` (default 100, at most 500; only with a position) and `days` (1 to 3,650). With a position, only the
notices whose site lies within the radius are kept, ordered as before; the notices of the period that name no known site cannot be placed and are
left out, **counted in `unplaced`** so that the answer does not hide them. Without a position every notice is listed, whether it has a site or not.

**The site is found, never guessed.** The table is `app/data/nuclear-sites.json` (29 sites, 5.7 kB, built by `tools/build_nuclear_sites.py`, notice in
`app/data/nuclear-sites.NOTICE.md`): the 18 sites of the reactors in operation, with the positions of EDF's open data "Centrales de production
nucléaire d'EDF SA" (Licence Ouverte 2.0, the dataset's own `Point gps (wsg84)`), and 11 others the EDF dataset does not hold, with the position
of their Wikidata item (CC0, `P625`): Fessenheim, Brennilis, Creys-Malville, La Hague, Marcoule, Cadarache, Saclay, Fontenay-aux-Roses, the Institut
Laue-Langevin, and the Andra storage centres of the Aube and of the Manche. A site is found when the text contains one of its names, compared without
accents or capitals and with every hyphen, apostrophe or « n° » made a space (« centrale nucléaire de Cattenom », « site de Cadarache », « réacteur n° 1
et 2 de la centrale nucléaire de Chinon B », « SAINT LAURENT DES EAUX »). A text that names **no** known site, or **two different** ones, has
`site: null` and is still listed: it is never dropped and never placed at a guess (« EDF a déclaré… du réacteur 1 » names no site; a Framatome notice
names none either).

**The INES level is stated or `null`.** Only a sentence that names INES is read, so a « niveau » of something else is not taken. An event « non classé »
or « hors échelle », a text without a level, and a text that states two different levels (rated 0 first, then 1: not resolved here) give `null`; `0` is a
level the text states, not the absence of one, and a level beyond 7 is not read.

**It is not a hazard, not a vigilance, and never a notification.** An incident notice at INES level 0 or 1 is not a danger to the public; a real accident
is told to the public by the prefecture and by FR-Alert, not by this route. So nothing enters `/v1/geojson/hazards`, the embedded frame, the events,
the local alert level or the Home Assistant integration; a notice has no `severity`; the route and the answer's `note` say it. The
OpenAPI description says it too.

## Consequences

- `GET /v1/health` lists the collector like the others; `docs/data-sources.md` (and `.fr.md`) give its cost; the credit is in every answer; the
  commercial table says `allowed` (Licence Ouverte 2.0).
- The check of the live feeds (`tools/check_live_feeds.py`, the weekly workflow) reads the feed and counts the sites found.
- A site the table does not hold is not placed: a new site is a line of `tools/build_nuclear_sites.py` (with its names) and a rebuild.
- Not done: the notices of the other ASNR feeds (the medical and industrial domains, the reactor shutdowns), the date of the event (it is in the
  text, in French, and is not read), the installation or the reactor number inside a site, a map layer, any alert.

## Measured (2026-12-01, the feed recorded that day)

- 50 items, every one with a title, a link and a date; 39 of them name a known site, 11 do not (EDF or a company named without its site, a radiography
  company); 3 state an INES level, all « niveau 1 ». One of the 11 that name no site (« Reclassement d'un évènement significatif pour la sûreté »,
  EDF, level 1) states one, and two of Cattenom do.
- Around Cattenom (49.416 N, 6.218 E), `radius_km=10` keeps the 5 notices of Cattenom and counts 11 unplaced; `radius_km=500` adds Chooz (127 km),
  Fessenheim (195 km), Nogent and Gravelines.

## Not verified

- **The 304.** The answer carries `Last-Modified`, but no request with `If-Modified-Since` was sent to the ASNR: the only request to it outside the tests
  was the one that recorded the feed. That the server (a Varnish cache) answers 304 is expected, not seen; without it the cost is one 44 kB read every
  10 minutes at most.
- **The licence of the address read.** data.gouv.fr lists the feed at the address of the ASN (`asn.fr/rss/avis-incidents-INB`); the address read here is the one
  of the ASNR's site. The notices are the same in the two lists, but a page of the ASNR that says the second is under Licence Ouverte 2.0 was not read.
  `app/commercial.py` and `SOURCES.md` say `allowed` on the dataset's licence and name this.
- **The positions of Wikidata** (11 sites) are volunteers' work, not an official source; each is kept with its item to be checked. Where the position lies in a
  large site was not measured. The names of the sites of the table were chosen from the 50 notices read and from the sites of the EDF dataset: a site named
  otherwise in a later notice is not found until its name is added.
- **Whether a notice's `pubDate`** is the day the ASNR published it (read as such) or the day it last updated it: the feed does not say.
