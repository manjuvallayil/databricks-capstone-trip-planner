-- Embeddings table for semantic search over destination descriptions
-- Run after 01_setup_tables.sql

CREATE TABLE IF NOT EXISTS destination_embeddings (
    id TEXT PRIMARY KEY,
    destination_id TEXT NOT NULL REFERENCES destinations(id),
    chunk_index INTEGER NOT NULL,
    chunk_text TEXT NOT NULL,
    embedding vector(384) NOT NULL,
    model_name TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_dest_emb_hnsw
    ON destination_embeddings USING hnsw (embedding vector_cosine_ops);

CREATE INDEX IF NOT EXISTS idx_dest_emb_dest_id
    ON destination_embeddings (destination_id);
