CREATE TABLE partitions (
    endpoint TEXT NOT NULL, driver INTEGER NOT NULL, state TEXT NOT NULL,
    source_count INTEGER, stored_count INTEGER, first_us INTEGER, last_us INTEGER,
    max_gap_us INTEGER, provenance TEXT, PRIMARY KEY(endpoint, driver)
);
CREATE TABLE samples (
    endpoint TEXT NOT NULL, driver INTEGER NOT NULL, time_us INTEGER, payload TEXT NOT NULL
);
CREATE TABLE identity (season INTEGER, round INTEGER, session INTEGER, built_at TEXT);
