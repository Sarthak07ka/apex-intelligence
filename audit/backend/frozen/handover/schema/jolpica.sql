CREATE TABLE cache(url TEXT PRIMARY KEY, fetched_at TEXT, body TEXT);

CREATE TABLE details(season INTEGER, round INTEGER, kind TEXT, body TEXT, PRIMARY KEY(season,round,kind));

CREATE TABLE jobs(id TEXT PRIMARY KEY,kind TEXT,status TEXT,started_at TEXT,finished_at TEXT,error TEXT,logs TEXT);

CREATE TABLE races(season INTEGER, round INTEGER, body TEXT, PRIMARY KEY(season,round));
