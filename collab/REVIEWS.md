# Tech Lead Code Reviews

## T-002 — Eliminate Stored Conclusions & Stale Dependent Rows (`feat/T-002` @ `6f9c898`)

- **Reviewer:** Tech Lead
- **Verdict:** **APPROVED & MERGED TO `main`**
- **Test Verification:**
  - `tests/acceptance/test_t002_stale_rows.py`: **3/3 PASS**
  - `tests/` main suite: **31/31 PASS** (18 existing + 13 new)
  - `tests/acceptance/test_t003*.py` & `test_t004*.py`: **7/7 FAIL** (untouched, zero scope bleed)

### Review Notes
1. **Bi-temporal non-destructiveness (`store.py`):** Extracting `_supersede_edge()` and adding `close_fact()` is clean, minimal, and preserves full auditability (`superseded_at` closed on original belief, `[valid_from, valid_to)` remnant preserved with `closed_by_episode`).
2. **Diversion arrival cleanup (`detector.py`, `ticket_parser.py`):** `_close_arrival_places()` triggers generically whenever `arrives_at` switches airports, closing both `arrives_at_terminal` and `arrives_at_gate`. `_split_at_diversion()` cleanly routes diversion terminal/gate mentions to the diverted airport instead of origin.
3. **Derived delays (`analytics.py`, `models.py`):** Removing `delay_minutes` from `FlightSnapshot` and `EXCLUSIVE_PREDICATES` prevents accidental re-storage. Computing it dynamically in `_departure_delay_minutes()` keeps delays accurate across every revision and causal chain.
4. **Tech Lead Ruling on Open Decision (*"delayed by 90 mins" with no new time*):**
   - **Approved:** Returning `None` (unknown) while `status == 'Delayed'` with no updated time is the right call—never report `0` when delayed, and do not re-introduce a stored `delay_minutes` conclusion. Keep as-is.
5. **Follow-up Bugs Surfaced by Opus:**
   - **Post-diversion updates reverting `arrives_at` to stale watchlist destination:** Logged as new ticket **`T-005`** (with failing acceptance test `tests/acceptance/test_t005_post_diversion_destination.py`).
   - **Words between diversion airport and timestamp hiding diversion time (`"diverted to HYD Terminal 2 at 10:20"`):** Folded into scope awareness for **`T-003`** (alongside unresolved `valid_from` handling).
