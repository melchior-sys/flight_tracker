"""Zero-dependency ThreadingHTTPServer serving REST API + interactive Web Dashboard."""

from __future__ import annotations

import json
import mimetypes
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from flight_tkg.config import Settings
from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.ingest.live_adsb import LiveFlightPoller
from flight_tkg.ingest.simulator import seed_demo_scenario
from flight_tkg.queries.analytics import TemporalFlightAnalytics


class FlightTKGServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        store: BiTemporalGraphStore,
        settings: Settings,
        web_dir: Path,
    ) -> None:
        self.store = store
        self.settings = settings
        self.detector = StateChangeDetector(store)
        self.analytics = TemporalFlightAnalytics(store)
        self.poller = LiveFlightPoller(store, settings)
        self.web_dir = web_dir
        super().__init__(server_address, FlightTKGRequestHandler)


class FlightTKGRequestHandler(BaseHTTPRequestHandler):
    server: FlightTKGServer

    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Keep console logs clean
        return

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path) -> None:
        if not path.exists() or not path.is_file():
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype, _ = mimetypes.guess_type(str(path))
        data = path.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype or "application/octet-stream")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw.strip() else {}

    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:
        try:
            with self.server.store._lock:
                self._handle_get()
        except ValueError as exc:  # e.g. a timestamp without a timezone
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_get(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)
        valid_at = (qs.get("valid_at") or [None])[0] or None
        known_at = (qs.get("known_at") or [None])[0] or None

        if path == "/api/health":
            self._send_json({"status": "ok", "db": self.server.store.db_path})
            return
        if path == "/api/stats":
            self._send_json(self.server.store.get_stats())
            return
        if path == "/api/graph":
            self._send_json(
                self.server.analytics.graph_snapshot(valid_at=valid_at, known_at=known_at)
            )
            return
        if path == "/api/flights":
            self._send_json(
                {
                    "flights": self.server.analytics.list_flights_summary(
                        valid_at=valid_at, known_at=known_at
                    )
                }
            )
            return
        if path.startswith("/api/flights/"):
            fid = urllib.parse.unquote(path[len("/api/flights/") :])
            dossier = self.server.analytics.flight_dossier(fid)
            status = HTTPStatus.NOT_FOUND if "error" in dossier else HTTPStatus.OK
            self._send_json(dossier, status)
            return
        if path == "/api/connections":
            self._send_json(
                {
                    "connections": self.server.analytics.connection_risks(
                        valid_at=valid_at, known_at=known_at
                    )
                }
            )
            return
        if path == "/api/audit":
            flight_id = (qs.get("flight_id") or [""])[0]
            known_before = (qs.get("known_before") or [""])[0]
            known_after = (qs.get("known_after") or [""])[0]
            if not (flight_id and valid_at and known_before and known_after):
                self._send_json(
                    {
                        "error": "Required params: flight_id, valid_at, known_before, known_after"
                    },
                    HTTPStatus.BAD_REQUEST,
                )
                return
            self._send_json(
                self.server.analytics.audit_belief_diff(
                    flight_id=flight_id,
                    valid_at=valid_at,
                    known_before=known_before,
                    known_after=known_after,
                )
            )
            return
        if path == "/api/episodes":
            eps = self.server.store.list_episodes(limit=100)
            self._send_json(
                {
                    "episodes": [
                        {
                            "id": e.id,
                            "source": e.source,
                            "recorded_at": e.recorded_at,
                            "raw_text": e.raw_text,
                            "metadata": e.metadata,
                        }
                        for e in eps
                    ]
                }
            )
            return

        # Static Web Dashboard
        rel = "index.html" if path in {"/", ""} else path.lstrip("/")
        candidate = (self.server.web_dir / rel).resolve()
        if not str(candidate).startswith(str(self.server.web_dir.resolve())):
            self._send_json({"error": "Forbidden"}, HTTPStatus.FORBIDDEN)
            return
        self._send_file(candidate)

    def do_POST(self) -> None:
        try:
            with self.server.store._lock:
                self._handle_post()
        except Exception as exc:  # noqa: BLE001
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)

    def _handle_post(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        body = self._read_json_body()

        if path == "/api/ingest/ticket":
            text = str(body.get("text", "")).strip()
            if not text:
                self._send_json({"error": "Missing 'text' field"}, HTTPStatus.BAD_REQUEST)
                return
            res = self.server.detector.ingest_ticket_text(
                text,
                recorded_at=body.get("recorded_at"),
                valid_from=body.get("valid_from"),
                source=body.get("source") or "web_ticket_input",
                reference_date=body.get("reference_date"),
            )
            res["connection_risks"] = self.server.analytics.connection_risks()
            self._send_json(res, HTTPStatus.CREATED)
            return

        if path == "/api/demo/seed":
            res = seed_demo_scenario(self.server.store)
            self._send_json(res, HTTPStatus.CREATED)
            return

        if path == "/api/poll":
            res = self.server.poller.poll_once()
            self._send_json(res)
            return

        if path == "/api/reset":
            for tbl in ("temporal_edges", "episodes", "entities", "telemetry_points", "watchlist"):
                self.server.store._conn.execute(f"DELETE FROM {tbl}")
            self.server.store._conn.commit()
            self._send_json({"reset": True})
            return

        self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)


def create_server(
    store: BiTemporalGraphStore,
    settings: Settings,
    web_dir: Path | None = None,
) -> FlightTKGServer:
    resolved_web = web_dir or (Path(__file__).resolve().parents[2] / "web")
    return FlightTKGServer((settings.host, settings.port), store, settings, resolved_web)
