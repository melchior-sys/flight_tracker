"""Tests for raw flight ticket & airline update text parser."""

from __future__ import annotations

import unittest

from flight_tkg.ingest.ticket_parser import parse_ticket_text


class TestTicketParser(unittest.TestCase):
    def test_parse_indigo_domestic_ticket(self) -> None:
        text = """
        Booking Reference: Q7M2LP
        Passenger: SAMAR VERMA
        IndiGo Flight 6E 2045 | 28 Dec 2026
        New Delhi (DEL) -> Mumbai (BOM)
        Departure: 08:30 IST Terminal 1 | Arrival: 10:45 IST Terminal 2
        Seat: 14A | Economy | 15 kg check-in
        """
        parsed = parse_ticket_text(text, reference_date="2026-12-24")
        self.assertEqual(parsed.document_type, "booking_ticket")
        self.assertEqual(parsed.pnr, "Q7M2LP")
        self.assertEqual(parsed.passengers, ["SAMAR VERMA"])
        self.assertEqual(len(parsed.legs), 1)
        leg = parsed.legs[0]
        self.assertEqual(leg.flight_number, "6E2045")
        self.assertEqual(leg.callsign, "IGO2045")
        self.assertEqual(leg.origin, "DEL")
        self.assertEqual(leg.destination, "BOM")
        self.assertEqual(leg.flight_date, "2026-12-28")
        self.assertEqual(leg.scheduled_departure, "2026-12-28T03:00:00Z")
        self.assertEqual(leg.scheduled_arrival, "2026-12-28T05:15:00Z")
        self.assertEqual(leg.departure_terminal, "T1")
        self.assertEqual(leg.arrival_terminal, "T2")
        self.assertEqual(leg.seat, "14A")
        self.assertIsNotNone(leg.distance_km)

    def test_parse_multi_leg_international_ticket(self) -> None:
        text = """
        PNR: X9K2LP | E-Ticket: 176-9988776655
        Passenger: PRIYA NAIR
        Leg 1: EK 511 on 15 Jan 2027 DEL -> DXB 04:15 GST -> 06:35 GST Terminal 3 Gate A4 Seat 21C
        Leg 2: EK 001 on 15 Jan 2027 DXB -> LHR 07:45 GST -> 11:40 GMT Terminal 3 Gate B12 Seat 18A
        """
        parsed = parse_ticket_text(text, reference_date="2026-12-24")
        self.assertEqual(parsed.pnr, "X9K2LP")
        self.assertEqual(parsed.eticket_number, "176-9988776655")
        self.assertEqual(len(parsed.legs), 2)
        self.assertEqual(parsed.legs[0].flight_number, "EK511")
        self.assertEqual(parsed.legs[0].callsign, "UAE511")
        self.assertEqual(parsed.legs[1].flight_number, "EK001")
        self.assertEqual(parsed.legs[1].callsign, "UAE1")
        self.assertEqual(parsed.legs[1].destination, "LHR")

    def test_parse_airline_sms_delay_update(self) -> None:
        text = "Alert: Flight 6E 2045 delayed by 90 mins due to dense fog at Delhi. New departure 10:00 IST, Gate changed to B14."
        parsed = parse_ticket_text(text, reference_date="2026-12-28")
        self.assertEqual(parsed.document_type, "flight_update")
        self.assertEqual(len(parsed.legs), 1)
        leg = parsed.legs[0]
        self.assertEqual(leg.status, "Delayed")
        self.assertEqual(leg.delay_minutes, 90)
        self.assertEqual(leg.departure_gate, "B14")
        self.assertIn("dense fog", (leg.delay_reason or "").lower())


if __name__ == "__main__":
    unittest.main()
