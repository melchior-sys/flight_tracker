"""Domain models for the Flight Tracker Temporal Knowledge Graph."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

INFINITY_TS = "9999-12-31T23:59:59Z"

EXCLUSIVE_PREDICATES: frozenset[str] = frozenset(
    {
        "has_status",
        "assigned_aircraft",
        "departs_from",
        "arrives_at",
        "departs_from_gate",
        "arrives_at_gate",
        "departs_from_terminal",
        "arrives_at_terminal",
        "scheduled_departure",
        "scheduled_arrival",
        "estimated_departure",
        "estimated_arrival",
        "actual_departure",
        "actual_arrival",
        "has_seat",
        "diverted_to",
        "delay_minutes",
        "delay_reason",
    }
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def normalize_ts(ts: str | datetime) -> str:
    """Normalize ISO strings or datetimes to canonical UTC YYYY-MM-DDTHH:MM:SSZ."""
    if isinstance(ts, datetime):
        dt = ts.astimezone(timezone.utc) if ts.tzinfo else ts.replace(tzinfo=timezone.utc)
        return dt.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")

    raw = ts.strip()
    if raw == INFINITY_TS or raw.lower() in {"inf", "infinity", "open"}:
        return INFINITY_TS
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    else:
        dt = dt.astimezone(timezone.utc)
    return dt.replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(ts: str) -> datetime:
    norm = normalize_ts(ts)
    return datetime.fromisoformat(norm[:-1] + "+00:00")


@dataclass
class Episode:
    id: str
    source: str
    recorded_at: str
    raw_text: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class Entity:
    id: str
    entity_type: str
    name: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)


@dataclass
class TemporalEdge:
    id: str
    subject_id: str
    predicate: str
    object_id: str | None
    value_text: str | None
    valid_from: str
    valid_to: str
    recorded_at: str
    superseded_at: str
    episode_id: str
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def display_target(self) -> str:
        return self.value_text if self.value_text is not None else (self.object_id or "")


@dataclass
class TelemetryPoint:
    icao24: str
    callsign: str | None
    flight_id: str | None
    lat: float
    lon: float
    altitude_m: float | None
    velocity_ms: float | None
    heading_deg: float | None
    on_ground: bool
    observed_at: str
    source: str = "adsb"


@dataclass
class FlightSnapshot:
    """Normalized observation of a flight at a point in time."""

    flight_number: str
    flight_date: str
    origin: str | None = None
    destination: str | None = None
    airline_code: str | None = None
    airline_name: str | None = None
    status: str | None = None
    aircraft_tail: str | None = None
    icao24: str | None = None
    departure_gate: str | None = None
    arrival_gate: str | None = None
    departure_terminal: str | None = None
    arrival_terminal: str | None = None
    scheduled_departure: str | None = None
    scheduled_arrival: str | None = None
    estimated_departure: str | None = None
    estimated_arrival: str | None = None
    actual_departure: str | None = None
    actual_arrival: str | None = None
    diverted_to: str | None = None
    delay_minutes: int | None = None
    delay_reason: str | None = None
    seat: str | None = None
    cabin_class: str | None = None
    baggage: str | None = None
    valid_from: str | None = None
    recorded_at: str | None = None
    source: str = "manual"
    raw_text: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def flight_key(self) -> str:
        clean_num = self.flight_number.replace(" ", "").replace("-", "").upper()
        return f"Flight:{clean_num}-{self.flight_date}"
