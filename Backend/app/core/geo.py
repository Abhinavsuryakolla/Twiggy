CITY_DEFAULT_COORDS: dict[str, tuple[float, float]] = {
    "bengaluru": (12.9716, 77.5946),
    "mumbai": (19.0760, 72.8777),
    "delhi": (28.6139, 77.2090),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "pune": (18.5204, 73.8567),
}

_FALLBACK_COORDS: tuple[float, float] = CITY_DEFAULT_COORDS["bengaluru"]


def get_city_coords(city: str) -> tuple[float, float]:
    """Return realistic city-center (lat, lng) for a city, with safe fallback."""
    if not city:
        return _FALLBACK_COORDS
    return CITY_DEFAULT_COORDS.get(city.strip().lower(), _FALLBACK_COORDS)
