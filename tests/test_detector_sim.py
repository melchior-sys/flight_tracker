"""End-to-end tests for demo simulation, causal chains, connection risks, and ADS-B transitions."""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.live_adsb import compute_adaptive_schedule_interval
from flight_tkg.ingest.simulator import seed_demo_scenario
from flight_tkg.models import TelemetryPoint
from flight_tkg.queries.analytics import TemporalFlightAnalytics


class TestDetectorAndSimulation(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.analytics = TemporalFlightAnalytics(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def test_demo_scenario_full_bitemporal_lifecycle(self) -> None:
        seed_demo_scenario(self.store)

        # 1. During initial 60m delay (06:45Z), connection at DXB drops to CRITICAL (45m? Wait: 13:30Z -> 14:15Z = 45m -> TIGHT, or check exact!)
        risk_during_delay = self.analytics.connection_risks(valid_at="2026-12-24T06:45:00Z")
        self.assertEqual(len(risk_during_delay), 1)
        self.assertEqual(risk_during_delay[0]["hub"], "DXB")
        self.assertEqual(risk_during_delay[0]["layover_minutes"], 45.0)
        self.assertEqual(risk_during_delay[0]["risk_level"], "TIGHT")

        # 2. After tail swap & retroactive ATC update, current connection buffer improves to 93 min (MODERATE)
        risk_now = self.analytics.connection_risks()
        self.assertGreater(risk_now[0]["layover_minutes"], 80.0)
        self.assertEqual(risk_now[0]["risk_level"], "MODERATE")

        # 3. Bi-temporal audit proof at 08:52Z: believed Boarding at 09:10Z vs Airborne after 10:15Z ATC audit
        audit = self.analytics.audit_belief_diff(
            flight_id="Flight:AI995-2026-12-24",
            valid_at="2026-12-24T08:52:00Z",
            known_before="2026-12-24T09:10:00Z",
            known_after="2026-12-24T10:30:00Z",
        )
        status_diff = [d for d in audit["differences"] if d["predicate"] == "has_status"]
        self.assertEqual(len(status_diff), 1)
        self.assertEqual(status_diff[0]["believed_at_before"], "Boarding")
        self.assertEqual(status_diff[0]["believed_at_after"], "Airborne")

        # 4. Causal inbound aircraft chain links AI866 via shared tail VT-ALN
        dossier = self.analytics.flight_dossier("Flight:AI995-2026-12-24")
        related_ids = [c["related_flight_id"] for c in dossier["causal_aircraft_chain"]]
        self.assertIn("Flight:AI866-2026-12-24", related_ids)

    def test_adsb_ground_to_airborne_transition(self) -> None:
        detector = StateChangeDetector(self.store)
        detector.ingest_ticket_text(
            "PNR: ABC123\nFlight 6E 2045 | 25 Dec 2026 | DEL -> BOM | 08:00 IST -> 10:15 IST",
            recorded_at="2026-12-25T01:00:00Z",
        )
        r1 = detector.ingest_telemetry(
            TelemetryPoint("800111", "IGO2045", None, 28.55, 77.10, 230, 5, 270, True, "2026-12-25T02:30:00Z")
        )
        self.assertIsNone(r1["emitted_status"])
        r2 = detector.ingest_telemetry(
            TelemetryPoint("800111", "IGO2045", None, 28.54, 77.01, 900, 120, 260, False, "2026-12-25T02:35:00Z")
        )
        self.assertEqual(r2["emitted_status"], "Airborne")
        cur = self.store.query_current("Flight:6E2045-2026-12-25", "has_status")
        self.assertEqual(cur[0].value_text, "Airborne")

    def test_adaptive_schedule_interval(self) -> None:
        self.assertIsNone(compute_adaptive_schedule_interval("2026-12-25T10:00:00Z", status="Landed"))
        self.assertEqual(
            compute_adaptive_schedule_interval("2026-12-27T10:00:00Z", now_utc="2026-12-25T00:00:00Z"),
            6 * 3600,
        )
        self.assertEqual(
            compute_adaptive_schedule_interval("2026-12-25T01:00:00Z", now_utc="2026-12-25T00:00:00Z"),
            10 * 60,
        )


if __name__ == "__main__":
    unittest.main()
