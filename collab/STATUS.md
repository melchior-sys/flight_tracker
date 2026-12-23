# Project Status — Flight Tracker TKG

**Repo:** `https://github.com/melchior-sys/flight_tracker.git`  
**Tech Lead Policy:** Tech Lead owns architecture, specs, tickets, acceptance tests, reviews, and merges to `main`. Tech Lead does **not** edit application code. Opus develops on `feat/T-XXX` branches and logs handoffs in `collab/HANDOFF.md`.

| Ticket | Summary | Owner | State | Branch | Acceptance Test |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **T-001** | Baseline bi-temporal graph core, ticket parser, API, UI & initial 18 tests | Tech Lead | `DONE` | `main` | `python -m unittest discover -s tests -v` |
| **T-002** | Eliminate stored conclusions & stale dependent rows (`delay_minutes`, copied estimates, arrival terminal/gate after diversion) | Opus | `DONE` | `feat/T-002` *(merged)* | `python -m unittest discover -s tests/acceptance -p "test_t002*.py" -v` |
| **T-003** | Eliminate silent guesses (naive UTC, fabricated `Scheduled`, `UNK` airport, ungrounded `valid_from`, ambiguous watchlist date) | Opus | `READY_FOR_DEV` | `feat/T-003` | `python -m unittest discover -s tests/acceptance -p "test_t003*.py" -v` |
| **T-004** | Mark unstructured text-parsed facts as unconfirmed with provenance & verification upgrade path | Opus | `BACKLOG` | `feat/T-004` | `python -m unittest discover -s tests/acceptance -p "test_t004*.py" -v` |
| **T-005** | Prevent post-diversion updates from reverting `arrives_at` to stale watchlist destination (and wiping HYD terminal/gate) | Opus | `BACKLOG` | `feat/T-005` | `python -m unittest discover -s tests/acceptance -p "test_t005*.py" -v` |

## State Legend
- `BACKLOG` — Spec & failing acceptance test ready; wait for prior ticket merge before starting.
- `READY_FOR_DEV` — Active ticket assigned to Opus to branch from `main` and implement.
- `IN_PROGRESS` — Developer actively implementing on `feat/T-XXX`.
- `IN_REVIEW` — Developer logged completion in `collab/HANDOFF.md`; awaiting Tech Lead audit.
- `CHANGES_REQUESTED` — Tech Lead posted required fixes in `collab/REVIEWS.md`.
- `DONE` — Reviewed, tests green, merged into `main`.
