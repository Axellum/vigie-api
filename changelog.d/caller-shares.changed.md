- **Call budgets**: one caller now gets at most a share of the budget of a provider asked place by place (`VIGIE_CALLER_SHARE`,
  0.2 by default; what an Open-Meteo instance of your own answers does not count). Past it, it gets what it would get with the budget
  used up: what the cache holds, the fallback source, or a value said missing. An instance without a proxy that sets
  `X-Forwarded-For` is unchanged.
