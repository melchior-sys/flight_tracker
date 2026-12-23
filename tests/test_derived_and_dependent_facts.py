"""T-002 regression tests: delays are derived, bookings add no estimates, diversions end old arrival places."""

from __future__ import annotations

import unittest
from typing import Any

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.simulator import seed_demo_scenario
from flight_tkg.models import FlightSnapshot
from flight_tkg.queries.analytics import TemporalFlightAnalytics

FLIGHT = "Flight:6E2045-2026-12-26"
TICKET = """Booking Ref: K8P4MZ
Passenger: Boss
Flight 6E 2045 | 26 Dec 2026
New Delhi (DEL) -> Bengaluru (BLR)
Departs 07:15 IST Terminal 1 | Arrives 10:05 IST Terminal 1"""


def ist(hhmm: str) -> str:
    return f"2026-12-26T{hhmm}:00+05:30"


class _GraphTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)
        self.analytics = TemporalFlightAnalytics(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def book(self) -> None:
        self.det.ingest_ticket_text(
            TICKET, recorded_at="2026-12-25T20:00:00+05:30", reference_date="2026-12-25"
        )

    def alert(self, text: str, at: str) -> dict[str, Any]:
        return self.det.ingest_ticket_text(
            text, recorded_at=ist(at), reference_date="2026-12-26"
        )

    def snapshot(self, at: str, valid_from: str | None = None, **facts: Any) -> dict[str, Any]:
        return self.det.ingest_snapshot(
            FlightSnapshot(
                flight_number="6E2045",
                flight_date="2026-12-26",
                origin="DEL",
                destination="BLR",
                valid_from=ist(valid_from or at),
                recorded_at=ist(at),
                **facts,
            )
        )

    def delay(self, valid_at: str | None = None, known_at: str | None = None) -> int | None:
        """Return the derived delay, checking that the summary and the dossier agree on it."""
        when = {
            "valid_at": ist(valid_at) if valid_at else None,
            "known_at": ist(known_at) if known_at else None,
        }
        summary = {f["flight_id"]: f for f in self.analytics.list_flights_summary(**when)}
        minutes = summary[FLIGHT]["delay_minutes"]
        self.assertEqual(self.analytics.flight_dossier(FLIGHT, **when)["delay_minutes"], minutes)
        return minutes

    def places(self, predicate: str, valid_at: str, known_at: str) -> list[str | None]:
        edges = self.store.query_as_known_at(ist(valid_at), ist(known_at), FLIGHT, predicate)
        return [e.object_id for e in edges]


class TestDerivedDelay(_GraphTestCase):
    def test_delay_follows_every_departure_change_and_stays_auditable(self) -> None:
        self.book()
        self.assertEqual(self.delay(), 0)
        self.alert(
            "Flight 6E 2045 delayed 70 mins, true from 06:10. New departure 08:25 IST.", "06:40"
        )
        self.assertEqual(self.delay(), 70)
        self.alert("IndiGo notice: 6E 2045 departure pushed back to 08:40 IST as of 06:50.", "07:05")
        self.assertEqual(self.delay(), 85)
        self.alert("Ops update - 6E 2045 actually departed at 08:45 IST.", "09:10")
        self.assertEqual(self.delay(), 90)

        # Earlier moments and earlier beliefs still give the delay that applied then
        self.assertEqual(self.delay("06:00", "09:10"), 0)
        self.assertEqual(self.delay("06:20", "06:39"), 0)
        self.assertEqual(self.delay("06:20", "06:40"), 70)
        self.assertEqual(self.delay("06:55", "07:05"), 85)
        self.assertEqual(self.delay("08:50", "09:00"), 85)
        self.assertEqual(self.delay("08:50", "09:10"), 90)

        self.assertEqual(
            self.store.query_timeline(FLIGHT, "delay_minutes", include_superseded=True), []
        )

    def test_corrected_schedule_changes_the_delay(self) -> None:
        self.book()
        self.snapshot("06:00", estimated_departure=ist("08:25"))
        self.assertEqual(self.delay(), 70)
        self.snapshot("06:30", scheduled_departure=ist("07:30"))
        self.assertEqual(self.delay(), 55)

    def test_early_departure_is_negative(self) -> None:
        self.book()
        self.snapshot("07:10", actual_departure=ist("07:08"))
        self.assertEqual(self.delay(), -7)

    def test_delay_is_unknown_without_a_scheduled_departure(self) -> None:
        self.snapshot("06:00", estimated_departure=ist("08:25"))
        self.assertIsNone(self.delay())

    def test_delay_without_a_new_time_is_unknown_not_zero(self) -> None:
        self.book()
        self.alert("Alert: Flight 6E 2045 delayed by 90 mins due to dense fog.", "06:00")
        self.assertIsNone(self.delay())
        # The airline's own number is still on record in the source episode
        self.assertIn("90 mins", self.store.list_episodes(limit=1)[0].raw_text)

        self.alert("Update: Flight 6E 2045 new departure 08:45 IST.", "06:30")
        self.assertEqual(self.delay(), 90)

    def test_demo_delays_match_the_demo_times_and_reach_the_causal_chain(self) -> None:
        seed_demo_scenario(self.store)
        ai995 = self.analytics.flight_dossier("Flight:AI995-2026-12-24")
        self.assertEqual(ai995["delay_minutes"], 18)  # 08:30Z scheduled, 08:48Z actual
        self.assertEqual(
            [(c["related_flight_id"], c["delay_minutes"]) for c in ai995["causal_aircraft_chain"]],
            [("Flight:AI866-2026-12-24", 75)],
        )
        stored = self.store._conn.execute(
            "SELECT COUNT(*) FROM temporal_edges WHERE predicate = 'delay_minutes'"
        ).fetchone()[0]
        self.assertEqual(stored, 0)


class TestDiversionEndsOldArrivalPlaces(_GraphTestCase):
    DIVERT = "URGENT: Flight 6E 2045 diverted to HYD at 10:20 IST, new ETA 10:55 IST."

    def test_terminal_and_gate_end_together_and_nothing_else_does(self) -> None:
        self.book()
        self.snapshot("09:00", arrival_gate="22", departure_gate="B12")
        rows_before = {e.id for e in self.store.query_timeline(FLIGHT, include_superseded=True)}
        res = self.alert(self.DIVERT, "10:35")

        for predicate, old in (
            ("arrives_at_terminal", "Terminal:BLR-T1"),
            ("arrives_at_gate", "Gate:BLR-22"),
        ):
            self.assertEqual(self.places(predicate, "10:00", "10:35"), [old])
            self.assertEqual(self.places(predicate, "10:19", "10:35"), [old])
            self.assertEqual(self.places(predicate, "10:20", "10:35"), [])
            self.assertEqual(self.places(predicate, "10:25", "10:34"), [old])  # audit

        # Departure side is untouched, every earlier row survives, and the change is reported
        self.assertEqual(self.places("departs_from_terminal", "10:25", "10:35"), ["Terminal:DEL-T1"])
        self.assertEqual(self.places("departs_from_gate", "10:25", "10:35"), ["Gate:DEL-B12"])
        rows_after = {e.id for e in self.store.query_timeline(FLIGHT, include_superseded=True)}
        self.assertLess(rows_before, rows_after)
        self.assertLessEqual(
            {"arrives_at", "arrives_at_terminal", "arrives_at_gate"},
            {s["predicate"] for s in res["flights"][0]["superseded"]},
        )

    def test_late_report_also_ends_places_assigned_after_the_diversion_time(self) -> None:
        self.book()
        self.snapshot("10:25", arrival_terminal="T2")  # BLR news that arrived before the diversion alert
        self.alert(self.DIVERT, "10:35")
        self.assertEqual(self.places("arrives_at_terminal", "10:19", "10:35"), ["Terminal:BLR-T1"])
        for valid_at in ("10:20", "10:25", "11:00"):
            self.assertEqual(self.places("arrives_at_terminal", valid_at, "10:35"), [])
        self.assertEqual(self.places("arrives_at_terminal", "10:30", "10:30"), ["Terminal:BLR-T2"])

    def test_corrected_diversion_time_moves_the_end_and_repeats_change_nothing(self) -> None:
        self.book()
        self.alert(self.DIVERT, "10:35")
        rows = len(self.store.query_timeline(FLIGHT, "arrives_at_terminal", include_superseded=True))
        self.alert(self.DIVERT, "10:40")
        self.assertEqual(
            len(self.store.query_timeline(FLIGHT, "arrives_at_terminal", include_superseded=True)),
            rows,
        )
        self.alert(self.DIVERT.replace("10:20", "10:05"), "10:45")
        self.assertEqual(self.places("arrives_at_terminal", "10:10", "10:45"), [])
        self.assertEqual(self.places("arrives_at_terminal", "10:10", "10:44"), ["Terminal:BLR-T1"])

    def test_same_airport_update_keeps_the_terminal_open(self) -> None:
        self.book()
        self.alert("Update: Flight 6E 2045 new ETA 10:30 IST.", "09:00")
        self.assertEqual(self.places("arrives_at_terminal", "10:00", "10:00"), ["Terminal:BLR-T1"])

    def test_places_named_for_the_diversion_airport_open_there(self) -> None:
        self.book()
        self.alert(
            "URGENT: Flight 6E 2045 diverted to HYD at 10:20 IST, new ETA 10:55 IST, "
            "arriving Terminal 2 Gate 14.",
            "10:35",
        )
        self.assertEqual(self.places("arrives_at_terminal", "10:25", "10:35"), ["Terminal:HYD-T2"])
        self.assertEqual(self.places("arrives_at_gate", "10:25", "10:35"), ["Gate:HYD-14"])
        self.assertEqual(self.places("departs_from_terminal", "10:25", "10:35"), ["Terminal:DEL-T1"])
        self.assertEqual(self.places("departs_from_gate", "10:25", "10:35"), [])

    def test_original_airport_terminal_is_not_moved_to_the_diversion_airport(self) -> None:
        self.book()
        self.alert(
            "URGENT: Flight 6E 2045 DEL Terminal 1 to BLR Terminal 1 diverted to HYD at 10:20 IST.",
            "10:35",
        )
        self.assertEqual(self.places("arrives_at", "10:25", "10:35"), ["Airport:HYD"])
        self.assertEqual(self.places("arrives_at_terminal", "10:25", "10:35"), [])
        self.assertEqual(self.places("departs_from_terminal", "10:25", "10:35"), ["Terminal:DEL-T1"])


if __name__ == "__main__":
    unittest.main()
