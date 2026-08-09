-- Lakebase DDL for AI Trip Planner Capstone
-- Run this in the Lakebase SQL editor before deploying the app.

CREATE EXTENSION IF NOT EXISTS vector;

-- Users
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Trips
CREATE TABLE IF NOT EXISTS trips (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id),
    name TEXT NOT NULL,
    start_date DATE,
    end_date DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Destinations
CREATE TABLE IF NOT EXISTS destinations (
    id TEXT PRIMARY KEY,
    trip_id TEXT REFERENCES trips(id),
    name TEXT NOT NULL,
    country TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    description TEXT,
    wiki_summary TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Activities
CREATE TABLE IF NOT EXISTS activities (
    id TEXT PRIMARY KEY,
    destination_id TEXT NOT NULL REFERENCES destinations(id),
    name TEXT NOT NULL,
    category TEXT,
    description TEXT,
    outdoor BOOLEAN DEFAULT TRUE,
    duration_hours REAL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Itinerary items
CREATE TABLE IF NOT EXISTS itinerary_items (
    id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL REFERENCES trips(id),
    destination_id TEXT REFERENCES destinations(id),
    activity_id TEXT REFERENCES activities(id),
    day_date DATE NOT NULL,
    time_slot TEXT,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Weather snapshots
CREATE TABLE IF NOT EXISTS weather_snapshots (
    id TEXT PRIMARY KEY,
    destination_id TEXT NOT NULL REFERENCES destinations(id),
    forecast_date DATE NOT NULL,
    temp_high REAL,
    temp_low REAL,
    precip_prob REAL,
    conditions TEXT,
    air_quality_index REAL,
    fetched_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Packing items
CREATE TABLE IF NOT EXISTS packing_items (
    id TEXT PRIMARY KEY,
    trip_id TEXT NOT NULL REFERENCES trips(id),
    item_name TEXT NOT NULL,
    category TEXT,
    reason TEXT,
    checked BOOLEAN DEFAULT FALSE
);

-- Indexes
CREATE INDEX IF NOT EXISTS idx_trips_user ON trips(user_id);
CREATE INDEX IF NOT EXISTS idx_destinations_trip ON destinations(trip_id);
CREATE INDEX IF NOT EXISTS idx_activities_dest ON activities(destination_id);
CREATE INDEX IF NOT EXISTS idx_itinerary_trip ON itinerary_items(trip_id);
CREATE INDEX IF NOT EXISTS idx_weather_dest ON weather_snapshots(destination_id);
CREATE INDEX IF NOT EXISTS idx_packing_trip ON packing_items(trip_id);
