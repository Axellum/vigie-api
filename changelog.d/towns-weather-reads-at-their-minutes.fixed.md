- **Towns, reads at their minutes only** (ADR 0091): with the scheduler on, a visitor's request of `GET /v1/towns/weather` read the
  list again once the answer was 30 minutes old, so from 37 past a third read an hour came ten minutes before the scheduler's read at
  47 (108 requests an hour instead of 72 with steady visitors); a request now reads only an answer an hour old, which the scheduler's
  reads never leave. A reading whose time is earlier than the one held for its node (an instance gone back to an older run) no longer
  replaces it, after a restart too. The README called `rain_3h_mm` the rain of the "next three hours": it is the rain of the three hours
  from the start of the hour in progress.
