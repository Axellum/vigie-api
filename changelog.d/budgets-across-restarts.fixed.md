- **Call budgets**: what each budget has spent is kept across a restart (one database row for each quota: minutes and weights, no place and no caller), so
  that an instance that has just started does not ask a provider for more than it allows (ADR 0138).
