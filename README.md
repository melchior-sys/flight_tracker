# Flight Tracker TKG (Bi-Temporal Knowledge Graph)

A zero-dependency, open-source **IRL Flight Tracker** powered by a **Bi-Temporal Knowledge Graph** on SQLite + live ADS-B telemetry.

## Why a Bi-Temporal Knowledge Graph?
Standard flight trackers overwrite fields when a flight gets delayed, changes gates, or swaps aircraft. **Flight Tracker TKG** never deletes history—every operational fact carries **two timelines**:
- **Valid Time (`valid_from`, `valid_to`):** When the fact actually held in reality.
- **Transaction Time (`recorded_at`, `superseded_at`):** When the system learned or revised that belief.

This unlocks capabilities static trackers cannot do:
1. **Paste Raw Ticket / Itinerary Text:** Automatically extracts PNRs, passengers, multi-leg flights, terminals, gates, seats, ICAO callsigns, and booking leg groupings (`includes_flight`), deriving connections dynamically at query time.
2. **Dynamic Connection Risk Tracking:** Automatically recalculates layover buffers (`SAFE` / `MODERATE` / `TIGHT` / `CRITICAL` / `MISSED`) as delays or tail swaps occur.
3. **Inbound Aircraft Causal Chains:** Links flights sharing a tail number (`Aircraft:VT-ALN`) to reveal *why* an outbound flight is delayed.
4. **Bi-Temporal Time-Scrubber & Audit Diffs:** Scrub backward through **As-Of Reality** or **As-Known-At Belief** (e.g., comparing what ops logged at 09:10Z vs. what an ATC retroactive correction at 10:15Z proved).
5. **Dual-Lane Architecture:** Raw ADS-B pings live in a TTL-pruned telemetry table (`14 days` default), while clean operational facts stay permanently in the graph (~20–100 MB/month).

## Quick Start (Zero Dependencies)

```bash
# 1. Start the interactive Web Dashboard + REST API (with built-in demo data)
python -m flight_tkg serve --seed-demo

# Open http://127.0.0.1:8080
```

### CLI Examples

```bash
# Run the full bi-temporal demo & audit proof in your terminal
python -m flight_tkg demo

# Ingest a real ticket or airline update text
python -m flight_tkg ingest-ticket --file my_ticket.txt

# Inspect a flight's full temporal dossier & causal chain
python -m flight_tkg dossier Flight:AI995-2026-12-24

# Poll free live ADS-B (ADSB.lol / OpenSky) for watched callsigns
python -m flight_tkg poll
```

### Docker

```bash
cp .env.example .env
docker compose up --build
```

## Run Tests

```bash
python -m unittest discover -s tests -v
```

## Architecture & Collaboration Docs
See [`collab/CHARTER.md`](collab/CHARTER.md), [`collab/ARCHITECTURE.md`](collab/ARCHITECTURE.md), and [`collab/DESIGN.md`](collab/DESIGN.md).
