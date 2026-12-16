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
  a count of places or countries asked, which would put positions in the database.
