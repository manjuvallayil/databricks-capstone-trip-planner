# AI Trip & Outdoor Activity Planner — Capstone

An AI-powered trip planning application built on Databricks combining Spark data pipelines, Lakebase (Postgres + pgvector) for storage and vector search, Open-Meteo weather + Wikimedia destination APIs, a Databricks App frontend, and an MCP agent with tools that can both read and write to the database.

**GitHub Repo**: https://github.com/manjuvallayil/databricks-capstone-trip-planner

**Live Apps**:
- Frontend: https://trip-planner-app-7474645954729443.aws.databricksapps.com/
- MCP Server: https://mcp-server-trip-planner-7474645954729443.aws.databricksapps.com/

## Architecture

```
┌──────────────────────────────────────────────────────────────┐
│                    Databricks Workspace                        │
├──────────────────────────────────────────────────────────────┤
│                                                               │
│  Spark Pipeline          MCP Server App        Frontend App   │
│  (notebook)              (FastMCP)             (Flask)         │
│  - Fetch Wikimedia       - search_destinations  - Trip UI     │
│  - Embed text            - get_weather_forecast - Itinerary   │
│  - Write to LB           - plan_itinerary       - Packing     │
│                          - add_activity                       │
│                          - build_packing_list                 │
│                          - get_destination_info               │
│                                                               │
│  ┌────────────────────────────────────────────────────────┐  │
│  │         Lakebase (Postgres + pgvector)                  │  │
│  │  users, trips, destinations, activities,                │  │
│  │  itinerary_items, weather_snapshots, packing_items,     │  │
│  │  destination_embeddings (vector search)                 │  │
│  └────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────┘
              │                        │
              v                        v
     Open-Meteo API            Wikimedia API
     (weather, geocoding,      (descriptions,
      air quality)              attractions)
     No key needed             No key needed
```

## Capstone Requirements Checklist

| Requirement | Implementation |
|---|---|
| Spark data pipeline | `notebooks/ingest_destinations.py` — fetches Wikimedia data, processes with Spark, embeds, writes to Lakebase |
| Third-party API integration | Open-Meteo (weather/geocoding/air quality) + Wikimedia (destination info) |
| Unstructured data processing | Wikipedia page summaries embedded with sentence-transformers for semantic search |
| Databricks App with frontend | `frontend/` — Flask app with trip management, itinerary viewer, packing list |
| AI agent that does stuff | MCP agent with 6 tools: 3 read (search, weather, info) + 3 write (plan, add activity, packing list) |

## MCP Agent Tools

| Tool | Type | Description |
|------|------|-------------|
| `search_destinations` | READ | Semantic vector search over destination embeddings |
| `get_weather_forecast` | READ | Multi-day forecast + air quality via Open-Meteo |
| `get_destination_info` | READ | Wikipedia summary + nearby attractions + current weather |
| `plan_itinerary` | WRITE | Generate weather-aware itinerary (reschedules around rain) |
| `add_activity` | WRITE | Add activity to trip itinerary |
| `build_packing_list` | WRITE | Generate + save weather-appropriate packing list |

## Project Structure

```
databricks-capstone-trip-planner/
├── mcp_server/
│   ├── trip_mcp_server.py       # FastMCP server with 6 agent tools
│   ├── weather_broker.py        # Open-Meteo API adapter
│   ├── wiki_broker.py           # Wikimedia API adapter
│   ├── lakebase.py              # Lakebase connection helper
│   ├── app.yaml                 # Databricks App config
│   └── requirements.txt
├── frontend/
│   ├── app.py                   # Flask app with trip UI
│   ├── app.yaml
│   ├── requirements.txt
│   └── templates/index.html
├── notebooks/
│   └── ingest_destinations.py   # Spark pipeline (Databricks notebook)
├── sql/
│   ├── 01_setup_tables.sql      # Core table DDL
│   └── 02_setup_embeddings.sql  # pgvector embeddings table
├── agent/
│   └── system_prompt.md         # Agent system prompt
├── setup_secrets.py             # One-time Lakebase secret setup
├── README.md
└── .gitignore
```

## Setup Steps

### 1. Run SQL DDL in Lakebase
Execute `sql/01_setup_tables.sql` then `sql/02_setup_embeddings.sql` in the Lakebase SQL editor.

### 2. Secrets (skip if reusing from Day 2)
If you already have the `weather-vector-search` scope with `lakebase-url`, skip this.
Otherwise run `setup_secrets.py` from a notebook.

### 3. Run the Spark ingestion pipeline
Run `notebooks/ingest_destinations.py` as a Databricks notebook. This fetches destination data from Wikimedia, processes it with Spark, and writes embeddings to Lakebase.

### 4. Deploy the MCP server
Create a Databricks App pointing to `mcp_server/`. Wait for green.

### 5. Register MCP as external tool
AI Gateway > MCPs > Add MCP > paste the MCP server app URL.

### 6. Create Agent Bricks agent
Paste the system prompt from `agent/system_prompt.md`, attach the MCP tools.

### 7. Deploy the frontend
Create a second Databricks App pointing to `frontend/`.

## APIs Used

| API | Purpose | Auth |
|-----|---------|------|
| Open-Meteo Weather | Forecasts, current conditions | None (free) |
| Open-Meteo Geocoding | City name to coordinates | None (free) |
| Open-Meteo Air Quality | AQI, PM2.5, UV index | None (free) |
| Wikimedia REST API | Destination summaries | None (free) |
| Wikimedia Action API | Page search, geosearch (attractions) | None (free) |

## No Secrets Required (beyond Lakebase)

All external APIs are free and keyless. The only secret is the Lakebase connection URL, reused from Day 2 (scope `weather-vector-search`, key `lakebase-url`).
