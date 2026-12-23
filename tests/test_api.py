"""HTTP API integration tests for FlightTKGServer."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from flight_tkg.api.server import create_server
from flight_tkg.config import Settings
from flight_tkg.graph.store import BiTemporalGraphStore


class TestFlightTKGAPI(unittest.TestCase):
    def setUp(self) -> None:
        self.store = BiTemporalGraphStore(":memory:")
        settings = Settings.from_env(Path.cwd())
        ephemeral_settings = Settings(**{**settings.__dict__, "host": "127.0.0.1", "port": 0})
        self.server = create_server(self.store, ephemeral_settings)
        self.port = self.server.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.store.close()

    def _get(self, path: str) -> dict:
        with urllib.request.urlopen(f"{self.base_url}{path}", timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict | None = None) -> dict:
        data = json.dumps(payload or {}).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def test_health_seed_ingest_and_graph(self) -> None:
        health = self._get("/api/health")
        self.assertEqual(health["status"], "ok")

        seed = self._post("/api/demo/seed")
        self.assertTrue(seed["seeded"])

        graph = self._get("/api/graph")
        self.assertGreaterEqual(len(graph["flights"]), 3)
        self.assertGreaterEqual(len(graph["timeline_markers"]), 5)

        ingested = self._post(
            "/api/ingest/ticket",
            {
                "text": "PNR: Z9X8C7\nPassenger: TEST USER\nFlight BA 117 | 30 Dec 2026 | LHR -> JFK | 08:25 GMT -> 11:30 EST | Terminal 5 | Gate B34 | Seat 10A"
            },
        )
        self.assertEqual(ingested["pnr"], "Z9X8C7")
        self.assertEqual(len(ingested["flights"]), 1)

        dossier = self._get("/api/flights/Flight%3ABA117-2026-12-30")
        self.assertEqual(dossier["current_facts"]["has_seat"], "10A")

        # Verify static web dashboard serves HTML
        with urllib.request.urlopen(f"{self.base_url}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertIn("Flight Tracker TKG", html)

    def test_times_without_a_timezone_are_a_bad_request(self) -> None:
        naive = "2026-12-26T06:10:00"
        for call in (
            lambda: self._get(f"/api/graph?valid_at={naive}"),
            lambda: self._get(f"/api/flights?valid_at={naive}Z&known_at={naive}"),
            lambda: self._post(
                "/api/ingest/ticket", {"text": "Flight 6E 2045 new gate B12.", "valid_from": naive}
            ),
        ):
            self._post("/api/demo/seed")
            with self.assertRaises(urllib.error.HTTPError) as caught:
                call()
            with caught.exception as response:
                self.assertEqual(response.code, 400)
                self.assertIn("no timezone", json.loads(response.read())["error"])


if __name__ == "__main__":
    unittest.main()
