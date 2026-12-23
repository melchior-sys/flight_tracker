# Architecture — Flight Tracker TKG

## 1. Dual-Lane Architecture
To combine continuous live aircraft tracking with rich operational flight history without bloating the graph:

- **Lane 1 — Telemetry Store (`telemetry_points`):** High-frequency ADS-B position pings (`lat`, `lon`, `altitude_m`, `velocity_ms`, `heading_deg`, `on_ground`). Bounded by a configurable retention TTL (default: 14 days).
- **Lane 2 — Bi-Temporal Knowledge Graph (`episodes`, `entities`, `temporal_edges`):** Discrete, meaningful operational facts and relationships. Kept permanently (~20–100 MB/month under Profile A).
- **Bridge — State-Change Detector & Ticket Parser:** Converts raw ticket text, airline update alerts, simulated scenarios, and ADS-B transitions (`on_ground: true -> false`) into immutable **Episodes** and bi-temporal edge updates.

## 2. Storage & Runtime
- **Database:** SQLite in WAL mode with covering indexes on `(subject_id, predicate, superseded_at)` and `(valid_from, valid_to, recorded_at, superseded_at)`.
- **Backend:** Pure Python 3.11+ stdlib (`sqlite3`, `http.server.ThreadingHTTPServer`, `urllib.request`) for zero-install portability and <250 MB RAM footprint.
- **Frontend:** Self-contained HTML/CSS/JS dashboard served directly by the backend (Leaflet map when online + built-in interactive SVG temporal graph & time-scrubber that works 100% offline).

## 3. Capacity Targets (Profile A)
- CPU: <2% of 1 vCPU
- RAM: 150–250 MB
- TKG Growth: ~20–100 MB/month (retained forever)
- Telemetry Growth: ~850 MB/month raw, capped via 14-day TTL pruning (<2 GB total disk)
- API Quotas: Free ADS-B (`adsb.lol` / OpenSky) + adaptive proximity-based polling for paid/limited schedule APIs.
