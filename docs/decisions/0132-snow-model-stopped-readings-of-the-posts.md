# 0132. A snow model that stopped gives way to the readings of the climatological posts

Date: 2026-12-26

## Context

Météo-France's snow model (ADR 0053) gave no new day after 2026-12-16 (read on 2026-12-26), and the API would have shown that day for as
long as nothing replaced it. The snow stations' file stopped on 2026-12-23. No end of the dataset was found announced.

Candidates to stand in for the model were measured against it over December 2025 to April 2026 (bulletin, posts, snow stations, a weather
model): none was closer to it than its own map kept for ten days. The kept map drifted: a median gap of 13 cm and 31 cm in eight cases out
of ten after 10 days, 18 and 41 cm after 15, 22 and 47 cm after 20.

## Decision

- A model day more than 14 days old is not shown: no `levels` in `/v1/snow/depth`, `unavailable` in `/v1/ski/snow-summary`.
- `/v1/snow/depth` then gives `measures`: up to 3 readings of the daily climatology of Météo-France's posts (`NEIGETOT06`), at most 3 days
  old, within 15 km, between the base and the top (300 m of margin). Each with its name, altitude, distance and date.
- A measure is never written in the levels, nor extended to another altitude, nor averaged.
- The model is shown again as soon as it gives a recent day.

## Consequences

- A new dataset of a provider already read. 14 more files are read, only while the model has stopped.
- Where no post stands, nothing is given. Over the winter 2025-2026, posts and stations together covered about 90 % of the domain-days
  within 15 km, against 61 % for the snow stations alone.
- The summary of the ski areas (the pills of the maps) shows no depth while the model has stopped.
- Clients that only draw `levels` hide the block until they read `measures`.
