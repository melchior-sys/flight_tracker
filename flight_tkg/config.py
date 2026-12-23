"""Configuration loader with Profile A defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Settings:
    db_path: Path
    host: str
    port: int
    adsb_provider: str
    adsb_poll_seconds: int
    telemetry_retention_days: int
    bbox: tuple[float, float, float, float] | None
    opensky_username: str
    opensky_password: str
    aviationstack_api_key: str
    schedule_daily_budget: int

    @classmethod
    def from_env(cls, root_dir: Path | None = None) -> "Settings":
        base = root_dir or Path.cwd()
        _load_dotenv(base / ".env")

        raw_bbox = os.getenv("FLIGHT_TKG_BBOX", "").strip()
        bbox: tuple[float, float, float, float] | None = None
        if raw_bbox:
            parts = [float(p.strip()) for p in raw_bbox.split(",")]
            if len(parts) == 4:
                bbox = (parts[0], parts[1], parts[2], parts[3])

        db_raw = os.getenv("FLIGHT_TKG_DB_PATH", str(base / "data" / "flight_tkg.db"))
        db_path = Path(db_raw)
        if not db_path.is_absolute():
            db_path = (base / db_path).resolve()

        return cls(
            db_path=db_path,
            host=os.getenv("FLIGHT_TKG_HOST", "127.0.0.1"),
            port=int(os.getenv("FLIGHT_TKG_PORT", "8080")),
            adsb_provider=os.getenv("FLIGHT_TKG_ADSB_PROVIDER", "adsblol").lower(),
            adsb_poll_seconds=int(os.getenv("FLIGHT_TKG_ADSB_POLL_SECONDS", "30")),
            telemetry_retention_days=int(
                os.getenv("FLIGHT_TKG_TELEMETRY_RETENTION_DAYS", "14")
            ),
            bbox=bbox,
            opensky_username=os.getenv("OPENSKY_USERNAME", ""),
            opensky_password=os.getenv("OPENSKY_PASSWORD", ""),
            aviationstack_api_key=os.getenv("AVIATIONSTACK_API_KEY", ""),
            schedule_daily_budget=int(
                os.getenv("FLIGHT_TKG_SCHEDULE_DAILY_BUDGET", "25")
            ),
        )
