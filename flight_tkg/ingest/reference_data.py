"""Reference lookup tables for airlines (IATA -> ICAO) and major airports."""

from __future__ import annotations

import math
from typing import Any

# IATA 2-char -> Airline Name & ICAO 3-char callsign prefix (for live ADS-B matching)
AIRLINES: dict[str, dict[str, str]] = {
    "6E": {"name": "IndiGo", "icao": "IGO"},
    "AI": {"name": "Air India", "icao": "AIC"},
    "IX": {"name": "Air India Express", "icao": "AXB"},
    "QP": {"name": "Akasa Air", "icao": "AKJ"},
    "SG": {"name": "SpiceJet", "icao": "SEJ"},
    "UK": {"name": "Vistara", "icao": "VTI"},
    "9I": {"name": "Alliance Air", "icao": "LLR"},
    "EK": {"name": "Emirates", "icao": "UAE"},
    "QR": {"name": "Qatar Airways", "icao": "QTR"},
    "EY": {"name": "Etihad Airways", "icao": "ETD"},
    "FZ": {"name": "flydubai", "icao": "FDB"},
    "G9": {"name": "Air Arabia", "icao": "ABY"},
    "WY": {"name": "Oman Air", "icao": "OMA"},
    "SV": {"name": "Saudia", "icao": "SVA"},
    "GF": {"name": "Gulf Air", "icao": "GFA"},
    "KU": {"name": "Kuwait Airways", "icao": "KAC"},
    "BA": {"name": "British Airways", "icao": "BAW"},
    "VS": {"name": "Virgin Atlantic", "icao": "VIR"},
    "LH": {"name": "Lufthansa", "icao": "DLH"},
    "LX": {"name": "SWISS", "icao": "SWR"},
    "OS": {"name": "Austrian Airlines", "icao": "AUA"},
    "AF": {"name": "Air France", "icao": "AFR"},
    "KL": {"name": "KLM", "icao": "KLM"},
    "TK": {"name": "Turkish Airlines", "icao": "THY"},
    "IB": {"name": "Iberia", "icao": "IBE"},
    "AZ": {"name": "ITA Airways", "icao": "ITY"},
    "SK": {"name": "SAS", "icao": "SAS"},
    "AY": {"name": "Finnair", "icao": "FIN"},
    "FR": {"name": "Ryanair", "icao": "RYR"},
    "U2": {"name": "easyJet", "icao": "EZY"},
    "SQ": {"name": "Singapore Airlines", "icao": "SIA"},
    "TR": {"name": "Scoot", "icao": "TGW"},
    "MH": {"name": "Malaysia Airlines", "icao": "MAS"},
    "AK": {"name": "AirAsia", "icao": "AXM"},
    "TG": {"name": "Thai Airways", "icao": "THA"},
    "CX": {"name": "Cathay Pacific", "icao": "CPA"},
    "NH": {"name": "ANA", "icao": "ANA"},
    "JL": {"name": "Japan Airlines", "icao": "JAL"},
    "KE": {"name": "Korean Air", "icao": "KAL"},
    "OZ": {"name": "Asiana Airlines", "icao": "AAR"},
    "VN": {"name": "Vietnam Airlines", "icao": "HVN"},
    "QF": {"name": "Qantas", "icao": "QFA"},
    "NZ": {"name": "Air New Zealand", "icao": "ANZ"},
    "UA": {"name": "United Airlines", "icao": "UAL"},
    "DL": {"name": "Delta Air Lines", "icao": "DAL"},
    "AA": {"name": "American Airlines", "icao": "AAL"},
    "WN": {"name": "Southwest Airlines", "icao": "SWA"},
    "B6": {"name": "JetBlue", "icao": "JBU"},
    "AS": {"name": "Alaska Airlines", "icao": "ASA"},
    "NK": {"name": "Spirit Airlines", "icao": "NKS"},
    "F9": {"name": "Frontier Airlines", "icao": "FFT"},
    "AC": {"name": "Air Canada", "icao": "ACA"},
    "WS": {"name": "WestJet", "icao": "WJA"},
    "AM": {"name": "Aeromexico", "icao": "AMX"},
    "LA": {"name": "LATAM Airlines", "icao": "LAN"},
    "ET": {"name": "Ethiopian Airlines", "icao": "ETH"},
    "MS": {"name": "EgyptAir", "icao": "MSR"},
    "UL": {"name": "SriLankan Airlines", "icao": "ALK"},
}

AIRPORTS: dict[str, dict[str, Any]] = {
    # India
    "DEL": {"name": "Indira Gandhi Intl", "city": "New Delhi", "country": "IN", "lat": 28.5562, "lon": 77.1000, "tz": "+05:30"},
    "BOM": {"name": "Chhatrapati Shivaji Maharaj Intl", "city": "Mumbai", "country": "IN", "lat": 19.0896, "lon": 72.8656, "tz": "+05:30"},
    "BLR": {"name": "Kempegowda Intl", "city": "Bengaluru", "country": "IN", "lat": 13.1986, "lon": 77.7066, "tz": "+05:30"},
    "HYD": {"name": "Rajiv Gandhi Intl", "city": "Hyderabad", "country": "IN", "lat": 17.2403, "lon": 78.4294, "tz": "+05:30"},
    "MAA": {"name": "Chennai Intl", "city": "Chennai", "country": "IN", "lat": 12.9941, "lon": 80.1709, "tz": "+05:30"},
    "CCU": {"name": "Netaji Subhas Chandra Bose Intl", "city": "Kolkata", "country": "IN", "lat": 22.6547, "lon": 88.4467, "tz": "+05:30"},
    "AMD": {"name": "Sardar Vallabhbhai Patel Intl", "city": "Ahmedabad", "country": "IN", "lat": 23.0772, "lon": 72.6347, "tz": "+05:30"},
    "COK": {"name": "Cochin Intl", "city": "Kochi", "country": "IN", "lat": 10.1520, "lon": 76.4019, "tz": "+05:30"},
    "GOI": {"name": "Goa Dabolim", "city": "Goa", "country": "IN", "lat": 15.3808, "lon": 73.8314, "tz": "+05:30"},
    "GOX": {"name": "Manohar Intl (Mopa)", "city": "Goa", "country": "IN", "lat": 15.7311, "lon": 73.8689, "tz": "+05:30"},
    "PNQ": {"name": "Pune Intl", "city": "Pune", "country": "IN", "lat": 18.5822, "lon": 73.9197, "tz": "+05:30"},
    "JAI": {"name": "Jaipur Intl", "city": "Jaipur", "country": "IN", "lat": 26.8242, "lon": 75.8122, "tz": "+05:30"},
    "LKO": {"name": "Chaudhary Charan Singh Intl", "city": "Lucknow", "country": "IN", "lat": 26.7606, "lon": 80.8893, "tz": "+05:30"},
    "ATQ": {"name": "Sri Guru Ram Dass Jee Intl", "city": "Amritsar", "country": "IN", "lat": 31.7096, "lon": 74.7973, "tz": "+05:30"},
    "IXC": {"name": "Shaheed Bhagat Singh Intl", "city": "Chandigarh", "country": "IN", "lat": 30.6735, "lon": 76.7885, "tz": "+05:30"},
    "TRV": {"name": "Thiruvananthapuram Intl", "city": "Thiruvananthapuram", "country": "IN", "lat": 8.4821, "lon": 76.9201, "tz": "+05:30"},
    "PAT": {"name": "Jay Prakash Narayan Intl", "city": "Patna", "country": "IN", "lat": 25.5913, "lon": 85.0880, "tz": "+05:30"},
    "BBI": {"name": "Biju Patnaik Intl", "city": "Bhubaneswar", "country": "IN", "lat": 20.2444, "lon": 85.8178, "tz": "+05:30"},
    "GAU": {"name": "Lokpriya Gopinath Bordoloi Intl", "city": "Guwahati", "country": "IN", "lat": 26.1061, "lon": 91.5859, "tz": "+05:30"},
    "SXR": {"name": "Sheikh ul-Alam Intl", "city": "Srinagar", "country": "IN", "lat": 33.9871, "lon": 74.7742, "tz": "+05:30"},
    "IXB": {"name": "Bagdogra", "city": "Siliguri", "country": "IN", "lat": 26.6812, "lon": 88.3286, "tz": "+05:30"},
    "NAG": {"name": "Dr. Babasaheb Ambedkar Intl", "city": "Nagpur", "country": "IN", "lat": 21.0922, "lon": 79.0472, "tz": "+05:30"},
    "IDR": {"name": "Devi Ahilya Bai Holkar", "city": "Indore", "country": "IN", "lat": 22.7217, "lon": 75.8011, "tz": "+05:30"},
    "VNS": {"name": "Lal Bahadur Shastri Intl", "city": "Varanasi", "country": "IN", "lat": 25.4524, "lon": 82.8593, "tz": "+05:30"},
    "CJB": {"name": "Coimbatore Intl", "city": "Coimbatore", "country": "IN", "lat": 11.0300, "lon": 77.0434, "tz": "+05:30"},
    "VTZ": {"name": "Visakhapatnam", "city": "Visakhapatnam", "country": "IN", "lat": 17.7212, "lon": 83.2245, "tz": "+05:30"},
    "IXE": {"name": "Mangaluru Intl", "city": "Mangaluru", "country": "IN", "lat": 12.9613, "lon": 74.8901, "tz": "+05:30"},
    "STV": {"name": "Surat", "city": "Surat", "country": "IN", "lat": 21.1141, "lon": 72.7418, "tz": "+05:30"},
    "IXR": {"name": "Birsa Munda", "city": "Ranchi", "country": "IN", "lat": 23.3143, "lon": 85.3217, "tz": "+05:30"},
    "DED": {"name": "Jolly Grant", "city": "Dehradun", "country": "IN", "lat": 30.1897, "lon": 78.1803, "tz": "+05:30"},
    "UDR": {"name": "Maharana Pratap", "city": "Udaipur", "country": "IN", "lat": 24.6177, "lon": 73.8961, "tz": "+05:30"},
    # Middle East
    "DXB": {"name": "Dubai Intl", "city": "Dubai", "country": "AE", "lat": 25.2532, "lon": 55.3657, "tz": "+04:00"},
    "AUH": {"name": "Zayed Intl", "city": "Abu Dhabi", "country": "AE", "lat": 24.4330, "lon": 54.6511, "tz": "+04:00"},
    "SHJ": {"name": "Sharjah Intl", "city": "Sharjah", "country": "AE", "lat": 25.3286, "lon": 55.5172, "tz": "+04:00"},
    "DOH": {"name": "Hamad Intl", "city": "Doha", "country": "QA", "lat": 25.2731, "lon": 51.6081, "tz": "+03:00"},
    "MCT": {"name": "Muscat Intl", "city": "Muscat", "country": "OM", "lat": 23.5933, "lon": 58.2844, "tz": "+04:00"},
    "RUH": {"name": "King Khalid Intl", "city": "Riyadh", "country": "SA", "lat": 24.9576, "lon": 46.6988, "tz": "+03:00"},
    "JED": {"name": "King Abdulaziz Intl", "city": "Jeddah", "country": "SA", "lat": 21.6796, "lon": 39.1565, "tz": "+03:00"},
    "BAH": {"name": "Bahrain Intl", "city": "Manama", "country": "BH", "lat": 26.2708, "lon": 50.6336, "tz": "+03:00"},
    "KWI": {"name": "Kuwait Intl", "city": "Kuwait City", "country": "KW", "lat": 29.2266, "lon": 47.9689, "tz": "+03:00"},
    # Asia-Pacific
    "SIN": {"name": "Singapore Changi", "city": "Singapore", "country": "SG", "lat": 1.3644, "lon": 103.9915, "tz": "+08:00"},
    "KUL": {"name": "Kuala Lumpur Intl", "city": "Kuala Lumpur", "country": "MY", "lat": 2.7456, "lon": 101.7099, "tz": "+08:00"},
    "BKK": {"name": "Suvarnabhumi", "city": "Bangkok", "country": "TH", "lat": 13.6900, "lon": 100.7501, "tz": "+07:00"},
    "DMK": {"name": "Don Mueang", "city": "Bangkok", "country": "TH", "lat": 13.9126, "lon": 100.6068, "tz": "+07:00"},
    "HKT": {"name": "Phuket Intl", "city": "Phuket", "country": "TH", "lat": 8.1132, "lon": 98.3169, "tz": "+07:00"},
    "HKG": {"name": "Hong Kong Intl", "city": "Hong Kong", "country": "HK", "lat": 22.3080, "lon": 113.9185, "tz": "+08:00"},
    "NRT": {"name": "Narita Intl", "city": "Tokyo", "country": "JP", "lat": 35.7720, "lon": 140.3929, "tz": "+09:00"},
    "HND": {"name": "Haneda", "city": "Tokyo", "country": "JP", "lat": 35.5494, "lon": 139.7798, "tz": "+09:00"},
    "ICN": {"name": "Incheon Intl", "city": "Seoul", "country": "KR", "lat": 37.4602, "lon": 126.4407, "tz": "+09:00"},
    "TPE": {"name": "Taoyuan Intl", "city": "Taipei", "country": "TW", "lat": 25.0797, "lon": 121.2342, "tz": "+08:00"},
    "CMB": {"name": "Bandaranaike Intl", "city": "Colombo", "country": "LK", "lat": 7.1808, "lon": 79.8841, "tz": "+05:30"},
    "KTM": {"name": "Tribhuvan Intl", "city": "Kathmandu", "country": "NP", "lat": 27.6966, "lon": 85.3591, "tz": "+05:45"},
    "DAC": {"name": "Hazrat Shahjalal Intl", "city": "Dhaka", "country": "BD", "lat": 23.8433, "lon": 90.3978, "tz": "+06:00"},
    "MLE": {"name": "Velana Intl", "city": "Male", "country": "MV", "lat": 4.1918, "lon": 73.5291, "tz": "+05:00"},
    "DPS": {"name": "Ngurah Rai Intl", "city": "Bali", "country": "ID", "lat": -8.7482, "lon": 115.1672, "tz": "+08:00"},
    "CGK": {"name": "Soekarno-Hatta Intl", "city": "Jakarta", "country": "ID", "lat": -6.1256, "lon": 106.6559, "tz": "+07:00"},
    "SGN": {"name": "Tan Son Nhat", "city": "Ho Chi Minh City", "country": "VN", "lat": 10.8188, "lon": 106.6519, "tz": "+07:00"},
    "HAN": {"name": "Noi Bai Intl", "city": "Hanoi", "country": "VN", "lat": 21.2212, "lon": 105.8072, "tz": "+07:00"},
    "SYD": {"name": "Sydney Kingsford Smith", "city": "Sydney", "country": "AU", "lat": -33.9399, "lon": 151.1753, "tz": "+11:00"},
    "MEL": {"name": "Melbourne", "city": "Melbourne", "country": "AU", "lat": -37.6690, "lon": 144.8410, "tz": "+11:00"},
    # Europe
    "LHR": {"name": "London Heathrow", "city": "London", "country": "GB", "lat": 51.4700, "lon": -0.4543, "tz": "+00:00"},
    "LGW": {"name": "London Gatwick", "city": "London", "country": "GB", "lat": 51.1537, "lon": -0.1821, "tz": "+00:00"},
    "MAN": {"name": "Manchester", "city": "Manchester", "country": "GB", "lat": 53.3537, "lon": -2.2750, "tz": "+00:00"},
    "CDG": {"name": "Paris Charles de Gaulle", "city": "Paris", "country": "FR", "lat": 49.0097, "lon": 2.5479, "tz": "+01:00"},
    "AMS": {"name": "Amsterdam Schiphol", "city": "Amsterdam", "country": "NL", "lat": 52.3105, "lon": 4.7683, "tz": "+01:00"},
    "FRA": {"name": "Frankfurt", "city": "Frankfurt", "country": "DE", "lat": 50.0379, "lon": 8.5622, "tz": "+01:00"},
    "MUC": {"name": "Munich", "city": "Munich", "country": "DE", "lat": 48.3537, "lon": 11.7750, "tz": "+01:00"},
    "ZRH": {"name": "Zurich", "city": "Zurich", "country": "CH", "lat": 47.4647, "lon": 8.5492, "tz": "+01:00"},
    "IST": {"name": "Istanbul Airport", "city": "Istanbul", "country": "TR", "lat": 41.2753, "lon": 28.7519, "tz": "+03:00"},
    "MAD": {"name": "Madrid Barajas", "city": "Madrid", "country": "ES", "lat": 40.4983, "lon": -3.5676, "tz": "+01:00"},
    "BCN": {"name": "Barcelona El Prat", "city": "Barcelona", "country": "ES", "lat": 41.2974, "lon": 2.0833, "tz": "+01:00"},
    "FCO": {"name": "Rome Fiumicino", "city": "Rome", "country": "IT", "lat": 41.8003, "lon": 12.2389, "tz": "+01:00"},
    "MXP": {"name": "Milan Malpensa", "city": "Milan", "country": "IT", "lat": 45.6301, "lon": 8.7255, "tz": "+01:00"},
    "VIE": {"name": "Vienna Intl", "city": "Vienna", "country": "AT", "lat": 48.1103, "lon": 16.5697, "tz": "+01:00"},
    "DUB": {"name": "Dublin", "city": "Dublin", "country": "IE", "lat": 53.4213, "lon": -6.2701, "tz": "+00:00"},
    "CPH": {"name": "Copenhagen", "city": "Copenhagen", "country": "DK", "lat": 55.6180, "lon": 12.6508, "tz": "+01:00"},
    "ARN": {"name": "Stockholm Arlanda", "city": "Stockholm", "country": "SE", "lat": 59.6519, "lon": 17.9186, "tz": "+01:00"},
    "HEL": {"name": "Helsinki Vantaa", "city": "Helsinki", "country": "FI", "lat": 60.3172, "lon": 24.9633, "tz": "+02:00"},
    # North America
    "JFK": {"name": "John F. Kennedy Intl", "city": "New York", "country": "US", "lat": 40.6413, "lon": -73.7781, "tz": "-05:00"},
    "EWR": {"name": "Newark Liberty Intl", "city": "Newark", "country": "US", "lat": 40.6895, "lon": -74.1745, "tz": "-05:00"},
    "LGA": {"name": "LaGuardia", "city": "New York", "country": "US", "lat": 40.7769, "lon": -73.8740, "tz": "-05:00"},
    "BOS": {"name": "Boston Logan", "city": "Boston", "country": "US", "lat": 42.3656, "lon": -71.0096, "tz": "-05:00"},
    "IAD": {"name": "Washington Dulles", "city": "Washington DC", "country": "US", "lat": 38.9531, "lon": -77.4565, "tz": "-05:00"},
    "ORD": {"name": "Chicago O'Hare", "city": "Chicago", "country": "US", "lat": 41.9742, "lon": -87.9073, "tz": "-06:00"},
    "ATL": {"name": "Hartsfield-Jackson", "city": "Atlanta", "country": "US", "lat": 33.6407, "lon": -84.4277, "tz": "-05:00"},
    "MIA": {"name": "Miami Intl", "city": "Miami", "country": "US", "lat": 25.7959, "lon": -80.2870, "tz": "-05:00"},
    "DFW": {"name": "Dallas/Fort Worth", "city": "Dallas", "country": "US", "lat": 32.8998, "lon": -97.0403, "tz": "-06:00"},
    "IAH": {"name": "George Bush Intercontinental", "city": "Houston", "country": "US", "lat": 29.9902, "lon": -95.3368, "tz": "-06:00"},
    "DEN": {"name": "Denver Intl", "city": "Denver", "country": "US", "lat": 39.8561, "lon": -104.6737, "tz": "-07:00"},
    "LAX": {"name": "Los Angeles Intl", "city": "Los Angeles", "country": "US", "lat": 33.9416, "lon": -118.4085, "tz": "-08:00"},
    "SFO": {"name": "San Francisco Intl", "city": "San Francisco", "country": "US", "lat": 37.6213, "lon": -122.3790, "tz": "-08:00"},
    "SEA": {"name": "Seattle-Tacoma", "city": "Seattle", "country": "US", "lat": 47.4502, "lon": -122.3088, "tz": "-08:00"},
    "LAS": {"name": "Harry Reid Intl", "city": "Las Vegas", "country": "US", "lat": 36.0840, "lon": -115.1537, "tz": "-08:00"},
    "YYZ": {"name": "Toronto Pearson", "city": "Toronto", "country": "CA", "lat": 43.6777, "lon": -79.6248, "tz": "-05:00"},
    "YVR": {"name": "Vancouver Intl", "city": "Vancouver", "country": "CA", "lat": 49.1967, "lon": -123.1815, "tz": "-08:00"},
    "YUL": {"name": "Montreal Trudeau", "city": "Montreal", "country": "CA", "lat": 45.4706, "lon": -73.7408, "tz": "-05:00"},
    # City-name synonyms handled dynamically
}

CITY_TO_IATA: dict[str, str] = {
    info["city"].lower(): code for code, info in AIRPORTS.items()
}
CITY_TO_IATA.update(
    {
        "delhi": "DEL",
        "bangalore": "BLR",
        "bombay": "BOM",
        "calcutta": "CCU",
        "madras": "MAA",
        "trivandrum": "TRV",
        "cochin": "COK",
        "new york": "JFK",
        "london": "LHR",
        "tokyo": "HND",
        "dubai": "DXB",
        "singapore": "SIN",
        "mumbai": "BOM",
        "bengaluru": "BLR",
        "hyderabad": "HYD",
        "chennai": "MAA",
        "kolkata": "CCU",
        "pune": "PNQ",
        "goa": "GOI",
        "jaipur": "JAI",
        "ahmedabad": "AMD",
        "lucknow": "LKO",
        "doha": "DOH",
        "abu dhabi": "AUH",
        "paris": "CDG",
        "frankfurt": "FRA",
        "amsterdam": "AMS",
        "san francisco": "SFO",
        "los angeles": "LAX",
        "chicago": "ORD",
        "toronto": "YYZ",
    }
)


def flight_number_to_callsign(flight_number: str) -> str | None:
    """Convert IATA flight number (e.g. '6E 2045' or 'AI-101') to ICAO ADS-B callsign ('IGO2045')."""
    clean = flight_number.replace(" ", "").replace("-", "").upper()
    if len(clean) < 3:
        return None
    prefix = clean[:2]
    num = clean[2:].lstrip("0") or "0"
    airline = AIRLINES.get(prefix)
    if not airline:
        return clean
    return f"{airline['icao']}{num}"


def haversine_km(origin_code: str, dest_code: str) -> float | None:
    a = AIRPORTS.get(origin_code.upper())
    b = AIRPORTS.get(dest_code.upper())
    if not a or not b:
        return None
    r = 6371.0
    lat1, lon1 = math.radians(a["lat"]), math.radians(a["lon"])
    lat2, lon2 = math.radians(b["lat"]), math.radians(b["lon"])
    dlat = lat2 - lat1
    dlon = lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(h)), 1)
