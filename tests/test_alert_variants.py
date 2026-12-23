"""Tests for 5 diverse real-world airline alert phrasings and timezone ambiguity flagging."""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.ticket_parser import parse_ticket_text
from flight_tkg.queries.analytics import TemporalFlightAnalytics

BASE_TICKET = """Booking Ref: K8P4MZ
Passenger: Boss
Flight 6E 2045 | 26 Dec 2026
New Delhi (DEL) -> Bengaluru (BLR)
Departs 07:15 IST Terminal 1 | Arrives 10:05 IST Terminal 1
Flight AI 509 | 26 Dec 2026
Bengaluru (BLR) -> Singapore (SIN)
Departs 11:30 IST Terminal 2 | Arrives 18:45 SGT Terminal 2"""


class TestFiveAlertVariants(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.det.ingest_ticket_text(
            BASE_TICKET,
            recorded_at="2026-12-25T20:00:00+05:30",
            reference_date="2026-12-25",
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_alert_a_gate_from_to_and_pushed_back_as_of(self) -> None:
        txt = (
            "IndiGo notice: 6E 2045 gate reassigned from B12 to C07 as of 06:50, "
            "departure pushed back to 08:40 IST (arrival 11:30 IST)."
        )
        res = self.det.ingest_ticket_text(
            txt, recorded_at="2026-12-26T07:05:00+05:30", reference_date="2026-12-26"
        )
        self.assertEqual(res["document_type"], "flight_update")
        self.assertEqual(res["timezone_flags"], [])

        # Gate must be C07 (not B12) effective 06:50 IST (01:20Z)
        gate = self.store.query_as_of_reality(
            "2026-12-26T06:55:00+05:30", "Flight:6E2045-2026-12-26", "departs_from_gate"
        )
        self.assertEqual([e.object_id for e in gate], ["Gate:DEL-C07"])
        self.assertEqual(gate[0].valid_from, "2026-12-26T01:20:00Z")

        # Departure 08:40 IST = 03:10Z, Arrival 11:30 IST = 06:00Z
        dep = self.store.query_current("Flight:6E2045-2026-12-26", "estimated_departure")
        arr = self.store.query_current("Flight:6E2045-2026-12-26", "estimated_arrival")
        self.assertEqual(dep[0].value_text, "2026-12-26T03:10:00Z")
        self.assertEqual(arr[0].value_text, "2026-12-26T06:00:00Z")

    def test_alert_b_12h_ampm_retroactive_actual_departure(self) -> None:
        txt = (
            "Ops update - 6E 2045 actually departed at 8:45 AM, estimated arrival 11:35 AM. "
            "Logged retroactively (effective 08:45)."
        )
        res = self.det.ingest_ticket_text(
            txt, recorded_at="2026-12-26T09:10:00+05:30", reference_date="2026-12-26"
        )
        self.assertEqual(res["document_type"], "flight_update")
        self.assertEqual(res["timezone_flags"], [])

        # Resolved using known DEL/BLR airport timezone (+05:30), NOT UTC!
        # 08:45 IST = 03:15Z, 11:35 IST = 06:05Z
        act = self.store.query_as_of_reality(
            "2026-12-26T08:50:00+05:30", "Flight:6E2045-2026-12-26", "actual_departure"
        )
        self.assertEqual(act[0].value_text, "2026-12-26T03:15:00Z")
        self.assertEqual(act[0].valid_from, "2026-12-26T03:15:00Z")

        arr = self.store.query_current("Flight:6E2045-2026-12-26", "estimated_arrival")
        self.assertEqual(arr[0].value_text, "2026-12-26T06:05:00Z")

    def test_alert_c_tail_swap_terminal_gate_valid_since(self) -> None:
        txt = (
            "Aircraft change on AI 509: tail swapped to VT-ANX and boarding moved to "
            "Terminal 1 Gate 18, valid since 09:15 IST."
        )
        res = self.det.ingest_ticket_text(
            txt, recorded_at="2026-12-26T09:30:00+05:30", reference_date="2026-12-26"
        )
        self.assertEqual(res["document_type"], "flight_update")

        tail = self.store.query_as_of_reality(
            "2026-12-26T09:20:00+05:30", "Flight:AI509-2026-12-26", "assigned_aircraft"
        )
        self.assertEqual(tail[0].object_id, "Aircraft:VT-ANX")
        self.assertEqual(tail[0].valid_from, "2026-12-26T03:45:00Z")

        # Must NOT corrupt AI509's 11:30 IST (06:00Z) departure with 09:15 IST!
        dep = self.store.query_current("Flight:AI509-2026-12-26", "scheduled_departure")
        self.assertEqual(dep[0].value_text, "2026-12-26T06:00:00Z")
        self.assertEqual(
            self.store.query_current("Flight:AI509-2026-12-26", "estimated_departure"), []
        )

    def test_alert_d_unknown_timezone_is_flagged_never_assumed_utc(self) -> None:
        txt = "Flight XX 999 departing 14:20 arriving 16:40, delayed 30 mins starting 13:00."
        parsed = parse_ticket_text(txt, reference_date="2026-12-26")
        self.assertEqual(len(parsed.legs), 1)
        leg = parsed.legs[0]
        self.assertEqual(leg.flight_number, "XX999")
        # All three times lack a known timezone -> flagged, NOT silently converted to UTC!
        self.assertEqual(len(leg.timezone_flags), 3)
        self.assertTrue(all("TIMEZONE_UNKNOWN" in f for f in leg.timezone_flags))
        self.assertIsNone(leg.extracted_valid_from)
        self.assertIsNone(leg.estimated_departure)
        self.assertIsNone(leg.estimated_arrival)

    def test_alert_e_diversion_with_at_time_and_eta(self) -> None:
        txt = (
            "URGENT: Flight 6E 2045 diverted to HYD at 10:20 IST due to Bengaluru runway closure, "
            "new ETA 10:55 IST."
        )
        res = self.det.ingest_ticket_text(
            txt, recorded_at="2026-12-26T10:35:00+05:30", reference_date="2026-12-26"
        )
        self.assertEqual(res["document_type"], "flight_update")

        # Must record diverted_to Airport:HYD AND close old arrives_at=BLR / open arrives_at=HYD at 04:50Z
        div = self.store.query_as_of_reality(
            "2026-12-26T10:25:00+05:30", "Flight:6E2045-2026-12-26", "diverted_to"
        )
        self.assertEqual(div[0].object_id, "Airport:HYD")
        self.assertEqual(div[0].valid_from, "2026-12-26T04:50:00Z")

        arr_ap_history = self.store.query_timeline(
            "Flight:6E2045-2026-12-26", "arrives_at", include_superseded=True
        )
        self.assertEqual(len(arr_ap_history), 3)

        arr_before = self.store.query_as_known_at(
            "2026-12-26T10:00:00+05:30",
            "2026-12-26T10:35:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at",
        )
        self.assertEqual([e.object_id for e in arr_before], ["Airport:BLR"])

        arr_after = self.store.query_as_known_at(
            "2026-12-26T10:25:00+05:30",
            "2026-12-26T10:35:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at",
        )
        self.assertEqual([e.object_id for e in arr_after], ["Airport:HYD"])

        # Zero connects_to rows stored anywhere
        conn_stored = self.store._conn.execute(
            "SELECT COUNT(*) FROM temporal_edges WHERE predicate = 'connects_to'"
        ).fetchone()[0]
        self.assertEqual(conn_stored, 0)

        # Derived connection as of 10:00 IST (known at 10:35 IST) -> valid BLR 85.0m
        analytics = TemporalFlightAnalytics(self.store)
        c_1000 = analytics.connection_risks(
            valid_at="2026-12-26T10:00:00+05:30",
            known_at="2026-12-26T10:35:00+05:30",
        )
        self.assertEqual(c_1000[0]["risk_level"], "MODERATE")
        self.assertEqual(c_1000[0]["hub"], "BLR")
        self.assertEqual(c_1000[0]["layover_minutes"], 85.0)
        self.assertIsNone(c_1000[0]["reason"])

        # Derived connection as of 10:25 IST (known at 10:35 IST) -> BROKEN, layover_minutes=None!
        c_1025 = analytics.connection_risks(
            valid_at="2026-12-26T10:25:00+05:30",
            known_at="2026-12-26T10:35:00+05:30",
        )
        self.assertEqual(c_1025[0]["risk_level"], "BROKEN")
        self.assertIsNone(c_1025[0]["layover_minutes"])
        self.assertIn("HYD", c_1025[0]["reason"])
        self.assertIn("BLR", c_1025[0]["reason"])

        origins = self.store.query_current("Flight:6E2045-2026-12-26", "departs_from")
        self.assertEqual([o.object_id for o in origins], ["Airport:DEL"])

        arr = self.store.query_current("Flight:6E2045-2026-12-26", "estimated_arrival")
        self.assertEqual(arr[0].value_text, "2026-12-26T05:25:00Z")


if __name__ == "__main__":
    unittest.main()
