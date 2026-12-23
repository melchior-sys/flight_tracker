"""Failing acceptance tests for T-003: Eliminate silent guesses.

Run with:
    python -m unittest discover -s tests/acceptance -p "test_t003*.py" -v
"""

from __future__ import annotations

import unittest
from datetime import datetime

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.models import normalize_ts

BOOKING_NO_STATUS = """Booking Ref: K8P4MZ
Passenger: Boss
Flight 6E 2045 | 26 Dec 2026
New Delhi (DEL) -> Bengaluru (BLR)
Departs 07:15 IST Terminal 1 | Arrives 10:05 IST Terminal 1"""


class TestT003SilentGuessesAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_normalize_ts_rejects_naive_timestamps(self) -> None:
        with self.assertRaises(ValueError):
            normalize_ts("2026-12-26T06:10:00")
        with self.assertRaises(ValueError):
            normalize_ts(datetime(2026, 12, 26, 6, 10, 0))

    def test_booking_without_status_does_not_fabricate_scheduled(self) -> None:
        self.det.ingest_ticket_text(
            BOOKING_NO_STATUS,
            recorded_at="2026-12-25T20:00:00+05:30",
            reference_date="2026-12-25",
        )
        status_edges = self.store.query_current("Flight:6E2045-2026-12-26", "has_status")
        self.assertEqual(
            status_edges,
            [],
            "Must not fabricate has_status='Scheduled' when input text never mentions a status",
        )

    def test_unknown_airport_never_mints_unk_gate_entity(self) -> None:
        res = self.det.ingest_ticket_text(
            "Flight 6E 9001 assigned gate A4, true from 05:30 IST.",
            recorded_at="2026-12-26T05:30:00+05:30",
            reference_date="2026-12-26",
        )
        unk_entities = [
            e.id for e in self.store.list_entities() if ":UNK-" in e.id
        ]
        self.assertEqual(unk_entities, [], "Must never silently mint Gate:UNK-* entities")
        self.assertTrue(
            any("AIRPORT_UNKNOWN" in w for w in res["warnings"]),
            "Must emit an AIRPORT_UNKNOWN warning when airport is missing",
        )

    def test_unresolved_valid_from_does_not_silently_use_recorded_at(self) -> None:
        res = self.det.ingest_ticket_text(
            "Flight XX 999 departing 14:20 arriving 16:40, delayed 30 mins starting 13:00.",
            recorded_at="2026-12-26T13:15:00+05:30",
            reference_date="2026-12-26",
        )
        self.assertTrue(
            any("VALID_FROM_UNRESOLVED" in w for w in res["warnings"]),
            "Must emit VALID_FROM_UNRESOLVED when explicit effective time lacks a timezone",
        )
        edges = self.store.query_current("Flight:XX999-2026-12-26")
        self.assertEqual(
            edges,
            [],
            "Must not silently commit edges using recorded_at when explicit valid_from failed TZ resolution",
        )

    def test_ambiguous_watchlist_dates_are_flagged_not_first_matched(self) -> None:
        self.det.ingest_ticket_text(
            "Booking Ref: A11111\nFlight 6E 2045 | 26 Dec 2026\nDEL -> BLR 07:15 IST -> 10:05 IST",
            recorded_at="2026-12-25T10:00:00+05:30",
            reference_date="2026-12-25",
        )
        self.det.ingest_ticket_text(
            "Booking Ref: B22222\nFlight 6E 2045 | 30 Dec 2026\nDEL -> BLR 07:15 IST -> 10:05 IST",
            recorded_at="2026-12-25T10:05:00+05:30",
            reference_date="2026-12-25",
        )
        res = self.det.ingest_ticket_text(
            "Flight 6E 2045 assigned gate B12, true from 06:00 IST.",
            recorded_at="2026-12-26T06:05:00+05:30",
            reference_date="2026-12-26",
        )
        self.assertTrue(
            any("AMBIGUOUS_FLIGHT_DATE" in w for w in res["warnings"]),
            "Must flag AMBIGUOUS_FLIGHT_DATE when multiple dates share the same flight number",
        )
        self.assertEqual(
            self.store.query_current("Flight:6E2045-2026-12-26", "departs_from_gate"), []
        )
        self.assertEqual(
            self.store.query_current("Flight:6E2045-2026-12-30", "departs_from_gate"), []
        )


if __name__ == "__main__":
    unittest.main()
