- **The Place page of the Home Assistant card** (ADR 0057): in France, two views swiped left and right. Water: the nearest river
  station that measures a flow, its height and flow with their 48 hours and the flow against the median of its month, the flood
  warning of Vigicrues nearby, and the nearest groundwater well with where its level stands for the season. Risks: what Géorisques
  knows of the place, at the position first then in the commune, with the link to its report. The integration asks both routes
  through `vigie/card/place` (read once a day for the risks, every 15 minutes for the water), and the online demo shows it.
