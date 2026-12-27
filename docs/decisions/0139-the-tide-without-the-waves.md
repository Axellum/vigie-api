# 0139. The tide without the waves

- Status: accepted by the owner on 2026-12-27
- Date: 2026-12-27
- Relates to: [ADR 0105](0105-tides-fes2022b-and-refmar-harmonics.md), [ADR 0131](0131-the-beaches-that-face-the-open-sea.md)

## Context

A beach whose `exposure` is not known shows neither the waves nor the tide (ADR 0131). Below the walls of Saint-Malo, at Douarnenez and at Saint-Jean-de-Luz the tide was hidden with the waves, although it is known: a breakwater or a headland stops the waves, not the tide.

## Decision

1. The tide of the open sea holds at a beach or a bathing site **without an answer** when its water reaches the wide sea of ADR 0131 within **2 km**, through water **300 m wide** at least. One starts in the water that touches the beach (350 m round it, however narrow), never across a bar of sand; where two waters are as near, both must reach the sea. The rule is in `tools/build_tide_reach.py`; it reads the shape of the coast, and no name but those of point 3.
2. A `sheltered` beach stays without a tide.
3. Left out by hand: the **Gironde** above the line from Royan to the Pointe de Grave (the rule takes it for the sea; at Pauillac the model is 16 minutes early), the **overseas** (lagoons, and no gauge there it was compared with), and the pools the sea fills over a wall (`POOLS`).
4. `GET /v1/beaches/tides` names these places in **`tide_without_waves`**. They have **no curve** there: the website, the card and the released apps take a curve for the open sea and would show its waves. `exposure` is unchanged. A client reads the tide of the place from `GET /v1/tides`, as before.

## What was checked

The model was compared with the 64 harmonic gauges (REFMAR) over 30 days, and the way to the sea worked out for each gauge:

- 14 gauges pass. 11 are gauges of the open coast: the model is 0 to 6 minutes off (median of each), nine turns in ten within 25 minutes, and its range within 5 %. At the three round Le Havre and Honfleur, where the high water lasts, nine turns in ten are within 35 to 55 minutes only. The three others are in the Gironde (point 3).
- Ars-en-Ré (40 minutes off), Arcachon (51), Rochefort (38), Brest (23), Nantes, Bordeaux and the gauges up the Adour do not pass.
- "A gauge near" would not have been enough: up the Adour, two gauges 6 km apart have tides 22 minutes apart.

Of the 1,471 beaches and bathing sites looked at, the tide holds at **1,062** (710 beaches and 352 sites); 353 of them are on the Mediterranean, where the tide is about 40 cm. None in the bay of Arcachon, the roadstead of Brest, the Rance above its dam, the ria of Étel, the lagoon of Berre or the lake of Hossegor (`tests/test_tide_reach.py`): most of the beaches there are `sheltered`, and the rule, asked about them all the same, refuses them all.

## Consequences

- The rule is on the careful side: a cove less than 300 m wide (Collioure, Sormiou) stays without a tide.
- At Douarnenez no gauge is near enough to compare the hour with.
- To run again after the beaches or the bathing sites: `python tools/build_tide_reach.py --cache-dir DIR`. A test fails when the file names a place that has an `exposure` since.
