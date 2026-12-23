"""Robust parser for raw flight ticket / itinerary confirmations & airline update alerts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from flight_tkg.ingest.reference_data import (
    AIRLINES,
    AIRPORTS,
    CITY_TO_IATA,
    flight_number_to_callsign,
    haversine_km,
)
from flight_tkg.models import FlightSnapshot, normalize_ts

MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

TZ_OFFSETS = {
    "UTC": "+00:00",
    "GMT": "+00:00",
    "IST": "+05:30",
    "GST": "+04:00",
    "AST": "+03:00",
    "CET": "+01:00",
    "CEST": "+02:00",
    "BST": "+01:00",
    "EST": "-05:00",
    "EDT": "-04:00",
    "CST": "-06:00",
    "CDT": "-05:00",
    "MST": "-07:00",
    "MDT": "-06:00",
    "PST": "-08:00",
    "PDT": "-07:00",
    "SGT": "+08:00",
    "HKT": "+08:00",
    "JST": "+09:00",
    "AEST": "+10:00",
    "AEDT": "+11:00",
}

TZ_PATTERN = "|".join(TZ_OFFSETS.keys())
TIME_TOKEN = rf"\d{{1,2}}:\d{{2}}(?:\s*(?:AM|PM|hrs))?(?:\s*(?:{TZ_PATTERN}))?"

# "diverted to HYD", optionally naming the terminal and gate there
DIVERTED_TO_PLACE = (
    r"\bdiverted\s+to\s+[A-Z]{3}"
    r"(?:,?\s+(?:(?:Terminal|Term\.?|Gate)\s*[A-Z0-9]{1,4}|T[1-5][A-Z]?)\b)*,?"
)

AIRLINE_CODES_SORTED = sorted(AIRLINES.keys(), key=len, reverse=True)
KNOWN_FLIGHT_RE = re.compile(
    r"\b(" + "|".join(re.escape(c) for c in AIRLINE_CODES_SORTED) + r")[\s\-]?(\d{1,4})\b",
    re.IGNORECASE,
)
GENERIC_FLIGHT_RE = re.compile(
    r"\bFlight\s+([A-Z0-9]{2})[\s\-]?(\d{1,4})\b",
    re.IGNORECASE,
)

# Common non-airport 3-letter words to ignore when scanning for IATA codes
IATA_STOPWORDS = {
    "PNR", "ETA", "ETD", "STD", "STA", "UTC", "GMT", "IST", "EST", "PST", "CST", "MST",
    "GST", "CET", "BST", "EDT", "PDT", "CDT", "HRS", "MIN", "SEC", "MON", "TUE", "WED",
    "THU", "FRI", "SAT", "SUN", "JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG",
    "SEP", "OCT", "NOV", "DEC", "AIR", "NON", "VIA", "ALL", "NEW", "OLD", "THE", "FOR",
    "AND", "YOU", "HAS", "WAS", "ARE", "NOT", "TAX", "INR", "USD", "EUR", "GBP", "AED",
    "BAG", "CAB", "REF", "WEB", "APP", "SMS", "PDF", "FLY", "JET", "VIP", "INT", "DOM",
    "MRS", "MR", "MS", "DR", "ADT", "CHD", "INF", "PAX", "SSR", "SEQ", "BKG", "TKT",
}


@dataclass
class ParsedLeg:
    flight_number: str
    airline_code: str
    airline_name: str
    callsign: str | None
    flight_date: str
    origin: str | None = None
    destination: str | None = None
    scheduled_departure: str | None = None
    scheduled_arrival: str | None = None
    estimated_departure: str | None = None
    estimated_arrival: str | None = None
    actual_departure: str | None = None
    actual_arrival: str | None = None
    diverted_to: str | None = None
    departure_terminal: str | None = None
    arrival_terminal: str | None = None
    departure_gate: str | None = None
    arrival_gate: str | None = None
    seat: str | None = None
    cabin_class: str | None = None
    baggage: str | None = None
    aircraft_tail: str | None = None
    status: str | None = None
    delay_minutes: int | None = None
    delay_reason: str | None = None
    distance_km: float | None = None
    extracted_valid_from: str | None = None
    valid_from_unresolved: bool = False  # the text states an effective time we cannot place in UTC
    timezone_flags: list[str] = field(default_factory=list)

    def to_snapshot(
        self,
        *,
        valid_from: str,
        recorded_at: str,
        source: str,
        raw_text: str,
        pnr: str | None = None,
    ) -> FlightSnapshot:
        return FlightSnapshot(
            flight_number=self.flight_number,
            flight_date=self.flight_date,
            origin=self.origin,
            destination=self.destination,
            airline_code=self.airline_code,
            airline_name=self.airline_name,
            status=self.status,
            aircraft_tail=self.aircraft_tail,
            departure_gate=self.departure_gate,
            arrival_gate=self.arrival_gate,
            departure_terminal=self.departure_terminal,
            arrival_terminal=self.arrival_terminal,
            scheduled_departure=self.scheduled_departure,
            scheduled_arrival=self.scheduled_arrival,
            estimated_departure=self.estimated_departure,
            estimated_arrival=self.estimated_arrival,
            actual_departure=self.actual_departure,
            actual_arrival=self.actual_arrival,
            diverted_to=self.diverted_to,
            delay_reason=self.delay_reason,
            seat=self.seat,
            cabin_class=self.cabin_class,
            baggage=self.baggage,
            valid_from=self.extracted_valid_from or valid_from,
            recorded_at=recorded_at,
            source=source,
            raw_text=raw_text,
            metadata={
                "pnr": pnr,
                "callsign": self.callsign,
                "distance_km": self.distance_km,
                "timezone_flags": list(self.timezone_flags),
            },
        )


@dataclass
class ParsedTicket:
    document_type: str  # "booking_ticket" | "flight_update"
    pnr: str | None = None
    eticket_number: str | None = None
    passengers: list[str] = field(default_factory=list)
    legs: list[ParsedLeg] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    timezone_flags: list[str] = field(default_factory=list)
    raw_text: str = ""


def _parse_date_strings(text: str, fallback_year: int) -> list[str]:
    """Extract YYYY-MM-DD dates in order of appearance."""
    found: list[tuple[int, str]] = []

    for m in re.finditer(r"\b(20\d{2})-(\d{1,2})-(\d{1,2})\b", text):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            found.append((m.start(), f"{y:04d}-{mo:02d}-{d:02d}"))

    for m in re.finditer(
        r"\b(\d{1,2})[\s\-\/]+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)(?:[\s,\-\/]+(\d{2,4}))?\b",
        text,
        re.IGNORECASE,
    ):
        d = int(m.group(1))
        mo = MONTH_MAP[m.group(2).lower()]
        yr_raw = m.group(3)
        y = int(yr_raw) if yr_raw else fallback_year
        if y < 100:
            y += 2000
        if 1 <= d <= 31:
            found.append((m.start(), f"{y:04d}-{mo:02d}-{d:02d}"))

    for m in re.finditer(
        r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\s+(\d{1,2})(?:st|nd|rd|th)?(?:[\s,]+(\d{4}))?\b",
        text,
        re.IGNORECASE,
    ):
        mo = MONTH_MAP[m.group(1).lower()]
        d = int(m.group(2))
        y = int(m.group(3)) if m.group(3) else fallback_year
        if 1 <= d <= 31:
            found.append((m.start(), f"{y:04d}-{mo:02d}-{d:02d}"))

    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(20\d{2})\b", text):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            found.append((m.start(), f"{y:04d}-{mo:02d}-{d:02d}"))

    found.sort(key=lambda x: x[0])
    result: list[str] = []
    last_pos = -10
    for pos, iso in found:
        if pos - last_pos >= 5:
            result.append(iso)
            last_pos = pos
    return result


def _parse_times(text: str) -> list[tuple[int, int, str | None, str]]:
    """Extract (hour24, minute, optional_tz_offset, raw_token) tuples in order of appearance."""
    matches: list[tuple[int, int, int, str | None, str]] = []

    for m in re.finditer(
        rf"\b(\d{{1,2}}):(\d{{2}})(?:\s*(AM|PM|hrs))?(?:\s*({TZ_PATTERN}))?\b",
        text,
        re.IGNORECASE,
    ):
        hh = int(m.group(1))
        mm = int(m.group(2))
        mer = (m.group(3) or "").upper()
        tz = (m.group(4) or "").upper()
        if mer == "PM" and hh < 12:
            hh += 12
        elif mer == "AM" and hh == 12:
            hh = 0
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            matches.append((m.start(), hh, mm, TZ_OFFSETS.get(tz), m.group(0)))

    for m in re.finditer(r"\b([01]\d|2[0-3])([0-5]\d)\s*(?:hrs|IST|UTC)\b", text, re.IGNORECASE):
        raw = m.group(0)
        tz_off = TZ_OFFSETS.get("IST") if "ist" in raw.lower() else (TZ_OFFSETS.get("UTC") if "utc" in raw.lower() else None)
        matches.append((m.start(), int(m.group(1)), int(m.group(2)), tz_off, raw))

    matches.sort(key=lambda x: x[0])
    return [(h, mi, tz, raw) for _, h, mi, tz, raw in matches]


def _resolve_time_utc(
    date_str: str,
    hh: int,
    mm: int,
    tz_offset: str | None,
    *,
    airport_code: str | None,
    chunk_tz_offset: str | None,
    field_label: str,
    raw_token: str,
    tz_flags: list[str],
) -> str | None:
    """Resolve local time to UTC using explicit TZ -> airport TZ -> chunk TZ.

    Never silently assumes UTC: if no timezone can be determined, records a
    TIMEZONE_UNKNOWN flag and returns None.
    """
    offset = tz_offset
    if not offset and airport_code and airport_code in AIRPORTS:
        offset = AIRPORTS[airport_code]["tz"]
    if not offset and chunk_tz_offset:
        offset = chunk_tz_offset
    if not offset:
        tz_flags.append(
            f"TIMEZONE_UNKNOWN: '{raw_token}' ({field_label}) has no explicit or known airport timezone; refused to assume UTC."
        )
        return None
    local_iso = f"{date_str}T{hh:02d}:{mm:02d}:00{offset}"
    return normalize_ts(local_iso)


def _extract_route_codes(chunk: str) -> tuple[str | None, str | None]:
    arrow_re = re.compile(
        r"(?:\(?([A-Z]{3})\)?)\s*(?:->|→|–|—|-|\bto\b)\s*(?:\(?([A-Z]{3})\)?)"
    )
    for m in arrow_re.finditer(chunk):
        c1, c2 = m.group(1), m.group(2)
        if c1 in AIRPORTS and c2 in AIRPORTS and c1 != c2:
            return c1, c2

    seen: list[str] = []
    for m in re.finditer(r"\b([A-Z]{3})\b", chunk):
        code = m.group(1)
        if code in AIRPORTS and code not in IATA_STOPWORDS:
            if not seen or seen[-1] != code:
                seen.append(code)
    if len(seen) >= 2:
        return seen[0], seen[1]

    lower = chunk.lower()
    city_hits: list[tuple[int, str]] = []
    for city, iata in CITY_TO_IATA.items():
        for m in re.finditer(r"\b" + re.escape(city) + r"\b", lower):
            city_hits.append((m.start(), iata))
    city_hits.sort(key=lambda x: x[0])
    unique_cities: list[str] = []
    for _, code in city_hits:
        if not unique_cities or unique_cities[-1] != code:
            unique_cities.append(code)
    if len(unique_cities) >= 2:
        return unique_cities[0], unique_cities[1]
    if len(seen) == 1:
        return seen[0], None
    if len(unique_cities) == 1:
        return unique_cities[0], None
    return None, None


def _extract_pnr(text: str) -> str | None:
    patterns = [
        r"(?:PNR|Booking\s*(?:Ref(?:erence)?|Code|ID)|Record\s*Locator|Confirmation(?:\s*(?:Code|Number|#))?)\s*[:#\-]?\s*([A-Z0-9]{5,8})\b",
    ]
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            candidate = m.group(1).upper()
            if candidate not in {"NUMBER", "STATUS", "FLIGHT", "TICKET"}:
                return candidate
    return None


def _extract_eticket(text: str) -> str | None:
    m = re.search(
        r"(?:E-?Ticket(?:\s*(?:No|Number|#))?)\s*[:#\-]?\s*(\d{3}[\-\s]?\d{10})\b",
        text,
        re.IGNORECASE,
    )
    if m:
        return m.group(1).replace(" ", "-")
    m2 = re.search(r"\b(\d{3}-\d{10})\b", text)
    return m2.group(1) if m2 else None


def _extract_passengers(text: str) -> list[str]:
    names: list[str] = []
    for m in re.finditer(
        r"(?:Passenger(?:\s*Name)?|Travell?er|Pax|Name)\s*[:\-]\s*([A-Za-z][A-Za-z\s\./\-]{2,45}?)(?:\s*(?:\||,|Seat|PNR|Adult|Child|\n|$))",
        text,
        re.IGNORECASE,
    ):
        clean = re.sub(r"\s+", " ", m.group(1)).strip(" .,-")
        if clean and len(clean) >= 3 and clean.lower() not in {"airline", "flight", "airport"}:
            if clean not in names:
                names.append(clean)
    return names


def _detect_status_and_delay(chunk: str) -> tuple[str | None, int | None, str | None]:
    lower = chunk.lower()
    status: str | None = None
    if "cancelled" in lower or "canceled" in lower:
        status = "Cancelled"
    elif "diverted" in lower:
        status = "Diverted"
    elif "landed" in lower or "arrived" in lower:
        status = "Landed"
    elif "departed" in lower or "airborne" in lower or "in flight" in lower:
        status = "Airborne"
    elif "boarding" in lower:
        status = "Boarding"
    elif (
        "delayed" in lower
        or "delay" in lower
        or "rescheduled" in lower
        or "revised" in lower
        or "pushed back" in lower
    ):
        status = "Delayed"
    elif (
        "confirmed" in lower
        or "on time" in lower
        or re.search(r"\bstatus\s*(?:is\b|[:\-])?\s*scheduled\b", lower)
    ):
        status = "Scheduled"

    delay_mins: int | None = None
    m_min = re.search(r"delay(?:ed)?\s*(?:by|of)?\s*(\d{1,3})\s*(?:min|minute|mins|minutes)", lower)
    if m_min:
        delay_mins = int(m_min.group(1))
    else:
        m_hr = re.search(r"delay(?:ed)?\s*(?:by|of)?\s*(\d+(?:\.\d+)?)\s*(?:hr|hrs|hour|hours)", lower)
        if m_hr:
            delay_mins = int(round(float(m_hr.group(1)) * 60))

    reason: str | None = None
    m_reason = re.search(
        r"(?:due to|because of|reason\s*[:\-])\s*([A-Za-z0-9\s\-/]{3,60}?)(?:\.|,|\n|$)",
        chunk,
        re.IGNORECASE,
    )
    if m_reason:
        reason = m_reason.group(1).strip()

    return status, delay_mins, reason


def _find_flight_matches(raw_text: str) -> list[re.Match[str]]:
    matches: list[re.Match[str]] = list(KNOWN_FLIGHT_RE.finditer(raw_text))
    covered = [(m.start(), m.end()) for m in matches]
    for gm in GENERIC_FLIGHT_RE.finditer(raw_text):
        # Skip if already matched by known airline regex
        if any(s <= gm.end() and gm.start() <= e for s, e in covered):
            continue
        matches.append(gm)
    matches.sort(key=lambda m: m.start())
    return matches


def _extract_effective_valid_from(chunk: str) -> tuple[tuple[int, int, str | None, str] | None, str]:
    """Extract an explicit effective/valid_from time phrase and return (time_tuple, cleaned_chunk)."""
    patterns = [
        rf"\b(?:both\s+)?(?:true|effective|valid)\s+(?:from|since)\s+({TIME_TOKEN})",
        rf"\b(?:as\s+of|effective|starting(?:\s+at)?)\s+({TIME_TOKEN})",
        rf"{DIVERTED_TO_PLACE}\s+at\s+({TIME_TOKEN})",
    ]
    extracted: tuple[int, int, str | None, str] | None = None
    cleaned = chunk
    for pat in patterns:
        m = re.search(pat, cleaned, re.IGNORECASE)
        if m:
            times = _parse_times(m.group(1))
            if times and extracted is None:
                extracted = times[0]
            # Remove only the matched time phrase (for diversion keep "diverted to XXX")
            if pat.startswith(DIVERTED_TO_PLACE):
                cleaned = re.sub(
                    rf"({DIVERTED_TO_PLACE})\s+at\s+{TIME_TOKEN}",
                    r"\1",
                    cleaned,
                    count=1,
                    flags=re.IGNORECASE,
                )
            else:
                cleaned = cleaned[: m.start()] + " " + cleaned[m.end() :]
    return extracted, cleaned


def _extract_gates(chunk: str) -> tuple[str | None, str | None]:
    # Priority 1: explicit transition "gate reassigned/changed/moved from X to Y"
    m_swap = re.search(
        r"\bgate\s+(?:reassigned|changed|moved|updated|switched)\s+from\s+[A-Z]?\d{1,3}[A-Z]?\s+to\s+([A-Z]?\d{1,3}[A-Z]?)\b",
        chunk,
        re.IGNORECASE,
    )
    if m_swap:
        return m_swap.group(1).upper(), None

    gates = re.findall(
        r"\bGate\s*(?:(?:reassigned|changed|moved|assigned)\s*to\s*|#|:)?\s*([A-Z]?\d{1,3}[A-Z]?)\b",
        chunk,
        re.IGNORECASE,
    )
    dep_gate = gates[0].upper() if len(gates) >= 1 else None
    arr_gate = gates[1].upper() if len(gates) >= 2 else None
    return dep_gate, arr_gate


def _extract_terminals(chunk: str) -> list[str]:
    matches = re.findall(
        r"\b(?:Terminal|Term\.?)\s*([A-Z0-9]{1,3})\b|\b(T[1-5][A-Z]?)\b",
        chunk,
        re.IGNORECASE,
    )
    return [f"T{(named or short).upper().lstrip('T')}" for named, short in matches]


def _split_at_diversion(chunk: str, diversion: re.Match[str]) -> tuple[str, str]:
    """Split an alert into (text about the original route, text about the diversion airport).

    The diversion part runs from "diverted to XXX" up to the next airport code named.
    """
    end = len(chunk)
    for m in re.compile(r"\b[A-Z]{3}\b").finditer(chunk, diversion.end()):
        if m.group(0) in AIRPORTS and m.group(0) not in IATA_STOPWORDS:
            end = m.start()
            break
    return chunk[: diversion.start()] + " " + chunk[end:], chunk[diversion.end() : end]


def _match_tracked_flights(
    tracked: list[dict[str, Any]], dates: list[str], *, names_flight_date: bool
) -> list[dict[str, Any]]:
    """Return the tracked flights this text could mean: one is a match, several are ambiguous.

    A tracked flight on a date in the text always wins. Otherwise `names_flight_date` says whether
    the text gives the flight a date of its own, in which case it is none of the tracked ones.
    """
    on_stated_date = [t for t in tracked if t["flight_date"] in dates]
    if on_stated_date or names_flight_date:
        return on_stated_date
    return tracked


def parse_ticket_text(
    raw_text: str,
    reference_date: str | None = None,
    known_flights: dict[str, list[dict[str, Any]]] | None = None,
) -> ParsedTicket:
    """Parse raw booking confirmation, e-ticket, or airline update text into structured legs.

    `known_flights` maps a flight number to its tracked flights, one per date. A flight whose date
    cannot be settled gets an AMBIGUOUS_FLIGHT_DATE warning and no leg.
    """
    ref_dt = (
        datetime.fromisoformat(reference_date[:10])
        if reference_date
        else datetime.now(timezone.utc)
    )
    fallback_year = ref_dt.year
    fallback_date = ref_dt.strftime("%Y-%m-%d")

    pnr = _extract_pnr(raw_text)
    eticket = _extract_eticket(raw_text)
    passengers = _extract_passengers(raw_text)
    lower_all = raw_text.lower()

    is_update = (
        any(
            kw in lower_all
            for kw in (
                "update:",
                "ops update",
                "notice:",
                "alert:",
                "urgent:",
                "correction:",
                "aircraft change",
                "gate changed",
                "gate reassigned",
                "assigned gate",
                "moved to gate",
                "new gate",
                "new departure",
                "new arrival",
                "new eta",
                "pushed back",
                "actually departed",
                "logged retroactively",
                "true from",
                "effective from",
                "effective ",
                "valid since",
                "as of ",
                "starting ",
                "delayed by",
                "delayed ",
                "rescheduled",
                "tail swap",
                "tail swapped",
                "aircraft changed",
                "diverted to",
            )
        )
        and pnr is None
        and not passengers
    )
    doc_type = "flight_update" if is_update else "booking_ticket"

    flight_matches = _find_flight_matches(raw_text)
    parsed = ParsedTicket(
        document_type=doc_type,
        pnr=pnr,
        eticket_number=eticket,
        passengers=passengers,
        raw_text=raw_text,
    )

    if not flight_matches:
        parsed.warnings.append(
            "No recognized airline flight number (e.g. 6E 2045, AI 101, EK 512, BA 117) found."
        )
        return parsed

    global_dates = _parse_date_strings(raw_text, fallback_year)
    default_date = global_dates[0] if global_dates else fallback_date
    known_map = {
        k.replace(" ", "").replace("-", "").upper(): v
        for k, v in (known_flights or {}).items()
    }

    seen_leg_keys: set[tuple[str, str]] = set()
    for idx, match in enumerate(flight_matches):
        code = match.group(1).upper()
        num = match.group(2)
        flight_number = f"{code}{num}"
        airline_info = AIRLINES.get(code, {"name": code, "icao": code})

        start = max(0, match.start() - 40) if idx == 0 else flight_matches[idx - 1].end()
        if idx > 0:
            prev_nl = raw_text.rfind("\n", flight_matches[idx - 1].end(), match.start())
            start = prev_nl + 1 if prev_nl != -1 else match.start()
        end = flight_matches[idx + 1].start() if idx + 1 < len(flight_matches) else len(raw_text)
        if idx + 1 < len(flight_matches):
            next_nl = raw_text.rfind("\n", match.end(), flight_matches[idx + 1].start())
            if next_nl != -1 and next_nl > match.end():
                end = next_nl
        chunk = raw_text[start:end]

        # 1. Extract diversion target BEFORE scanning route codes so HYD isn't mistaken for origin
        diverted_to: str | None = None
        route_chunk = chunk
        m_div = re.search(r"\bdiverted\s+to\s+([A-Z]{3})\b", chunk)
        if m_div and m_div.group(1) in AIRPORTS:
            diverted_to = m_div.group(1)
            route_chunk = chunk[: m_div.start()] + " " + chunk[m_div.end() :]

        origin, destination = _extract_route_codes(route_chunk)

        # Updates and tickets without a route describe a tracked flight: work out which date's
        chunk_dates = _parse_date_strings(chunk, fallback_year)
        own_dates = _parse_date_strings(raw_text[match.end() : end], fallback_year)
        known_info: dict[str, Any] = {}
        if doc_type == "flight_update" or (not origin and not destination):
            if doc_type == "flight_update":
                # A date before the flight number may just be when the alert was sent
                dates, names_flight_date = chunk_dates, bool(own_dates)
            else:
                dates = chunk_dates or global_dates
                names_flight_date = bool(dates)
            matches = _match_tracked_flights(
                known_map.get(flight_number, []), dates, names_flight_date=names_flight_date
            )
            if len(matches) > 1:
                warning = (
                    f"AMBIGUOUS_FLIGHT_DATE: {flight_number} is tracked on "
                    f"{', '.join(sorted(t['flight_date'] for t in matches))} and the text does not "
                    "say which one it means; nothing was changed."
                )
                if warning not in parsed.warnings:
                    parsed.warnings.append(warning)
                continue
            if matches:
                known_info = matches[0]

        if known_info:
            dep_date = known_info["flight_date"]
        elif doc_type == "flight_update" and own_dates:
            dep_date = own_dates[0]
        else:
            dep_date = chunk_dates[0] if chunk_dates else default_date
        later_dates = (
            chunk_dates[chunk_dates.index(dep_date) + 1 :] if dep_date in chunk_dates else []
        )
        arr_date = later_dates[0] if later_dates else dep_date

        leg_sig = (flight_number, dep_date)
        if leg_sig in seen_leg_keys:
            continue
        seen_leg_keys.add(leg_sig)

        # On updates, only treat extracted airport codes as route if explicitly paired; inherit known airports
        if doc_type == "flight_update":
            if origin and not destination:
                origin = None
            origin = origin or known_info.get("origin")
            destination = destination or known_info.get("destination")

        # 2. Extract effective valid_from from text BEFORE scanning flight times
        eff_time_tuple, time_chunk = _extract_effective_valid_from(chunk)

        # Detect any explicit TZ mentioned in the chunk for same-chunk fallback
        all_chunk_times = _parse_times(chunk)
        explicit_tzs = [t[2] for t in all_chunk_times if t[2] is not None]
        chunk_tz = explicit_tzs[0] if explicit_tzs else None

        leg_tz_flags: list[str] = []
        extracted_valid_from: str | None = None
        if eff_time_tuple is not None:
            eh, em, etz, eraw = eff_time_tuple
            extracted_valid_from = _resolve_time_utc(
                dep_date,
                eh,
                em,
                etz,
                airport_code=origin,
                chunk_tz_offset=chunk_tz,
                field_label="valid_from",
                raw_token=eraw,
                tz_flags=leg_tz_flags,
            )

        status, delay_mins, delay_reason = _detect_status_and_delay(chunk)

        # 3. Extract explicitly labeled actual/estimated/scheduled departure & arrival times
        act_dep_m = re.search(
            rf"(?:actually\s+)?departed\s+(?:at\s+)?({TIME_TOKEN})",
            time_chunk,
            re.IGNORECASE,
        )
        dep_label_m = re.search(
            rf"(?:new\s+|estimated\s+)?(?:dep(?:art(?:ure|s|ing)?)?|etd|std)\s*(?:pushed\s+back\s+to|moved\s+to|revised\s+to|changed\s+to|at|:|-)?\s*({TIME_TOKEN})",
            time_chunk,
            re.IGNORECASE,
        )
        arr_label_m = re.search(
            rf"(?:new\s+|estimated\s+)?(?:arr(?:iv(?:al|es|ing)?)?|eta|sta)\s*(?:pushed\s+back\s+to|moved\s+to|revised\s+to|changed\s+to|at|:|-)?\s*({TIME_TOKEN})",
            time_chunk,
            re.IGNORECASE,
        )

        act_dep_tuple = _parse_times(act_dep_m.group(1))[0] if act_dep_m else None
        dep_time_tuple = _parse_times(dep_label_m.group(1))[0] if dep_label_m else None
        arr_time_tuple = _parse_times(arr_label_m.group(1))[0] if arr_label_m else None

        if act_dep_tuple is None and dep_time_tuple is None and arr_time_tuple is None:
            pos_times = _parse_times(time_chunk)
            if len(pos_times) >= 1:
                dep_time_tuple = pos_times[0]
            if len(pos_times) >= 2:
                arr_time_tuple = pos_times[1]

        sched_dep = est_dep = act_dep = sched_arr = est_arr = None
        dep_anchor_utc: str | None = None

        if act_dep_tuple is not None:
            ah, am, atz, araw = act_dep_tuple
            act_dep = _resolve_time_utc(
                dep_date,
                ah,
                am,
                atz,
                airport_code=origin,
                chunk_tz_offset=chunk_tz,
                field_label="actual_departure",
                raw_token=araw,
                tz_flags=leg_tz_flags,
            )
            dep_anchor_utc = act_dep
            if extracted_valid_from is None and act_dep is not None:
                extracted_valid_from = act_dep

        if dep_time_tuple is not None:
            h1, m1, tz1, raw1 = dep_time_tuple
            dep_utc = _resolve_time_utc(
                dep_date,
                h1,
                m1,
                tz1,
                airport_code=origin,
                chunk_tz_offset=chunk_tz,
                field_label="departure",
                raw_token=raw1,
                tz_flags=leg_tz_flags,
            )
            if dep_utc:
                dep_anchor_utc = dep_anchor_utc or dep_utc
                if doc_type == "flight_update" or status == "Delayed":
                    est_dep = dep_utc
                else:
                    sched_dep = dep_utc

        if arr_time_tuple is not None:
            h2, m2, tz2, raw2 = arr_time_tuple
            arr_airport = diverted_to or destination or origin
            arr_utc = _resolve_time_utc(
                arr_date,
                h2,
                m2,
                tz2,
                airport_code=arr_airport,
                chunk_tz_offset=chunk_tz,
                field_label="arrival",
                raw_token=raw2,
                tz_flags=leg_tz_flags,
            )
            if arr_utc:
                if dep_anchor_utc and arr_date == dep_date and arr_utc <= dep_anchor_utc:
                    next_day = (datetime.fromisoformat(dep_date) + timedelta(days=1)).strftime(
                        "%Y-%m-%d"
                    )
                    arr_utc = _resolve_time_utc(
                        next_day,
                        h2,
                        m2,
                        tz2,
                        airport_code=arr_airport,
                        chunk_tz_offset=chunk_tz,
                        field_label="arrival",
                        raw_token=raw2,
                        tz_flags=leg_tz_flags,
                    )
                if doc_type == "flight_update" or status == "Delayed":
                    est_arr = arr_utc
                else:
                    sched_arr = arr_utc

        # Terminals & gates (gates handle both "Gate B12" and "gate reassigned from B12 to C07")
        if m_div and diverted_to:
            # The arrival side is now the diversion airport, so only text about it counts
            route_text, diversion_text = _split_at_diversion(chunk, m_div)
            dep_term = next(iter(_extract_terminals(route_text)), None)
            arr_term = next(iter(_extract_terminals(diversion_text)), None)
            dep_gate, _ = _extract_gates(route_text)
            arr_gate, _ = _extract_gates(diversion_text)
        else:
            terminals = _extract_terminals(chunk)
            dep_term = terminals[0] if len(terminals) >= 1 else None
            arr_term = terminals[1] if len(terminals) >= 2 else None
            dep_gate, arr_gate = _extract_gates(chunk)

        # Seat
        m_seat = re.search(r"\bSeat\s*[:#\-]?\s*(\d{1,2}[A-K])\b", chunk, re.IGNORECASE)
        seat = m_seat.group(1).upper() if m_seat else None

        # Cabin
        m_cabin = re.search(
            r"\b(Premium\s+Economy|Business(?:\s+Class)?|First(?:\s+Class)?|Economy)\b",
            chunk,
            re.IGNORECASE,
        )
        cabin = m_cabin.group(1).title() if m_cabin else None

        # Baggage
        m_bag = re.search(
            r"\b(\d{1,2}\s*kg(?:\s*(?:check-?in|checked|cabin))?)\b", chunk, re.IGNORECASE
        )
        baggage = m_bag.group(1) if m_bag else None

        # Aircraft tail / registration (handles "Tail: VT-ALN" and "tail swapped to VT-ANX")
        m_tail = re.search(
            r"\b(?:Tail|Aircraft|Reg(?:istration)?)\s*(?:swapped\s+to|changed\s+to|assigned\s+to|:|#|-)?\s*([A-Z]{1,2}-[A-Z0-9]{3,5}|N\d{1,5}[A-Z]{0,2})\b",
            chunk,
            re.IGNORECASE,
        )
        tail = m_tail.group(1).upper() if m_tail else None

        dist = haversine_km(origin, destination) if origin and destination else None

        for flag in leg_tz_flags:
            parsed.timezone_flags.append(flag)
            parsed.warnings.append(flag)

        parsed.legs.append(
            ParsedLeg(
                flight_number=flight_number,
                airline_code=code,
                airline_name=airline_info["name"],
                callsign=flight_number_to_callsign(flight_number),
                flight_date=dep_date,
                origin=origin,
                destination=destination,
                scheduled_departure=sched_dep,
                scheduled_arrival=sched_arr,
                estimated_departure=est_dep,
                estimated_arrival=est_arr,
                actual_departure=act_dep,
                diverted_to=diverted_to,
                departure_terminal=dep_term,
                arrival_terminal=arr_term,
                departure_gate=dep_gate,
                arrival_gate=arr_gate,
                seat=seat,
                cabin_class=cabin,
                baggage=baggage,
                aircraft_tail=tail,
                status=status,
                delay_minutes=delay_mins,
                delay_reason=delay_reason,
                distance_km=dist,
                extracted_valid_from=extracted_valid_from,
                valid_from_unresolved=(
                    eff_time_tuple is not None and extracted_valid_from is None
                ),
                timezone_flags=leg_tz_flags,
            )
        )

    return parsed
