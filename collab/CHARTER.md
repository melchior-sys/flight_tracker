# Project Charter — Flight Tracker Temporal Knowledge Graph

## Mission
Build a real-world (IRL), open-source Flight Tracker powered by a **Bi-Temporal Knowledge Graph (TKG)** that:
1. Ingests raw flight tickets, itinerary confirmations, SMS/email delay alerts, and live ADS-B telemetry.
2. Tracks evolving operational facts (`has_status`, `assigned_aircraft`, `departs_from_gate`, `estimated_departure`, `estimated_arrival`, `departs_from_terminal`, `has_seat`) with both **Valid Time** (reality) and **Transaction Time** (system knowledge).
3. Computes real-time connection/layover risks, inbound aircraft causal delay chains, and bi-temporal audit diffs (*what we believed then vs. what actually happened*).
4. Runs locally with zero paid infrastructure (single SQLite WAL file, optional Docker) and deploys cleanly to a $0–$5/month VM for 24/7 recording.

## Governance & Roles
- **Boss:** Product vision, IRL requirements, milestone approvals.
- **Tech Lead:** Architecture, data model, ticket authoring, code review, merge authority to `main`.
- **Developer (Opus / External Session):** Feature implementation on `feat/T-XXX` branches per `collab/tickets/`, automated testing, handoff notes in `collab/HANDOFF.md`.
