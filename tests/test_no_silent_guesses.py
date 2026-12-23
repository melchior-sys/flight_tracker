"""T-003 regression tests: missing or unclear input is reported, never filled in with a guess."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone
from typing import Any

from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.ticket_parser import parse_ticket_text
from flight_tkg.models import INFINITY_TS, FlightSnapshot, normalize_ts, parse_ts
from flight_tkg.queries.analytics import TemporalFlightAnalytics

DEC_26 = "Flight:6E2045-2026-12-26"
DEC_28 = "Flight:6E2045-2026-12-28"
DEC_30 = "Flight:6E2045-2026-12-30"


class _GraphTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        self.det = StateChangeDetector(self.store)

    def tearDown(self) -> None:
        self.store.close()

    def ingest(self, text: str, at: str = "2026-12-26T06:05:00+05:30", **kwargs: Any) -> dict[str, Any]:
        return self.det.ingest_ticket_text(text, recorded_at=at, reference_date=at[:10], **kwargs)

    def book(self, *days: int) -> None:
        for day in days:
            self.ingest(
                f"Booking Ref: AAAA{day}\nFlight 6E 2045 | {day} Dec 2026\n"
                "DEL -> BLR 07:15 IST -> 10:05 IST",
                at="2026-12-20T10:00:00+05:30",
            )

    def gate(self, flight_id: str) -> list[str | None]:
        return [e.object_id for e in self.store.query_current(flight_id, "departs_from_gate")]

    def rows(self) -> dict[str, int]:
        stats = self.store.get_stats()
        return {k: stats[k] for k in ("entities", "temporal_edges", "watchlist")}

    def check_warnings(self, res: dict[str, Any], *codes: str) -> None:
        self.assertEqual([w.split(":")[0] for w in res["warnings"]], list(codes))


class TestTimestampsNeedATimezone(_GraphTestCase):
    def test_only_times_with_a_timezone_are_accepted(self) -> None:
        ist = timezone(timedelta(hours=5, minutes=30))
        for given in (
            "2026-12-26T00:40:00Z",
            "2026-12-26T06:10:00+05:30",
            datetime(2026, 12, 26, 6, 10, tzinfo=ist),
        ):
            self.assertEqual(normalize_ts(given), "2026-12-26T00:40:00Z")
        self.assertEqual(normalize_ts("infinity"), INFINITY_TS)

        for naive in ("2026-12-26T06:10:00", "2026-12-26 06:10", "2026-12-26", datetime(2026, 12, 26)):
            with self.assertRaisesRegex(ValueError, "no timezone"):
                normalize_ts(naive)
        with self.assertRaisesRegex(ValueError, "no timezone"):
            parse_ts("2026-12-26T06:10:00")

    def test_a_rejected_time_leaves_nothing_half_saved(self) -> None:
        naive = "2026-12-26T06:10:00"
        with self.assertRaises(ValueError):
            self.det.ingest_snapshot(
                FlightSnapshot(
                    "6E2045", "2026-12-26", origin="DEL", status="Boarding",
                    actual_departure=naive, recorded_at="2026-12-26T06:10:00Z",
                )
            )
        with self.assertRaises(ValueError):
            self.ingest("Flight 6E 2045 new gate B12.", at=naive)
        with self.assertRaises(ValueError):
            self.ingest("Flight 6E 2045 new gate B12.", valid_from=naive)
        self.assertEqual(self.rows(), {"entities": 0, "temporal_edges": 0, "watchlist": 0})
        self.assertEqual(self.store.list_episodes(), [])


class TestStatusIsOnlyWhatTheTextSays(_GraphTestCase):
    def test_status_words(self) -> None:
        ticket = "Booking Ref: K8P4MZ\nFlight 6E 2045 | 26 Dec 2026 | DEL -> BLR\n{}"
        for line, expected in (
            ("Status: Scheduled", "Scheduled"),
            ("Status is scheduled", "Scheduled"),
            ("Status: Confirmed", "Scheduled"),
            ("Running on time", "Scheduled"),
            ("Rescheduled to 09:00 IST", "Delayed"),
            ("Scheduled departure 07:15 IST", None),
            ("Seat 14A", None),
        ):
            with self.subTest(line=line):
                self.assertEqual(parse_ticket_text(ticket.format(line)).legs[0].status, expected)

    def test_summary_reports_no_status_instead_of_scheduled(self) -> None:
        self.book(26)
        summary = TemporalFlightAnalytics(self.store).list_flights_summary()
        self.assertEqual([f["status"] for f in summary], [None])


class TestUnknownAirport(_GraphTestCase):
    def test_places_are_skipped_and_reported_while_other_facts_are_saved(self) -> None:
        res = self.det.ingest_snapshot(
            FlightSnapshot(
                "6E9001", "2026-12-26", status="Boarding", seat="14A",
                departure_terminal="T1", departure_gate="A4",
                arrival_terminal="T2", arrival_gate="22",
                recorded_at="2026-12-26T00:00:00Z",
            )
        )
        self.check_warnings(res, *["AIRPORT_UNKNOWN"] * 4)
        facts = {e.predicate for e in self.store.query_current("Flight:6E9001-2026-12-26")}
        self.assertEqual(facts, {"has_status", "has_seat"})
        self.assertEqual({e.entity_type for e in self.store.list_entities()}, {"Flight"})

    def test_only_the_unknown_side_is_skipped(self) -> None:
        res = self.det.ingest_snapshot(
            FlightSnapshot(
                "6E9001", "2026-12-26", origin="DEL", departure_gate="A4", arrival_gate="22",
                recorded_at="2026-12-26T00:00:00Z",
            )
        )
        self.check_warnings(res, "AIRPORT_UNKNOWN")
        self.assertIn("Gate 22", res["warnings"][0])
        self.assertEqual(self.gate("Flight:6E9001-2026-12-26"), ["Gate:DEL-A4"])


class TestUnresolvedEffectiveTime(_GraphTestCase):
    TEXT = "Flight XX 999 delayed 30 mins starting 13:00."

    def test_only_the_alert_and_its_warnings_are_kept(self) -> None:
        res = self.ingest(self.TEXT)
        self.check_warnings(res, "TIMEZONE_UNKNOWN", "VALID_FROM_UNRESOLVED")
        self.assertEqual(res["flights"], [])
        self.assertEqual(self.rows(), {"entities": 0, "temporal_edges": 0, "watchlist": 0})
        (episode,) = self.store.list_episodes()
        self.assertEqual(episode.raw_text, self.TEXT)
        self.assertEqual(episode.metadata["warnings"], res["warnings"])

    def test_other_flights_in_the_same_alert_are_still_saved(self) -> None:
        self.book(26)
        res = self.ingest(f"{self.TEXT}\nFlight 6E 2045 new gate B12, true from 06:00 IST.")
        self.assertEqual([f["flight_id"] for f in res["flights"]], [DEC_26])
        self.assertEqual(self.gate(DEC_26), ["Gate:DEL-B12"])

    def test_a_time_given_by_the_caller_settles_it(self) -> None:
        res = self.ingest(self.TEXT, valid_from="2026-12-26T13:00:00+05:30")
        self.check_warnings(res, "TIMEZONE_UNKNOWN")
        (status,) = self.store.query_current("Flight:XX999-2026-12-26", "has_status")
        self.assertEqual(status.valid_from, "2026-12-26T07:30:00Z")

    def test_no_stated_time_still_means_when_the_alert_was_recorded(self) -> None:
        self.book(26)
        res = self.ingest("Update: Flight 6E 2045 new gate B12.")
        self.check_warnings(res)
        (gate,) = self.store.query_current(DEC_26, "departs_from_gate")
        self.assertEqual(gate.valid_from, "2026-12-26T00:35:00Z")


class TestDiversionTime(_GraphTestCase):
    def test_terminal_or_gate_before_the_time_does_not_hide_it(self) -> None:
        self.book(26)
        for place in ("", " Terminal 2", " T2", ", Terminal 2,", " Terminal 2 Gate 14"):
            with self.subTest(place=place):
                text = f"URGENT: Flight 6E 2045 on 26 Dec 2026 diverted to HYD{place} at 10:20 IST, new ETA 10:55 IST."
                (leg,) = parse_ticket_text(text).legs
                self.assertEqual(leg.extracted_valid_from, "2026-12-26T04:50:00Z")
                self.assertEqual(leg.estimated_arrival, "2026-12-26T05:25:00Z")
                self.assertIsNone(leg.estimated_departure)

        self.ingest(
            "URGENT: Flight 6E 2045 diverted to HYD Terminal 2 at 10:20 IST.",
            at="2026-12-26T10:35:00+05:30",
        )
        (terminal,) = self.store.query_current(DEC_26, "arrives_at_terminal")
        self.assertEqual(terminal.object_id, "Terminal:HYD-T2")
        self.assertEqual(terminal.valid_from, "2026-12-26T04:50:00Z")

    def test_another_time_in_the_sentence_is_not_the_diversion_time(self) -> None:
        text = "URGENT: Flight 6E 2045 on 26 Dec 2026 diverted to HYD due to fog, landing at 10:55 IST."
        self.assertIsNone(parse_ticket_text(text).legs[0].extracted_valid_from)


class TestFlightDate(_GraphTestCase):
    def test_undated_update_changes_none_of_several_tracked_dates(self) -> None:
        self.book(26, 30)
        before = self.rows()
        res = self.ingest("Flight 6E 2045 assigned gate B12, true from 06:00.")
        self.check_warnings(res, "AMBIGUOUS_FLIGHT_DATE")
        self.assertIn("2026-12-26, 2026-12-30", res["warnings"][0])
        self.assertEqual(res["flights"], [])
        self.assertEqual(self.rows(), before)

    def test_undated_update_uses_the_only_tracked_date(self) -> None:
        self.book(30)
        self.check_warnings(self.ingest("Flight 6E 2045 assigned gate B12, true from 06:00."))
        self.assertEqual(self.gate(DEC_30), ["Gate:DEL-B12"])

    def test_dated_update_goes_to_that_date_wherever_the_date_is_written(self) -> None:
        for text in (
            "Update: Flight 6E 2045 on 30 Dec 2026 new gate B12. New departure 08:00 IST.",
            "Update: On 30 Dec 2026 flight 6E 2045 has a new gate B12. New departure 08:00 IST.",
        ):
            with self.subTest(text=text):
                self.store._conn.executescript(
                    "DELETE FROM temporal_edges; DELETE FROM watchlist; DELETE FROM entities;"
                )
                self.book(26, 30)
                self.check_warnings(self.ingest(text))
                self.assertEqual((self.gate(DEC_26), self.gate(DEC_30)), ([], ["Gate:DEL-B12"]))
                self.assertEqual(self.store.query_current(DEC_26, "estimated_departure"), [])
                (dep,) = self.store.query_current(DEC_30, "estimated_departure")
                self.assertEqual(dep.value_text, "2026-12-30T02:30:00Z")

    def test_update_for_an_untracked_date_leaves_the_tracked_flight_alone(self) -> None:
        self.book(26)
        res = self.ingest("Update: Flight 6E 2045 on 28 Dec 2026 is cancelled.")
        self.assertEqual([f["flight_id"] for f in res["flights"]], [DEC_28])
        self.assertEqual(self.store.query_current(DEC_26, "has_status"), [])

    def test_the_date_an_alert_was_sent_is_not_the_flight_date(self) -> None:
        self.book(26)
        res = self.ingest("Alert 25 Dec 2026: Flight 6E 2045 new gate B12.")
        self.assertEqual([f["flight_id"] for f in res["flights"]], [DEC_26])

        res = self.ingest("Alert 25 Dec 2026: Flight 6E 2045 on 28 Dec 2026 new gate B12.")
        self.assertEqual([f["flight_id"] for f in res["flights"]], [DEC_28])

    def test_text_naming_two_tracked_dates_is_ambiguous(self) -> None:
        self.book(26, 30)
        res = self.ingest("Update: Flight 6E 2045 moved from 26 Dec 2026 to 30 Dec 2026, new gate B12.")
        self.check_warnings(res, "AMBIGUOUS_FLIGHT_DATE")
        self.assertEqual((self.gate(DEC_26), self.gate(DEC_30)), ([], []))

    def test_ticket_without_a_route_keeps_its_own_date(self) -> None:
        self.book(26)
        res = self.ingest("Booking Ref: BBBB30\nFlight 6E 2045 | 30 Dec 2026 | Seat 14A")
        self.assertEqual([f["flight_id"] for f in res["flights"]], [DEC_30])
        self.assertEqual(self.store.query_current(DEC_26, "has_seat"), [])

    def test_other_flights_in_an_ambiguous_alert_are_still_saved(self) -> None:
        self.book(26, 30)
        res = self.ingest(
            "Update: Flight 6E 2045 new gate B12.\nFlight AI 509 on 26 Dec 2026 is cancelled."
        )
        self.check_warnings(res, "AMBIGUOUS_FLIGHT_DATE")
        self.assertEqual([f["flight_id"] for f in res["flights"]], ["Flight:AI509-2026-12-26"])


if __name__ == "__main__":
    unittest.main()
