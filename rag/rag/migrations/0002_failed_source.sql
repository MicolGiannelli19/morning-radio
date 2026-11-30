-- One row per failed or dead source (decision 25), with the version to try again.
-- Apart from `source`, because a failure decides nothing about the page
-- (`rag/index/retries.py`).
CREATE TABLE failed_source (
    source_id uuid PRIMARY KEY,
    -- The RawSource that failed, field by field.
    ref_id text NOT NULL,
    url text NOT NULL,
    title text NOT NULL,
    description text NOT NULL,
    text text NOT NULL,
    source_type text NOT NULL,
    published_at date,
    fetched_at timestamptz,
    attempts integer NOT NULL,
    reason text NOT NULL,
    -- Null once the source is dead.
    retry_after date,
    loaded_on date NOT NULL
);

-- Each run reads the due sources and removes the expired ones.
CREATE INDEX failed_source_retry_after ON failed_source (retry_after);
CREATE INDEX failed_source_loaded_on ON failed_source (loaded_on);
