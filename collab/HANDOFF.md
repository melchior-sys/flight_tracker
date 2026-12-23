# Handoff — T-003: Eliminate Silent Guesses

- **From:** Developer (Opus)
- **To:** Tech Lead, for review
- **Branch:** `feat/T-003`, from `main` @ `66de75a`
- **Date:** 2026-12-24
- **Result:** the T-003 acceptance tests pass (5/5; all 5 failed before the change) and the full suite passes (52/52: 31 existing, 21 new)

`collab/STATUS.md` is unchanged; moving T-003 to `IN_REVIEW` is left to you. The T-002 handoff is kept below.

## Decision needed

**When should a flight stop being tracked?** Nothing ever sets `watchlist.active` to 0, so flights that have already flown still count as active dates. Following the ticket's rule, someone who took 6E 2045 last week and has it booked again gets `AMBIGUOUS_FLIGHT_DATE` for every undated update, and those updates are not applied. The warning is correct under the rule but will be common for repeat flyers. Retiring flights after they land would fix it and probably needs its own ticket.

## What changed

1. **Timestamps need a timezone.** `normalize_ts` raises `ValueError` for any string or `datetime` without one.
   - API read requests return 400 for this instead of 500. Ingest requests already returned 400.
   - `ingest_snapshot` checks all its times before writing, so a rejected time cannot leave a half-saved flight.
2. **Status comes only from the text.** "Status: Scheduled", "confirmed" and "on time" still give `Scheduled`; "Scheduled departure 07:15" does not.
   - `list_flights_summary` also filled in `Scheduled` by itself. It now returns `None`, and the dashboard shows "Unknown".
3. **No `UNK` gates or terminals.** They are skipped with an `AIRPORT_UNKNOWN` warning, and the flight's other facts are saved.
4. **An effective time that cannot be resolved stops that flight's update.** It gives a `VALID_FROM_UNRESOLVED` warning and saves no facts, entity or watchlist entry for that flight.
   - Other flights in the same message are still saved.
   - A `valid_from` passed by the caller settles the question, so the update goes ahead.
   - Text with no effective time at all still uses `recorded_at`, as before.
5. **Updates go to the right date.** An undated update that fits several tracked dates changes none of them and gives `AMBIGUOUS_FLIGHT_DATE`.
   - Updates that state a date now go to that date. On `main`, one dated 30 Dec was saved to the 26 Dec flight.
6. **"Diverted to HYD Terminal 2 at 10:20" is now timed at 10:20,** as noted in the T-002 review.

Parser and `VALID_FROM_UNRESOLVED` warnings are also kept in the episode's metadata, so an update that was not applied can be traced later. `AIRPORT_UNKNOWN` appears only in the ingest result.

## Behaviour to know about when reviewing

- In an update, a date after the flight number is taken as the flight's date, even if that date is not tracked. A date before the number is used only if it matches a tracked flight, because it may be when the alert was sent. A sent date written at the end of an alert would therefore be misread.
- An update naming two tracked dates ("moved from 26 Dec to 30 Dec") is reported as ambiguous.
- `parse_ticket_text(known_flights=...)` now takes a list of tracked flights per flight number. The detector is its only caller.
- Existing `.db` files keep any `UNK` entities and invented `Scheduled` rows they already have.

## Existing issue found, not fixed

**Live tracking also ignores the flight date.** `ingest_telemetry` attaches an aircraft to the first tracked flight with the same callsign. With 26 and 30 Dec both tracked, a takeoff on 30 Dec sets the 26 Dec flight to `Airborne` with an `actual_departure` of 30 Dec. This happens on `main` too. The ticket covers text updates only, so I left it, but I suggest fixing it before T-004, which uses ADS-B to confirm facts.

## Files changed

| File | Change |
| :--- | :--- |
| `flight_tkg/models.py` | Reject timestamps without a timezone |
| `flight_tkg/ingest/ticket_parser.py` | Status only when stated; match updates to tracked dates; flag unresolved effective times; read the diversion time after a terminal or gate |
| `flight_tkg/ingest/detector.py` | Skip and report unknown airports and unresolved times; check times before writing; one loop replaces four gate/terminal blocks |
| `flight_tkg/queries/analytics.py` | No default status in the summary |
| `flight_tkg/api/server.py` | Return 400 for bad values in read requests |
| `flight_tkg/cli.py` | Help text says a timezone is needed |
| `web/app.js` | Show "Unknown" when there is no status |
| `tests/test_no_silent_guesses.py` | New: 20 tests |
| `tests/test_api.py` | New test for the 400 responses |

No existing test needed changing. The T-002 acceptance tests still pass, and the T-004 and T-005 acceptance tests fail with the same errors as on `main`.

## Raw test output

### Before: `python -m unittest discover -s tests/acceptance -p "test_t003*.py" -v` (exit 1)

```text
test_ambiguous_watchlist_dates_are_flagged_not_first_matched (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_ambiguous_watchlist_dates_are_flagged_not_first_matched) ... FAIL
test_booking_without_status_does_not_fabricate_scheduled (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_booking_without_status_does_not_fabricate_scheduled) ... FAIL
test_normalize_ts_rejects_naive_timestamps (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_normalize_ts_rejects_naive_timestamps) ... FAIL
test_unknown_airport_never_mints_unk_gate_entity (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unknown_airport_never_mints_unk_gate_entity) ... FAIL
test_unresolved_valid_from_does_not_silently_use_recorded_at (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unresolved_valid_from_does_not_silently_use_recorded_at) ... FAIL

======================================================================
FAIL: test_ambiguous_watchlist_dates_are_flagged_not_first_matched (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_ambiguous_watchlist_dates_are_flagged_not_first_matched)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t003_silent_guesses.py", line 98, in test_ambiguous_watchlist_dates_are_flagged_not_first_matched
    self.assertTrue(
    ~~~~~~~~~~~~~~~^
        any("AMBIGUOUS_FLIGHT_DATE" in w for w in res["warnings"]),
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
        "Must flag AMBIGUOUS_FLIGHT_DATE when multiple dates share the same flight number",
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
AssertionError: False is not true : Must flag AMBIGUOUS_FLIGHT_DATE when multiple dates share the same flight number

======================================================================
FAIL: test_booking_without_status_does_not_fabricate_scheduled (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_booking_without_status_does_not_fabricate_scheduled)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t003_silent_guesses.py", line 44, in test_booking_without_status_does_not_fabricate_scheduled
    self.assertEqual(
    ~~~~~~~~~~~~~~~~^
        status_edges,
        ^^^^^^^^^^^^^
        [],
        ^^^
        "Must not fabricate has_status='Scheduled' when input text never mentions a status",
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
AssertionError: Lists differ: [TemporalEdge(id='edge_3a08ee1cb471', subj[295 chars]={})] != []

First list contains 1 additional elements.
First extra element 0:
TemporalEdge(id='edge_3a08ee1cb471', subject_id='Flight:6E2045-2026-12-26', predicate='has_status', object_id=None, value_text='Scheduled', valid_from='2026-12-25T14:30:00Z', valid_to='9999-12-31T23:59:59Z', recorded_at='2026-12-25T14:30:00Z', superseded_at='9999-12-31T23:59:59Z', episode_id='ep_ceba903fc44e', confidence=1.0, metadata={})

+ []
- [TemporalEdge(id='edge_3a08ee1cb471',
-               subject_id='Flight:6E2045-2026-12-26',
-               predicate='has_status',
-               object_id=None,
-               value_text='Scheduled',
-               valid_from='2026-12-25T14:30:00Z',
-               valid_to='9999-12-31T23:59:59Z',
-               recorded_at='2026-12-25T14:30:00Z',
-               superseded_at='9999-12-31T23:59:59Z',
-               episode_id='ep_ceba903fc44e',
-               confidence=1.0,
-               metadata={})] : Must not fabricate has_status='Scheduled' when input text never mentions a status

======================================================================
FAIL: test_normalize_ts_rejects_naive_timestamps (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_normalize_ts_rejects_naive_timestamps)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t003_silent_guesses.py", line 32, in test_normalize_ts_rejects_naive_timestamps
    with self.assertRaises(ValueError):
         ~~~~~~~~~~~~~~~~~^^^^^^^^^^^^
AssertionError: ValueError not raised

======================================================================
FAIL: test_unknown_airport_never_mints_unk_gate_entity (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unknown_airport_never_mints_unk_gate_entity)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t003_silent_guesses.py", line 59, in test_unknown_airport_never_mints_unk_gate_entity
    self.assertEqual(unk_entities, [], "Must never silently mint Gate:UNK-* entities")
    ~~~~~~~~~~~~~~~~^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
AssertionError: Lists differ: ['Gate:UNK-A4'] != []

First list contains 1 additional elements.
First extra element 0:
'Gate:UNK-A4'

- ['Gate:UNK-A4']
+ [] : Must never silently mint Gate:UNK-* entities

======================================================================
FAIL: test_unresolved_valid_from_does_not_silently_use_recorded_at (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unresolved_valid_from_does_not_silently_use_recorded_at)
----------------------------------------------------------------------
Traceback (most recent call last):
  File "C:\Users\samar\flight-tracker-tkg\tests\acceptance\test_t003_silent_guesses.py", line 71, in test_unresolved_valid_from_does_not_silently_use_recorded_at
    self.assertTrue(
    ~~~~~~~~~~~~~~~^
        any("VALID_FROM_UNRESOLVED" in w for w in res["warnings"]),
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
        "Must emit VALID_FROM_UNRESOLVED when explicit effective time lacks a timezone",
        ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
    )
    ^
AssertionError: False is not true : Must emit VALID_FROM_UNRESOLVED when explicit effective time lacks a timezone

----------------------------------------------------------------------
Ran 5 tests in 0.023s

FAILED (failures=5)
```

### After: `python -m unittest discover -s tests/acceptance -p "test_t003*.py" -v` (exit 0)

```text
test_ambiguous_watchlist_dates_are_flagged_not_first_matched (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_ambiguous_watchlist_dates_are_flagged_not_first_matched) ... ok
test_booking_without_status_does_not_fabricate_scheduled (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_booking_without_status_does_not_fabricate_scheduled) ... ok
test_normalize_ts_rejects_naive_timestamps (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_normalize_ts_rejects_naive_timestamps) ... ok
test_unknown_airport_never_mints_unk_gate_entity (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unknown_airport_never_mints_unk_gate_entity) ... ok
test_unresolved_valid_from_does_not_silently_use_recorded_at (test_t003_silent_guesses.TestT003SilentGuessesAcceptance.test_unresolved_valid_from_does_not_silently_use_recorded_at) ... ok

----------------------------------------------------------------------
Ran 5 tests in 0.035s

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
test_times_without_a_timezone_are_a_bad_request (test_api.TestFlightTKGAPI.test_times_without_a_timezone_are_a_bad_request) ... ok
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
test_another_time_in_the_sentence_is_not_the_diversion_time (test_no_silent_guesses.TestDiversionTime.test_another_time_in_the_sentence_is_not_the_diversion_time) ... ok
test_terminal_or_gate_before_the_time_does_not_hide_it (test_no_silent_guesses.TestDiversionTime.test_terminal_or_gate_before_the_time_does_not_hide_it) ... ok
test_dated_update_goes_to_that_date_wherever_the_date_is_written (test_no_silent_guesses.TestFlightDate.test_dated_update_goes_to_that_date_wherever_the_date_is_written) ... ok
test_other_flights_in_an_ambiguous_alert_are_still_saved (test_no_silent_guesses.TestFlightDate.test_other_flights_in_an_ambiguous_alert_are_still_saved) ... ok
test_text_naming_two_tracked_dates_is_ambiguous (test_no_silent_guesses.TestFlightDate.test_text_naming_two_tracked_dates_is_ambiguous) ... ok
test_the_date_an_alert_was_sent_is_not_the_flight_date (test_no_silent_guesses.TestFlightDate.test_the_date_an_alert_was_sent_is_not_the_flight_date) ... ok
test_ticket_without_a_route_keeps_its_own_date (test_no_silent_guesses.TestFlightDate.test_ticket_without_a_route_keeps_its_own_date) ... ok
test_undated_update_changes_none_of_several_tracked_dates (test_no_silent_guesses.TestFlightDate.test_undated_update_changes_none_of_several_tracked_dates) ... ok
test_undated_update_uses_the_only_tracked_date (test_no_silent_guesses.TestFlightDate.test_undated_update_uses_the_only_tracked_date) ... ok
test_update_for_an_untracked_date_leaves_the_tracked_flight_alone (test_no_silent_guesses.TestFlightDate.test_update_for_an_untracked_date_leaves_the_tracked_flight_alone) ... ok
test_status_words (test_no_silent_guesses.TestStatusIsOnlyWhatTheTextSays.test_status_words) ... ok
test_summary_reports_no_status_instead_of_scheduled (test_no_silent_guesses.TestStatusIsOnlyWhatTheTextSays.test_summary_reports_no_status_instead_of_scheduled) ... ok
test_a_rejected_time_leaves_nothing_half_saved (test_no_silent_guesses.TestTimestampsNeedATimezone.test_a_rejected_time_leaves_nothing_half_saved) ... ok
test_only_times_with_a_timezone_are_accepted (test_no_silent_guesses.TestTimestampsNeedATimezone.test_only_times_with_a_timezone_are_accepted) ... ok
test_only_the_unknown_side_is_skipped (test_no_silent_guesses.TestUnknownAirport.test_only_the_unknown_side_is_skipped) ... ok
test_places_are_skipped_and_reported_while_other_facts_are_saved (test_no_silent_guesses.TestUnknownAirport.test_places_are_skipped_and_reported_while_other_facts_are_saved) ... ok
test_a_time_given_by_the_caller_settles_it (test_no_silent_guesses.TestUnresolvedEffectiveTime.test_a_time_given_by_the_caller_settles_it) ... ok
test_no_stated_time_still_means_when_the_alert_was_recorded (test_no_silent_guesses.TestUnresolvedEffectiveTime.test_no_stated_time_still_means_when_the_alert_was_recorded) ... ok
test_only_the_alert_and_its_warnings_are_kept (test_no_silent_guesses.TestUnresolvedEffectiveTime.test_only_the_alert_and_its_warnings_are_kept) ... ok
test_other_flights_in_the_same_alert_are_still_saved (test_no_silent_guesses.TestUnresolvedEffectiveTime.test_other_flights_in_the_same_alert_are_still_saved) ... ok
test_parse_airline_sms_delay_update (test_ticket_parser.TestTicketParser.test_parse_airline_sms_delay_update) ... ok
test_parse_indigo_domestic_ticket (test_ticket_parser.TestTicketParser.test_parse_indigo_domestic_ticket) ... ok
test_parse_multi_leg_international_ticket (test_ticket_parser.TestTicketParser.test_parse_multi_leg_international_ticket) ... ok

----------------------------------------------------------------------
Ran 52 tests in 1.311s

OK
```

Run on Windows 11 with Python 3.14.6. CI uses Python 3.12 and has not run on this branch: it triggers on pull requests and on pushes to `main`.

---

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
