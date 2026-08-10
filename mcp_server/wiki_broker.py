"""
Wikimedia broker — fetches destination descriptions and nearby attractions.

Uses the Wikimedia REST API (no key required).
"""

import requests

_WIKI_API = "https://en.wikipedia.org/api/rest_v1"
_WIKI_ACTION_API = "https://en.wikipedia.org/w/api.php"

# Wikipedia requires a descriptive User-Agent to avoid 403 blocks
_HEADERS = {
    "User-Agent": "DatabricksCapstoneProject/1.0 (https://github.com/manjuvallayil/databricks-capstone-trip-planner; educational project)",
    "Accept": "application/json",
}


def get_page_summary(title: str) -> dict:
    """Get a Wikipedia page summary for a destination.

    Args:
        title: Wikipedia page title or search term (e.g. "Auckland", "Paris")

    Returns:
        dict with: title, description, extract (text summary), thumbnail_url
    """
    resp = requests.get(f"{_WIKI_API}/page/summary/{title}", headers=_HEADERS, timeout=10)
    if resp.status_code == 404:
        # Try searching
        search_result = search_pages(title, limit=1)
        if search_result:
            resp = requests.get(f"{_WIKI_API}/page/summary/{search_result[0]['title']}", headers=_HEADERS, timeout=10)
        else:
            return {"error": f"No Wikipedia page found for '{title}'"}

    if resp.status_code != 200:
        return {"error": f"Wikipedia API error: {resp.status_code}"}

    data = resp.json()
    return {
        "title": data.get("title", ""),
        "description": data.get("description", ""),
        "extract": data.get("extract", ""),
        "thumbnail_url": data.get("thumbnail", {}).get("source", ""),
    }


def search_pages(query: str, limit: int = 5) -> list[dict]:
    """Search Wikipedia for pages matching a query.

    Returns:
        List of dicts with title, description, snippet.
    """
    params = {
        "action": "query",
        "list": "search",
        "srsearch": query,
        "srlimit": limit,
        "format": "json",
    }
    resp = requests.get(_WIKI_ACTION_API, params=params, headers=_HEADERS, timeout=10)
    resp.raise_for_status()
    results = resp.json().get("query", {}).get("search", [])
    return [
        {
            "title": r["title"],
            "snippet": r.get("snippet", ""),
        }
        for r in results
    ]


def get_nearby_attractions(lat: float, lon: float, radius_m: int = 10000, limit: int = 10) -> list[dict]:
    """Find Wikipedia-documented places near a coordinate.

    Args:
        lat: Latitude
        lon: Longitude
        radius_m: Search radius in meters (max 10000)
        limit: Max results

    Returns:
        List of dicts with title, distance_m, lat, lon.
    """
    params = {
        "action": "query",
        "list": "geosearch",
        "gscoord": f"{lat}|{lon}",
        "gsradius": min(radius_m, 10000),
        "gslimit": limit,
        "format": "json",
    }
    resp = requests.get(_WIKI_ACTION_API, params=params, headers=_HEADERS, timeout=10)
    resp.raise_for_status()
    results = resp.json().get("query", {}).get("geosearch", [])
    return [
        {
            "title": r["title"],
            "distance_m": r.get("dist"),
            "latitude": r.get("lat"),
            "longitude": r.get("lon"),
        }
        for r in results
    ]
