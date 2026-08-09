"""
AI Trip Planner Frontend — Flask app with trip management UI.

Provides a web interface to:
- View and create trips
- Add destinations
- View itinerary and packing list
- Interact with the AI agent

Deploy as a Databricks App.
"""

import os
import base64
import hashlib
from datetime import datetime
from urllib.parse import urlparse

import pg8000.native
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

_SCOPE = os.environ.get("LAKEBASE_SECRET_SCOPE", "weather-vector-search")
_KEY = os.environ.get("LAKEBASE_SECRET_KEY", "lakebase-url")


def _get_lakebase_url():
    url = os.environ.get("LAKEBASE_URL")
    if url:
        return url
    from databricks.sdk import WorkspaceClient
    w = WorkspaceClient()
    secret = w.secrets.get_secret(scope=_SCOPE, key=_KEY)
    return base64.b64decode(secret.value).decode("utf-8")


def _get_conn():
    parsed = urlparse(_get_lakebase_url())
    return pg8000.native.Connection(
        host=parsed.hostname, port=parsed.port or 5432,
        database=parsed.path.lstrip('/'),
        user=parsed.username, password=parsed.password,
        ssl_context=True,
    )


def _make_id(*parts):
    return hashlib.sha256("_".join(str(p) for p in parts).encode()).hexdigest()[:16]


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/healthz")
def healthz():
    return jsonify({"status": "ok"})


@app.route("/api/trips", methods=["GET"])
def get_trips():
    conn = _get_conn()
    rows = conn.run("SELECT id, user_id, name, start_date, end_date, created_at FROM trips ORDER BY created_at DESC LIMIT 50")
    conn.close()
    cols = ["id", "user_id", "name", "start_date", "end_date", "created_at"]
    return jsonify([dict(zip(cols, [str(v) if v else v for v in row])) for row in rows])


@app.route("/api/trips", methods=["POST"])
def create_trip():
    data = request.json or {}
    name = data.get("name", "My Trip")
    user_id = data.get("user_id", "default-user")
    start_date = data.get("start_date")
    end_date = data.get("end_date")
    trip_id = _make_id(user_id, name, datetime.now().isoformat())

    # Ensure user exists
    conn = _get_conn()
    conn.run("INSERT INTO users (id, name, email) VALUES (:id, :name, :email) ON CONFLICT (id) DO NOTHING",
             id=user_id, name="Default User", email="user@example.com")
    conn.run(
        "INSERT INTO trips (id, user_id, name, start_date, end_date) VALUES (:id, :uid, :name, :sd, :ed)",
        id=trip_id, uid=user_id, name=name, sd=start_date, ed=end_date
    )
    conn.close()
    return jsonify({"id": trip_id, "name": name}), 201


@app.route("/api/trips/<trip_id>/destinations", methods=["GET"])
def get_destinations(trip_id):
    conn = _get_conn()
    rows = conn.run("SELECT id, name, country, latitude, longitude, description FROM destinations WHERE trip_id = :tid", tid=trip_id)
    conn.close()
    cols = ["id", "name", "country", "latitude", "longitude", "description"]
    return jsonify([dict(zip(cols, row)) for row in rows])


@app.route("/api/trips/<trip_id>/itinerary", methods=["GET"])
def get_itinerary(trip_id):
    conn = _get_conn()
    rows = conn.run("""
        SELECT i.id, i.day_date, i.time_slot, i.notes,
               a.name as activity_name, d.name as destination_name
        FROM itinerary_items i
        LEFT JOIN activities a ON a.id = i.activity_id
        LEFT JOIN destinations d ON d.id = i.destination_id
        WHERE i.trip_id = :tid
        ORDER BY i.day_date, i.time_slot
    """, tid=trip_id)
    conn.close()
    cols = ["id", "day_date", "time_slot", "notes", "activity_name", "destination_name"]
    return jsonify([dict(zip(cols, [str(v) if v else v for v in row])) for row in rows])


@app.route("/api/trips/<trip_id>/packing", methods=["GET"])
def get_packing(trip_id):
    conn = _get_conn()
    rows = conn.run("SELECT id, item_name, category, reason, checked FROM packing_items WHERE trip_id = :tid ORDER BY category", tid=trip_id)
    conn.close()
    cols = ["id", "item_name", "category", "reason", "checked"]
    return jsonify([dict(zip(cols, row)) for row in rows])


@app.errorhandler(Exception)
def handle_exception(err):
    status_code = getattr(err, "code", 500)
    if not isinstance(status_code, int):
        status_code = 500
    return jsonify({"error": str(err)}), status_code


if __name__ == "__main__":
    host = os.getenv("FLASK_RUN_HOST", "0.0.0.0")
    port = int(os.getenv("FLASK_RUN_PORT", 8001))
    app.run(debug=True, host=host, port=port)
