CREATE TABLE {schema}.documents (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    path text NOT NULL UNIQUE,
    title text NOT NULL,
    tags text[] NOT NULL DEFAULT '{{}}',
    aliases text[] NOT NULL DEFAULT '{{}}',
    content_hash char(64) NOT NULL,
    source_mtime_ns bigint NOT NULL CHECK (source_mtime_ns >= 0),
    source_size bigint NOT NULL CHECK (source_size >= 0),
    chunker_version text NOT NULL,
    embedding_model text NOT NULL,
    embedding_dimensions integer NOT NULL CHECK (embedding_dimensions = 1024),
    missing_since timestamptz,
    indexed_at timestamptz NOT NULL DEFAULT now(),
    CHECK (path <> '' AND path !~ '(^|/)\\.{{1,2}}(/|$)')
);

CREATE TABLE {schema}.chunks (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id bigint NOT NULL REFERENCES {schema}.documents(id) ON DELETE CASCADE,
    ordinal integer NOT NULL CHECK (ordinal >= 0),
    heading_path text[] NOT NULL DEFAULT '{{}}',
    heading_text text NOT NULL DEFAULT '',
    content text NOT NULL CHECK (content <> ''),
    start_line integer NOT NULL CHECK (start_line >= 1),
    end_line integer NOT NULL CHECK (end_line >= start_line),
    content_hash char(64) NOT NULL,
    embedding vector(1024) NOT NULL,
    UNIQUE (document_id, ordinal)
);

CREATE TABLE {schema}.index_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    status text NOT NULL CHECK (status IN ('running', 'success', 'partial', 'failed')),
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    scanned_count integer NOT NULL DEFAULT 0 CHECK (scanned_count >= 0),
    added_count integer NOT NULL DEFAULT 0 CHECK (added_count >= 0),
    updated_count integer NOT NULL DEFAULT 0 CHECK (updated_count >= 0),
    deleted_count integer NOT NULL DEFAULT 0 CHECK (deleted_count >= 0),
    failed_count integer NOT NULL DEFAULT 0 CHECK (failed_count >= 0),
    error_summary varchar(1000)
);

CREATE INDEX documents_indexed_at_idx ON {schema}.documents (indexed_at DESC);
CREATE INDEX documents_missing_since_idx ON {schema}.documents (missing_since)
    WHERE missing_since IS NOT NULL;
CREATE INDEX documents_path_trgm_idx ON {schema}.documents USING gin (path gin_trgm_ops);
CREATE INDEX documents_title_trgm_idx ON {schema}.documents USING gin (title gin_trgm_ops);
CREATE INDEX chunks_document_id_idx ON {schema}.chunks (document_id);
CREATE INDEX chunks_heading_trgm_idx ON {schema}.chunks USING gin (heading_text gin_trgm_ops);
CREATE INDEX chunks_content_trgm_idx ON {schema}.chunks USING gin (content gin_trgm_ops);
CREATE INDEX chunks_embedding_hnsw_idx ON {schema}.chunks
    USING hnsw (embedding vector_cosine_ops);
CREATE INDEX index_runs_started_at_idx ON {schema}.index_runs (started_at DESC);
