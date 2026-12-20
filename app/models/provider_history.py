"""The answers of the hourly history of each source (``GET /v1/providers/{provider_id}/history``, ``GET /v1/providers/month``, ADR 0069)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from app.public_errors import PublicErrorText

SELF_HOSTED_NOTE = "null when the source asked no self-hosted Open-Meteo instance"


class ProviderHour(BaseModel):
    """What one source did during one UTC hour, as this instance counted it."""

    hour_utc: int = Field(..., description="Start of the UTC hour (epoch seconds)")
    reads: int = Field(..., ge=0, description="Reads of the provider (one read can send several requests)")
    failures: int = Field(..., ge=0, description="Reads that failed (an error, a timeout, an answer that could not be read)")
    outages: int = Field(
        ..., ge=0, description="Times the circuit breaker opened after a success: a new outage (its failed retries are not counted again)"
    )
    requests: int = Field(..., ge=0, description="Requests sent and counted in the provider's quota (as `calls_24h` of the health)")
    budget_refusals: int = Field(..., ge=0, description="Reads not sent because the call budget was used up")
    self_hosted_calls: Optional[int] = Field(default=None, ge=0, description=f"Requests to the self-hosted instance; {SELF_HOSTED_NOTE}")
    kept_answers: Optional[int] = Field(
        default=None, ge=0, description=f"Held answers served because the instance was late (ADR 0039); {SELF_HOSTED_NOTE}"
    )
    public_fallbacks: Optional[int] = Field(
        default=None, ge=0, description=f"Requests sent to the public Open-Meteo API instead; {SELF_HOSTED_NOTE}"
    )
    last_error: PublicErrorText = Field(
        default=None, description="The last failure of the hour (secrets, request, position and private host removed); null when none"
    )
    last_error_utc: Optional[int] = Field(default=None, description="When that failure happened (UTC epoch seconds)")


class ProviderHistoryResponse(BaseModel):
    """The hours of one source, oldest first. An hour without a row: the source was not read (or the API did not run)."""

    provider_id: str
    since_utc: int = Field(..., description="Start of the first hour asked (UTC epoch seconds)")
    until_utc: int = Field(..., description="End of the last hour asked, the current one included")
    keep_days: Optional[int] = Field(..., description="How many days of history this instance keeps; null: everything")
    last_write_utc: Optional[int] = Field(
        ..., description="When the counts were last written (every 5 minutes); what was counted since is not in this answer yet"
    )
    hours: list[ProviderHour]


class ProviderMonthTotals(BaseModel):
    """One source over one month."""

    provider_id: str
    name: Optional[str] = Field(default=None, description="Its name; null for a source this instance no longer has")
    reads: int = Field(..., ge=0)
    failures: int = Field(..., ge=0)
    failure_share: Optional[float] = Field(
        ..., ge=0.0, le=1.0, description="failures / reads, rounded to 4 decimals; null when the source was not read"
    )
    outages: int = Field(..., ge=0, description="Times its circuit breaker opened after a success")
    hours_read: int = Field(..., ge=0, description="Hours in which it was read (or had a row)")
    hours_with_failures: int = Field(..., ge=0, description="Hours with at least one failure")
    hours_all_failed: int = Field(..., ge=0, description="Hours in which it was read and every read failed")
    requests: int = Field(..., ge=0)
    budget_refusals: int = Field(..., ge=0)
    self_hosted_calls: Optional[int] = Field(default=None, ge=0, description=SELF_HOSTED_NOTE)
    kept_answers: Optional[int] = Field(default=None, ge=0, description=SELF_HOSTED_NOTE)
    public_fallbacks: Optional[int] = Field(default=None, ge=0, description=SELF_HOSTED_NOTE)
    last_error: PublicErrorText = Field(default=None, description="Its last failure in the month (secrets, request, position and private host removed)")
    last_error_utc: Optional[int] = None


class ProviderMonthResponse(BaseModel):
    """Every source over one UTC month, as this instance counted it: all of it is Vigie's own count, nothing comes from a provider."""

    month: str = Field(..., description="The month, YYYY-MM (UTC)")
    since_utc: int
    until_utc: int = Field(..., description="End of the month, or now for the current month")
    hours_in_month: int = Field(..., ge=0, description="Hours from the start of the month to `until_utc`")
    hours_observed: int = Field(
        ...,
        ge=0,
        description="Hours with a row for any source: the hours this instance ran and counted. A gap is a time it did not run "
        "(a restart, a deployment), not an outage of a source",
    )
    keep_days: Optional[int] = Field(..., description="How many days of history this instance keeps; null: everything")
    last_write_utc: Optional[int] = Field(
        ..., description="When the counts were last written (every 5 minutes); what was counted since is not in this answer yet"
    )
    providers: list[ProviderMonthTotals]
