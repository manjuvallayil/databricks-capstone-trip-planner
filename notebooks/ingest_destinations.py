# Databricks notebook source
# MAGIC %md
# MAGIC # Ingest Destinations: Wikimedia + Open-Meteo -> Lakebase Embeddings
# MAGIC
# MAGIC **Spark pipeline** that:
# MAGIC 1. Fetches destination data from Wikimedia API (summaries, descriptions)
# MAGIC 2. Processes and structures data using Spark DataFrames
# MAGIC 3. Embeds destination text using sentence-transformers (384-dim)
# MAGIC 4. Writes to Lakebase via pg8000 (destinations + embeddings tables)
# MAGIC
# MAGIC This satisfies the capstone's "Spark pipeline" + "unstructured data processing" requirements.

# COMMAND ----------

# DBTITLE 1,Install packages
# MAGIC %pip install -q sentence-transformers pg8000 requests

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

# MAGIC %md
# MAGIC ## Config

# COMMAND ----------

import base64
from urllib.parse import urlparse
from databricks.sdk import WorkspaceClient

w = WorkspaceClient()

secret = w.secrets.get_secret(scope="weather-vector-search", key="lakebase-url")
lakebase_url = base64.b64decode(secret.value).decode("utf-8")
parsed = urlparse(lakebase_url)

db_host = parsed.hostname
db_port = parsed.port or 5432
db_name = parsed.path.lstrip('/')
db_user = parsed.username
db_password = parsed.password

print(f"Connected to {db_host}:{db_port}/{db_name} as {db_user}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Seed destinations from Wikimedia

# COMMAND ----------

import requests
import hashlib
from urllib.parse import quote

SEED_DESTINATIONS = [
    "Auckland, New Zealand", "Queenstown, New Zealand", "Rotorua, New Zealand",
    "Paris, France", "Rome, Italy", "Barcelona, Spain",
    "Tokyo, Japan", "Kyoto, Japan", "Bangkok, Thailand",
    "New York City", "San Francisco", "Grand Canyon",
    "Sydney, Australia", "Melbourne, Australia", "Cape Town, South Africa",
    "London, United Kingdom", "Edinburgh, Scotland", "Reykjavik, Iceland",
    "Bali, Indonesia", "Machu Picchu, Peru", "Santorini, Greece",
]

GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
WIKI_API = "https://en.wikipedia.org/api/rest_v1"

# Wikipedia requires a User-Agent header
HEADERS = {"User-Agent": "DatabricksCapstoneProject/1.0 (educational)"}


def fetch_destination_data(location: str) -> dict:
    """Fetch geo + wiki data for a single destination."""
    # Geocode
    resp = requests.get(GEOCODE_URL, params={"name": location, "count": 1}, timeout=15)
    resp.raise_for_status()
    results = resp.json().get("results", [])
    if not results:
        print(f"    Geocoding failed for: {location}")
        return None
    geo = results[0]

    # Wiki summary — URL-encode the page name
    search_name = quote(geo["name"], safe="")
    wiki_resp = requests.get(f"{WIKI_API}/page/summary/{search_name}", headers=HEADERS, timeout=15)
    if wiki_resp.status_code == 200:
        wiki_data = wiki_resp.json()
    else:
        print(f"    Wiki API returned {wiki_resp.status_code} for {geo['name']}")
        wiki_data = {}

    dest_id = hashlib.sha256(f"{geo['name']}_{geo.get('country','')}".encode()).hexdigest()[:16]

    return {
        "id": dest_id,
        "name": geo["name"],
        "country": geo.get("country", ""),
        "latitude": geo["latitude"],
        "longitude": geo["longitude"],
        "description": wiki_data.get("description", ""),
        "wiki_summary": wiki_data.get("extract", location),  # fallback to location name if no wiki
    }


# Fetch all destinations
print(f"Fetching {len(SEED_DESTINATIONS)} destinations from Wikimedia + Open-Meteo...")
destinations = []
for loc in SEED_DESTINATIONS:
    try:
        data = fetch_destination_data(loc)
        if data:
            destinations.append(data)
            print(f"  OK: {data['name']}, {data['country']}")
    except Exception as e:
        print(f"  SKIP: {loc} ({type(e).__name__}: {e})")

print(f"\nFetched {len(destinations)} destinations.")

if len(destinations) == 0:
    print("ERROR: No destinations fetched. Check network connectivity.")
    print("Serverless compute may block outbound HTTP. Try a dedicated cluster.")
    dbutils.notebook.exit("No destinations fetched — check network/cluster type.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Process with Spark

# COMMAND ----------

import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql.types import StructType, StructField, StringType, DoubleType

# Define schema explicitly (avoids empty inference errors)
schema = StructType([
    StructField("id", StringType(), False),
    StructField("name", StringType(), False),
    StructField("country", StringType(), True),
    StructField("latitude", DoubleType(), True),
    StructField("longitude", DoubleType(), True),
    StructField("description", StringType(), True),
    StructField("wiki_summary", StringType(), True),
])

# Create Spark DataFrame from the fetched data
destinations_pdf = pd.DataFrame(destinations)
destinations_sdf = spark.createDataFrame(destinations_pdf, schema=schema)

# Show the data processed through Spark
print(f"Spark DataFrame: {destinations_sdf.count()} rows, {len(destinations_sdf.columns)} columns")
destinations_sdf.select("name", "country", "description").show(truncate=60)

# Use Spark to compute text lengths and filter
from pyspark.sql.functions import length, col
destinations_sdf = destinations_sdf.withColumn("text_length", length(col("wiki_summary")))
destinations_sdf.select("name", "text_length").orderBy(col("text_length").desc()).show(10)

# Collect back to pandas for embedding
destinations_for_embedding = destinations_sdf.toPandas()
print(f"\n{len(destinations_for_embedding)} destinations ready for embedding.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Embed destination text

# COMMAND ----------

import os
from sentence_transformers import SentenceTransformer

os.environ["HF_HOME"] = "/tmp/.cache/huggingface"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100

print(f"Loading model {MODEL_NAME}...")
model = SentenceTransformer(MODEL_NAME, cache_folder="/tmp/.cache/huggingface")

# Chunk and embed
chunks = []
for _, row in destinations_for_embedding.iterrows():
    text = f"{row['name']}, {row['country']}. {row['description']}. {row['wiki_summary']}"
    doc_id = row["id"]

    if len(text) <= CHUNK_SIZE:
        chunks.append({"id": f"{doc_id}_0", "destination_id": doc_id, "chunk_index": 0, "chunk_text": text})
    else:
        idx = 0
        for start in range(0, len(text), CHUNK_SIZE - CHUNK_OVERLAP):
            chunk_text = text[start:start + CHUNK_SIZE].strip()
            if not chunk_text:
                continue
            chunks.append({"id": f"{doc_id}_{idx}", "destination_id": doc_id, "chunk_index": idx, "chunk_text": chunk_text})
            idx += 1
            if start + CHUNK_SIZE >= len(text):
                break

print(f"Created {len(chunks)} chunks from {len(destinations_for_embedding)} destinations.")

# Compute embeddings
chunk_texts = [c["chunk_text"] for c in chunks]
embeddings = model.encode(chunk_texts, show_progress_bar=True, batch_size=32)
print(f"Computed {len(embeddings)} embeddings.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Write to Lakebase

# COMMAND ----------

import pg8000.native
from datetime import datetime

def get_conn():
    return pg8000.native.Connection(
        host=db_host, port=db_port, database=db_name,
        user=db_user, password=db_password, ssl_context=True
    )

# Write destinations
conn = get_conn()
for dest in destinations:
    conn.run(
        """INSERT INTO destinations (id, name, country, latitude, longitude, description, wiki_summary, created_at)
           VALUES (:id, :name, :country, :lat, :lon, :desc, :wiki, NOW())
           ON CONFLICT (id) DO UPDATE SET wiki_summary = EXCLUDED.wiki_summary""",
        id=dest["id"], name=dest["name"], country=dest["country"],
        lat=dest["latitude"], lon=dest["longitude"],
        desc=dest["description"], wiki=dest["wiki_summary"]
    )
conn.close()
print(f"Wrote {len(destinations)} destinations to Lakebase.")

# Write embeddings
conn = get_conn()
for i, chunk in enumerate(chunks):
    emb_str = '[' + ','.join(str(float(x)) for x in embeddings[i]) + ']'
    conn.run(
        """INSERT INTO destination_embeddings (id, destination_id, chunk_index, chunk_text, embedding, model_name, created_at)
           VALUES (:id, :did, :idx, :text, :emb::vector, :model, NOW())
           ON CONFLICT (id) DO NOTHING""",
        id=chunk["id"], did=chunk["destination_id"], idx=chunk["chunk_index"],
        text=chunk["chunk_text"], emb=emb_str, model=MODEL_NAME
    )
conn.close()
print(f"Wrote {len(chunks)} embeddings to Lakebase.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Verify

# COMMAND ----------

conn = get_conn()
dest_count = conn.run("SELECT COUNT(*) FROM destinations")[0][0]
emb_count = conn.run("SELECT COUNT(*) FROM destination_embeddings")[0][0]
conn.close()

print(f"destinations: {dest_count} rows")
print(f"destination_embeddings: {emb_count} rows")
print("\nDone! Semantic search is now available via the MCP agent.")
