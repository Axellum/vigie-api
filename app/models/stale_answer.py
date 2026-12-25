"""The two fields of an answer that may be the last one of its source, served after the source failed (ADR 0099)."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, SerializerFunctionWrapHandler, model_serializer


class StaleAnswer(BaseModel):
    """``stale`` and ``fetched_age_s`` when the source could not be read and its last answer is served (from memory, or the copy kept
    in the database before a restart); a fresh answer carries neither field and reads as it always did."""

    stale: bool = Field(
        default=False,
        description="True when the source could not be read and its last answer is served (up to a maximum age); absent when fresh",
    )
    fetched_age_s: Optional[int] = Field(
        default=None, ge=0, description="Age of the answer served when `stale` (seconds, since the source gave it); absent when fresh"
    )

    @model_serializer(mode="wrap")
    def _fresh_reads_as_before(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        """``stale`` and ``fetched_age_s`` are there for a stale answer only, after the fields of the answer."""
        data = handler(self)
        if isinstance(data, dict):
            stale, age = data.pop("stale", None), data.pop("fetched_age_s", None)
            if self.stale:
                data["stale"], data["fetched_age_s"] = stale, age
        return data


class StaleAge(BaseModel):
    """``fetched_age_s`` for an answer that always carries its ``stale`` flag (an avalanche bulletin, the nuclear notices): right after
    ``stale``, and only when it is true; a fresh answer reads as it always did."""

    fetched_age_s: Optional[int] = Field(
        default=None, ge=0, description="Age of the answer served when `stale` (seconds, since the source gave it); absent when fresh"
    )

    @model_serializer(mode="wrap")
    def _age_when_stale(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        data = handler(self)
        if isinstance(data, dict):
            age = data.pop("fetched_age_s", None)
            if getattr(self, "stale", False):
                placed: dict = {}
                for key, value in data.items():
                    placed[key] = value
                    if key == "stale":
                        placed["fetched_age_s"] = age
                data = placed
        return data


class StaleWhenOld(BaseModel):
    """``stale`` and ``fetched_age_s`` of an answer that carried neither: both are absent from a fresh one, which reads as it always did."""

    stale: bool = Field(default=False, description="True when the source failed and its last answer is served; absent when fresh")
    fetched_age_s: Optional[int] = Field(default=None, ge=0, description="Age of the answer served when `stale` (seconds); absent when fresh")

    @model_serializer(mode="wrap")
    def _only_when_stale(self, handler: SerializerFunctionWrapHandler):  # no return type: the JSON schema stays the model's
        data = handler(self)
        if isinstance(data, dict):
            held = {key: data.pop(key, None) for key in ("stale", "fetched_age_s")}
            if self.stale:
                data.update(held)
        return data
