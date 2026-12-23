"""State-change detector bridging tickets, snapshots, and live ADS-B telemetry to the TKG."""

from __future__ import annotations

from typing import Any

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.reference_data import AIRLINES, AIRPORTS, flight_number_to_callsign
from flight_tkg.ingest.ticket_parser import ParsedTicket, parse_ticket_text
from flight_tkg.models import (
    FlightSnapshot,
    TelemetryPoint,
    TemporalEdge,
    normalize_ts,
    utc_now_iso,
)


class StateChangeDetector:
    """Translates raw tickets, flight snapshots, and ADS-B transitions into bi-temporal facts."""

    def __init__(self, store: BiTemporalGraphStore) -> None:
        self.store = store
        self._last_ground_state: dict[str, bool] = {}

    def _ensure_airport(self, code: str) -> str:
        c = code.upper()
        info = AIRPORTS.get(c, {"name": f"Airport {c}", "city": c, "country": ""})
        entity_id = f"Airport:{c}"
        self.store.upsert_entity(
            entity_id=entity_id,
            entity_type="Airport",
            name=f"{c} ({info.get('city', c)})",
            metadata={"iata": c, **info},
        )
        return entity_id

    def _ensure_airline(self, code: str, name: str | None = None) -> str:
        c = code.upper()
        info = AIRLINES.get(c, {"name": name or c, "icao": c})
        entity_id = f"Airline:{c}"
        self.store.upsert_entity(
            entity_id=entity_id,
            entity_type="Airline",
            name=name or info["name"],
            metadata={"iata": c, "icao": info.get("icao", c)},
        )
        return entity_id

    def _close_arrival_places(
        self,
        flight_id: str,
        old_airports: set[str],
        *,
        episode_id: str,
        valid_to: str,
        recorded_at: str,
    ) -> list[TemporalEdge]:
        """End terminal/gate facts at airports the flight no longer arrives at; return those ended."""
        closed: list[TemporalEdge] = []
        for predicate in ("arrives_at_terminal", "arrives_at_gate"):
            for edge in self.store.query_timeline(flight_id, predicate):
                place = self.store.get_entity(edge.object_id) if edge.object_id else None
                if place is None or place.metadata.get("airport") not in old_airports:
                    continue
                if self.store.close_fact(
                    edge, episode_id, valid_to=valid_to, recorded_at=recorded_at
                ):
                    closed.append(edge)
        return closed

    def ingest_snapshot(self, snap: FlightSnapshot, episode_id: str | None = None) -> dict[str, Any]:
        """Ingest one FlightSnapshot into the bi-temporal graph and report all changes."""
        recorded_at = normalize_ts(snap.recorded_at or utc_now_iso())
        valid_from = normalize_ts(snap.valid_from or recorded_at)

        if episode_id is None:
            ep = self.store.record_episode(
                source=snap.source,
                raw_text=snap.raw_text or f"{snap.flight_number} ({snap.flight_date}) snapshot",
                recorded_at=recorded_at,
                metadata={"flight_key": snap.flight_key, **snap.metadata},
            )
            episode_id = ep.id

        flight_id = snap.flight_key
        callsign = snap.metadata.get("callsign") or flight_number_to_callsign(snap.flight_number)
        self.store.upsert_entity(
            entity_id=flight_id,
            entity_type="Flight",
            name=f"{snap.flight_number} ({snap.flight_date})",
            metadata={
                "flight_number": snap.flight_number,
                "flight_date": snap.flight_date,
                "callsign": callsign,
                "origin": snap.origin,
                "destination": snap.destination,
                "distance_km": snap.metadata.get("distance_km"),
            },
            created_at=recorded_at,
        )

        # Register in watchlist automatically
        self.store.add_to_watchlist(
            flight_id=flight_id,
            flight_number=snap.flight_number,
            flight_date=snap.flight_date,
            callsign=callsign,
            origin=snap.origin,
            destination=snap.destination,
            icao24=snap.icao24,
        )

        changes: list[dict[str, Any]] = []
        superseded: list[dict[str, Any]] = []

        def _log_superseded(edges: list[TemporalEdge]) -> None:
            for old in edges:
                superseded.append(
                    {
                        "subject": old.subject_id,
                        "predicate": old.predicate,
                        "previous_target": old.display_target,
                        "previous_valid_from": old.valid_from,
                        "superseded_at": recorded_at,
                    }
                )

        def _assert(
            predicate: str,
            *,
            object_id: str | None = None,
            value_text: str | None = None,
            exclusive: bool | None = None,
        ) -> list[TemporalEdge]:
            res = self.store.assert_fact(
                subject_id=flight_id,
                predicate=predicate,
                episode_id=episode_id,
                object_id=object_id,
                value_text=value_text,
                valid_from=valid_from,
                recorded_at=recorded_at,
                exclusive=exclusive,
            )
            if res["changed"]:
                changes.append(
                    {
                        "subject": flight_id,
                        "predicate": predicate,
                        "target": value_text if value_text is not None else object_id,
                        "valid_from": valid_from,
                        "recorded_at": recorded_at,
                    }
                )
                _log_superseded(res["superseded_edges"])
            return res["superseded_edges"]

        if snap.airline_code:
            airline_id = self._ensure_airline(snap.airline_code, snap.airline_name)
            _assert("operated_by", object_id=airline_id, exclusive=False)

        if snap.origin:
            orig_id = self._ensure_airport(snap.origin)
            _assert("departs_from", object_id=orig_id)

        if snap.diverted_to:
            _assert("diverted_to", object_id=self._ensure_airport(snap.diverted_to))

        arrival_airport = snap.diverted_to or snap.destination
        if arrival_airport:
            arrival_id = self._ensure_airport(arrival_airport)
            replaced = _assert("arrives_at", object_id=arrival_id)
            old_airports = {
                e.object_id.removeprefix("Airport:")
                for e in replaced
                if e.object_id and e.object_id != arrival_id
            }
            if old_airports:
                _log_superseded(
                    self._close_arrival_places(
                        flight_id,
                        old_airports,
                        episode_id=episode_id,
                        valid_to=valid_from,
                        recorded_at=recorded_at,
                    )
                )

        if snap.status:
            _assert("has_status", value_text=snap.status)

        if snap.aircraft_tail:
            tail = snap.aircraft_tail.upper()
            aircraft_id = f"Aircraft:{tail}"
            self.store.upsert_entity(
                entity_id=aircraft_id,
                entity_type="Aircraft",
                name=tail,
                metadata={"tail": tail, "icao24": snap.icao24},
                created_at=recorded_at,
            )
            _assert("assigned_aircraft", object_id=aircraft_id)

        if snap.departure_terminal:
            airport_prefix = snap.origin.upper() if snap.origin else "UNK"
            term_id = f"Terminal:{airport_prefix}-{snap.departure_terminal}"
            self.store.upsert_entity(
                entity_id=term_id,
                entity_type="Terminal",
                name=f"{airport_prefix} {snap.departure_terminal}",
                metadata={"airport": airport_prefix, "terminal": snap.departure_terminal},
                created_at=recorded_at,
            )
            _assert("departs_from_terminal", object_id=term_id)

        if snap.arrival_terminal:
            airport_prefix = arrival_airport.upper() if arrival_airport else "UNK"
            term_id = f"Terminal:{airport_prefix}-{snap.arrival_terminal}"
            self.store.upsert_entity(
                entity_id=term_id,
                entity_type="Terminal",
                name=f"{airport_prefix} {snap.arrival_terminal}",
                metadata={"airport": airport_prefix, "terminal": snap.arrival_terminal},
                created_at=recorded_at,
            )
            _assert("arrives_at_terminal", object_id=term_id)

        if snap.departure_gate:
            airport_prefix = snap.origin.upper() if snap.origin else "UNK"
            gate_id = f"Gate:{airport_prefix}-{snap.departure_gate}"
            self.store.upsert_entity(
                entity_id=gate_id,
                entity_type="Gate",
                name=f"{airport_prefix} Gate {snap.departure_gate}",
                metadata={"airport": airport_prefix, "gate": snap.departure_gate},
                created_at=recorded_at,
            )
            _assert("departs_from_gate", object_id=gate_id)

        if snap.arrival_gate:
            airport_prefix = arrival_airport.upper() if arrival_airport else "UNK"
            gate_id = f"Gate:{airport_prefix}-{snap.arrival_gate}"
            self.store.upsert_entity(
                entity_id=gate_id,
                entity_type="Gate",
                name=f"{airport_prefix} Gate {snap.arrival_gate}",
                metadata={"airport": airport_prefix, "gate": snap.arrival_gate},
                created_at=recorded_at,
            )
            _assert("arrives_at_gate", object_id=gate_id)

        if snap.scheduled_departure:
            _assert("scheduled_departure", value_text=normalize_ts(snap.scheduled_departure))
        if snap.scheduled_arrival:
            _assert("scheduled_arrival", value_text=normalize_ts(snap.scheduled_arrival))
        if snap.estimated_departure:
            _assert("estimated_departure", value_text=normalize_ts(snap.estimated_departure))
        if snap.estimated_arrival:
            _assert("estimated_arrival", value_text=normalize_ts(snap.estimated_arrival))
        if snap.actual_departure:
            _assert("actual_departure", value_text=normalize_ts(snap.actual_departure))
        if snap.actual_arrival:
            _assert("actual_arrival", value_text=normalize_ts(snap.actual_arrival))
        if snap.delay_reason:
            _assert("delay_reason", value_text=snap.delay_reason)
        if snap.seat:
            _assert("has_seat", value_text=snap.seat)
        if snap.cabin_class:
            _assert("has_cabin_class", value_text=snap.cabin_class, exclusive=False)
        if snap.baggage:
            _assert("has_baggage_allowance", value_text=snap.baggage, exclusive=False)

        return {
            "episode_id": episode_id,
            "flight_id": flight_id,
            "changes": changes,
            "superseded": superseded,
        }

    def ingest_ticket_text(
        self,
        raw_text: str,
        *,
        recorded_at: str | None = None,
        valid_from: str | None = None,
        source: str = "ticket_text",
        reference_date: str | None = None,
    ) -> dict[str, Any]:
        """Parse raw ticket or airline update text and ingest every entity, leg, and connection."""
        rec_ts = normalize_ts(recorded_at or utc_now_iso())
        val_ts = normalize_ts(valid_from or rec_ts)
        known_flights = {
            w["flight_number"].replace(" ", "").upper(): w
            for w in self.store.list_watchlist(active_only=True)
        }
        parsed: ParsedTicket = parse_ticket_text(
            raw_text, reference_date=reference_date, known_flights=known_flights
        )

        ep = self.store.record_episode(
            source=source,
            raw_text=raw_text,
            recorded_at=rec_ts,
            metadata={
                "document_type": parsed.document_type,
                "pnr": parsed.pnr,
                "legs_detected": len(parsed.legs),
                "timezone_flags": parsed.timezone_flags,
            },
        )

        booking_id: str | None = None
        if parsed.pnr:
            booking_id = f"Booking:{parsed.pnr}"
            self.store.upsert_entity(
                entity_id=booking_id,
                entity_type="Booking",
                name=f"PNR {parsed.pnr}",
                metadata={"pnr": parsed.pnr, "eticket": parsed.eticket_number},
                created_at=rec_ts,
            )
        elif parsed.document_type == "booking_ticket" and len(parsed.legs) >= 2:
            booking_id = f"Booking:ITIN-{ep.id}"
            self.store.upsert_entity(
                entity_id=booking_id,
                entity_type="Booking",
                name=f"Itinerary {ep.id}",
                metadata={"pnr": None, "eticket": parsed.eticket_number},
                created_at=rec_ts,
            )

        passenger_ids: list[str] = []
        for pax_name in parsed.passengers:
            slug = "".join(ch if ch.isalnum() else "_" for ch in pax_name.upper()).strip("_")
            pax_id = f"Passenger:{slug}"
            self.store.upsert_entity(
                entity_id=pax_id,
                entity_type="Passenger",
                name=pax_name,
                metadata={"pnr": parsed.pnr},
                created_at=rec_ts,
            )
            passenger_ids.append(pax_id)
            if booking_id:
                self.store.assert_fact(
                    subject_id=pax_id,
                    predicate="holds_booking",
                    object_id=booking_id,
                    episode_id=ep.id,
                    valid_from=val_ts,
                    recorded_at=rec_ts,
                    exclusive=False,
                )

        ingested_flights: list[dict[str, Any]] = []
        flight_ids: list[str] = []
        for leg_idx, leg in enumerate(parsed.legs):
            leg_valid_from = (
                normalize_ts(valid_from)
                if valid_from
                else (leg.extracted_valid_from or rec_ts)
            )
            snap = leg.to_snapshot(
                valid_from=leg_valid_from,
                recorded_at=rec_ts,
                source=source,
                raw_text=raw_text,
                pnr=parsed.pnr,
            )
            # Resolve existing watched flight metadata when an update omits origin/destination/date
            if parsed.document_type == "flight_update" or (not snap.origin and not snap.destination):
                for w in self.store.list_watchlist(active_only=True):
                    if w["flight_number"].replace(" ", "").upper() == leg.flight_number:
                        snap.flight_date = w["flight_date"]
                        if not snap.origin and w.get("origin"):
                            snap.origin = w["origin"]
                        if not snap.destination and w.get("destination"):
                            snap.destination = w["destination"]
                        break

            res = self.ingest_snapshot(snap, episode_id=ep.id)
            fid = res["flight_id"]
            flight_ids.append(fid)
            ingested_flights.append(res)

            if booking_id:
                self.store.assert_fact(
                    subject_id=booking_id,
                    predicate="includes_flight",
                    object_id=fid,
                    episode_id=ep.id,
                    valid_from=val_ts,
                    recorded_at=rec_ts,
                    exclusive=False,
                    metadata={"leg_index": leg_idx},
                )
            for pax_id in passenger_ids:
                self.store.assert_fact(
                    subject_id=pax_id,
                    predicate="booked_on",
                    object_id=fid,
                    episode_id=ep.id,
                    valid_from=val_ts,
                    recorded_at=rec_ts,
                    exclusive=False,
                )

        return {
            "episode_id": ep.id,
            "document_type": parsed.document_type,
            "pnr": parsed.pnr,
            "eticket_number": parsed.eticket_number,
            "passengers": parsed.passengers,
            "booking_id": booking_id,
            "flights": ingested_flights,
            "timezone_flags": parsed.timezone_flags,
            "warnings": parsed.warnings,
        }

    def ingest_telemetry(self, point: TelemetryPoint) -> dict[str, Any]:
        """Store ADS-B telemetry point and emit TKG transitions on takeoff/landing."""
        matched_flight_id = point.flight_id
        if not matched_flight_id:
            clean_cs = (point.callsign or "").strip().upper()
            for w in self.store.list_watchlist(active_only=True):
                if (w.get("icao24") and w["icao24"].lower() == point.icao24.lower()) or (
                    clean_cs and w.get("callsign") and w["callsign"].upper() == clean_cs
                ):
                    matched_flight_id = w["flight_id"]
                    break

        enriched = TelemetryPoint(
            icao24=point.icao24.lower(),
            callsign=point.callsign,
            flight_id=matched_flight_id,
            lat=point.lat,
            lon=point.lon,
            altitude_m=point.altitude_m,
            velocity_ms=point.velocity_ms,
            heading_deg=point.heading_deg,
            on_ground=point.on_ground,
            observed_at=normalize_ts(point.observed_at),
            source=point.source,
        )
        self.store.record_telemetry(enriched)

        emitted_status: str | None = None
        prev_ground = self._last_ground_state.get(enriched.icao24)
        self._last_ground_state[enriched.icao24] = enriched.on_ground

        if matched_flight_id and prev_ground is not None and prev_ground != enriched.on_ground:
            emitted_status = "Airborne" if not enriched.on_ground else "Landed"
            ep = self.store.record_episode(
                source=f"adsb_{enriched.source}",
                raw_text=(
                    f"ADS-B transition for {enriched.callsign or enriched.icao24}: "
                    f"on_ground {prev_ground} -> {enriched.on_ground} ({emitted_status})"
                ),
                recorded_at=enriched.observed_at,
                metadata={"icao24": enriched.icao24, "lat": enriched.lat, "lon": enriched.lon},
            )
            self.store.assert_fact(
                subject_id=matched_flight_id,
                predicate="has_status",
                value_text=emitted_status,
                episode_id=ep.id,
                valid_from=enriched.observed_at,
                recorded_at=enriched.observed_at,
            )
            if emitted_status == "Airborne":
                self.store.assert_fact(
                    subject_id=matched_flight_id,
                    predicate="actual_departure",
                    value_text=enriched.observed_at,
                    episode_id=ep.id,
                    valid_from=enriched.observed_at,
                    recorded_at=enriched.observed_at,
                )
            elif emitted_status == "Landed":
                self.store.assert_fact(
                    subject_id=matched_flight_id,
                    predicate="actual_arrival",
                    value_text=enriched.observed_at,
                    episode_id=ep.id,
                    valid_from=enriched.observed_at,
                    recorded_at=enriched.observed_at,
                )

        return {"matched_flight_id": matched_flight_id, "emitted_status": emitted_status}
