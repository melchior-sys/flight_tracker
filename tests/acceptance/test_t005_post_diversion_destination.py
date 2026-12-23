"""Failing acceptance test for T-005: Post-diversion updates must not revert arrives_at to BLR.

Run with:
    python -m unittest discover -s tests/acceptance -p "test_t005*.py" -v
"""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.queries.analytics import TemporalFlightAnalytics

EVENT_1 = """Booking Ref: K8P4MZ
Passenger: Boss
Flight 6E 2045 | 26 Dec 2026
New Delhi (DEL) -> Bengaluru (BLR)
Departs 07:15 IST Terminal 1 | Arrives 10:05 IST Terminal 1
Flight AI 509 | 26 Dec 2026
Bengaluru (BLR) -> Singapore (SIN)
Departs 11:30 IST Terminal 2 | Arrives 18:45 SGT Terminal 2"""


class TestT005PostDiversionDestinationAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.analytics = TemporalFlightAnalytics(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_follow_up_eta_after_diversion_keeps_hyd_and_hyd_terminal(self) -> None:
        self.det.ingest_ticket_text(
            EVENT_1, recorded_at="2026-12-25T20:00:00+05:30", reference_date="2026-12-25"
        )
        self.det.ingest_ticket_text(
            "URGENT: Flight 6E 2045 diverted to HYD at 10:20 IST, Terminal 2, new ETA 10:55 IST.",
            recorded_at="2026-12-26T10:35:00+05:30",
            reference_date="2026-12-26",
        )
        # Routine follow-up ETA update omitting destination airport
        self.det.ingest_ticket_text(
            "Ops update - Flight 6E 2045 new ETA 11:20 IST, true from 10:40 IST.",
            recorded_at="2026-12-26T10:45:00+05:30",
            reference_date="2026-12-26",
        )

        arr_ap = self.store.query_as_known_at(
            "2026-12-26T10:45:00+05:30",
            "2026-12-26T10:45:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at",
        )
        self.assertEqual(
            [e.object_id for e in arr_ap],
            ["Airport:HYD"],
            "Routine ETA update after diversion must NOT revert arrives_at back to BLR",
        )

        arr_term = self.store.query_as_known_at(
            "2026-12-26T10:45:00+05:30",
            "2026-12-26T10:45:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at_terminal",
        )
        self.assertEqual(
            [e.object_id for e in arr_term],
            ["Terminal:HYD-T2"],
            "HYD arrival terminal must remain open after a routine ETA update",
        )

        risks = self.analytics.connection_risks(
            valid_at="2026-12-26T10:45:00+05:30",
            known_at="2026-12-26T10:45:00+05:30",
        )
        self.assertEqual(risks[0]["risk_level"], "BROKEN")
        self.assertIsNone(risks[0]["layover_minutes"])


if __name__ == "__main__":
    unittest.main()
