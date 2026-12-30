"""Almacenamiento local en SQLite.

Todo se guarda en un único archivo (``datos/volleytrack.db``) dentro de la
carpeta de datos, junto a los vídeos subidos. No hay ningún servidor externo.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any, Iterator

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#257de0',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    number INTEGER NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    position TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS matches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    team_id INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    opponent TEXT NOT NULL DEFAULT 'Rival',
    date TEXT NOT NULL DEFAULT (date('now')),
    title TEXT NOT NULL DEFAULT '',
    video_file TEXT,
    video_fps REAL,
    video_duration REAL,
    video_width INTEGER,
    video_height INTEGER,
    court_calibration TEXT,            -- JSON: 4 esquinas en la imagen (0-1)
    set_starts TEXT,                   -- JSON: segundo del vídeo en que empieza cada set
    live_start REAL,                   -- marca de tiempo (epoch) del modo En directo
    result TEXT,                       -- JSON: resultado oficial por sets [[nuestros, suyos], ...]
    venue TEXT,                        -- pabellón
    home INTEGER,                      -- 1 en casa, 0 fuera, NULL sin indicar
    match_start REAL,                  -- segundo del vídeo en que empieza el partido (sin calentamiento)
    match_end REAL,                    -- segundo del vídeo en que acaba
    scoreboard_roi TEXT,               -- JSON: recuadro del marcador en la imagen [x0, y0, x1, y1] (0-1)
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Alineación inicial de nuestro equipo en cada set (posiciones 1..6).
CREATE TABLE IF NOT EXISTS lineups (
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    set_number INTEGER NOT NULL,
    positions TEXT NOT NULL,           -- JSON: [player_id P1, P2, ..., P6]
    serving_first TEXT NOT NULL DEFAULT 'A',  -- 'A' nosotros, 'B' rival
    libero INTEGER,                    -- líbero de este set (si el equipo tiene varios)
    PRIMARY KEY (match_id, set_number)
);

-- Cambios de jugadores: desde ``t`` (segundos del vídeo o del directo) ``player_in`` ocupa el sitio de ``player_out``.
CREATE TABLE IF NOT EXISTS substitutions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    set_number INTEGER NOT NULL DEFAULT 1,
    t REAL NOT NULL,
    player_out INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE,
    player_in INTEGER NOT NULL REFERENCES players(id) ON DELETE CASCADE
);

-- Posibles cambios que ha visto la IA, para preguntar al entrenador quién entra.
CREATE TABLE IF NOT EXISTS sub_prompts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    set_number INTEGER NOT NULL DEFAULT 1,
    t REAL NOT NULL,
    confidence REAL,
    status TEXT NOT NULL DEFAULT 'pending'   -- pending | answered | dismissed
);

CREATE TABLE IF NOT EXISTS rallies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    set_number INTEGER NOT NULL DEFAULT 1,
    start_t REAL NOT NULL,
    end_t REAL NOT NULL,
    serving_team TEXT,                 -- 'A' | 'B' | NULL (se deduce)
    winner TEXT,                       -- 'A' | 'B' | NULL (se deduce)
    source TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'confirmed',
    confidence REAL
);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    set_number INTEGER NOT NULL DEFAULT 1,
    t REAL NOT NULL,
    team TEXT NOT NULL DEFAULT 'A',    -- 'A' nosotros, 'B' rival
    player_id INTEGER REFERENCES players(id) ON DELETE SET NULL,
    skill TEXT NOT NULL,               -- S R E A B D F
    grade TEXT NOT NULL DEFAULT '!',   -- # + ! - / =
    x0 REAL, y0 REAL, x1 REAL, y1 REAL,
    source TEXT NOT NULL DEFAULT 'manual',
    status TEXT NOT NULL DEFAULT 'confirmed',
    confidence REAL,
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS tracks (
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                -- 'ball' | 'players' | 'motion'
    data TEXT NOT NULL,                -- JSON
    PRIMARY KEY (match_id, kind)
);

CREATE TABLE IF NOT EXISTS jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id INTEGER NOT NULL REFERENCES matches(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',   -- pending running done error
    progress REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_events_match ON events(match_id, t);
CREATE INDEX IF NOT EXISTS idx_rallies_match ON rallies(match_id, start_t);
"""


def data_dir() -> Path:
    """Carpeta donde se guardan base de datos, vídeos, clips e informes."""
    base = Path(os.environ.get("VOLLEYTRACK_DATA", Path.cwd() / "datos"))
    base.mkdir(parents=True, exist_ok=True)
    for sub in ("videos", "clips", "informes"):
        (base / sub).mkdir(exist_ok=True)
    return base


class Database:
    """Envoltorio mínimo y seguro entre hilos sobre sqlite3."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.executescript(SCHEMA)
        self._migrate()
        self._conn.commit()

    # Columnas añadidas en versiones posteriores: se crean si faltan.
    MIGRATIONS = {
        "matches": {
            "live_start": "REAL", "result": "TEXT", "venue": "TEXT", "home": "INTEGER",
            "match_start": "REAL", "match_end": "REAL", "scoreboard_roi": "TEXT",
        },
        "lineups": {"libero": "INTEGER"},
        # Seguridad de la IA sobre quién hizo la acción (aparte de la del toque).
        "events": {"player_confidence": "REAL"},
    }

    def _migrate(self) -> None:
        for table, cols in self.MIGRATIONS.items():
            have = {r[1] for r in self._conn.execute(f"PRAGMA table_info({table})")}
            for col, kind in cols.items():
                if col not in have:
                    self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def all(self, sql: str, params: tuple | dict = ()) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(r) for r in self._conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params: tuple | dict = ()) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
            return dict(row) if row else None

    def run(self, sql: str, params: tuple | dict = ()) -> int:
        with self.tx() as c:
            cur = c.execute(sql, params)
            return cur.lastrowid

    def insert(self, table: str, values: dict[str, Any]) -> int:
        cols = ", ".join(values)
        marks = ", ".join(f":{k}" for k in values)
        return self.run(f"INSERT INTO {table} ({cols}) VALUES ({marks})", values)

    def update(self, table: str, row_id: int, values: dict[str, Any], key: str = "id") -> None:
        if not values:
            return
        sets = ", ".join(f"{k} = :{k}" for k in values)
        self.run(f"UPDATE {table} SET {sets} WHERE {key} = :_id", {**values, "_id": row_id})

    def daily_backup(self, folder: Path, keep: int = 10) -> Path | None:
        """Copia la base de datos una vez al día y conserva las últimas ``keep``."""
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"volleytrack-{date.today().isoformat()}.db"
        if target.exists():
            return None
        partial = target.with_suffix(".tmp")  # si se corta a medias, no parece una copia buena
        partial.unlink(missing_ok=True)
        copy = sqlite3.connect(partial)
        try:
            with self._lock:
                self._conn.backup(copy)
        finally:
            copy.close()
        partial.replace(target)
        for old in sorted(folder.glob("volleytrack-????-??-??.db"))[:-keep]:
            old.unlink()
        return target

    def close(self) -> None:
        with self._lock:
            self._conn.close()


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def loads(value: str | None, default: Any = None) -> Any:
    if not value:
        return default
    return json.loads(value)
