-- One row per Source (ADR 0001). Partitioned by published week, so a week that
-- has left the window is dropped in one step. PostgresSourceRecordStore makes
-- each week's partition when a source first needs it.
--
-- `published_at` may be null, so it can't be part of a primary key, and a unique
-- rule on a partitioned table must include it. This one alone would allow the
-- same id in two weeks, so the store locks the id while it saves.
CREATE TABLE source (
    id uuid NOT NULL,
    url text NOT NULL,
    title text NOT NULL,
    description text NOT NULL,
    raw_text text NOT NULL,
    source_type text NOT NULL,
    first_seen_at date NOT NULL,
    cleaned_text text NOT NULL,
    content_hash text NOT NULL,
    cleaner_version text NOT NULL,
    published_at date,
    date_method text,
    summary text NOT NULL,
    regions text[] NOT NULL,
    topics text[] NOT NULL,
    language text NOT NULL,
    is_article boolean NOT NULL,
    suspected_injection boolean NOT NULL,
    enrich_prompt_version text NOT NULL,
    embedding_model text NOT NULL,
    cluster_id text NOT NULL,
    is_primary boolean NOT NULL,
    check_results jsonb NOT NULL,
    -- Null while the source is still being processed.
    status text,
    status_reason text NOT NULL,
    UNIQUE NULLS NOT DISTINCT (id, published_at)
) PARTITION BY RANGE (published_at);

-- Hash, because a URL can be longer than a B-tree entry may be.
CREATE INDEX source_url ON source USING hash (url);

-- Undated sources have a partition of their own, which takes nothing else. They
-- expire by the date they were first seen.
CREATE TABLE source_undated PARTITION OF source (
    CONSTRAINT undated CHECK (published_at IS NULL)
) DEFAULT;
CREATE INDEX source_undated_first_seen_at ON source_undated (first_seen_at);

-- One row per Index run. Its config and counts are always read whole.
CREATE TABLE run (
    id uuid PRIMARY KEY,
    as_of date NOT NULL,
    config jsonb NOT NULL,
    counts jsonb NOT NULL,
    duration_seconds double precision NOT NULL,
    saved_at timestamptz NOT NULL DEFAULT now()
);
