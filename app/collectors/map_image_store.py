"""The images of the forecast wind, rain and cloud maps kept on disk (``VIGIE_MAP_IMAGES_DIR``), so that a restart does not make them again.

The collectors of ``GET /v1/wind/field`` and ``GET /v1/rain/field`` make their images once an hour from the GRIB files of
Météo-France (about 1.4 s for the wind and 6 s for the rain, measured on 2026-11-29 from a desktop computer). Each image they make
is also written here, the PNG as it is served and a small JSON file of what places it on the map (its hour, its run, its bounds),
and read back when the server starts: the first visitor after a restart is served from these files, without a request to the
portal. The address of an image (``/v1/wind/field/<level>/<stamp>.png``) stays valid across the restart too, so a map that loaded the
answer just before still finds its images.

Where: ``VIGIE_MAP_IMAGES_DIR`` when set (``0`` / ``off`` keeps them in memory only), else ``map-images`` beside the database when
``VIGIE_DB_PATH`` is set (``/data/map-images`` in the Docker image, on its volume), else nowhere. A file that cannot be written or
read is only logged: the images are made again from the portal as before. Files older than ``KEEP_S`` are removed at each start
and after each write; nothing else is ever deleted.

The files are a copy of what was made, never more: a file whose JSON does not match the expected shape, or whose PNG is not the
one it names (``size_bytes``), is skipped.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

DIR_ENV = "VIGIE_MAP_IMAGES_DIR"
KEEP_S = 6 * 3600  # an image whose hour is older than this is not read back, and its files are removed
_OFF = ("0", "false", "no", "off")


def map_images_dir_from_env(env: Optional[Mapping[str, str]] = None) -> Optional[Path]:
    """The folder of the images: ``VIGIE_MAP_IMAGES_DIR``, else ``map-images`` beside ``VIGIE_DB_PATH``, else ``None`` (memory only)."""
    source = env if env is not None else os.environ
    raw = (source.get(DIR_ENV) or "").strip()
    if raw.lower() in _OFF:
        return None
    if raw:
        return Path(raw)
    db_path = (source.get("VIGIE_DB_PATH") or "").strip()
    if db_path:
        return Path(db_path).parent / "map-images"
    return None


@dataclass(frozen=True)
class StoredImage:
    """One image read back: its level, its stamp, what placed it (the JSON written with it) and the PNG."""

    level_id: str
    stamp: str
    meta: dict[str, Any]
    png: bytes


class MapImageStore:
    """The files of one map (``wind``, ``rain``, ``cloud`` or ``rainpi``): ``<root>/<kind>/<level>/<stamp>.png`` and ``<stamp>.json``."""

    def __init__(self, root: Path, kind: str) -> None:
        self.folder = Path(root) / kind
        self.writes = 0
        self.write_errors = 0
        self.last_error: Optional[str] = None

    def save(self, level_id: str, stamp: str, png: bytes, meta: Mapping[str, Any]) -> bool:
        """Write the PNG then its JSON (each through a temporary file, so a stop halfway leaves no half file); False when it failed."""
        try:
            folder = self.folder / level_id
            folder.mkdir(parents=True, exist_ok=True)
            payload = dict(meta)
            payload["size_bytes"] = len(png)
            _write_atomic(folder / f"{stamp}.png", png)
            _write_atomic(folder / f"{stamp}.json", json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
            self.writes += 1
            return True
        except OSError as exc:
            self.write_errors += 1
            self.last_error = f"{type(exc).__name__}: {exc}"
            log.warning("an image of the %s map could not be written to %s: %s", self.folder.name, self.folder, exc)
            return False

    def load(self, now_unix: float) -> list[StoredImage]:
        """Every image whose hour (``valid_utc``) is not older than ``KEEP_S``, oldest hour first; the older files are removed."""
        found: list[StoredImage] = []
        if not self.folder.is_dir():
            return found
        horizon = now_unix - KEEP_S
        for meta_path in sorted(self.folder.glob("*/*.json")):
            level_id, stamp = meta_path.parent.name, meta_path.stem
            png_path = meta_path.with_suffix(".png")
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                valid_utc = float(meta["valid_utc"])
                if valid_utc < horizon:
                    _remove(meta_path, png_path)
                    continue
                png = png_path.read_bytes()
            except (OSError, ValueError, KeyError, TypeError) as exc:
                log.warning("an image of the %s map could not be read back from %s: %s", self.folder.name, meta_path, exc)
                continue
            if not isinstance(meta, dict) or meta.get("size_bytes") != len(png) or not png.startswith(b"\x89PNG"):
                continue
            found.append(StoredImage(level_id=level_id, stamp=stamp, meta=meta, png=png))
        found.sort(key=lambda image: (float(image.meta["valid_utc"]), image.level_id))
        return found

    def remove(self, level_id: str, stamp: str) -> None:
        """Remove the files of one image (a run that is not kept any more)."""
        folder = self.folder / level_id
        _remove(folder / f"{stamp}.json", folder / f"{stamp}.png")

    def prune(self, now_unix: float) -> None:
        """Remove the files of the images whose hour is older than ``KEEP_S``."""
        if not self.folder.is_dir():
            return
        horizon = now_unix - KEEP_S
        for meta_path in self.folder.glob("*/*.json"):
            try:
                if float(json.loads(meta_path.read_text(encoding="utf-8"))["valid_utc"]) < horizon:
                    _remove(meta_path, meta_path.with_suffix(".png"))
            except (OSError, ValueError, KeyError, TypeError):
                continue


def _write_atomic(path: Path, data: bytes) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def _remove(*paths: Path) -> None:
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
