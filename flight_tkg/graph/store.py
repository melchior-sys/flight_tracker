"""SQLite WAL-backed Bi-Temporal Knowledge Graph + Telemetry Store."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from typing import Any

from flight_tkg.models import (
    EXCLUSIVE_PREDICATES,
    INFINITY_TS,
    Entity,
    Episode,
    TelemetryPoint,
    TemporalEdge,
    normalize_ts,
    parse_ts,
    utc_now_iso,
)

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS episodes (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    raw_text TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    name TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS temporal_edges (
    id TEXT PRIMARY KEY,
    subject_id TEXT NOT NULL,
    predicate TEXT NOT NULL,
    object_id TEXT,
    value_text TEXT,
    valid_from TEXT NOT NULL,
    valid_to TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    superseded_at TEXT NOT NULL,
    episode_id TEXT NOT NULL,
    confidence REAL NOT NULL DEFAULT 1.0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    FOREIGN KEY (subject_id) REFERENCES entities(id),
    FOREIGN KEY (episode_id) REFERENCES episodes(id)
);

CREATE INDEX IF NOT EXISTS idx_edges_active_subj_pred
    ON temporal_edges(subject_id, predicate, superseded_at);

CREATE INDEX IF NOT EXISTS idx_edges_bitemporal
    ON temporal_edges(valid_from, valid_to, recorded_at, superseded_at);

CREATE INDEX IF NOT EXISTS idx_edges_object
    ON temporal_edges(object_id, predicate, superseded_at);

CREATE TABLE IF NOT EXISTS telemetry_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    icao24 TEXT NOT NULL,
    callsign TEXT,
    flight_id TEXT,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    altitude_m REAL,
    velocity_ms REAL,
    heading_deg REAL,
    on_ground INTEGER NOT NULL DEFAULT 0,
    observed_at TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'adsb'
);

CREATE INDEX IF NOT EXISTS idx_telemetry_icao_ts
    ON telemetry_points(icao24, observed_at DESC);

CREATE INDEX IF NOT EXISTS idx_telemetry_flight_ts
    ON telemetry_points(flight_id, observed_at DESC);

CREATE INDEX IF NOT EXISTS idx_telemetry_observed
    ON telemetry_points(observed_at);

CREATE TABLE IF NOT EXISTS watchlist (
    flight_id TEXT PRIMARY KEY,
    flight_number TEXT NOT NULL,
    flight_date TEXT NOT NULL,
    callsign TEXT,
    origin TEXT,
    destination TEXT,
    icao24 TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    last_schedule_poll TEXT,
    created_at TEXT NOT NULL
);
"""


class BiTemporalGraphStore:
    """Bi-temporal knowledge graph with non-destructive invalidation and audit queries."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._lock = threading.RLock()
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # ------------------------------------------------------------------
    # Episodes & Entities
    # ------------------------------------------------------------------
    def record_episode(
        self,
        source: str,
        raw_text: str,
        recorded_at: str | None = None,
        metadata: dict[str, Any] | None = None,
        episode_id: str | None = None,
    ) -> Episode:
        ep = Episode(
            id=episode_id or f"ep_{uuid.uuid4().hex[:12]}",
            source=source,
            recorded_at=normalize_ts(recorded_at or utc_now_iso()),
            raw_text=raw_text,
            metadata=metadata or {},
        )
        self._conn.execute(
            """
            INSERT OR REPLACE INTO episodes (id, source, recorded_at, raw_text, metadata_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (ep.id, ep.source, ep.recorded_at, ep.raw_text, json.dumps(ep.metadata)),
        )
        self._conn.commit()
        return ep

    def upsert_entity(
        self,
        entity_id: str,
        entity_type: str,
        name: str,
        metadata: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> Entity:
        existing = self.get_entity(entity_id)
        merged_meta = dict(existing.metadata) if existing else {}
        if metadata:
            merged_meta.update({k: v for k, v in metadata.items() if v is not None})
        ts = existing.created_at if existing else normalize_ts(created_at or utc_now_iso())
        entity = Entity(
            id=entity_id,
            entity_type=entity_type,
            name=name or (existing.name if existing else entity_id),
            metadata=merged_meta,
            created_at=ts,
        )
        self._conn.execute(
            """
            INSERT INTO entities (id, entity_type, name, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                metadata_json = excluded.metadata_json
            """,
            (
                entity.id,
                entity.entity_type,
                entity.name,
                json.dumps(entity.metadata),
                entity.created_at,
            ),
        )
        self._conn.commit()
        return entity

    def get_entity(self, entity_id: str) -> Entity | None:
        row = self._conn.execute(
            "SELECT * FROM entities WHERE id = ?", (entity_id,)
        ).fetchone()
        return self._row_to_entity(row) if row else None

    def list_entities(self, entity_type: str | None = None) -> list[Entity]:
        if entity_type:
            rows = self._conn.execute(
                "SELECT * FROM entities WHERE entity_type = ? ORDER BY created_at DESC",
                (entity_type,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM entities ORDER BY created_at DESC"
            ).fetchall()
        return [self._row_to_entity(r) for r in rows]

    def list_episodes(self, limit: int = 50) -> list[Episode]:
        rows = self._conn.execute(
            "SELECT * FROM episodes ORDER BY recorded_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [self._row_to_episode(r) for r in rows]

    # ------------------------------------------------------------------
    # Bi-Temporal Edge Operations
    # ------------------------------------------------------------------
    def assert_fact(
        self,
        subject_id: str,
        predicate: str,
        episode_id: str,
        *,
        object_id: str | None = None,
        value_text: str | None = None,
        valid_from: str,
        valid_to: str = INFINITY_TS,
        recorded_at: str | None = None,
        confidence: float = 1.0,
        metadata: dict[str, Any] | None = None,
        exclusive: bool | None = None,
    ) -> dict[str, Any]:
        """Insert a bi-temporal fact, preserving full audit history on conflicts.

        Returns a summary dict with `changed`, `edge`, and `superseded_edges`.
        """
        v_from = normalize_ts(valid_from)
        v_to = normalize_ts(valid_to)
        rec_at = normalize_ts(recorded_at or utc_now_iso())
        is_exclusive = (
            predicate in EXCLUSIVE_PREDICATES if exclusive is None else exclusive
        )

        if v_to <= v_from:
            raise ValueError(f"valid_to ({v_to}) must be greater than valid_from ({v_from})")

        if not is_exclusive:
            existing_same = self._conn.execute(
                """
                SELECT * FROM temporal_edges
                WHERE subject_id = ? AND predicate = ?
                  AND COALESCE(object_id, '') = COALESCE(?, '')
                  AND COALESCE(value_text, '') = COALESCE(?, '')
                  AND superseded_at = ?
                  AND valid_from <= ? AND ? < valid_to
                """,
                (subject_id, predicate, object_id, value_text, INFINITY_TS, v_from, v_from),
            ).fetchone()
            if existing_same:
                return {
                    "changed": False,
                    "edge": self._row_to_edge(existing_same),
                    "superseded_edges": [],
                }
            new_edge = self._insert_edge(
                subject_id=subject_id,
                predicate=predicate,
                object_id=object_id,
                value_text=value_text,
                valid_from=v_from,
                valid_to=v_to,
                recorded_at=rec_at,
                superseded_at=INFINITY_TS,
                episode_id=episode_id,
                confidence=confidence,
                metadata=metadata or {},
            )
            self._conn.commit()
            return {"changed": True, "edge": new_edge, "superseded_edges": []}

        # Exclusive predicate: inspect active (currently believed) edges overlapping [v_from, v_to)
        overlapping_rows = self._conn.execute(
            """
            SELECT * FROM temporal_edges
            WHERE subject_id = ? AND predicate = ?
              AND superseded_at = ?
              AND valid_from < ? AND valid_to > ?
            ORDER BY valid_from ASC
            """,
            (subject_id, predicate, INFINITY_TS, v_to, v_from),
        ).fetchall()

        overlapping = [self._row_to_edge(r) for r in overlapping_rows]

        # Idempotent check: if the exact same fact is already active covering v_from
        # and there are no conflicting later edges when v_to == INFINITY_TS
        if len(overlapping) == 1:
            only = overlapping[0]
            same_target = (only.object_id == object_id) and (only.value_text == value_text)
            if same_target and only.valid_from <= v_from and only.valid_to >= v_to:
                return {"changed": False, "edge": only, "superseded_edges": []}

        for old in overlapping:
            self._supersede_edge(
                old, cut_from=v_from, cut_to=v_to, recorded_at=rec_at, episode_id=episode_id
            )

        new_edge = self._insert_edge(
            subject_id=subject_id,
            predicate=predicate,
            object_id=object_id,
            value_text=value_text,
            valid_from=v_from,
            valid_to=v_to,
            recorded_at=rec_at,
            superseded_at=INFINITY_TS,
            episode_id=episode_id,
            confidence=confidence,
            metadata=metadata or {},
        )
        self._conn.commit()
        return {
            "changed": True,
            "edge": new_edge,
            "superseded_edges": overlapping,
        }

    def close_fact(
        self,
        edge: TemporalEdge,
        episode_id: str,
        *,
        valid_to: str,
        recorded_at: str | None = None,
    ) -> bool:
        """End a currently believed fact at `valid_to` without asserting a replacement value.

        Follows the same non-destructive rule as `assert_fact`: the old belief row is superseded
        and `[edge.valid_from, valid_to)` is re-recorded. Returns False if nothing needed closing.
        """
        v_to = normalize_ts(valid_to)
        if edge.superseded_at != INFINITY_TS or edge.valid_to <= v_to:
            return False
        self._supersede_edge(
            edge,
            cut_from=v_to,
            cut_to=INFINITY_TS,
            recorded_at=normalize_ts(recorded_at or utc_now_iso()),
            episode_id=episode_id,
        )
        self._conn.commit()
        return True

    def _supersede_edge(
        self,
        old: TemporalEdge,
        *,
        cut_from: str,
        cut_to: str,
        recorded_at: str,
        episode_id: str,
    ) -> None:
        """Stop believing `old` at `recorded_at`, keeping the parts of it outside `[cut_from, cut_to)`."""
        # Close old record's transaction time without deleting or mutating its valid interval
        self._conn.execute(
            "UPDATE temporal_edges SET superseded_at = ? WHERE id = ?",
            (recorded_at, old.id),
        )

        # Left remnant: preserve [old.valid_from, cut_from) in current knowledge
        if old.valid_from < cut_from:
            self._insert_edge(
                subject_id=old.subject_id,
                predicate=old.predicate,
                object_id=old.object_id,
                value_text=old.value_text,
                valid_from=old.valid_from,
                valid_to=cut_from,
                recorded_at=recorded_at,
                superseded_at=INFINITY_TS,
                episode_id=old.episode_id,
                confidence=old.confidence,
                metadata={**old.metadata, "closed_by_episode": episode_id},
            )

        # Right remnant (if a bounded retroactive interval falls inside an existing wider one)
        if cut_to < old.valid_to:
            self._insert_edge(
                subject_id=old.subject_id,
                predicate=old.predicate,
                object_id=old.object_id,
                value_text=old.value_text,
                valid_from=cut_to,
                valid_to=old.valid_to,
                recorded_at=recorded_at,
                superseded_at=INFINITY_TS,
                episode_id=old.episode_id,
                confidence=old.confidence,
                metadata={**old.metadata, "split_by_episode": episode_id},
            )

    def _insert_edge(
        self,
        *,
        subject_id: str,
        predicate: str,
        object_id: str | None,
        value_text: str | None,
        valid_from: str,
        valid_to: str,
        recorded_at: str,
        superseded_at: str,
        episode_id: str,
        confidence: float,
        metadata: dict[str, Any],
    ) -> TemporalEdge:
        edge = TemporalEdge(
            id=f"edge_{uuid.uuid4().hex[:12]}",
            subject_id=subject_id,
            predicate=predicate,
            object_id=object_id,
            value_text=value_text,
            valid_from=valid_from,
            valid_to=valid_to,
            recorded_at=recorded_at,
            superseded_at=superseded_at,
            episode_id=episode_id,
            confidence=confidence,
            metadata=metadata,
        )
        self._conn.execute(
            """
            INSERT INTO temporal_edges (
                id, subject_id, predicate, object_id, value_text,
                valid_from, valid_to, recorded_at, superseded_at,
                episode_id, confidence, metadata_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                edge.id,
                edge.subject_id,
                edge.predicate,
                edge.object_id,
                edge.value_text,
                edge.valid_from,
                edge.valid_to,
                edge.recorded_at,
                edge.superseded_at,
                edge.episode_id,
                edge.confidence,
                json.dumps(edge.metadata),
            ),
        )
        return edge

    # ------------------------------------------------------------------
    # Bi-Temporal Query Primitives
    # ------------------------------------------------------------------
    def query_current(
        self,
        subject_id: str | None = None,
        predicate: str | None = None,
        object_id: str | None = None,
    ) -> list[TemporalEdge]:
        """Return currently active facts (latest knowledge + open-ended valid_to)."""
        clauses = ["superseded_at = ?", "valid_to = ?"]
        params: list[Any] = [INFINITY_TS, INFINITY_TS]
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)
        if object_id:
            clauses.append("object_id = ?")
            params.append(object_id)

        sql = f"SELECT * FROM temporal_edges WHERE {' AND '.join(clauses)} ORDER BY valid_from ASC"
        return [self._row_to_edge(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_as_of_reality(
        self,
        valid_at: str,
        subject_id: str | None = None,
        predicate: str | None = None,
    ) -> list[TemporalEdge]:
        """What was ACTUALLY true at `valid_at`, using our latest knowledge."""
        t = normalize_ts(valid_at)
        clauses = ["superseded_at = ?", "valid_from <= ?", "valid_to > ?"]
        params: list[Any] = [INFINITY_TS, t, t]
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)
        sql = f"SELECT * FROM temporal_edges WHERE {' AND '.join(clauses)} ORDER BY valid_from ASC"
        return [self._row_to_edge(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_as_known_at(
        self,
        valid_at: str,
        known_at: str,
        subject_id: str | None = None,
        predicate: str | None = None,
    ) -> list[TemporalEdge]:
        """Audit query: what did our system BELIEVE at `known_at` was true at `valid_at`?"""
        t_val = normalize_ts(valid_at)
        t_knw = normalize_ts(known_at)
        clauses = [
            "recorded_at <= ?",
            "superseded_at > ?",
            "valid_from <= ?",
            "valid_to > ?",
        ]
        params: list[Any] = [t_knw, t_knw, t_val, t_val]
        if subject_id:
            clauses.append("subject_id = ?")
            params.append(subject_id)
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)
        sql = f"SELECT * FROM temporal_edges WHERE {' AND '.join(clauses)} ORDER BY valid_from ASC"
        return [self._row_to_edge(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_timeline(
        self,
        subject_id: str,
        predicate: str | None = None,
        include_superseded: bool = False,
    ) -> list[TemporalEdge]:
        """Return chronological history of a subject's facts."""
        clauses = ["subject_id = ?"]
        params: list[Any] = [subject_id]
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)
        if not include_superseded:
            clauses.append("superseded_at = ?")
            params.append(INFINITY_TS)
        sql = (
            f"SELECT * FROM temporal_edges WHERE {' AND '.join(clauses)} "
            "ORDER BY valid_from ASC, recorded_at ASC"
        )
        return [self._row_to_edge(r) for r in self._conn.execute(sql, params).fetchall()]

    def query_incoming(
        self,
        object_id: str,
        predicate: str | None = None,
        only_current_knowledge: bool = True,
    ) -> list[TemporalEdge]:
        clauses = ["object_id = ?"]
        params: list[Any] = [object_id]
        if predicate:
            clauses.append("predicate = ?")
            params.append(predicate)
        if only_current_knowledge:
            clauses.append("superseded_at = ?")
            params.append(INFINITY_TS)
        sql = f"SELECT * FROM temporal_edges WHERE {' AND '.join(clauses)} ORDER BY valid_from ASC"
        return [self._row_to_edge(r) for r in self._conn.execute(sql, params).fetchall()]

    # ------------------------------------------------------------------
    # Telemetry Lane & Watchlist
    # ------------------------------------------------------------------
    def record_telemetry(self, point: TelemetryPoint) -> None:
        self._conn.execute(
            """
            INSERT INTO telemetry_points (
                icao24, callsign, flight_id, lat, lon, altitude_m,
                velocity_ms, heading_deg, on_ground, observed_at, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                point.icao24.lower(),
                point.callsign,
                point.flight_id,
                point.lat,
                point.lon,
                point.altitude_m,
                point.velocity_ms,
                point.heading_deg,
                1 if point.on_ground else 0,
                normalize_ts(point.observed_at),
                point.source,
            ),
        )
        self._conn.commit()

    def latest_telemetry(self, up_to: str | None = None) -> list[TelemetryPoint]:
        if up_to:
            t = normalize_ts(up_to)
            rows = self._conn.execute(
                """
                SELECT tp.* FROM telemetry_points tp
                INNER JOIN (
                    SELECT icao24, MAX(observed_at) AS max_ts
                    FROM telemetry_points
                    WHERE observed_at <= ?
                    GROUP BY icao24
                ) latest ON tp.icao24 = latest.icao24 AND tp.observed_at = latest.max_ts
                GROUP BY tp.icao24
                """,
                (t,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT tp.* FROM telemetry_points tp
                INNER JOIN (
                    SELECT icao24, MAX(observed_at) AS max_ts
                    FROM telemetry_points
                    GROUP BY icao24
                ) latest ON tp.icao24 = latest.icao24 AND tp.observed_at = latest.max_ts
                GROUP BY tp.icao24
                """
            ).fetchall()
        return [self._row_to_telemetry(r) for r in rows]

    def get_telemetry_trail(self, icao24: str, limit: int = 200) -> list[TelemetryPoint]:
        rows = self._conn.execute(
            """
            SELECT * FROM telemetry_points
            WHERE icao24 = ?
            ORDER BY observed_at ASC
            LIMIT ?
            """,
            (icao24.lower(), limit),
        ).fetchall()
        return [self._row_to_telemetry(r) for r in rows]

    def prune_telemetry(self, retention_days: int = 14, now: str | None = None) -> int:
        ref = parse_ts(now or utc_now_iso())
        cutoff = normalize_ts(ref - timedelta(days=retention_days))
        cur = self._conn.execute(
            "DELETE FROM telemetry_points WHERE observed_at < ?", (cutoff,)
        )
        self._conn.commit()
        return cur.rowcount

    def add_to_watchlist(
        self,
        flight_id: str,
        flight_number: str,
        flight_date: str,
        callsign: str | None = None,
        origin: str | None = None,
        destination: str | None = None,
        icao24: str | None = None,
    ) -> None:
        self._conn.execute(
            """
            INSERT INTO watchlist (
                flight_id, flight_number, flight_date, callsign,
                origin, destination, icao24, active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
            ON CONFLICT(flight_id) DO UPDATE SET
                callsign = COALESCE(excluded.callsign, watchlist.callsign),
                origin = COALESCE(excluded.origin, watchlist.origin),
                destination = COALESCE(excluded.destination, watchlist.destination),
                icao24 = COALESCE(excluded.icao24, watchlist.icao24),
                active = 1
            """,
            (
                flight_id,
                flight_number,
                flight_date,
                callsign,
                origin,
                destination,
                icao24,
                utc_now_iso(),
            ),
        )
        self._conn.commit()

    def list_watchlist(self, active_only: bool = True) -> list[dict[str, Any]]:
        sql = "SELECT * FROM watchlist" + (" WHERE active = 1" if active_only else "")
        sql += " ORDER BY flight_date ASC, flight_number ASC"
        return [dict(r) for r in self._conn.execute(sql).fetchall()]

    def get_stats(self) -> dict[str, Any]:
        counts = {}
        for table in ("episodes", "entities", "temporal_edges", "telemetry_points", "watchlist"):
            counts[table] = self._conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        active_edges = self._conn.execute(
            "SELECT COUNT(*) FROM temporal_edges WHERE superseded_at = ? AND valid_to = ?",
            (INFINITY_TS, INFINITY_TS),
        ).fetchone()[0]
        historical_edges = counts["temporal_edges"] - active_edges
        time_bounds = self._conn.execute(
            """
            SELECT MIN(valid_from) AS min_valid,
                   MAX(CASE WHEN valid_to = ? THEN valid_from ELSE valid_to END) AS max_valid,
                   MIN(recorded_at) AS min_recorded,
                   MAX(recorded_at) AS max_recorded
            FROM temporal_edges
            """,
            (INFINITY_TS,),
        ).fetchone()
        return {
            **counts,
            "active_edges": active_edges,
            "historical_or_superseded_edges": historical_edges,
            "time_bounds": dict(time_bounds) if time_bounds else {},
        }

    # ------------------------------------------------------------------
    # Row Mappers
    # ------------------------------------------------------------------
    @staticmethod
    def _row_to_episode(row: sqlite3.Row) -> Episode:
        return Episode(
            id=row["id"],
            source=row["source"],
            recorded_at=row["recorded_at"],
            raw_text=row["raw_text"],
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _row_to_entity(row: sqlite3.Row) -> Entity:
        return Entity(
            id=row["id"],
            entity_type=row["entity_type"],
            name=row["name"],
            metadata=json.loads(row["metadata_json"]),
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_edge(row: sqlite3.Row) -> TemporalEdge:
        return TemporalEdge(
            id=row["id"],
            subject_id=row["subject_id"],
            predicate=row["predicate"],
            object_id=row["object_id"],
            value_text=row["value_text"],
            valid_from=row["valid_from"],
            valid_to=row["valid_to"],
            recorded_at=row["recorded_at"],
            superseded_at=row["superseded_at"],
            episode_id=row["episode_id"],
            confidence=row["confidence"],
            metadata=json.loads(row["metadata_json"]),
        )

    @staticmethod
    def _row_to_telemetry(row: sqlite3.Row) -> TelemetryPoint:
        return TelemetryPoint(
            icao24=row["icao24"],
            callsign=row["callsign"],
            flight_id=row["flight_id"],
            lat=row["lat"],
            lon=row["lon"],
            altitude_m=row["altitude_m"],
            velocity_ms=row["velocity_ms"],
            heading_deg=row["heading_deg"],
            on_ground=bool(row["on_ground"]),
            observed_at=row["observed_at"],
            source=row["source"],
        )

    def export_edge_dict(self, edge: TemporalEdge) -> dict[str, Any]:
        return asdict(edge)
