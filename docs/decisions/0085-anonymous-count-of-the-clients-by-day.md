# 0085. An anonymous count of the clients that read the API each day

- Status: proposed (a draft pull request; the instance's owner decides whether to turn it on)
- Date: 2026-12-16
- Number: given by `scripts/prochain_adr.py` on 2026-12-16, reserved in the state file of the project the same day.

## Context

The API is read by Home Assistant, by displays and by the site, and its owner does not know by how many. The reverse proxy keeps no
access log on purpose. Its metrics and the API's count the requests by route and the refusals of the rate limit, and the rate limit
holds the addresses it has seen inside its window (an hour at most), which gives an order of magnitude of the addresses of the hour
(measured on 2026-12-16: about 35 an hour on `/v1/point`). None of this gives the callers of a day, nor their kind, and the other
figures about use (stars, visits of the repositories) say little about who runs it. The Android app already counts the phones that open it, once a day, with no
identifier ([the hello of the app](https://github.com/Axellum/vigie-web), a count per day, platform, version and surface). The API
has nothing of the kind, and a client of the API cannot be asked to say hello: most of them are other people's Home Assistants.

The count has to answer "about how many different clients read this instance, and which kind", and must not become a way to follow
anybody: no address, no header, no path, no position may reach the disk.

## Decision

1. **Off unless the owner turns it on** (`VIGIE_CLIENT_COUNT=1`). With it off, nothing is observed and no table is made. The code
   is in the repository, the instance's owner decides, as for `VIGIE_ENABLE_SIMULATION`.
2. **What is observed**: a `GET` of `/v1/…` other than `/v1/health`, on its way through a middleware that changes nothing about the
   answer and never fails it. Its address (the first of `X-Forwarded-For`, which the project's proxy sets, else the peer's; an IPv6
   address by its /64, as the proxy's rate limit does) and the first word of its `User-Agent` (`HomeAssistant`, `Mozilla`, `okhttp`;
   at most 24 characters, lower case; never the version nor the rest).
3. **Where the address lives**: in memory only, as an 8-byte hash keyed with 16 random bytes drawn when the day starts, in a set per
   day and family. The key is never written; the day's set and key are dropped after the first write that follows midnight (UTC).
   From then on the hashes cannot be matched with any address, not even by the owner. The sets are capped (100,000 callers a family,
   40 families a day, the rest under `other`), so a script that makes up addresses or user agents fills a counter, not the memory or
   the disk.
4. **What is stored**: one row per day, family and run of the server in `client_usage` (`day`, `family`, `segment`, `callers`,
   `reads`), written every ten minutes and when the server stops. `python -m app.client_usage` reads it (the module is in the image; a script under `scripts/` is not): callers are the largest count
   of the day's runs (a restart starts the set again, so the figure is then a lower bound), reads are their sum. Nothing serves it
   over HTTP.
5. **What it means, and does not**: callers are addresses, not people. Several clients behind one home count once; a phone that
   changes address counts twice; the site's own server counts as one caller. It is an order of magnitude, and is written so wherever
   it is shown.

## Consequences

- The owner gets, for the first time, a figure per day and per kind of client (Home Assistant, browsers, others), without a log and
  without asking anybody anything. It does not say how many people run the Tab5 or the displays: those read through Home Assistant,
  which counts as one caller per home.
- Turning it on is a decision about the instance's visitors. It is documented here and in the README (`VIGIE_CLIENT_COUNT`); the
  site's privacy page and the record of processing of the site describe the site, not the API, and are not changed by this.
- The address is read from a header that a client can forge when the API is reached without the proxy. That only skews the owner's own
  counts; nothing else reads it. A public instance should be behind a proxy that sets `X-Forwarded-For`.
- Not done, on purpose: a count of versions of Home Assistant or of the integration, which would need the rest of the `User-Agent`;
  a count of places asked, which would put positions in the database. The countries of the places asked are the complement below.

## Complement of 2026-12-26: the countries of the places asked

- Status: proposed, off by default. Nothing is counted until the owner sets `VIGIE_PLACE_COUNTRY_COUNT=1`, and the text below is on
  the privacy page of the site before that.

The count above says which kind of client reads the API, not what part of the world it is used for. That second question helps to
choose which sources to look after. It is answered by the country of the **place** asked, which is not the country of the caller:
somebody in Canada who reads the weather of Lyon adds one to France. The country of the callers is not worked out anywhere.

1. **What is observed** (`app/place_countries.py`): an accepted `GET` of `/v1/point` or `/v1/points`. The country comes from the
   borders bundled with the API, with no request to anybody. A request that names several places adds one to each country among them.
2. **What is left out.** The read-ahead of the towns (ADR 0087) goes through no route. A request without `X-Forwarded-For` did not come
   through the public proxy: it is the site's server, which asks for its visitors, or a check on the machine (the same rule as
   `app/callers.py`). So the visitors of the site are not in this count, and an instance with no proxy counts nothing. The daily check
   of the public instance (`tools/check_served_points.py`, 12 places, from GitHub) comes as anybody does and is counted, as one caller.
3. **A country is named only once five different callers asked about it that day**; until then its reads go to `other`. A threshold on
   the reads was tried first and dropped: the Home Assistant integration reads about 144 times a day, so one home would have named its
   country. Five and not two, because one person can be three callers: the home over IPv4, over IPv6, and the phone outside.
4. **What is held in memory**, per country of the borders file at most: a number, and up to four hashes of callers. The hash is the one
   `app/callers.py` already makes of each address, under a key drawn at the start of the process and never written. The hashes of a
   country go as soon as it is named, the others within ten minutes after midnight (UTC), even when the
   database cannot be written. No position.
5. **What is stored**, in `place_country_usage` (`day`, `country`, `segment`, `reads_at_least`): a power of ten (`100` is "100 to 999").
   The exact numbers never reach the disk; `segment` is a number drawn at random at each start, which no other table holds. No metric,
   log line or route carries a country. A day is deleted after thirteen months, by the running count or, once it is turned off, at
   each start of the server; the copies of the database made by the owner's backups live as long as those backups
   (check that length against the text below before putting it online).
6. **Not crossed with the family of the client.** A software read by one person, crossed with a country, says where that person looks.
   With a threshold on the callers, the crossing would hide the small projects, the only ones it would be for.

What stays, and what it costs: the two tables share the day, so somebody who holds the database can see that a software and a country
appear on the same days; the country then has at least five callers. Five addresses may be fewer than five people. In exchange,
on an instance with few readers most countries stay in `other`. The figures are lower bounds: a restart starts the day and its
callers again.

Measured on a PC (Windows, Python 3.12, not the server): one place takes 0.02 ms in France and 0.06 ms at random over the world (0.25
and 0.44 ms at the 99th percentile). Forty places in one `/v1/points` take 1 to 3 ms, and 17 to 29 ms in the worst cases found (forty
points at sea along a coast such as Baffin Island's). The borders are read once, at the start.

### Text for the privacy page, to put online before turning it on

After the sentence about the count of addresses ("L'API Vigie compte aussi combien d'adresses…" / "The Vigie API also counts how many
addresses…"):

> Elle compte aussi, chaque jour, de quels pays les applis et les écrans qui la lisent directement lui demandent la météo : le pays
> du lieu demandé (souvent le vôtre), sans chercher où vous êtes. Les visites de ce site n'y sont pas. Ce compte ne garde ni le lieu,
> ni l'adresse, ni le logiciel : seulement un ordre de grandeur par pays (« 100 à 999 demandes »), pendant treize mois, et jusqu'à
> trois mois de plus dans les sauvegardes. Un pays demandé depuis moins de cinq adresses dans la journée n'est pas nommé ; pour le savoir, une empreinte
> de l'adresse reste en mémoire, au plus jusqu'au lendemain.

> It also counts, each day, which countries the apps and displays that read it directly ask the weather of: the country of the place
> asked (often yours), without working out where you are. Visits to this site are not in it. This count keeps neither the place, nor
> the address, nor the software: only an order of magnitude per country ("100 to 999 requests"), for thirteen months, and up to three
> months more in the backups. A country asked about from fewer than five addresses in the day is not named; to know that, a fingerprint of the
> address stays in memory, until the next day at most.
