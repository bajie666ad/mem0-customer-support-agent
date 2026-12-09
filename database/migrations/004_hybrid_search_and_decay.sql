-- ============================================================
-- 004_hybrid_search_and_decay.sql
-- Add tsvector + pg_trgm indexes for RRF hybrid search
-- ============================================================

CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 1. customer_memories: full-text tsvector + trigram GIN indexes
ALTER TABLE customer_memories
    ADD COLUMN IF NOT EXISTS search_tsv TSVECTOR
    GENERATED ALWAYS AS (to_tsvector('simple', coalesce(memory, ''))) STORED;

CREATE INDEX IF NOT EXISTS idx_customer_memories_tsv
    ON customer_memories USING gin (search_tsv);

CREATE INDEX IF NOT EXISTS idx_customer_memories_trgm
    ON customer_memories USING gin (memory gin_trgm_ops);

-- 2. knowledge_base: full-text tsvector + trigram GIN indexes
ALTER TABLE knowledge_base
    ADD COLUMN IF NOT EXISTS search_tsv TSVECTOR
    GENERATED ALWAYS AS (
        to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(content, ''))
    ) STORED;

CREATE INDEX IF NOT EXISTS idx_knowledge_base_tsv
    ON knowledge_base USING gin (search_tsv);

CREATE INDEX IF NOT EXISTS idx_knowledge_base_trgm
    ON knowledge_base USING gin (title gin_trgm_ops);
