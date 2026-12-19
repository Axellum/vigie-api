- **Drought metric, what one outcome is**: the help of `vigie_api_provider_availability_outcomes_total` now says one outcome per
  answer of zones kept, not per collection: when VigiEau's second request for a point (with its commune) is refused, fails or is
  not JSON, the first answer is the one kept and counted, and no failure is counted; the list of departments gives none. The
  counting itself is unchanged, and now tested on the second request.
