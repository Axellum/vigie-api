- **`status` of `GET /v1/health` is `degraded` or `down` when core sources are out** (ADR 0148). It said `ok` as long as a single source answered. A monitor that only checks that
  the API serves should accept `degraded`.
