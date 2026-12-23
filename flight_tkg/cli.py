"""Command-line interface for Flight Tracker TKG."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from flight_tkg.api.server import create_server
from flight_tkg.config import Settings
from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.live_adsb import LiveFlightPoller
from flight_tkg.ingest.simulator import seed_demo_scenario
from flight_tkg.queries.analytics import TemporalFlightAnalytics


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="flight_tkg",
        description="Flight Tracker powered by a Bi-Temporal Knowledge Graph",
    )
    parser.add_argument("--db", help="Override SQLite DB path")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the local REST API & interactive Web Dashboard")
    p_serve.add_argument("--host", help="Bind host")
    p_serve.add_argument("--port", type=int, help="Bind port")
    p_serve.add_argument("--seed-demo", action="store_true", help="Seed realistic demo scenario on start")

    sub.add_parser("demo", help="Seed demo scenario and print full bi-temporal audit proof")

    p_ingest = sub.add_parser("ingest-ticket", help="Parse and ingest raw ticket or update text")
    p_ingest.add_argument("--text", help="Raw ticket or update text")
    p_ingest.add_argument("--file", help="Path to a text file containing ticket text")
    p_ingest.add_argument("--valid-from", help="Override valid_from ISO timestamp (needs Z or an offset such as +05:30)")
    p_ingest.add_argument("--recorded-at", help="Override recorded_at ISO timestamp (needs Z or an offset such as +05:30)")
    p_ingest.add_argument("--reference-date", help="Fallback YYYY-MM-DD date")

    p_dossier = sub.add_parser("dossier", help="Inspect full temporal dossier for a flight")
    p_dossier.add_argument("flight_id", help="Flight entity ID (e.g. Flight:AI995-2026-12-24)")

    p_audit = sub.add_parser("audit", help="Compare system belief before vs. after a retroactive update")
    p_audit.add_argument("flight_id")
    p_audit.add_argument("--valid-at", required=True)
    p_audit.add_argument("--known-before", required=True)
    p_audit.add_argument("--known-after", required=True)

    sub.add_parser("poll", help="Run one live ADS-B poll for watched callsigns")

    args = parser.parse_args(argv)
    settings = Settings.from_env(Path.cwd())
    db_path = Path(args.db) if args.db else settings.db_path
    store = BiTemporalGraphStore(db_path)
    analytics = TemporalFlightAnalytics(store)

    try:
        if args.command == "serve":
            if args.seed_demo:
                seed_demo_scenario(store)
            run_settings = Settings(
                **{
                    **settings.__dict__,
                    "host": args.host or settings.host,
                    "port": args.port or settings.port,
                    "db_path": db_path,
                }
            )
            srv = create_server(store, run_settings)
            print(f"Flight Tracker TKG running at http://{run_settings.host}:{run_settings.port}")
            print(f"SQLite DB: {db_path}")
            try:
                srv.serve_forever()
            except KeyboardInterrupt:
                print("\nShutting down cleanly.")
            finally:
                srv.server_close()
            return 0

        if args.command == "demo":
            res = seed_demo_scenario(store)
            dossier = analytics.flight_dossier("Flight:AI995-2026-12-24")
            risk_at_delay = analytics.connection_risks(valid_at="2026-12-24T06:45:00Z")
            risk_now = analytics.connection_risks()
            audit = analytics.audit_belief_diff(
                flight_id="Flight:AI995-2026-12-24",
                valid_at="2026-12-24T08:52:00Z",
                known_before="2026-12-24T09:10:00Z",
                known_after="2026-12-24T10:30:00Z",
            )
            print(
                json.dumps(
                    {
                        "seed": res,
                        "connection_risk_during_delay": risk_at_delay,
                        "connection_risk_after_tail_swap": risk_now,
                        "bi_temporal_audit_proof": audit,
                        "ai995_causal_chain": dossier["causal_aircraft_chain"],
                    },
                    indent=2,
                )
            )
            return 0

        if args.command == "ingest-ticket":
            raw = args.text
            if args.file:
                raw = Path(args.file).read_text(encoding="utf-8")
            elif not raw:
                raw = sys.stdin.read()
            detector = StateChangeDetector(store)
            res = detector.ingest_ticket_text(
                raw,
                valid_from=args.valid_from,
                recorded_at=args.recorded_at,
                reference_date=args.reference_date,
            )
            res["connection_risks"] = analytics.connection_risks()
            print(json.dumps(res, indent=2))
            return 0

        if args.command == "dossier":
            print(json.dumps(analytics.flight_dossier(args.flight_id), indent=2))
            return 0

        if args.command == "audit":
            print(
                json.dumps(
                    analytics.audit_belief_diff(
                        args.flight_id,
                        valid_at=args.valid_at,
                        known_before=args.known_before,
                        known_after=args.known_after,
                    ),
                    indent=2,
                )
            )
            return 0

        if args.command == "poll":
            poller = LiveFlightPoller(store, settings)
            print(json.dumps(poller.poll_once(), indent=2))
            return 0
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
