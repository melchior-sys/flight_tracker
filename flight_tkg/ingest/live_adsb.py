"""Live ADS-B flight adapters (ADSB.lol / OpenSky) + adaptive schedule budget guard."""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from flight_tkg.config import Settings
from flight_tkg.graph.store import BiTemporalGraphStore
from flight_tkg.ingest.detector import StateChangeDetector
from flight_tkg.models import TelemetryPoint, parse_ts, utc_now_iso


def compute_adaptive_schedule_interval(
    scheduled_departure_utc: str | None,
    status: str | None = None,
    now_utc: str | None = None,
) -> int | None:
    """Return recommended polling interval in seconds, or None if polling should stop.

    Keeps schedule API consumption under ~10-15 calls per tracked flight.
    """
    if status in {"Landed", "Cancelled"}:
        return None
    if not scheduled_departure_utc:
        return 3600
    now = parse_ts(now_utc or utc_now_iso())
    dep = parse_ts(scheduled_departure_utc)
    hours_until = (dep - now).total_seconds() / 3600.0
    if hours_until > 24:
        return 6 * 3600  # every 6 hours
    if hours_until > 2:
        return 30 * 60  # every 30 minutes
    if hours_until >= -6:
        return 10 * 60  # every 10 minutes during boarding/delay/flight
    return None  # flight window long passed


class LiveFlightPoller:
    """Fetches real-time ADS-B state vectors from free public feeds and pushes into the TKG."""

    def __init__(self, store: BiTemporalGraphStore, settings: Settings) -> None:
        self.store = store
        self.settings = settings
        self.detector = StateChangeDetector(store)

    def _http_get_json(self, url: str, headers: dict[str, str] | None = None, timeout: int = 8) -> Any:
        req_headers = {"User-Agent": "flight-tracker-tkg/0.1 (+https://github.com)"}
        if headers:
            req_headers.update(headers)
        req = urllib.request.Request(url, headers=req_headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def poll_adsblol_callsign(self, callsign: str) -> list[TelemetryPoint]:
        url = f"https://api.adsb.lol/v2/callsign/{urllib.parse.quote(callsign.strip().upper())}"
        data = self._http_get_json(url)
        now = utc_now_iso()
        points: list[TelemetryPoint] = []
        for ac in data.get("ac", []) or []:
            lat = ac.get("lat")
            lon = ac.get("lon")
            if lat is None or lon is None:
                continue
            alt_baro = ac.get("alt_baro")
            on_ground = alt_baro == "ground"
            alt_m = None if on_ground or alt_baro is None else round(float(alt_baro) * 0.3048, 1)
            gs_kt = ac.get("gs")
            vel_ms = round(float(gs_kt) * 0.514444, 1) if gs_kt is not None else None
            points.append(
                TelemetryPoint(
                    icao24=str(ac.get("hex", "unknown")).lower(),
                    callsign=(ac.get("flight") or callsign).strip().upper(),
                    flight_id=None,
                    lat=float(lat),
                    lon=float(lon),
                    altitude_m=alt_m,
                    velocity_ms=vel_ms,
                    heading_deg=float(ac["track"]) if ac.get("track") is not None else None,
                    on_ground=on_ground,
                    observed_at=now,
                    source="adsblol",
                )
            )
        return points

    def poll_opensky_bbox(
        self, bbox: tuple[float, float, float, float]
    ) -> list[TelemetryPoint]:
        lamin, lomin, lamax, lomax = bbox
        url = (
            "https://opensky-network.org/api/states/all"
            f"?lamin={lamin}&lomin={lomin}&lamax={lamax}&lomax={lomax}"
        )
        headers: dict[str, str] = {}
        if self.settings.opensky_username and self.settings.opensky_password:
            token = base64.b64encode(
                f"{self.settings.opensky_username}:{self.settings.opensky_password}".encode("utf-8")
            ).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        data = self._http_get_json(url, headers=headers)
        points: list[TelemetryPoint] = []
        for s in data.get("states") or []:
            if s[6] is None or s[5] is None:
                continue
            obs = (
                datetime.fromtimestamp(s[4], tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                if s[4]
                else utc_now_iso()
            )
            points.append(
                TelemetryPoint(
                    icao24=str(s[0]).lower(),
                    callsign=(s[1] or "").strip().upper() or None,
                    flight_id=None,
                    lat=float(s[6]),
                    lon=float(s[5]),
                    altitude_m=float(s[7]) if s[7] is not None else None,
                    velocity_ms=float(s[9]) if s[9] is not None else None,
                    heading_deg=float(s[10]) if s[10] is not None else None,
                    on_ground=bool(s[8]),
                    observed_at=obs,
                    source="opensky",
                )
            )
        return points

    def poll_once(self) -> dict[str, Any]:
        """Poll all watched callsigns (and optional bbox) safely, catching network/rate errors."""
        watchlist = self.store.list_watchlist(active_only=True)
        ingested = 0
        transitions: list[dict[str, Any]] = []
        errors: list[str] = []

        for item in watchlist:
            cs = item.get("callsign")
            if not cs:
                continue
            try:
                pts = self.poll_adsblol_callsign(cs)
                for pt in pts:
                    pt.flight_id = item["flight_id"]
                    res = self.detector.ingest_telemetry(pt)
                    ingested += 1
                    if res["emitted_status"]:
                        transitions.append(res)
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                errors.append(f"{cs}: {exc}")

        if self.settings.bbox:
            try:
                pts = self.poll_opensky_bbox(self.settings.bbox)
                for pt in pts:
                    res = self.detector.ingest_telemetry(pt)
                    ingested += 1
                    if res["emitted_status"]:
                        transitions.append(res)
            except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
                errors.append(f"opensky_bbox: {exc}")

        pruned = self.store.prune_telemetry(self.settings.telemetry_retention_days)
        return {
            "polled_at": utc_now_iso(),
            "telemetry_ingested": ingested,
            "tkg_transitions": transitions,
            "telemetry_pruned": pruned,
            "errors": errors,
        }
