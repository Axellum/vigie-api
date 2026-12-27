# 0138. What a call budget spent survives a restart

- Status: accepted. Builds on the call budgets of `app/collectors/budget.py` and stays inside the bounds of ADR 0099.
- Date: 2026-12-27

## Context

A provider that publishes a limit has a budget here: 90 % of the limit, counted over sliding windows. The windows were in memory
only, so a process that had just started believed nothing had been spent, while the provider went on counting what the process before
it had sent. In the worst case both sent a whole budget in the same window: 180 % of the limit of the provider. The provider
then refuses, three refusals open the circuit breaker, and every place without an answer in memory goes without for that time.

Every deployment is a restart.

## Decision

- What each budget spent is kept in the database: one row for each group of quota (`provider_budgets`), the weight of each minute of its
  longest window (a day at most).
- It is written every minute when it changed, and when the application stops (`app/services/budget_memory.py`). A process that dies without
  stopping loses at most the last minute.
- It is read once, at the start, before the first request. A minute counts at its end, so a window ends up to a minute late rather than early. For the
  first minute or two after a restart a limit of one minute may therefore refuse calls the provider would have taken.
- A row that cannot be read, or a minute still to come (a clock set back), is left out: the API starts all the same, as it did before.

A row holds the name of the quota, minutes and weights. It holds **no place, no caller and no request**, so the rule of ADR 0099 (no position
is written) stands.

## What it does not do

- The answers read place by place are still lost at a restart. A place that is asked again is read again, inside what is left
  of the budget; past it, the answer says that the source is not known now, as it does when a budget is used up.
- The share of each caller (`VIGIE_CALLER_SHARE`) starts again from zero: a caller is known by a key drawn at the start of the process.
- The state of the circuit breakers is not kept.
- The ceiling of the radar images computed by our own gateway is not kept: it is no limit of a provider.
