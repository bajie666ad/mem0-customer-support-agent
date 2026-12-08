-- ============================================================
-- 003_customer_memories.sql
-- Cross-session long-term customer memory table (Mem0-style)
-- ============================================================

CREATE TABLE IF NOT EXISTS customer_memories (
    id             UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id    UUID        NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
    memory         TEXT        NOT NULL,
    category       VARCHAR(50) NOT NULL DEFAULT 'general'
                               CHECK (category IN ('preference', 'environment', 'history', 'risk', 'general')),
    embedding      VECTOR(1536),
    source_channel VARCHAR(20),
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Fast lookup per customer
CREATE INDEX IF NOT EXISTS idx_customer_memories_customer_id
    ON customer_memories (customer_id, updated_at DESC);

-- HNSW index for cosine similarity search (works on empty tables too)
CREATE INDEX IF NOT EXISTS idx_customer_memories_embedding
    ON customer_memories
    USING hnsw (embedding vector_cosine_ops);
