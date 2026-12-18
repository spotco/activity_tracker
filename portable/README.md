# Portable Activity Tracker

Run the calendar and tracker on your own computer. The web UI, JSON API, CLI and MCP server share a SQLite database. Python 3.11+ is sufficient for the UI and CLI. No account, hosted service or external JavaScript is required.

## Start

From this directory:

```sh
python -m activity_tracker_portable.server --db activity-tracker.sqlite3
```

Open http://127.0.0.1:8765. Use `--port` to select another port. The server binds to loopback only. Stop it with Ctrl+C. The database path can be absolute and should be kept in a private directory.

## Move existing data

Export the current Activity Tracker using its `export_tracker_backup` tool. Save the resulting schemaVersion 1 JSON to a private file. The Data tab can merge it into the local database, or use the CLI:

```sh
python -m activity_tracker_portable.cli --db activity-tracker.sqlite3 import tracker-backup.json
python -m activity_tracker_portable.cli --db activity-tracker.sqlite3 export backups/tracker-backup.json
python -m activity_tracker_portable.cli --db activity-tracker.sqlite3 report 2026-12-17 2026-12-18
```

Create the backup directory before exporting. Imports preserve existing IDs and preferences. To restore an exact snapshot, import into a new database path. Export refuses to overwrite a file unless `--overwrite` is supplied. Backups contain private activity data. Keep them outside Git.

The local database and the ChatGPT Site are independent after import. There is no automatic synchronization. To move data back, export schemaVersion 1 JSON and use the Site's `import_tracker_backup` tool. Existing IDs are preserved on both sides, so edits to an already existing ID require an explicit update on the destination. Keep a backup before switching the authoritative copy.

## MCP

Install the optional official MCP SDK in a virtual environment:

```sh
python -m pip install -r requirements-mcp.txt
python -m activity_tracker_portable.mcp_server --db activity-tracker.sqlite3
```

The server speaks MCP over stdio. A client can launch it with its Python executable, working directory set to this directory, and arguments `-m activity_tracker_portable.mcp_server --db /absolute/path/tracker.sqlite3`. If the client cannot set a working directory, set `PYTHONPATH` to the absolute path of this directory. On Windows use the full path to the virtual environment's `Scripts/python.exe`.

Tools include `tracker_state`, `list_records`, `create_session`, `save_record`, `activity_report`, `set_daily_completion`, `set_custom_fields`, `tracker_preferences`, `save_preferences` and `import_backup`. Use `save_record` with `create=false` to upsert a full record, preserving fields you intend to keep. Collection names match the schemaVersion 1 backup keys. Set custom fields with `set_custom_fields` to validate against their definitions. A null value clears a field's value.

## Windows foreground exports

The Windows collector at the repository root exports schema_version 2 observations. Preview and then apply an import:

```sh
python -m activity_tracker_portable.foreground foreground.json --db activity-tracker.sqlite3
python -m activity_tracker_portable.foreground foreground.json --db activity-tracker.sqlite3 --apply
```

Imports group by executable and calendar date, preserve browser labels in notes, and leave intent unclassified. Browser labels are already included in executable time. Repeated snapshots from the same tracking start update unedited imported records when newer. Manual edits are preserved. Dates with older foreground entries are skipped to avoid double counting. Review the warnings before using `--allow-overlap`. The collector's polling and idle rules still apply. Very short groups can round to zero and be omitted.

## API and security

The local HTTP API provides `GET /api/state`, `GET /api/backup`, `GET /api/records?collection=entries&from=2026-12-17&to=2026-12-18`, and JSON POST endpoints `/api/record`, `/api/import`, `/api/preferences`, and `/api/custom-fields`. The record endpoint accepts `{"collection":"entries","record":{...},"create":true}`.

The server checks Host and Origin and does not enable cross-origin access. It has no user authentication and is intended for a trusted local machine. Do not expose it to the internet or a shared network. Use the MCP stdio interface locally. Protect the database and exports with normal OS permissions. Use JSON export for backups while SQLite is running.

## Tests

```sh
python -m unittest discover -s tests -v
```

The MCP integration test runs when the optional SDK is installed. The remaining tests use only the Python standard library.
