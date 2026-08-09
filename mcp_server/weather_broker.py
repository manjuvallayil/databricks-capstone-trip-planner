"""
Weather broker — Open-Meteo API adapter.

Handles geocoding, current weather, daily forecasts, and air quality.
No API key required.
"""

import requests

_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"

_WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Depositing rime fog",
    51: "Light drizzle", 53: "Moderate drizzle", 55: "Dense drizzle",
    61: "Slight rain", 63: "Moderate rain", 65: "Heavy rain",
    71: "Slight snowfall", 73: "Moderate snowfall", 75: "Heavy snowfall",
    80: "Slight rain showers", 81: "Moderate rain showers", 82: "Violent rain showers",
    95: "Thunderstorm", 96: "Thunderstorm with slight hail", 99: "Thunderstorm with heavy hail",
}


def _weather_desc(code: int) -> str:
    return _WMO_CODES.get(code, f"Unknown (code {code})")


def geocode(location: str) -> dict:
    """Resolve location name to coordinates.

    Returns: dict with name, country, latitude, longitude, timezone.
    Raises ValueError if not found.
    """
    resp = requests.get(_GEOCODE_URL, params={"name": location, "count": 1, "language": "en"}, timeout=10)
    resp.raise_for_status()
    results = resp.json().get("results")
    if not results:
        raise ValueError(f"Could not resolve location: '{location}'")
    r = results[0]
    return {
        "name": r.get("name"),
        "country": r.get("country", ""),
        "latitude": r["latitude"],
        "longitude": r["longitude"],
        "timezone": r.get("timezone", "UTC"),
    }


def get_current(lat: float, lon: float) -> dict:
    """Get current weather conditions."""
    params = {
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,apparent_temperature,weather_code,wind_speed_10m",
    }
    resp = requests.get(_FORECAST_URL, params=params, timeout=10)
    resp.raise_for_status()
    c = resp.json()["current"]
    return {
        "temperature_c": c["temperature_2m"],
        "feels_like_c": c["apparent_temperature"],
        "humidity_pct": c["relative_humidity_2m"],
        "wind_speed_kmh": c["wind_speed_10m"],
        "conditions": _weather_desc(c["weather_code"]),
    }


def get_daily_forecast(lat: float, lon: float, days: int = 7) -> list[dict]:
    """Get multi-day daily forecast."""
    days = max(1, min(days, 16))
    params = {
        "latitude": lat, "longitude": lon,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,precipitation_sum,weather_code",
        "forecast_days": days,
    }
    resp = requests.get(_FORECAST_URL, params=params, timeout=10)
    resp.raise_for_status()
    d = resp.json()["daily"]
    return [
        {
            "date": d["time"][i],
            "temp_high_c": d["temperature_2m_max"][i],
            "temp_low_c": d["temperature_2m_min"][i],
            "precip_prob_pct": d["precipitation_probability_max"][i],
            "precip_mm": d["precipitation_sum"][i],
            "conditions": _weather_desc(d["weather_code"][i]),
        }
        for i in range(len(d["time"]))
    ]


def get_air_quality(lat: float, lon: float) -> dict:
    """Get current air quality index."""
    params = {"latitude": lat, "longitude": lon, "current": "european_aqi,us_aqi,pm2_5,uv_index"}
    resp = requests.get(_AIR_QUALITY_URL, params=params, timeout=10)
    resp.raise_for_status()
    c = resp.json().get("current", {})
    return {
        "us_aqi": c.get("us_aqi"),
        "european_aqi": c.get("european_aqi"),
        "pm2_5": c.get("pm2_5"),
        "uv_index": c.get("uv_index"),
    }
