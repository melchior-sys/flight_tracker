"""Ingestion pipelines: ticket parser, state-change detector, simulator, live ADS-B."""

from .detector import StateChangeDetector
from .live_adsb import LiveFlightPoller, compute_adaptive_schedule_interval
from .simulator import seed_demo_scenario
from .ticket_parser import ParsedLeg, ParsedTicket, parse_ticket_text

__all__ = [
    "StateChangeDetector",
    "LiveFlightPoller",
    "compute_adaptive_schedule_interval",
    "seed_demo_scenario",
    "ParsedLeg",
    "ParsedTicket",
    "parse_ticket_text",
]
