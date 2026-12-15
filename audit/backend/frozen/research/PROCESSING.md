# Incremental race processing

Run once from the repository root:

```sh
.venv/bin/python -m research.processing --limit 2
```

To process new eligible races as ingestion progresses:

```sh
.venv/bin/python -m research.processing --watch --interval 120 --limit 1
```

This local worker makes no network requests. It selects races with one source session, a ready driver roster, and matching ready car and location stream sets covering that roster's reported size. The index builder validates the cached row identities and hashes. Published coverage remains partition specific. An index alone establishes neither full on-track coverage nor independent analytical validation.

The worker holds its own lock. It reads an ordinary snapshot of the acquisition database and never edits that database or takes an acquisition lock. It writes a staged SQLite file, checks dense partition states, compares the source fingerprint again, then atomically replaces the destination. A failed replacement leaves the previous usable file intact. The worker can adopt a newer compatible manual index with matching provenance. Manifest rows and source file size and modification time fingerprint subsequent work; unchanged completed or failed builds are skipped. Use `--retry-failed` to allow unchanged failures to retry during the first cycle. The admission check defaults to 10 GiB free space; it does not reserve storage.

Local outputs in `research/data/`:

- `processing-worker.json` contains the heartbeat, PID and process state. A live worker updates it every 15 seconds. After abrupt termination it may be stale.
- `processing-state.json` records source fingerprints and per-race build state. A failed state alongside an older index means that only the previous materialization is available.
- `YYYY_round_analysis.sqlite` is the resulting v1 API index. The exporter excludes the database and these process state files.

The worker does not generate event adjudication, circuit registrations or strategy reports. Existing independently reviewed artifacts keep their own reproducibility commands.

The integration test checks that a partial race is skipped, a complete race is published once, and removal of a required cache produces a failed rebuild while preserving the preceding index.
