"""Bi-temporal flight analytics: dossiers, causal chains, connection risks, belief diffs."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.reference_data import AIRPORTS
from flight_tkg.models import INFINITY_TS, TemporalEdge, normalize_ts, parse_ts


def _edges_to_fact_map(edges: list[TemporalEdge]) -> dict[str, str]:
    result: dict[str, str] = {}
    for e in edges:
        result[e.predicate] = e.display_target
    return result


def _effective_arrival(facts: dict[str, str]) -> tuple[str | None, str]:
    for key, label in (
        ("actual_arrival", "actual"),
        ("estimated_arrival", "estimated"),
        ("scheduled_arrival", "scheduled"),
    ):
        if key in facts:
            return facts[key], label
    return None, "unknown"


def _effective_departure(facts: dict[str, str]) -> tuple[str | None, str]:
    for key, label in (
        ("actual_departure", "actual"),
        ("estimated_departure", "estimated"),
        ("scheduled_departure", "scheduled"),
    ):
        if key in facts:
            return facts[key], label
    return None, "unknown"


def _departure_delay_minutes(facts: dict[str, str]) -> int | None:
    """Derive the departure delay from the times in `facts` (negative when leaving early).

    None means unknown: either there is no scheduled departure to compare against, or the flight
    is reported "Delayed" without any new time, where 0 would wrongly claim it is on time.
    """
    scheduled = facts.get("scheduled_departure")
    effective, kind = _effective_departure(facts)
    if not scheduled or not effective:
        return None
    if kind == "scheduled" and facts.get("has_status") == "Delayed":
        return None
    return round((parse_ts(effective) - parse_ts(scheduled)).total_seconds() / 60)


def _classify_layover(minutes: float | None) -> str:
    if minutes is None:
        return "UNKNOWN"
    if minutes < 0:
        return "MISSED"
    if minutes < 45:
        return "CRITICAL"
    if minutes < 75:
        return "TIGHT"
    if minutes < 120:
        return "MODERATE"
    return "SAFE"


class TemporalFlightAnalytics:
    """High-level bi-temporal queries over the flight tracker graph."""

    def __init__(self, store: BiTemporalGraphStore) -> None:
        self.store = store

    def _query_edges_at(
        self,
        *,
        valid_at: str | None = None,
        known_at: str | None = None,
        subject_id: str | None = None,
        predicate: str | None = None,
    ) -> list[TemporalEdge]:
        if valid_at and known_at:
            return self.store.query_as_known_at(
                valid_at=valid_at,
                known_at=known_at,
                subject_id=subject_id,
                predicate=predicate,
            )
        if valid_at:
            return self.store.query_as_of_reality(
                valid_at=valid_at,
                subject_id=subject_id,
                predicate=predicate,
            )
        return self.store.query_current(subject_id=subject_id, predicate=predicate)

    def list_flights_summary(
        self,
        *,
        valid_at: str | None = None,
        known_at: str | None = None,
    ) -> list[dict[str, Any]]:
        flights = self.store.list_entities(entity_type="Flight")
        summaries: list[dict[str, Any]] = []
        for f in flights:
            edges = self._query_edges_at(
                valid_at=valid_at, known_at=known_at, subject_id=f.id
            )
            facts = _edges_to_fact_map(edges)
            origin = (
                facts.get("departs_from", "").replace("Airport:", "") or None
            ) or f.metadata.get("origin")
            destination = (
                facts.get("arrives_at", "").replace("Airport:", "") or None
            ) or f.metadata.get("destination")
            timeline = self.store.query_timeline(f.id, include_superseded=True)
            changes_count = sum(1 for e in timeline if e.superseded_at != INFINITY_TS)
            summaries.append(
                {
                    "flight_id": f.id,
                    "flight_number": f.metadata.get("flight_number", f.name),
                    "flight_date": f.metadata.get("flight_date"),
                    "callsign": f.metadata.get("callsign"),
                    "origin": origin,
                    "destination": destination,
                    "distance_km": f.metadata.get("distance_km"),
                    "status": facts.get("has_status", "Scheduled"),
                    "aircraft": (
                        facts["assigned_aircraft"].replace("Aircraft:", "")
                        if "assigned_aircraft" in facts
                        else None
                    ),
                    "departure_terminal": (
                        facts["departs_from_terminal"].replace("Terminal:", "")
                        if "departs_from_terminal" in facts
                        else None
                    ),
                    "departure_gate": (
                        facts["departs_from_gate"].replace("Gate:", "")
                        if "departs_from_gate" in facts
                        else None
                    ),
                    "seat": facts.get("has_seat"),
                    "scheduled_departure": facts.get("scheduled_departure"),
                    "estimated_departure": facts.get("estimated_departure"),
                    "actual_departure": facts.get("actual_departure"),
                    "scheduled_arrival": facts.get("scheduled_arrival"),
                    "estimated_arrival": facts.get("estimated_arrival"),
                    "actual_arrival": facts.get("actual_arrival"),
                    "delay_minutes": _departure_delay_minutes(facts),
                    "delay_reason": facts.get("delay_reason"),
                    "revisions_recorded": changes_count,
                }
            )
        return summaries

    def flight_dossier(
        self,
        flight_id: str,
        *,
        valid_at: str | None = None,
        known_at: str | None = None,
    ) -> dict[str, Any]:
        """Return full current state, temporal timeline, and causal aircraft rotation chain.

        `valid_at` / `known_at` select the moment for facts and delays (default: current truth).
        The history sections always cover the whole timeline.
        """
        entity = self.store.get_entity(flight_id)
        if not entity:
            return {"error": f"Flight '{flight_id}' not found"}

        current_edges = self._query_edges_at(
            valid_at=valid_at, known_at=known_at, subject_id=flight_id
        )
        current_facts = _edges_to_fact_map(current_edges)
        full_timeline = self.store.query_timeline(flight_id, include_superseded=True)

        # Group state history by predicate (latest-knowledge timeline)
        clean_timeline = self.store.query_timeline(flight_id, include_superseded=False)
        history_by_predicate: dict[str, list[dict[str, Any]]] = {}
        for e in clean_timeline:
            history_by_predicate.setdefault(e.predicate, []).append(
                {
                    "value": e.display_target,
                    "valid_from": e.valid_from,
                    "valid_to": e.valid_to,
                    "recorded_at": e.recorded_at,
                    "episode_id": e.episode_id,
                }
            )

        # Causal inbound aircraft chain: inspect every aircraft ever assigned to this flight
        assigned_aircraft_ids = sorted(
            {
                e.object_id
                for e in full_timeline
                if e.predicate == "assigned_aircraft" and e.object_id
            }
        )
        causal_chain: list[dict[str, Any]] = []
        for ac_id in assigned_aircraft_ids:
            other_edges = self.store.query_incoming(
                object_id=ac_id, predicate="assigned_aircraft", only_current_knowledge=False
            )
            seen_other: set[str] = set()
            for oe in other_edges:
                if oe.subject_id == flight_id or oe.subject_id in seen_other:
                    continue
                seen_other.add(oe.subject_id)
                other_facts = _edges_to_fact_map(
                    self._query_edges_at(
                        valid_at=valid_at, known_at=known_at, subject_id=oe.subject_id
                    )
                )
                causal_chain.append(
                    {
                        "shared_aircraft": ac_id.replace("Aircraft:", ""),
                        "related_flight_id": oe.subject_id,
                        "status": other_facts.get("has_status"),
                        "delay_minutes": _departure_delay_minutes(other_facts),
                        "delay_reason": other_facts.get("delay_reason"),
                        "route": (
                            f"{other_facts.get('departs_from', '?').replace('Airport:', '')}"
                            f" -> {other_facts.get('arrives_at', '?').replace('Airport:', '')}"
                        ),
                    }
                )

        # Detect any retroactive corrections (where valid_from < recorded_at by > 2 minutes)
        retroactive_corrections: list[dict[str, Any]] = []
        for e in clean_timeline:
            if e.superseded_at == INFINITY_TS:
                lag_min = (parse_ts(e.recorded_at) - parse_ts(e.valid_from)).total_seconds() / 60.0
                if lag_min > 5 and e.metadata.get("closed_by_episode") is None:
                    retroactive_corrections.append(
                        {
                            "predicate": e.predicate,
                            "value": e.display_target,
                            "valid_from": e.valid_from,
                            "recorded_at": e.recorded_at,
                            "reporting_lag_minutes": round(lag_min, 1),
                            "episode_id": e.episode_id,
                        }
                    )

        return {
            "flight": asdict(entity),
            "current_facts": current_facts,
            "delay_minutes": _departure_delay_minutes(current_facts),
            "history_by_predicate": history_by_predicate,
            "causal_aircraft_chain": causal_chain,
            "retroactive_corrections": retroactive_corrections,
            "total_edge_versions": len(full_timeline),
        }

    def connection_risks(
        self,
        *,
        valid_at: str | None = None,
        known_at: str | None = None,
    ) -> list[dict[str, Any]]:
        """Derive booked connections at query time, requiring arrival & departure airports to match."""
        booking_edges = self._query_edges_at(
            valid_at=valid_at, known_at=known_at, predicate="includes_flight"
        )
        by_booking: dict[str, list[TemporalEdge]] = {}
        for be in booking_edges:
            if be.object_id:
                by_booking.setdefault(be.subject_id, []).append(be)

        risks: list[dict[str, Any]] = []
        seen_pairs: set[tuple[str, str]] = set()

        for booking_id, leg_edges in by_booking.items():
            # Order legs by recorded leg_index, falling back to scheduled_departure
            def _leg_sort_key(edge: TemporalEdge) -> tuple[int, str]:
                idx = edge.metadata.get("leg_index")
                f_map = _edges_to_fact_map(
                    self._query_edges_at(
                        valid_at=valid_at, known_at=known_at, subject_id=edge.object_id
                    )
                )
                sched = f_map.get("scheduled_departure") or ""
                return (int(idx) if idx is not None else 9999, sched)

            ordered = sorted(leg_edges, key=_leg_sort_key)
            for i in range(len(ordered) - 1):
                in_id = ordered[i].object_id
                out_id = ordered[i + 1].object_id
                if not in_id or not out_id or in_id == out_id:
                    continue
                pair = (in_id, out_id)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)

                f_in = _edges_to_fact_map(
                    self._query_edges_at(
                        valid_at=valid_at, known_at=known_at, subject_id=in_id
                    )
                )
                f_out = _edges_to_fact_map(
                    self._query_edges_at(
                        valid_at=valid_at, known_at=known_at, subject_id=out_id
                    )
                )

                arr_ap = f_in.get("arrives_at", "").replace("Airport:", "") or None
                dep_ap = f_out.get("departs_from", "").replace("Airport:", "") or None
                arr_ts, arr_kind = _effective_arrival(f_in)
                dep_ts, dep_kind = _effective_departure(f_out)

                # Rule: arrival airport and departure airport MUST match as of (valid_at, known_at).
                # If mismatched (e.g. diversion) or cancelled, return BROKEN with reason and NEVER a number.
                if not arr_ap or not dep_ap:
                    risks.append(
                        {
                            "booking_id": booking_id,
                            "inbound_flight": in_id,
                            "outbound_flight": out_id,
                            "inbound_arrival_airport": arr_ap,
                            "outbound_departure_airport": dep_ap,
                            "hub": None,
                            "inbound_arrival": arr_ts,
                            "inbound_arrival_type": arr_kind,
                            "outbound_departure": dep_ts,
                            "outbound_departure_type": dep_kind,
                            "layover_minutes": None,
                            "risk_level": "BROKEN",
                            "reason": "Missing arrival or departure airport as of query time",
                        }
                    )
                    continue

                if arr_ap != dep_ap:
                    div_note = " (diverted)" if "diverted_to" in f_in else ""
                    risks.append(
                        {
                            "booking_id": booking_id,
                            "inbound_flight": in_id,
                            "outbound_flight": out_id,
                            "inbound_arrival_airport": arr_ap,
                            "outbound_departure_airport": dep_ap,
                            "hub": None,
                            "inbound_arrival": arr_ts,
                            "inbound_arrival_type": arr_kind,
                            "outbound_departure": dep_ts,
                            "outbound_departure_type": dep_kind,
                            "layover_minutes": None,
                            "risk_level": "BROKEN",
                            "reason": (
                                f"Airport mismatch: {in_id} arrives at {arr_ap}{div_note}, "
                                f"but {out_id} departs from {dep_ap}"
                            ),
                        }
                    )
                    continue

                if f_in.get("has_status") == "Cancelled" or f_out.get("has_status") == "Cancelled":
                    cancelled_leg = in_id if f_in.get("has_status") == "Cancelled" else out_id
                    risks.append(
                        {
                            "booking_id": booking_id,
                            "inbound_flight": in_id,
                            "outbound_flight": out_id,
                            "inbound_arrival_airport": arr_ap,
                            "outbound_departure_airport": dep_ap,
                            "hub": arr_ap,
                            "inbound_arrival": arr_ts,
                            "inbound_arrival_type": arr_kind,
                            "outbound_departure": dep_ts,
                            "outbound_departure_type": dep_kind,
                            "layover_minutes": None,
                            "risk_level": "BROKEN",
                            "reason": f"Leg cancelled: {cancelled_leg}",
                        }
                    )
                    continue

                buffer_mins: float | None = None
                if arr_ts and dep_ts:
                    buffer_mins = round(
                        (parse_ts(dep_ts) - parse_ts(arr_ts)).total_seconds() / 60.0, 1
                    )

                risks.append(
                    {
                        "booking_id": booking_id,
                        "inbound_flight": in_id,
                        "outbound_flight": out_id,
                        "inbound_arrival_airport": arr_ap,
                        "outbound_departure_airport": dep_ap,
                        "hub": arr_ap,
                        "inbound_arrival": arr_ts,
                        "inbound_arrival_type": arr_kind,
                        "outbound_departure": dep_ts,
                        "outbound_departure_type": dep_kind,
                        "layover_minutes": buffer_mins,
                        "risk_level": _classify_layover(buffer_mins),
                        "reason": None,
                    }
                )
        return risks

    def audit_belief_diff(
        self,
        flight_id: str,
        valid_at: str,
        known_before: str,
        known_after: str,
    ) -> dict[str, Any]:
        """Compare what the system believed about reality at `valid_at` across two knowledge timestamps."""
        t_val = normalize_ts(valid_at)
        t_b = normalize_ts(known_before)
        t_a = normalize_ts(known_after)

        before_map = _edges_to_fact_map(
            self.store.query_as_known_at(t_val, t_b, subject_id=flight_id)
        )
        after_map = _edges_to_fact_map(
            self.store.query_as_known_at(t_val, t_a, subject_id=flight_id)
        )

        all_preds = sorted(set(before_map.keys()) | set(after_map.keys()))
        diffs: list[dict[str, Any]] = []
        for pred in all_preds:
            vb = before_map.get(pred)
            va = after_map.get(pred)
            if vb != va:
                diffs.append(
                    {
                        "predicate": pred,
                        "believed_at_before": vb,
                        "believed_at_after": va,
                    }
                )
        return {
            "flight_id": flight_id,
            "valid_at": t_val,
            "known_before": t_b,
            "known_after": t_a,
            "believed_before": before_map,
            "believed_after": after_map,
            "differences": diffs,
        }

    def graph_snapshot(
        self,
        *,
        valid_at: str | None = None,
        known_at: str | None = None,
    ) -> dict[str, Any]:
        """Produce a complete UI-ready bi-temporal graph + route + telemetry snapshot."""
        edges = self._query_edges_at(valid_at=valid_at, known_at=known_at)
        referenced_ids: set[str] = set()
        for e in edges:
            referenced_ids.add(e.subject_id)
            if e.object_id:
                referenced_ids.add(e.object_id)

        all_entities = self.store.list_entities()
        nodes = [
            {
                "id": ent.id,
                "type": ent.entity_type,
                "name": ent.name,
                "metadata": ent.metadata,
            }
            for ent in all_entities
            if not referenced_ids or ent.id in referenced_ids or ent.entity_type == "Flight"
        ]

        # Build map routes for all flights
        flights = self.list_flights_summary(valid_at=valid_at, known_at=known_at)
        routes: list[dict[str, Any]] = []
        for f in flights:
            o, d = f.get("origin"), f.get("destination")
            if o in AIRPORTS and d in AIRPORTS:
                routes.append(
                    {
                        "flight_id": f["flight_id"],
                        "flight_number": f["flight_number"],
                        "status": f["status"],
                        "origin": {"code": o, **AIRPORTS[o]},
                        "destination": {"code": d, **AIRPORTS[d]},
                    }
                )

        telemetry = [
            asdict(tp) for tp in self.store.latest_telemetry(up_to=valid_at)
        ]

        # Distinct timestamps across episodes/edges for the UI Time-Scrubber
        episodes = self.store.list_episodes(limit=100)
        timeline_markers = sorted(
            {
                *(ep.recorded_at for ep in episodes),
                *(
                    row["valid_from"]
                    for row in self.store._conn.execute(
                        "SELECT DISTINCT valid_from FROM temporal_edges"
                    ).fetchall()
                ),
            }
        )

        return {
            "query": {
                "valid_at": normalize_ts(valid_at) if valid_at else None,
                "known_at": normalize_ts(known_at) if known_at else None,
                "mode": (
                    "as_known_at_audit"
                    if valid_at and known_at
                    else ("as_of_reality" if valid_at else "current_truth")
                ),
            },
            "nodes": nodes,
            "edges": [asdict(e) for e in edges],
            "flights": flights,
            "routes": routes,
            "telemetry": telemetry,
            "connection_risks": self.connection_risks(valid_at=valid_at, known_at=known_at),
            "timeline_markers": timeline_markers,
            "stats": self.store.get_stats(),
        }
