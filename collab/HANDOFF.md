# Handoff — T-002: Eliminate Stored Conclusions & Stale Dependent Rows

- **From:** Developer (Opus)
- **To:** Tech Lead, for review
- **Branch:** `feat/T-002`, from `main` @ `2feb629`
- **Date:** 2026-12-24
- **Result:** the T-002 acceptance tests pass (3/3; all 3 failed before the change) and the full suite passes (31/31: 18 existing, 13 new)

`collab/STATUS.md` is unchanged; moving T-002 to `IN_REVIEW` is left to you.

## Decision needed

**What should `delay_minutes` be when an alert says "delayed by 90 mins" but gives no new time?**
The ticket returns `None` only when `scheduled_departure` is missing, so read literally this flight would show status `Delayed` with a delay of `0`. I return `None` (unknown) instead. The "90 mins" text is kept in the source episode, but no query returns it as a number.

The rule only applies while the status is `Delayed`. If the flight then moves to `Boarding` with no new time, the delay reads `0`. Fixing that means storing the airline's stated figure in some form, which is your call.

## What changed

1. **Delay is derived, never stored.** `list_flights_summary` and `flight_dossier` compute it from actual, else estimated, else scheduled departure, minus scheduled.
   - The inbound aircraft chain in the dossier uses the same calculation.
   - `flight_dossier` now accepts optional `valid_at` / `known_at` and returns a top-level `delay_minutes`. Default behaviour is unchanged.
   - `delay_minutes` is removed from `FlightSnapshot` and `EXCLUSIVE_PREDICATES`, so nothing can pass in a value that would be silently ignored.
2. **Bookings no longer create estimates.** Printed times are written only as `scheduled_*`. `connection_risks` already fell back to scheduled times and needed no change.
3. **A change of arrival airport ends the old airport's terminal and gate.** They end at the time the airport changed, through a new `BiTemporalGraphStore.close_fact`. It shares its row handling with `assert_fact`, so nothing is deleted and earlier beliefs can still be queried.
4. **Terminals and gates named for the diversion airport are stored there.** "Diverted to HYD ... Terminal 2" used to be saved as Delhi's departure terminal.

## Behaviour to know about when reviewing

- Early departures give a negative delay (for example `-7`), following the ticket's formula. The dashboard now shows `-7m` instead of `+-7m`.
- The demo's AI995 delay changes from 12 to 18 minutes. It is scheduled for 08:30Z and left at 08:48Z, so the stored 12 was wrong.
- `delay_minutes` no longer appears in the dossier's `current_facts` or `history_by_predicate`, or in `audit_belief_diff`, because those list stored facts.
- Existing `.db` files keep their old `delay_minutes` and copied `estimated_*` rows (migrations are out of scope).

## Existing issues found, not fixed

1. **Any later update after a diversion moves the flight back to its original airport.** The watchlist still holds BLR, so "new ETA 11:20" after a diversion to HYD sets `arrives_at` back to `Airport:BLR`. This happens on `main` too. With this change, it also ends any HYD terminal or gate. I suggest a ticket for this one.
2. **Words between the airport and the time hide the diversion time.** "Diverted to HYD Terminal 2 at 10:20" is dated from when the alert was received; "diverted to HYD at 10:20" is read correctly. This is close to T-003 item 3.

## Files changed

| File | Change |
| :--- | :--- |
| `flight_tkg/graph/store.py` | Add `close_fact`; move the shared supersede logic into `_supersede_edge` |
| `flight_tkg/ingest/detector.py` | End old arrival places; use the diversion airport for arrival places; stop storing delay |
| `flight_tkg/ingest/ticket_parser.py` | Stop copying scheduled times into estimates; read diversion terminals and gates |
| `flight_tkg/ingest/simulator.py` | Remove hand-written delay values |
| `flight_tkg/models.py` | Remove `delay_minutes` from the snapshot and the exclusive predicates |
| `flight_tkg/queries/analytics.py` | Derive the delay; add optional query times to the dossier |
| `web/app.js` | Show the sign of the delay correctly |
| `tests/test_boss_scenario.py`, `tests/test_alert_variants.py` | Stop expecting estimates from a booking; check the scheduled rows instead |
| `tests/test_graph_store.py` | Add a `close_fact` test |
| `tests/test_derived_and_dependent_facts.py` | New: 12 tests for delays and diversions |

The acceptance tests are unchanged. The T-003 and T-004 acceptance tests fail exactly as they do on `main` (7 of 7).

## Raw test output

### Before: `python -m unittest discover -s tests/acceptance -p "test_t002*.py" -v` (exit 1)

```text
test_booking_does_not_fabricate_estimated_times (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_booking_does_not_fabricate_estimated_times) ... FAIL
test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a) ... FAIL
test_diversion_closes_old_arrival_terminal_bitemporally (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_diversion_closes_old_arrival_terminal_bitemporally) ... FAIL

======================================================================
FAIL: test_booking_does_not_fabricate_estimated_times (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_booking_does_not_fabricate_estimated_times)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t002_stale_rows.py", line 91, in test_booking_does_not_fabricate_estimated_times
    self.assertEqual(
    ~~~~~~~~~~~~~~~~^
        est_count,
        ^^^^^^^^^^
        0,
        ^^
        "Initial booking with only scheduled times must not fabricate estimated_* rows",
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
AssertionError: 4 != 0 : Initial booking with only scheduled times must not fabricate estimated_* rows

======================================================================
FAIL: test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t002_stale_rows.py", line 62, in test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a
    self.assertEqual(stored_delays, 0, "delay_minutes must be derived at query time, not stored")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: 1 != 0 : delay_minutes must be derived at query time, not stored

======================================================================
FAIL: test_diversion_closes_old_arrival_terminal_bitemporally (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_diversion_closes_old_arrival_terminal_bitemporally)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t002_stale_rows.py", line 129, in test_diversion_closes_old_arrival_terminal_bitemporally
    self.assertEqual(
    ~~~~~~~~~~~~~~~~^
        t_after,
        ^^^^^^^^
        [],
        ^^^
        "Old BLR arrival terminal must be closed as of diversion time 10:20 IST",
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
AssertionError: Lists differ: [TemporalEdge(id='edge_1f49fb15f3da', subj[310 chars]={})] != []

First list contains 1 additional elements.
First extra element 0:
TemporalEdge(id='edge_1f49fb15f3da', subject_id='Flight:6E2045-2026-12-26', predicate='arrives_at_terminal', object_id='Terminal:BLR-T1', value_text=None, valid_from='2026-12-25T14:30:00Z', valid_to='9999-12-31T23:59:59Z', recorded_at='2026-12-25T14:30:00Z', superseded_at='9999-12-31T23:59:59Z', episode_id='ep_4f98924ecdf0', confidence=1.0, metadata={})

+ []
- [TemporalEdge(id='edge_1f49fb15f3da',
-               subject_id='Flight:6E2045-2026-12-26',
-               predicate='arrives_at_terminal',
-               object_id='Terminal:BLR-T1',
-               value_text=None,
-               valid_from='2026-12-25T14:30:00Z',
-               valid_to='9999-12-31T23:59:59Z',
-               recorded_at='2026-12-25T14:30:00Z',
-               superseded_at='9999-12-31T23:59:59Z',
-               episode_id='ep_4f98924ecdf0',
-               confidence=1.0,
-               metadata={})] : Old BLR arrival terminal must be closed as of diversion time 10:20 IST

----------------------------------------------------------------------
Ran 3 tests in 0.032s

FAILED (failures=3)
```

### After: `python -m unittest discover -s tests/acceptance -p "test_t002*.py" -v` (exit 0)

```text
test_booking_does_not_fabricate_estimated_times (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_booking_does_not_fabricate_estimated_times) ... ok
test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_delay_minutes_is_derived_never_stored_and_updates_on_alert_a) ... ok
test_diversion_closes_old_arrival_terminal_bitemporally (test_t002_stale_rows.TestT002StaleRowsAcceptance.test_diversion_closes_old_arrival_terminal_bitemporally) ... ok

----------------------------------------------------------------------
Ran 3 tests in 0.030s

OK
```

### After: `python -m unittest discover -s tests -v` (exit 0)

```text
test_alert_a_gate_from_to_and_pushed_back_as_of (test_alert_variants.TestFiveAlertVariants.test_alert_a_gate_from_to_and_pushed_back_as_of) ... ok
test_alert_b_12h_ampm_retroactive_actual_departure (test_alert_variants.TestFiveAlertVariants.test_alert_b_12h_ampm_retroactive_actual_departure) ... ok
test_alert_c_tail_swap_terminal_gate_valid_since (test_alert_variants.TestFiveAlertVariants.test_alert_c_tail_swap_terminal_gate_valid_since) ... ok
test_alert_d_unknown_timezone_is_flagged_never_assumed_utc (test_alert_variants.TestFiveAlertVariants.test_alert_d_unknown_timezone_is_flagged_never_assumed_utc) ... ok
test_alert_e_diversion_with_at_time_and_eta (test_alert_variants.TestFiveAlertVariants.test_alert_e_diversion_with_at_time_and_eta) ... ok
test_health_seed_ingest_and_graph (test_api.TestFlightTKGAPI.test_health_seed_ingest_and_graph) ... ok
test_gate_reality_vs_belief_at_0620_ist (test_boss_scenario.TestBossThreeEventScenario.test_gate_reality_vs_belief_at_0620_ist) ... ok
test_layover_before_and_after_event_3_using_as_of_times (test_boss_scenario.TestBossThreeEventScenario.test_layover_before_and_after_event_3_using_as_of_times) ... ok
test_no_old_rows_deleted_or_overwritten (test_boss_scenario.TestBossThreeEventScenario.test_no_old_rows_deleted_or_overwritten) ... ok
test_corrected_schedule_changes_the_delay (test_derived_and_dependent_facts.TestDerivedDelay.test_corrected_schedule_changes_the_delay) ... ok
test_delay_follows_every_departure_change_and_stays_auditable (test_derived_and_dependent_facts.TestDerivedDelay.test_delay_follows_every_departure_change_and_stays_auditable) ... ok
test_delay_is_unknown_without_a_scheduled_departure (test_derived_and_dependent_facts.TestDerivedDelay.test_delay_is_unknown_without_a_scheduled_departure) ... ok
test_delay_without_a_new_time_is_unknown_not_zero (test_derived_and_dependent_facts.TestDerivedDelay.test_delay_without_a_new_time_is_unknown_not_zero) ... ok
test_demo_delays_match_the_demo_times_and_reach_the_causal_chain (test_derived_and_dependent_facts.TestDerivedDelay.test_demo_delays_match_the_demo_times_and_reach_the_causal_chain) ... ok
test_early_departure_is_negative (test_derived_and_dependent_facts.TestDerivedDelay.test_early_departure_is_negative) ... ok
test_corrected_diversion_time_moves_the_end_and_repeats_change_nothing (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_corrected_diversion_time_moves_the_end_and_repeats_change_nothing) ... ok
test_late_report_also_ends_places_assigned_after_the_diversion_time (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_late_report_also_ends_places_assigned_after_the_diversion_time) ... ok
test_original_airport_terminal_is_not_moved_to_the_diversion_airport (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_original_airport_terminal_is_not_moved_to_the_diversion_airport) ... ok
test_places_named_for_the_diversion_airport_open_there (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_places_named_for_the_diversion_airport_open_there) ... ok
test_same_airport_update_keeps_the_terminal_open (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_same_airport_update_keeps_the_terminal_open) ... ok
test_terminal_and_gate_end_together_and_nothing_else_does (test_derived_and_dependent_facts.TestDiversionEndsOldArrivalPlaces.test_terminal_and_gate_end_together_and_nothing_else_does) ... ok
test_adaptive_schedule_interval (test_detector_sim.TestDetectorAndSimulation.test_adaptive_schedule_interval) ... ok
test_adsb_ground_to_airborne_transition (test_detector_sim.TestDetectorAndSimulation.test_adsb_ground_to_airborne_transition) ... ok
test_demo_scenario_full_bitemporal_lifecycle (test_detector_sim.TestDetectorAndSimulation.test_demo_scenario_full_bitemporal_lifecycle) ... ok
test_close_fact_ends_belief_without_deleting_or_replacing (test_graph_store.TestBiTemporalGraphStore.test_close_fact_ends_belief_without_deleting_or_replacing) ... ok
test_exclusive_progression_preserves_history (test_graph_store.TestBiTemporalGraphStore.test_exclusive_progression_preserves_history) ... ok
test_retroactive_correction_and_bitemporal_audit (test_graph_store.TestBiTemporalGraphStore.test_retroactive_correction_and_bitemporal_audit) ... ok
test_telemetry_ttl_pruning (test_graph_store.TestBiTemporalGraphStore.test_telemetry_ttl_pruning) ... ok
test_parse_airline_sms_delay_update (test_ticket_parser.TestTicketParser.test_parse_airline_sms_delay_update) ... ok
test_parse_indigo_domestic_ticket (test_ticket_parser.TestTicketParser.test_parse_indigo_domestic_ticket) ... ok
test_parse_multi_leg_international_ticket (test_ticket_parser.TestTicketParser.test_parse_multi_leg_international_ticket) ... ok

----------------------------------------------------------------------
Ran 31 tests in 0.713s

OK
```

Run on Windows 11 with Python 3.14.6. CI uses Python 3.12 and has not run on this branch: it triggers on pull requests and on pushes to `main`.
