- **The times of `GET /v1/cap/alerts` write UTC as `-00:00`**, as OASIS CAP 1.2 requires (§3.2.1, §3.2.2, §3.3.2: "The timezone for
  UTC MUST be represented as "-00:00""): `sent` and `effective` were written `+00:00`. The same instant, in whole seconds; only the
  sign changes. `generated_at`, the time of the JSON envelope of this API, is not a CAP element and is written as before.
