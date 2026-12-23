"""Deterministic realistic flight scenario simulator demonstrating bi-temporal TKG power."""

from __future__ import annotations

from typing import Any

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.models import FlightSnapshot, TelemetryPoint

SAMPLE_MULTI_LEG_TICKET = """
E-TICKET ITINERARY RECEIPT
PNR: TKG904
E-Ticket Number: 098-4410928371
Passenger: SAMAR SHARMA

Flight 1: AI 995 | 24 Dec 2026
DEL -> DXB | Departure 14:00 IST | Arrival 16:30 GST
Terminal 3 | Gate G14 | Seat 12A | Economy | 30 kg check-in
Status: Confirmed

Flight 2: EK 003 | 24 Dec 2026
DXB -> LHR | Departure 18:15 GST | Arrival 22:00 GMT
Terminal 3 | Gate B18 | Seat 24K | Economy | 30 kg check-in
Status: Confirmed
""".strip()


def seed_demo_scenario(store: BiTemporalGraphStore) -> dict[str, Any]:
    """Seed a multi-leg journey with inbound delay cascade, gate change, tail swap & retroactive audit."""
    detector = StateChangeDetector(store)
    events: list[dict[str, Any]] = []

    # 1. Initial Booking ingested at 05:00Z
    ticket_res = detector.ingest_ticket_text(
        SAMPLE_MULTI_LEG_TICKET,
        recorded_at="2026-12-24T05:00:00Z",
        valid_from="2026-12-24T05:00:00Z",
        source="booking_email",
        reference_date="2026-12-24",
    )
    events.append({"step": "Initial multi-leg booking ingested (DEL->DXB->LHR)", "result": ticket_res})

    # 2. Inbound rotation aircraft VT-ALN operating AI 866 (BOM -> DEL) scheduled to feed AI 995
    events.append(
        {
            "step": "Inbound rotation AI866 assigned tail VT-ALN (same aircraft assigned to AI995)",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI866",
                    flight_date="2026-12-24",
                    origin="BOM",
                    destination="DEL",
                    airline_code="AI",
                    status="Scheduled",
                    aircraft_tail="VT-ALN",
                    icao24="800b1a",
                    scheduled_departure="2026-12-24T05:30:00Z",
                    scheduled_arrival="2026-12-24T07:35:00Z",
                    valid_from="2026-12-24T05:10:00Z",
                    recorded_at="2026-12-24T05:10:00Z",
                    source="ops_schedule",
                    raw_text="AI866 BOM->DEL assigned aircraft VT-ALN.",
                )
            ),
        }
    )

    events.append(
        {
            "step": "AI995 initially assigned inbound tail VT-ALN",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI995",
                    flight_date="2026-12-24",
                    origin="DEL",
                    destination="DXB",
                    airline_code="AI",
                    aircraft_tail="VT-ALN",
                    icao24="800b1a",
                    valid_from="2026-12-24T05:15:00Z",
                    recorded_at="2026-12-24T05:15:00Z",
                    source="ops_schedule",
                    raw_text="AI995 assigned aircraft VT-ALN (inbound from AI866).",
                )
            ),
        }
    )

    # 3. 06:15Z: Mumbai thunderstorm delays inbound AI866 by 75 minutes -> cascades to AI995!
    events.append(
        {
            "step": "Inbound AI866 delayed 75m due to Mumbai ATC weather hold",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI866",
                    flight_date="2026-12-24",
                    origin="BOM",
                    destination="DEL",
                    airline_code="AI",
                    status="Delayed",
                    estimated_departure="2026-12-24T06:45:00Z",
                    estimated_arrival="2026-12-24T08:50:00Z",
                    delay_minutes=75,
                    delay_reason="Mumbai ATC weather hold",
                    valid_from="2026-12-24T06:15:00Z",
                    recorded_at="2026-12-24T06:15:00Z",
                    source="ops_alert",
                    raw_text="AI866 delayed 75 mins due to Mumbai ATC weather hold.",
                )
            ),
        }
    )

    events.append(
        {
            "step": "AI995 delayed 60m (estimated arrival DXB now squeezes EK003 connection to CRITICAL!)",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI995",
                    flight_date="2026-12-24",
                    origin="DEL",
                    destination="DXB",
                    airline_code="AI",
                    status="Delayed",
                    estimated_departure="2026-12-24T09:30:00Z",
                    estimated_arrival="2026-12-24T13:30:00Z",
                    delay_minutes=60,
                    delay_reason="Late inbound aircraft VT-ALN from AI866",
                    valid_from="2026-12-24T06:30:00Z",
                    recorded_at="2026-12-24T06:30:00Z",
                    source="airline_sms",
                    raw_text="AI995 delayed 60 mins due to late inbound aircraft VT-ALN. New ETD 15:00 IST.",
                )
            ),
        }
    )

    # 4. 07:20Z: Airline performs a TAIL SWAP (VT-ALN -> VT-ALO) + GATE CHANGE (G14 -> G22) to recover 35m!
    events.append(
        {
            "step": "Operations swaps aircraft VT-ALN -> VT-ALO & moves Gate G14 -> G22, recovering 35m",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI995",
                    flight_date="2026-12-24",
                    origin="DEL",
                    destination="DXB",
                    airline_code="AI",
                    status="Boarding",
                    aircraft_tail="VT-ALO",
                    icao24="800c9f",
                    departure_gate="G22",
                    estimated_departure="2026-12-24T08:55:00Z",
                    estimated_arrival="2026-12-24T12:55:00Z",
                    delay_minutes=25,
                    delay_reason="Recovered via aircraft swap to VT-ALO",
                    valid_from="2026-12-24T07:20:00Z",
                    recorded_at="2026-12-24T07:20:00Z",
                    source="airport_fids",
                    raw_text="AI995 aircraft swapped to VT-ALO, gate changed G14 -> G22, boarding now.",
                )
            ),
        }
    )

    # 5. 09:00Z: Flight departs (logged initially as Airborne at 09:00Z)
    events.append(
        {
            "step": "AI995 logged Airborne at 09:00Z",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI995",
                    flight_date="2026-12-24",
                    origin="DEL",
                    destination="DXB",
                    airline_code="AI",
                    status="Airborne",
                    actual_departure="2026-12-24T09:00:00Z",
                    valid_from="2026-12-24T09:00:00Z",
                    recorded_at="2026-12-24T09:05:00Z",
                    source="adsb_feed",
                    raw_text="AI995 airborne out of DEL (initial log 09:00Z).",
                )
            ),
        }
    )

    # 6. 10:15Z: RETROACTIVE CORRECTION (ATC radar audit shows actual wheels-up was 08:48Z!)
    # This is the killer bi-temporal test: at 09:10Z we believed it was still Boarding at 08:52Z,
    # whereas with latest knowledge (10:15Z) we know it was ALREADY Airborne at 08:52Z!
    events.append(
        {
            "step": "RETROACTIVE CORRECTION at 10:15Z: ATC confirms AI995 actually took off at 08:48Z",
            "result": detector.ingest_snapshot(
                FlightSnapshot(
                    flight_number="AI995",
                    flight_date="2026-12-24",
                    origin="DEL",
                    destination="DXB",
                    airline_code="AI",
                    status="Airborne",
                    actual_departure="2026-12-24T08:48:00Z",
                    estimated_arrival="2026-12-24T12:42:00Z",
                    delay_minutes=12,
                    valid_from="2026-12-24T08:48:00Z",
                    recorded_at="2026-12-24T10:15:00Z",
                    source="atc_retroactive_audit",
                    raw_text="Correction: AI995 wheels-up verified at 08:48Z (12m earlier than logged).",
                )
            ),
        }
    )

    # 7. Telemetry trail for VT-ALO (AI995) flying DEL -> DXB
    trail_coords = [
        (28.5562, 77.1000, 237.0, 12.0, 275.0, True, "2026-12-24T08:45:00Z"),
        (28.5200, 76.4000, 4800.0, 195.0, 268.0, False, "2026-12-24T08:55:00Z"),
        (27.9500, 72.1000, 10970.0, 240.0, 262.0, False, "2026-12-24T09:30:00Z"),
        (26.9000, 66.2000, 11270.0, 244.0, 258.0, False, "2026-12-24T10:15:00Z"),
        (25.9500, 60.8000, 11270.0, 241.0, 255.0, False, "2026-12-24T11:00:00Z"),
    ]
    for lat, lon, alt, vel, hdg, on_gnd, ts in trail_coords:
        store.record_telemetry(
            TelemetryPoint(
                icao24="800c9f",
                callsign="AIC995",
                flight_id="Flight:AI995-2026-12-24",
                lat=lat,
                lon=lon,
                altitude_m=alt,
                velocity_ms=vel,
                heading_deg=hdg,
                on_ground=on_gnd,
                observed_at=ts,
                source="simulator",
            )
        )

    return {
        "seeded": True,
        "pnr": "TKG904",
        "events_count": len(events),
        "stats": store.get_stats(),
    }
