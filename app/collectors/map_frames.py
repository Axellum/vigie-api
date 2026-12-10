"""The frames of the forecast maps at every step of the one time axis of the map (ADR 0062): the engine the wind, rain, cloud and
quarter-hour rain collectors share.

**What it holds.** For each grid (a *level*: ``france``, ``europe``, ``world``) a set of frames, one per valid time, each made from
one model run. A *frame* is an image (a PNG) with what places it on the map; the collectors make them from the WCS of Météo-France's
API portal (one request per parameter and per step: the portal refuses a range of time, ``InvalidSubsetting``, measured on 2026-11-29).
What the answer serves, for each level, is **one run**: the newest run whose frames cover every step of the window, else the run that
covers the most steps. So that a run's frames are never mixed with another's, the answer says one ``run_utc`` for a level, and a
new run takes over only when it is whole (or covers more than the one before).

**Made in the background, paced.** A new run is a few hundred requests; a visitor never waits for them. A read of the map makes at
most the first frame of each level before answering (a cold server), then starts a *fill*: one task that makes the missing frames of
the newest run nearest hour first, one request at a time, spaced by a ``Pacer`` shared by every reader of the same portal API (30 a
minute: the portal's plan is 50 a minute for an API, and the other readers of the key keep their share). A run the portal publishes
step by step (it does: the first steps of a run are listed while the later ones are not yet) is read as far as it goes, the first
missing step is asked again every ``FRAME_RETRY_S``, and the older run answers until the new one covers as much.

**Kept on disk.** Every frame made is written to ``VIGIE_MAP_IMAGES_DIR`` (``app/collectors/map_image_store.py``) and read back at
start (``restore``): a restart asks the portal again only for what it does not have. Only the two newest runs of a level are kept.

**Asked for.** Nothing is made for a map nobody looks at: the scheduler prepares the next hour only when a visitor asked for the map
within the last day (``last_asked_utc``), and a fill starts only from a read.

A collector subclasses ``HourlyMapCollector`` and says: its levels, the steps of a level (``targets``), the runs that may hold them
(``candidate_runs``, ``can_hold``), how a frame is made (``make_frame``), and how a frame is written and read back.
"""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Generic, Optional, TypeVar

import httpx

from app import clock
from app.collectors.base import METEO_FRANCE_PORTAL_CONNECTION, BaseCollector, Collected
from app.collectors.budget import BudgetExhaustedError
from app.collectors.map_image_store import MapImageStore, StoredImage
from app.models.schemas import ProviderHealth

log = logging.getLogger(__name__)

HOURS_AHEAD = 48  # the far end of the time axis, from the hour nearest to now
RUNS_TRIED = 3
MISSING_RETRY_S = 15 * 60  # a run that had not its first step is asked again after this long
FRAME_RETRY_S = 10 * 60  # the first missing step of a run still being published is asked again after this long
SETTLE_S = 4 * 3600  # a run older than its publication delay plus this is not asked again for the steps it still lacks
KEEP_RUNS = 2  # the runs of a level kept in memory and on disk
KEEP_PAST_S = 4 * 3600  # a frame whose step is older than this is forgotten
COMPLETE_FRESH_S = 900  # an answer with every frame is made again after this long, at most (a new run is looked for then)
INCOMPLETE_FRESH_S = 60  # an answer made while the fill is still going is made again after this long
PREPARE_WAIT_S = 45.0  # how long ``prepare`` waits for the fill
MAX_ROUNDS = 4

# Requests a minute from this server to one API of the portal, all readers of it together (the portal's plan is 50 a minute for each
# API, shared with whatever else uses the key; the call budget of ``budget.py`` is the second wall, at 45 for AROME and ARPEGE together,
# so that the two rates here add up to 42).
PORTAL_REQUESTS_PER_MINUTE = {"arome": 30.0, "arpege": 12.0, "aromepi": 12.0}


class RunMissingError(LookupError):
    """The run does not have this step (yet): the portal answered 400 or 404."""


class Pacer:
    """Spaces the requests of every reader of one portal API: each takes the next slot, ``interval_s`` after the one before."""

    def __init__(self, per_minute: float) -> None:
        self.interval_s = 60.0 / per_minute
        self._next = 0.0

    async def wait(self) -> None:
        now = clock.monotonic()
        slot = max(now, self._next)
        self._next = slot + self.interval_s
        if slot > now and self.interval_s > 0:
            await clock.sleep(slot - now)


PACERS: dict[str, Pacer] = {name: Pacer(rate) for name, rate in PORTAL_REQUESTS_PER_MINUTE.items()}


def pacer_for(service: str) -> Pacer:
    """The pacer of the portal API a service path belongs to (``arome/1.0/wcs/...`` is ``arome``)."""
    return PACERS[service.split("/", 1)[0]]


def nearest_hour(now_unix: float) -> datetime:
    """The whole UTC hour nearest to ``now_unix`` (01:29 gives 01:00, 01:30 gives 02:00)."""
    return datetime.fromtimestamp(math.floor((now_unix + 1800) / 3600) * 3600, tz=timezone.utc)


def seconds_to_next_hour_change(now_unix: float) -> float:
    """Seconds until ``nearest_hour`` changes (the next half past), at least a minute."""
    return max(60.0, 3600 - ((now_unix - 1800) % 3600))


def floor_to_step(moment: datetime, step_s: int) -> datetime:
    """The latest multiple of ``step_s`` seconds (from the Unix epoch, so 3 hours are 00, 03, 06 ... UTC) not after ``moment``."""
    return datetime.fromtimestamp(math.floor(moment.timestamp() / step_s) * step_s, tz=timezone.utc)


def ceil_to_step(moment: datetime, step_s: int) -> datetime:
    """The earliest multiple of ``step_s`` seconds not before ``moment``."""
    return datetime.fromtimestamp(math.ceil(moment.timestamp() / step_s) * step_s, tz=timezone.utc)


def steps_between(first: datetime, last: datetime, step_s: int) -> list[datetime]:
    """Every multiple of ``step_s`` seconds from ``first`` (a multiple) to ``last`` included."""
    count = int((last - first).total_seconds() // step_s)
    return [first + timedelta(seconds=step_s * k) for k in range(count + 1)]


def cycle_runs(cycle_h: float, delay_h: float, now_unix: float) -> list[datetime]:
    """The runs of a model that runs every ``cycle_h`` hours (UTC, from midnight) and publishes ``delay_h`` hours late, newest first:
    the newest one old enough to be published and the ``RUNS_TRIED - 1`` before it."""
    cycle_s = cycle_h * 3600
    newest = math.floor((now_unix - delay_h * 3600) / cycle_s) * cycle_s
    return [datetime.fromtimestamp(newest - k * cycle_s, tz=timezone.utc) for k in range(RUNS_TRIED)]


def hours_of_window(first: datetime, base: datetime, step_s: int) -> list[datetime]:
    """The steps from ``first`` (a multiple of ``step_s``) to ``HOURS_AHEAD`` hours after ``base``."""
    return steps_between(first, base + timedelta(hours=HOURS_AHEAD), step_s)


def image_stamp(valid: datetime, run: datetime, minutes: bool = False) -> str:
    """The name of an image: its step and its run, so that its address never serves two images (the step to the minute for the
    frames of a quarter of an hour)."""
    return f"{valid:%Y%m%d%H%M}-{run:%Y%m%d%H}" if minutes else f"{valid:%Y%m%d%H}-{run:%Y%m%d%H}"


F = TypeVar("F")


@dataclass(frozen=True)
class HeldLevel(Generic[F]):
    """What an answer says of one level: the run, its frames from the earliest step, and how many steps the run could have held."""

    level: Any
    run: datetime
    frames: tuple[F, ...]
    expected: int


@dataclass(frozen=True)
class Held(Generic[F]):
    """What the collector holds for the window around now."""

    base: datetime  # the hour nearest to now
    levels: tuple[HeldLevel[F], ...]
    complete: bool  # every level, with every step its run can hold


class HourlyMapCollector(BaseCollector[Held[Any]]):
    """Frames at the steps of the time axis from Météo-France's WCS (see the module). Subclasses give the hooks."""

    kind = ""  # the folder of the store: ``wind``, ``rain``, ``cloud``, ``rainpi``
    levels: tuple[Any, ...] = ()
    minutes_in_stamp = False

    def __init__(
        self,
        *,
        provider_id: str,
        name: str,
        api_key: str,
        http_client: Optional[httpx.AsyncClient] = None,
        store: Optional[MapImageStore] = None,
        timeout_seconds: float = 45.0,
        second_way: Optional[Any] = None,
    ) -> None:
        super().__init__(
            provider_id=provider_id,
            name=name,
            domain="weather",
            ttl_seconds=1800,
            failure_threshold=3,
            recovery_timeout_seconds=300,
            timeout_seconds=timeout_seconds,
            http_client=http_client,
            connection=METEO_FRANCE_PORTAL_CONNECTION,
        )
        self._key = api_key
        self.secrets = (api_key,)
        self._frames: dict[tuple[str, datetime, datetime], Any] = {}  # (level, run, valid) -> frame
        self._by_stamp: dict[tuple[str, str], bytes] = {}  # (level, stamp) -> PNG
        self._missing_runs: dict[tuple[str, datetime], float] = {}  # (level, run) -> when it lacked its first step (monotonic)
        self._gaps: dict[tuple[str, datetime], tuple[datetime, float]] = {}  # (level, run) -> (first missing step, when asked)
        self._failed: dict[tuple[str, datetime, datetime], float] = {}  # a frame that could not be made, and when
        self._down: dict[str, float] = {}  # a level whose portal answer failed, and when (monotonic): its steps wait ``FRAME_RETRY_S``
        self._store = store
        self._saved: set[tuple[str, str]] = set()
        self._fill_task: Optional["asyncio.Task[None]"] = None
        self.last_prepare_utc: Optional[int] = None
        self.last_prepare_ready: Optional[int] = None
        self.last_prepare_error: Optional[str] = None
        self.last_fill_error: Optional[str] = None
        self.restored_images = 0
        self.last_asked_utc: Optional[float] = None  # when a visitor last asked for the map (wall clock)
        # The AROME packages of data.gouv.fr when the portal fails (``arome_open_data.SecondWay``, ADR 0070); ``None``: the portal only.
        self.second_way = second_way

    # ------------------------------------------------------------------ hooks

    def targets(self, level: Any, now: float) -> list[datetime]:
        """The steps of the window for a level, earliest first."""
        raise NotImplementedError

    def candidate_runs(self, level: Any, now: float) -> list[datetime]:
        """The runs that may be published by ``now``, newest first."""
        raise NotImplementedError

    def can_hold(self, level: Any, run: datetime, valid: datetime) -> bool:
        """Whether the run, by its length, has this step."""
        raise NotImplementedError

    async def make_frame(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> Any:
        """Ask the portal and make the frame; ``RunMissingError`` when it answers that the run has not this step."""
        raise NotImplementedError

    def frame_meta(self, frame: Any) -> dict[str, Any]:
        raise NotImplementedError

    def frame_from_stored(self, stored: StoredImage) -> Optional[Any]:
        raise NotImplementedError

    def fresh_for(self, now: float, complete: bool) -> float:
        """How long an answer is served before it is made again."""
        if not complete:
            return INCOMPLETE_FRESH_S
        return min(COMPLETE_FRESH_S, seconds_to_next_hour_change(now))

    def get_health(self) -> ProviderHealth:
        health = super().get_health()
        if self.second_way is not None:
            health.second_source = self.second_way.use()
        return health

    def _note_made_up_failure(self, error_msg: str) -> None:
        """A failure of the portal that the second way made up for (ADR 0070): counted for the hourly history of the source as a failed
        read (ADR 0069), the circuit breaker left as it is (the map is served)."""
        self.failures_total += 1
        self.last_failure_utc = int(clock.wall())
        self.last_failure_error = self.redact(error_msg)[:240]

    # ------------------------------------------------------------------ what a visitor asks

    async def field(self, asked: bool = True) -> Any:
        """The frames around now (or an earlier answer, flagged stale, when the portal fails); ``None`` when none could ever be made.

        ``asked`` is False for the scheduler's own read at the half past (``last_asked_utc`` remembers the visitors' reads only)."""
        if asked:
            self.last_asked_utc = clock.wall()
        try:
            return await self.fetch_ex(cache_key="field", ttl_seconds=INCOMPLETE_FRESH_S)
        except Exception:
            return None

    def image(self, level_id: str, stamp: str) -> Optional[bytes]:
        """The PNG of a frame still kept, by the address an answer gave."""
        return self._by_stamp.get((level_id, stamp))

    @property
    def filling(self) -> bool:
        return self._fill_task is not None and not self._fill_task.done()

    async def settle(self) -> None:
        """Wait for the fill in progress, if any (the tests; ``prepare``)."""
        task = self._fill_task
        if task is not None and not task.done():
            await asyncio.shield(task)

    async def _collect(self, client: httpx.AsyncClient, **kwargs: Any) -> Collected[Held[Any]]:
        kwargs.pop("previous", None)
        now = clock.wall()
        problems = await self._ensure_first_frames(client, now)
        held = self._assemble(now)
        if not held.levels:
            raise ValueError("no frame of the map could be made: " + "; ".join(problems))
        self._start_fill(now)
        return Collected(held, fresh_for_s=self.fresh_for(now, held.complete and not self.filling))

    # ------------------------------------------------------------------ the answer

    def _assemble(self, now: float) -> Held[Any]:
        base = nearest_hour(now)
        levels: list[HeldLevel[Any]] = []
        complete = True
        for level in self.levels:
            targets = self.targets(level, now)
            wanted = set(targets)
            by_run: dict[datetime, list[Any]] = {}
            for (level_id, run, valid), frame in self._frames.items():
                if level_id == level.id and valid in wanted:
                    by_run.setdefault(run, []).append(frame)
            if not by_run:
                complete = False
                continue
            best: Optional[tuple[datetime, int, int]] = None  # (run, covered, expected) of the run served
            for run in sorted(by_run, reverse=True):  # newest first: a tie goes to the newest
                covered = len(by_run[run])
                expected = sum(1 for valid in targets if self.can_hold(level, run, valid))
                if covered == expected:
                    best = (run, covered, expected)
                    break
                if best is None or covered > best[1]:
                    best = (run, covered, expected)
            assert best is not None
            run, covered, expected = best
            frames = tuple(sorted(by_run[run], key=lambda frame: frame.valid))
            levels.append(HeldLevel(level=level, run=run, frames=frames, expected=expected))
            complete = complete and covered == expected
        return Held(base=base, levels=tuple(levels), complete=complete)

    # ------------------------------------------------------------------ making frames

    async def _ensure_first_frames(self, client: httpx.AsyncClient, now: float, preparing: bool = False) -> list[str]:
        """A level with no frame at all in the window gets its first one now (a cold server); the problems of the others, named."""
        cold = [level for level in self.levels if not self._has_frame(level, now)]
        if not cold:
            return []
        results = await asyncio.gather(*(self._first_frame(client, level, now, preparing) for level in cold), return_exceptions=True)
        return [f"{level.id}: {self.redact(str(result))}" for level, result in zip(cold, results, strict=True) if isinstance(result, BaseException)]

    def _has_frame(self, level: Any, now: float) -> bool:
        wanted = set(self.targets(level, now))
        return any(level_id == level.id and valid in wanted for (level_id, _run, valid) in self._frames)

    async def _first_frame(self, client: httpx.AsyncClient, level: Any, now: float, preparing: bool = False) -> Any:
        targets = self.targets(level, now)
        if not targets:
            raise ValueError(f"{level.id}: no step in the window")
        first = targets[0]
        runs = [run for run in self.candidate_runs(level, now) if self.can_hold(level, run, first)]
        if not runs:
            raise ValueError(f"{level.id}: no run can hold {first:%Y-%m-%d %H:%M} UTC")
        last: Optional[Exception] = None
        for run in runs:
            missing_at = self._missing_runs.get((level.id, run))
            if missing_at is not None and clock.monotonic() - missing_at < MISSING_RETRY_S:
                continue
            try:
                await self._make(client, level, run, first)
            except RunMissingError as exc:
                if not preparing:  # a run asked before its time is asked again at the half past
                    self._missing_runs[(level.id, run)] = clock.monotonic()
                last = exc
                continue
            return self._frames[(level.id, run, first)]
        raise last if last is not None else ValueError(f"{level.id}: every run lacked {first:%H:%M} UTC a short while ago")

    async def _make(self, client: httpx.AsyncClient, level: Any, run: datetime, valid: datetime) -> None:
        """Make one frame, remember it and write it; ``RunMissingError`` is left to the caller."""
        key = (level.id, run, valid)
        if key in self._frames:
            return
        frame = await self.make_frame(client, level, run, valid)
        self._frames[key] = frame
        self._by_stamp[(level.id, frame.stamp)] = frame.png
        self._failed.pop(key, None)
        self._down.pop(level.id, None)
        gap = self._gaps.get((level.id, run))
        if gap is not None and valid >= gap[0]:
            del self._gaps[(level.id, run)]
        horizon = clock.monotonic() - MISSING_RETRY_S
        self._missing_runs = {k: at for k, at in self._missing_runs.items() if at >= horizon}
        await self._save(frame)

    def _note_missing(self, level: Any, run: datetime, valid: datetime, preparing: bool) -> None:
        if any(level_id == level.id and r == run for (level_id, r, _v) in self._frames):
            known = self._gaps.get((level.id, run))
            first = valid if known is None else min(valid, known[0])
            self._gaps[(level.id, run)] = (first, clock.monotonic())
        elif not preparing:
            self._missing_runs[(level.id, run)] = clock.monotonic()

    def _plan_work(self, now: float, window_at: Optional[float] = None) -> list[tuple[Any, datetime, datetime]]:
        """The frames to make: for each level, what the newest usable run still lacks; nearest step first, the levels in turn. The runs are
        those of ``now``, the steps those of the window at ``window_at`` (the half past that ``prepare`` works for; ``now`` by default)."""
        mono = clock.monotonic()
        work: list[tuple[int, datetime, Any, datetime]] = []
        for index, level in enumerate(self.levels):
            down_at = self._down.get(level.id)
            if down_at is not None and mono - down_at < FRAME_RETRY_S:
                continue
            targets = self.targets(level, max(window_at, now) if window_at is not None else now)
            for run in self.candidate_runs(level, now):
                missing_at = self._missing_runs.get((level.id, run))
                if missing_at is not None and mono - missing_at < MISSING_RETRY_S:
                    continue
                gap = self._gaps.get((level.id, run))
                settled = now - run.timestamp() > level.delay_h * 3600 + SETTLE_S
                needs: list[datetime] = []
                for valid in targets:
                    if not self.can_hold(level, run, valid) or (level.id, run, valid) in self._frames:
                        continue
                    failed_at = self._failed.get((level.id, run, valid))
                    if failed_at is not None and mono - failed_at < FRAME_RETRY_S:
                        continue
                    if gap is not None and valid >= gap[0] and (settled or mono - gap[1] < FRAME_RETRY_S):
                        continue
                    needs.append(valid)
                if needs:
                    work.extend((index, valid, level, run) for valid in needs)
                    break
                if any(level_id == level.id and r == run for (level_id, r, _v) in self._frames):
                    break  # the newest usable run has all it can have
        work.sort(key=lambda item: (item[1], item[0]))
        return [(level, run, valid) for _index, valid, level, run in work]

    def _start_fill(self, now: float, window_at: Optional[float] = None) -> None:
        if self.filling or not self._plan_work(now, window_at):
            return
        self._fill_task = asyncio.get_running_loop().create_task(self._fill(window_at))

    async def _fill(self, window_at: Optional[float] = None) -> None:
        try:
            client = self._http_client()
            for _ in range(MAX_ROUNDS):
                work = self._plan_work(clock.wall(), window_at)
                if not work:
                    break
                progressed = False
                down: set[str] = set()  # the levels whose portal answer failed in this round: their other steps wait for the next one
                for level, run, valid in work:
                    if not self._can_attempt_network("field"):
                        self.last_fill_error = "circuit breaker open"
                        return
                    if level.id in down or self._skipped(level, run, valid):
                        continue
                    self.reads_total += 1  # a read outside ``_upstream``: counted here for the history (ADR 0069)
                    try:
                        await self._make(client, level, run, valid)
                        progressed = True
                    except RunMissingError:
                        self._note_missing(level, run, valid, preparing=False)
                    except BudgetExhaustedError as exc:
                        self.budget_refusals += 1
                        self.last_fill_error = self.redact(str(exc))
                        return
                    except (httpx.HTTPError, OSError) as exc:  # the portal or the network: this level waits, the others go on
                        self._note_failure(f"{type(exc).__name__}: {exc}", "field")
                        self.last_fill_error = self.redact(f"{type(exc).__name__}: {exc}")
                        self._down[level.id] = clock.monotonic()
                        down.add(level.id)
                    except Exception as exc:  # a file that cannot be read: this frame is left, the others go on
                        self._failed[(level.id, run, valid)] = clock.monotonic()
                        self.last_fill_error = self.redact(f"{level.id} {valid:%d %H:%M}: {type(exc).__name__}: {exc}")
                if not progressed:
                    break
            self._prune(clock.wall())
        except Exception as exc:  # a fill never raises into the loop
            self.last_fill_error = self.redact(f"{type(exc).__name__}: {exc}")
        finally:
            self._fill_task = None

    def _skipped(self, level: Any, run: datetime, valid: datetime) -> bool:
        """A step after a gap just found in this run, or already made, is not asked in this round."""
        if (level.id, run, valid) in self._frames:
            return True
        missing_at = self._missing_runs.get((level.id, run))
        if missing_at is not None and clock.monotonic() - missing_at < MISSING_RETRY_S:
            return True
        gap = self._gaps.get((level.id, run))
        return gap is not None and valid >= gap[0] and clock.monotonic() - gap[1] < FRAME_RETRY_S

    async def prepare(self, coming: datetime, at_unix: float) -> int:
        """Make the frames of the hour ``coming`` before it is served, as the portal will have them at ``at_unix`` (the half past when
        ``coming`` becomes the hour); how many levels are ready. Nothing is sent while the circuit breaker is open. The work is the fill
        of the background (``coming`` is only the clock of the plan), waited for up to ``PREPARE_WAIT_S``."""
        self.last_prepare_utc = int(clock.wall())
        if not self._can_attempt_network("field"):
            self.last_prepare_ready, self.last_prepare_error = 0, "circuit breaker open"
            return 0
        client = self._http_client()
        problems = await self._ensure_first_frames(client, at_unix, preparing=True)
        self._start_fill(at_unix, at_unix)
        try:
            await asyncio.wait_for(self.settle(), PREPARE_WAIT_S)
        except asyncio.TimeoutError:
            pass
        ready = sum(1 for level in self.levels if self._has_frame(level, at_unix))
        self.last_prepare_ready = ready
        self.last_prepare_error = "; ".join(problems + ([self.last_fill_error] if self.last_fill_error else [])) or None
        return ready

    # ------------------------------------------------------------------ disk

    async def _save(self, frame: Any) -> None:
        if self._store is None or (frame.level.id, frame.stamp) in self._saved:
            return
        if len(self._saved) > 4000:
            self._saved.clear()
        self._saved.add((frame.level.id, frame.stamp))
        await clock.run_blocking(self._store.save, frame.level.id, frame.stamp, frame.png, self.frame_meta(frame))

    async def restore(self) -> int:
        """Read back the frames kept on disk (``VIGIE_MAP_IMAGES_DIR``), each as if just made; how many; nothing when there is no folder."""
        if self._store is None:
            return 0
        now = clock.wall()
        try:
            stored = await clock.run_blocking(self._store.load, now)
        except Exception as exc:  # a folder that cannot be read: the frames are made again from the portal
            self.last_prepare_error = f"restore: {type(exc).__name__}: {exc}"
            return 0
        count = 0
        for item in stored:
            frame = self.frame_from_stored(item)
            if frame is None:
                continue
            count += 1
            self._saved.add((frame.level.id, frame.stamp))
            self._frames[(frame.level.id, frame.run, frame.valid)] = frame
            self._by_stamp[(frame.level.id, frame.stamp)] = frame.png
        self.restored_images = count
        await clock.run_blocking(self._prune, now)
        return count

    def _prune(self, now: float) -> None:
        """Forget the frames of the runs before the ``KEEP_RUNS`` newest of their level and the steps long past (memory and disk)."""
        runs_of: dict[str, set[datetime]] = {}
        for level_id, run, _valid in self._frames:
            runs_of.setdefault(level_id, set()).add(run)
        keep = {level_id: set(sorted(runs, reverse=True)[:KEEP_RUNS]) for level_id, runs in runs_of.items()}
        horizon = now - KEEP_PAST_S
        for key in [k for k in self._frames if k[1] not in keep[k[0]] or k[2].timestamp() < horizon]:
            frame = self._frames.pop(key)
            self._by_stamp.pop((key[0], frame.stamp), None)
            self._saved.discard((key[0], frame.stamp))
            if self._store is not None:
                self._store.remove(key[0], frame.stamp)
