"""Failing acceptance tests for T-002: Eliminate stored conclusions & stale dependent rows.

Run with:
    python -m unittest discover -s tests/acceptance -p "test_t002*.py" -v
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

EVENT_3 = (
    "Flight 6E 2045 moved to gate B12 and delayed 70 mins, both true from 06:10. "
    "New departure 08:25 IST, new arrival 11:15 IST."
)
ALERT_A = (
    "IndiGo notice: 6E 2045 gate reassigned from B12 to C07 as of 06:50, "
    "departure pushed back to 08:40 IST (arrival 11:30 IST)."
)
ALERT_E = (
    "URGENT: Flight 6E 2045 diverted to HYD at 10:20 IST due to Bengaluru runway closure, "
    "new ETA 10:55 IST."
)


class TestT002StaleRowsAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.analytics = TemporalFlightAnalytics(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a(self) -> None:
        self.det.ingest_ticket_text(
            EVENT_1, recorded_at="2026-12-25T20:00:00+05:30", reference_date="2026-12-25"
        )
        self.det.ingest_ticket_text(
            EVENT_3, recorded_at="2026-12-26T06:40:00+05:30", reference_date="2026-12-26"
        )
        self.det.ingest_ticket_text(
            ALERT_A, recorded_at="2026-12-26T07:05:00+05:30", reference_date="2026-12-26"
        )

        # 1. Zero delay_minutes edges stored in temporal_edges
        stored_delays = self.store._conn.execute(
            "SELECT COUNT(*) FROM temporal_edges WHERE predicate = 'delay_minutes'"
        ).fetchone()[0]
        self.assertEqual(stored_delays, 0, "delay_minutes must be derived at query time, not stored")

        # 2. Queried as of 06:20 IST (known at 06:40 IST) -> 70 mins (08:25 - 07:15)
        f_at_e3 = {
            f["flight_id"]: f
            for f in self.analytics.list_flights_summary(
                valid_at="2026-12-26T06:20:00+05:30",
                known_at="2026-12-26T06:40:00+05:30",
            )
        }
        self.assertEqual(f_at_e3["Flight:6E2045-2026-12-26"]["delay_minutes"], 70)

        # 3. Queried as of 06:55 IST (known at 07:05 IST) -> 85 mins (08:40 - 07:15), NOT stale 70!
        f_at_a = {
            f["flight_id"]: f
            for f in self.analytics.list_flights_summary(
                valid_at="2026-12-26T06:55:00+05:30",
                known_at="2026-12-26T07:05:00+05:30",
            )
        }
        self.assertEqual(f_at_a["Flight:6E2045-2026-12-26"]["delay_minutes"], 85)

    def test_booking_does_not_fabricate_estimated_times(self) -> None:
        self.det.ingest_ticket_text(
            EVENT_1, recorded_at="2026-12-25T20:00:00+05:30", reference_date="2026-12-25"
        )
        est_count = self.store._conn.execute(
            "SELECT COUNT(*) FROM temporal_edges WHERE predicate IN ('estimated_departure', 'estimated_arrival')"
        ).fetchone()[0]
        self.assertEqual(
            est_count,
            0,
            "Initial booking with only scheduled times must not fabricate estimated_* rows",
        )

        # Layover query must still work cleanly using scheduled times (85.0 mins at BLR)
        risks = self.analytics.connection_risks(
            valid_at="2026-12-26T06:00:00+05:30",
            known_at="2026-12-26T06:00:00+05:30",
        )
        self.assertEqual(risks[0]["layover_minutes"], 85.0)
        self.assertEqual(risks[0]["hub"], "BLR")

    def test_diversion_closes_old_arrival_terminal_bitemporally(self) -> None:
        self.det.ingest_ticket_text(
            EVENT_1, recorded_at="2026-12-25T20:00:00+05:30", reference_date="2026-12-25"
        )
        self.det.ingest_ticket_text(
            ALERT_E, recorded_at="2026-12-26T10:35:00+05:30", reference_date="2026-12-26"
        )

        # Before diversion (10:00 IST, known 10:35 IST): Terminal:BLR-T1 still valid
        t_before = self.store.query_as_known_at(
            "2026-12-26T10:00:00+05:30",
            "2026-12-26T10:35:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at_terminal",
        )
        self.assertEqual([e.object_id for e in t_before], ["Terminal:BLR-T1"])

        # After diversion (10:25 IST, known 10:35 IST): Terminal:BLR-T1 must be CLOSED!
        t_after = self.store.query_as_known_at(
            "2026-12-26T10:25:00+05:30",
            "2026-12-26T10:35:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at_terminal",
        )
        self.assertEqual(
            t_after,
            [],
            "Old BLR arrival terminal must be closed as of diversion time 10:20 IST",
        )

        # Audit proof: original belief row is preserved (not deleted), so at 10:25 IST known at 10:30 IST it was still BLR-T1
        t_audit = self.store.query_as_known_at(
            "2026-12-26T10:25:00+05:30",
            "2026-12-26T10:30:00+05:30",
            "Flight:6E2045-2026-12-26",
            "arrives_at_terminal",
        )
        self.assertEqual([e.object_id for e in t_audit], ["Terminal:BLR-T1"])


if __name__ == "__main__":
    unittest.main()
