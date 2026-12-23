"""Regression test for the 3-event bi-temporal stress test (DEL -> BLR -> SIN).

valid_from is NEVER passed by hand — it must be extracted directly from the event text.
"""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.models import INFINITY_TS
from flight_tkg.queries.analytics import TemporalFlightAnalytics

EVENT_1 = """Booking Ref: K8P4MZ
Passenger: Boss
Flight 6E 2045 | 26 Dec 2026
New Delhi (DEL) -> Bengaluru (BLR)
Departs 07:15 IST Terminal 1 | Arrives 10:05 IST Terminal 1
Flight AI 509 | 26 Dec 2026
Bengaluru (BLR) -> Singapore (SIN)
Departs 11:30 IST Terminal 2 | Arrives 18:45 SGT Terminal 2"""

EVENT_2 = "Flight 6E 2045 assigned gate A4, true from 05:30."
EVENT_3 = (
    "Flight 6E 2045 moved to gate B12 and delayed 70 mins, both true from 06:10. "
    "New departure 08:25 IST, new arrival 11:15 IST."
)


class TestBossThreeEventScenario(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.analytics = TemporalFlightAnalytics(self.store)

        # No hand-passed valid_from on any event
        self.det.ingest_ticket_text(
            EVENT_1,
            recorded_at="2026-12-25T20:00:00+05:30",
            reference_date="2026-12-25",
        )
        self.det.ingest_ticket_text(
            EVENT_2,
            recorded_at="2026-12-26T05:30:00+05:30",
            reference_date="2026-12-26",
        )
        self.det.ingest_ticket_text(
            EVENT_3,
            recorded_at="2026-12-26T06:40:00+05:30",
            reference_date="2026-12-26",
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_gate_reality_vs_belief_at_0620_ist(self) -> None:
        real_gate = self.store.query_as_of_reality(
            valid_at="2026-12-26T06:20:00+05:30",
            subject_id="Flight:6E2045-2026-12-26",
            predicate="departs_from_gate",
        )
        self.assertEqual([e.object_id for e in real_gate], ["Gate:DEL-B12"])
        self.assertEqual(real_gate[0].valid_from, "2026-12-26T00:40:00Z")

        believed_gate = self.store.query_as_known_at(
            valid_at="2026-12-26T06:20:00+05:30",
            known_at="2026-12-26T06:20:00+05:30",
            subject_id="Flight:6E2045-2026-12-26",
            predicate="departs_from_gate",
        )
        self.assertEqual([e.object_id for e in believed_gate], ["Gate:DEL-A4"])

    def test_layover_before_and_after_event_3_using_as_of_times(self) -> None:
        # Before Event 3: as-of reality 06:20 IST, known at 06:39 IST
        before = self.analytics.connection_risks(
            valid_at="2026-12-26T06:20:00+05:30",
            known_at="2026-12-26T06:39:00+05:30",
        )
        self.assertEqual(before[0]["hub"], "BLR")
        self.assertEqual(before[0]["layover_minutes"], 85.0)
        self.assertEqual(before[0]["risk_level"], "MODERATE")

        # After Event 3: as-of reality 06:20 IST, known at 06:40 IST (not checking open-ended rows)
        after = self.analytics.connection_risks(
            valid_at="2026-12-26T06:20:00+05:30",
            known_at="2026-12-26T06:40:00+05:30",
        )
        self.assertEqual(after[0]["hub"], "BLR")
        self.assertEqual(after[0]["layover_minutes"], 15.0)
        self.assertEqual(after[0]["risk_level"], "CRITICAL")
        self.assertEqual(after[0]["outbound_flight"], "Flight:AI509-2026-12-26")

    def test_no_old_rows_deleted_or_overwritten(self) -> None:
        # Gate A4 -> B12: original belief + closed remnant + replacement
        gate_rows = self.store.query_timeline(
            "Flight:6E2045-2026-12-26", "departs_from_gate", include_superseded=True
        )
        self.assertEqual(len(gate_rows), 3)

        # Event 3 gives the first real estimate; the booked schedule stays open beside it
        for pred, value in (
            ("scheduled_departure", "2026-12-26T01:45:00Z"),
            ("scheduled_arrival", "2026-12-26T04:35:00Z"),
            ("estimated_departure", "2026-12-26T02:55:00Z"),
            ("estimated_arrival", "2026-12-26T05:45:00Z"),
        ):
            rows = self.store.query_timeline(
                "Flight:6E2045-2026-12-26", pred, include_superseded=True
            )
            self.assertEqual([r.value_text for r in rows], [value], msg=pred)
            self.assertEqual(rows[0].valid_to, INFINITY_TS, msg=pred)


if __name__ == "__main__":
    unittest.main()
