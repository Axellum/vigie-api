"""Tests of the SQLite storage (watchlist, hazard history, snapshot cache)."""

from __future__ import annotations

import gc
import sqlite3
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path

import pytest

from app.models.schemas import (
    DeviceType,
    GlobalStatus,
    HazardAlert,
    HazardCategory,
    MonitoredZoneUpsertRequest,
    SeverityLevel,
    SnapshotResponse,
    ZoneWeather,
)
from app.services import storage_wal
from app.services.storage_wal import SQLiteWALStorage


def _hazard(hazard_id: str, category: HazardCategory, severity: SeverityLevel, value: float | None) -> HazardAlert:
    return HazardAlert(
        id=hazard_id,
        category=category,
        severity=severity,
        title=hazard_id,
        source="USGS",
        sources=["USGS"],
        timestamp_utc=1792334000,
        lat=8.15,
        lon=126.30,
        value_primary=value,
        value_unit="Mw",
    )


def test_wal_zones_history_and_snapshot(tmp_path: Path) -> None:
    store = SQLiteWALStorage(db_path=tmp_path / "wal.db")
    assert store.get_journal_mode() == "wal"
    assert len(store.list_zones()) == 5  # initial watchlist

    new_zone = store.upsert_zone(
        MonitoredZoneUpsertRequest(
            id="z_brest",
            name="Brest, FR",
            lat=48.3904,
            lon=-4.4861,
            utc_offset_s=3600,
            alert_radius_km=400.0,
            is_marine=True,
        )
    )
    assert new_zone.id == "z_brest" and new_zone.is_marine is True
    assert len(store.list_zones()) == 6
    assert store.delete_zone("z_brest") is True
    assert store.delete_zone("z_brest") is False
    assert len(store.list_zones()) == 5

    quake = _hazard("hist_eq_1", HazardCategory.EARTHQUAKE, SeverityLevel.RED, 7.5)
    volcano = _hazard("hist_vo_2", HazardCategory.VOLCANO, SeverityLevel.ORANGE, 3.0)
    assert store.record_hazards([quake, volcano]) == 2

    assert store.query_history(limit=10)[0].id == "hist_eq_1"  # RED first
    assert [h.id for h in store.query_history(min_severity=SeverityLevel.RED)] == ["hist_eq_1"]
    assert [h.id for h in store.query_history(category=HazardCategory.VOLCANO)] == ["hist_vo_2"]


def test_a_hazard_without_value_is_stored_as_unknown(tmp_path: Path) -> None:
    store = SQLiteWALStorage(db_path=tmp_path / "wal.db")
    store.record_hazards([_hazard("noaa_1", HazardCategory.TORNADO, SeverityLevel.RED, None)])
    assert store.query_history()[0].value_primary is None
    with closing(sqlite3.connect(tmp_path / "wal.db")) as conn, conn:
        assert conn.execute("SELECT value_primary FROM hazards_history").fetchone() == (None,)


def test_old_database_with_not_null_value_is_migrated(tmp_path: Path) -> None:
    db_file = tmp_path / "old.db"
    with closing(sqlite3.connect(db_file)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE hazards_history (
                id TEXT PRIMARY KEY, category TEXT NOT NULL, severity TEXT NOT NULL,
                severity_rank INTEGER NOT NULL, timestamp_utc INTEGER NOT NULL,
                lat REAL NOT NULL, lon REAL NOT NULL, value_primary REAL NOT NULL,
                source TEXT NOT NULL, payload_json TEXT NOT NULL, updated_utc INTEGER NOT NULL
            );
            INSERT INTO hazards_history VALUES
                ('old_1', 'EARTHQUAKE', 'RED', 3, 1792334000, 1.0, 2.0, 7.0, 'USGS', '{}', 1792334000);
            """
        )
    store = SQLiteWALStorage(db_path=db_file)
    store.record_hazards([_hazard("noaa_2", HazardCategory.TORNADO, SeverityLevel.RED, None)])
    with closing(sqlite3.connect(db_file)) as conn, conn:
        rows = dict(conn.execute("SELECT id, value_primary FROM hazards_history").fetchall())
    assert rows == {"old_1": 7.0, "noaa_2": None}  # the old row survived the migration


def test_snapshot_round_trip_keeps_unknown_values(tmp_path: Path) -> None:
    store = SQLiteWALStorage(db_path=tmp_path / "wal.db")
    snapshot = SnapshotResponse(
        server_utc=1792334000,
        device_type=DeviceType.TAB5,
        global_status=GlobalStatus(),
        zones=[ZoneWeather(id="z0", name="Paris, FR", lat=48.8566, lon=2.3522)],
        hazards=[],
    )
    store.save_snapshot(snapshot)
    loaded = store.load_last_snapshot(DeviceType.TAB5)
    assert loaded is not None
    assert loaded.zones[0].current is None
    assert loaded.zones[0].rain_next_60m is None
    assert loaded.global_status.max_severity is None
    assert store.load_last_snapshot(DeviceType.MARINE) is None


def test_default_database_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VIGIE_DB_PATH", str(tmp_path / "custom.db"))
    assert storage_wal.default_db_path() == tmp_path / "custom.db"

    monkeypatch.delenv("VIGIE_DB_PATH")
    default = storage_wal.default_db_path()
    assert default.parent == Path(storage_wal.__file__).resolve().parents[2]  # inside the repository
    assert default.suffix == ".db"  # ignored by .gitignore (*.db)


def test_thread_local_connection_reuse_and_multithread_close(tmp_path: Path) -> None:
    with SQLiteWALStorage(db_path=tmp_path / "threads.db") as store:
        main_conn = store._connect()
        assert store._connect() is main_conn

        def worker() -> tuple[sqlite3.Connection, int]:
            c1 = store._connect()
            c2 = store._connect()
            assert c1 is c2
            row = c1.execute("SELECT 1").fetchone()
            return c1, int(row[0])

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker)
            f2 = pool.submit(worker)
            w1_conn, v1 = f1.result()
            w2_conn, v2 = f2.result()

        assert v1 == 1 and v2 == 1
        assert w1_conn is not main_conn and w2_conn is not main_conn
        assert len(store._conns) >= 2

    # Exiting the context manager closes every tracked connection.
    assert store._conns == []
    with pytest.raises(sqlite3.ProgrammingError):
        main_conn.execute("SELECT 1")

    # Reopening after close() works safely.
    assert len(store.list_zones()) == 5
    reopened_conn = store._connect()
    assert reopened_conn is not main_conn

    # Changing db_path opens a connection to the new database path.
    store.db_path = tmp_path / "other.db"
    store._init_schema_and_seed()
    other_conn = store._connect()
    assert other_conn is not reopened_conn
    store.close()


@pytest.fixture
def garbage_of_the_tests_before() -> None:
    """What the tests before left in cycles is collected now: a connection or a loop of theirs, found during the test, would be read
    as left open by the storage."""
    gc.collect()


def test_zero_resource_warnings_on_gc(tmp_path: Path, garbage_of_the_tests_before: None) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        store = SQLiteWALStorage(db_path=tmp_path / "gc.db")
        assert len(store.list_zones()) == 5
        store.record_hazards([_hazard("gc_1", HazardCategory.EARTHQUAKE, SeverityLevel.YELLOW, 5.2)])
        del store
        gc.collect()
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


def test_perf_indexes_and_casefold_function_exist(tmp_path: Path) -> None:
    with SQLiteWALStorage(db_path=tmp_path / "idx.db") as store:
        with store._connect() as conn:
            indexes = {
                str(row["name"])
                for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'").fetchall()
            }
        assert {"idx_hazards_updated", "idx_vigilance_archive_shape", "idx_surf_forecast_issued"} <= indexes
        total, rows = store.query_vigilance_archive(area="île")
        assert total == 0 and rows == []


def test_concurrent_close_while_workers_active_has_no_errors_or_resource_warnings(
    tmp_path: Path, garbage_of_the_tests_before: None
) -> None:
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        store = SQLiteWALStorage(db_path=tmp_path / "race.db")
        stop = threading.Event()
        errors: list[BaseException] = []
        started = threading.Barrier(9)

        def worker(worker_id: int, active_store: SQLiteWALStorage) -> None:
            try:
                started.wait(timeout=5.0)
                idx = 0
                while not stop.is_set():
                    active_store.record_hazards(
                        [_hazard(f"w{worker_id}_{idx % 20}", HazardCategory.EARTHQUAKE, SeverityLevel.YELLOW, 4.5)]
                    )
                    active_store.hazard_positions_since(0, limit=50)
                    idx += 1
            except BaseException as exc:
                errors.append(exc)

        threads = [threading.Thread(target=worker, args=(i, store)) for i in range(8)]
        for thread in threads:
            thread.start()

        started.wait(timeout=5.0)
        time.sleep(0.02)
        for _ in range(12):
            store.close()
            time.sleep(0.005)
        stop.set()
        for thread in threads:
            thread.join(timeout=10.0)
            assert not thread.is_alive()

        store.close()
        assert store._conns == []
        del store
        gc.collect()

    assert errors == []
    assert not [w for w in caught if issubclass(w.category, ResourceWarning)]


def test_hazard_positions_since_uses_updated_index_and_matches_window_semantics(tmp_path: Path) -> None:
    with SQLiteWALStorage(db_path=tmp_path / "positions.db") as store:
        with store._connect() as conn:
            filler = [
                (
                    f"filler_{i}",
                    "EARTHQUAKE" if i % 2 == 0 else "WILDFIRE",
                    "YELLOW",
                    1,
                    100 + i,
                    1.0,
                    2.0,
                    4.0,
                    "USGS",
                    "{}",
                    100 + i,
                )
                for i in range(200)
            ]
            target_rows = [
                ("eq_recent", "EARTHQUAKE", "YELLOW", 1, 1050, 10.0, 20.0, 5.0, "USGS", "{}", 1050),
                ("eq_old_updated", "EARTHQUAKE", "YELLOW", 1, 900, 11.0, 21.0, 5.0, "USGS", "{}", 1090),
                ("wf_active", "WILDFIRE", "ORANGE", 2, 800, 12.0, 22.0, 1.0, "GDACS", "{}", 1060),
                ("wf_old", "WILDFIRE", "ORANGE", 2, 850, 13.0, 23.0, 1.0, "GDACS", "{}", 950),
                ("sim_eq_1", "EARTHQUAKE", "RED", 3, 1100, 14.0, 24.0, 7.0, "USGS", "{}", 1100),
                ("sim_wf_1", "WILDFIRE", "RED", 3, 1100, 15.0, 25.0, 2.0, "GDACS", "{}", 1100),
            ]
            conn.executemany(
                "INSERT INTO hazards_history VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                filler + target_rows,
            )
            conn.execute("ANALYZE")
            plan = "\n".join(
                str(row[3])
                for row in conn.execute(
                    f"EXPLAIN QUERY PLAN {storage_wal._HAZARD_POSITIONS_SINCE_SQL}",
                    (1000, 1000, 50000),
                ).fetchall()
            )
        assert "SEARCH hazards_history USING INDEX idx_hazards_updated" in plan
        assert "SEARCH hazards_history USING INDEX idx_hazards_ts" in plan

        assert store.hazard_positions_since(1000, limit=50) == [
            ("eq_recent", 10.0, 20.0),
            ("wf_active", 12.0, 22.0),
        ]
        assert store.hazard_positions_since(1000, limit=1) == [("eq_recent", 10.0, 20.0)]
