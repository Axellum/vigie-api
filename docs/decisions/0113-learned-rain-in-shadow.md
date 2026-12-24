# 0113. Rain at the ground and chances of rain, learned on the gauges, worked out in shadow

- Status: accepted
- Date: 2026-12-23
- Relates to: [ADR 0001](0001-two-repos-no-fabricated-data-frame-format.md), [ADR 0011](0011-unofficial-pre-alert-turkey-shadow-pilot.md), [ADR 0082](0082-rain-now-measured-by-the-radar.md)

## Context

The radar sees rain that does not reach the ground, and misses some that does. The owner asked whether the radar and what else is known could
be joined into a detector of our own. The archives of Météo-France (radar and 1,700 gauges, 2020 to 2024) allow one to be learned and
scored: on 48 days drawn at random and never used before, 12.7 % of false alarms against 32.3 % for the rule of ADR 0082 worked out again on
the same images without its PIAF clause, for 71.5 % of the rains found against 73.9 %. About half of the gain comes from learning on the radar
alone (22.1 % of false alarms), and half from the air at the ground and the rain the neighbouring gauges just measured, which this API
already reads and the gateway does not.

Archives are not the live data: these are checked afterwards, and complete.

## Decision

1. The calculation runs **in shadow**: at each radar image, at the public gauges, stored next to the database, served by no route and read by no
   field. A probability is a calculation: if it is shown one day, it will be under its own name, never as a measure (ADR 0001).
2. It is **off unless the owner turns it on** (`VIGIE_RAIN_MODEL_SHADOW=1`), and needs the gateway and the key of the stations.
3. The gateway works out the 52 inputs that come from the radar (`GET /v1/rain-model/inputs`, last image only), because it holds the images; this
   API adds the air and the rain of the stations. No measure is read twice, and the package of the stations is still asked once every 6
   minutes at most: turned on, the shadow asks for it all day (240 requests a day), instead of only when a client needs it.
4. What is missing stays missing: without the image, or one of the five 6-minute rains of the last half hour, the image has no file.
5. The files are kept 30 days. They are compared with what the gauges measured, on the same images as the rule of ADR 0082 and as the radar
   alone; the result decides whether it is shown, changed or dropped.

## Consequences

- A gauge never informs its own point, in the learning as in the shadow: the score holds for a place that has no gauge.
- After a start, nothing is worked out for about 30 minutes.
- The order of the gateway's 52 inputs is a contract between the two repositories (`app/data/rain-model.md`, in both).

## Not chosen

- **Correcting the gateway's four probabilities with a second, smaller model**, so that the gateway would send four numbers rather than 52: it loses
  0.011 to 0.014 of Brier score on the three half hours, more than the 0.010 allowed before the test.
- **Reading the stations in the gateway too**: the same package would be asked twice.
