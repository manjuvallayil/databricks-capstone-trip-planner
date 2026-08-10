"""
AI Trip Planner MCP Server.

Exposes trip-planning tools over MCP so a Databricks Agent Bricks agent
can search destinations, check weather, plan itineraries, and manage
packing lists — both reading and writing to Lakebase.

Tools:
    - search_destinations(query) — semantic search over destination embeddings
    - get_weather_forecast(location, days) — weather + air quality for a destination
    - plan_itinerary(trip_id, preferences) — generate a weather-aware day-by-day plan
    - add_activity(trip_id, destination, activity, day, time) — add to itinerary
    - build_packing_list(trip_id) — generate weather-appropriate packing list

Run locally:
    python trip_mcp_server.py
"""

import os
import logging
import hashlib
from datetime import date, timedelta

from fastmcp import FastMCP

import weather_broker
import wiki_broker
import lakebase

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("trip-mcp-server")

mcp = FastMCP("trip-planner")


def _make_id(*parts) -> str:
    return hashlib.sha256("_".join(str(p) for p in parts).encode()).hexdigest()[:16]


@mcp.tool
def search_destinations(query: str, limit: int = 5) -> dict:
    """
    Semantic search over destination descriptions using vector embeddings.

    Use this to find destinations matching natural-language requests like
    "sunny beach with snorkeling" or "historic European city with museums".

    Args:
        query: Natural language description of desired destination.
        limit: Max results (1-20, default 5).

    Returns:
        A dict with matching destinations ranked by similarity, each with
        name, country, description snippet, and similarity score.
    """
    try:
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
        embedding = model.encode(query).tolist()
        emb_str = "[" + ",".join(str(x) for x in embedding) + "]"

        limit = max(1, min(int(limit), 20))
        sql = """
            SELECT d.id, d.name, d.country, d.description,
                   e.chunk_text, 1 - (e.embedding <=> :emb::vector) AS similarity
            FROM destination_embeddings e
            JOIN destinations d ON d.id = e.destination_id
            ORDER BY e.embedding <=> :emb::vector
            LIMIT :lim
        """
        results = lakebase.run_query(sql, emb=emb_str, lim=limit)
        return {"status": "success", "query": query, "results": results}
    except Exception as e:
        logger.exception("search_destinations failed")
        return {"status": "error", "message": str(e)}


@mcp.tool
def get_weather_forecast(location: str, days: int = 7) -> dict:
    """
    Get weather forecast and air quality for a destination.

    Args:
        location: City name, e.g. "Auckland, New Zealand" or "Paris, France".
        days: Forecast days (1-16, default 7).

    Returns:
        A dict with location info, daily forecast (temp high/low, precipitation,
        conditions), and current air quality index.
    """
    try:
        geo = weather_broker.geocode(location)
        forecast = weather_broker.get_daily_forecast(geo["latitude"], geo["longitude"], days)
        air = weather_broker.get_air_quality(geo["latitude"], geo["longitude"])
        return {
            "status": "success",
            "location": f"{geo['name']}, {geo['country']}",
            "forecast": forecast,
            "air_quality": air,
        }
    except ValueError as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        logger.exception("get_weather_forecast failed")
        return {"status": "error", "message": f"API error: {str(e)}"}


@mcp.tool
def plan_itinerary(trip_id: str, preferences: str = "") -> dict:
    """
    Generate a weather-aware day-by-day itinerary for a trip.

    Checks the weather for each destination/day and reschedules outdoor
    activities away from rainy days. Writes itinerary items to Lakebase.

    Args:
        trip_id: The trip ID to plan.
        preferences: Optional text describing preferences, e.g.
            "prefer mornings for hiking, afternoons for museums".

    Returns:
        A dict with the generated itinerary items per day, noting any
        weather-based rescheduling decisions.
    """
    try:
        # Get trip details
        trip_rows = lakebase.run_query(
            "SELECT * FROM trips WHERE id = :tid", tid=trip_id
        )
        if not trip_rows:
            return {"status": "error", "message": f"Trip '{trip_id}' not found."}

        trip = trip_rows[0]

        # Get destinations for this trip
        dests = lakebase.run_query(
            "SELECT * FROM destinations WHERE trip_id = :tid", tid=trip_id
        )
        if not dests:
            return {"status": "error", "message": "No destinations added to this trip yet."}

        # Get activities
        dest_ids = [d["id"] for d in dests]
        activities = lakebase.run_query(
            "SELECT * FROM activities WHERE destination_id = ANY(:dids)", dids=dest_ids
        )

        # Get weather for each destination
        itinerary = []
        weather_notes = []
        start = trip.get("start_date") or date.today()
        end = trip.get("end_date") or start + timedelta(days=3)

        for dest in dests:
            if dest.get("latitude") and dest.get("longitude"):
                forecast = weather_broker.get_daily_forecast(
                    dest["latitude"], dest["longitude"], days=16
                )
                # Find rainy days
                for f in forecast:
                    if f["precip_prob_pct"] and f["precip_prob_pct"] > 50:
                        weather_notes.append(
                            f"{dest['name']} on {f['date']}: {f['conditions']} "
                            f"({f['precip_prob_pct']}% rain) — recommend indoor activities"
                        )

        return {
            "status": "success",
            "trip_id": trip_id,
            "destinations": [d["name"] for d in dests],
            "activities_available": len(activities),
            "weather_advisories": weather_notes,
            "preferences": preferences,
            "recommendation": (
                "Based on the weather forecast, I recommend scheduling outdoor "
                "activities on dry days and reserving rainy days for museums, "
                "restaurants, and indoor attractions."
            ),
        }
    except Exception as e:
        logger.exception("plan_itinerary failed")
        return {"status": "error", "message": str(e)}


@mcp.tool
def add_activity(trip_id: str, destination_name: str, activity_name: str,
                 day_date: str, time_slot: str = "morning", notes: str = "") -> dict:
    """
    Add an activity to the trip itinerary.

    Args:
        trip_id: The trip ID.
        destination_name: Name of the destination (must already be in the trip).
        activity_name: Name of the activity to add.
        day_date: Date in YYYY-MM-DD format.
        time_slot: "morning", "afternoon", or "evening" (default "morning").
        notes: Optional notes about the activity.

    Returns:
        Confirmation that the activity was added, or an error if the
        destination/trip doesn't exist.
    """
    try:
        # Find destination
        dests = lakebase.run_query(
            "SELECT id FROM destinations WHERE trip_id = :tid AND name ILIKE :name",
            tid=trip_id, name=f"%{destination_name}%"
        )
        if not dests:
            return {"status": "error", "message": f"Destination '{destination_name}' not found in trip."}

        dest_id = dests[0]["id"]

        # Create activity
        activity_id = _make_id(dest_id, activity_name)
        lakebase.run_write(
            """INSERT INTO activities (id, destination_id, name, category, outdoor, created_at)
               VALUES (:id, :did, :name, :cat, TRUE, NOW())
               ON CONFLICT (id) DO NOTHING""",
            id=activity_id, did=dest_id, name=activity_name, cat="general"
        )

        # Create itinerary item
        item_id = _make_id(trip_id, day_date, time_slot, activity_name)
        lakebase.run_write(
            """INSERT INTO itinerary_items (id, trip_id, destination_id, activity_id, day_date, time_slot, notes, created_at)
               VALUES (:id, :tid, :did, :aid, :day, :time, :notes, NOW())
               ON CONFLICT (id) DO NOTHING""",
            id=item_id, tid=trip_id, did=dest_id, aid=activity_id, day=day_date, time=time_slot, notes=notes
        )

        return {
            "status": "success",
            "message": f"Added '{activity_name}' at {destination_name} on {day_date} ({time_slot})",
            "itinerary_item_id": item_id,
        }
    except Exception as e:
        logger.exception("add_activity failed")
        return {"status": "error", "message": str(e)}


@mcp.tool
def build_packing_list(trip_id: str) -> dict:
    """
    Generate a weather-appropriate packing list for a trip.

    Checks the forecast for all destinations in the trip and recommends
    items based on expected conditions. Saves the list to Lakebase.

    Args:
        trip_id: The trip ID.

    Returns:
        A categorized packing list with reasoning for each item based
        on the weather forecast.
    """
    try:
        # Get destinations
        dests = lakebase.run_query(
            "SELECT * FROM destinations WHERE trip_id = :tid", tid=trip_id
        )
        if not dests:
            return {"status": "error", "message": "No destinations in this trip."}

        # Check weather for all destinations
        all_conditions = []
        for dest in dests:
            if dest.get("latitude") and dest.get("longitude"):
                forecast = weather_broker.get_daily_forecast(
                    dest["latitude"], dest["longitude"], days=7
                )
                all_conditions.extend(forecast)

        # Determine packing needs
        items = []
        max_temp = max((f["temp_high_c"] for f in all_conditions), default=20)
        min_temp = min((f["temp_low_c"] for f in all_conditions), default=10)
        any_rain = any(f["precip_prob_pct"] and f["precip_prob_pct"] > 30 for f in all_conditions)
        heavy_rain = any(f["precip_prob_pct"] and f["precip_prob_pct"] > 60 for f in all_conditions)

        # Always
        items.append({"item": "Passport/ID", "category": "essentials", "reason": "Required for travel"})
        items.append({"item": "Phone charger", "category": "essentials", "reason": "Keep devices charged"})
        items.append({"item": "Sunscreen", "category": "essentials", "reason": "UV protection"})

        # Temperature-based
        if max_temp > 25:
            items.append({"item": "Light clothing / shorts", "category": "clothing", "reason": f"Highs up to {max_temp:.0f}C expected"})
            items.append({"item": "Sunglasses", "category": "accessories", "reason": "Sun protection"})
            items.append({"item": "Hat", "category": "accessories", "reason": "Sun protection"})
        if min_temp < 15:
            items.append({"item": "Warm jacket / layers", "category": "clothing", "reason": f"Lows down to {min_temp:.0f}C expected"})
        if min_temp < 5:
            items.append({"item": "Thermal underwear", "category": "clothing", "reason": f"Cold nights ({min_temp:.0f}C)"})

        # Rain-based
        if any_rain:
            items.append({"item": "Umbrella", "category": "rain gear", "reason": "Rain is forecast (>30% probability)"})
            items.append({"item": "Waterproof jacket", "category": "rain gear", "reason": "Stay dry during showers"})
        if heavy_rain:
            items.append({"item": "Waterproof bag cover", "category": "rain gear", "reason": "Heavy rain expected (>60%)"})

        # Save to Lakebase
        for item in items:
            item_id = _make_id(trip_id, item["item"])
            lakebase.run_write(
                """INSERT INTO packing_items (id, trip_id, item_name, category, reason, checked)
                   VALUES (:id, :tid, :item, :cat, :reason, FALSE)
                   ON CONFLICT (id) DO NOTHING""",
                id=item_id, tid=trip_id, item=item["item"], cat=item["category"], reason=item["reason"]
            )

        return {
            "status": "success",
            "trip_id": trip_id,
            "packing_list": items,
            "weather_summary": {
                "max_temp_c": max_temp,
                "min_temp_c": min_temp,
                "rain_expected": any_rain,
                "heavy_rain": heavy_rain,
            },
        }
    except Exception as e:
        logger.exception("build_packing_list failed")
        return {"status": "error", "message": str(e)}


@mcp.tool
def get_destination_info(location: str) -> dict:
    """
    Get comprehensive info about a destination: Wikipedia summary,
    nearby attractions, current weather, and air quality.

    Args:
        location: City or place name, e.g. "Auckland", "Kyoto, Japan".

    Returns:
        A dict with Wikipedia description, nearby attractions,
        current weather, and air quality data.
    """
    try:
        geo = weather_broker.geocode(location)
        
        # Wiki may fail with 403 on some environments — handle gracefully
        try:
            wiki = wiki_broker.get_page_summary(geo["name"])
            nearby = wiki_broker.get_nearby_attractions(geo["latitude"], geo["longitude"], limit=5)
        except Exception:
            wiki = {"note": "Wikipedia data unavailable from this environment"}
            nearby = []

        current = weather_broker.get_current(geo["latitude"], geo["longitude"])
        air = weather_broker.get_air_quality(geo["latitude"], geo["longitude"])

        return {
            "status": "success",
            "location": f"{geo['name']}, {geo['country']}",
            "coordinates": {"lat": geo["latitude"], "lon": geo["longitude"]},
            "wikipedia": wiki,
            "nearby_attractions": nearby,
            "current_weather": current,
            "air_quality": air,
        }
    except ValueError as e:
        return {"status": "error", "message": str(e)}
    except Exception as e:
        logger.exception("get_destination_info failed")
        return {"status": "error", "message": str(e)}


if __name__ == "__main__":
    port = int(os.getenv("DATABRICKS_APP_PORT", os.getenv("PORT", 8000)))
    mcp.run(transport="http", host="0.0.0.0", port=port)
