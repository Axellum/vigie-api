# Recorded ECDC feeds

The three RSS feeds of the European Centre for Disease Prevention and Control read by `app/collectors/health.py`, recorded on
**2026-10-28 at 22:03:34 UTC** and played back by the tests (no test reaches the network). Each `<name>.xml.gz` is the body **as the
server sent it**, gzipped here only to keep the repository small; `<name>.headers.txt` has the address, the time of the recording
and the headers that matter (validators, cache lifetime). A request with the recorded `ETag` was answered `304` the same minute.

| File | From | What it holds |
| --- | --- | --- |
| `ecdc_epidemiological_updates` | `https://www.ecdc.europa.eu/en/taxonomy/term/1310/feed` | The ten latest epidemiological updates (an Ebola outbreak in the Democratic Republic of the Congo, worldwide overviews of chikungunya, MERS-CoV, cholera, dengue and mpox...), from 18 March to 19 October 2026 |
| `ecdc_risk_assessments` | `https://www.ecdc.europa.eu/en/taxonomy/term/1295/feed` | The ten latest threat and risk assessments, the first about Ebola cases imported to Kenya and Nigeria (23 October 2026) |
| `ecdc_threats_reports` | `https://www.ecdc.europa.eu/en/taxonomy/term/1505/feed` | The ten latest weekly Communicable disease threats reports (weeks 33 to 42) |

No item has a `category`: the feeds name no country. Licence of the content: CC BY 4.0 (`SOURCES.md`, "Health threats for travellers").

## Recorded CDC feed

The CDC's Travel Health Notices feed read by `app/collectors/health_cdc.py`, recorded on **2026-12-01 at 07:41:58 UTC** with a plain
`GET` (no validator: the server answered none and sent the whole body to a request with `If-Modified-Since`). `cdc_notices.xml.gz` is
the body **as the server sent it** (served as `text/html`, it is XML), gzipped here only to keep the repository small;
`cdc_notices.headers.txt` has the address and the headers that matter.

| File | From | What it holds |
| --- | --- | --- |
| `cdc_notices` | `https://wwwnc.cdc.gov/travel/rss/notices.xml` | The 25 latest Travel Health Notices (from 28 May 2025 to 25 November 2026; levels 1 to 4). Each item has a `description` too: it is kept here only to prove in the tests that it is never relayed |

No item has a `category`: the feed names no country. What is relayed and why: `SOURCES.md`, "Health threats for travellers".
