# Design — Bi-Temporal Schema & Operational Rules

## 1. Bi-Temporal Semantics
Every fact in `temporal_edges` has four UTC ISO-8601 timestamps (`YYYY-MM-DDTHH:MM:SSZ`, open-ended sentinel `9999-12-31T23:59:59Z`):
- `valid_from` / `valid_to`: When the fact held in the real world.
- `recorded_at` / `superseded_at`: When the system believed this specific row.

### Mutation Rule (Non-Destructive)
Facts are **never deleted**. For **exclusive predicates** (e.g., `has_status`, `assigned_aircraft`, `departs_from_gate`, `estimated_departure`, `estimated_arrival`, `departs_from_terminal`, `arrives_at_terminal`, `has_seat`):
1. If an active edge (`superseded_at = INF`) overlaps the incoming fact's `[valid_from, valid_to)`:
   - Mark the existing row `superseded_at = incoming.recorded_at`.
   - If `old.valid_from < incoming.valid_from`, insert a closed historical continuation row `[old.valid_from, incoming.valid_from)` recorded at `incoming.recorded_at` so latest-truth queries see exact historical boundaries while past audit queries still see what was believed before `incoming.recorded_at`.
2. Insert the new fact row `[incoming.valid_from, incoming.valid_to)` recorded at `incoming.recorded_at`, `superseded_at = INF`.

### Query Predicates
- **Current Truth:** `superseded_at = INF AND valid_to = INF`
- **As-Of Reality (`T`):** `superseded_at = INF AND valid_from <= T AND T < valid_to`
- **As-Known-At Audit (`T_valid`, `T_known`):** `recorded_at <= T_known AND T_known < superseded_at AND valid_from <= T_valid AND T_valid < valid_to`

## 2. Entity & Predicate Taxonomy
- **Entities:** `Booking`, `Passenger`, `Flight`, `Aircraft`, `Airport`, `Gate`, `Terminal`, `Airline`
- **Exclusive Predicates:** `has_status`, `assigned_aircraft`, `departs_from`, `arrives_at`, `departs_from_gate`, `arrives_at_gate`, `departs_from_terminal`, `arrives_at_terminal`, `scheduled_departure`, `scheduled_arrival`, `estimated_departure`, `estimated_arrival`, `actual_departure`, `actual_arrival`, `has_seat`, `diverted_to`
- **Additive Predicates:** `booked_on`, `includes_flight`, `operated_by`, `impacted_by`, `has_baggage_allowance`, `has_cabin_class`
- **Derived at Query Time:** Flight connections are never stored as static `connects_to` truth; they are derived from `includes_flight` legs by checking `inbound.arrives_at == outbound.departs_from` as of `(valid_at, known_at)` (returning `BROKEN` with reason and `layover_minutes = null` on mismatch or cancellation).
