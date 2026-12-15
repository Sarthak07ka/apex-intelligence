CREATE TABLE partitions (
                season INTEGER, round INTEGER, session INTEGER, endpoint TEXT, driver INTEGER,
                status TEXT, rows INTEGER, error TEXT, provenance TEXT, updated_at TEXT,
                PRIMARY KEY (season, round, session, endpoint, driver)
            );
