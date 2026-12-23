"""Tests for BiTemporalGraphStore semantics."""

from __future__ import annotations

import unittest

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.models import INFINITY_TS, TelemetryPoint


class TestBiTemporalGraphStore(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.store.upsert_entity("Flight:AI101-2026-12-24", "Flight", "AI101")
        self.store.upsert_entity("Gate:DEL-A1", "Gate", "DEL A1")
        self.store.upsert_entity("Gate:DEL-B9", "Gate", "DEL B9")

    def tearDown(self) -> None:
        self.store.close()

    def test_exclusive_progression_preserves_history(self) -> None:
        ep1 = self.store.record_episode("ops", "Assigned A1", recorded_at="2026-12-24T06:00:00Z")
        ep2 = self.store.record_episode("ops", "Moved to B9", recorded_at="2026-12-24T08:00:00Z")

        r1 = self.store.assert_fact(
            "Flight:AI101-2026-12-24",
            "departs_from_gate",
            ep1.id,
            object_id="Gate:DEL-A1",
            valid_from="2026-12-24T06:00:00Z",
            recorded_at="2026-12-24T06:00:00Z",
        )
        self.assertTrue(r1["changed"])

        # Re-asserting identical fact is idempotent
        r_dup = self.store.assert_fact(
            "Flight:AI101-2026-12-24",
            "departs_from_gate",
            ep1.id,
            object_id="Gate:DEL-A1",
            valid_from="2026-12-24T06:30:00Z",
            recorded_at="2026-12-24T06:30:00Z",
        )
        self.assertFalse(r_dup["changed"])

        # Gate swap at 08:00Z closes A1 at 08:00Z and opens B9
        r2 = self.store.assert_fact(
            "Flight:AI101-2026-12-24",
            "departs_from_gate",
            ep2.id,
            object_id="Gate:DEL-B9",
            valid_from="2026-12-24T08:00:00Z",
            recorded_at="2026-12-24T08:00:00Z",
        )
        self.assertTrue(r2["changed"])
        self.assertEqual(len(r2["superseded_edges"]), 1)

        # Current truth is B9
        cur = self.store.query_current("Flight:AI101-2026-12-24", "departs_from_gate")
        self.assertEqual([e.object_id for e in cur], ["Gate:DEL-B9"])

        # Reality at 07:00Z was A1
        at_7 = self.store.query_as_of_reality("2026-12-24T07:00:00Z", "Flight:AI101-2026-12-24", "departs_from_gate")
        self.assertEqual([e.object_id for e in at_7], ["Gate:DEL-A1"])

    def test_retroactive_correction_and_bitemporal_audit(self) -> None:
        ep1 = self.store.record_episode("ops", "Boarding", recorded_at="2026-12-24T08:00:00Z")
        ep2 = self.store.record_episode("ops", "Airborne at 09:00", recorded_at="2026-12-24T09:05:00Z")
        ep3 = self.store.record_episode("atc", "Correction: actually airborne at 08:48", recorded_at="2026-12-24T10:15:00Z")

        self.store.assert_fact(
            "Flight:AI101-2026-12-24", "has_status", ep1.id,
            value_text="Boarding", valid_from="2026-12-24T08:00:00Z", recorded_at="2026-12-24T08:00:00Z"
        )
        self.store.assert_fact(
            "Flight:AI101-2026-12-24", "has_status", ep2.id,
            value_text="Airborne", valid_from="2026-12-24T09:00:00Z", recorded_at="2026-12-24T09:05:00Z"
        )
        self.store.assert_fact(
            "Flight:AI101-2026-12-24", "has_status", ep3.id,
            value_text="Airborne", valid_from="2026-12-24T08:48:00Z", recorded_at="2026-12-24T10:15:00Z"
        )

        # At 09:10Z, we BELIEVED the flight was still Boarding at 08:52Z
        believed_early = self.store.query_as_known_at(
            valid_at="2026-12-24T08:52:00Z",
            known_at="2026-12-24T09:10:00Z",
            subject_id="Flight:AI101-2026-12-24",
            predicate="has_status",
        )
        self.assertEqual([e.value_text for e in believed_early], ["Boarding"])

        # With latest knowledge (10:30Z), we know it was ALREADY Airborne at 08:52Z
        reality_now = self.store.query_as_of_reality(
            valid_at="2026-12-24T08:52:00Z",
            subject_id="Flight:AI101-2026-12-24",
            predicate="has_status",
        )
        self.assertEqual([e.value_text for e in reality_now], ["Airborne"])

    def test_close_fact_ends_belief_without_deleting_or_replacing(self) -> None:
        flight = "Flight:AI101-2026-12-24"
        ep1 = self.store.record_episode("ops", "Assigned A1", recorded_at="2026-12-24T06:00:00Z")
        ep2 = self.store.record_episode("ops", "A1 withdrawn", recorded_at="2026-12-24T08:10:00Z")
        original = self.store.assert_fact(
            flight, "departs_from_gate", ep1.id, object_id="Gate:DEL-A1",
            valid_from="2026-12-24T06:00:00Z", recorded_at="2026-12-24T06:00:00Z",
        )["edge"]

        self.assertTrue(
            self.store.close_fact(
                original, ep2.id,
                valid_to="2026-12-24T08:00:00Z", recorded_at="2026-12-24T08:10:00Z",
            )
        )

        rows = self.store.query_timeline(flight, "departs_from_gate", include_superseded=True)
        self.assertEqual(
            [(r.valid_from, r.valid_to, r.recorded_at, r.superseded_at) for r in rows],
            [
                ("2026-12-24T06:00:00Z", INFINITY_TS, "2026-12-24T06:00:00Z", "2026-12-24T08:10:00Z"),
                ("2026-12-24T06:00:00Z", "2026-12-24T08:00:00Z", "2026-12-24T08:10:00Z", INFINITY_TS),
            ],
        )
        self.assertEqual(rows[1].episode_id, ep1.id)
        self.assertEqual(rows[1].metadata["closed_by_episode"], ep2.id)

        # Closing a row that already ended, or is no longer believed, changes nothing
        for edge in (rows[0], rows[1]):
            self.assertFalse(
                self.store.close_fact(edge, ep2.id, valid_to="2026-12-24T08:00:00Z")
            )
        self.assertEqual(
            len(self.store.query_timeline(flight, "departs_from_gate", include_superseded=True)), 2
        )

    def test_telemetry_ttl_pruning(self) -> None:
        self.store.record_telemetry(
            TelemetryPoint("abc123", "AIC101", None, 28.5, 77.1, 10000, 230, 270, False, "2026-12-01T00:00:00Z")
        )
        self.store.record_telemetry(
            TelemetryPoint("abc123", "AIC101", None, 28.6, 77.2, 10000, 230, 270, False, "2026-12-23T00:00:00Z")
        )
        pruned = self.store.prune_telemetry(retention_days=14, now="2026-12-24T00:00:00Z")
        self.assertEqual(pruned, 1)
        self.assertEqual(len(self.store.get_telemetry_trail("abc123")), 1)


if __name__ == "__main__":
    unittest.main()
