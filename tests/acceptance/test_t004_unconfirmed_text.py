"""Failing acceptance tests for T-004: Mark text-parsed facts as unconfirmed.

Run with:
    python -m unittest discover -s tests/acceptance -p "test_t004*.py" -v
"""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.models import TelemetryPoint
from flight_tkg.queries.analytics import TemporalFlightAnalytics


class TestT004UnconfirmedTextAcceptance(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.analytics = TemporalFlightAnalytics(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_text_parsed_facts_are_marked_unconfirmed(self) -> None:
        self.det.ingest_ticket_text(
            "Booking Ref: K8P4MZ\nFlight 6E 2045 | 26 Dec 2026\nDEL -> BLR 07:15 IST -> 10:05 IST Gate A4",
            recorded_at="2026-12-25T20:00:00+05:30",
            reference_date="2026-12-25",
        )
        gate_edges = self.store.query_current("Flight:6E2045-2026-12-26", "departs_from_gate")
        self.assertEqual(len(gate_edges), 1)
        self.assertLess(gate_edges[0].confidence, 1.0, "Free-text facts must have confidence < 1.0")
        self.assertIs(
            gate_edges[0].metadata.get("confirmed"),
            False,
            "Free-text facts must set metadata['confirmed'] = False",
        )
        self.assertEqual(gate_edges[0].metadata.get("extraction_method"), "text_parser")

    def test_adsb_confirmation_upgrades_unconfirmed_text_fact(self) -> None:
        self.det.ingest_ticket_text(
            "Booking Ref: K8P4MZ\nFlight 6E 2045 | 26 Dec 2026\nDEL -> BLR 07:15 IST -> 10:05 IST",
            recorded_at="2026-12-25T20:00:00+05:30",
            reference_date="2026-12-25",
        )
        # Unconfirmed text SMS claims Airborne at 07:20 IST (01:50Z)
        self.det.ingest_ticket_text(
            "Ops update - 6E 2045 actually departed at 07:20 IST.",
            recorded_at="2026-12-26T07:22:00+05:30",
            reference_date="2026-12-26",
        )
        before_adsb = self.store.query_current("Flight:6E2045-2026-12-26", "has_status")
        self.assertEqual(before_adsb[0].value_text, "Airborne")
        self.assertIs(before_adsb[0].metadata.get("confirmed"), False)

        # Authoritative ADS-B transponder confirms ground -> airborne at 07:25 IST (01:55Z)
        self.det.ingest_telemetry(
            TelemetryPoint("800111", "IGO2045", None, 28.55, 77.10, 230, 5, 270, True, "2026-12-26T01:50:00Z")
        )
        self.det.ingest_telemetry(
            TelemetryPoint("800111", "IGO2045", None, 28.54, 77.01, 900, 120, 260, False, "2026-12-26T01:55:00Z")
        )

        after_adsb = self.store.query_current("Flight:6E2045-2026-12-26", "has_status")
        self.assertEqual(after_adsb[0].value_text, "Airborne")
        self.assertEqual(after_adsb[0].confidence, 1.0)
        self.assertIs(
            after_adsb[0].metadata.get("confirmed"),
            True,
            "Authoritative ADS-B must upgrade unconfirmed text fact to confirmed=True",
        )

        # Analytics dossier exposes confirmed flag
        dossier = self.analytics.flight_dossier("Flight:6E2045-2026-12-26")
        status_hist = dossier["history_by_predicate"]["has_status"]
        self.assertIn("confirmed", status_hist[-1])
        self.assertTrue(status_hist[-1]["confirmed"])


if __name__ == "__main__":
    unittest.main()
