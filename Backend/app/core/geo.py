import math

CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

_FALLBACK_COORDS: tuple[float, float] = CITY_DEFAULT_COORDS["bengaluru"]
_EARTH_RADIUS_KM = 6371.0


def get_city_coords(city: str) -> tuple[float, float]:
    """Return realistic city-center (lat, lng) for a city, with safe fallback."""
    if not city:
        return _FALLBACK_COORDS
    return CITY_DEFAULT_COORDS.get(city.strip().lower(), _FALLBACK_COORDS)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Compute great-circle distance in kilometers rounded to 2 decimal places."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return round(_EARTH_RADIUS_KM * c, 2)


def estimate_travel_minutes(distance_km: float) -> int:
    """Estimate travel time at 20 km/h city average plus a 5-minute handoff buffer."""
    safe_distance = max(0.0, distance_km)
    return math.ceil((safe_distance / 20.0) * 60.0) + 5


def estimate_eta_minutes(prep_minutes: int, distance_km: float) -> int:
    """Compute total delivery ETA from prep time and distance."""
    return prep_minutes + estimate_travel_minutes(distance_km)
